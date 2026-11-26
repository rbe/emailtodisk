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
from email_to_disk.archive.identity import digest_file
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    render_manifest,
)
from email_to_disk.archive.storage import (
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)

LINKS_LINE = "Skipping {count} symlink(s): import-files follows no symlink."


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "documents"
    (root / "Vorgang" / "scans").mkdir(parents=True)
    (root / "Vorgang" / "notiz.md").write_text("Notiz", encoding="utf-8")
    (root / "Vorgang" / "scans" / "seite1.txt").write_text(
        "Seite eins", encoding="utf-8"
    )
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
    """id: ADR-0005"""
    plan = plan_import(source)

    vorgang = next(u for u in plan.units if u.title == "Vorgang")
    assert {p.name for p in vorgang.files} == {"notiz.md", "seite1.txt"}


def test_a_loose_file_is_its_own_unit(source):
    """So four hundred invoices in a folder become four hundred units. The user
    expresses the intent by how they lay the input out; no flag chooses.

    id: ADR-0005
    """
    plan = plan_import(source)

    assert [u.title for u in plan.units if u.title == "rechnung"] == ["rechnung"]


def test_nesting_below_the_first_level_does_not_create_more_units(source):
    """The unit boundary is the first level under the import root. `scans/` is
    part of `Vorgang`, not a unit of its own.

    id: ADR-0005
    """
    plan = plan_import(source)

    assert "scans" not in [u.title for u in plan.units]


def test_an_oversized_directory_is_refused_rather_than_reinterpreted(tmp_path):
    """Silently turning 5000 files into one unit would produce a unit whose text
    fits no chunk budget and whose verification summary describes 5000 documents
    at once. Fail loud, and name the flag that overrides it.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    (root / "everything").mkdir(parents=True)
    for i in range(6):
        (root / "everything" / f"f{i}.txt").write_text("x", encoding="utf-8")

    plan = plan_import(root, max_files=5)

    assert plan.units == []
    assert plan.refused == [("everything", 6)]


def test_the_guard_has_a_default_so_ordinary_folders_are_never_refused(source):
    """id: ADR-0005"""
    assert MAX_FILES_PER_UNIT > 100
    assert plan_import(source).refused == []


# ---------------------------------------------------------------------------
# What a unit holds: hidden directories and links (bugs 95 and 96)
# ---------------------------------------------------------------------------


def unit_metadata(unit_dir):
    return json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def test_a_hidden_directory_inside_a_unit_is_not_imported(tmp_path, settings_for):
    """A file under `.git/` has an ordinary name of its own, so refusing a
    dotfile by its name let it through. A hidden directory is nobody's document
    either, at any depth (bug 95).

    id: ADR-0005
    """
    root = tmp_path / "documents"
    (root / "lease" / ".git").mkdir(parents=True)
    (root / "lease" / "letter.txt").write_text("Dear tenant", encoding="utf-8")
    (root / "lease" / ".git" / "config").write_text("[core]", encoding="utf-8")

    [unit] = plan_import(root).units
    assert [p.name for p in unit.files] == ["letter.txt"]

    run_import(settings(tmp_path, settings_for), root)

    [unit_dir] = ArchiveStorage(archive(tmp_path)).list_unit_dirs()
    assert unit_metadata(unit_dir)["documents"] == ["letter.txt"]
    assert sorted(p.name for p in unit_dir.iterdir()) == [
        "letter.txt",
        UNIT_METADATA_FILENAME,
    ]


def test_a_hidden_directory_does_not_count_against_the_size_guard(tmp_path):
    """The consequence the operator saw: a `.venv` inside their folder made the
    size guard refuse it for files that were never theirs.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    (root / "project" / ".venv" / "lib").mkdir(parents=True)
    (root / "project" / "letter.txt").write_text("Dear tenant", encoding="utf-8")
    for i in range(6):
        (root / "project" / ".venv" / "lib" / f"m{i}.py").write_text(
            "x", encoding="utf-8"
        )

    plan = plan_import(root, max_files=5)

    assert plan.refused == []
    assert [p.name for p in plan.units[0].files] == ["letter.txt"]


def test_a_subdirectory_that_is_not_hidden_still_comes_in(tmp_path, settings_for):
    """id: ADR-0005"""
    root = tmp_path / "documents"
    (root / "lease" / "drafts").mkdir(parents=True)
    (root / "lease" / "drafts" / "letter.txt").write_text("Draft", encoding="utf-8")

    run_import(settings(tmp_path, settings_for), root)

    [unit_dir] = ArchiveStorage(archive(tmp_path)).list_unit_dirs()
    assert unit_metadata(unit_dir)["documents"] == ["letter.txt"]
    assert (unit_dir / "letter.txt").read_text(encoding="utf-8") == "Draft"


def test_a_sidecar_the_folder_claims_stays_out_at_any_depth(tmp_path):
    """Pointing import-files at a previous archive must not re-ingest its own
    sidecars: each directory's `.sidecars.json` is read for that directory.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    scans = root / "earlier" / "scans"
    scans.mkdir(parents=True)
    for directory, name in ((root / "earlier", "brief.pdf"), (scans, "seite1.pdf")):
        (directory / name).write_bytes(b"%PDF")
        (directory / f"{name}.md").write_text("converted", encoding="utf-8")
        (directory / SIDECAR_MANIFEST_NAME).write_text(
            render_manifest(
                {f"{name}.md": SidecarRecord(source_file=name, status="converted")}
            ),
            encoding="utf-8",
        )

    [unit] = plan_import(root).units

    assert [p.name for p in unit.files] == ["brief.pdf", "seite1.pdf"]


@pytest.fixture
def outside(tmp_path):
    """A folder beside the one the operator named, holding something private."""
    folder = tmp_path / "outside"
    folder.mkdir()
    (folder / "private.txt").write_text("not for the archive", encoding="utf-8")
    return folder


def test_a_symlink_inside_a_unit_is_left_out_and_counted(
    tmp_path, settings_for, outside, capsys
):
    """`is_file()` and `copy2` follow a link, so a link imported a file from
    anywhere under the link's name, with no trace of where it came from (bug 96).

    id: ADR-0005
    """
    root = tmp_path / "documents"
    (root / "lease").mkdir(parents=True)
    (root / "lease" / "letter.txt").write_text("Dear tenant", encoding="utf-8")
    (root / "lease" / "notes.txt").symlink_to(outside / "private.txt")

    plan = plan_import(root)
    [unit] = plan.units
    assert [p.name for p in unit.files] == ["letter.txt"]
    assert plan.links == ["lease/notes.txt"]

    run_import(settings(tmp_path, settings_for), root)

    assert LINKS_LINE.format(count=1) in capsys.readouterr().out
    [unit_dir] = ArchiveStorage(archive(tmp_path)).list_unit_dirs()
    assert unit_metadata(unit_dir)["documents"] == ["letter.txt"]
    assert not any(
        path.read_text(encoding="utf-8") == "not for the archive"
        for path in archive(tmp_path).rglob("*")
        if path.is_file()
    )


def test_a_symlinked_directory_is_not_followed_at_any_depth(
    tmp_path, settings_for, outside, capsys
):
    """`plan_import` asked `entry.is_dir()`, which follows a link, so a linked
    folder at the top became a unit of whatever it pointed at.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    (root / "lease").mkdir(parents=True)
    (root / "lease" / "letter.txt").write_text("Dear tenant", encoding="utf-8")
    (root / "lease" / "more").symlink_to(outside, target_is_directory=True)
    (root / "elsewhere").symlink_to(outside, target_is_directory=True)
    (root / "private.txt").symlink_to(outside / "private.txt")

    plan = plan_import(root)

    assert [u.title for u in plan.units] == ["lease"]
    assert [p.name for p in plan.units[0].files] == ["letter.txt"]
    assert sorted(plan.links) == ["elsewhere", "lease/more", "private.txt"]

    run_import(settings(tmp_path, settings_for), root)

    assert LINKS_LINE.format(count=3) in capsys.readouterr().out
    assert len(ArchiveStorage(archive(tmp_path)).list_unit_dirs()) == 1


def test_a_folder_of_nothing_but_links_says_so(tmp_path, settings_for, outside, capsys):
    """Not "holds no documents": it holds something, and the operator is told
    what was left out and why.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    root.mkdir()
    (root / "elsewhere").symlink_to(outside, target_is_directory=True)

    plan = run_import(settings(tmp_path, settings_for), root)

    out = capsys.readouterr().out
    assert plan.units == []
    assert LINKS_LINE.format(count=1) in out
    assert "holds no documents" not in out


def test_a_hidden_link_is_passed_over_like_any_hidden_entry(tmp_path):
    """An editor's lock file (`.#letter.txt`) is a symlink. It is hidden, so it
    is nobody's document and not worth a warning.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    (root / "lease").mkdir(parents=True)
    (root / "lease" / "letter.txt").write_text("Dear tenant", encoding="utf-8")
    (root / "lease" / ".#letter.txt").symlink_to("user@host.1234")

    plan = plan_import(root)

    assert [p.name for p in plan.units[0].files] == ["letter.txt"]
    assert plan.links == []


# ---------------------------------------------------------------------------
# Copying, and what gets recorded
# ---------------------------------------------------------------------------


def test_import_writes_only_inside_the_archive(tmp_path, source, settings_for):
    """id: ADR-0005"""
    before = {p for p in source.rglob("*")}

    run_import(settings(tmp_path, settings_for), source)

    assert {p for p in source.rglob("*")} == before, (
        "the source directory was written to"
    )


def test_each_unit_records_where_it_came_from(tmp_path, source, settings_for):
    """id: ADR-0005"""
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
    exactly 'this timestamp is ours, not the world's'.

    id: ADR-0005
    """
    run_import(settings(tmp_path, settings_for), source)

    storage = ArchiveStorage(archive(tmp_path))
    for unit_dir in storage.list_unit_dirs():
        metadata = json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text())
        assert metadata["date_synthesised"] is True


def test_a_dry_run_writes_nothing_at_all(tmp_path, source, settings_for):
    """id: ADR-0005"""
    run_import(settings(tmp_path, settings_for), source, dry_run=True)

    assert not archive(tmp_path).exists() or not any(archive(tmp_path).rglob("*"))


def test_a_missing_source_is_reported_not_raised(tmp_path, settings_for, capsys):
    """id: ADR-0005"""
    run_import(settings(tmp_path, settings_for), tmp_path / "nope")

    assert "not a directory" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Re-import (feature 11's open question, answered by feature 5's mechanism)
# ---------------------------------------------------------------------------


def test_importing_the_same_folder_twice_does_not_duplicate_it(
    tmp_path, source, settings_for
):
    """id: ADR-0005"""
    configured = settings(tmp_path, settings_for)
    run_import(configured, source)
    first = len(ArchiveStorage(archive(tmp_path)).list_unit_dirs())

    run_import(configured, source)

    assert len(ArchiveStorage(archive(tmp_path)).list_unit_dirs()) == first


def test_changing_a_file_makes_it_a_different_unit(tmp_path, source, settings_for):
    """Identity is the bytes and the names. Editing a document produces a unit
    the archive has not seen, which is the honest answer - the alternative is
    silently keeping the stale copy.

    id: ADR-0005
    """
    configured = settings(tmp_path, settings_for)
    run_import(configured, source)
    (source / "rechnung.txt").write_text("1.999,00 EUR", encoding="utf-8")

    run_import(configured, source)

    names = [d.name for d in ArchiveStorage(archive(tmp_path)).list_unit_dirs()]
    assert len([n for n in names if "rechnung" in n]) == 2


def test_renaming_a_file_makes_it_a_different_unit(tmp_path, settings_for):
    """A folder is identified by what it holds *and* what those things are
    called: the name is part of what the user is telling us about the document.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    root.mkdir()
    (root / "a.txt").write_text("same bytes", encoding="utf-8")
    configured = settings(tmp_path, settings_for)
    run_import(configured, root)

    (root / "a.txt").rename(root / "b.txt")
    run_import(configured, root)

    assert len(ArchiveStorage(archive(tmp_path)).list_unit_dirs()) == 2


# ---------------------------------------------------------------------------
# Identity when two files of a unit share a name (RC12)
# ---------------------------------------------------------------------------

#: Computed by the importer before RC12 was fixed, from the bytes written in
#: the test below. Each unit's files have distinct names, so its identity and
#: `document_digests` must stay exactly these: a different value would import
#: every unit of an existing archive a second time.
ANLAGE = "26a6a0ecdb31408b113ebb395b0cf09ae4be43d4c65e9720640539e7c483a38c"
BRIEF = "b9fe329d8aa50ede5f0c1cf25011ea86826f7869c6ae0c3a76a14da2fc5eb91f"
SEITE = "7a783a15525c97f89eed15da9bb1ea677aabe7c185b5f77032c7d4c99b063eee"
RECHNUNG = "27000d95ecb3c5e2cdfb9a728c1f1e6568a7fefbfdd911f6b093291325273926"
IDENTITY_BEFORE_RC12 = {
    "Flach": (
        "sha256:c162499ab8349310058b213bc32a6877adbb631e1b8076ce679cc1e32d37024d",
        [("anlage.txt", ANLAGE), ("brief.txt", BRIEF)],
    ),
    "Vorgang": (
        "sha256:4f4f607c0a57638ef8cc58ad901cb312849ee0f9bdf586c8ca1c002c6358995e",
        [("anlage.txt", ANLAGE), ("brief.txt", BRIEF), ("seite1.txt", SEITE)],
    ),
    "rechnung": (
        "sha256:3ed729bbd48045722f8db1ef0297c2c8a0218e12b199e0b0a6ba35577499a6e4",
        [("rechnung.txt", RECHNUNG)],
    ),
}


def test_a_unit_whose_names_are_distinct_keeps_the_identity_it_had(
    tmp_path, settings_for
):
    """The no-fork guarantee. Only a file whose name another file of the unit
    shares changes key; a flat folder, a nested one with distinct names and a
    loose file are identified exactly as before.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    (root / "Vorgang" / "scans").mkdir(parents=True)
    (root / "Flach").mkdir()
    for unit in ("Flach", "Vorgang"):
        (root / unit / "brief.txt").write_text(
            "Sehr geehrte Damen und Herren,", encoding="utf-8"
        )
        (root / unit / "anlage.txt").write_text("Anlage 1", encoding="utf-8")
    (root / "Vorgang" / "scans" / "seite1.txt").write_text(
        "Seite eins", encoding="utf-8"
    )
    (root / "rechnung.txt").write_text("1.250,00 EUR", encoding="utf-8")

    run_import(settings(tmp_path, settings_for), root)

    recorded = {
        metadata["title"]: metadata
        for metadata in map(
            unit_metadata, ArchiveStorage(archive(tmp_path)).list_unit_dirs()
        )
    }
    assert set(recorded) == set(IDENTITY_BEFORE_RC12)
    for title, (identity, digests) in IDENTITY_BEFORE_RC12.items():
        assert recorded[title]["message_identity"] == identity
        assert recorded[title]["content_digest"] == identity[len("sha256:") :]
        assert list(recorded[title]["document_digests"].items()) == digests


@pytest.fixture
def two_of_one_name(tmp_path):
    """`2023/Bescheid.pdf` and `2024/Bescheid.pdf` in one unit, beside a file
    whose name nothing else in the unit shares."""
    root = tmp_path / "documents"
    for year in ("2023", "2024"):
        (root / "Bescheide" / year).mkdir(parents=True)
        (root / "Bescheide" / year / "Bescheid.pdf").write_bytes(
            f"Bescheid {year}".encode()
        )
    (root / "Bescheide" / "deckblatt.txt").write_text("Deckblatt", encoding="utf-8")
    return root


@pytest.mark.parametrize("year", ["2023", "2024"])
def test_replacing_either_of_two_same_named_files_is_a_new_unit(
    tmp_path, settings_for, two_of_one_name, capsys, year
):
    """Keyed by basename, the two collapsed into one entry: one file's bytes
    were missing from the identity, and replacing it reported "Already
    imported" while the archive kept the stale copy.

    id: ADR-0005
    """
    configured = settings(tmp_path, settings_for)
    run_import(configured, two_of_one_name)
    (two_of_one_name / "Bescheide" / year / "Bescheid.pdf").write_bytes(b"replaced")
    capsys.readouterr()

    run_import(configured, two_of_one_name)

    assert "Already imported" not in capsys.readouterr().out
    assert len(ArchiveStorage(archive(tmp_path)).list_unit_dirs()) == 2


def test_each_of_two_same_named_files_has_its_own_digest(
    tmp_path, settings_for, two_of_one_name
):
    """One `document_digests` entry per copied file, in the order of
    `documents`: a colliding file is keyed by its path inside the unit's source
    folder, and the copy beside it in `documents` is the name it was filed
    under (`unique_path` numbers the second one).

    id: ADR-0005
    """
    run_import(settings(tmp_path, settings_for), two_of_one_name)

    [unit_dir] = ArchiveStorage(archive(tmp_path)).list_unit_dirs()
    metadata = unit_metadata(unit_dir)
    assert metadata["documents"] == ["Bescheid.pdf", "Bescheid_2.pdf", "deckblatt.txt"]
    assert list(metadata["document_digests"]) == [
        "2023/Bescheid.pdf",
        "2024/Bescheid.pdf",
        "deckblatt.txt",
    ]
    for copied, key in zip(metadata["documents"], metadata["document_digests"]):
        assert digest_file(unit_dir / copied) == metadata["document_digests"][key]


# ---------------------------------------------------------------------------
# Feature 12: .md and .txt as input documents
# ---------------------------------------------------------------------------


def test_a_markdown_document_reaches_the_analysis_stage(tmp_path, source, settings_for):
    """`.md` is excluded from mailbox discovery by construction, because there a
    Markdown file really is always ours. Here it is the user's, and the record
    is what makes the difference decidable rather than guessable.

    id: ADR-0005
    """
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
    the translation rule and used to be dropped without a word.

    id: ADR-0005
    """
    root = tmp_path / "documents"
    (root / "Vorgang").mkdir(parents=True)
    (root / "Vorgang" / "Angebot.md").write_text("Angebot", encoding="utf-8")
    (root / "Vorgang" / "Angebot_final.md").write_text(
        "Angebot, final", encoding="utf-8"
    )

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
    still in ANALYSIS_OUTPUT_NAMES, so a leftover must not be a user's file.

    id: ADR-0005
    """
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
    archive's declared zone, never the clock of the machine that ran the import.

    id: ADR-0005
    """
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
    """id: ADR-0005"""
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
