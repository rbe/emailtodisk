"""Feature 42, module 3: which line of a chat carried which file (``media_lines``).

A voice note's transcript is only someone's words if the archive knows which
line of the conversation carried the file. Telegram writes every voice note as
``[t] Anna: <voice message>``, so the line cannot be found again by its text:
import records it, as ``media_lines`` in ``unit_metadata.json``, keyed by the
line's ordinal among the burst's own chat spans and cross-checked by its minute
and speaker.

Older units get the map from ``--refresh`` with the export, or from the body
alone (``--backfill-media-lines``): WhatsApp's markers name the file; a Telegram
map is reconstructed only where nothing contradicts it (decision 4a), and every
other Telegram file is counted unlinked.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from email_to_disk.acquire.chat import importer
from email_to_disk.acquire.chat.importer import (
    media_lines_for,
    render_segment,
    run_chat_import,
    run_media_lines_backfill,
)
from email_to_disk.acquire.chat.media_lines import (
    carried_forward,
    reconstructed_telegram_lines,
    stamp_contradicts,
)
from email_to_disk.acquire.chat.messages import ChatMessage
from email_to_disk.acquire.chat.segmentation import Segment
from email_to_disk.archive.chat_spans import CHAT_LINE, chat_spans
from email_to_disk.archive.envelope import SpanKind
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)
from email_to_disk.cli import build_parser, run_import_chat
from tests.fixtures.chat import (
    WHATSAPP_VOICE_FILE,
    telegram_forward_voice_and_line_break,
    telegram_voice_notes,
    whatsapp_voice_note,
    write_chat_export,
)

TELEGRAM_VOICE = "voice_messages/audio_1@12-03-2024_14-41-00.ogg"


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "box")


def the_unit(settings) -> Path:
    [unit_dir] = ArchiveStorage(settings.output_dir).list_unit_dirs()
    return unit_dir


def metadata_of(unit_dir: Path) -> dict:
    return json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def write_metadata(unit_dir: Path, metadata: dict) -> None:
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )


def as_older_unit(unit_dir: Path) -> dict:
    """The unit as an import before this module left it: no map, and no stored seconds."""
    metadata = metadata_of(unit_dir)
    metadata.pop("media_lines", None)
    metadata.pop("line_seconds", None)
    write_metadata(unit_dir, metadata)
    return metadata


def own_chat_spans(unit_dir: Path):
    body = (unit_dir / BODY_FILENAME).read_text(encoding="utf-8")
    return [
        span
        for span in chat_spans(body)
        if span.kind == SpanKind.CHAT.value and not span.reference_only
    ]


def assert_line_agrees(unit_dir: Path, entry: dict) -> None:
    """The cross-check the index makes: the span at ``ordinal`` states this minute and speaker."""
    span = own_chat_spans(unit_dir)[entry["ordinal"] - 1]
    prefix = CHAT_LINE.match(span.text.split("\n", 1)[0])
    assert prefix is not None
    assert prefix.group(1) == entry["minute"]
    assert prefix.group("who") == entry["speaker"]


# ---------------------------------------------------------------------------
# At import
# ---------------------------------------------------------------------------


def test_a_whatsapp_voice_note_is_mapped_to_the_line_that_carried_it(
    tmp_path, settings
):
    """WhatsApp states no message id, so the ordinal is the key.

    id: ADR-0005
    """
    spec = whatsapp_voice_note()
    report = run_chat_import(
        settings, write_chat_export(tmp_path / "export" / spec.name, spec)
    )
    unit_dir = the_unit(settings)
    metadata = metadata_of(unit_dir)

    assert metadata["media_lines"] == [
        {
            "file": WHATSAPP_VOICE_FILE,
            "source": WHATSAPP_VOICE_FILE,
            "message_id": "",
            "ordinal": 2,
            "minute": "2024-03-12 14:41",
            "speaker": "Anna",
            "how": "export",
        }
    ]
    assert metadata["documents"] == [BODY_FILENAME, WHATSAPP_VOICE_FILE]
    assert_line_agrees(unit_dir, metadata["media_lines"][0])
    assert (report.media_linked, report.media_unlinked) == (1, 0)


def test_a_telegram_voice_note_keeps_its_export_path_and_message_id(tmp_path, settings):
    """Copied flat, the ``voice_messages/`` directory is gone from the unit; the map keeps it.

    id: ADR-0005
    """
    spec = telegram_forward_voice_and_line_break()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    [entry] = metadata_of(unit_dir)["media_lines"]

    assert entry == {
        "file": "audio_1@12-03-2024_14-41-00.ogg",
        "source": TELEGRAM_VOICE,
        "message_id": "message102",
        "ordinal": 2,
        "minute": "2024-03-12 14:41",
        "speaker": "Anna",
        "how": "export",
    }
    assert (unit_dir / entry["file"]).is_file()
    assert_line_agrees(unit_dir, entry)


def test_a_forwarded_voice_note_links_to_its_forwarder(tmp_path, settings):
    """The line's speaker is who passed it on: the cross-check reads the forwarder,
    not the original author, who never spoke in this chat.

    id: ADR-0005
    """
    spec = telegram_voice_notes()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    by_id = {
        entry["message_id"]: entry for entry in metadata_of(unit_dir)["media_lines"]
    }

    forward = by_id["message202"]
    assert forward["speaker"] == "Bob"
    assert forward["file"] == "audio_2@12-03-2024_15-02-00.ogg"
    assert_line_agrees(unit_dir, forward)
    span = own_chat_spans(unit_dir)[forward["ordinal"] - 1]
    assert span.envelope.passed_on_by.name == "Bob"
    assert [party.name for party in span.envelope.authors] == ["Carol Example"]


def test_a_missing_voice_file_beside_an_audio_file_stays_unlinked(tmp_path, settings):
    """The ``.ogg`` under ``files/`` is the audio file's, never the voice note's:
    with the voice file absent, that line has no file and is counted.

    id: ADR-0005
    """
    spec = telegram_voice_notes()
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    (export / "voice_messages" / "audio_3@12-03-2024_15-04-00.ogg").unlink()

    report = run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    lines = metadata_of(unit_dir)["media_lines"]

    assert [entry["message_id"] for entry in lines] == ["message202", "message203"]
    audio = lines[1]
    assert (audio["file"], audio["source"], audio["ordinal"]) == (
        "aufnahme.ogg",
        "files/aufnahme.ogg",
        3,
    )
    assert_line_agrees(unit_dir, audio)
    assert (report.media_linked, report.media_unlinked) == (2, 1)


def test_an_unchanged_export_stamps_an_older_unit_for_free(tmp_path, settings):
    """``--refresh`` with the export is path 1: the metadata-only write, nothing re-analysed.

    id: ADR-0005
    """
    spec = whatsapp_voice_note()
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    computed = metadata_of(unit_dir)["media_lines"]
    as_older_unit(unit_dir)
    body_before = (unit_dir / BODY_FILENAME).read_bytes()

    first = run_chat_import(settings, export, refresh=True)
    second = run_chat_import(settings, export, refresh=True)

    assert first.metadata_refreshed == 1 and first.refreshed == 0
    assert metadata_of(unit_dir)["media_lines"] == computed
    assert (unit_dir / BODY_FILENAME).read_bytes() == body_before
    assert second.metadata_refreshed == 0


# ---------------------------------------------------------------------------
# The pure function, on bodies import never writes any more
# ---------------------------------------------------------------------------


def _pasted_prefix_segment() -> Segment:
    first = ChatMessage(
        sent_at=datetime(2024, 3, 12, 14, 40),
        sender="Anna",
        text="Log von gestern <angehängt: log.jpg>\n[2024-03-12 14:41] Bob: alte Zeile",
        attachments=("log.jpg",),
    )
    voice = ChatMessage(
        sent_at=datetime(2024, 3, 12, 14, 42),
        sender="Anna",
        text="<angehängt: note.opus>",
        attachments=("note.opus",),
    )
    return Segment(messages=(first, voice))


def test_a_pasted_prefix_in_an_old_body_does_not_move_either_link():
    """RC22: a body written before the escape holds the pasted line unescaped, and
    it starts a span of its own. The message holding it still links to its own
    first line, and the voice note after it to its own span, one ordinal later.

    id: ADR-0005
    """
    part = _pasted_prefix_segment()
    body = render_segment("Chat", part, 1)
    old_body = body.replace("\\[2024-03-12 14:41] Bob", "[2024-03-12 14:41] Bob")
    assert old_body != body
    destinations = {"log.jpg": "log.jpg", "note.opus": "note.opus"}

    escaped = media_lines_for(
        part, body, destinations, by_id={}, zone=importer.time_frame.DEFAULT_TIME_ZONE
    )
    unescaped = media_lines_for(
        part,
        old_body,
        destinations,
        by_id={},
        zone=importer.time_frame.DEFAULT_TIME_ZONE,
    )

    assert [(e["file"], e["ordinal"], e["minute"]) for e in escaped] == [
        ("log.jpg", 1, "2024-03-12 14:40"),
        ("note.opus", 2, "2024-03-12 14:42"),
    ]
    assert [(e["file"], e["ordinal"], e["minute"]) for e in unescaped] == [
        ("log.jpg", 1, "2024-03-12 14:40"),
        ("note.opus", 3, "2024-03-12 14:42"),
    ]
    assert all(e["speaker"] == "Anna" for e in unescaped)


def test_carried_context_is_not_counted_and_its_files_are_not_linked():
    """The previous burst's tail is ``reference_only``: its lines are another unit's.

    id: ADR-0005
    """
    earlier, voice = _pasted_prefix_segment().messages
    part = Segment(messages=(voice,), context=(earlier,))
    body = render_segment("Chat", part, 2)

    lines = media_lines_for(
        part,
        body,
        {"log.jpg": "log.jpg", "note.opus": "note.opus"},
        by_id={},
        zone=importer.time_frame.DEFAULT_TIME_ZONE,
    )

    assert [(e["file"], e["ordinal"]) for e in lines] == [("note.opus", 1)]


def test_one_file_two_lines_name_leaves_both_unlinked():
    """Which of the two lines carried it is not in the unit, and is not guessed.

    id: ADR-0005
    """
    _, voice = _pasted_prefix_segment().messages
    again = replace(voice, sent_at=datetime(2024, 3, 12, 14, 43))
    part = Segment(messages=(voice, again))
    body = render_segment("Chat", part, 1)

    assert (
        media_lines_for(
            part,
            body,
            {"note.opus": "note.opus"},
            by_id={},
            zone=importer.time_frame.DEFAULT_TIME_ZONE,
        )
        == []
    )


# ---------------------------------------------------------------------------
# Basename collisions
# ---------------------------------------------------------------------------


def _two_files_one_name(tmp_path, answers: str = "") -> Path:
    """A Telegram export whose voice note and audio file share a basename.

    ``answers`` makes the last voice note a reply to that message: the body
    changes, so ``--refresh`` rewrites it and copies the media again, while
    the conversation fingerprint, which reads only time, sender and text,
    does not - an edit to the text would have the refresh refused.
    """
    spec = telegram_voice_notes()
    lines = list(spec.lines)
    lines[3] = replace(
        lines[3], attachments=("voice_messages/aufnahme.ogg",), reply_to=answers
    )
    spec = replace(spec, lines=tuple(lines))
    export = write_chat_export(tmp_path / "export", spec)
    (export / "files" / "aufnahme.ogg").write_bytes(b"the audio file")
    (export / "voice_messages" / "aufnahme.ogg").write_bytes(b"the voice note")
    return export


def test_two_files_sharing_a_basename_refreshed_twice_give_exactly_two_files(
    tmp_path, settings
):
    """Before, one copy was made and its name listed twice, so one line's file was
    the other's. The walk reuses the candidate holding the same bytes.

    id: ADR-0005
    """
    run_chat_import(settings, _two_files_one_name(tmp_path))
    run_chat_import(settings, _two_files_one_name(tmp_path, "message201"), refresh=True)
    report = run_chat_import(
        settings, _two_files_one_name(tmp_path, "message203"), refresh=True
    )
    unit_dir = the_unit(settings)
    metadata = metadata_of(unit_dir)

    assert report.refreshed == 1
    assert sorted(p.name for p in unit_dir.glob("aufnahme*")) == [
        "aufnahme.ogg",
        "aufnahme_2.ogg",
    ]
    sources = {e["source"]: e["file"] for e in metadata["media_lines"]}
    assert sources["files/aufnahme.ogg"] == "aufnahme.ogg"
    assert sources["voice_messages/aufnahme.ogg"] == "aufnahme_2.ogg"
    assert (unit_dir / "aufnahme.ogg").read_bytes() == b"the audio file"
    assert (unit_dir / "aufnahme_2.ogg").read_bytes() == b"the voice note"
    assert metadata["documents"].count("aufnahme.ogg") == 1
    assert "aufnahme_2.ogg" in metadata["documents"]


def test_an_older_unit_gets_its_second_file_once_and_says_so(
    tmp_path, settings, capsys
):
    """An import before the walk kept one copy. A refresh brings the second in as
    ``NAME_2`` - counted and printed - and renames nothing already there.

    id: ADR-0005
    """
    run_chat_import(settings, _two_files_one_name(tmp_path))
    unit_dir = the_unit(settings)
    (unit_dir / "aufnahme_2.ogg").unlink()
    metadata = as_older_unit(unit_dir)
    metadata["documents"] = [
        BODY_FILENAME,
        "audio_2@12-03-2024_15-02-00.ogg",
        "aufnahme.ogg",
        "aufnahme.ogg",
    ]
    write_metadata(unit_dir, metadata)
    capsys.readouterr()

    report = run_chat_import(
        settings, _two_files_one_name(tmp_path, "message201"), refresh=True
    )
    out = capsys.readouterr().out

    assert report.media_suffixed == [
        f"{ArchiveStorage(settings.output_dir).relative_dir(unit_dir)}/aufnahme_2.ogg"
    ]
    assert "1 file(s) shared a name with another file of their burst" in out
    assert (unit_dir / "aufnahme.ogg").read_bytes() == b"the audio file"
    assert (unit_dir / "aufnahme_2.ogg").read_bytes() == b"the voice note"


# ---------------------------------------------------------------------------
# Keeping a stored map
# ---------------------------------------------------------------------------


def test_write_metadata_without_a_map_keeps_the_stored_one(tmp_path, settings):
    """id: ADR-0005"""
    spec = whatsapp_voice_note()
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    stored = metadata_of(unit_dir)["media_lines"]
    conversation = importer.read_conversation(export)
    part = Segment(messages=tuple(conversation.messages))

    importer._write_metadata(
        unit_dir,
        conversation,
        part,
        1,
        1,
        export,
        "sha256:x",
        "",
        [],
        [],
        documents=None,
        media_map=None,
        zone=settings.time_zone,
        source_zone=settings.time_zone,
    )

    assert metadata_of(unit_dir)["media_lines"] == stored


def test_a_backfilled_map_survives_a_later_refresh_without_the_file(tmp_path, settings):
    """The export came back without its media folder: the refresh still has the
    unit's own copy, so the line keeps its file.

    Eight opening lines come first: the fingerprint reads only those, so the
    edit after them is a refresh rather than another conversation.

    id: ADR-0005
    """
    voice = whatsapp_voice_note()
    opening = tuple(
        replace(
            voice.lines[0],
            sent_at=voice.lines[0].sent_at - timedelta(minutes=10 - i),
            text=f"Zeile {i}",
        )
        for i in range(8)
    )
    spec = replace(voice, lines=(*opening, *voice.lines))
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    as_older_unit(unit_dir)
    run_media_lines_backfill(settings)
    [backfilled] = metadata_of(unit_dir)["media_lines"]
    assert backfilled["how"] == "body"

    (export / WHATSAPP_VOICE_FILE).unlink()
    run_chat_import(settings, export, refresh=True)
    [kept] = metadata_of(unit_dir)["media_lines"]

    edited = replace(
        spec, lines=(*spec.lines[:-1], replace(spec.lines[-1], text="anders"))
    )
    write_chat_export(export, edited)
    (export / WHATSAPP_VOICE_FILE).unlink()
    report = run_chat_import(settings, export, refresh=True)
    [after_rewrite] = metadata_of(unit_dir)["media_lines"]

    assert report.refreshed == 1
    for entry in (kept, after_rewrite):
        assert (entry["file"], entry["ordinal"], entry["minute"], entry["speaker"]) == (
            backfilled["file"],
            backfilled["ordinal"],
            backfilled["minute"],
            backfilled["speaker"],
        )
    assert WHATSAPP_VOICE_FILE in metadata_of(unit_dir)["documents"]


# ---------------------------------------------------------------------------
# --backfill-media-lines
# ---------------------------------------------------------------------------


def _three_marker_forms(directory: Path) -> Path:
    directory.mkdir(parents=True)
    (directory / "_chat.txt").write_text(
        "\n".join(
            [
                "[12.03.2024, 09:00:00] Anna: Guten Morgen",
                "[12.03.2024, 09:01:00] Anna: <angehängt: 00000001-AUDIO-2024-03-12-09-01-00.opus>",
                "[12.03.2024, 09:02:00] Ralf: <attached: 00000002-PHOTO-2024-03-12-09-02-00.jpg>",
                "[12.03.2024, 09:03:00] Anna: PTT-20240312-WA0003.opus (Datei angehängt)",
                "[12.03.2024, 09:04:00] Ralf: scan.pdf (file attached)",
                "[12.03.2024, 09:05:00] Anna: <angehängt: Media/twice.opus>",
                "[12.03.2024, 09:06:00] Ralf: <angehängt: Andere/twice.opus>",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    for name in (
        "00000001-AUDIO-2024-03-12-09-01-00.opus",
        "00000002-PHOTO-2024-03-12-09-02-00.jpg",
        "PTT-20240312-WA0003.opus",
        "scan.pdf",
    ):
        (directory / name).write_bytes(name.encode())
    (directory / "Media").mkdir()
    (directory / "Media" / "twice.opus").write_bytes(b"same bytes")
    (directory / "Andere").mkdir()
    (directory / "Andere" / "twice.opus").write_bytes(b"same bytes")
    return directory


def test_the_whatsapp_backfill_reads_all_three_marker_forms_and_agrees_with_import(
    tmp_path, settings, capsys
):
    """The body keeps each marker as the export wrote it; the ordinals the
    backfill finds are the ones import computed, by construction. A basename two
    own lines name is linked by neither.

    id: ADR-0005
    """
    run_chat_import(settings, _three_marker_forms(tmp_path / "export"))
    unit_dir = the_unit(settings)
    imported = metadata_of(unit_dir)["media_lines"]
    as_older_unit(unit_dir)
    capsys.readouterr()

    preview = run_media_lines_backfill(settings, dry_run=True)
    assert "media_lines" not in metadata_of(unit_dir)
    report = run_media_lines_backfill(settings)
    out = capsys.readouterr().out
    backfilled = metadata_of(unit_dir)["media_lines"]

    def keyed(lines):
        return [(e["file"], e["ordinal"], e["minute"], e["speaker"]) for e in lines]

    expected = [
        ("00000001-AUDIO-2024-03-12-09-01-00.opus", 2, "2024-03-12 09:01", "Anna"),
        ("00000002-PHOTO-2024-03-12-09-02-00.jpg", 3, "2024-03-12 09:02", "Ralf"),
        ("PTT-20240312-WA0003.opus", 4, "2024-03-12 09:03", "Anna"),
        ("scan.pdf", 5, "2024-03-12 09:04", "Ralf"),
    ]
    assert keyed(backfilled) == expected
    assert {(e["how"], e["source"], e["message_id"]) for e in backfilled} == {
        ("body", "", "")
    }
    # Import named the two paths apart and copied both; the body cannot.
    assert keyed(imported)[:4] == expected
    assert (preview.linked, preview.units) == (report.linked, report.units) == (4, 1)
    assert report.unlinked >= 1
    assert "Linked 4 file(s) in 1 unit(s)" in out


def test_the_backfill_leaves_a_unit_that_has_a_map_alone(tmp_path, settings):
    """id: ADR-0005"""
    spec = whatsapp_voice_note()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    before = (unit_dir / UNIT_METADATA_FILENAME).read_bytes()

    report = run_media_lines_backfill(settings)

    assert (report.units, report.already_had) == (0, 1)
    assert (unit_dir / UNIT_METADATA_FILENAME).read_bytes() == before


def test_a_telegram_unit_without_its_export_is_counted_not_reconstructed(
    tmp_path, settings, capsys
):
    """Two own ``<voice message>`` lines and an audio file: the body cannot say
    which line carried which, so the backfill writes nothing (decision 4a) and
    says the export is what links them.

    id: ADR-0005
    """
    spec = telegram_voice_notes()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    as_older_unit(unit_dir)
    before = (unit_dir / UNIT_METADATA_FILENAME).read_bytes()
    capsys.readouterr()

    report = run_media_lines_backfill(settings)
    out = capsys.readouterr().out

    assert (unit_dir / UNIT_METADATA_FILENAME).read_bytes() == before
    assert (report.linked, report.awaiting_export) == (0, 3)
    assert "import-chat --refresh" in out


# ---------------------------------------------------------------------------
# Telegram without the export: reconstructed where nothing contradicts it
# ---------------------------------------------------------------------------

LONE_VOICE = "audio_1@12-03-2024_14-41-00.ogg"


def test_a_lone_telegram_voice_note_is_reconstructed_where_nothing_contradicts_it(
    tmp_path, settings, capsys
):
    """One own ``<voice message>`` line, one file in Telegram's voice form, no
    audio file beside it: the line is the one import found. The link says it
    was reconstructed and names no export path or message id. The
    ``<voice message, not included in the export>`` line carried no file, so it
    contradicts nothing.

    id: ADR-0005
    """
    spec = telegram_forward_voice_and_line_break()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    [imported] = metadata_of(unit_dir)["media_lines"]
    as_older_unit(unit_dir)
    capsys.readouterr()

    preview = run_media_lines_backfill(settings, dry_run=True)
    assert "media_lines" not in metadata_of(unit_dir)
    report = run_media_lines_backfill(settings)
    out = capsys.readouterr().out
    [entry] = metadata_of(unit_dir)["media_lines"]

    assert entry == {**imported, "source": "", "message_id": "", "how": "reconstructed"}
    assert entry["file"] == LONE_VOICE
    assert_line_agrees(unit_dir, entry)
    assert (preview.reconstructed, report.reconstructed, report.awaiting_export) == (
        1,
        1,
        0,
    )
    assert (report.units, report.linked) == (1, 0)
    assert "Reconstructed 1 Telegram voice note(s)" in out


def _telegram_unit(
    tmp_path: Path, lines: list[str], files: list[str]
) -> tuple[Path, str, dict]:
    """A Telegram unit written by hand: its body's own lines and the files it holds."""
    unit_dir = tmp_path / "unit"
    unit_dir.mkdir()
    body = "# Telegram Probe\n# Segment 1 of 1\n\n" + "".join(
        f"{line}\n" for line in lines
    )
    (unit_dir / BODY_FILENAME).write_text(body, encoding="utf-8")
    for name in files:
        (unit_dir / name).write_bytes(b"placeholder")
    metadata = {
        "kind": "chat",
        "platform": "telegram",
        "message_id": "message1",
        "documents": [BODY_FILENAME, *files],
    }
    return unit_dir, body, metadata


HELLO = "[2024-03-12 14:40] Anna: Hallo"
VOICE = "[2024-03-12 14:41] Anna: <voice message>"


@pytest.mark.parametrize(
    "lines, files",
    [
        pytest.param(
            [HELLO, VOICE, "[2024-03-12 14:43] Bob: <voice message>"],
            [LONE_VOICE],
            id="two-voice-lines",
        ),
        pytest.param(
            [HELLO, "[2024-03-12 14:42] Bob: Hallo"], [LONE_VOICE], id="no-voice-line"
        ),
        pytest.param(
            [HELLO, VOICE],
            [LONE_VOICE, "audio_2@12-03-2024_14-43-00.ogg"],
            id="two-voice-files",
        ),
        pytest.param([HELLO, VOICE], ["audio_1.ogg"], id="not-telegram-voice-form"),
        pytest.param(
            [HELLO, VOICE],
            ["audio_1@12-03-2024_14-41-00_2.ogg"],
            id="collision-suffixed",
        ),
        pytest.param(
            [HELLO, VOICE, "[2024-03-12 14:42] Bob: <audio file>"],
            [LONE_VOICE],
            id="audio-file-line",
        ),
        pytest.param(
            [HELLO, VOICE], [LONE_VOICE, "aufnahme.opus"], id="other-audio-file"
        ),
        pytest.param(
            [HELLO, VOICE], [LONE_VOICE, "AUFNAHME.OGG"], id="other-audio-file-upper"
        ),
    ],
)
def test_a_telegram_link_anything_contradicts_is_not_reconstructed(
    tmp_path, lines, files
):
    """Decision 4a: unknown beats a guess. Each case leaves the voice file open to
    another line, or the line open to another file.

    id: ADR-0005
    """
    unit_dir, body, metadata = _telegram_unit(tmp_path, lines, files)

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_an_audio_file_outside_the_documents_still_contradicts(tmp_path):
    """The unit's folder is what holds the files: one the stored list forgot is still there.

    id: ADR-0005
    """
    unit_dir, body, metadata = _telegram_unit(
        tmp_path, [HELLO, VOICE], [LONE_VOICE, "aufnahme.ogg"]
    )
    metadata["documents"] = [BODY_FILENAME, LONE_VOICE]

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_a_listed_voice_file_the_unit_lost_refuses_the_reconstruction(tmp_path):
    """The stored list names a second audio file the folder no longer holds: the
    file that is left may be that other line's, so nothing is linked.

    id: ADR-0005
    """
    unit_dir, body, metadata = _telegram_unit(
        tmp_path,
        [HELLO, "[2024-03-12 14:40] Bob: Hier die Aufnahme", VOICE],
        [LONE_VOICE],
    )
    metadata["documents"].append("audio_2@12-03-2024_14-40-30.ogg")

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_a_voice_file_the_documents_do_not_list_is_not_linked(tmp_path, settings):
    """Only a file the unit claims as its input is linked; one merely lying in
    the folder refuses, and is never the link.

    id: ADR-0005
    """
    unit_dir, body, metadata = _telegram_unit(tmp_path, [HELLO, VOICE], [LONE_VOICE])
    metadata["documents"] = [BODY_FILENAME]

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_a_stored_link_whose_ordinal_is_no_integer_is_not_carried_forward(tmp_path):
    """id: ADR-0005"""
    unit_dir, body, _ = _telegram_unit(tmp_path, [VOICE], [LONE_VOICE])
    stored = {
        "media_lines": [
            {
                "file": LONE_VOICE,
                "source": "",
                "message_id": "",
                "ordinal": True,
                "minute": "2024-03-12 14:41",
                "speaker": "Anna",
                "how": "reconstructed",
            }
        ]
    }

    assert carried_forward([], stored, body, unit_dir) == []


@pytest.mark.parametrize(
    "lines, ordinal, speaker",
    [
        pytest.param(
            [HELLO, VOICE, "[2024-03-12 14:42] Bob: <photo>"],
            2,
            "Anna",
            id="beside-a-photo",
        ),
        pytest.param(
            [
                HELLO,
                "[2024-03-12 14:41] Bob (forwarded from Carol Example): <voice message>",
            ],
            2,
            "Bob",
            id="a-forward-is-its-forwarder's",
        ),
        pytest.param(
            [
                HELLO,
                "[2024-03-12 14:42] Bob: <audio file, not included in the export>",
                VOICE,
            ],
            3,
            "Anna",
            id="an-audio-file-the-export-left-out",
        ),
    ],
)
def test_a_lone_voice_note_is_linked_whatever_else_the_burst_holds(
    tmp_path, lines, ordinal, speaker
):
    """A photo is no audio, a forward's line is its forwarder's, and a line whose
    file the export left out carried none.

    id: ADR-0005
    """
    unit_dir, body, metadata = _telegram_unit(
        tmp_path, lines, [LONE_VOICE, "photo_1@12-03-2024.jpg"]
    )

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert (entry["file"], entry["ordinal"], entry["speaker"]) == (
        LONE_VOICE,
        ordinal,
        speaker,
    )
    assert (entry["source"], entry["message_id"], entry["how"]) == (
        "",
        "",
        "reconstructed",
    )


def _stamped(day: str, clock: str) -> str:
    return f"audio_1@{day}_{clock}.ogg"


@pytest.mark.parametrize(
    "file, minute, contradicts",
    [
        pytest.param(
            _stamped("12-03-2024", "14-41-00"),
            "2024-03-12 14:41",
            False,
            id="same-minute",
        ),
        pytest.param(
            _stamped("12-03-2024", "14-41-59"),
            "2024-03-12 14:41",
            False,
            id="last-second",
        ),
        pytest.param(
            _stamped("12-03-2024", "14-42-00"),
            "2024-03-12 14:41",
            True,
            id="one-minute-after",
        ),
        pytest.param(
            _stamped("12-03-2024", "14-40-59"),
            "2024-03-12 14:41",
            True,
            id="one-minute-before",
        ),
        pytest.param(
            _stamped("12-03-2024", "14-43-00"),
            "2024-03-12 14:41",
            True,
            id="two-minutes-after",
        ),
        pytest.param(
            _stamped("12-03-2024", "14-39-59"),
            "2024-03-12 14:41",
            True,
            id="two-minutes-before",
        ),
        pytest.param(
            _stamped("12-03-2024", "09-41-00"), "2024-03-12 14:41", True, id="hours-off"
        ),
        pytest.param(
            _stamped("13-03-2024", "14-41-00"),
            "2024-03-12 14:41",
            True,
            id="date-differs",
        ),
        pytest.param(
            _stamped("12-03-2023", "14-41-00"),
            "2024-03-12 14:41",
            True,
            id="year-differs",
        ),
        pytest.param(
            _stamped("12-03-2024", "23-59-30"),
            "2024-03-13 00:00",
            True,
            id="across-midnight-minute-off",
        ),
        pytest.param(
            _stamped("13-03-2024", "00-00-10"),
            "2024-03-12 23:59",
            True,
            id="across-midnight-minute-off-back",
        ),
        pytest.param(
            _stamped("12-03-2024", "23-58-00"),
            "2024-03-13 00:00",
            True,
            id="across-midnight-two",
        ),
        pytest.param(
            _stamped("13-03-2024", "00-00-10"),
            "2024-03-13 00:00",
            False,
            id="across-midnight-same",
        ),
        pytest.param(
            "fooaudio_1@12-03-2024_09-41-00.ogg",
            "2024-03-12 14:41",
            False,
            id="junk-before",
        ),
        pytest.param(
            "voice_messages/" + _stamped("12-03-2024", "09-41-00"),
            "2024-03-12 14:41",
            False,
            id="path-prefix",
        ),
        pytest.param(
            "../" + _stamped("12-03-2024", "09-41-00"),
            "2024-03-12 14:41",
            False,
            id="dotdot-prefix",
        ),
        pytest.param(
            _stamped("12-03-2024", "09-41-00") + "\n",
            "2024-03-12 14:41",
            False,
            id="trailing-newline",
        ),
        pytest.param("audio_1.ogg", "2024-03-12 14:41", False, id="no-stamp"),
        pytest.param("aufnahme.ogg", "2024-03-12 14:41", False, id="other-name"),
        pytest.param(
            "audio_1@31-02-2024_14-41-00.ogg",
            "2024-03-12 14:41",
            False,
            id="no-such-date",
        ),
        pytest.param(
            "audio_1@12-03-2024_25-41-00.ogg",
            "2024-03-12 14:41",
            False,
            id="no-such-time",
        ),
        pytest.param(
            "audio_1@12-03-2024_14-41.ogg",
            "2024-03-12 14:41",
            False,
            id="malformed-stamp",
        ),
        pytest.param(
            _stamped("12-03-2024", "14-41-00"),
            "not a minute",
            False,
            id="line-minute-unreadable",
        ),
    ],
)
def test_the_stamp_in_the_file_name_contradicts_a_line_it_cannot_be_the_time_of(
    file, minute, contradicts
):
    """The owner confirmed on 22 November 2026: the stamp is the local time of
    sending, so the line's minute (the declared zone's wall clock) and the stamp's
    minute are compared as wall-clock text, with no slack. A name that is not in
    Telegram's voice form, or has no readable stamp, or a line with no readable
    minute, contradicts nothing.

    id: ADR-0005
    """
    assert stamp_contradicts(file, minute) is contradicts


@pytest.fixture
def machine_zone(monkeypatch):
    """Pin the machine's zone, and put it back; the result must not depend on it."""

    def pin(name: str) -> None:
        monkeypatch.setenv("TZ", name)
        time.tzset()

    yield pin
    monkeypatch.undo()
    time.tzset()


@pytest.mark.parametrize("zone", ["UTC", "Pacific/Auckland", "America/Los_Angeles"])
def test_the_stamp_check_does_not_depend_on_the_machine_zone(machine_zone, zone):
    """Both sides are wall clock on the declared zone: no machine zone, no DST, enters.
    2024-03-31 02:30 does not exist in Europe/Berlin and is read the same everywhere.

    id: ADR-0005
    """
    machine_zone(zone)

    assert (
        stamp_contradicts(_stamped("12-03-2024", "14-41-30"), "2024-03-12 14:41")
        is False
    )
    assert (
        stamp_contradicts(_stamped("12-03-2024", "14-43-00"), "2024-03-12 14:41")
        is True
    )
    assert (
        stamp_contradicts(_stamped("31-03-2024", "03-00-10"), "2024-03-31 02:59")
        is True
    )
    assert (
        stamp_contradicts(_stamped("31-03-2024", "03-00-10"), "2024-03-31 03:00")
        is False
    )
    assert (
        stamp_contradicts(_stamped("31-03-2024", "03-00-10"), "2024-03-31 02:30")
        is True
    )
    assert (
        stamp_contradicts(_stamped("12-03-2024", "09-41-00"), "2024-03-12 14:41")
        is True
    )


@pytest.mark.parametrize("zone", ["UTC", "Pacific/Auckland"])
def test_reconstruction_gives_the_same_answer_on_any_machine_zone(
    tmp_path, machine_zone, zone
):
    """id: ADR-0005"""
    machine_zone(zone)
    unit_dir, body, metadata = _telegram_unit(tmp_path, [HELLO, VOICE], [LONE_VOICE])
    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)
    assert entry["file"] == LONE_VOICE

    (tmp_path / "other").mkdir()
    other, other_body, other_meta = _telegram_unit(
        tmp_path / "other", [HELLO, VOICE], [_stamped("12-03-2024", "09-41-00")]
    )
    assert reconstructed_telegram_lines(other, other_body, other_meta) == []


def test_a_stamp_that_contradicts_the_only_voice_line_refuses_the_link(tmp_path):
    """The stamp says 09:41 and the line says 14:41: not the same moment on any
    reading of the clock, so the file is left to the export.

    id: ADR-0005
    """
    unit_dir, body, metadata = _telegram_unit(
        tmp_path, [HELLO, VOICE], [_stamped("12-03-2024", "09-41-00")]
    )

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


@pytest.mark.parametrize(
    "stamp, linked",
    [("14-41-00", True), ("14-41-59", True), ("14-42-00", False), ("14-40-59", False)],
)
def test_the_tolerance_is_zero_the_stamp_has_exactly_the_lines_minute(
    tmp_path, stamp, linked
):
    """The line's minute is the send time floored to the minute and the stamp is that
    time to the second, so an honest stamp has exactly the line's minute.

    id: ADR-0005
    """
    unit_dir, body, metadata = _telegram_unit(
        tmp_path, [HELLO, VOICE], [_stamped("12-03-2024", stamp)]
    )

    assert bool(reconstructed_telegram_lines(unit_dir, body, metadata)) is linked


def test_a_name_with_no_stamp_or_a_malformed_one_is_decided_as_before(tmp_path):
    """A name outside Telegram's voice form is refused by the form check, as before,
    whatever the stamp would say. A name in the form whose stamp is no date
    (31 February) is linked as before: an unreadable stamp contradicts nothing.

    id: ADR-0005
    """
    for name in ("audio_1.ogg", "audio_1@12-03-2024_14-41.ogg"):
        (tmp_path / name).mkdir()
        unit_dir, body, metadata = _telegram_unit(
            tmp_path / name, [HELLO, VOICE], [name]
        )
        assert reconstructed_telegram_lines(unit_dir, body, metadata) == []

    impossible = "audio_1@31-02-2024_14-41-00.ogg"
    (tmp_path / "impossible").mkdir()
    unit_dir, body, metadata = _telegram_unit(
        tmp_path / "impossible", [HELLO, VOICE], [impossible]
    )
    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)
    assert entry["file"] == impossible


def test_a_captioned_voice_note_beside_another_speakers_voice_line_is_not_linked_to_it(
    tmp_path,
):
    """Wave 127's known wrong link. Anna's voice note carries a caption, so her line
    reads as text and the unit holds her file; Bob's ``<voice message>`` line
    is the only one that reads so, and its file is not in the unit. Anna's file
    stamp is 14:41 and Bob's line is 14:43: it was not his.

    id: ADR-0005
    """
    lines = [
        HELLO,
        "[2024-03-12 14:41] Anna: Hier die Aufnahme",
        "[2024-03-12 14:43] Bob: <voice message>",
    ]
    unit_dir, body, metadata = _telegram_unit(tmp_path, lines, [LONE_VOICE])

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


@pytest.mark.parametrize("gap", [0, 1, 2, 5])
def test_a_captioned_voice_note_beside_another_speakers_voice_line_is_never_linked_to_it(
    tmp_path, gap
):
    """Wave 127's wrong link, at every gap. Anna's captioned voice note reads as text
    and her file is stamped at her time; Bob's ``<voice message>`` line, ``gap``
    minutes later, lost its file. At gap 0 the stamp cannot tell the two lines
    apart and another speaker's line in the minute refuses the link; at the others
    the stamp's minute is not Bob's.

    id: ADR-0005
    """
    bob = f"[2024-03-12 14:{41 + gap}] Bob: <voice message>"
    lines = [HELLO, "[2024-03-12 14:41] Anna: Hier die Aufnahme", bob]
    unit_dir, body, metadata = _telegram_unit(
        tmp_path, lines, [_stamped("12-03-2024", "14-41-20")]
    )

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


@pytest.mark.parametrize(
    "others",
    [
        pytest.param([], id="alone-in-the-minute"),
        pytest.param(
            ["[2024-03-12 14:43] Bob: Moment noch"], id="own-text-line-in-the-minute"
        ),
        pytest.param(
            ["[2024-03-12 14:43] Bob: <voice message, not included in the export>"],
            id="own-lost-voice-line",
        ),
        pytest.param(
            ["[2024-03-12 14:42] Anna: davor", "[2024-03-12 14:44] Anna: danach"],
            id="other-speaker-a-minute-either-side",
        ),
    ],
)
def test_a_voice_line_with_no_other_speaker_in_its_minute_is_linked(tmp_path, others):
    """id: ADR-0005"""
    lines = [HELLO, *others[:1], "[2024-03-12 14:43] Bob: <voice message>", *others[1:]]
    unit_dir, body, metadata = _telegram_unit(
        tmp_path, lines, [_stamped("12-03-2024", "14-43-20")]
    )

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert (entry["speaker"], entry["minute"]) == ("Bob", "2024-03-12 14:43")


@pytest.mark.parametrize(
    "other",
    [
        "[2024-03-12 14:43] Anna: Hier die Aufnahme",
        "[2024-03-12 14:43] Anna: <audio file>",
        "[2024-03-12 14:43] (system): Anna joined the group",
    ],
)
def test_any_line_of_another_speaker_in_the_minute_refuses_the_link(tmp_path, other):
    """A captioned voice note reads as an ordinary text line, so any line of another
    speaker in the same minute could be the one that carried the file.

    id: ADR-0005
    """
    lines = [HELLO, other, "[2024-03-12 14:43] Bob: <voice message>"]
    unit_dir, body, metadata = _telegram_unit(
        tmp_path, lines, [_stamped("12-03-2024", "14-43-20")]
    )

    assert reconstructed_telegram_lines(unit_dir, body, metadata) == []


def test_a_stamp_exactly_one_hour_off_is_refused_and_counted(
    tmp_path, settings, capsys
):
    """KNOWN COST, recorded in wave 135, not an oversight. An export made with its
    clock in another zone than the archive's declared ``time_zone`` has file stamps
    whole hours off the lines' wall clock; the unit does not store the export's
    offset, so every reconstructed link of such an export is refused. They stay
    unlinked, are counted, and are found again from the export.

    id: ADR-0005
    """
    spec = telegram_forward_voice_and_line_break()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    metadata = as_older_unit(unit_dir)
    hour_off = _stamped("12-03-2024", "15-41-00")
    (unit_dir / LONE_VOICE).rename(unit_dir / hour_off)
    metadata["documents"] = [
        hour_off if d == LONE_VOICE else d for d in metadata["documents"]
    ]
    write_metadata(unit_dir, metadata)
    capsys.readouterr()

    report = run_media_lines_backfill(settings)

    assert (report.reconstructed, report.awaiting_export) == (0, 1)
    assert "media_lines" not in metadata_of(unit_dir)


def test_a_stamp_that_matches_the_only_voice_line_links_it_as_before(tmp_path):
    """id: ADR-0005"""
    lines = [
        HELLO,
        "[2024-03-12 14:41] Anna: Hier die Aufnahme",
        "[2024-03-12 14:43] Bob: <voice message>",
    ]
    unit_dir, body, metadata = _telegram_unit(
        tmp_path, lines, [_stamped("12-03-2024", "14-43-20")]
    )

    [entry] = reconstructed_telegram_lines(unit_dir, body, metadata)

    assert (entry["speaker"], entry["minute"], entry["how"]) == (
        "Bob",
        "2024-03-12 14:43",
        "reconstructed",
    )


def test_the_backfill_counts_a_stamp_refusal_as_awaiting_the_export(
    tmp_path, settings, capsys
):
    """A refused file is counted where every other refusal is: a Telegram file still
    unlinked, found again from the export. Nothing is written.

    id: ADR-0005
    """
    spec = telegram_forward_voice_and_line_break()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    metadata = as_older_unit(unit_dir)
    wrong = _stamped("12-03-2024", "09-41-00")
    (unit_dir / LONE_VOICE).rename(unit_dir / wrong)
    metadata["documents"] = [
        wrong if d == LONE_VOICE else d for d in metadata["documents"]
    ]
    write_metadata(unit_dir, metadata)
    before = (unit_dir / UNIT_METADATA_FILENAME).read_bytes()
    capsys.readouterr()

    report = run_media_lines_backfill(settings)

    assert (report.reconstructed, report.awaiting_export, report.units) == (0, 1, 0)
    assert (unit_dir / UNIT_METADATA_FILENAME).read_bytes() == before
    out = capsys.readouterr().out
    assert "import-chat --refresh" in out
    # The one line says why for every refusal it counts, a stamp's among them.
    assert "does not settle which line carried" in out
    assert "does not tie each to one line" not in out


def _stored_link(
    file: str, ordinal: int, minute: str, speaker: str, how: str = "reconstructed"
) -> dict:
    return {
        "media_lines": [
            {
                "file": file,
                "source": "",
                "message_id": "",
                "ordinal": ordinal,
                "minute": minute,
                "speaker": speaker,
                "how": how,
            }
        ]
    }


def test_a_stored_reconstructed_link_the_stamp_now_contradicts_is_dropped(tmp_path):
    """A link an earlier import made while the stamp was not read is a known wrong
    link now: a refresh drops it instead of keeping it.

    id: ADR-0005
    """
    name = _stamped("12-03-2024", "09-41-00")
    unit_dir, body, _ = _telegram_unit(tmp_path, [HELLO, VOICE], [name])
    stored = _stored_link(name, 2, "2024-03-12 14:41", "Anna")

    assert carried_forward([], stored, body, unit_dir) == []


def test_a_stored_reconstructed_link_a_second_speaker_in_its_minute_refuses_is_dropped(
    tmp_path,
):
    """id: ADR-0005"""
    lines = [
        HELLO,
        "[2024-03-12 14:41] Anna: Hier die Aufnahme",
        "[2024-03-12 14:41] Bob: <voice message>",
    ]
    unit_dir, body, _ = _telegram_unit(tmp_path, lines, [LONE_VOICE])
    stored = _stored_link(LONE_VOICE, 3, "2024-03-12 14:41", "Bob")

    assert carried_forward([], stored, body, unit_dir) == []


def test_a_stored_reconstructed_link_nothing_contradicts_is_still_carried(tmp_path):
    """id: ADR-0005"""
    unit_dir, body, _ = _telegram_unit(tmp_path, [HELLO, VOICE], [LONE_VOICE])
    stored = _stored_link(LONE_VOICE, 2, "2024-03-12 14:41", "Anna")

    [kept] = carried_forward([], stored, body, unit_dir)

    assert (kept["file"], kept["how"]) == (LONE_VOICE, "reconstructed")


def test_a_link_the_export_stated_is_never_dropped_by_the_stamp(tmp_path):
    """Only ``how: reconstructed`` is checked: an export-stated link is kept in
    the computed map whatever the file name's stamp says.

    id: ADR-0005
    """
    name = _stamped("12-03-2024", "09-41-00")
    unit_dir, body, _ = _telegram_unit(tmp_path, [HELLO, VOICE], [name])
    stated = {
        "file": name,
        "source": "voice_messages/" + name,
        "message_id": "message2",
        "ordinal": 2,
        "minute": "2024-03-12 14:41",
        "speaker": "Anna",
        "how": "export",
    }
    stored = {"media_lines": [stated]}

    assert carried_forward([stated], stored, body, unit_dir) == [stated]
    assert (
        carried_forward([], stored, body, unit_dir) == []
    )  # not carried, never reconstructed


def test_a_refresh_drops_a_wrong_stored_reconstructed_link_and_counts_nothing_carried(
    tmp_path, settings
):
    """Through the importer: the stored map loses the link, and ``media_carried``
    does not count it.

    id: ADR-0005
    """
    export, unit_dir, _, _ = _reconstructed_unit(tmp_path, settings)
    wrong = _stamped("12-03-2024", "09-41-00")
    (unit_dir / LONE_VOICE).rename(unit_dir / wrong)
    metadata = metadata_of(unit_dir)
    metadata["documents"] = [
        wrong if d == LONE_VOICE else d for d in metadata["documents"]
    ]
    metadata["media_lines"][0]["file"] = wrong
    write_metadata(unit_dir, metadata)
    spec = _opened_telegram()
    without_media = tuple(
        replace(line, attachments=(), missing_media="voice_message")
        if line.attachments
        else line
        for line in spec.lines
    )
    write_chat_export(export, replace(spec, lines=without_media))
    (export / TELEGRAM_VOICE).unlink()

    report = run_chat_import(settings, export, refresh=True)

    assert metadata_of(unit_dir)["media_lines"] == []
    assert report.media_carried == 0


def _opened_telegram():
    """The lone voice note after eight opening lines: the fingerprint reads only
    those, so a change to the voice note's line is a refresh, not another chat."""
    voice = telegram_forward_voice_and_line_break()
    first = voice.lines[0]
    opening = tuple(
        replace(
            first,
            sent_at=first.sent_at - timedelta(minutes=10 - i),
            text=f"Zeile {i}",
            message_id=f"message9{i}",
        )
        for i in range(8)
    )
    return replace(voice, lines=(*opening, *voice.lines))


def _reconstructed_unit(tmp_path: Path, settings) -> tuple[Path, Path, dict, dict]:
    spec = _opened_telegram()
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    [imported] = metadata_of(unit_dir)["media_lines"]
    as_older_unit(unit_dir)
    run_media_lines_backfill(settings)
    [reconstructed] = metadata_of(unit_dir)["media_lines"]
    assert reconstructed["how"] == "reconstructed"
    return export, unit_dir, imported, reconstructed


def _keyed(entry: dict) -> tuple:
    return entry["file"], entry["ordinal"], entry["minute"], entry["speaker"]


def test_a_reconstructed_link_survives_a_refresh_whose_page_names_a_deleted_file(
    tmp_path, settings
):
    """The export's media folder was deleted, its page kept: the page still names
    the file for that line, and the unit still holds it, so the line keeps it -
    restated from the page, which is the export's own statement.

    id: ADR-0005
    """
    export, unit_dir, imported, reconstructed = _reconstructed_unit(tmp_path, settings)

    (export / TELEGRAM_VOICE).unlink()
    report = run_chat_import(settings, export, refresh=True)
    [kept] = metadata_of(unit_dir)["media_lines"]

    assert report.metadata_refreshed == 1
    assert _keyed(kept) == _keyed(reconstructed)
    assert kept == imported
    assert LONE_VOICE in metadata_of(unit_dir)["documents"]


def test_a_reconstructed_link_survives_a_refresh_from_an_export_made_without_media(
    tmp_path, settings
):
    """The export was made again without media: the line now reads ``<voice
    message, not included in the export>`` and the export names no file. The
    unit still holds the file, so the reconstructed link is carried forward.

    id: ADR-0005
    """
    export, unit_dir, _, reconstructed = _reconstructed_unit(tmp_path, settings)
    spec = _opened_telegram()
    without_media = tuple(
        replace(line, attachments=(), missing_media="voice_message")
        if line.attachments
        else line
        for line in spec.lines
    )
    write_chat_export(export, replace(spec, lines=without_media))
    (export / TELEGRAM_VOICE).unlink()

    report = run_chat_import(settings, export, refresh=True)
    [after_rewrite] = metadata_of(unit_dir)["media_lines"]

    assert report.refreshed == 1
    assert (report.media_linked, report.media_unlinked, report.media_carried) == (
        0,
        0,
        1,
    )
    assert "<voice message, not included in the export>" in (
        unit_dir / BODY_FILENAME
    ).read_text(encoding="utf-8")
    assert after_rewrite == reconstructed
    assert_line_agrees(unit_dir, after_rewrite)
    assert LONE_VOICE in metadata_of(unit_dir)["documents"]
    # And a second refresh from the same export has nothing new to say.
    again = run_chat_import(settings, export, refresh=True)
    assert (again.refreshed, again.metadata_refreshed) == (0, 0)
    assert metadata_of(unit_dir)["media_lines"] == [reconstructed]


def test_the_export_replaces_a_reconstructed_map(tmp_path, settings):
    """With the export, the link is the export's: its path, its message id.

    id: ADR-0005
    """
    export, unit_dir, imported, _ = _reconstructed_unit(tmp_path, settings)

    report = run_chat_import(settings, export, refresh=True)

    assert metadata_of(unit_dir)["media_lines"] == [imported]
    assert imported["how"] == "export" and imported["message_id"] == "message102"
    assert report.metadata_refreshed == 1


def test_a_reconstructed_link_a_rewritten_line_no_longer_supports_is_dropped(
    tmp_path, settings
):
    """The carried-forward link is checked against the body it now stands in: a
    line that is no longer a voice note at that place keeps no file.

    id: ADR-0005
    """
    export, unit_dir, _, _ = _reconstructed_unit(tmp_path, settings)
    spec = _opened_telegram()
    edited = tuple(
        replace(line, attachments=(), text="Text statt Sprachnachricht")
        if line.attachments
        else line
        for line in spec.lines
    )
    write_chat_export(export, replace(spec, lines=edited))

    report = run_chat_import(settings, export, refresh=True)

    assert report.refreshed == 1
    assert metadata_of(unit_dir)["media_lines"] == []


def _two_voice_lines(extra: tuple = ()):
    """The opened burst with a second voice note by Anna in the same minute, its file left out."""
    spec = _opened_telegram()
    voice = next(line for line in spec.lines if line.attachments)
    second = replace(
        voice, attachments=(), missing_media="voice_message", message_id="message106"
    )
    lines = []
    for line in spec.lines:
        if line is voice:
            lines.extend([*extra, voice, second])
        elif not line.missing_media:
            lines.append(line)
    return replace(spec, lines=tuple(lines)), voice, second


def _reconstructed_from(tmp_path: Path, settings, spec) -> tuple[Path, Path]:
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    as_older_unit(unit_dir)
    run_media_lines_backfill(settings)
    [entry] = metadata_of(unit_dir)["media_lines"]
    assert (entry["file"], entry["how"]) == (LONE_VOICE, "reconstructed")
    return export, unit_dir


def test_a_reconstructed_link_is_not_carried_onto_another_line_when_its_own_was_deleted(
    tmp_path, settings
):
    """The voice note's message is gone from the export, and the line now at its
    place is another voice note by the same speaker in the same minute. The
    burst's lines moved, so the link is dropped: unknown beats a guess.

    id: ADR-0005
    """
    spec, voice, _ = _two_voice_lines()
    export, unit_dir = _reconstructed_from(tmp_path, settings, spec)
    write_chat_export(
        export,
        replace(spec, lines=tuple(line for line in spec.lines if line is not voice)),
    )

    report = run_chat_import(settings, export, refresh=True)

    assert report.refreshed == 1
    assert (metadata_of(unit_dir)["media_lines"], report.media_carried) == ([], 0)


def test_a_reconstructed_link_is_dropped_when_a_line_before_it_was_deleted(
    tmp_path, settings
):
    """A line before the voice note is deleted and the export made again without
    media: two voice-note lines by one speaker in one minute are left, and the
    stored ordinal now points at the other one.

    id: ADR-0005
    """
    _, voice, _ = _two_voice_lines()
    kurz = replace(voice, attachments=(), text="kurz", message_id="message1015")
    spec, voice, _ = _two_voice_lines(extra=(kurz,))
    export, unit_dir = _reconstructed_from(tmp_path, settings, spec)
    without = tuple(
        replace(line, attachments=(), missing_media="voice_message")
        if line is voice
        else line
        for line in spec.lines
        if line is not kurz
    )
    write_chat_export(export, replace(spec, lines=without))
    (export / TELEGRAM_VOICE).unlink()

    report = run_chat_import(settings, export, refresh=True)

    assert report.refreshed == 1
    assert (metadata_of(unit_dir)["media_lines"], report.media_carried) == ([], 0)


@pytest.mark.parametrize(
    "extra, refusal",
    [
        (
            ["--refresh"],
            "--backfill-media-lines cannot be combined with --refresh or --reparse.",
        ),
        (
            ["--refresh", "--reparse"],
            "--backfill-media-lines cannot be combined with --refresh or --reparse.",
        ),
        (["--process"], "--process and --backfill-media-lines cannot be combined."),
        (
            ["--from", "/nonexistent/export"],
            "--backfill-media-lines reads the archive, not an export; omit --from.",
        ),
    ],
)
def test_the_backfill_flag_is_refused_beside_an_import(
    tmp_path, settings_for, capsys, extra, refusal
):
    """id: ADR-0005"""
    archive = tmp_path / "archive"
    args = build_parser().parse_args(["import-chat", "--backfill-media-lines", *extra])
    run_import_chat(settings_for(archive), args)

    assert refusal in capsys.readouterr().out
    assert not archive.exists() or not any(archive.rglob(UNIT_METADATA_FILENAME))


def test_the_module_entry_point_refuses_the_same(tmp_path, monkeypatch, capsys):
    """id: ADR-0005"""
    monkeypatch.setattr(
        "email_to_disk.settings.resolve_or_exit", lambda **kwargs: object()
    )
    assert importer.main(["--backfill-media-lines", "--refresh"]) == 1
    assert importer.main(["--backfill-media-lines", "--from", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert (
        "--backfill-media-lines cannot be combined with --refresh or --reparse." in out
    )
    assert (
        "--backfill-media-lines reads the archive, not an export; omit --from." in out
    )


# ---------------------------------------------------------------------------
# Review of module 3
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stored", [5, True, "aufnahme.ogg"])
def test_a_stored_map_that_is_no_list_is_treated_as_absent(tmp_path, settings, stored):
    """A hand-edited ``media_lines`` must not stop the refresh of every burst after it.

    id: ADR-0005
    """
    export = write_chat_export(tmp_path / "export", whatsapp_voice_note())
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    metadata = metadata_of(unit_dir)
    good = metadata["media_lines"]
    metadata["media_lines"] = stored
    write_metadata(unit_dir, metadata)

    run_chat_import(settings, export, refresh=True)

    assert metadata_of(unit_dir)["media_lines"] == good


def test_a_file_whose_bytes_changed_in_the_export_stays_a_document_of_its_unit(
    tmp_path, settings
):
    """The new bytes come in under a new name; the old file is still on disk, with
    whatever was made from it, and must stay claimed as an input of the unit.

    id: ADR-0005
    """
    run_chat_import(settings, _two_files_one_name(tmp_path))
    unit_dir = the_unit(settings)
    as_older_unit(unit_dir)
    export = _two_files_one_name(tmp_path, "message201")
    (export / "files" / "aufnahme.ogg").write_bytes(b"the audio file, re-encoded")

    run_chat_import(settings, export, refresh=True)
    metadata = metadata_of(unit_dir)

    assert (unit_dir / "aufnahme.ogg").read_bytes() == b"the audio file"
    assert "aufnahme.ogg" in metadata["documents"]
    sources = {e["source"]: e["file"] for e in metadata["media_lines"]}
    assert (
        unit_dir / sources["files/aufnahme.ogg"]
    ).read_bytes() == b"the audio file, re-encoded"
    assert sources["files/aufnahme.ogg"] in metadata["documents"]
    assert len(metadata["documents"]) == len(set(metadata["documents"]))


def test_two_export_paths_with_the_same_bytes_are_two_files_and_two_links(
    tmp_path, settings
):
    """Pinned on purpose: one shared copy would be one file named by two lines,
    and then neither line could be linked.

    id: ADR-0005
    """
    export = _two_files_one_name(tmp_path)
    (export / "voice_messages" / "aufnahme.ogg").write_bytes(b"the audio file")

    run_chat_import(settings, export)
    metadata = metadata_of(the_unit(settings))

    sources = {e["source"]: e["file"] for e in metadata["media_lines"]}
    assert {sources["files/aufnahme.ogg"], sources["voice_messages/aufnahme.ogg"]} == {
        "aufnahme.ogg",
        "aufnahme_2.ogg",
    }
