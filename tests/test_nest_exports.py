"""``corpus nest --exports DIR``, stage 2: original exports settle a conversation's platform.

An export is matched to a conversation by its fingerprint - how the
conversation opens, computed exactly as ``import-chat`` computed the stored one
- and never by its name: the owner used both messengers, and a WhatsApp chat
and a Telegram chat called "Anna" are two conversations. DIR is read and never
written; no symlink is followed, hidden entries and ZIPs are not read.
Synthetic exports and archives only; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive import chat_exports
from email_to_disk.archive.chat_exports import MAX_EXPORT_DEPTH, scan_exports
from email_to_disk.archive.nest import format_run, nest_archive
from email_to_disk.archive.nest_chat import ChatRequest
from email_to_disk.archive.nest_sources import plan_sources
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export

#: What an old import left in a unit that ``--exports`` is meant to replace.
STRIPPED = ("platform", "message_id", "reply_edges", "in_reply_to")


def whatsapp(
    day: int, *, clock: str = "ios", first: str = "Passt dir Freitag?"
) -> ChatExportSpec:
    start = datetime(2024, 3, day, 9, 0)
    return ChatExportSpec(
        name="Anna",
        kind="whatsapp",
        clock=clock,
        lines=(
            ChatLine(start, "Anna", first),
            ChatLine(start.replace(minute=4), "Ralf", "Ja, nach 14 Uhr."),
        ),
    )


def telegram(day: int) -> ChatExportSpec:
    start = datetime(2024, 3, day, 18, 0)
    return ChatExportSpec(
        name="Anna",
        kind="telegram",
        lines=(
            ChatLine(start, "Anna", "Kommst du heute?", message_id="message1"),
            ChatLine(start.replace(minute=2), "Ralf", "Gleich.", message_id="message2"),
        ),
    )


def old_conversation(
    settings_for,
    export: Path,
    archive: Path,
    scratch: Path,
    *,
    drop: tuple[str, ...] = (),
    **flags,
) -> list[str]:
    """Import ``export`` elsewhere, then leave its units at ``archive``'s root as an
    old import did: no platform, no message ids or replies, the export gone."""
    report = run_chat_import(settings_for(scratch), export, **flags)
    assert report.created
    placed = []
    for relative in report.created:
        unit = scratch / relative
        metadata = json.loads(
            (unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
        )
        for key in (*STRIPPED, *drop):
            metadata.pop(key, None)
        metadata["source_path"] = "/gone/Anna"
        old = archive / unit.parent.name / unit.name
        old.parent.mkdir(parents=True, exist_ok=True)
        unit.rename(old)
        (old / UNIT_METADATA_FILENAME).write_text(
            json.dumps(metadata), encoding="utf-8"
        )
        placed.append(f"{old.parent.name}/{old.name}")
    return placed


def trees(plan) -> dict[str, str]:
    """Unit -> the tree it goes to."""
    return {item.move.old: item.tree for item in plan.moves}


def snapshot(root: Path) -> dict[str, tuple]:
    """Every entry under ``root`` as lstat sees it, file bytes included."""
    entries = {}
    for path in sorted(root.rglob("*")):
        info = path.lstat()
        digest = (
            hashlib.sha256(path.read_bytes()).hexdigest()
            if path.is_file() and not path.is_symlink()
            else ""
        )
        entries[path.relative_to(root).as_posix()] = (
            info.st_mode,
            info.st_size,
            info.st_mtime_ns,
            digest,
        )
    return entries


# ── Matched by fingerprint, never by name ──────────────────────────────────


def test_three_conversations_called_anna_are_settled_by_their_exports_not_their_name(
    tmp_path, settings_for
):
    """A WhatsApp "Anna" and a Telegram "Anna" each match their own export; a
    third "Anna" whose export is not under DIR matches neither, though every
    export there is called Anna.

    id: ADR-0012
    """
    exports = tmp_path / "exports"
    archive = tmp_path / "archive"
    wa_export = write_chat_export(exports / "WhatsApp" / "Anna", whatsapp(1))
    tg_export = write_chat_export(exports / "Telegram" / "Anna", telegram(2))
    elsewhere = write_chat_export(
        tmp_path / "elsewhere" / "Anna", whatsapp(3, first="Andere Anna")
    )
    wa_units = old_conversation(settings_for, wa_export, archive, tmp_path / "s1")
    tg_units = old_conversation(settings_for, tg_export, archive, tmp_path / "s2")
    other_units = old_conversation(settings_for, elsewhere, archive, tmp_path / "s3")

    without = plan_sources(archive)
    plan = plan_sources(
        archive, request=ChatRequest(exports=exports, exports_shown="exports")
    )

    assert set(trees(without).values()) == {"chat/Anna"}, (
        "nothing else in these units says"
    )
    moved = trees(plan)
    assert {moved[unit] for unit in wa_units} == {"whatsapp/Anna"}
    assert {moved[unit] for unit in tg_units} == {"telegram/Anna"}
    assert {moved[unit] for unit in other_units} == {"chat/Anna"}
    whys = {item.tree: item.why for item in plan.moves}
    assert whys["whatsapp/Anna"] == "WhatsApp, by an export under --exports"
    assert whys["telegram/Anna"] == "Telegram, by an export under --exports"
    assert {item.record for item in plan.moves if not item.into_chat} == {
        "whatsapp",
        "telegram",
    }
    assert sorted(plan.exports.matched) == ["Telegram/Anna", "WhatsApp/Anna/_chat.txt"]


def test_an_export_that_disagrees_with_the_units_sends_the_conversation_to_chat(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    exports = tmp_path / "exports"
    archive = tmp_path / "archive"
    export = write_chat_export(exports / "Anna", whatsapp(1))
    units = old_conversation(settings_for, export, archive, tmp_path / "s1")
    metadata_path = archive / units[0] / UNIT_METADATA_FILENAME
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["in_reply_to"] = ["chat:abcd1234:message1"]
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    plan = plan_sources(archive, request=ChatRequest(exports=exports))

    assert set(trees(plan).values()) == {"chat/Anna"}
    assert "an export under --exports" in plan.unsettled[0].why
    assert "its reply edges" in plan.unsettled[0].why


def test_units_without_a_stored_fingerprint_are_matched_by_one_computed_from_their_bodies(
    tmp_path, settings_for
):
    """Units imported before fingerprints existed: the digest
    ``--backfill-fingerprints`` would stamp is computed from the bodies (and not
    written), and that is what the export is matched by.

    id: ADR-0012
    """
    exports = tmp_path / "exports"
    archive = tmp_path / "archive"
    export = write_chat_export(exports / "Anna", whatsapp(1))
    units = old_conversation(
        settings_for,
        export,
        archive,
        tmp_path / "s1",
        drop=("conversation_fingerprint",),
    )
    before = (archive / units[0] / UNIT_METADATA_FILENAME).read_bytes()

    plan = plan_sources(archive, request=ChatRequest(exports=exports))

    assert set(trees(plan).values()) == {"whatsapp/Anna"}
    assert list(plan.exports.matched) == ["Anna/_chat.txt"]
    assert (
        plan.exports.matched["Anna/_chat.txt"].startswith("Anna#")
        and len(plan.exports.matched["Anna/_chat.txt"]) == len("Anna#") + 8
    ), "named by the computed fingerprint's id"
    assert (archive / units[0] / UNIT_METADATA_FILENAME).read_bytes() == before


# ── The zone and the date order ────────────────────────────────────────────


def test_an_export_read_on_another_clock_is_matched_in_the_zone_its_units_recorded(
    tmp_path, settings_for
):
    """Imported with --zone America/New_York: the stored fingerprint is that
    parse's, written on the archive's clock. Read in the archive's zone alone
    the export opens five or six hours off and matches nothing; read in the
    recorded source_zone it matches.

    id: ADR-0012
    """
    exports = tmp_path / "exports"
    export = write_chat_export(exports / "Anna", whatsapp(1))
    recorded = tmp_path / "recorded"
    old_conversation(
        settings_for, export, recorded, tmp_path / "s1", zone="America/New_York"
    )
    forgotten = tmp_path / "forgotten"
    old_conversation(
        settings_for,
        export,
        forgotten,
        tmp_path / "s2",
        zone="America/New_York",
        drop=("source_zone",),
    )

    plan = plan_sources(
        recorded, request=ChatRequest(exports=exports, exports_shown="exports")
    )
    blind = plan_sources(forgotten, request=ChatRequest(exports=exports))

    assert set(trees(plan).values()) == {"whatsapp/Anna"}
    assert plan.exports.zones == ("Europe/Berlin", "America/New_York")
    assert set(trees(blind).values()) == {"chat/Anna"}
    text = format_run(_dry(plan), dry_run=True)
    assert (
        "read on the clock of Europe/Berlin, the archive's time zone, and of America/New_York"
        in text
    )


def test_an_export_with_ambiguous_dates_is_skipped_and_named_unless_the_order_is_given(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    exports = tmp_path / "exports"
    archive = tmp_path / "archive"
    # Month first, and no day above 12: the file cannot say which order it is.
    export = write_chat_export(exports / "Anna", whatsapp(5, clock="twelve_hour"))
    old_conversation(settings_for, export, archive, tmp_path / "s1", date_order="mdy")

    skipped = plan_sources(archive, request=ChatRequest(exports=exports))
    misread = plan_sources(
        archive, request=ChatRequest(exports=exports, date_order="dmy")
    )
    read = plan_sources(archive, request=ChatRequest(exports=exports, date_order="mdy"))

    assert set(trees(skipped).values()) == {"chat/Anna"}
    ((shown, why),) = skipped.exports.skipped
    assert shown == "Anna/_chat.txt"
    assert "no date in it has a day above 12" in why and "--date-order" in why
    assert set(trees(misread).values()) == {"chat/Anna"}, (
        "read the wrong way round, it opens on other days"
    )
    assert set(trees(read).values()) == {"whatsapp/Anna"}
    assert read.exports.skipped == []


# ── Read-only, bounded, no symlink ─────────────────────────────────────────


def test_dir_is_unchanged_and_symlinks_hidden_entries_and_zips_are_not_read(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    exports = tmp_path / "exports"
    archive = tmp_path / "archive"
    outside = write_chat_export(tmp_path / "outside" / "Anna", whatsapp(1))
    old_conversation(settings_for, outside, archive, tmp_path / "s1")
    exports.mkdir()
    (exports / "linked").symlink_to(outside, target_is_directory=True)
    write_chat_export(exports / ".cache" / "Anna", whatsapp(1))
    (exports / "loose").mkdir()
    (exports / "loose" / "_chat.txt").symlink_to(outside / "_chat.txt")
    (exports / "WhatsApp Chat - Anna.zip").write_bytes(b"PK\x03\x04 not opened")
    (exports / "notes.zip").write_bytes(b"PK\x03\x04 not opened")
    settings = settings_for(archive)
    before = snapshot(exports)

    run = nest_archive(settings, exports=exports)
    text = format_run(run, dry_run=False)

    assert snapshot(exports) == before
    assert run.sources.exports.found == [], (
        "the link, the hidden copy and the zip are the only exports"
    )
    assert (archive / "chat" / "Anna").is_dir()
    assert text.count("ZIP file(s)") == 1
    assert (
        "  2 ZIP file(s) under it were not opened: nest reads unzipped exports only."
        in text
    )
    assert text.count(str(tmp_path)) == 1, (
        "DIR once, as given; every archive path relative"
    )
    assert f"under {exports};" in text


def test_the_walk_stops_at_its_depth_and_its_entry_count(tmp_path, monkeypatch):
    """id: ADR-0012"""
    exports = tmp_path / "exports"
    write_chat_export(exports / "a" / "b" / "Anna", whatsapp(1))

    found = scan_exports(
        exports,
        shown_root="exports",
        zones=["Europe/Berlin"],
        filing_zone="Europe/Berlin",
    )
    monkeypatch.setattr(chat_exports, "MAX_EXPORT_DEPTH", 2)
    shallow = scan_exports(
        exports,
        shown_root="exports",
        zones=["Europe/Berlin"],
        filing_zone="Europe/Berlin",
    )
    monkeypatch.setattr(chat_exports, "MAX_EXPORT_ENTRIES", 2)
    capped = scan_exports(
        exports,
        shown_root="exports",
        zones=["Europe/Berlin"],
        filing_zone="Europe/Berlin",
    )

    assert [export.shown for export in found.found] == ["a/b/Anna/_chat.txt"]
    assert shallow.found == []
    assert capped.found == [] and capped.stopped.startswith(
        "Stopped after listing 2 entries"
    )


def test_a_telegram_export_is_one_export_and_its_text_files_are_not_whatsapp(tmp_path):
    """id: ADR-0012"""
    exports = tmp_path / "exports"
    export = write_chat_export(exports / "Anna", telegram(2))
    (export / "notes.txt").write_text(
        "[01.03.24, 14:00:00] Anna: hallo\n", encoding="utf-8"
    )

    scan = scan_exports(
        exports,
        shown_root="exports",
        zones=["Europe/Berlin"],
        filing_zone="Europe/Berlin",
    )

    assert [(export.shown, export.platform) for export in scan.found] == [
        ("Anna", "telegram")
    ]


def test_a_unit_directory_is_neither_read_nor_entered(tmp_path):
    """A backed-up unit holds what an import kept: an attached chat log, a
    Telegram export in a folder of its own. Neither is an export the operator
    collected, and neither is named message_body.txt, so only the rule that a
    directory holding unit_metadata.json is passed over keeps them out.

    id: ADR-0012
    """
    exports = tmp_path / "exports"
    unit = exports / "Backup" / "2024-03" / "2024-03-01_0900_Anna_0001_cabcd"
    write_chat_export(unit, whatsapp(1))
    write_chat_export(unit / "attachments" / "Anna", telegram(2))
    (unit / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "chat"}), encoding="utf-8"
    )
    write_chat_export(exports / "Collected" / "Anna", whatsapp(3))

    scan = scan_exports(
        exports,
        shown_root="exports",
        zones=["Europe/Berlin"],
        filing_zone="Europe/Berlin",
    )

    assert [export.shown for export in scan.found] == ["Collected/Anna/_chat.txt"]


def test_a_unit_directory_is_not_entered(tmp_path):
    """The other half of the rule above. The unit sits one level down, so the
    export in its ``attachments/`` is within ``MAX_EXPORT_DEPTH``: only not
    entering the unit keeps it out. The unit itself holds nothing to read.

    id: ADR-0012
    """
    exports = tmp_path / "exports"
    unit = exports / "2024-03-01_0900_Anna_0001_cabcd"
    write_chat_export(unit / "attachments" / "Anna", telegram(2))
    (unit / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "chat"}), encoding="utf-8"
    )
    write_chat_export(exports / "Collected" / "Anna", whatsapp(3))
    assert (
        len((unit / "attachments" / "Anna").relative_to(exports).parts)
        <= MAX_EXPORT_DEPTH
    )

    scan = scan_exports(
        exports,
        shown_root="exports",
        zones=["Europe/Berlin"],
        filing_zone="Europe/Berlin",
    )

    assert [export.shown for export in scan.found] == ["Collected/Anna/_chat.txt"]


def test_exports_are_not_read_when_nothing_waits_for_a_platform(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0012"""
    exports = tmp_path / "exports"
    write_chat_export(exports / "Anna", whatsapp(1))

    def unread(*args, **kwargs):
        raise AssertionError("DIR is not walked when no chat needs it")

    monkeypatch.setattr("email_to_disk.archive.nest_chat.scan_exports", unread)
    run = nest_archive(
        settings_for(tmp_path / "archive"), dry_run=True, exports=exports
    )

    assert (
        "--exports was not read: no chat at the archive root or under chat/"
        in format_run(run, dry_run=True)
    )


def _dry(plan):
    """A dry ``NestRun`` around a source plan, for its report."""
    from email_to_disk.archive.nest import NestRun
    from email_to_disk.archive.nest_mail import NestPlan, NestStats

    return NestRun(
        mail=NestStats(
            plan=NestPlan(archive_root=plan.archive_root, nothing_to_do=True)
        ),
        sources=plan,
        exports_asked=True,
    )


def test_the_help_states_the_depth_the_walk_enters(capsys):
    """``nest --help`` says how deep ``--exports`` looks, and it is the walk's own number.

    id: ADR-0012
    """
    from email_to_disk.cli import build_parser

    with pytest.raises(SystemExit):
        build_parser().parse_args(["nest", "--help"])

    help_text = " ".join(capsys.readouterr().out.split())
    assert f"at most {MAX_EXPORT_DEPTH} directories below DIR" in help_text
    assert "Run without it, then with dmy, then with mdy" in help_text
