"""A file that cannot be read or copied costs an import one unit, and leaves no half of it."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import shutil

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.archive.storage import ArchiveStorage
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export
from tests.import_job import ended_job, started_import

PICTURE = "00000002-PHOTO-2024-03-12-10-00-00.jpg"


@pytest.fixture
def root(tmp_path) -> Path:
    return tmp_path / "archive"


@pytest.fixture
def documents(tmp_path, import_folder) -> Path:
    folder = tmp_path / "Scans"
    folder.mkdir()
    for name in ("a", "b", "c"):
        (folder / f"{name}.txt").write_text(f"Example text {name}.", encoding="utf-8")
    return folder


@pytest.fixture
def disk(monkeypatch):
    """A disk that stops in the middle of each file whose name is in the answer."""
    damaged: set[str] = set()
    copy = shutil.copy2

    def copy_or_stop(source, target, **options):
        if Path(source).name in damaged:
            Path(target).write_bytes(Path(source).read_bytes()[:3])
            raise OSError(5, "Input/output error", str(source))
        return copy(source, target, **options)

    monkeypatch.setattr(shutil, "copy2", copy_or_stop)
    return damaged


def unit_files(root: Path, pattern: str) -> set[str]:
    return {path.name for path in root.rglob(pattern)}


def test_a_document_that_cannot_be_copied_is_named_and_leaves_no_folder(
    root, documents, settings_for, disk, capsys
):
    """id: ADR-0005"""
    disk.add("b.txt")

    plan = run_import(settings_for(root), str(documents))

    assert len(plan.created) == 2 and len(plan.failed) == 1
    assert unit_files(root, "*.txt") == {"a.txt", "c.txt"}
    assert len(ArchiveStorage(root).list_unit_dirs()) == 2
    out = capsys.readouterr().out
    assert "❌ Could not import b: Input/output error (b.txt)\n" in out
    assert "Imported 2, skipped 0 already present, 0 refused, 1 failed." in out
    assert str(documents) not in out.split("Could not import", 1)[1].split("\n", 1)[0]

    disk.clear()
    again = run_import(settings_for(root), str(documents))

    assert len(again.created) == 1 and again.failed == []
    assert unit_files(root, "*.txt") == {"a.txt", "b.txt", "c.txt"}


def test_an_import_job_fails_when_no_document_could_be_stored(
    root, documents, settings_for, disk
):
    """id: ADR-2026-12-22-yzx"""
    root.mkdir()
    disk.update({"a.txt", "b.txt", "c.txt"})
    payload = {"kind": "files", "source": str(documents)}

    job = ended_job(root, started_import(root, payload, settings_for(root)))

    assert job["state"] == "failed"
    assert "0 units were imported. 3 could not be read or stored" in job["error"]


DAY = datetime(2024, 3, 11, 10, 0)


def export(folder: Path, *, picture: bool, files: tuple[str, ...] = (PICTURE,)) -> Path:
    """Three bursts on three days; the third one can end with a picture.

    The first two are long enough to say which conversation this is.
    """
    lines = [
        ChatLine(DAY + timedelta(days=day, minutes=minute), "Anna", f"Hallo {minute}")
        for day in range(3)
        for minute in range(15)
    ]
    if picture:
        last = lines[-1].sent_at + timedelta(minutes=1)
        lines.append(ChatLine(last, "Anna", "", attachments=files))
    spec = ChatExportSpec("WhatsApp Anna", "whatsapp", tuple(lines), "ios")
    return write_chat_export(folder, spec)


def bodies(root: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in root.rglob("message_body.txt")}


def test_a_chat_burst_whose_file_cannot_be_copied_is_tried_again_by_the_next_import(
    root, tmp_path, settings_for, disk, capsys
):
    """id: ADR-0005"""
    chat = export(tmp_path / "export", picture=True)
    disk.add(PICTURE)

    report = run_chat_import(settings_for(root), chat)

    assert (report.imported, report.failed) == (2, 1)
    assert len(ArchiveStorage(root).list_unit_dirs()) == 2
    assert unit_files(root, "*.jpg") == set()
    out = capsys.readouterr().out
    assert f"❌ Could not import segment 3: Input/output error ({PICTURE})\n" in out
    assert "1 burst(s) failed and were not written." in out

    disk.clear()
    again = run_chat_import(settings_for(root), chat)

    assert (again.imported, again.already_present, again.failed) == (1, 2, 0)
    assert unit_files(root, "*.jpg") == {PICTURE}


def test_a_stored_chat_burst_stays_as_it_was_when_its_new_file_cannot_be_copied(
    root, tmp_path, settings_for, disk
):
    """The next refresh still sees that the messages changed.

    id: ADR-0005
    """
    run_chat_import(settings_for(root), export(tmp_path / "export", picture=False))
    before = bodies(root)
    chat = export(tmp_path / "export", picture=True)
    disk.add(PICTURE)

    report = run_chat_import(settings_for(root), chat, refresh=True)

    assert report.failed == 1
    assert bodies(root) == before
    assert unit_files(root, "*.jpg") == set()

    disk.clear()
    again = run_chat_import(settings_for(root), chat, refresh=True)

    assert (again.refreshed, again.failed) == (1, 0)
    assert unit_files(root, "*.jpg") == {PICTURE}


def test_a_reparse_stops_at_a_burst_it_cannot_replace(
    root, tmp_path, settings_for, disk
):
    """What the new parse lacks is moved aside at its end, so no part may be missing.

    id: ADR-0005
    """
    run_chat_import(settings_for(root), export(tmp_path / "export", picture=False))
    before = bodies(root)
    chat = export(tmp_path / "export", picture=True)
    disk.add(PICTURE)

    with pytest.raises(OSError):
        run_chat_import(settings_for(root), chat, refresh=True, reparse=True)

    assert bodies(root) == before


def test_an_import_job_with_one_failed_part_is_no_success(
    root, documents, settings_for, disk
):
    """id: ADR-2026-12-22-yzx"""
    root.mkdir()
    disk.add("b.txt")
    payload = {"kind": "files", "source": str(documents)}

    job = ended_job(root, started_import(root, payload, settings_for(root)))

    assert job["state"] == "failed"
    assert "2 units were imported. 1 could not be read or stored" in job["error"]
    assert unit_files(root, "*.txt") == {"a.txt", "c.txt"}


def test_a_chat_import_job_names_its_failed_bursts(
    root, tmp_path, import_folder, settings_for, disk
):
    """id: ADR-2026-12-22-yzx"""
    root.mkdir()
    chat = export(tmp_path / "export", picture=True)
    disk.add(PICTURE)
    payload = {"kind": "chat", "source": str(chat)}

    job = ended_job(root, started_import(root, payload, settings_for(root)))

    assert job["state"] == "failed"
    assert "2 units were imported. 1 could not be read or stored" in job["error"]


def test_a_new_file_of_a_stored_burst_goes_when_the_next_one_cannot_be_copied(
    root, tmp_path, settings_for, disk
):
    """``convert`` would read it into a unit whose messages do not name it.

    id: ADR-0005
    """
    run_chat_import(settings_for(root), export(tmp_path / "export", picture=False))
    before = bodies(root)
    first = "00000001-PHOTO-2024-03-12-09-59-00.jpg"
    chat = export(tmp_path / "export", picture=True, files=(first, PICTURE))
    disk.add(PICTURE)

    report = run_chat_import(settings_for(root), chat, refresh=True)

    assert report.failed == 1
    assert bodies(root) == before
    assert unit_files(root, "*.jpg") == set()


@pytest.mark.parametrize("name", ["message_body.txt", "unit_metadata.json"])
def test_a_chat_file_with_a_name_of_the_archive_is_kept_under_another_name(
    root, tmp_path, settings_for, name
):
    """id: ADR-0005"""
    chat = export(tmp_path / "export", picture=True, files=(name,))
    content = next(chat.rglob(name) if chat.is_dir() else chat.parent.rglob(name))

    run_chat_import(settings_for(root), chat)

    stem, suffix = name.rsplit(".", 1)
    (kept,) = root.rglob(f"{stem}_2.{suffix}")
    assert kept.read_bytes() == content.read_bytes()
    assert "Hallo 1" in next(iter(bodies(root).values())).decode("utf-8")
