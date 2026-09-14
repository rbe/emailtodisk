"""Tests for `dedupe`.

The properties worth guarding are all refusals. This command is pointed at an
archive that took hours of inference to build, and the damage a wrong move does
is silent: a message disappears from the timeline and nothing says so.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from email_to_disk.acquire.duplicates import dedupe_mailbox, scan
from tests.fixtures import MailboxSpec, build_mailbox


@pytest.fixture
def mailbox(tmp_path: Path) -> Path:
    return build_mailbox(tmp_path / "mailbox", MailboxSpec())


def _folders(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_dir() and (p / "email.eml").is_file())


def _clone(folder: Path, new_uid: str) -> Path:
    """Copy an exported folder to a second UID - what a re-import produces."""
    name = folder.name.rsplit("_", 1)[0] + f"_{new_uid}"
    destination = folder.parent / name
    shutil.copytree(folder, destination)
    return destination


def test_a_clean_mailbox_reports_nothing(mailbox, settings_for, capsys):
    assert dedupe_mailbox(settings_for(mailbox)) == 0
    assert "No Message-ID was exported more than once" in capsys.readouterr().out


def test_finds_a_message_exported_under_two_uids(mailbox, settings_for):
    original = _folders(mailbox)[0]
    _clone(original, "9001")

    groups, scanned, without_id = scan(settings_for(mailbox))

    assert len(groups) == 1
    assert without_id == 0
    assert scanned == len(_folders(mailbox))
    assert groups[0].bodies_agree


def test_keeps_the_lowest_uid(mailbox, settings_for):
    """The earliest arrival is what existing analyses and timelines point at."""
    original = _folders(mailbox)[0]
    clone = _clone(original, "9001")

    groups, _, _ = scan(settings_for(mailbox))

    assert groups[0].keep.relative.endswith(original.name)
    assert [r.relative for r in groups[0].redundant] == [
        str(clone.relative_to(mailbox))
    ]


def test_bracketed_and_bare_ids_are_the_same_message(tmp_path, settings_for):
    """Audit ACQ-5: metadata kept brackets; the .eml parser used Compat32."""
    import json

    month = tmp_path / "2024-01"
    a = month / "2024-01-01_0900_Same_1"
    b = month / "2024-01-01_0900_Same_2"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    eml = (
        b"From: anna@example.test\n"
        b"Message-ID: <same@example.test>\n"
        b"Subject: same\n"
        b"\n"
        b"hello\n"
    )
    (a / "email.eml").write_bytes(eml)
    (b / "email.eml").write_bytes(eml)
    (a / "message_body.txt").write_text("hello", encoding="utf-8")
    (b / "message_body.txt").write_text("hello", encoding="utf-8")
    (a / "unit_metadata.json").write_text(
        json.dumps({"message_id": "same@example.test"}), encoding="utf-8"
    )
    (b / "unit_metadata.json").write_text(
        json.dumps({"message_id": "<same@example.test>"}), encoding="utf-8"
    )

    groups, scanned, without_id = scan(settings_for(tmp_path))

    assert scanned == 2
    assert without_id == 0
    assert len(groups) == 1
    assert groups[0].message_id == "same@example.test"
    assert groups[0].bodies_agree


def test_dry_run_moves_nothing(mailbox, settings_for, capsys):
    original = _folders(mailbox)[0]
    clone = _clone(original, "9001")
    before = {p for p in mailbox.rglob("*")}

    dedupe_mailbox(settings_for(mailbox), apply=False)

    assert {p for p in mailbox.rglob("*")} == before
    assert clone.is_dir()
    assert "Dry run" in capsys.readouterr().out


def test_apply_moves_the_extra_aside_without_deleting_it(mailbox, settings_for):
    original = _folders(mailbox)[0]
    clone = _clone(original, "9001")

    dedupe_mailbox(settings_for(mailbox), apply=True)

    assert original.is_dir(), "the survivor must stay exactly where it was"
    assert not clone.exists(), "the redundant copy should have moved"
    moved = list(mailbox.glob(".superseded-*/**/email.eml"))
    assert moved, "nothing was deleted - it must be findable under .superseded-"


def test_a_shared_message_id_with_different_bodies_is_never_touched(mailbox, settings_for, capsys):
    """A Message-ID is forgeable and some mailers reuse them. Acting on the
    header alone would destroy a real message on the strength of a string."""
    original = _folders(mailbox)[0]
    clone = _clone(original, "9001")
    (clone / "message_body.txt").write_text("entirely different text", encoding="utf-8")

    groups, _, _ = scan(settings_for(mailbox))
    assert len(groups) == 1
    assert not groups[0].bodies_agree

    dedupe_mailbox(settings_for(mailbox), apply=True)

    assert clone.is_dir(), "a body conflict must survive --apply"
    out = capsys.readouterr().out
    assert "DIFFER" in out and "Left untouched" in out


def test_applying_twice_is_a_no_op(mailbox, settings_for):
    original = _folders(mailbox)[0]
    _clone(original, "9001")

    dedupe_mailbox(settings_for(mailbox), apply=True)
    survivors = _folders(mailbox)
    dedupe_mailbox(settings_for(mailbox), apply=True)

    assert _folders(mailbox) == survivors


def test_superseded_folders_leave_the_pipeline(mailbox, settings_for):
    """Hidden directories are skipped by list_unit_dirs, so the moved copy
    stops being analysed and stops being counted twice in the timeline."""
    from email_to_disk.archive.storage import ArchiveStorage

    original = _folders(mailbox)[0]
    _clone(original, "9001")
    before = len(ArchiveStorage(mailbox).list_unit_dirs())

    dedupe_mailbox(settings_for(mailbox), apply=True)

    assert len(ArchiveStorage(mailbox).list_unit_dirs()) == before - 1


def test_a_relative_output_dir_works(mailbox, settings_for, monkeypatch):
    """list_unit_dirs returns absolute paths; the reported names are relative
    to the mailbox root. Getting that pairing wrong broke every real run while
    the unit tests stayed green."""
    monkeypatch.chdir(mailbox.parent)
    original = _folders(mailbox)[0]
    _clone(original, "9001")

    groups, _, _ = scan(settings_for(Path(mailbox.name)))

    assert len(groups) == 1
    assert not Path(groups[0].keep.relative).is_absolute()
