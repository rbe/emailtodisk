"""`import`: a directory of documents becomes units (features 9, 11, 12).

Two properties carry this file. Nothing is ever written outside the archive -
the pipeline does not write into folders it does not own, which is the decision
that lets every later stage stay ignorant of where a unit came from. And a
`.md` the user brought in is an *input*, however much its name resembles
something we generate; that is feature 12, and it is decidable here only
because import records what it copied.
"""

from __future__ import annotations

import json

import pytest

from email_to_disk.acquire.importer import (
    MAX_FILES_PER_UNIT,
    plan_import,
    run_import,
)
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage, UnitKind


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "documents"
    (root / "Vorgang" / "scans").mkdir(parents=True)
    (root / "Vorgang" / "notiz.md").write_text("Notiz", encoding="utf-8")
    (root / "Vorgang" / "scans" / "seite1.txt").write_text("Seite eins", encoding="utf-8")
    (root / "rechnung.txt").write_text("1.250,00 EUR", encoding="utf-8")
    return root


def archive(tmp_path):
    return tmp_path / "archive"


def settings(tmp_path, settings_for):
    return settings_for(archive(tmp_path))


# ---------------------------------------------------------------------------
# What one unit is
# ---------------------------------------------------------------------------


def test_a_subdirectory_is_one_unit_however_many_files_it_holds(source):
    plan = plan_import(source)

    vorgang = next(u for u in plan.units if u.title == "Vorgang")
    assert {p.name for p in vorgang.files} == {"notiz.md", "seite1.txt"}


def test_a_loose_file_is_its_own_unit(source):
    """So four hundred invoices in a folder become four hundred units. The user
    expresses the intent by how they lay the input out; no flag chooses."""
    plan = plan_import(source)

    assert [u.title for u in plan.units if u.title == "rechnung"] == ["rechnung"]


def test_nesting_below_the_first_level_does_not_create_more_units(source):
    """The unit boundary is the first level under the import root. `scans/` is
    part of `Vorgang`, not a unit of its own."""
    plan = plan_import(source)

    assert "scans" not in [u.title for u in plan.units]


def test_an_oversized_directory_is_refused_rather_than_reinterpreted(tmp_path):
    """Silently turning 5000 files into one unit would produce a unit whose text
    fits no chunk budget and whose verification summary describes 5000 documents
    at once. Fail loud, and name the flag that overrides it."""
    root = tmp_path / "documents"
    (root / "everything").mkdir(parents=True)
    for i in range(6):
        (root / "everything" / f"f{i}.txt").write_text("x", encoding="utf-8")

    plan = plan_import(root, max_files=5)

    assert plan.units == []
    assert plan.refused == [("everything", 6)]


def test_the_guard_has_a_default_so_ordinary_folders_are_never_refused(source):
    assert MAX_FILES_PER_UNIT > 100
    assert plan_import(source).refused == []


# ---------------------------------------------------------------------------
# Copying, and what gets recorded
# ---------------------------------------------------------------------------


def test_import_writes_only_inside_the_archive(tmp_path, source, settings_for):
    before = {p for p in source.rglob("*")}

    run_import(settings(tmp_path, settings_for), source)

    assert {p for p in source.rglob("*")} == before, "the source directory was written to"


def test_each_unit_records_where_it_came_from(tmp_path, source, settings_for):
    run_import(settings(tmp_path, settings_for), source)

    storage = ArchiveStorage(archive(tmp_path))
    unit_dir = next(d for d in storage.list_unit_dirs() if "Vorgang" in d.name)
    metadata = json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text())

    assert metadata["kind"] == UnitKind.DOCUMENT.value
    assert metadata["register"] == "correspondence"
    assert metadata["source_path"].endswith("Vorgang")
    assert sorted(metadata["documents"]) == ["notiz.md", "seite1.txt"]


def test_a_file_mtime_is_recorded_as_a_synthesised_date(tmp_path, source, settings_for):
    """An mtime says when the bytes were last written, which is not when
    anything described inside happened. The archive already has a field meaning
    exactly 'this timestamp is ours, not the world's'."""
    run_import(settings(tmp_path, settings_for), source)

    storage = ArchiveStorage(archive(tmp_path))
    for unit_dir in storage.list_unit_dirs():
        metadata = json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text())
        assert metadata["date_synthesised"] is True


def test_a_dry_run_writes_nothing_at_all(tmp_path, source, settings_for):
    run_import(settings(tmp_path, settings_for), source, dry_run=True)

    assert not archive(tmp_path).exists() or not any(archive(tmp_path).rglob("*"))


def test_a_missing_source_is_reported_not_raised(tmp_path, settings_for, capsys):
    run_import(settings(tmp_path, settings_for), tmp_path / "nope")

    assert "not a directory" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Re-import (feature 11's open question, answered by feature 5's mechanism)
# ---------------------------------------------------------------------------


def test_importing_the_same_folder_twice_does_not_duplicate_it(
    tmp_path, source, settings_for
):
    configured = settings(tmp_path, settings_for)
    run_import(configured, source)
    first = len(ArchiveStorage(archive(tmp_path)).list_unit_dirs())

    run_import(configured, source)

    assert len(ArchiveStorage(archive(tmp_path)).list_unit_dirs()) == first


def test_changing_a_file_makes_it_a_different_unit(tmp_path, source, settings_for):
    """Identity is the bytes and the names. Editing a document produces a unit
    the archive has not seen, which is the honest answer - the alternative is
    silently keeping the stale copy."""
    configured = settings(tmp_path, settings_for)
    run_import(configured, source)
    (source / "rechnung.txt").write_text("1.999,00 EUR", encoding="utf-8")

    run_import(configured, source)

    names = [d.name for d in ArchiveStorage(archive(tmp_path)).list_unit_dirs()]
    assert len([n for n in names if "rechnung" in n]) == 2


def test_renaming_a_file_makes_it_a_different_unit(tmp_path, settings_for):
    """A folder is identified by what it holds *and* what those things are
    called: the name is part of what the user is telling us about the document."""
    root = tmp_path / "documents"
    root.mkdir()
    (root / "a.txt").write_text("same bytes", encoding="utf-8")
    configured = settings(tmp_path, settings_for)
    run_import(configured, root)

    (root / "a.txt").rename(root / "b.txt")
    run_import(configured, root)

    assert len(ArchiveStorage(archive(tmp_path)).list_unit_dirs()) == 2


# ---------------------------------------------------------------------------
# Feature 12: .md and .txt as input documents
# ---------------------------------------------------------------------------


def test_a_markdown_document_reaches_the_analysis_stage(tmp_path, source, settings_for):
    """`.md` is excluded from mailbox discovery by construction, because there a
    Markdown file really is always ours. Here it is the user's, and the record
    is what makes the difference decidable rather than guessable."""
    run_import(settings(tmp_path, settings_for), source)

    storage = ArchiveStorage(archive(tmp_path))
    unit_dir = next(d for d in storage.list_unit_dirs() if "Vorgang" in d.name)
    unit = storage.load_unit(unit_dir)

    assert "notiz.md" in unit.documents
    assert unit.documents["notiz.md"] == "Notiz"


def test_a_markdown_document_named_like_a_translation_is_still_input(
    tmp_path, settings_for
):
    """The exact shape of bug 19: `Angebot_final.md` beside `Angebot.md` matches
    the translation rule and used to be dropped without a word."""
    root = tmp_path / "documents"
    (root / "Vorgang").mkdir(parents=True)
    (root / "Vorgang" / "Angebot.md").write_text("Angebot", encoding="utf-8")
    (root / "Vorgang" / "Angebot_final.md").write_text("Angebot, final", encoding="utf-8")

    run_import(settings(tmp_path, settings_for), root)

    storage = ArchiveStorage(archive(tmp_path))
    unit = storage.load_unit(storage.list_unit_dirs()[0])

    assert set(unit.documents) == {"Angebot.md", "Angebot_final.md"}


@pytest.mark.parametrize("reserved", ["unit_summary.md", "email_summary.md"])
def test_a_document_named_like_one_of_ours_cannot_overwrite_ours(
    tmp_path, settings_for, reserved
):
    """`unique_path` resolves a collision with a file that is there; it cannot
    resolve one with a file we have not written yet. Copying a user's
    `unit_summary.md` in under its own name means the render stage destroys
    their document. The former name is reserved on the same grounds: it is
    still in ANALYSIS_OUTPUT_NAMES, so a leftover must not be a user's file."""
    root = tmp_path / "documents"
    (root / "Vorgang").mkdir(parents=True)
    (root / "Vorgang" / reserved).write_text("their notes", encoding="utf-8")
    (root / "Vorgang" / "a.txt").write_text("x", encoding="utf-8")

    run_import(settings(tmp_path, settings_for), root)

    storage = ArchiveStorage(archive(tmp_path))
    unit_dir = storage.list_unit_dirs()[0]
    names = {p.name for p in unit_dir.iterdir()}

    assert reserved not in names
    assert f"imported_{reserved}" in names
    assert (unit_dir / f"imported_{reserved}").read_text() == "their notes"


# ---------------------------------------------------------------------------
# One declared zone (DECISIONS #32 (a))
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("machine", ["Europe/Berlin", "UTC", "America/New_York"])
def test_a_file_time_is_filed_in_the_declared_zone_whatever_the_machine(
    tmp_path, settings_for, monkeypatch, machine
):
    """A file's mtime is an instant; which day it is filed under is the
    archive's declared zone, never the clock of the machine that ran the import."""
    import os
    import time
    from datetime import datetime, timezone

    documents = tmp_path / "documents"
    documents.mkdir()
    letter = documents / "brief.txt"
    letter.write_text("Spaet am Abend", encoding="utf-8")
    late = datetime(2024, 3, 13, 23, 30, tzinfo=timezone.utc).timestamp()
    os.utime(letter, (late, late))

    monkeypatch.setenv("TZ", machine)
    time.tzset()
    try:
        run_import(settings(tmp_path, settings_for), documents)
    finally:
        monkeypatch.undo()
        time.tzset()

    [unit] = ArchiveStorage(archive(tmp_path)).list_unit_dirs()
    metadata = json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))
    assert metadata["date"] == "2024-03-14T00:30:00+01:00"
    assert metadata["date_synthesised"] is True
    assert unit.parent.name == "2024-03-14"
    assert unit.name.startswith("2024-03-14_0030_")


def test_another_declared_zone_files_the_same_file_elsewhere(tmp_path, settings_for):
    import os
    from datetime import datetime, timezone

    documents = tmp_path / "documents"
    documents.mkdir()
    letter = documents / "brief.txt"
    letter.write_text("Spaet am Abend", encoding="utf-8")
    late = datetime(2024, 3, 13, 23, 30, tzinfo=timezone.utc).timestamp()
    os.utime(letter, (late, late))

    run_import(settings_for(archive(tmp_path), time_zone="America/New_York"), documents)

    [unit] = ArchiveStorage(archive(tmp_path)).list_unit_dirs()
    metadata = json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))
    assert metadata["date"] == "2024-03-13T19:30:00-04:00"
    assert unit.name.startswith("2024-03-13_1930_")
