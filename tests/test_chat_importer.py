"""`import-chat`: a conversation export becomes analysis units (feature 13).

Two properties carry this file. A segment must be a **real document**, because
`verify_analysis` checks every quote against a filename-to-text mapping and a
segment that only ever existed in memory makes every quote in a chat analysis
fail for the wrong reason. And the silence threshold must be **frozen**, or a
later import re-segments history and orphans analyses already paid for.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from email_to_disk.acquire.chat.importer import (
    CHAT_STATE_FILENAME,
    read_conversation,
    run_chat_import,
)
from email_to_disk.acquire.chat.segmentation import adaptive_threshold
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)

START = datetime(2024, 3, 12, 9, 0)


def whatsapp_export(directory, bursts=3, per_burst=6, gap_hours=9):
    directory.mkdir(parents=True, exist_ok=True)
    stamp = START
    lines = []
    for burst in range(bursts):
        for i in range(per_burst):
            who = "Anna" if i % 2 == 0 else "Ralf"
            lines.append(f"[{stamp:%d.%m.%Y, %H:%M:%S}] {who}: Nachricht {burst}-{i}")
            stamp += timedelta(minutes=4)
        stamp += timedelta(hours=gap_hours)
    (directory / "_chat.txt").write_text("\n".join(lines), encoding="utf-8")
    return directory


def archive(tmp_path):
    return ArchiveStorage(tmp_path / "box")


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "box")


# ---------------------------------------------------------------------------
# Recognising an export
# ---------------------------------------------------------------------------


class TestRecognisingAnExport:
    def test_a_whatsapp_directory_is_recognised(self, tmp_path):
        """id: ADR-0005"""
        conversation = read_conversation(whatsapp_export(tmp_path / "chat"))

        assert conversation is not None
        assert conversation.participants == ("Anna", "Ralf")

    def test_a_telegram_directory_is_recognised(self, tmp_path):
        """id: ADR-0005"""
        directory = tmp_path / "tg"
        directory.mkdir()
        (directory / "messages.html").write_text(
            '<div class="message default clearfix"><div class="body">'
            '<div class="pull_right date details" title="12.03.2024 14:32:11 UTC+01:00">x</div>'
            '<div class="from_name">Anna</div><div class="text">hallo</div></div></div>',
            encoding="utf-8",
        )

        assert read_conversation(directory).messages[0].sender == "Anna"

    def test_something_that_is_neither_is_refused_rather_than_guessed(self, tmp_path):
        """id: ADR-0005"""
        (tmp_path / "notes").mkdir()
        (tmp_path / "notes" / "readme.md").write_text("nope", encoding="utf-8")

        assert read_conversation(tmp_path / "notes") is None


# ---------------------------------------------------------------------------
# What lands in the archive
# ---------------------------------------------------------------------------


class TestMaterialisedSegments:
    def test_each_segment_becomes_a_unit_the_analysis_stage_can_read(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        run_chat_import(settings, whatsapp_export(tmp_path / "chat"))

        storage = archive(tmp_path)
        units = storage.list_unit_dirs()

        assert len(units) == 3
        for unit_dir in units:
            unit = storage.load_unit(unit_dir)
            assert unit is not None
            assert unit.kind is UnitKind.CHAT

    def test_the_segment_text_is_on_disk_so_a_quote_can_be_verified(
        self, tmp_path, settings
    ):
        """The constraint, not a detail: a record citing a segment that only
        existed in memory is unverifiable by construction.

        id: ADR-0005
        """
        run_chat_import(settings, whatsapp_export(tmp_path / "chat"))

        storage = archive(tmp_path)
        unit = storage.load_unit(storage.list_unit_dirs()[0])

        assert BODY_FILENAME in unit.source_documents()
        assert "Nachricht 0-0" in unit.source_documents()[BODY_FILENAME]

    def test_participants_come_from_the_export_not_the_model(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, whatsapp_export(tmp_path / "chat"))

        storage = archive(tmp_path)
        unit_dir = storage.list_unit_dirs()[0]
        metadata = json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text())
        unit = storage.load_unit(unit_dir)

        assert metadata["participants"] == ["Anna", "Ralf"]
        assert [p.name for p in unit.header_participants()] == ["Anna", "Ralf"]
        assert {p.provenance for p in unit.header_participants()} == {"headers"}

    def test_a_chat_timestamp_is_real_and_says_so(self, tmp_path, settings):
        """Unlike an imported file's mtime, the export states when each line was
        sent - so this is not a synthesised date and must not be marked as one.

        id: ADR-0005
        """
        run_chat_import(settings, whatsapp_export(tmp_path / "chat"))

        metadata = json.loads(
            (archive(tmp_path).list_unit_dirs()[0] / UNIT_METADATA_FILENAME).read_text()
        )

        assert metadata["date_synthesised"] is False
        assert metadata["date"].startswith("2024-03-12T09:00")

    def test_context_from_the_previous_segment_is_carried_and_marked(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        run_chat_import(settings, whatsapp_export(tmp_path / "chat"), overlap=3)

        body = (archive(tmp_path).list_unit_dirs()[1] / BODY_FILENAME).read_text()

        assert "earlier context, for reference only" in body
        assert "this segment begins here" in body

    def test_overlap_can_be_turned_off(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, whatsapp_export(tmp_path / "chat"), overlap=0)

        body = (archive(tmp_path).list_unit_dirs()[1] / BODY_FILENAME).read_text()

        assert "earlier context" not in body


# ---------------------------------------------------------------------------
# The frozen threshold
# ---------------------------------------------------------------------------


class TestTheFrozenThreshold:
    def test_the_threshold_is_written_down_on_the_first_import(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        run_chat_import(settings, whatsapp_export(tmp_path / "chat"))

        state = json.loads((tmp_path / "box" / CHAT_STATE_FILENAME).read_text())

        assert state["chat"]["threshold_seconds"] > 0

    def test_appending_messages_does_not_re_segment_history(self, tmp_path, settings):
        """Measured: without freezing, appending 40 rapid messages drags the
        threshold from 3h down to 20 minutes, which would re-cut every earlier
        segment and orphan every analysis.json already computed.

        id: ADR-0005
        """
        source = whatsapp_export(tmp_path / "chat")
        run_chat_import(settings, source)
        first_pass = {d.name for d in archive(tmp_path).list_unit_dirs()}

        stamp = START + timedelta(days=2)
        extra = [
            f"[{(stamp + timedelta(minutes=3 * i)):%d.%m.%Y, %H:%M:%S}] Anna: spaeter {i}"
            for i in range(40)
        ]
        path = source / "_chat.txt"
        path.write_text(path.read_text() + "\n" + "\n".join(extra), encoding="utf-8")

        conversation = read_conversation(source)
        assert adaptive_threshold(conversation.messages) < timedelta(hours=1), (
            "the fixture must actually make the re-derived threshold diverge"
        )

        report = run_chat_import(settings, source)
        second_pass = {d.name for d in archive(tmp_path).list_unit_dirs()}

        assert first_pass <= second_pass, "an earlier segment was re-cut"
        # Not only kept but not copied either: `<=` alone held while every
        # burst was imported a second time under "Segment i of 4" (RC6).
        assert len(second_pass - first_pass) == 1
        assert (report.imported, report.already_present, report.changed) == (1, 3, 0)

    def test_a_second_import_of_an_unchanged_export_creates_nothing(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        source = whatsapp_export(tmp_path / "chat")
        run_chat_import(settings, source)

        report = run_chat_import(settings, source)

        assert report.imported == 0
        assert report.already_present == 3


# ---------------------------------------------------------------------------
# Media, and writing nothing when asked to write nothing
# ---------------------------------------------------------------------------


def test_a_referenced_file_is_copied_into_the_unit(tmp_path, settings):
    """id: ADR-0005"""
    source = tmp_path / "chat"
    source.mkdir()
    (source / "_chat.txt").write_text(
        "[12.03.2024, 09:00:00] Anna: <angehängt: IMG-0001.jpg>", encoding="utf-8"
    )
    (source / "IMG-0001.jpg").write_bytes(b"\xff\xd8\xff")

    run_chat_import(settings, source)

    unit_dir = archive(tmp_path).list_unit_dirs()[0]
    assert (unit_dir / "IMG-0001.jpg").exists()


def test_a_referenced_file_missing_from_the_export_is_reported_not_fatal(
    tmp_path, settings
):
    """id: ADR-0005"""
    source = tmp_path / "chat"
    source.mkdir()
    (source / "_chat.txt").write_text(
        "[12.03.2024, 09:00:00] Anna: <angehängt: fehlt.jpg>", encoding="utf-8"
    )

    report = run_chat_import(settings, source)

    assert report.media_missing == ["fehlt.jpg"]
    assert report.imported == 1


def test_a_dry_run_writes_nothing(tmp_path, settings):
    """id: ADR-0005"""
    run_chat_import(settings, whatsapp_export(tmp_path / "chat"), dry_run=True)

    assert not (tmp_path / "box").exists() or not any((tmp_path / "box").rglob("*"))


# ---------------------------------------------------------------------------
# A WhatsApp file whose dates do not say which order they are in (RC4)
# ---------------------------------------------------------------------------


def undecided_export(directory):
    """Every day 12 or less: 1/3/24 is 3 January or 1 March, and nothing in the
    file says which."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "_chat.txt").write_text(
        "1/3/24, 9:05 AM - Anna: erste\n1/3/24, 9:40 AM - Ralf: zweite\n",
        encoding="utf-8",
    )
    return directory


def box_is_empty(tmp_path) -> bool:
    return not (tmp_path / "box").exists() or not any((tmp_path / "box").rglob("*"))


class TestTheDateOrder:
    def test_an_undecided_export_is_refused_and_nothing_is_written(
        self, tmp_path, settings, capsys
    ):
        """id: ADR-0005"""
        report = run_chat_import(settings, undecided_export(tmp_path / "chat"))

        out = capsys.readouterr().out
        assert "--date-order" in out
        assert "1/3/24, 9:05 AM - Anna: erste" in out
        assert report.date_order_refused and report.imported == 0
        assert box_is_empty(tmp_path)

    def test_a_stated_order_reaches_the_import(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, undecided_export(tmp_path / "chat"), date_order="mdy")

        [unit_dir] = archive(tmp_path).list_unit_dirs()
        body = (unit_dir / BODY_FILENAME).read_text(encoding="utf-8")
        assert "[2024-01-03 09:05] Anna: erste" in body
        assert "[2024-01-03 09:40] Ralf: zweite" in body

    def test_and_the_refresh(self, tmp_path, settings, capsys):
        """id: ADR-0005"""
        source = undecided_export(tmp_path / "chat")
        run_chat_import(settings, source, date_order="mdy")
        capsys.readouterr()

        refused = run_chat_import(settings, source, refresh=True)
        assert refused.date_order_refused and "--date-order" in capsys.readouterr().out

        report = run_chat_import(settings, source, refresh=True, date_order="mdy")
        assert report.refresh_refused == 0 and report.already_present == 1

    def test_and_the_dry_run(self, tmp_path, settings, capsys):
        """id: ADR-0005"""
        run_chat_import(
            settings,
            undecided_export(tmp_path / "chat"),
            dry_run=True,
            date_order="dmy",
        )

        out = capsys.readouterr().out
        assert "would import segment    1  2024-03-01 09:05" in out
        assert "2024-01-03" not in out
        assert box_is_empty(tmp_path)

    def test_the_cli_flag_reaches_the_importer(self, tmp_path, settings):
        """id: ADR-0005"""
        from email_to_disk.cli import build_parser, run_import_chat

        source = undecided_export(tmp_path / "chat")
        args = build_parser().parse_args(
            ["import-chat", "--from", str(source), "--date-order", "mdy"]
        )
        run_import_chat(settings, args)

        [unit_dir] = archive(tmp_path).list_unit_dirs()
        assert "[2024-01-03 09:05] Anna: erste" in (unit_dir / BODY_FILENAME).read_text(
            encoding="utf-8"
        )

    def test_the_cli_offers_only_the_two_orders(self):
        """id: ADR-0005"""
        from email_to_disk.cli import build_parser

        with pytest.raises(SystemExit):
            build_parser().parse_args(
                ["import-chat", "--from", "x", "--date-order", "ymd"]
            )
