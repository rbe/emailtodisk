"""What wave 99 left in ``import-chat`` and ``nest --exports``, closed.

- ``import-chat`` records ``source_path`` resolved, so a relative ``--from``
  leaves a path ``nest`` can find the export at.
- ``import-chat --dry-run`` counts only the units it would create, and says how
  many segments the archive already holds.
- ``nest --exports`` names what its walk passed over: the folders below the
  depth limit, and Telegram JSON exports, which no parser reads.

Every export is synthetic, built in a temporary directory; no socket, no model.
"""

from __future__ import annotations

import json
from pathlib import Path

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive import chat_exports
from email_to_disk.archive.chat_exports import scan_exports
from email_to_disk.archive.nest_report import exports_lines
from email_to_disk.archive.nest_sources import plan_sources
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from tests.fixtures.chat import write_chat_export
from tests.test_chat_platform_settling import conversation, export_of

#: What an import before ``platform`` and message ids were recorded left.
STRIPPED = ("platform", "message_id", "reply_edges", "in_reply_to")
ZONE = "Europe/Berlin"


def metadata_of(archive: Path, relative: str) -> dict:
    return json.loads(
        (archive / relative / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )


# ── source_path is recorded resolved ───────────────────────────────────────


def test_a_relative_from_is_recorded_as_the_absolute_export_path(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0005"""
    write_chat_export(tmp_path / "exports" / "Anna", conversation("whatsapp", 3))
    monkeypatch.chdir(tmp_path)
    archive = tmp_path / "archive"

    report = run_chat_import(settings_for(archive), Path("exports/Anna"))

    assert report.created
    expected = str((tmp_path / "exports" / "Anna").resolve())
    assert {metadata_of(archive, unit)["source_path"] for unit in report.created} == {
        expected
    }


def test_a_relative_chat_file_records_its_folder_resolved(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0005"""
    export = write_chat_export(
        tmp_path / "exports" / "Anna", conversation("whatsapp", 3)
    )
    chat_file = next(export.glob("*_chat.txt"))
    monkeypatch.chdir(export)
    archive = tmp_path / "archive"

    report = run_chat_import(settings_for(archive), Path(chat_file.name))

    paths = {metadata_of(archive, unit)["source_path"] for unit in report.created}
    assert paths == {str(export.resolve())}, "not '.', which names nothing later"


def test_nest_finds_the_export_of_a_chat_imported_from_a_relative_path(
    tmp_path, settings_for, monkeypatch
):
    """The behaviour the owner needs: an old unit that records nothing about its
    messenger is settled by the export still at the path the import recorded.

    id: ADR-0005
    """
    write_chat_export(tmp_path / "exports" / "Anna", conversation("whatsapp", 3))
    monkeypatch.chdir(tmp_path)
    scratch = tmp_path / "scratch"
    report = run_chat_import(settings_for(scratch), Path("exports/Anna"))
    archive = tmp_path / "archive"
    placed = []
    for relative in report.created:
        unit = scratch / relative
        metadata = metadata_of(scratch, relative)
        for key in STRIPPED:
            metadata.pop(key, None)
        old = archive / unit.parent.name / unit.name
        old.parent.mkdir(parents=True, exist_ok=True)
        unit.rename(old)
        (old / UNIT_METADATA_FILENAME).write_text(
            json.dumps(metadata), encoding="utf-8"
        )
        placed.append(f"{old.parent.name}/{old.name}")
    monkeypatch.chdir(tmp_path / "exports")  # nest runs from somewhere else

    plan = plan_sources(archive)

    assert {item.move.old: item.tree for item in plan.moves} == {
        unit: "whatsapp/Anna" for unit in placed
    }


# ── The dry run counts what it would file ──────────────────────────────────


def test_a_dry_run_counts_only_the_units_it_would_create(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, "whatsapp", days=3), dry_run=True)
    first = capsys.readouterr().out
    run_chat_import(settings, export_of(tmp_path, "whatsapp", days=3))
    capsys.readouterr()

    run_chat_import(settings, export_of(tmp_path, "whatsapp", days=3), dry_run=True)
    same = capsys.readouterr().out
    run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4), dry_run=True)
    longer = capsys.readouterr().out
    report = run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    assert "Dry run: 3 unit(s) would be created. Nothing was written." in first
    assert (
        "Dry run: 0 unit(s) would be created, 3 segment(s) already in the archive."
        in same
    )
    assert (
        "Dry run: 1 unit(s) would be created, 3 segment(s) already in the archive."
        in longer
    )
    assert report.imported == 1 and report.already_present == 3, "what the dry run said"


# ── nest --exports says what it did not read ───────────────────────────────


def test_folders_below_the_depth_limit_are_counted_and_named_in_the_report(
    tmp_path, monkeypatch
):
    """id: ADR-0005"""
    exports = tmp_path / "exports"
    write_chat_export(exports / "a" / "b" / "Anna", conversation("whatsapp", 2))
    write_chat_export(exports / "a" / "c" / "Tom", conversation("whatsapp", 2))
    write_chat_export(exports / "Lena", conversation("whatsapp", 2))
    monkeypatch.setattr(chat_exports, "MAX_EXPORT_DEPTH", 2)

    scan = scan_exports(exports, shown_root="exports", zones=[ZONE], filing_zone=ZONE)
    text = "\n".join(exports_lines(scan, asked=True))

    assert [export.shown for export in scan.found] == ["Lena/_chat.txt"]
    assert scan.too_deep == 2
    assert (
        "  2 folder(s) below the depth limit were not entered: the walk enters at most 2 "
        "directories below exports." in text
    )


def test_nothing_below_the_limit_says_nothing(tmp_path):
    """id: ADR-0005"""
    exports = tmp_path / "exports"
    write_chat_export(exports / "Anna", conversation("whatsapp", 2))

    scan = scan_exports(exports, shown_root="exports", zones=[ZONE], filing_zone=ZONE)

    assert scan.too_deep == 0
    assert "depth limit" not in "\n".join(exports_lines(scan, asked=True))


def test_a_telegram_json_export_is_counted_and_named_not_passed_over(tmp_path):
    """id: ADR-0005"""
    exports = tmp_path / "exports"
    chat = exports / "Telegram" / "ChatExport_2024-03-12"
    chat.mkdir(parents=True)
    (chat / "result.json").write_text(
        json.dumps(
            {
                "name": "Anna",
                "type": "personal_chat",
                "id": 4711,
                "messages": [
                    {
                        "id": 1,
                        "type": "message",
                        "date": "2024-03-12T09:00:00",
                        "text": "hallo",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    other = exports / "Notes"
    other.mkdir()
    (other / "result.json").write_text("[1, 2, 3]", encoding="utf-8")
    write_chat_export(exports / "Lena", conversation("whatsapp", 2))

    scan = scan_exports(exports, shown_root="exports", zones=[ZONE], filing_zone=ZONE)
    text = "\n".join(exports_lines(scan, asked=True))

    assert scan.telegram_json == ["Telegram/ChatExport_2024-03-12"]
    assert (
        "  1 Telegram JSON export(s) are not read: nest reads Telegram's HTML export"
        in text
    )
    assert "    Telegram/ChatExport_2024-03-12" in text
    assert [export.shown for export in scan.found] == ["Lena/_chat.txt"]


def test_an_html_telegram_export_beside_its_json_is_read_and_not_counted(tmp_path):
    """Telegram Desktop can write both into one folder; the HTML is read.

    id: ADR-0005
    """
    exports = tmp_path / "exports"
    export = write_chat_export(exports / "Anna", conversation("telegram", 2))
    (export / "result.json").write_text(
        json.dumps({"name": "Anna", "type": "personal_chat", "id": 1, "messages": []}),
        encoding="utf-8",
    )

    scan = scan_exports(exports, shown_root="exports", zones=[ZONE], filing_zone=ZONE)

    assert [(found.shown, found.platform) for found in scan.found] == [
        ("Anna", "telegram")
    ]
    assert scan.telegram_json == []
