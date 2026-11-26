"""Feature 42, module 4: a voice note's words are said by whoever sent it on the line that carried it.

Decision 1a: a chat voice note is its speaker's own message, heard by a
machine. At index time the transcript takes the envelope of the chat line
``media_lines`` links it to (span kind ``voice``), after the line's minute and
speaker are checked against the body as it is then. A photo or a PDF a line
carried stays a ``document`` and gains that line as its passer. Audio attached
to a mail is a ``voice`` span whose speakers come only from what the model
named in it. Every archive here is imported through the real importer, and
each transcript is a sidecar with the row ``convert`` writes, or the real
driver writes it with the fake engine.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive.carrying_line import is_voice_note
from email_to_disk.analysis import attribution, store
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    read_manifest,
    render_manifest,
)
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.convert.driver import run_extraction
from email_to_disk.convert.speech import state
from email_to_disk.index.build import build_index, format_stats
from email_to_disk.index.schema import index_path
from tests.fixtures import speech as fake
from tests.fixtures.chat import (
    WHATSAPP_VOICE_FILE,
    telegram_forward_voice_and_line_break,
    telegram_voice_notes,
    whatsapp_system_and_media,
    whatsapp_voice_note,
    write_chat_export,
)
from tests.fixtures.mailbox import build_eml

BODY = "message_body.txt"
SAID = "Ich bringe die Unterlagen morgen vorbei"
TELEGRAM_FILE = "audio_1@12-03-2024_14-41-00.ogg"
FORWARDED_FILE = "audio_2@12-03-2024_15-02-00.ogg"
RALF = "Ralf Bensmann <ralf@example.test>"
WINTER = timezone(timedelta(hours=1))


# ---------------------------------------------------------------------------
# Building an archive
# ---------------------------------------------------------------------------


def event(quote: str, file: str, actors: tuple[str, ...] = ("Jemand",)) -> Event:
    return Event(
        date="2024-03-12",
        precision="day",
        kind=EventKind.STATEMENT,
        subtype="",
        description="something was said",
        actors=actors,
        source=SourceRef(file=file, quote=quote),
        confidence=0.9,
    )


def save(
    unit: Path, *events: Event, participants: tuple[Participant, ...] = ()
) -> None:
    store.save(
        unit,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=unit.name[-4:],
            sent_at="",
            subject="a subject",
            language="German",
            participants=participants,
            gist="a gist",
            events=tuple(events),
            action_items=(),
            model="m",
            generated_at="2024-06-01T00:00:00+00:00",
        ),
    )


def imported(tmp_path: Path, settings_for, spec) -> tuple[Path, Path]:
    root = tmp_path / "box"
    run_chat_import(
        settings_for(root), write_chat_export(tmp_path / "export" / spec.name, spec)
    )
    [unit] = ArchiveStorage(root).list_unit_dirs()
    return root, unit


def sidecar(unit: Path, source: str, text: str, **record) -> str:
    """The sidecar ``convert`` writes for ``source``, with its manifest row."""
    name = f"{source}.md"
    (unit / name).write_text(f"{text}.\n", encoding="utf-8")
    path = unit / SIDECAR_MANIFEST_NAME
    rows = dict(read_manifest(unit)) if path.exists() else {}
    rows[name] = SidecarRecord(
        source_file=source, extractor="audio", status="converted", **record
    )
    path.write_text(render_manifest(rows), encoding="utf-8")
    return name


def transcript(unit: Path, source: str, text: str = SAID) -> str:
    return sidecar(unit, source, text, transcribed=True)


def metadata_of(unit: Path) -> dict:
    return json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def edit_link(unit: Path, file: str, **changes) -> None:
    metadata = metadata_of(unit)
    [entry] = [entry for entry in metadata["media_lines"] if entry["file"] == file]
    entry.update(changes)
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")


def indexed(root: Path) -> sqlite3.Connection:
    build_index(ArchiveStorage(root))
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return conn


def statement(conn: sqlite3.Connection, quote: str) -> sqlite3.Row:
    [(event_id,)] = conn.execute(
        "SELECT id FROM events WHERE quote = ?", (quote,)
    ).fetchall()
    return conn.execute(
        "SELECT * FROM statements WHERE record_kind = 'event' AND record_id = ?",
        (event_id,),
    ).fetchone()


def roles(conn: sqlite3.Connection, quote: str, role: str) -> list[tuple[str, str]]:
    [(event_id,)] = conn.execute(
        "SELECT id FROM events WHERE quote = ?", (quote,)
    ).fetchall()
    return [
        (row["value"], row["evidence"])
        for row in conn.execute(
            "SELECT value, evidence FROM record_roles "
            "WHERE record_kind = 'event' AND record_id = ? AND role = ? ORDER BY id",
            (event_id, role),
        )
    ]


def actors(conn: sqlite3.Connection, quote: str) -> list[str]:
    return [
        row[0]
        for row in conn.execute(
            "SELECT a.actor FROM event_actors a JOIN events e ON e.id = a.event_id WHERE e.quote = ?",
            (quote,),
        )
    ]


# ---------------------------------------------------------------------------
# A chat voice note is its speaker's own message
# ---------------------------------------------------------------------------


def test_a_whatsapp_voice_note_is_said_by_the_speaker_of_its_line(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    root, unit = imported(tmp_path, settings_for, whatsapp_voice_note())
    save(unit, event(SAID, transcript(unit, WHATSAPP_VOICE_FILE)))

    conn = indexed(root)
    row = statement(conn, SAID)

    assert (row["span_kind"], row["location"]) == ("voice", "quote")
    assert roles(conn, SAID, "speaker") == [("Anna", "headers")]
    [(cue,)] = conn.execute(
        "SELECT cue FROM record_roles WHERE role = 'speaker'"
    ).fetchall()
    # The line's prefix, as for a typed message: the marker is its text.
    assert cue == "[2024-03-12 14:41] Anna: "
    # No reply target: everyone else in the conversation.
    assert roles(conn, SAID, "addressee") == [("Ralf", "conversation")]
    assert roles(conn, SAID, "passed_on_by") == []
    assert (row["said_at"], row["said_at_precision"]) == (
        "2024-03-12T14:41:00",
        "second",
    )
    # The line's speaker replaces whatever the model wrote, as for a typed message.
    assert actors(conn, SAID) == ["Anna"]


def test_a_telegram_voice_note_is_said_by_the_speaker_of_its_line(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    root, unit = imported(
        tmp_path, settings_for, telegram_forward_voice_and_line_break()
    )
    save(unit, event(SAID, transcript(unit, TELEGRAM_FILE)))

    conn = indexed(root)

    assert statement(conn, SAID)["span_kind"] == "voice"
    assert roles(conn, SAID, "speaker") == [("Anna", "headers")]
    assert roles(conn, SAID, "addressee") == [("Bob", "conversation")]
    assert statement(conn, SAID)["said_at"] == "2024-03-12T14:41:00"
    assert actors(conn, SAID) == ["Anna"]


def test_a_forwarded_voice_note_is_its_recorder_s_passed_on_by_the_forwarder(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    root, unit = imported(tmp_path, settings_for, telegram_voice_notes())
    assert [e for e in metadata_of(unit)["media_lines"] if e["file"] == FORWARDED_FILE][
        0
    ]["speaker"] == "Bob"
    save(unit, event(SAID, transcript(unit, FORWARDED_FILE)))

    conn = indexed(root)
    row = statement(conn, SAID)

    assert row["span_kind"] == "voice"
    assert roles(conn, SAID, "speaker") == [("Carol Example", "headers")]
    assert roles(conn, SAID, "passed_on_by") == [("Bob", "headers")]
    # Whom Carol spoke to is not stated, and a forward has no said_at.
    assert roles(conn, SAID, "addressee") == []
    assert row["said_at"] is None
    assert row["passed_on_at"] == "2024-03-12T15:02:00"
    assert actors(conn, SAID) == ["Carol Example"]


def test_a_transcript_is_not_read_for_letter_cues(tmp_path, settings_for):
    """ "Hallo Ralf, ..." is speech, not a salutation.

    id: ADR-0007
    """
    root, unit = imported(tmp_path, settings_for, whatsapp_voice_note())
    spoken = "Hallo Ralf,\n\nich bringe die Unterlagen morgen vorbei.\n\nViele Grüße\n\nBernd"
    save(
        unit,
        event(
            "ich bringe die Unterlagen morgen vorbei",
            transcript(unit, WHATSAPP_VOICE_FILE, spoken),
        ),
    )

    conn = indexed(root)
    quote = "ich bringe die Unterlagen morgen vorbei"

    assert roles(conn, quote, "speaker") == [("Anna", "headers")]
    assert roles(conn, quote, "addressee") == [("Ralf", "conversation")]
    assert roles(conn, quote, "signer") == []


# ---------------------------------------------------------------------------
# Anything else a chat line carried gains the line as its passer
# ---------------------------------------------------------------------------


def test_a_photo_in_a_chat_is_passed_on_by_the_speaker_of_its_line(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    root, unit = imported(tmp_path, settings_for, whatsapp_system_and_media())
    assert [e["file"] for e in metadata_of(unit)["media_lines"]] == ["IMG-0001.jpg"]
    quote = "Rechnung Nr. 4711 über 120 Euro"
    save(
        unit,
        event(
            quote, sidecar(unit, "IMG-0001.jpg", quote, used_ocr=True), actors=("Anna",)
        ),
    )

    conn = indexed(root)
    row = statement(conn, quote)

    assert row["span_kind"] == "document"
    # Who wrote the picture's text is not stated; who sent it is.
    assert roles(conn, quote, "speaker") == []
    assert roles(conn, quote, "passed_on_by") == [("Anna", "headers")]
    assert row["passed_on_at"] == "2024-03-12T14:01:00"
    # A document's records keep the model's actors.
    assert actors(conn, quote) == ["Anna"]


def test_a_recording_sent_as_a_file_is_passed_on_not_said(tmp_path, settings_for):
    """Telegram's ``<audio file>`` line: Anna sent a recording, she did not record
    a voice note. Its words are nobody's by the line; she passed it on, and the
    model's actors stay (decision 1a covers a voice note only).

    id: ADR-0007
    """
    root, unit = imported(tmp_path, settings_for, telegram_voice_notes())
    assert "aufnahme.ogg" in [e["file"] for e in metadata_of(unit)["media_lines"]]
    quote = "Die Sitzung ist eröffnet"
    save(
        unit,
        event(quote, transcript(unit, "aufnahme.ogg", quote), actors=("Dr. Weber",)),
    )

    conn = indexed(root)
    row = statement(conn, quote)

    assert row["span_kind"] == "document"
    assert roles(conn, quote, "speaker") == []
    assert roles(conn, quote, "passed_on_by") == [("Anna", "headers")]
    assert row["passed_on_at"] == "2024-03-12T15:03:00"
    assert actors(conn, quote) == ["Dr. Weber"]


@pytest.mark.parametrize(
    "text, file, expected",
    [
        ("<voice message>", "audio_1@12-03-2024_14-41-00.ogg", True),
        ("Hier, hör mal", "audio_1@12-03-2024_14-41-00_2.ogg", True),
        ("<audio file>", "audio_1@12-03-2024_14-41-00.ogg", False),
        ("<audio file>", "aufnahme.ogg", False),
        ("Hier, hör mal", "aufnahme.ogg", False),
        (
            "<angehängt: 00000012-AUDIO-2024-03-12-14-41-00.opus>",
            "00000012-AUDIO-2024-03-12-14-41-00.opus",
            True,
        ),
        (
            "PTT-20240312-WA0001.opus (Datei angehängt)",
            "PTT-20240312-WA0001.OPUS",
            True,
        ),
        ("AUD-20240312-WA0001.mp3 (Datei angehängt)", "AUD-20240312-WA0001.mp3", False),
        ("lied.m4a (file attached)", "lied.m4a", False),
    ],
)
def test_a_voice_note_is_told_from_a_recording_sent_as_a_file(text, file, expected):
    """id: ADR-0007"""
    assert is_voice_note(f"[2024-03-12 14:41] Anna: {text}\n", file) is expected


# ---------------------------------------------------------------------------
# A voice note anywhere else
# ---------------------------------------------------------------------------


def test_a_mail_s_m4a_keeps_the_model_s_actors(tmp_path):
    """id: ADR-0007"""
    unit = tmp_path / "2024-03-12_0900_voicemail_0001"
    unit.mkdir()
    (unit / BODY).write_text("Anbei die Sprachnachricht.\n", encoding="utf-8")
    sent = datetime(2024, 3, 12, 9, 0, tzinfo=WINTER)
    (unit / "email.eml").write_bytes(
        build_eml(
            sender=RALF,
            to="Anna Schmidt <anna@example.test>",
            date=sent,
            message_id="<voicemail@example.test>",
            subject="Sprachnachricht",
            body_text="Anbei die Sprachnachricht.\n",
        )
    )
    (unit / UNIT_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "kind": "mail",
                "subject": "Sprachnachricht",
                "date": sent.isoformat(timespec="seconds"),
            }
        ),
        encoding="utf-8",
    )
    (unit / "memo.m4a").write_bytes(b"placeholder")
    spoken = "Hallo Anna, hier ist Bernd Krause, ich komme um drei"
    name = transcript(unit, "memo.m4a", spoken)
    named = Participant(
        "Bernd Krause",
        "",
        "sender",
        provenance="document",
        source=SourceRef(name, "hier ist Bernd Krause"),
    )
    save(
        unit, event("ich komme um drei", name, actors=("Bernd",)), participants=(named,)
    )

    conn = indexed(tmp_path)
    row = statement(conn, "ich komme um drei")

    assert row["span_kind"] == "voice"
    # Only whom the model named in the recording; "Hallo Anna" is speech.
    assert roles(conn, "ich komme um drei", "speaker") == [
        ("Bernd Krause", "named-in-text")
    ]
    assert roles(conn, "ich komme um drei", "addressee") == []
    # The mail's sender passed it on; a voicemail's speaker is not whoever forwarded it.
    assert roles(conn, "ich komme um drei", "passed_on_by") == [(RALF, "headers")]
    assert row["passed_on_at"] == "2024-03-12T09:00:00"
    assert actors(conn, "ich komme um drei") == ["Bernd"]


# ---------------------------------------------------------------------------
# A link the line does not support is refused
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"minute": "2024-03-12 14:42"},
        {"speaker": "Ralf"},
        {"ordinal": 3},
        {"ordinal": 99},
        {"ordinal": "2"},
        {"how": "guessed"},
    ],
    ids=[
        "minute",
        "speaker",
        "another line",
        "no such line",
        "not a number",
        "unknown how",
    ],
)
def test_a_link_whose_line_disagrees_is_refused(tmp_path, settings_for, changes):
    """id: ADR-0007"""
    root, unit = imported(tmp_path, settings_for, whatsapp_voice_note())
    edit_link(unit, WHATSAPP_VOICE_FILE, **changes)
    save(unit, event(SAID, transcript(unit, WHATSAPP_VOICE_FILE)))

    stats = build_index(ArchiveStorage(root))
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    row = statement(conn, SAID)

    # Still a transcript, and nobody's: unknown beats a guess.
    assert row["span_kind"] == "voice"
    assert roles(conn, SAID, "speaker") == []
    assert roles(conn, SAID, "addressee") == []
    assert row["said_at"] is None
    assert actors(conn, SAID) == ["Jemand"]
    assert stats.attribution.voice_notes == {"unlinked": 1}


def test_a_voice_note_no_map_names_is_unattributed(tmp_path, settings_for):
    """id: ADR-0007"""
    root, unit = imported(tmp_path, settings_for, whatsapp_voice_note())
    metadata = metadata_of(unit)
    metadata["media_lines"] = "not a list"
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    save(unit, event(SAID, transcript(unit, WHATSAPP_VOICE_FILE)))

    conn = indexed(root)

    assert statement(conn, SAID)["span_kind"] == "voice"
    assert roles(conn, SAID, "speaker") == []


# ---------------------------------------------------------------------------
# The source lookup cannot lose a transcript, and cannot raise
# ---------------------------------------------------------------------------


@pytest.fixture
def engine(tmp_path, monkeypatch):
    installed = fake.install(tmp_path / "engine")
    monkeypatch.setattr(state, "which", installed.which)
    installed.will_say((f"{SAID}.", 0, 2500))
    return installed


def test_a_failed_force_then_index_leaves_the_voice_span_linked(
    tmp_path, settings_for, engine
):
    """id: ADR-0007"""
    root, unit = imported(
        tmp_path, settings_for, telegram_forward_voice_and_line_break()
    )
    run_extraction(settings_for(root, **engine.settings()))
    name = f"{TELEGRAM_FILE}.md"
    assert (unit / name).read_text(encoding="utf-8") == f"{SAID}.\n"
    save(unit, event(SAID, name))

    state.reset_checks()
    engine.remove("whisper-cli")
    history = run_extraction(settings_for(root, force=True, **engine.settings()))
    assert history.failed == 1

    conn = indexed(root)

    assert statement(conn, SAID)["span_kind"] == "voice"
    assert roles(conn, SAID, "speaker") == [("Anna", "headers")]


def test_a_failed_row_over_a_transcript_on_disk_falls_back_to_its_sibling(
    tmp_path, settings_for
):
    """A manifest written before the failed-branch rule: the row says failed, the words are there.

    id: ADR-0007
    """
    root, unit = imported(tmp_path, settings_for, whatsapp_voice_note())
    name = transcript(unit, WHATSAPP_VOICE_FILE)
    (unit / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(
            {
                name: SidecarRecord(
                    source_file=WHATSAPP_VOICE_FILE, extractor="audio", status="failed"
                )
            }
        ),
        encoding="utf-8",
    )
    save(unit, event(SAID, name))

    conn = indexed(root)

    assert statement(conn, SAID)["span_kind"] == "voice"
    assert roles(conn, SAID, "speaker") == [("Anna", "headers")]


def test_a_source_lookup_that_breaks_never_unattributes_the_unit(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root, unit = imported(tmp_path, settings_for, whatsapp_voice_note())
    save(
        unit,
        event(SAID, transcript(unit, WHATSAPP_VOICE_FILE)),
        event("Hör ich mir an", BODY),
    )

    def breaks(directory):
        raise RuntimeError("a manifest this cannot read")

    monkeypatch.setattr(attribution, "written_sidecars", breaks)
    stats = build_index(ArchiveStorage(root))
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row

    assert stats.attribution.failed_units == 0
    assert roles(conn, "Hör ich mir an", "speaker") == [("Ralf", "headers")]
    # The sibling the sidecar's name derives from still names the source.
    assert roles(conn, SAID, "speaker") == [("Anna", "headers")]


# ---------------------------------------------------------------------------
# Coverage: a voice row, and the voice notes by where their link came from
# ---------------------------------------------------------------------------


def test_index_counts_voice_notes_by_where_their_link_came_from(tmp_path, settings_for):
    """id: ADR-0007"""
    root = tmp_path / "box"
    for spec in (whatsapp_voice_note(), telegram_voice_notes()):
        run_chat_import(
            settings_for(root), write_chat_export(tmp_path / "export" / spec.name, spec)
        )
    units = {
        metadata_of(u)["conversation"]: u for u in ArchiveStorage(root).list_unit_dirs()
    }
    whatsapp, telegram = (
        units["WhatsApp Sprachnachricht"],
        units["Telegram Sprachnachrichten"],
    )
    edit_link(telegram, "audio_3@12-03-2024_15-04-00.ogg", how="reconstructed")
    edit_link(telegram, FORWARDED_FILE, minute="2024-03-12 15:03")
    save(whatsapp, event(SAID, transcript(whatsapp, WHATSAPP_VOICE_FILE)))
    save(
        telegram,
        event("Erste Aufnahme", transcript(telegram, FORWARDED_FILE, "Erste Aufnahme")),
        event(
            "Zweite Aufnahme",
            transcript(telegram, "audio_3@12-03-2024_15-04-00.ogg", "Zweite Aufnahme"),
        ),
        # Two records citing one voice note count it once.
        event(
            "Aufnahme",
            transcript(telegram, "audio_3@12-03-2024_15-04-00.ogg", "Zweite Aufnahme"),
        ),
    )

    stats = build_index(ArchiveStorage(root))
    printed = format_stats(stats, index_path(root))

    assert stats.attribution.speakers[("voice", "headers")] == 3
    assert stats.attribution.speakers[("voice", "unknown")] == 1
    assert stats.attribution.voice_notes == {
        "export": 1,
        "reconstructed": 1,
        "unlinked": 1,
    }
    assert "speaker      voice: headers 3, unknown 1" in printed
    assert (
        "voice notes  linked to their line 2 (export 1, body 0, reconstructed 1), unlinked 1"
        in printed
    )
    for name in ("Anna", "Bob", "Carol", "audio_"):
        assert name not in printed
