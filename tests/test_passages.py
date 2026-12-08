"""Feature 42, module 5: every sentence the archive holds is a passage in the index.

`index` cuts every source file of every unit, analysed or not, by the same
cutters records are attributed by (`attribution.source_spans`), and writes each
span as passages: one per chat message, paragraphs grouped to about 1,200
characters elsewhere. Each passage keeps its span's envelope, so a sentence
found by text says who said it, to whom and when. A paragraph of quoted history
whose original is in the archive is marked as a copy and hidden from a text
search. The FTS rows are folded (``ß`` -> ``ss``) for passages and records
alike. Every archive here is built from files on disk, as the exporter and the
importers leave them.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.mime import FORWARDED_CLOSING
from email_to_disk.analysis import attribution, store
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.archive.envelope import Envelope, Party, SpanKind
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    read_manifest,
    render_manifest,
)
from email_to_disk.archive.quoted_history import mail_spans
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.index import passages as passage_cut
from email_to_disk.index.build import build_index, format_stats
from email_to_disk.index.query import search
from email_to_disk.index.query_command import index_unavailable, open_index
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.schema import INDEX_VERSION, index_path
from email_to_disk.index.search_fold import search_fold
from tests.fixtures.chat import (
    WHATSAPP_VOICE_FILE,
    whatsapp_voice_note,
    write_chat_export,
)
from tests.fixtures.mailbox import build_eml

BODY = "message_body.txt"
SUMMER = timezone(timedelta(hours=2))
RALF = "Ralf Bensmann <ralf@example.test>"
ANNA = "Anna Schmidt <anna@example.test>"
SAID = "Ich bringe die Unterlagen morgen vorbei"


# ---------------------------------------------------------------------------
# Building an archive
# ---------------------------------------------------------------------------


def event(quote: str, file: str = BODY) -> Event:
    return Event(
        date="2018-06-07",
        precision="day",
        kind=EventKind.STATEMENT,
        subtype="",
        description="something was stated",
        actors=(),
        source=SourceRef(file=file, quote=quote),
        confidence=0.9,
    )


def save(unit: Path, *events: Event) -> None:
    store.save(
        unit,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=unit.name[-4:],
            sent_at="",
            subject="a subject",
            language="German",
            participants=(),
            gist="a gist",
            events=tuple(events),
            action_items=(),
            model="m",
            generated_at="2024-06-01T00:00:00+00:00",
        ),
    )


def mail(
    root: Path,
    name: str,
    *,
    body: str,
    sender: str = RALF,
    to: str = ANNA,
    sent: datetime = datetime(2018, 6, 8, 9, 0, tzinfo=SUMMER),
    message_id: str = "",
    replies_to: str = "",
    attachments: tuple[str, ...] = (),
) -> Path:
    unit = root / name
    unit.mkdir(parents=True)
    (unit / BODY).write_text(body, encoding="utf-8")
    (unit / "email.eml").write_bytes(
        build_eml(
            sender=sender,
            to=to,
            date=sent,
            message_id=f"<{message_id or name}@example.test>",
            in_reply_to=f"<{replies_to}@example.test>" if replies_to else None,
            body_text=body,
        )
    )
    metadata = {
        "kind": "mail",
        "subject": "a subject",
        "date": sent.isoformat(timespec="seconds"),
        "message_id": f"{message_id or name}@example.test",
        "in_reply_to": [f"{replies_to}@example.test"] if replies_to else [],
        "references": [f"{replies_to}@example.test"] if replies_to else [],
        "attachments": list(attachments),
    }
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    return unit


def sidecar(unit: Path, source: str, text: str, **record) -> str:
    name = f"{source}.md"
    (unit / name).write_text(text, encoding="utf-8")
    path = unit / SIDECAR_MANIFEST_NAME
    rows = dict(read_manifest(unit)) if path.exists() else {}
    rows[name] = SidecarRecord(
        source_file=source, extractor="x", status="converted", **record
    )
    path.write_text(render_manifest(rows), encoding="utf-8")
    return name


def document_unit(root: Path, name: str, files: dict[str, str], **fields) -> Path:
    unit = root / name
    unit.mkdir(parents=True)
    for filename, text in files.items():
        (unit / filename).write_text(text, encoding="utf-8")
    metadata = {
        "kind": "document",
        "subject": name,
        "date": "2024-05-01T12:00:00+02:00",
        "documents": sorted(files),
        **fields,
    }
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    return unit


def indexed(root: Path) -> sqlite3.Connection:
    build_index(ArchiveStorage(root))
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return conn


def needs_fts(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT value FROM meta WHERE key = 'fts'").fetchone()[0] != "yes":
        pytest.skip("this SQLite has no FTS5")


def passage(conn: sqlite3.Connection, words: str) -> sqlite3.Row:
    rows = conn.execute(
        "SELECT * FROM passages WHERE text LIKE ?", (f"%{words}%",)
    ).fetchall()
    assert len(rows) == 1, (words, [dict(r) for r in rows])
    return rows[0]


def passage_roles(
    conn: sqlite3.Connection, row: sqlite3.Row, role: str
) -> list[tuple[str, str]]:
    return [
        (r["value"], r["evidence"])
        for r in conn.execute(
            "SELECT value, evidence FROM passage_roles WHERE passage_id = ? AND role = ? ORDER BY id",
            (row["id"], role),
        )
    ]


def found(root: Path, text: str, **spec) -> list[str]:
    conn = open_index(root)
    try:
        return sorted(
            hit.path for hit in search(conn, QuerySpec(text=text, **spec)).units
        )
    finally:
        conn.close()


REPLY_TIGHT = (
    "Hallo Anna,\n"
    "ich habe die Rechnung am Montag bezahlt.\n"
    "\n"
    "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
    "> Die Miete ist seit März offen.\n"
    "> Bitte zahlen Sie bis Freitag.\n"
)

REPLY_OUTLOOK = (
    "Danke, erledigt.\n"
    "\n"
    "-----Original Message-----\n"
    "Von: Anna Schmidt <anna@example.test>\n"
    "Gesendet: Donnerstag, 7. Juni 2018 10:00\n"
    "An: Ralf Bensmann <ralf@example.test>\n"
    "Betreff: Miete\n"
    "\n"
    "Die Miete ist seit März offen.\n"
    "Bitte zahlen Sie bis Freitag.\n"
)

REPLY_WRAPPED = (
    "Erledigt.\n"
    "\n"
    "Am Donnerstag, dem 07.06.2018 um 10:00 schrieb\n"
    "Anna Schmidt <anna@example.test>:\n"
    "> Die Miete ist seit März offen.\n"
    "> Bitte zahlen Sie bis Freitag.\n"
)

ORIGINAL = "Die Miete ist seit März offen.\nBitte zahlen Sie bis Freitag.\n"


def original_and_reply(root: Path, reply_body: str) -> tuple[Path, Path]:
    original = mail(
        root,
        "2018-06-07_1000_orig_0001",
        body=ORIGINAL,
        sender=ANNA,
        to=RALF,
        sent=datetime(2018, 6, 7, 10, 0, tzinfo=SUMMER),
        message_id="original",
    )
    reply = mail(
        root, "2018-06-08_0900_reply_0002", body=reply_body, replies_to="original"
    )
    return original, reply


# ---------------------------------------------------------------------------
# The cutter records where a quoted block's header ends
# ---------------------------------------------------------------------------


def _quoted(text: str) -> list:
    own = Envelope(authors=(Party("Ralf", "ralf@example.test"),))
    return [
        s
        for s in mail_spans(text, own, zone="Europe/Berlin")
        if s.kind == SpanKind.QUOTED.value
    ]


@pytest.mark.parametrize("body", [REPLY_TIGHT, REPLY_OUTLOOK, REPLY_WRAPPED])
def test_a_quoted_block_records_where_its_header_ends(body):
    """id: ADR-0008"""
    [span] = _quoted(body)

    header = span.text[: span.header_end]
    rest = span.text[span.header_end :]
    assert header.endswith("\n") and "Anna" in header
    assert "seit März" not in header
    assert rest.lstrip("> \n").startswith("Die Miete ist seit März offen.")
    plain = span.plain or span.text
    assert plain[span.plain_header_end :].lstrip("\n").startswith("Die Miete")


def test_the_sender_s_own_text_has_no_header():
    """id: ADR-0008"""
    own = Envelope(authors=(Party("Ralf", "ralf@example.test"),))
    spans = mail_spans(REPLY_TIGHT, own, zone="Europe/Berlin")
    assert [s.header_end for s in spans if s.kind == SpanKind.OWN.value] == [0]


# ---------------------------------------------------------------------------
# Cutting a span into passages
# ---------------------------------------------------------------------------


def test_paragraphs_are_grouped_to_about_twelve_hundred_characters_and_keep_their_offsets():
    """id: ADR-0008"""
    paragraphs = [f"Absatz {n}. " + "wort " * 60 for n in range(12)]
    text = "\n\n".join(paragraphs) + "\n"
    own = Envelope(authors=(Party("Ralf", "ralf@example.test"),))
    spans = mail_spans(text, own, zone="Europe/Berlin")

    cut = passage_cut.passages_of(BODY, text, spans)

    assert len(cut.passages) > 1
    assert all(len(p.text) <= passage_cut.GROUP_CHARS for p in cut.passages)
    for piece in cut.passages:
        # An own span has no markers: the shown text is the file's own slice.
        assert text[piece.start : piece.end] == piece.text
    assert [p.ordinal for p in cut.passages] == list(range(1, len(cut.passages) + 1))


def test_a_paragraph_over_four_thousand_characters_is_split_at_a_sentence_end():
    """id: ADR-0008"""
    sentence = "Das ist ein Satz mit einigen Worten darin. "
    text = sentence * 200
    own = Envelope(authors=(Party("Ralf", "ralf@example.test"),))

    cut = passage_cut.passages_of(
        BODY, text, mail_spans(text, own, zone="Europe/Berlin")
    )

    assert len(cut.passages) > 1
    assert all(p.text.rstrip().endswith(".") for p in cut.passages[:-1])
    assert all(len(p.text) <= passage_cut.SPLIT_CHARS for p in cut.passages)


def test_a_quoted_passage_is_its_plain_lines_without_the_header():
    """id: ADR-0008"""
    cut = passage_cut.passages_of(BODY, REPLY_TIGHT, _all_spans(REPLY_TIGHT))
    [quoted] = [p for p in cut.passages if p.span.kind == SpanKind.QUOTED.value]

    assert (
        quoted.text == "Die Miete ist seit März offen.\nBitte zahlen Sie bis Freitag."
    )
    assert "schrieb" not in quoted.indexed
    # The offsets are into the file: from its first word to its last, markers between.
    assert REPLY_TIGHT[quoted.start : quoted.end] == (
        "Die Miete ist seit März offen.\n> Bitte zahlen Sie bis Freitag."
    )


def _all_spans(text: str):
    own = Envelope(authors=(Party("Ralf", "ralf@example.test"),))
    return mail_spans(text, own, zone="Europe/Berlin")


def test_structure_starts_a_new_passage_in_a_document():
    """id: ADR-0008"""
    text = "<!-- Page 1 (OCR) -->\nErste Seite.\n<!-- Page 2 (OCR) -->\nZweite Seite.\n"
    span = attribution.Span(
        file="a.pdf.md",
        start=0,
        end=len(text),
        kind="document",
        envelope=Envelope(),
        text=text,
    )

    cut = passage_cut.passages_of("a.pdf.md", text, [span])

    assert [p.text for p in cut.passages] == ["Erste Seite.", "Zweite Seite."]


def test_a_file_over_the_limit_is_cut_short_and_says_so(monkeypatch):
    """id: ADR-0008"""
    monkeypatch.setattr(passage_cut, "FILE_LIMIT", 40)
    text = "Erster Absatz bleibt.\n\nZweiter Absatz ist schon weit hinten im Text.\n"
    span = attribution.Span(
        file="a.md",
        start=0,
        end=len(text),
        kind="document",
        envelope=Envelope(),
        text=text,
    )

    cut = passage_cut.passages_of("a.md", text, [span])

    assert cut.cut_short
    assert all(p.end <= 40 for p in cut.passages)
    assert cut.passages[0].text.startswith("Erster Absatz bleibt.")
    assert "hinten" not in " ".join(p.text for p in cut.passages)


# ---------------------------------------------------------------------------
# Every file of every unit, analysed or not
# ---------------------------------------------------------------------------


def test_a_phrase_in_an_unanalysed_mail_s_body_is_found_with_its_sender(tmp_path):
    """id: ADR-0008"""
    mail(
        tmp_path,
        "2018-06-08_0900_plain_0001",
        body="Der Wasserschaden im Keller ist gemeldet.\n",
    )

    conn = indexed(tmp_path)
    needs_fts(conn)
    row = passage(conn, "Wasserschaden")

    assert (row["file"], row["source"], row["span_kind"]) == (BODY, "body", "own")
    assert passage_roles(conn, row, "speaker") == [(RALF, "headers")]
    assert passage_roles(conn, row, "addressee") == [(ANNA, "headers")]
    assert row["said_at"] == "2018-06-08T09:00:00"
    assert found(tmp_path, "Wasserschaden im Keller") == ["2018-06-08_0900_plain_0001"]


def test_a_passage_s_speaker_is_resolved_to_a_person(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_plain_0001",
        body="Der Wasserschaden im Keller ist gemeldet.\n",
    )
    # The person model is built from the archive's participants; the passage resolves by its rule.
    store.save(
        unit,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid="0001",
            sent_at="",
            subject="a subject",
            language="German",
            participants=(
                Participant(
                    "Ralf Bensmann", "ralf@example.test", "sender", provenance="headers"
                ),
            ),
            gist="a gist",
            events=(),
            action_items=(),
            model="m",
            generated_at="2024-06-01T00:00:00+00:00",
        ),
    )

    conn = indexed(tmp_path)
    row = conn.execute(
        "SELECT r.person_id, r.resolution, p.address FROM passage_roles r "
        "JOIN people p ON p.id = r.person_id WHERE r.role = 'speaker'"
    ).fetchone()

    assert row["address"] == "ralf@example.test"
    assert row["resolution"]


def test_a_sentence_of_a_pdf_attachment_is_found_with_its_passer(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_pdf_0001",
        body="Anbei.\n",
        attachments=("brief.pdf",),
    )
    (unit / "brief.pdf").write_bytes(b"%PDF")
    sidecar(unit, "brief.pdf", "Die Nebenkostenabrechnung liegt bei.\n")

    conn = indexed(tmp_path)
    row = passage(conn, "Nebenkostenabrechnung")

    assert (row["file"], row["source"], row["span_kind"]) == (
        "brief.pdf.md",
        "attachment",
        "document",
    )
    assert passage_roles(conn, row, "passed_on_by") == [(RALF, "headers")]
    assert row["passed_on_at"] == "2018-06-08T09:00:00"


def test_an_ocr_d_attachment_s_passage_is_marked(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_scan_0001",
        body="Anbei.\n",
        attachments=("scan.jpg",),
    )
    (unit / "scan.jpg").write_bytes(b"jpg")
    sidecar(
        unit,
        "scan.jpg",
        "<!-- Page 1 (OCR) -->\nRechnung Nummer vier.\n",
        used_ocr=True,
    )

    conn = indexed(tmp_path)

    assert passage(conn, "Rechnung Nummer")["from_ocr"] == 1


def test_a_transcript_s_sentence_is_found_with_the_voice_note_s_speaker_and_minute(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root = tmp_path / "box"
    run_chat_import(
        settings_for(root),
        write_chat_export(tmp_path / "export" / "wa", whatsapp_voice_note()),
    )
    [unit] = ArchiveStorage(root).list_unit_dirs()
    sidecar(
        unit,
        WHATSAPP_VOICE_FILE,
        f"{SAID}.\n",
        transcribed=True,
        suspect=("Untertitelung des ZDF",),
    )

    conn = indexed(root)
    row = passage(conn, SAID)

    assert (row["source"], row["span_kind"], row["voice_link"]) == (
        "transcript",
        "voice",
        "export",
    )
    assert row["from_transcript"] == 1 and row["suspect"] == 0
    assert passage_roles(conn, row, "speaker") == [("Anna", "headers")]
    assert row["said_at"] == "2024-03-12T14:41:00"
    [(transcribed,)] = conn.execute(
        "SELECT transcribed FROM documents WHERE filename = ?",
        (f"{WHATSAPP_VOICE_FILE}.md",),
    ).fetchall()
    assert transcribed == 1
    assert (
        conn.execute(
            "SELECT transcribed FROM documents WHERE filename = ?", (BODY,)
        ).fetchone()[0]
        is None
    )


def test_a_chat_message_is_one_passage_without_its_cue_and_a_placeholder_is_none(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root = tmp_path / "box"
    run_chat_import(
        settings_for(root),
        write_chat_export(tmp_path / "export" / "wa", whatsapp_voice_note()),
    )
    [unit] = ArchiveStorage(root).list_unit_dirs()
    body = (unit / BODY).read_text(encoding="utf-8")

    conn = indexed(root)
    chat = conn.execute(
        "SELECT * FROM passages WHERE span_kind = 'chat' ORDER BY ordinal"
    ).fetchall()

    # The voice note's own line holds only its marker: no passage.
    assert [r["text"] for r in chat] == [
        "Ich sprech dir das kurz drauf",
        "Hör ich mir an",
    ]
    # The offsets cover the whole line, its cue included.
    assert body[chat[0]["start_offset"] : chat[0]["end_offset"]].startswith(
        "[2024-03-12 14:40] Anna: "
    )
    assert passage_roles(conn, chat[1], "speaker") == [("Ralf", "headers")]
    needs_fts(conn)
    # A speaker's name is not the text of every line they wrote.
    ids = {
        r[0]
        for r in conn.execute(
            "SELECT rowid FROM passages_fts WHERE passages_fts MATCH 'Anna'"
        )
    }
    assert not ids & {r["id"] for r in chat}


def test_knowledge_raw_inputs_are_found_and_raw_html_beside_its_sidecar_is_not(
    tmp_path,
):
    """id: ADR-0008"""
    unit = document_unit(
        tmp_path,
        "2024-05-01_1200_notes_0001",
        {
            "notes.txt": "Die Heizung wird im Oktober gewartet.\n",
            "page.html": "<p>Seitentext hier</p>",
        },
        register="knowledge",
    )
    sidecar(unit, "page.html", "Seitentext hier\n")

    conn = indexed(tmp_path)

    assert passage(conn, "Heizung")["source"] == "imported"
    files = {r[0] for r in conn.execute("SELECT DISTINCT file FROM passages")}
    assert files == {"notes.txt", "page.html.md"}
    needs_fts(conn)
    assert found(tmp_path, "Heizung wird im Oktober") == [unit.name]


def test_a_raw_html_input_with_no_sidecar_is_read_as_text(tmp_path):
    """id: ADR-0008"""
    document_unit(
        tmp_path,
        "2024-05-01_1200_web_0001",
        {"seite.html": "<html><body><p>Öffnungszeiten am Montag</p></body></html>"},
    )

    row = passage(indexed(tmp_path), "Öffnungszeiten")

    assert "<p>" not in row["text"]


# ---------------------------------------------------------------------------
# Quoted copies are hidden, not dropped
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("reply_body", [REPLY_TIGHT, REPLY_OUTLOOK, REPLY_WRAPPED])
def test_a_reply_s_quoted_copy_is_hidden_and_shown_on_request(tmp_path, reply_body):
    """id: ADR-0008"""
    original, reply = original_and_reply(tmp_path, reply_body)

    conn = indexed(tmp_path)
    needs_fts(conn)
    quoted = conn.execute(
        "SELECT * FROM passages p JOIN units u ON u.id = p.unit_id "
        "WHERE u.path = ? AND p.span_kind = 'quoted'",
        (reply.name,),
    ).fetchall()
    original_id = conn.execute(
        "SELECT id FROM units WHERE path = ?", (original.name,)
    ).fetchone()[0]

    assert [row["copy_of_unit"] for row in quoted] == [original_id]
    assert passage_roles(conn, quoted[0], "speaker")[0][0].startswith("Anna Schmidt")
    assert found(tmp_path, "Bitte zahlen Sie bis Freitag") == [original.name]
    assert found(
        tmp_path, "Bitte zahlen Sie bis Freitag", with_quoted_copies=True
    ) == sorted([original.name, reply.name])


def test_a_quote_whose_original_is_not_here_stays_visible(tmp_path):
    """id: ADR-0008"""
    reply = mail(
        tmp_path, "2018-06-08_0900_reply_0002", body=REPLY_TIGHT, replies_to="missing"
    )

    conn = indexed(tmp_path)
    row = passage(conn, "Bitte zahlen")

    assert row["copy_of_unit"] is None
    assert passage_roles(conn, row, "speaker")[0][0].startswith("Anna Schmidt")
    needs_fts(conn)
    assert found(tmp_path, "Bitte zahlen Sie") == [reply.name]


# ---------------------------------------------------------------------------
# Folding
# ---------------------------------------------------------------------------


def test_search_fold_maps_sharp_s_and_nothing_else():
    """id: ADR-0008"""
    assert search_fold("Straße ẞ Müller neue") == "Strasse SS Müller neue"


def test_strasse_finds_strasse_in_a_passage_and_in_a_record(tmp_path):
    """id: ADR-0008"""
    body_unit = mail(
        tmp_path, "2018-06-08_0900_body_0001", body="Wir wohnen in der Gartenstraße.\n"
    )
    record_unit = mail(
        tmp_path, "2018-06-09_0900_rec_0002", body="Neue Anschrift: Hauptstraße 4.\n"
    )
    save(record_unit, event("Hauptstraße 4"))

    conn = indexed(tmp_path)
    needs_fts(conn)

    assert found(tmp_path, "Gartenstrasse") == [body_unit.name]
    assert found(tmp_path, "Hauptstraße 4") == [record_unit.name]
    assert found(tmp_path, "Hauptstrasse 4") == [record_unit.name]


def test_muller_still_finds_muller_in_a_body_passage(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path, "2018-06-08_0900_body_0001", body="Herr Müller kommt am Dienstag.\n"
    )

    conn = indexed(tmp_path)
    needs_fts(conn)

    assert found(tmp_path, "Muller kommt") == [unit.name]


# ---------------------------------------------------------------------------
# One file that cannot be cut costs only itself
# ---------------------------------------------------------------------------


def test_named_in_without_an_analysis_names_nobody():
    """id: ADR-0008"""
    assert attribution.named_in(None, "brief.pdf.md") == ()


def test_a_file_that_fails_to_cut_costs_only_its_own_records(tmp_path, monkeypatch):
    """id: ADR-0008"""
    real = attribution.document_envelope

    def breaks_on(text, **kwargs):
        if "KAPUTT" in text:
            raise RuntimeError("a document this cannot read")
        return real(text, **kwargs)

    monkeypatch.setattr(attribution, "document_envelope", breaks_on)
    unit = mail(
        tmp_path,
        "2018-06-08_0900_two_0001",
        body="Alles bezahlt.\n",
        attachments=("a.pdf",),
    )
    (unit / "a.pdf").write_bytes(b"%PDF")
    sidecar(unit, "a.pdf", "KAPUTT\n")
    save(unit, event("Alles bezahlt"))

    stats = build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    conn.row_factory = sqlite3.Row

    row = conn.execute("SELECT location FROM statements").fetchone()
    assert row["location"] == "quote"
    assert stats.attribution.failed_units == 0
    assert stats.passages.not_cut == 1
    assert passage(conn, "Alles bezahlt")["source"] == "body"
    assert "not cut 1" in format_stats(stats, index_path(tmp_path))


# ---------------------------------------------------------------------------
# The index says what it holds
# ---------------------------------------------------------------------------


def test_the_index_is_version_twenty_one_and_records_its_folding_and_rules(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Ein Satz.\n")

    conn = indexed(tmp_path)
    meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())

    assert INDEX_VERSION == 21
    assert (meta["search_fold"], meta["passage_rules"]) == ("ss", "1")
    columns = [r[1] for r in conn.execute("PRAGMA table_info(documents)")]
    assert "transcribed" in columns


def test_index_prints_the_passages_it_holds(tmp_path):
    """id: ADR-0008"""
    original_and_reply(tmp_path, REPLY_TIGHT)

    stats = build_index(ArchiveStorage(tmp_path))
    out = format_stats(stats, index_path(tmp_path))

    assert "passages" in out and "body 3" in out
    assert "said by" in out and "known 3" in out
    assert "quoted copies" in out and "1 hidden" in out
    assert "not cut 0" in out


def test_an_outdated_index_is_named_as_one_to_rebuild(tmp_path):
    """id: ADR-0008"""
    assert "Build one first" in index_unavailable(tmp_path)
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Ein Satz.\n")
    build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()

    message = index_unavailable(tmp_path)

    assert "out of date" in message and "Rebuild" in message


# ---------------------------------------------------------------------------
# What the review found
# ---------------------------------------------------------------------------

EXPORTER_FORWARD = (
    "Siehe unten.\n\n--- Forwarded message ---\nFrom: Bert Bauer <bert@example.test>\n"
    "Date: Thu, 07 Jun 2018 09:00:00 +0200\nSubject: X\n\nBert schrieb das.\n"
    "--- End of forwarded message ---\n"
)


def test_the_line_that_closes_a_forward_is_nobody_s_words():
    """The exporter writes the closing line; it is not part of what was forwarded.

    id: ADR-0008
    """
    cut = passage_cut.passages_of(BODY, EXPORTER_FORWARD, _all_spans(EXPORTER_FORWARD))
    [forwarded] = [p for p in cut.passages if p.span.kind == SpanKind.FORWARDED.value]

    assert forwarded.text == "Bert schrieb das."
    assert EXPORTER_FORWARD[forwarded.start : forwarded.end] == "Bert schrieb das."
    assert all("End of forwarded message" not in p.indexed for p in cut.passages)
    assert passage_cut.FORWARD_CLOSING == FORWARDED_CLOSING


def test_one_long_paragraph_of_short_lines_is_cut_in_linear_time():
    """A CSV or a log has no blank line: the offset of a cut is looked up, not scanned for.

    Four times the lines may cost about four times the time; the scan cost sixteen.
    The best of three runs each, so a busy machine does not decide it.

    id: ADR-0008
    """
    import time

    own = Envelope(authors=(Party("Ralf", "ralf@example.test"),))

    def seconds(lines: int) -> float:
        text = "".join(f"{n};Wert {n};x\n" for n in range(lines))
        spans = mail_spans(text, own, zone="Europe/Berlin")
        best = float("inf")
        for _ in range(3):
            started = time.perf_counter()
            cut = passage_cut.passages_of(BODY, text, spans)
            best = min(best, time.perf_counter() - started)
        assert cut.passages[-1].text.endswith(f"{lines - 1};Wert {lines - 1};x")
        return best

    assert seconds(80_000) < 9 * seconds(20_000)


def test_a_chat_passage_writes_no_row_per_conversation_member(tmp_path, settings_for):
    """Build time is a gate (feature 42 §4): the conversation's members are the
    unit's, not one row on every line. A stated addressee is still written.

    id: ADR-0008
    """
    root = tmp_path / "box"
    run_chat_import(
        settings_for(root),
        write_chat_export(tmp_path / "export" / "wa", whatsapp_voice_note()),
    )

    conn = indexed(root)

    assert (
        conn.execute(
            "SELECT count(*) FROM passage_roles WHERE evidence = 'conversation'"
        ).fetchone()[0]
        == 0
    )
    assert (
        conn.execute(
            "SELECT count(*) FROM passage_roles WHERE role = 'speaker'"
        ).fetchone()[0]
        > 0
    )
