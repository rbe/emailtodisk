"""L3: the chat and directory generators produce every shape the parsers claim.

A generator that only emitted the happy path would leave the measurement
instruments covering mail. These tests round-trip through the production
parsers, then through the real importers, so a clock format or a system note
cannot drift out of the fixture silently.
"""

from __future__ import annotations

import json

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.archive.storage import (
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)
from tests.fixtures.chat import (
    COVERAGE_SPECS,
    android_group,
    ios_one_to_one,
    parse_written,
    telegram_group_with_service_and_media,
    telegram_one_to_one_with_replies,
    twelve_hour_one_to_one,
    whatsapp_system_and_media,
    write_chat_export,
)
from tests.fixtures.directory import (
    typical_tree,
    with_generated_looking_markdown,
    write_directory,
)


def test_every_coverage_spec_round_trips_through_the_real_parser(tmp_path):
    """id: ADR-0002"""
    for spec in COVERAGE_SPECS:
        directory = write_chat_export(tmp_path / spec.name, spec)
        parsed = parse_written(directory, spec)

        assert len(parsed.messages) == len(spec.lines), spec.name
        for got, want in zip(parsed.messages, spec.lines, strict=True):
            assert got.sender == want.sender, spec.name
            assert want.text in got.text, spec.name
            assert got.sent_at.hour == want.sent_at.hour, spec.name
            assert got.attachments == want.attachments, spec.name
            assert got.reply_to == want.reply_to, spec.name


def test_ios_and_android_clocks_are_both_generated():
    """id: ADR-0002"""
    assert ios_one_to_one().clock == "ios"
    assert android_group().clock == "android"
    assert twelve_hour_one_to_one().clock == "twelve_hour"


def test_a_group_has_more_than_two_speakers():
    """id: ADR-0002"""
    assert len({line.sender for line in android_group().lines if line.sender}) == 3
    assert (
        len(
            {
                line.sender
                for line in telegram_group_with_service_and_media().lines
                if line.sender
            }
        )
        == 3
    )


def test_a_one_to_one_has_exactly_two_speakers():
    """id: ADR-0002"""
    assert {line.sender for line in ios_one_to_one().lines} == {"Anna", "Ralf"}
    assert {line.sender for line in telegram_one_to_one_with_replies().lines} == {
        "Anna",
        "Ralf",
    }


def test_system_notes_are_not_participants(tmp_path):
    """id: ADR-0002"""
    spec = whatsapp_system_and_media()
    parsed = parse_written(write_chat_export(tmp_path / spec.name, spec), spec)

    assert "" not in parsed.participants
    assert parsed.messages[0].is_system_note
    assert parsed.participants == ("Anna", "Ralf")


def test_telegram_reply_edges_are_stated(tmp_path):
    """id: ADR-0002"""
    spec = telegram_one_to_one_with_replies()
    parsed = parse_written(write_chat_export(tmp_path / spec.name, spec), spec)

    assert parsed.messages[1].reply_to == parsed.messages[0].message_id
    assert parsed.messages[1].reply_to == "message10"


def test_media_placeholders_are_on_disk(tmp_path):
    """id: ADR-0002"""
    spec = whatsapp_system_and_media()
    directory = write_chat_export(tmp_path / spec.name, spec)
    assert (directory / "IMG-0001.jpg").is_file()

    spec = telegram_group_with_service_and_media()
    directory = write_chat_export(tmp_path / spec.name, spec)
    assert (directory / "photos" / "photo_1.jpg").is_file()


def test_the_real_chat_importer_accepts_every_coverage_spec(tmp_path, settings_for):
    """id: ADR-0002"""
    archive = tmp_path / "archive"
    settings = settings_for(archive)
    for spec in COVERAGE_SPECS:
        export = write_chat_export(tmp_path / "exports" / spec.name, spec)
        run_chat_import(settings, export)

    kinds = []
    for unit_dir in ArchiveStorage(archive).list_unit_dirs():
        metadata = json.loads(
            (unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
        )
        kinds.append(metadata["kind"])
        assert metadata["kind"] == UnitKind.CHAT.value
        assert metadata["participants"], unit_dir
    assert kinds, "no chat spec produced a unit"


def test_a_directory_tree_imports_as_units(tmp_path, settings_for):
    """id: ADR-0002"""
    source = write_directory(tmp_path / "documents", typical_tree())
    settings = settings_for(tmp_path / "archive")
    run_import(settings, source)

    titles = []
    for unit_dir in ArchiveStorage(tmp_path / "archive").list_unit_dirs():
        metadata = json.loads(
            (unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
        )
        titles.append(metadata["title"])
        assert metadata["kind"] == UnitKind.DOCUMENT.value
    assert "Vorgang" in titles
    assert "rechnung" in titles


def test_an_imported_summary_markdown_is_recorded_as_a_document(tmp_path, settings_for):
    """EXT-2: the acquisition record beats the summary_* filename rule.

    id: ADR-0002
    """
    source = write_directory(tmp_path / "documents", with_generated_looking_markdown())
    settings = settings_for(tmp_path / "archive")
    run_import(settings, source)

    unit_dir = ArchiveStorage(tmp_path / "archive").list_unit_dirs()[0]
    metadata = json.loads(
        (unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )
    assert "summary_2021.md" in metadata["documents"]
