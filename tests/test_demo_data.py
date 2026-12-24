"""The demo data of `make demo-data`: an invented archive that every page can show."""

import sqlite3
from datetime import date

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.analysis import store
from email_to_disk.index.schema import index_path
from email_to_disk.settings import PipelineSettings
from tests.fixtures.demo_data import (
    CONFIG_NAME,
    DEMO_MARKER_FILE,
    NotADemoFolder,
    write_demo_data,
)
from tests.fixtures.demo_story import OWNER, DemoStory

TODAY = date(2026, 3, 2)


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    folder = tmp_path_factory.mktemp("world") / "demo"
    storage = write_demo_data(folder, TODAY)
    return folder, storage


def _settings(folder):
    return PipelineSettings.resolve(
        config_file=folder / CONFIG_NAME,
        env={},
        overrides={"output_dir": str(folder / "orgme" / "emailtodisk")},
    )


def _rows(folder, query):
    with sqlite3.connect(index_path(folder / "orgme" / "emailtodisk")) as conn:
        return conn.execute(query).fetchall()


def test_demo_quotes_are_all_verified_and_no_date_contradicts_its_quote(demo):
    """id: ADR-0002"""
    _folder, storage = demo
    analyses = [store.load(unit) for unit in storage.list_unit_dirs()]
    records = [
        record
        for analysis in analyses
        if analysis
        for record in (*analysis.events, *analysis.action_items)
    ]
    planned = [r for reading in DemoStory(TODAY).readings() for r in reading.records]
    assert len(records) == len(planned) + sum(1 for r in planned if r.task)
    assert [r.source.quote for r in records if not r.verified] == []
    events = [event for analysis in analyses if analysis for event in analysis.events]
    assert [e.source.quote for e in events if e.date_check == "contradicted"] == []


def test_demo_archive_leaves_units_for_a_model_run(demo):
    """id: ADR-0002"""
    _folder, storage = demo
    open_units = [u for u in storage.list_unit_dirs() if store.load(u) is None]
    assert len(open_units) == 4


def test_demo_people_file_adds_a_first_name_to_a_mail_address(demo):
    """id: ADR-0002"""
    folder, _storage = demo
    names = _rows(
        folder,
        "select p.display_name from people p join aliases a on a.person_id = p.id "
        "where a.value = 'Mia' and a.evidence = 'manual'",
    )
    assert names == [("Mia Sommer",)]


def test_demo_config_names_the_owner_and_the_speech_model(demo):
    """id: ADR-0006"""
    folder, _storage = demo
    settings = _settings(folder)
    assert settings.archive_owner_addresses == (OWNER,)
    assert settings.extraction.asr_model.startswith("hf:")


def test_demo_files_import_into_the_demo_archive(tmp_path):
    """id: ADR-0002"""
    folder = tmp_path / "demo"
    storage = write_demo_data(folder, TODAY)
    before = len(storage.list_unit_dirs())
    sources = folder / "to-import" / "emailtodisk"
    settings = _settings(folder)
    run_import(settings, sources / "Dokumente")
    run_chat_import(settings, sources / "WhatsApp Chat - Tom Berger")
    created = storage.list_unit_dirs()
    assert len(created) == before + 4
    voices = [path for unit in created for path in unit.glob("*.opus")]
    assert len(voices) == 1


def test_demo_run_replaces_only_the_folders_of_emailtodisk(tmp_path):
    """id: ADR-0002"""
    folder = tmp_path / "demo"
    write_demo_data(folder, TODAY)
    journal = folder / "orgme" / "journal.md"
    journal.write_text("OrgMe", encoding="utf-8")
    added = folder / "orgme" / "emailtodisk" / "added.txt"
    added.touch()
    write_demo_data(folder, TODAY)
    assert journal.is_file()
    assert not added.exists()


def test_demo_folder_without_the_marker_stays_unchanged(tmp_path):
    """id: ADR-0002"""
    folder = tmp_path / "own"
    archive = folder / "orgme" / "emailtodisk"
    archive.mkdir(parents=True)
    (archive / "mail.eml").write_text("mine", encoding="utf-8")
    with pytest.raises(NotADemoFolder):
        write_demo_data(folder, TODAY)
    assert not (folder / DEMO_MARKER_FILE).exists()
    assert [path.name for path in archive.iterdir()] == ["mail.eml"]
