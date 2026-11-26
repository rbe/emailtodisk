"""A nest stopped part-way still repoints what keys on the units that did move.

A re-run plans only what is still at the root (or under ``chat/``), so a unit
that moved before the interruption is never moved again. Its ``relations.json``
keys, its ``reanalyze.json`` entry and its decided platform are rewritten by the
interrupted run's ``finally``. Power loss mid-run, where no ``finally`` runs, is
``.move-journal.json``'s: ``tests/test_m7b_move_journal.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.archive.nest import nest_archive
from email_to_disk.archive.nest_mail import nest_mail_archive
from email_to_disk.archive.storage import ArchiveStorage, ExportState
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from email_to_disk.index.reanalyze import REANALYZE_FILENAME
from email_to_disk.settings import ImapSettings, PipelineSettings

WA_1 = "2024-03-01/2024-03-01_1400_Anna-1-2_wa1"
WA_2 = "2024-03-02/2024-03-02_0900_Anna-2-2_wa2"
TREE = "whatsapp/Anna"

PRIMARY = ImapSettings(
    server="imap.example.invalid", username="user@example.invalid", folders=("INBOX",)
)
STREAM = "user-example.invalid/INBOX"
MAIL_1 = "2024-01-15/2024-01-15_0930_Offer_12"
MAIL_2 = "2024-01-16/2024-01-16_1000_Reply_13"


def write_unit(archive: Path, relative: str, metadata: dict) -> Path:
    unit = archive / relative
    unit.mkdir(parents=True)
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    return unit


def write_relations(archive: Path, source: str, target: str) -> None:
    relation = {
        "from": f"{source}#0",
        "to": f"{target}#0",
        "answers": True,
        "reason": "the reply settles it",
        "model": "gemma4:12b",
        "decided_at": "2026-01-01T00:00:00",
        "from_kind": "request",
        "from_quote": "please",
        "to_kind": "payment",
        "to_quote": "done",
    }
    (archive / "relations.json").write_text(
        json.dumps({"file_version": 1, "relations": [relation]}), encoding="utf-8"
    )


def write_reanalyze(archive: Path, *units: str) -> None:
    (archive / REANALYZE_FILENAME).write_text(
        json.dumps({"units": [{"path": unit} for unit in units]}), encoding="utf-8"
    )


def relation_keys(archive: Path) -> list[tuple[str, str]]:
    stored = json.loads((archive / "relations.json").read_text(encoding="utf-8"))[
        "relations"
    ]
    return [(item["from"], item["to"]) for item in stored]


def reanalyze_paths(archive: Path) -> list[str]:
    stored = json.loads((archive / REANALYZE_FILENAME).read_text(encoding="utf-8"))[
        "units"
    ]
    return [item["path"] for item in stored]


def chat_archive(tmp_path: Path) -> Path:
    """Two bursts of one WhatsApp conversation at the root, neither recording its platform.

    The export on disk and the empty (non-Telegram) message id settle them as
    WhatsApp, so the plan records the platform in each unit it moves.
    """
    export = tmp_path / "exports" / "Anna"
    export.mkdir(parents=True)
    (export / "_chat.txt").write_text(
        "[01.03.24, 14:00:00] Anna: hallo\n", encoding="utf-8"
    )
    archive = tmp_path / "archive"
    for relative in (WA_1, WA_2):
        write_unit(
            archive,
            relative,
            {
                "kind": "chat",
                "conversation": "Anna",
                "conversation_fingerprint": "fpA",
                "date": "2024-03-01T14:00:00+01:00",
                "source_path": str(export),
                "message_id": "",
            },
        )
    write_relations(archive, WA_1, WA_2)
    write_reanalyze(archive, WA_1, WA_2)
    return archive


def interrupt_rename(monkeypatch, at: int, error: BaseException) -> None:
    """Let ``Path.rename`` succeed until call ``at``, which raises ``error``."""
    real = Path.rename
    calls = {"n": 0}

    def rename(self: Path, target):
        calls["n"] += 1
        if calls["n"] == at:
            raise error
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)


@pytest.mark.parametrize(
    "error",
    [KeyboardInterrupt(), RuntimeError("disk said no")],
    ids=["Ctrl-C", "an exception"],
)
def test_an_interrupted_source_plan_still_repoints_the_units_it_moved(
    tmp_path, monkeypatch, error
):
    """id: ADR-0012"""
    archive = chat_archive(tmp_path)
    settings = PipelineSettings(output_dir=archive)
    interrupt_rename(monkeypatch, at=2, error=error)

    with pytest.raises(type(error)):
        nest_archive(settings)
    monkeypatch.undo()

    moved = f"{TREE}/{WA_1}"
    assert (archive / moved).is_dir() and (archive / WA_2).is_dir()
    assert relation_keys(archive) == [(f"{moved}#0", f"{WA_2}#0")]
    assert reanalyze_paths(archive) == [moved, WA_2]
    metadata = json.loads(
        (archive / moved / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )
    assert metadata["platform"] == "whatsapp", (
        "the platform the plan decided is on record"
    )

    # The re-run moves the rest, and every key ends at a folder that exists.
    run = nest_archive(settings)
    assert [move.old for move in run.moved] == [WA_2]
    assert relation_keys(archive) == [(f"{moved}#0", f"{TREE}/{WA_2}#0")]
    assert reanalyze_paths(archive) == [moved, f"{TREE}/{WA_2}"]
    for path in reanalyze_paths(archive):
        assert (archive / path).is_dir()


def test_a_destination_that_cannot_be_made_is_a_collision_not_a_crash(
    tmp_path, monkeypatch, capsys
):
    """``mkdir`` raising (a file where a directory must go) leaves that source in place.

    id: ADR-0012
    """
    archive = chat_archive(tmp_path)
    real = Path.mkdir

    def mkdir(self: Path, *args, **kwargs):
        if self.name == "2024-03-01" and TREE in self.as_posix():
            raise NotADirectoryError(20, "Not a directory", str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    run = nest_archive(PipelineSettings(output_dir=archive))

    assert [move.old for move in run.collisions] == [WA_1]
    assert [move.old for move in run.moved] == [WA_2]
    assert (archive / WA_1).is_dir()
    assert relation_keys(archive) == [(f"{WA_1}#0", f"{TREE}/{WA_2}#0")]
    assert f"Could not move {WA_1}" in capsys.readouterr().out


def write_mail(archive: Path, relative: str, uid: int) -> None:
    unit = archive / relative
    unit.mkdir(parents=True)
    metadata = {
        "kind": "mail",
        "uid": uid,
        "subject": "s",
        "date": f"{relative[:10]}T09:30:00",
        "folder": "INBOX",
    }
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    (unit / "email.eml").write_bytes(b"From: a@example.invalid\n\nbody\n")


def test_an_interrupted_mail_plan_still_repoints_the_units_it_moved(
    tmp_path, monkeypatch
):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    write_mail(archive, MAIL_1, 12)
    write_mail(archive, MAIL_2, 13)
    storage = ArchiveStorage(archive)
    storage.save_export_state(
        ExportState(
            server=PRIMARY.server,
            folder="INBOX",
            uidvalidity=9000,
            highest_uid_seen=13,
            messages={"12": MAIL_1, "13": MAIL_2},
        )
    )
    storage.close_acquisition_store()
    write_relations(archive, MAIL_1, MAIL_2)
    write_reanalyze(archive, MAIL_1, MAIL_2)
    interrupt_rename(monkeypatch, at=2, error=KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt):
        nest_mail_archive(PipelineSettings(output_dir=archive, imap=PRIMARY))

    moved = f"{STREAM}/{MAIL_1}"
    assert (archive / moved).is_dir()
    assert relation_keys(archive) == [(f"{moved}#0", f"{MAIL_2}#0")]
    assert reanalyze_paths(archive) == [moved, MAIL_2]
