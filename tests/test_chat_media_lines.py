"""Feature 42, module 3: which line of a chat carried which file (``media_lines``).

A voice note's transcript is only someone's words if the archive knows which
line of the conversation carried the file. Telegram writes every voice note as
``[t] Anna: <voice message>``, so the line cannot be found again by its text:
import records it, as ``media_lines`` in ``unit_metadata.json``, keyed by the
line's ordinal among the burst's own chat spans and cross-checked by its minute
and speaker.

Older units get the map from ``--refresh`` with the export, or for WhatsApp from
the body alone (``--backfill-media-lines``). Rebuilding a Telegram map without
the export is decision 4 and is not built: those files are counted unlinked.
"""

from __future__ import annotations

import json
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
    (unit_dir / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def as_older_unit(unit_dir: Path) -> dict:
    """The unit as an import before this module left it: no map at all."""
    metadata = metadata_of(unit_dir)
    metadata.pop("media_lines", None)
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


def test_a_whatsapp_voice_note_is_mapped_to_the_line_that_carried_it(tmp_path, settings):
    """WhatsApp states no message id, so the ordinal is the key."""
    spec = whatsapp_voice_note()
    report = run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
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
    """Copied flat, the ``voice_messages/`` directory is gone from the unit; the map keeps it."""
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
    not the original author, who never spoke in this chat."""
    spec = telegram_voice_notes()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    by_id = {entry["message_id"]: entry for entry in metadata_of(unit_dir)["media_lines"]}

    forward = by_id["message202"]
    assert forward["speaker"] == "Bob"
    assert forward["file"] == "audio_2@12-03-2024_15-02-00.ogg"
    assert_line_agrees(unit_dir, forward)
    span = own_chat_spans(unit_dir)[forward["ordinal"] - 1]
    assert span.envelope.passed_on_by.name == "Bob"
    assert [party.name for party in span.envelope.authors] == ["Carol Example"]


def test_a_missing_voice_file_beside_an_audio_file_stays_unlinked(tmp_path, settings):
    """The ``.ogg`` under ``files/`` is the audio file's, never the voice note's:
    with the voice file absent, that line has no file and is counted."""
    spec = telegram_voice_notes()
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    (export / "voice_messages" / "audio_3@12-03-2024_15-04-00.ogg").unlink()

    report = run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    lines = metadata_of(unit_dir)["media_lines"]

    assert [entry["message_id"] for entry in lines] == ["message202", "message203"]
    audio = lines[1]
    assert (audio["file"], audio["source"], audio["ordinal"]) == ("aufnahme.ogg", "files/aufnahme.ogg", 3)
    assert_line_agrees(unit_dir, audio)
    assert (report.media_linked, report.media_unlinked) == (2, 1)


def test_an_unchanged_export_stamps_an_older_unit_for_free(tmp_path, settings):
    """``--refresh`` with the export is path 1: the metadata-only write, nothing re-analysed."""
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
    first line, and the voice note after it to its own span, one ordinal later."""
    part = _pasted_prefix_segment()
    body = render_segment("Chat", part, 1)
    old_body = body.replace("\\[2024-03-12 14:41] Bob", "[2024-03-12 14:41] Bob")
    assert old_body != body
    destinations = {"log.jpg": "log.jpg", "note.opus": "note.opus"}

    escaped = media_lines_for(part, body, destinations, by_id={}, zone=importer.time_frame.DEFAULT_TIME_ZONE)
    unescaped = media_lines_for(part, old_body, destinations, by_id={}, zone=importer.time_frame.DEFAULT_TIME_ZONE)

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
    """The previous burst's tail is ``reference_only``: its lines are another unit's."""
    earlier, voice = _pasted_prefix_segment().messages
    part = Segment(messages=(voice,), context=(earlier,))
    body = render_segment("Chat", part, 2)

    lines = media_lines_for(
        part, body, {"log.jpg": "log.jpg", "note.opus": "note.opus"},
        by_id={}, zone=importer.time_frame.DEFAULT_TIME_ZONE,
    )

    assert [(e["file"], e["ordinal"]) for e in lines] == [("note.opus", 1)]


def test_one_file_two_lines_name_leaves_both_unlinked():
    """Which of the two lines carried it is not in the unit, and is not guessed."""
    _, voice = _pasted_prefix_segment().messages
    again = replace(voice, sent_at=datetime(2024, 3, 12, 14, 43))
    part = Segment(messages=(voice, again))
    body = render_segment("Chat", part, 1)

    assert media_lines_for(
        part, body, {"note.opus": "note.opus"}, by_id={}, zone=importer.time_frame.DEFAULT_TIME_ZONE
    ) == []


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
    lines[3] = replace(lines[3], attachments=("voice_messages/aufnahme.ogg",), reply_to=answers)
    spec = replace(spec, lines=tuple(lines))
    export = write_chat_export(tmp_path / "export", spec)
    (export / "files" / "aufnahme.ogg").write_bytes(b"the audio file")
    (export / "voice_messages" / "aufnahme.ogg").write_bytes(b"the voice note")
    return export


def test_two_files_sharing_a_basename_refreshed_twice_give_exactly_two_files(tmp_path, settings):
    """Before, one copy was made and its name listed twice, so one line's file was
    the other's. The walk reuses the candidate holding the same bytes."""
    run_chat_import(settings, _two_files_one_name(tmp_path))
    run_chat_import(settings, _two_files_one_name(tmp_path, "message201"), refresh=True)
    report = run_chat_import(settings, _two_files_one_name(tmp_path, "message203"), refresh=True)
    unit_dir = the_unit(settings)
    metadata = metadata_of(unit_dir)

    assert report.refreshed == 1
    assert sorted(p.name for p in unit_dir.glob("aufnahme*")) == ["aufnahme.ogg", "aufnahme_2.ogg"]
    sources = {e["source"]: e["file"] for e in metadata["media_lines"]}
    assert sources["files/aufnahme.ogg"] == "aufnahme.ogg"
    assert sources["voice_messages/aufnahme.ogg"] == "aufnahme_2.ogg"
    assert (unit_dir / "aufnahme.ogg").read_bytes() == b"the audio file"
    assert (unit_dir / "aufnahme_2.ogg").read_bytes() == b"the voice note"
    assert metadata["documents"].count("aufnahme.ogg") == 1
    assert "aufnahme_2.ogg" in metadata["documents"]


def test_an_older_unit_gets_its_second_file_once_and_says_so(tmp_path, settings, capsys):
    """An import before the walk kept one copy. A refresh brings the second in as
    ``NAME_2`` - counted and printed - and renames nothing already there."""
    run_chat_import(settings, _two_files_one_name(tmp_path))
    unit_dir = the_unit(settings)
    (unit_dir / "aufnahme_2.ogg").unlink()
    metadata = as_older_unit(unit_dir)
    metadata["documents"] = [BODY_FILENAME, "audio_2@12-03-2024_15-02-00.ogg", "aufnahme.ogg", "aufnahme.ogg"]
    write_metadata(unit_dir, metadata)
    capsys.readouterr()

    report = run_chat_import(settings, _two_files_one_name(tmp_path, "message201"), refresh=True)
    out = capsys.readouterr().out

    assert report.media_suffixed == [f"{ArchiveStorage(settings.output_dir).relative_dir(unit_dir)}/aufnahme_2.ogg"]
    assert "1 file(s) shared a name with another file of their burst" in out
    assert (unit_dir / "aufnahme.ogg").read_bytes() == b"the audio file"
    assert (unit_dir / "aufnahme_2.ogg").read_bytes() == b"the voice note"


# ---------------------------------------------------------------------------
# Keeping a stored map
# ---------------------------------------------------------------------------


def test_write_metadata_without_a_map_keeps_the_stored_one(tmp_path, settings):
    spec = whatsapp_voice_note()
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    stored = metadata_of(unit_dir)["media_lines"]
    conversation = importer.read_conversation(export)
    part = Segment(messages=tuple(conversation.messages))

    importer._write_metadata(
        unit_dir, conversation, part, 1, 1, export, "sha256:x", "", [], [],
        documents=None, media_map=None, zone=settings.time_zone, source_zone=settings.time_zone,
    )

    assert metadata_of(unit_dir)["media_lines"] == stored


def test_a_backfilled_map_survives_a_later_refresh_without_the_file(tmp_path, settings):
    """The export came back without its media folder: the refresh still has the
    unit's own copy, so the line keeps its file.

    Eight opening lines come first: the fingerprint reads only those, so the
    edit after them is a refresh rather than another conversation."""
    voice = whatsapp_voice_note()
    opening = tuple(
        replace(voice.lines[0], sent_at=voice.lines[0].sent_at - timedelta(minutes=10 - i), text=f"Zeile {i}")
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

    edited = replace(spec, lines=(*spec.lines[:-1], replace(spec.lines[-1], text="anders")))
    write_chat_export(export, edited)
    (export / WHATSAPP_VOICE_FILE).unlink()
    report = run_chat_import(settings, export, refresh=True)
    [after_rewrite] = metadata_of(unit_dir)["media_lines"]

    assert report.refreshed == 1
    for entry in (kept, after_rewrite):
        assert (entry["file"], entry["ordinal"], entry["minute"], entry["speaker"]) == (
            backfilled["file"], backfilled["ordinal"], backfilled["minute"], backfilled["speaker"]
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
    own lines name is linked by neither."""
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

    keyed = lambda lines: [(e["file"], e["ordinal"], e["minute"], e["speaker"]) for e in lines]
    expected = [
        ("00000001-AUDIO-2024-03-12-09-01-00.opus", 2, "2024-03-12 09:01", "Anna"),
        ("00000002-PHOTO-2024-03-12-09-02-00.jpg", 3, "2024-03-12 09:02", "Ralf"),
        ("PTT-20240312-WA0003.opus", 4, "2024-03-12 09:03", "Anna"),
        ("scan.pdf", 5, "2024-03-12 09:04", "Ralf"),
    ]
    assert keyed(backfilled) == expected
    assert {(e["how"], e["source"], e["message_id"]) for e in backfilled} == {("body", "", "")}
    # Import named the two paths apart and copied both; the body cannot.
    assert keyed(imported)[:4] == expected
    assert (preview.linked, preview.units) == (report.linked, report.units) == (4, 1)
    assert report.unlinked >= 1
    assert "Linked 4 file(s) in 1 unit(s)" in out


def test_the_backfill_leaves_a_unit_that_has_a_map_alone(tmp_path, settings):
    spec = whatsapp_voice_note()
    run_chat_import(settings, write_chat_export(tmp_path / "export" / spec.name, spec))
    unit_dir = the_unit(settings)
    before = (unit_dir / UNIT_METADATA_FILENAME).read_bytes()

    report = run_media_lines_backfill(settings)

    assert (report.units, report.already_had) == (0, 1)
    assert (unit_dir / UNIT_METADATA_FILENAME).read_bytes() == before


def test_a_telegram_unit_without_its_export_is_counted_not_reconstructed(tmp_path, settings, capsys):
    """Decision 4 is open: the body says only ``<voice message>``, so the backfill
    writes nothing and says the export is what links it."""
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


@pytest.mark.parametrize(
    "extra, refusal",
    [
        (["--refresh"], "--backfill-media-lines cannot be combined with --refresh or --reparse."),
        (["--refresh", "--reparse"], "--backfill-media-lines cannot be combined with --refresh or --reparse."),
        (["--process"], "--process and --backfill-media-lines cannot be combined."),
        (["--from", "/nonexistent/export"], "--backfill-media-lines reads the archive, not an export; omit --from."),
    ],
)
def test_the_backfill_flag_is_refused_beside_an_import(tmp_path, settings_for, capsys, extra, refusal):
    archive = tmp_path / "archive"
    args = build_parser().parse_args(["import-chat", "--backfill-media-lines", *extra])
    run_import_chat(settings_for(archive), args)

    assert refusal in capsys.readouterr().out
    assert not archive.exists() or not any(archive.rglob(UNIT_METADATA_FILENAME))


def test_the_module_entry_point_refuses_the_same(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        "email_to_disk.settings.resolve_or_exit", lambda **kwargs: object()
    )
    assert importer.main(["--backfill-media-lines", "--refresh"]) == 1
    assert importer.main(["--backfill-media-lines", "--from", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "--backfill-media-lines cannot be combined with --refresh or --reparse." in out
    assert "--backfill-media-lines reads the archive, not an export; omit --from." in out


# ---------------------------------------------------------------------------
# Review of module 3
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stored", [5, True, "aufnahme.ogg"])
def test_a_stored_map_that_is_no_list_is_treated_as_absent(tmp_path, settings, stored):
    """A hand-edited ``media_lines`` must not stop the refresh of every burst after it."""
    export = write_chat_export(tmp_path / "export", whatsapp_voice_note())
    run_chat_import(settings, export)
    unit_dir = the_unit(settings)
    metadata = metadata_of(unit_dir)
    good = metadata["media_lines"]
    metadata["media_lines"] = stored
    write_metadata(unit_dir, metadata)

    run_chat_import(settings, export, refresh=True)

    assert metadata_of(unit_dir)["media_lines"] == good


def test_a_file_whose_bytes_changed_in_the_export_stays_a_document_of_its_unit(tmp_path, settings):
    """The new bytes come in under a new name; the old file is still on disk, with
    whatever was made from it, and must stay claimed as an input of the unit."""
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
    assert (unit_dir / sources["files/aufnahme.ogg"]).read_bytes() == b"the audio file, re-encoded"
    assert sources["files/aufnahme.ogg"] in metadata["documents"]
    assert len(metadata["documents"]) == len(set(metadata["documents"]))


def test_two_export_paths_with_the_same_bytes_are_two_files_and_two_links(tmp_path, settings):
    """Pinned on purpose: one shared copy would be one file named by two lines,
    and then neither line could be linked."""
    export = _two_files_one_name(tmp_path)
    (export / "voice_messages" / "aufnahme.ogg").write_bytes(b"the audio file")

    run_chat_import(settings, export)
    metadata = metadata_of(the_unit(settings))

    sources = {e["source"]: e["file"] for e in metadata["media_lines"]}
    assert {sources["files/aufnahme.ogg"], sources["voice_messages/aufnahme.ogg"]} == {
        "aufnahme.ogg", "aufnahme_2.ogg",
    }
