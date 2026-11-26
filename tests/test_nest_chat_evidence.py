"""``corpus nest``, stage 1: the evidence a stored chat unit carries about its messenger.

Most old chat units record no ``platform`` and no ``message_id`` key, and their
exports are gone. What they do still hold - stated replies, media file names,
the markers each parser writes into the body - settles a conversation when
every piece of it names one app, and sends it to ``chat/`` when two disagree.
Synthetic archives only; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import shutil

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive.chat_evidence import body_evidence, media_platforms
from email_to_disk.archive.nest_sources import plan_sources
from email_to_disk.archive.units import BODY_FILENAME, UNIT_METADATA_FILENAME
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export

UNIT = "2024-03-01/2024-03-01_1400_Anna-1-1_c1"
OTHER = "2024-03-02/2024-03-02_0900_Anna-2-2_c2"


def write_chat_unit(archive: Path, relative: str, body: str = "", **recorded) -> Path:
    """An old chat unit: no platform, no message_id key, its export gone."""
    unit = archive / relative
    unit.mkdir(parents=True, exist_ok=True)
    metadata = {
        "kind": "chat",
        "conversation": "Anna",
        "conversation_fingerprint": "fpA",
        "date": "2024-03-01T14:00:00+01:00",
        "source_path": "/gone/Anna",
        "documents": [BODY_FILENAME],
        **recorded,
    }
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    (unit / BODY_FILENAME).write_text(rendered(body), encoding="utf-8")
    return unit


def rendered(*lines: str) -> str:
    """A body as ``import-chat`` writes it: two header lines, then the messages."""
    return "\n".join(
        [
            "# Anna",
            "# Segment 1: 2024-03-01 14:00 to 2024-03-01 14:05",
            "",
            *[line for line in lines if line],
            "",
        ]
    )


def decided(archive: Path) -> tuple[set[str], str]:
    """The trees the conversation's units go to, and why."""
    plan = plan_sources(archive)
    assert plan.named == []
    return {item.tree for item in plan.moves}, plan.moves[0].why


# ── Each kind settles a conversation on its own ────────────────────────────


@pytest.mark.parametrize(
    "recorded",
    [
        {"reply_edges": [{"from": "message11", "to": "message10", "to_unit": ""}]},
        {"in_reply_to": ["chat:abcd1234:message3"]},
    ],
    ids=["reply_edges", "in_reply_to"],
)
def test_a_stated_reply_in_the_metadata_is_telegram(tmp_path, recorded):
    """id: ADR-0012"""
    write_chat_unit(tmp_path, UNIT, "[2024-03-01 14:00] Anna: hallo", **recorded)

    trees, why = decided(tmp_path)

    assert trees == {"telegram/Anna"}
    assert why == "Telegram, by its reply edges"


@pytest.mark.parametrize(
    "line",
    [
        "[2024-03-01 14:03] Ralf (reply to 2024-03-01 14:00 Anna): Ja, nach 14 Uhr.",
        "[2024-03-01 14:03] Ralf (reply to a message not in this export): Ja",
        "[2024-03-01 14:03] Bob (forwarded from Carol) (reply to 2024-03-01 14:00 Anna): siehe",
    ],
    ids=["named-target", "missing-target", "after-a-forward"],
)
def test_the_reply_marker_import_chat_writes_is_telegram(tmp_path, line):
    """id: ADR-0012"""
    write_chat_unit(
        tmp_path, UNIT, "\n".join(["[2024-03-01 14:00] Anna: Passt dir Freitag?", line])
    )

    trees, why = decided(tmp_path)

    assert trees == {"telegram/Anna"}
    assert why == "Telegram, by its reply edges"


def test_a_reply_marker_typed_inside_a_message_is_text(tmp_path):
    """The speaker is matched shortest-first, so the marker must sit before the
    first colon; words a person typed after it are not a stated reply.

    id: ADR-0012
    """
    write_chat_unit(
        tmp_path,
        UNIT,
        "[2024-03-01 14:03] Ralf: wie (reply to 2024-03-01 14:00 Anna): ok",
    )

    trees, why = decided(tmp_path)

    assert trees == {"chat/Anna"}
    assert "nothing says whether it is WhatsApp or Telegram" in why


@pytest.mark.parametrize(
    ("name", "platform"),
    [
        ("IMG-20240312-WA0001.jpg", "whatsapp"),
        ("PTT-20240312-WA0017.opus", "whatsapp"),
        ("00000012-PHOTO-2024-03-12-14-32-11.jpg", "whatsapp"),
        ("photo_1@12-03-2024_14-39-00.jpg", "telegram"),
    ],
)
def test_a_media_name_only_one_app_writes_corroborates_but_never_settles_alone(
    tmp_path, name, platform
):
    """The name says which app made the file, not which chat carried it: a file
    keeps its name when sent through the other messenger.

    id: ADR-0012
    """
    write_chat_unit(
        tmp_path,
        UNIT,
        "[2024-03-01 14:00] Anna: schau",
        documents=[BODY_FILENAME, name],
    )

    alone = plan_sources(tmp_path)

    assert {item.tree for item in alone.moves} == {"chat/Anna"}
    assert all(item.record == "" for item in alone.moves)
    assert (
        "a file keeps its name when it is sent through the other messenger"
        in alone.unsettled[0].why
    )

    marker = "<Medien ausgeschlossen>" if platform == "whatsapp" else "<photo>"
    write_chat_unit(tmp_path, OTHER, f"[2024-03-02 09:00] Ralf: {marker}")

    trees, why = decided(tmp_path)

    assert trees == {f"{platform}/Anna"}
    assert why.endswith("by its media names and its media markers")


@pytest.mark.parametrize(
    "name",
    [
        "IMG-0001.jpg",
        "photo_1.jpg",
        "photo_1@12-03-2024.jpg",
        "scan.pdf",
        "IMG-20240312-WA01.jpg",
    ],
)
def test_a_media_name_either_app_or_neither_could_write_says_nothing(name):
    """id: ADR-0012"""
    assert media_platforms([BODY_FILENAME, name]) == set()


@pytest.mark.parametrize(
    ("text", "platform"),
    [
        ("<angehängt: IMG-20240312-WA0001.jpg>", "whatsapp"),
        ("<attached: 00000012-PHOTO-2024-03-12-14-32-11.jpg>", "whatsapp"),
        ("IMG-20240312-WA0001.jpg (Datei angehängt)", "whatsapp"),
        ("doc.pdf (file attached)", "whatsapp"),
        ("<Medien ausgeschlossen>", "whatsapp"),
        ("<photo>", "telegram"),
        ("<voice message>", "telegram"),
        ("<voice message, not included in the export>", "telegram"),
        ("<attachment>", "telegram"),
    ],
)
def test_a_marker_only_one_parser_writes_settles_it(tmp_path, text, platform):
    """id: ADR-0012"""
    write_chat_unit(tmp_path, UNIT, f"[2024-03-01 14:00] Anna: {text}")

    trees, why = decided(tmp_path)

    assert trees == {f"{platform}/Anna"}
    assert why.endswith("by its media markers")


@pytest.mark.parametrize(
    "text",
    [
        "schau mal <angehängt: IMG-0001.jpg>",  # after the text: not where the export writes it
        "<photo> von gestern",  # Telegram's placeholder is the whole text
        "<location>",  # a kind telegram.py names only from an open-ended class
        "<Media omitted>",  # nothing in this repository ties it to WhatsApp
    ],
)
def test_text_that_merely_resembles_a_marker_says_nothing(text):
    """id: ADR-0012"""
    assert body_evidence(rendered(f"[2024-03-01 14:00] Anna: {text}")) == set()


def test_a_marker_in_the_carried_context_counts_for_the_same_conversation():
    """id: ADR-0012"""
    body = "\n".join(
        [
            "# Anna",
            "",
            "--- earlier context, for reference only ---",
            "[2024-03-01 13:00] Anna: <photo>",
            "--- this segment begins here ---",
            "[2024-03-01 14:00] Ralf: ok",
        ]
    )
    assert body_evidence(body) == {("telegram", "markers")}


# ── Kinds together ─────────────────────────────────────────────────────────


def test_the_reason_names_every_kind_that_agreed(tmp_path):
    """id: ADR-0012"""
    write_chat_unit(
        tmp_path,
        UNIT,
        "[2024-03-01 14:00] Anna: <photo>\n[2024-03-01 14:01] Ralf (reply to 2024-03-01 14:00 Anna): schön",
        documents=[BODY_FILENAME, "photo_1@01-03-2024_14-00-00.jpg"],
    )

    trees, why = decided(tmp_path)

    assert trees == {"telegram/Anna"}
    assert why == "Telegram, by its reply edges, its media names and its media markers"


def test_two_kinds_that_disagree_send_the_conversation_to_chat(tmp_path):
    """A WhatsApp file name in one burst, a stated reply in the other: the
    conversation claims neither, and neither burst goes to a platform.

    id: ADR-0012
    """
    write_chat_unit(
        tmp_path,
        UNIT,
        "[2024-03-01 14:00] Anna: schau",
        documents=[BODY_FILENAME, "IMG-20240301-WA0001.jpg"],
    )
    write_chat_unit(
        tmp_path,
        OTHER,
        "[2024-03-02 09:00] Ralf (reply to 2024-03-01 14:00 Anna): schön",
    )

    plan = plan_sources(tmp_path)

    assert {item.tree for item in plan.moves} == {"chat/Anna"}
    assert all(item.record == "" for item in plan.moves)
    (entry,) = plan.unsettled
    assert entry.why == (
        "Chat whose evidence disagrees (Telegram by its reply edges; WhatsApp by "
        "its media names), so it claims neither platform."
    )


# ── Through the real parsers ───────────────────────────────────────────────

START = datetime(2024, 3, 12, 9, 0)
WHATSAPP_MEDIA = ChatExportSpec(
    name="Anna",
    kind="whatsapp",
    clock="android",
    lines=(
        ChatLine(START, "Anna", "schau"),
        ChatLine(
            START.replace(minute=1),
            "Anna",
            "",
            attachments=("IMG-20240312-WA0001.jpg",),
        ),
        ChatLine(START.replace(minute=2), "Ralf", "gesehen"),
    ),
)
TELEGRAM_MEDIA = ChatExportSpec(
    name="Anna",
    kind="telegram",
    lines=(
        ChatLine(START, "Anna", "schau", message_id="message1"),
        ChatLine(
            START.replace(minute=1),
            "Anna",
            "",
            message_id="message2",
            attachments=("photos/photo_1@12-03-2024_09-01-00.jpg",),
        ),
        ChatLine(
            START.replace(minute=2),
            "Ralf",
            "",
            message_id="message3",
            missing_media="voice_message",
        ),
        ChatLine(
            START.replace(minute=3),
            "Ralf",
            "schön",
            message_id="message4",
            reply_to="message2",
        ),
    ),
)


@pytest.mark.parametrize(
    ("spec", "platform", "why"),
    [
        (
            WHATSAPP_MEDIA,
            "whatsapp",
            "WhatsApp, by its media names and its media markers",
        ),
        (
            TELEGRAM_MEDIA,
            "telegram",
            "Telegram, by its reply edges, its media names and its media markers",
        ),
    ],
    ids=["whatsapp", "telegram"],
)
def test_what_import_chat_writes_is_read_back_as_its_platform(
    tmp_path, settings_for, spec, platform, why
):
    """Import a real export, then make its units look like the owner's old ones:
    at the root, no platform, no message_id, no reply fields, export gone. The
    body and the media names alone still settle it - which pins every pattern
    above to what the parsers and ``import-chat`` actually write.

    id: ADR-0012
    """
    export = write_chat_export(tmp_path / "export" / "Anna", spec)
    archive = tmp_path / "archive"
    report = run_chat_import(settings_for(archive), export)
    assert report.created
    for relative in report.created:
        unit = archive / relative
        metadata = json.loads(
            (unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
        )
        for key in ("platform", "message_id", "reply_edges", "in_reply_to"):
            metadata.pop(key, None)
        metadata["source_path"] = "/gone/Anna"
        old = archive / unit.parent.name / unit.name
        old.parent.mkdir(parents=True, exist_ok=True)
        unit.rename(old)
        (old / UNIT_METADATA_FILENAME).write_text(
            json.dumps(metadata), encoding="utf-8"
        )
    shutil.rmtree(archive / platform)

    plan = plan_sources(archive)

    assert {item.tree for item in plan.moves} == {f"{platform}/Anna"}
    assert {item.why for item in plan.moves} == {why}
    assert {item.record for item in plan.moves} == {platform}
