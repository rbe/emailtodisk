"""The second a chat line was sent, stored beside the body and used to link a voice file.

The owner's decision of 22 November 2026: attribute to the second wherever the
export states it. ``message_body.txt`` and the conversation fingerprint stay
minute-precise (the fingerprint must equal one rebuilt from a stored body), so
the second is stored in ``unit_metadata.json`` under ``line_seconds``: a list of
``{"ordinal", "time"}`` entries parallel to the burst's own lines, ``time``
being the declared zone's wall clock to the second. It is read back checked
(``archive/carrying_line.line_seconds``), and the reconstruction of a lone
Telegram voice note decides by it where it is stored
(``acquire/chat/media_lines``). Wave 135 is the minute rule this refines.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from email_to_disk.acquire.chat import importer
from email_to_disk.acquire.chat.importer import (
    conversation_fingerprint,
    run_chat_import,
    run_media_lines_backfill,
)
from email_to_disk.acquire.chat.media_lines import (
    carried_forward,
    reconstructed_telegram_lines,
)
from email_to_disk.archive.carrying_line import line_seconds
from email_to_disk.archive.chat_spans import chat_spans
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)
from tests.fixtures.chat import (
    ChatExportSpec,
    ChatLine,
    parse_written,
    write_chat_export,
)

VOICE_20 = "audio_1@12-03-2024_14-41-20.ogg"
VOICE_50 = "audio_1@12-03-2024_14-41-50.ogg"
MINUTE = "2024-03-12 14:41"


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "box")


@pytest.fixture
def machine_zone(monkeypatch):
    def pin(name: str) -> None:
        monkeypatch.setenv("TZ", name)
        time.tzset()

    yield pin
    monkeypatch.undo()
    time.tzset()


def the_unit(settings) -> Path:
    [unit_dir] = ArchiveStorage(settings.output_dir).list_unit_dirs()
    return unit_dir


def metadata_of(unit_dir: Path) -> dict:
    return json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def write_metadata(unit_dir: Path, metadata: dict) -> None:
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )


def at(minute: int, second: int, hour: int = 14, day: int = 12) -> datetime:
    return datetime(2024, 3, day, hour, minute, second)


def tg(sent_at, sender, text="", n=0, **kw) -> ChatLine:
    return ChatLine(sent_at, sender, text, message_id=f"message{n}", **kw)


def spec_of(lines, *, kind="telegram", clock="ios", name="Sekunden") -> ChatExportSpec:
    return ChatExportSpec(name=name, kind=kind, lines=tuple(lines), clock=clock)


TELEGRAM_LINES = (
    tg(at(40, 5), "Anna", "Hallo", 1),
    tg(at(41, 20), "Anna", "", 2, attachments=(f"voice_messages/{VOICE_20}",)),
    tg(at(41, 45), "Bob", "Moment", 3),
)


# ---------------------------------------------------------------------------
# The parsers say whether the export gave a second
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kind, clock, stated",
    [
        pytest.param("telegram", "ios", True, id="telegram-title-has-seconds"),
        pytest.param("whatsapp", "ios", True, id="whatsapp-ios-brackets-have-seconds"),
        pytest.param("whatsapp", "android", False, id="whatsapp-android-minutes-only"),
        pytest.param(
            "whatsapp", "twelve_hour", False, id="whatsapp-twelve-hour-minutes-only"
        ),
    ],
)
def test_a_parser_says_which_exports_state_the_second(tmp_path, kind, clock, stated):
    """id: ADR-0005"""
    spec = spec_of(
        [
            ChatLine(at(40, 5, day=13), "Anna", "Hallo", message_id="message1"),
            ChatLine(at(41, 0, day=13), "Bob", "Moment", message_id="message2"),
        ],
        kind=kind,
        clock=clock,
    )
    export = write_chat_export(tmp_path / "e" / "chat", spec)

    messages = parse_written(export, spec).messages

    assert [m.second_stated for m in messages] == [stated, stated]


# ---------------------------------------------------------------------------
# Import stores it, and leaves the body and the fingerprint as they were
# ---------------------------------------------------------------------------


def test_a_telegram_import_stores_each_lines_second_on_the_declared_clock(
    tmp_path, settings
):
    """id: ADR-0005"""
    export = write_chat_export(tmp_path / "e" / "chat", spec_of(TELEGRAM_LINES))

    run_chat_import(settings, export)
    unit_dir = the_unit(settings)

    assert metadata_of(unit_dir)["line_seconds"] == [
        {"ordinal": 1, "time": "2024-03-12 14:40:05"},
        {"ordinal": 2, "time": "2024-03-12 14:41:20"},
        {"ordinal": 3, "time": "2024-03-12 14:41:45"},
    ]


def test_a_form_without_seconds_stores_nothing(tmp_path, settings):
    """id: ADR-0005"""
    spec = spec_of(
        TELEGRAM_LINES, kind="whatsapp", clock="android", name="Ohne Sekunden"
    )
    spec = replace(
        spec, lines=tuple(replace(line, attachments=()) for line in spec.lines)
    )
    export = write_chat_export(tmp_path / "e" / "chat", spec)

    run_chat_import(settings, export)

    assert "line_seconds" not in metadata_of(the_unit(settings))


def test_the_body_and_the_fingerprint_are_those_the_minute_precise_functions_write(
    tmp_path, settings
):
    """Seconds are stored elsewhere: the body is ``render_segment``'s output and the
    fingerprint ``conversation_fingerprint``'s, both to the minute, as before.

    id: ADR-0005
    """
    spec = spec_of(TELEGRAM_LINES)
    export = write_chat_export(tmp_path / "e" / "chat", spec)
    conversation = importer.read_conversation(export, zone=settings.time_zone)
    zone = ArchiveStorage(settings.output_dir, zone=settings.time_zone).zone

    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    body = (unit_dir / BODY_FILENAME).read_text(encoding="utf-8")

    assert ":20" not in body and ":45" not in body
    assert "[2024-03-12 14:41] Anna:" in body
    assert metadata_of(unit_dir)[
        "conversation_fingerprint"
    ] == conversation_fingerprint(conversation.messages, zone)
    # A digest rebuilt from the stored body alone, which has no seconds, is the same.
    rebuilt = importer.messages_from_body(body)
    assert (
        conversation_fingerprint(rebuilt, zone)
        == metadata_of(unit_dir)["conversation_fingerprint"]
    )


def test_a_refresh_adds_the_seconds_to_a_unit_imported_without_them(tmp_path, settings):
    """id: ADR-0005"""
    export = write_chat_export(tmp_path / "e" / "chat", spec_of(TELEGRAM_LINES))
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    imported = metadata_of(unit_dir)
    stored = imported.pop("line_seconds")
    write_metadata(unit_dir, imported)
    body_before = (unit_dir / BODY_FILENAME).read_bytes()

    report = run_chat_import(settings, export, refresh=True)

    assert report.metadata_refreshed == 1
    assert metadata_of(unit_dir)["line_seconds"] == stored
    assert (unit_dir / BODY_FILENAME).read_bytes() == body_before
    # Nothing more to say the next time.
    again = run_chat_import(settings, export, refresh=True)
    assert (again.refreshed, again.metadata_refreshed) == (0, 0)


def test_the_fingerprint_guard_still_stops_a_refresh_by_another_conversation(
    tmp_path, settings
):
    """Seconds are never added from an export that is not this conversation.

    id: ADR-0005
    """
    export = write_chat_export(tmp_path / "e" / "chat", spec_of(TELEGRAM_LINES))
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    imported = metadata_of(unit_dir)
    imported.pop("line_seconds")
    write_metadata(unit_dir, imported)
    other = tuple(
        replace(line, text=f"{line.text} anders") if line.text else line
        for line in TELEGRAM_LINES
    )
    write_chat_export(export, spec_of(other))

    report = run_chat_import(settings, export, refresh=True)

    assert report.refresh_refused >= 1
    assert "line_seconds" not in metadata_of(unit_dir)


def test_the_backfill_cannot_add_the_seconds(tmp_path, settings):
    """The stored body has no second to read them from.

    id: ADR-0005
    """
    export = write_chat_export(tmp_path / "e" / "chat", spec_of(TELEGRAM_LINES))
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    older = metadata_of(unit_dir)
    older.pop("line_seconds")
    older.pop("media_lines")
    write_metadata(unit_dir, older)

    run_media_lines_backfill(settings)

    assert "line_seconds" not in metadata_of(unit_dir)


def test_stored_seconds_are_carried_across_a_refresh_from_an_export_without_them(
    tmp_path, settings
):
    """The same conversation exported again on a phone that shows minutes only: the
    body is unchanged, so the seconds an earlier export gave still describe it.

    id: ADR-0005
    """
    spec = spec_of(TELEGRAM_LINES, kind="whatsapp", clock="ios", name="Gleich")
    spec = replace(
        spec, lines=tuple(replace(line, attachments=()) for line in spec.lines)
    )
    export = write_chat_export(tmp_path / "e" / "chat", spec)
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    stored = metadata_of(unit_dir)["line_seconds"]
    assert len(stored) == 3
    write_chat_export(export, replace(spec, clock="android"))

    run_chat_import(settings, export, refresh=True)

    assert metadata_of(unit_dir)["line_seconds"] == stored


def test_stored_seconds_are_not_carried_onto_a_rewritten_body(tmp_path, settings):
    """A line was added before the others: the stored ordinals count the old body, and
    an export that gives no second cannot restate them, so they are dropped. (Eight
    opening lines keep the fingerprint, which reads only those, so this is a refresh.)

    id: ADR-0005
    """
    openers = tuple(ChatLine(at(20 + i, 7), "Anna", f"Zeile {i}") for i in range(8))
    rest = tuple(replace(line, attachments=()) for line in TELEGRAM_LINES)
    spec = spec_of((*openers, *rest), kind="whatsapp", clock="ios", name="Verschoben")
    export = write_chat_export(tmp_path / "e" / "chat", spec)
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    assert len(metadata_of(unit_dir)["line_seconds"]) == 11
    extra = ChatLine(at(41, 30), "Bob", "Dazwischen")
    lines = (*openers, *rest[:2], extra, rest[2])
    write_chat_export(export, replace(spec, clock="android", lines=lines))

    report = run_chat_import(settings, export, refresh=True)

    assert report.refreshed == 1
    assert "line_seconds" not in metadata_of(unit_dir)


# ---------------------------------------------------------------------------
# Read back checked before it is believed
# ---------------------------------------------------------------------------

BODY = (
    "# Probe\n# Segment 1\n\n"
    "[2024-03-12 14:40] Anna: Hallo\n"
    "[2024-03-12 14:41] Anna: <voice message>\n"
    "[2024-03-12 14:41] Bob: Moment\n"
)


def _spans():
    return chat_spans(BODY)


GOOD = [
    {"ordinal": 1, "time": "2024-03-12 14:40:05"},
    {"ordinal": 2, "time": "2024-03-12 14:41:20"},
    {"ordinal": 3, "time": "2024-03-12 14:41:45"},
]


def test_a_stored_list_that_agrees_with_the_body_is_read():
    """id: ADR-0005"""
    assert line_seconds({"line_seconds": GOOD}, _spans()) == {
        1: datetime(2024, 3, 12, 14, 40, 5),
        2: datetime(2024, 3, 12, 14, 41, 20),
        3: datetime(2024, 3, 12, 14, 41, 45),
    }


@pytest.mark.parametrize(
    "stored",
    [
        pytest.param(None, id="absent"),
        pytest.param("2024-03-12 14:41:20", id="a-string"),
        pytest.param({"ordinal": 2, "time": "2024-03-12 14:41:20"}, id="a-mapping"),
        pytest.param(7, id="a-number"),
        pytest.param([None, "x", 3], id="entries-that-are-no-mappings"),
    ],
)
def test_a_list_that_is_no_list_of_entries_gives_nothing(stored):
    """id: ADR-0005"""
    assert line_seconds({"line_seconds": stored}, _spans()) == {}


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param(
            {"ordinal": True, "time": "2024-03-12 14:41:20"}, id="ordinal-is-a-bool"
        ),
        pytest.param(
            {"ordinal": "2", "time": "2024-03-12 14:41:20"}, id="ordinal-is-a-string"
        ),
        pytest.param({"ordinal": 0, "time": "2024-03-12 14:41:20"}, id="ordinal-zero"),
        pytest.param(
            {"ordinal": 9, "time": "2024-03-12 14:41:20"}, id="ordinal-past-the-body"
        ),
        pytest.param({"ordinal": 2, "time": "2024-03-12 14:41"}, id="no-seconds"),
        pytest.param(
            {"ordinal": 2, "time": "2024-03-12 14:41:61"}, id="no-such-second"
        ),
        pytest.param({"ordinal": 2, "time": "2024-03-12T14:41:20"}, id="wrong-shape"),
        pytest.param(
            {"ordinal": 2, "time": "2024-03-12 14:41:20Z"}, id="offset-suffix"
        ),
        pytest.param({"ordinal": 2, "time": 1710250880}, id="time-is-a-number"),
        pytest.param(
            {"ordinal": 2, "time": "2024-03-12 14:42:20"},
            id="another-minute-than-the-line",
        ),
        pytest.param(
            {"ordinal": 2, "time": "2024-03-13 14:41:20"},
            id="another-day-than-the-line",
        ),
        pytest.param({"ordinal": 2}, id="no-time"),
    ],
)
def test_an_entry_the_body_does_not_support_is_ignored(entry):
    """id: ADR-0005"""
    assert line_seconds({"line_seconds": [entry]}, _spans()) == {}


def test_an_ordinal_named_twice_is_believed_for_neither():
    """id: ADR-0005"""
    twice = [GOOD[1], {"ordinal": 2, "time": "2024-03-12 14:41:21"}, GOOD[0]]

    assert line_seconds({"line_seconds": twice}, _spans()) == {
        1: datetime(2024, 3, 12, 14, 40, 5)
    }


def test_reading_never_raises_on_odd_input():
    """id: ADR-0005"""
    assert line_seconds(None, _spans()) == {}
    assert (
        line_seconds(
            {"line_seconds": [{"ordinal": 10**30, "time": "\x00" * 100}]}, _spans()
        )
        == {}
    )


# ---------------------------------------------------------------------------
# The reconstruction of a lone voice note by the second
# ---------------------------------------------------------------------------


def _unit(
    tmp_path: Path,
    lines: list[str],
    files: list[str],
    seconds: list[dict] | None = None,
):
    unit_dir = tmp_path / "unit"
    unit_dir.mkdir()
    body = "# Telegram Probe\n# Segment 1\n\n" + "".join(f"{line}\n" for line in lines)
    (unit_dir / BODY_FILENAME).write_text(body, encoding="utf-8")
    for name in files:
        (unit_dir / name).write_bytes(b"placeholder")
    metadata = {
        "kind": "chat",
        "platform": "telegram",
        "message_id": "message1",
        "documents": [BODY_FILENAME, *files],
    }
    if seconds is not None:
        metadata["line_seconds"] = seconds
    return unit_dir, body, metadata


def _sec(*stamps: str) -> list[dict]:
    """``line_seconds`` for the body lines in order, from their ``HH:MM:SS`` (14 o'clock, 12 March)."""
    return [
        {"ordinal": i, "time": f"2024-03-12 {stamp}"}
        for i, stamp in enumerate(stamps, start=1)
    ]


ANNA_VOICE = f"[{MINUTE}] Anna: <voice message>"
HELLO = "[2024-03-12 14:40] Anna: Hallo"


def test_another_speaker_in_the_minute_no_longer_refuses_when_the_seconds_differ(
    tmp_path,
):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    seconds = _sec("14:40:05", "14:41:20", "14:41:45")
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20], seconds)

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert (entry["file"], entry["ordinal"], entry["speaker"], entry["how"]) == (
        VOICE_20,
        2,
        "Anna",
        "reconstructed",
    )


def test_without_stored_seconds_the_same_unit_is_refused_by_the_minute_rule(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20])

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_another_speaker_in_the_very_same_second_refuses_the_link(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    seconds = _sec("14:40:05", "14:41:20", "14:41:20")
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20], seconds)

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_a_stamp_in_another_second_than_the_voice_line_refuses_the_link(tmp_path):
    """Both in the minute 14:41, so the minute rule would link them: the second is not the line's.

    id: ADR-0005
    """
    lines = [HELLO, ANNA_VOICE]
    unit_dir, body, metadata = _unit(
        tmp_path, lines, [VOICE_20], _sec("14:40:05", "14:41:21")
    )

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_the_stamp_equal_to_the_voice_lines_second_links_it(tmp_path):
    """id: ADR-0005"""
    unit_dir, body, metadata = _unit(
        tmp_path, [HELLO, ANNA_VOICE], [VOICE_20], _sec("14:40:05", "14:41:20")
    )

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert entry["ordinal"] == 2


CAPTION = f"[{MINUTE}] Anna: Hier die Aufnahme"


def test_a_captioned_carrier_and_a_lost_voice_line_of_one_speaker_are_told_apart_by_the_second(
    tmp_path,
):
    """The unit holds the file of the captioned note (stamp :20); the ``<voice message>``
    line of the same speaker, at :50, lost its own. The minute cannot tell them apart;
    the second does: the file is not the voice line's.

    id: ADR-0005
    """
    lines = [HELLO, CAPTION, ANNA_VOICE]
    seconds = _sec("14:40:05", "14:41:20", "14:41:50")
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20], seconds)

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_the_same_pair_links_the_voice_line_when_the_stamp_is_its_second(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, CAPTION, ANNA_VOICE]
    seconds = _sec("14:40:05", "14:41:20", "14:41:50")
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_50], seconds)

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert (entry["ordinal"], entry["file"]) == (3, VOICE_50)


def test_a_captioned_line_in_the_stamps_own_second_refuses_the_link(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, CAPTION, ANNA_VOICE]
    seconds = _sec("14:40:05", "14:41:50", "14:41:50")
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_50], seconds)

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_without_stored_seconds_the_captioned_pair_is_linked_as_wave_135_did(tmp_path):
    """The known wrong link of wave 135, kept where no second is stored.

    id: ADR-0005
    """
    lines = [HELLO, CAPTION, ANNA_VOICE]
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20])

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert entry["ordinal"] == 3


def test_a_line_without_a_stored_second_of_another_speaker_still_refuses(tmp_path):
    """Only the voice line's second is stored: the minute rule applies to the rest.

    id: ADR-0005
    """
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    unit_dir, body, metadata = _unit(
        tmp_path, lines, [VOICE_20], [{"ordinal": 2, "time": "2024-03-12 14:41:20"}]
    )

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_an_unreadable_second_in_the_file_name_falls_back_to_the_minute_rule(tmp_path):
    """id: ADR-0005"""
    odd = "audio_1@12-03-2024_14-41-75.ogg"
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    unit_dir, body, metadata = _unit(
        tmp_path, lines, [odd], _sec("14:40:05", "14:41:20", "14:41:45")
    )

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


@pytest.mark.parametrize(
    "tampered",
    [
        pytest.param("14:41", id="no-seconds"),
        pytest.param(None, id="not-a-list"),
    ],
)
def test_a_tampered_list_is_ignored_and_the_minute_rule_decides(tmp_path, tampered):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    seconds = (
        [
            {"ordinal": 2, "time": f"2024-03-12 {tampered}"},
            {"ordinal": 3, "time": "2024-03-12 14:41:45"},
        ]
        if tampered
        else "nonsense"
    )
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20], seconds)

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_a_list_for_another_minute_than_the_line_is_ignored(tmp_path):
    """Entries that say 15:41 for a line that stands at 14:41 would let a wrong link
    through if believed: they are read as absent, and the minute rule refuses.

    id: ADR-0005
    """
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    seconds = [
        {"ordinal": 2, "time": "2024-03-12 15:41:20"},
        {"ordinal": 3, "time": "2024-03-12 15:41:45"},
    ]
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20], seconds)

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


# ---------------------------------------------------------------------------
# A refresh applies the same rule to a stored link
# ---------------------------------------------------------------------------


def _stored(file: str, ordinal: int, speaker: str = "Anna") -> dict:
    return {
        "media_lines": [
            {
                "file": file,
                "source": "",
                "message_id": "",
                "ordinal": ordinal,
                "minute": MINUTE,
                "speaker": speaker,
                "how": "reconstructed",
            }
        ]
    }


def test_a_stored_link_beside_another_speaker_in_another_second_is_carried(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    seconds = _sec("14:40:05", "14:41:20", "14:41:45")
    unit_dir, body, _ = _unit(tmp_path, lines, [VOICE_20], seconds)

    [kept] = carried_forward([], _stored(VOICE_20, 2), body, unit_dir, seconds=seconds)

    assert (kept["file"], kept["ordinal"]) == (VOICE_20, 2)


def test_a_stored_link_beside_another_speaker_in_the_same_second_is_dropped(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    seconds = _sec("14:40:05", "14:41:20", "14:41:20")
    unit_dir, body, _ = _unit(tmp_path, lines, [VOICE_20], seconds)

    assert (
        carried_forward([], _stored(VOICE_20, 2), body, unit_dir, seconds=seconds) == []
    )


def test_a_stored_link_whose_stamp_is_not_its_lines_second_is_dropped(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE]
    seconds = _sec("14:40:05", "14:41:21")
    unit_dir, body, _ = _unit(tmp_path, lines, [VOICE_20], seconds)

    assert (
        carried_forward([], _stored(VOICE_20, 2), body, unit_dir, seconds=seconds) == []
    )


def test_a_stored_link_without_seconds_is_judged_by_the_minute_as_before(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: Moment"]
    unit_dir, body, _ = _unit(tmp_path, lines, [VOICE_20])

    assert carried_forward([], _stored(VOICE_20, 2), body, unit_dir) == []


# ---------------------------------------------------------------------------
# The minute rule's avoidable refusals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(f"[{MINUTE}] Bob: <photo>", id="photo-line"),
        pytest.param(
            f"[{MINUTE}] Bob: <photo, not included in the export>", id="photo-left-out"
        ),
        pytest.param(f"[{MINUTE}] Bob: <sticker>", id="sticker"),
        pytest.param(f"[{MINUTE}] Bob: <video>", id="video"),
        pytest.param(f"[{MINUTE}] Bob: <animation>", id="animation"),
    ],
)
def test_a_line_that_cannot_have_carried_a_voice_file_does_not_refuse_in_the_same_second(
    tmp_path, other
):
    """Narrowing applies only where the line's second is stored: then a picture in the
    stamp's own second is no second candidate.

    id: ADR-0005
    """
    seconds = _sec("14:40:05", "14:41:20", "14:41:20")
    unit_dir, body, metadata = _unit(
        tmp_path, [HELLO, ANNA_VOICE, other], [VOICE_20], seconds
    )

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert entry["ordinal"] == 2


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(f"[{MINUTE}] Bob: Hier die Aufnahme", id="text-line"),
        pytest.param(
            f"[{MINUTE}] Bob: <photo> mit Text", id="caption-after-a-placeholder-shape"
        ),
        pytest.param(
            f"[{MINUTE}] Bob: <photo>\nzweite Zeile", id="placeholder-then-more"
        ),
        pytest.param(f"[{MINUTE}] Bob: <file>", id="a-file-could-be-audio"),
        pytest.param(f"[{MINUTE}] Bob: <voice message>", id="another-voice-line"),
        pytest.param(
            f"[{MINUTE}] Bob: <voice message, not included in the export>",
            id="a-voice-line-left-out",
        ),
        pytest.param(
            f"[{MINUTE}] (system): <voice message>",
            id="a-nameless-line-that-carries-a-voice-file",
        ),
    ],
)
def test_a_line_that_could_have_carried_the_file_still_refuses(tmp_path, other):
    """A voice line the export left out is not excluded: a later refresh from an export
    made without media writes that placeholder over a line whose file the unit kept.

    id: ADR-0005
    """
    unit_dir, body, metadata = _unit(tmp_path, [HELLO, ANNA_VOICE, other], [VOICE_20])

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_the_narrowed_rule_applies_to_a_stored_link_too(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, f"[{MINUTE}] Bob: <photo>"]
    seconds = _sec("14:40:05", "14:41:20", "14:41:20")
    unit_dir, body, _ = _unit(tmp_path, lines, [VOICE_20], seconds)

    assert (
        len(carried_forward([], _stored(VOICE_20, 2), body, unit_dir, seconds=seconds))
        == 1
    )


def test_a_stored_link_whose_carrier_reads_left_out_is_still_carried_beside_it(
    tmp_path,
):
    """``test_a_reconstructed_link_survives_a_refresh_from_an_export_made_without_media``'s
    shape, with another speaker's left-out voice line in the minute: refused as before.

    id: ADR-0005
    """
    left_out = "<voice message, not included in the export>"
    lines = [HELLO, f"[{MINUTE}] Anna: {left_out}", f"[{MINUTE}] Bob: {left_out}"]
    unit_dir, body, _ = _unit(tmp_path, lines, [VOICE_20])

    assert carried_forward([], _stored(VOICE_20, 2), body, unit_dir) == []


# ---------------------------------------------------------------------------
# Through a real import, whatever the machine's zone
# ---------------------------------------------------------------------------


def _reconstructed_through_import(
    tmp_path: Path, settings, lines
) -> tuple[dict, list[dict]]:
    export = write_chat_export(tmp_path / "e" / "chat", spec_of(lines))
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    older = metadata_of(unit_dir)
    older.pop("media_lines")
    write_metadata(unit_dir, older)
    run_media_lines_backfill(settings)
    stored = metadata_of(unit_dir)
    return stored, stored.get("media_lines", [])


@pytest.mark.parametrize("zone", ["UTC", "Pacific/Auckland", "America/Los_Angeles"])
def test_a_real_import_links_by_the_second_whatever_the_machine_zone(
    tmp_path, settings_for, machine_zone, zone
):
    """id: ADR-0005"""
    machine_zone(zone)
    settings = settings_for(tmp_path / "box")
    lines = (
        tg(at(40, 5), "Anna", "Hallo", 1),
        tg(at(41, 20), "Anna", "", 2, attachments=(f"voice_messages/{VOICE_20}",)),
        tg(at(41, 45), "Bob", "Moment", 3),
    )

    stored, links = _reconstructed_through_import(tmp_path, settings, lines)

    assert [e["time"] for e in stored["line_seconds"]] == [
        "2024-03-12 14:40:05",
        "2024-03-12 14:41:20",
        "2024-03-12 14:41:45",
    ]
    assert [(e["file"], e["ordinal"], e["speaker"], e["how"]) for e in links] == [
        (VOICE_20, 2, "Anna", "reconstructed")
    ]


@pytest.mark.parametrize("zone", ["UTC", "Pacific/Auckland"])
def test_a_real_import_refuses_the_same_second_whatever_the_machine_zone(
    tmp_path, settings_for, machine_zone, zone
):
    """id: ADR-0005"""
    machine_zone(zone)
    settings = settings_for(tmp_path / "box")
    lines = (
        tg(at(40, 5), "Anna", "Hallo", 1),
        tg(at(41, 20), "Anna", "", 2, attachments=(f"voice_messages/{VOICE_20}",)),
        tg(at(41, 20), "Bob", "Moment", 3),
    )

    _, links = _reconstructed_through_import(tmp_path, settings, lines)

    assert links == []


def test_the_second_is_stored_on_the_declared_zones_clock(tmp_path, settings_for):
    """A Telegram title that states another offset than the declared zone's is
    written on the declared zone's clock, as the body's minute is.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "box")
    export = write_chat_export(tmp_path / "e" / "chat", spec_of(TELEGRAM_LINES))
    page = next((export).glob("messages*.html"))
    page.write_text(
        page.read_text(encoding="utf-8").replace("UTC+01:00", "UTC+09:00"),
        encoding="utf-8",
    )

    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    body = (unit_dir / BODY_FILENAME).read_text(encoding="utf-8")
    stored = metadata_of(unit_dir)["line_seconds"]

    for entry, minute in zip(
        stored,
        [line.split("]")[0][1:] for line in body.splitlines() if line.startswith("[")],
    ):
        assert entry["time"][:16] == minute


# ---------------------------------------------------------------------------
# A nameless line may carry a voice file; without stored seconds nothing is narrowed
# ---------------------------------------------------------------------------


def _second_page_message(
    sent_at: datetime, *, sender: str, text: str, media: str, joined: bool, n: int
) -> str:
    """One ``div.message`` as Telegram writes it on a page after the first."""
    name = "" if joined else f'<div class="from_name">{sender}</div>'
    stamp = f"{sent_at:%d.%m.%Y %H:%M:%S} UTC+01:00"
    body = f'<div class="text">{text}</div>' if text else ""
    anchor = (
        f'<div class="media_wrap clearfix"><a class="media clearfix pull_left block_link media_voice_message" '
        f'href="voice_messages/{media}"><div class="fill pull_left"></div><div class="body">'
        f'<div class="title bold">Voice message</div><div class="status details">00:05, 7.6 KB</div>'
        f"</div></a></div>"
    )
    return (
        f'<div class="message default clearfix{" joined" if joined else ""}" id="message{n}"><div class="body">'
        f'<div class="pull_right date details" title="{stamp}">x</div>{name}{body}{anchor}</div></div>'
    )


def test_a_captioned_voice_note_that_opens_a_page_is_not_linked_to_another_speakers_line(
    tmp_path, settings
):
    """Telegram's parser resets the remembered sender per page, so a ``joined`` message
    at the top of ``messages2.html`` has no sender and is written ``(system): <caption>``
    (``importer._line``). It is the carrier of the file; Bob's ``<voice message>`` line
    in the same second lost its own file. Linking the file to Bob names the wrong speaker.

    id: ADR-0005
    """
    other = "audio_2@12-03-2024_14-41-20.ogg"
    export = write_chat_export(
        tmp_path / "e" / "chat", spec_of([tg(at(40, 5), "Anna", "Hallo", 1)])
    )
    (export / "messages2.html").write_text(
        "<html><body>"
        + _second_page_message(
            at(41, 20),
            sender="",
            text="Hier die Aufnahme",
            media=VOICE_20,
            joined=True,
            n=2,
        )
        + _second_page_message(
            at(41, 20), sender="Bob", text="", media=other, joined=False, n=3
        )
        + "</body></html>\n",
        encoding="utf-8",
    )
    (export / "voice_messages").mkdir(exist_ok=True)
    (export / "voice_messages" / VOICE_20).write_bytes(b"placeholder")

    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    body = (unit_dir / BODY_FILENAME).read_text(encoding="utf-8")
    assert f"[{MINUTE}] (system): Hier die Aufnahme" in body
    assert f"[{MINUTE}] Bob: <voice message>" in body
    metadata = metadata_of(unit_dir)
    metadata.pop("media_lines", None)
    write_metadata(unit_dir, metadata)

    run_media_lines_backfill(settings)

    assert metadata_of(unit_dir).get("media_lines", []) == []


def test_a_nameless_line_in_the_stamps_own_second_refuses_the_link(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, f"[{MINUTE}] (system): Hier die Aufnahme", ANNA_VOICE]
    seconds = _sec("14:40:05", "14:41:20", "14:41:20")
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20], seconds)

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_a_nameless_line_in_another_second_does_not_refuse_the_link(tmp_path):
    """id: ADR-0005"""
    lines = [HELLO, f"[{MINUTE}] (system): Anna joined", ANNA_VOICE]
    seconds = _sec("14:40:05", "14:41:05", "14:41:20")
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20], seconds)

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert entry["ordinal"] == 3


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(f"[{MINUTE}] Bob: <photo>", id="another-speakers-photo"),
        pytest.param(f"[{MINUTE}] (system): Bob left", id="system-note"),
        pytest.param(f"[{MINUTE}] Bob: <sticker>", id="sticker"),
    ],
)
def test_without_stored_seconds_a_line_in_the_minute_still_refuses_as_it_did(
    tmp_path, other
):
    """A captioned carrier, a ``<voice message>`` line of the same speaker whose file is
    missing, and another line in the minute: with no second stored nothing tells the
    carrier from the voice line, and narrowing the candidates would link the wrong line.

    id: ADR-0005
    """
    lines = [HELLO, CAPTION, ANNA_VOICE, other]
    unit_dir, body, metadata = _unit(tmp_path, lines, [VOICE_20])

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(f"[{MINUTE}] Bob: <photo>", id="another-speakers-photo"),
        pytest.param(f"[{MINUTE}] (system): Bob left", id="system-note"),
    ],
)
def test_without_stored_seconds_a_stored_link_beside_such_a_line_is_dropped(
    tmp_path, other
):
    """id: ADR-0005"""
    lines = [HELLO, ANNA_VOICE, other]
    unit_dir, body, _ = _unit(tmp_path, lines, [VOICE_20])

    assert carried_forward([], _stored(VOICE_20, 2), body, unit_dir) == []
