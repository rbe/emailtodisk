"""``corpus nest``, stages 3 and 4: ``chat/`` for what nothing settles, and moving on from it.

After nest no chat is left at the archive root: a conversation whose platform
nothing settles goes to ``chat/<conversation>/``, claiming nothing and
recording nothing. Once its units record a platform - ``import-chat --refresh``
writes it - the next nest moves it to that platform's tree, and every import
waits for that. A move made on anything but a recorded platform writes the
platform into each unit's metadata; a dry run writes nothing and says what it
would record. Synthetic archives only; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.archive import chat_evidence
from email_to_disk.archive.nest import format_run, nest_archive
from email_to_disk.archive.nest_mail import RelocationRefused, refuse_until_nested
from email_to_disk.archive.nest_sources import plan_sources
from email_to_disk.archive.units import BODY_FILENAME, UNIT_METADATA_FILENAME
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export

WANDA = "2024-03-01/2024-03-01_0900_Wanda-1-1_w1"
TOM = "2024-03-02/2024-03-02_0900_Tom-1-1_t1"
QUIET = "2024-03-03/2024-03-03_0900_Quiet-1-1_q1"
MIXED = "2024-03-04/2024-03-04_0900_Mixed-1-1_m1"
ODD = "2024-03-05/2024-03-05_0900_Odd-1-1_o1"
NAMELESS = "2024-03-06/2024-03-06_0900_Chat-1-1_n1"


def chat_unit(
    archive: Path, relative: str, conversation: str, body: str = "", **recorded
) -> Path:
    unit = archive / relative
    unit.mkdir(parents=True, exist_ok=True)
    metadata = {
        "kind": "chat",
        "conversation": conversation,
        "conversation_fingerprint": f"fp{conversation}",
        "date": f"{relative[:10]}T09:00:00+01:00",
        "source_path": f"/gone/{conversation}",
        "documents": [BODY_FILENAME],
        **recorded,
    }
    if not conversation:
        del metadata["conversation"]
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    text = body or f"[{relative[:10]} 09:00] Anna: hallo"
    (unit / BODY_FILENAME).write_text(f"# {conversation}\n\n{text}\n", encoding="utf-8")
    return unit


def old_chats(archive: Path) -> Path:
    """One conversation per outcome, as old imports left them at the root."""
    chat_unit(archive, WANDA, "Wanda", message_id="")
    chat_unit(
        archive,
        TOM,
        "Tom",
        reply_edges=[{"from": "message2", "to": "message1", "to_unit": ""}],
    )
    chat_unit(archive, QUIET, "Quiet")
    chat_unit(
        archive,
        MIXED,
        "Mixed",
        "[2024-03-04 09:00] Anna (reply to 2024-03-03 20:00 Ralf): ja",
        documents=[BODY_FILENAME, "IMG-20240304-WA0001.jpg"],
    )
    chat_unit(archive, ODD, "Odd", platform="signal")
    chat_unit(archive, NAMELESS, "")
    return archive


def metadata_of(path: Path) -> dict:
    return json.loads((path / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def record_platform(unit: Path, platform: str) -> None:
    """What ``import-chat --refresh`` leaves in a burst's metadata."""
    metadata = metadata_of(unit)
    metadata["platform"] = platform
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")


def snapshot(root: Path) -> dict[str, tuple]:
    return {
        path.relative_to(root).as_posix(): (
            path.stat().st_mtime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "",
        )
        for path in sorted(root.rglob("*"))
    }


def a_source_folder(tmp_path: Path) -> Path:
    source = tmp_path / "Steuer"
    source.mkdir()
    (source / "bescheid.txt").write_text("Bescheid 2023", encoding="utf-8")
    return source


# ── Stage 3: chat/ ─────────────────────────────────────────────────────────


def test_after_nest_no_chat_is_left_at_the_root_but_one_with_no_conversation(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    archive = old_chats(tmp_path / "archive")

    run = nest_archive(settings_for(archive))
    text = format_run(run, dry_run=False)

    root_units = sorted(
        path.relative_to(archive).as_posix() for path in archive.glob("2024-*/*")
    )
    assert root_units == [NAMELESS]
    assert (archive / "whatsapp" / "Wanda" / WANDA).is_dir()
    assert (archive / "telegram" / "Tom" / TOM).is_dir()
    for relative, conversation in ((QUIET, "Quiet"), (MIXED, "Mixed"), (ODD, "Odd")):
        assert (archive / "chat" / conversation / relative).is_dir(), conversation
    assert "platform" not in metadata_of(archive / "chat" / "Quiet" / QUIET), (
        "chat/ claims nothing"
    )
    assert "platform" not in metadata_of(archive / "chat" / "Mixed" / MIXED)
    assert metadata_of(archive / "chat" / "Odd" / ODD)["platform"] == "signal", (
        "kept as it was"
    )

    assert (
        "chat/ holds 3 conversation(s) whose platform nothing settles; 3 unit(s) moved in"
        in text
    )
    assert "  chat/Quiet/  Quiet#fpQuiet  1 unit(s)" in text
    assert "nothing says whether it is WhatsApp or Telegram" in text
    assert (
        "Chat whose evidence disagrees (Telegram by its reply edges; WhatsApp by its "
        "media names), so it claims neither platform." in text
    )
    assert (
        "Chat that records platform 'signal', which is neither WhatsApp nor Telegram"
        in text
    )
    assert f"  {NAMELESS}" in text and "records no conversation" in text
    for hint in (
        "corpus nest --exports DIR",
        'corpus nest --platform "NAME=whatsapp"',
        "corpus import-chat --refresh --from <export>",
    ):
        assert hint in text
    assert str(tmp_path) not in text


def test_a_dry_run_lists_what_would_go_to_chat_and_writes_nothing(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    archive = old_chats(tmp_path / "archive")
    before = snapshot(archive)

    text = format_run(nest_archive(settings_for(archive), dry_run=True), dry_run=True)

    assert snapshot(archive) == before
    assert (
        "chat/ would hold 3 conversation(s) whose platform nothing settles; 3 unit(s) would move"
        in text
    )
    assert f"    {QUIET} -> chat/Quiet/{QUIET}" in text
    assert (
        'Would record "platform" in 2 unit(s)\' unit_metadata.json, so the decision is on record:'
        in text
    )


# ── Stage 4: moving on from chat/ ──────────────────────────────────────────


def test_a_chat_group_that_gains_a_platform_blocks_imports_until_the_next_nest_moves_it(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    archive = old_chats(tmp_path / "archive")
    settings = settings_for(archive)
    nest_archive(settings)
    refuse_until_nested(settings)
    record_platform(archive / "chat" / "Quiet" / QUIET, "telegram")

    with pytest.raises(RelocationRefused) as refused:
        refuse_until_nested(settings)
    with pytest.raises(RelocationRefused):
        run_import(settings, a_source_folder(tmp_path))

    message = refused.value.message
    assert message.startswith(
        "ERROR: corpus nest has chats to move out of chat/ into their platform's tree."
    )
    assert "Chats under chat/ now record their platform" in message
    assert "    telegram/Quiet/: 1 unit(s)" in message
    assert "dated folders at the archive root" not in message, (
        "nothing is left there to move"
    )

    run = nest_archive(settings)

    assert (archive / "telegram" / "Quiet" / QUIET / UNIT_METADATA_FILENAME).is_file()
    assert not (archive / "chat" / "Quiet").exists(), (
        "the emptied conversation directory goes"
    )
    assert (archive / "chat").is_dir(), "Mixed and Odd are still there"
    assert run.recorded == [], "it recorded its platform already"
    refuse_until_nested(settings)
    assert run_import(settings, tmp_path / "Steuer").created


def test_import_chat_refresh_records_the_platform_and_the_next_nest_moves_the_conversation(
    tmp_path, settings_for
):
    """The hint's third route, end to end: an old WhatsApp conversation nothing
    settles goes to chat/; re-importing its export with --refresh is allowed,
    writes ``platform`` into the bursts where they are, and from then on imports
    wait for nest, which files them under whatsapp/.

    id: ADR-0012
    """
    start = datetime(2024, 3, 12, 9, 0)
    export = write_chat_export(
        tmp_path / "export" / "Quiet",
        ChatExportSpec(
            name="Quiet",
            kind="whatsapp",
            lines=(
                ChatLine(start, "Anna", "hallo"),
                ChatLine(start.replace(minute=3), "Ralf", "hi"),
            ),
        ),
    )
    scratch, archive = tmp_path / "scratch", tmp_path / "archive"
    (unit_path,) = run_chat_import(settings_for(scratch), export).created
    unit = scratch / unit_path
    metadata = metadata_of(unit)
    for key in ("platform", "message_id", "reply_edges", "in_reply_to"):
        metadata.pop(key)
    metadata["source_path"] = "/gone/Quiet"
    old = archive / unit.parent.name / unit.name
    old.parent.mkdir(parents=True)
    unit.rename(old)
    (old / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    settings = settings_for(archive)

    nest_archive(settings)
    held = archive / "chat" / "Quiet" / old.parent.name / old.name
    assert held.is_dir()
    refuse_until_nested(settings)

    try:
        run_chat_import(settings, export, refresh=True)
    except RelocationRefused:
        pass  # the importer may stop itself until nest has moved what it just settled

    assert metadata_of(held)["platform"] == "whatsapp"
    with pytest.raises(RelocationRefused):
        refuse_until_nested(settings)
    nest_archive(settings)
    assert (archive / "whatsapp" / "Quiet" / old.parent.name / old.name).is_dir()
    assert not (archive / "chat").exists()
    refuse_until_nested(settings)
    run_chat_import(settings, export, refresh=True)


def test_a_settled_chat_group_whose_destination_exists_stays_and_does_not_block(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    archive = old_chats(tmp_path / "archive")
    settings = settings_for(archive)
    nest_archive(settings)
    record_platform(archive / "chat" / "Quiet" / QUIET, "telegram")
    taken = archive / "telegram" / "Quiet" / QUIET
    taken.mkdir(parents=True)

    plan = plan_sources(archive)
    refuse_until_nested(settings)

    assert f"chat/Quiet/{QUIET}" in [
        unit for group in plan.named for unit in group.units
    ]
    assert not [item for item in plan.moves if item.tree == "telegram/Quiet"]
    assert list(taken.iterdir()) == []


def test_the_guard_reads_no_body_of_a_chat_conversation_that_records_no_platform(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0012"""
    archive = old_chats(tmp_path / "archive")
    settings = settings_for(archive)
    nest_archive(settings)
    read: list[Path] = []
    original = chat_evidence._read_body

    def spy(unit_dir: Path) -> str:
        read.append(unit_dir)
        return original(unit_dir)

    monkeypatch.setattr(chat_evidence, "_read_body", spy)

    refuse_until_nested(settings)
    assert read == [], (
        "chat/ holds nothing that records a platform, at the root nothing is left"
    )

    record_platform(archive / "chat" / "Quiet" / QUIET, "telegram")
    with pytest.raises(RelocationRefused):
        refuse_until_nested(settings)
    assert [path.relative_to(archive.resolve()).as_posix() for path in read] == [
        f"chat/Quiet/{QUIET}"
    ]


# ── Recording ──────────────────────────────────────────────────────────────


def test_the_platform_is_recorded_on_a_move_and_not_on_a_dry_run(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    chat_unit(archive, WANDA, "Wanda", message_id="")
    before = metadata_of(archive / WANDA)
    settings = settings_for(archive)

    dry = nest_archive(settings, dry_run=True)

    assert metadata_of(archive / WANDA) == before
    assert dry.recorded == []
    assert "  whatsapp/Wanda/  1 unit(s)" in format_run(dry, dry_run=True)

    run = nest_archive(settings)

    after = metadata_of(archive / "whatsapp" / "Wanda" / WANDA)
    assert after.pop("platform") == "whatsapp"
    assert after == before, "that key only"
    assert run.recorded == [f"whatsapp/Wanda/{WANDA}"]
    assert 'Recorded "platform" in 1 unit(s)\' unit_metadata.json:' in format_run(
        run, dry_run=False
    )


def test_a_conversation_whose_units_all_record_their_platform_is_not_rewritten(
    tmp_path, settings_for
):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    unit = chat_unit(archive, WANDA, "Wanda", platform="WhatsApp")
    written = (unit / UNIT_METADATA_FILENAME).read_bytes()

    run = nest_archive(settings_for(archive))

    assert run.recorded == []
    assert (
        archive / "whatsapp" / "Wanda" / WANDA / UNIT_METADATA_FILENAME
    ).read_bytes() == written


# ── Twice ──────────────────────────────────────────────────────────────────


def test_nest_twice_in_a_row_is_a_no_op_the_second_time(tmp_path, settings_for):
    """id: ADR-0012"""
    archive = old_chats(tmp_path / "archive")
    settings = settings_for(archive)
    nest_archive(settings)
    before = snapshot(archive)

    run = nest_archive(settings)
    text = format_run(run, dry_run=False)

    assert snapshot(archive) == before
    assert run.moved == [] and run.recorded == [] and not run.indexed
    assert text.startswith("Nothing to nest that can be moved")
    assert (
        "chat/ holds 3 conversation(s) whose platform nothing settles; 0 unit(s) moved in"
        in text
    )
