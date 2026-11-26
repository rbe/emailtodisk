"""``corpus reorganize`` on an archive ``nest`` has not migrated yet.

The store rebuild runs inside each stream's ``tree_for``. On an archive the old
rule wrote, that is where the mail is not, so a rebuild there would hand the
next export an empty UID map beside a full copy of the stream. ``reorganize``
refuses until ``nest`` has run - for chat, files and web units still at the
archive root as well as for mail; a dry run still prints its plan and says
so. Wave 53's order stands: nest first, then re-shard.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.archive.acquisition import ACQUISITION_FILENAME
from email_to_disk.archive.nest_mail import nest_mail_archive
from email_to_disk.archive.reorganize import (
    format_stats,
    reorganize_archive,
    stream_roots,
)
from email_to_disk.archive.storage import ArchiveStorage, ExportState
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from email_to_disk.settings import ImapSettings, PipelineSettings

PRIMARY = ImapSettings(
    server="imap.example.invalid",
    username="user@example.invalid",
    folders=("INBOX",),
)
STREAM = Path("user-example.invalid") / "INBOX"
MONTH_REL = "2024-01/2024-01-15_0930_Vertrag_7"
DAY_REL = "2024-01-15/2024-01-15_0930_Vertrag_7"


def write_mail(root: Path, relative: str = MONTH_REL) -> Path:
    unit = root / relative
    unit.mkdir(parents=True)
    metadata = {
        "kind": "mail",
        "uid": 7,
        "subject": "Vertrag",
        "date": "2024-01-15T09:30:00",
        "folder": "INBOX",
        "server": PRIMARY.server,
        "uidvalidity": 9000,
    }
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    (unit / "email.eml").write_bytes(b"From: a@example.invalid\n\nbody\n")
    return unit


def write_store(root: Path, relative: str = MONTH_REL) -> None:
    storage = ArchiveStorage(root)
    storage.save_export_state(
        ExportState(
            server=PRIMARY.server,
            folder="INBOX",
            uidvalidity=9000,
            highest_uid_seen=7,
            messages={"7": relative},
        )
    )
    storage.close_acquisition_store()


def old_archive(root: Path, *, with_store: bool = True) -> PipelineSettings:
    """One account, one folder, as the old rule wrote it: straight into output_dir."""
    write_mail(root)
    if with_store:
        write_store(root)
    return PipelineSettings(output_dir=root, imap=PRIMARY)


def listing(root: Path) -> list[Path]:
    return sorted(path.relative_to(root) for path in root.rglob("*"))


@pytest.mark.parametrize("keep_layout", [False, True], ids=["re-shard", "keep-layout"])
def test_reorganize_refuses_until_nest_has_run(tmp_path, capsys, keep_layout):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)
    before = listing(tmp_path)

    with pytest.raises(SystemExit) as refused:
        reorganize_archive(settings, keep_layout=keep_layout)

    assert refused.value.code == 1
    out = capsys.readouterr().out
    assert "corpus nest --dry-run" in out
    assert "Exported mail lives in: the archive root\n" in out
    assert f"Its stream's directory is: {STREAM}\n" in out
    assert str(tmp_path) not in out
    assert listing(tmp_path) == before, "refused before writing anything"


def test_a_dry_run_prints_its_plan_and_says_nest_comes_first(tmp_path):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)
    before = listing(tmp_path)

    stats = reorganize_archive(settings, dry_run=True)

    assert [m.new for m in stats.plan.moves] == [DAY_REL]
    assert stats.nest_first
    text = format_stats(stats, dry_run=True, keep_layout=False)
    assert f"{MONTH_REL} -> {DAY_REL}" in text
    assert "nest must run first" in text
    assert "corpus nest --dry-run" in text
    assert listing(tmp_path) == before


def test_after_nest_mail_reorganize_re_shards_and_rebuilds_inside_the_stream(tmp_path):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)
    nest_mail_archive(settings)

    stats = reorganize_archive(settings)

    stream = (tmp_path / STREAM).resolve()
    assert not stats.nest_first
    assert [m.new for m in stats.moved] == [str(STREAM / DAY_REL)]
    assert stats.stores == [stream / ACQUISITION_FILENAME]
    assert ArchiveStorage(stream).load_export_state().messages == {"7": DAY_REL}
    assert not (tmp_path / ACQUISITION_FILENAME).exists()
    text = format_stats(stats, dry_run=False, keep_layout=False)
    assert f"acquisition state rebuilt at {STREAM}/{ACQUISITION_FILENAME}" in text
    assert str(tmp_path) not in text


def test_a_lost_store_on_an_old_archive_is_nested_then_rebuilt_in_its_stream(tmp_path):
    """--keep-layout is the "my database is gone" path. Units at the root with
    no store still need nest-mail first; then the store is rebuilt where the
    stream lives, not at the root it was nested out of.

    id: ADR-0012
    """
    settings = old_archive(tmp_path, with_store=False)
    with pytest.raises(SystemExit):
        reorganize_archive(settings, keep_layout=True)

    nest_mail_archive(settings)
    stats = reorganize_archive(settings, keep_layout=True)

    stream = (tmp_path / STREAM).resolve()
    assert stats.stores == [stream / ACQUISITION_FILENAME]
    state = ArchiveStorage(stream).load_export_state()
    assert state.messages == {"7": MONTH_REL}
    assert (state.server, state.folder, state.highest_uid_seen) == (
        PRIMARY.server,
        "INBOX",
        7,
    )
    assert not (tmp_path / ACQUISITION_FILENAME).exists()


def test_a_configured_archive_with_no_stream_yet_gets_no_store_at_the_root(tmp_path):
    """No configured stream lives at output_dir, and a store rebuilt there would
    be read by import-imap as mail waiting for nest-mail.

    id: ADR-0012
    """
    chat = tmp_path / "2024-01-15" / "2024-01-15_1200_Chat_1"
    chat.mkdir(parents=True)
    (chat / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "chat", "subject": "Chat", "date": "2024-01-15T12:00:00"}),
        encoding="utf-8",
    )
    settings = PipelineSettings(output_dir=tmp_path, imap=PRIMARY)

    assert stream_roots(settings) == []
    stats = reorganize_archive(settings, keep_layout=True)

    assert stats.stores == []
    assert not (tmp_path / ACQUISITION_FILENAME).exists()
    text = format_stats(stats, dry_run=False, keep_layout=True)
    assert "no configured stream has a directory yet" in text


def test_an_archive_with_no_stream_configured_still_rebuilds_at_the_root(tmp_path):
    """Nothing says which streams it holds, so the root is all there is.

    id: ADR-0012
    """
    assert stream_roots(PipelineSettings(output_dir=tmp_path)) == [tmp_path]


def test_a_re_shard_points_reanalyze_json_at_the_day_folder(tmp_path):
    """reorganize moved units and left the operator's redo list naming the
    month folder they had left.

    id: ADR-0012
    """
    settings = old_archive(tmp_path)
    nest_mail_archive(settings)
    (tmp_path / "reanalyze.json").write_text(
        json.dumps(
            {"units": [{"path": str(STREAM / MONTH_REL), "reason": "scrambled"}]}
        ),
        encoding="utf-8",
    )

    stats = reorganize_archive(settings)

    listed = json.loads((tmp_path / "reanalyze.json").read_text(encoding="utf-8"))[
        "units"
    ]
    assert listed == [{"path": f"{STREAM.as_posix()}/{DAY_REL}", "reason": "scrambled"}]
    assert stats.reanalyze_rewritten == 1
    assert "reanalyze.json entries rewritten 1" in format_stats(
        stats, dry_run=False, keep_layout=False
    )


def test_reorganize_refuses_while_a_document_waits_at_the_archive_root(
    tmp_path, capsys
):
    """No mail is pending, but an imported document still sits in a dated
    folder at the root: nest files it first, then reorganize re-shards it once.

    id: ADR-0012
    """
    letter = tmp_path / "2024-01" / "2024-01-15_1200_Letter_d1"
    letter.mkdir(parents=True)
    (letter / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "document", "source_path": "/home/someone/Scans/Letter"}),
        encoding="utf-8",
    )
    settings = PipelineSettings(output_dir=tmp_path, imap=PRIMARY)
    before = listing(tmp_path)

    with pytest.raises(SystemExit) as refused:
        reorganize_archive(settings)

    assert refused.value.code == 1
    out = capsys.readouterr().out
    assert "    files/Scans/: 1 unit(s)" in out
    assert "corpus nest --dry-run" in out
    assert listing(tmp_path) == before
    assert reorganize_archive(settings, dry_run=True).nest_first
