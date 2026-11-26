"""A move journal lets a ``nest`` or ``reorganize`` cut off by power loss be finished.

The rewrite of ``relations.json`` and ``reanalyze.json`` runs in a ``finally``,
which an exception and Ctrl-C reach and a machine that stops does not. These
tests stop the "machine": after k of n renames, every later step - the
remaining renames and the whole ``finally`` - raises ``PowerLoss``, so nothing
the interrupted run would have written afterwards is written. The second run
must then leave every key naming a folder that exists. Synthetic archives only;
no model, no network.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from email_to_disk.archive import move_journal, nest, nest_mail, reorganize
from email_to_disk.archive.nest import nest_archive
from email_to_disk.archive.nest_mail import nest_mail_archive
from email_to_disk.archive.reorganize import reorganize_archive
from email_to_disk.archive.storage import ArchiveStorage, ExportState
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from email_to_disk.index.reanalyze import REANALYZE_FILENAME
from email_to_disk.settings import ImapSettings

JOURNAL = ".move-journal.json"

CHATS = (
    "2024-03-01/2024-03-01_1400_Anna-1-3_wa1",
    "2024-03-02/2024-03-02_0900_Anna-2-3_wa2",
    "2024-03-03/2024-03-03_0900_Anna-3-3_wa3",
)
MONTHS = (
    "2024-01/2024-01-15_0930_Offer_7",
    "2024-01/2024-01-16_1000_Reply_8",
    "2024-02/2024-02-01_0800_Later_9",
)
PRIMARY = ImapSettings(
    server="imap.example.invalid", username="user@example.invalid", folders=("INBOX",)
)
MAILS = (
    "2024-01-15/2024-01-15_0930_Offer_12",
    "2024-01-16/2024-01-16_1000_Reply_13",
    "2024-01-17/2024-01-17_1000_Again_14",
)


class PowerLoss(BaseException):
    """The machine stopped: nothing after this point runs."""


# ── Builders ───────────────────────────────────────────────────────────────


def write_unit(archive: Path, relative: str, metadata: dict) -> None:
    unit = archive / relative
    unit.mkdir(parents=True)
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")


def write_keys(archive: Path, units: tuple[str, ...]) -> None:
    """A verdict between each unit and the next, and every unit on the redo list."""
    relations = [
        {
            "from": f"{source}#0",
            "to": f"{target}#1",
            "answers": True,
            "reason": "the reply settles it",
            "model": "gemma4:12b",
            "decided_at": "2026-01-01T00:00:00",
            "from_kind": "request",
            "from_quote": "please",
            "to_kind": "payment",
            "to_quote": "done",
        }
        for source, target in zip(units, units[1:])
    ]
    (archive / "relations.json").write_text(
        json.dumps({"file_version": 1, "relations": relations}), encoding="utf-8"
    )
    (archive / REANALYZE_FILENAME).write_text(
        json.dumps({"units": [{"path": unit, "reason": "ocr"} for unit in units]}),
        encoding="utf-8",
    )


def chat_archive(tmp_path: Path) -> Path:
    """Three bursts of one WhatsApp conversation at the root, recording no platform."""
    export = tmp_path / "exports" / "Anna"
    export.mkdir(parents=True)
    (export / "_chat.txt").write_text(
        "[01.03.24, 14:00:00] Anna: hallo\n", encoding="utf-8"
    )
    archive = tmp_path / "archive"
    for relative in CHATS:
        write_unit(
            archive,
            relative,
            {
                "kind": "chat",
                "conversation": "Anna",
                "conversation_fingerprint": "fpA",
                "date": f"{relative[:10]}T14:00:00+01:00",
                "source_path": str(export),
                "message_id": "",
            },
        )
    write_keys(archive, CHATS)
    return archive


def month_archive(tmp_path: Path) -> Path:
    archive = tmp_path / "archive"
    for uid, relative in enumerate(MONTHS, 7):
        write_unit(
            archive,
            relative,
            {
                "kind": "mail",
                "uid": uid,
                "subject": "s",
                "date": f"{relative[8:18]}T09:30:00",
            },
        )
        (archive / relative / "email.eml").write_bytes(
            b"From: a@example.invalid\n\nbody\n"
        )
    write_keys(archive, MONTHS)
    return archive


def mail_archive(tmp_path: Path) -> Path:
    archive = tmp_path / "archive"
    for uid, relative in enumerate(MAILS, 12):
        write_unit(
            archive,
            relative,
            {
                "kind": "mail",
                "uid": uid,
                "subject": "s",
                "date": f"{relative[:10]}T09:30:00",
                "folder": "INBOX",
            },
        )
        (archive / relative / "email.eml").write_bytes(
            b"From: a@example.invalid\n\nbody\n"
        )
    storage = ArchiveStorage(archive)
    storage.save_export_state(
        ExportState(
            server=PRIMARY.server,
            folder="INBOX",
            uidvalidity=9000,
            highest_uid_seen=14,
            messages={str(uid): relative for uid, relative in enumerate(MAILS, 12)},
        )
    )
    storage.close_acquisition_store()
    write_keys(archive, MAILS)
    return archive


def mail_settings(settings_for, archive: Path):
    return dataclasses.replace(settings_for(archive), imap=PRIMARY)


# ── Reading back ───────────────────────────────────────────────────────────


def relation_units(archive: Path) -> list[str]:
    stored = json.loads((archive / "relations.json").read_text(encoding="utf-8"))[
        "relations"
    ]
    return [
        key.rpartition("#")[0] for item in stored for key in (item["from"], item["to"])
    ]


def reanalyze_paths(archive: Path) -> list[str]:
    stored = json.loads((archive / REANALYZE_FILENAME).read_text(encoding="utf-8"))[
        "units"
    ]
    return [item["path"] for item in stored]


def assert_every_key_exists(archive: Path) -> None:
    for path in relation_units(archive) + reanalyze_paths(archive):
        assert (archive / path).is_dir(), f"{path} is named but not on disk"


def lose_power_after(
    monkeypatch, renames: int, *finally_steps: tuple[object, str]
) -> None:
    """Let ``renames`` renames happen, then stop: every later rename and every
    step of the ``finally`` raises ``PowerLoss``."""
    real = Path.rename
    calls = {"n": 0}

    def rename(self: Path, target):
        calls["n"] += 1
        if calls["n"] > renames:
            raise PowerLoss()
        return real(self, target)

    def stopped(*args, **kwargs):
        raise PowerLoss()

    monkeypatch.setattr(Path, "rename", rename)
    for module, name in finally_steps:
        monkeypatch.setattr(module, name, stopped)


NEST_FINALLY = (
    (nest, "record_platforms"),
    (nest, "_prune_chat"),
    (nest, "rewrite_relation_keys"),
    (nest, "rewrite_reanalyze_paths"),
)
MAIL_FINALLY = (
    (nest_mail, "rewrite_relation_keys"),
    (nest_mail, "rewrite_reanalyze_paths"),
)
REORGANIZE_FINALLY = (
    (reorganize, "rewrite_relation_keys"),
    (reorganize, "rewrite_reanalyze_paths"),
)


# ── The crash, then the run that finishes it ───────────────────────────────


@pytest.mark.parametrize("done", [1, 2, 3])
def test_a_nest_cut_off_after_k_renames_is_finished_by_the_next_run(
    tmp_path, monkeypatch, settings_for, capsys, done
):
    """id: ADR-0012"""
    archive = chat_archive(tmp_path)
    settings = settings_for(archive)
    lose_power_after(monkeypatch, done, *NEST_FINALLY)

    with pytest.raises(PowerLoss):
        nest_archive(settings)
    monkeypatch.undo()

    assert (archive / JOURNAL).is_file(), "the plan is on disk before the first rename"
    assert (
        sum((archive / "whatsapp" / "Anna" / unit).is_dir() for unit in CHATS) == done
    )
    stale = [path for path in reanalyze_paths(archive) if not (archive / path).is_dir()]
    assert len(stale) == done, "the cut-off run rewrote nothing"
    capsys.readouterr()

    run = nest_archive(settings)

    out = capsys.readouterr().out
    assert f"Finished the rewrite an interrupted nest left in {JOURNAL}" in out
    assert f"{done} of its 3 move(s) had completed" in out
    assert run.journal is not None and len(run.journal.done) == done
    assert not (archive / JOURNAL).exists()
    assert_every_key_exists(archive)
    assert reanalyze_paths(archive) == [f"whatsapp/Anna/{unit}" for unit in CHATS]
    for unit in CHATS:
        metadata = json.loads(
            (archive / "whatsapp" / "Anna" / unit / UNIT_METADATA_FILENAME).read_text(
                encoding="utf-8"
            )
        )
        assert metadata["platform"] == "whatsapp", (
            "the decided platform is on record for every unit"
        )
    assert not (archive / "2024-03-01").exists(), (
        "the folder a finished move emptied is gone"
    )
    assert run.indexed and run.rendered


@pytest.mark.parametrize("done", [1, 2, 3])
def test_a_reorganize_cut_off_after_k_renames_is_finished_by_the_next_run(
    tmp_path, monkeypatch, settings_for, capsys, done
):
    """id: ADR-0012"""
    archive = month_archive(tmp_path)
    settings = settings_for(archive)
    lose_power_after(monkeypatch, done, *REORGANIZE_FINALLY)

    with pytest.raises(PowerLoss):
        reorganize_archive(settings)
    monkeypatch.undo()
    assert (archive / JOURNAL).is_file()
    capsys.readouterr()

    stats = reorganize_archive(settings)

    assert (
        "Finished the rewrite an interrupted reorganize left" in capsys.readouterr().out
    )
    assert stats.journal is not None and len(stats.journal.done) == done
    assert len(stats.moved) == 3 - done
    assert not (archive / JOURNAL).exists()
    assert_every_key_exists(archive)


def test_a_mail_nest_cut_off_mid_move_is_finished_by_the_next_run(
    tmp_path, monkeypatch, settings_for
):
    """id: ADR-0012"""
    archive = mail_archive(tmp_path)
    lose_power_after(monkeypatch, 2, *MAIL_FINALLY)

    with pytest.raises(PowerLoss):
        nest_mail_archive(mail_settings(settings_for, archive))
    monkeypatch.undo()
    assert (archive / JOURNAL).is_file()

    nest_archive(mail_settings(settings_for, archive))

    assert not (archive / JOURNAL).exists()
    assert_every_key_exists(archive)
    assert all(
        path.startswith("user-example.invalid/INBOX/")
        for path in reanalyze_paths(archive)
    )


def test_power_lost_inside_the_rewrite_is_finished_too(
    tmp_path, monkeypatch, settings_for
):
    """Every rename done and relations.json rewritten, reanalyze.json not: the
    journal is still there, and finishing it again changes nothing already right.

    id: ADR-0012
    """
    archive = month_archive(tmp_path)
    settings = settings_for(archive)
    lose_power_after(monkeypatch, 3, (reorganize, "rewrite_reanalyze_paths"))

    with pytest.raises(PowerLoss):
        reorganize_archive(settings)
    monkeypatch.undo()
    relations_before = (archive / "relations.json").read_bytes()

    stats = reorganize_archive(settings)

    assert stats.journal is not None and stats.journal.relations_rewritten == 0
    assert stats.journal.reanalyze_rewritten == 3
    assert (archive / "relations.json").read_bytes() == relations_before
    assert_every_key_exists(archive)


# ── What the journal holds, and when it is there ──────────────────────────


def test_the_journal_is_on_disk_with_the_whole_plan_before_the_first_rename(
    tmp_path, monkeypatch, settings_for
):
    """id: ADR-0012"""
    archive = month_archive(tmp_path)
    seen: list[dict] = []
    real = Path.rename

    def rename(self: Path, target):
        if not seen:
            seen.append(json.loads((archive / JOURNAL).read_text(encoding="utf-8")))
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    reorganize_archive(settings_for(archive))

    assert seen[0]["command"] == "reorganize"
    assert [move["old"] for move in seen[0]["moves"]] == list(MONTHS)
    assert not (archive / JOURNAL).exists(), "a clean finish removes it"
    assert not list(archive.glob(f"{JOURNAL}*")), "and leaves no temporary file"


def test_a_dry_run_neither_writes_nor_finishes_a_journal_but_says_one_is_pending(
    tmp_path, monkeypatch, settings_for, capsys
):
    """id: ADR-0012"""
    archive = chat_archive(tmp_path)
    settings = settings_for(archive)
    nest_archive(settings, dry_run=True)
    assert not (archive / JOURNAL).exists(), "a dry run writes none"

    lose_power_after(monkeypatch, 1, *NEST_FINALLY)
    with pytest.raises(PowerLoss):
        nest_archive(settings)
    monkeypatch.undo()
    journal = (archive / JOURNAL).read_bytes()
    relations = (archive / "relations.json").read_bytes()
    capsys.readouterr()

    nest_archive(settings, dry_run=True)
    reorganize_archive(settings, dry_run=True)

    out = capsys.readouterr().out
    assert (
        out.count(f"A move journal from an interrupted nest is pending: {JOURNAL}") == 2
    )
    assert "This dry run leaves it." in out
    assert (archive / JOURNAL).read_bytes() == journal
    assert (archive / "relations.json").read_bytes() == relations


def test_finishing_reads_the_disk_and_points_back_a_rename_the_power_loss_undid(
    tmp_path,
):
    """The journal names two moves. The first is on disk; the second's rename
    was lost although its key had already been rewritten. Both keys end at the
    folder that exists, and a second finish changes nothing.

    id: ADR-0012
    """
    archive = tmp_path / "archive"
    moved_old, moved_new = (
        "2024-01/2024-01-15_0930_Offer_7",
        "2024-01-15/2024-01-15_0930_Offer_7",
    )
    lost_old, lost_new = (
        "2024-01/2024-01-16_1000_Reply_8",
        "2024-01-16/2024-01-16_1000_Reply_8",
    )
    write_unit(archive, moved_new, {"kind": "mail"})
    write_unit(archive, lost_old, {"kind": "mail"})
    write_keys(archive, (moved_old, lost_new))
    (archive / JOURNAL).write_text(
        json.dumps(
            {
                "journal_version": 1,
                "command": "reorganize",
                "started_at": "2026-11-17T10:00:00+00:00",
                "moves": [
                    {"old": moved_old, "new": moved_new},
                    {"old": lost_old, "new": lost_new},
                ],
            }
        ),
        encoding="utf-8",
    )

    finished = move_journal.finish_pending(archive)

    assert finished is not None
    assert [move.new for move in finished.done] == [moved_new]
    assert [move.new for move in finished.undone] == [lost_old]
    assert relation_units(archive) == [moved_new, lost_old]
    assert reanalyze_paths(archive) == [moved_new, lost_old]
    assert not (archive / JOURNAL).exists()
    assert move_journal.finish_pending(archive) is None


def test_an_unreadable_journal_refuses_and_moves_nothing(
    tmp_path, settings_for, capsys
):
    """id: ADR-0012"""
    archive = month_archive(tmp_path)
    (archive / JOURNAL).write_text("{not json", encoding="utf-8")

    with pytest.raises(SystemExit):
        reorganize_archive(settings_for(archive))

    out = capsys.readouterr().out
    assert (
        f"ERROR: {JOURNAL} is a move journal an interrupted nest or reorganize left"
        in out
    )
    assert "Refusing: nothing was moved." in out
    assert all((archive / unit).is_dir() for unit in MONTHS)
    assert (archive / JOURNAL).read_text(encoding="utf-8") == "{not json"


def test_imports_and_relate_refuse_while_a_journal_waits(
    tmp_path, settings_for, capsys
):
    """Until nest finishes a journal, an import would file beside stale keys and relate would
    re-ask pairs whose verdicts sit under the old paths; both refuse and name the remedy.

    id: ADR-0012
    """
    from email_to_disk.index.adjudicate import run_relate

    archive = tmp_path / "archive"
    archive.mkdir()
    settings = settings_for(archive)
    nest_mail.refuse_until_nested(settings)  # nothing pending: silent
    move_journal.journal_path(archive).write_text("{}", encoding="utf-8")

    with pytest.raises(nest_mail.RelocationRefused) as refused:
        nest_mail.refuse_until_nested(settings)
    assert ".move-journal.json" in refused.value.message
    assert "corpus nest" in refused.value.message

    with pytest.raises(SystemExit) as stopped:
        run_relate(settings)
    assert stopped.value.code == 1
    assert "relate refused" in capsys.readouterr().out
