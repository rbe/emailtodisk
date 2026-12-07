"""``index`` says who said each record, to whom, about whom and when (feature 40).

Every test builds a small archive the way acquisition writes one - a real
``email.eml``, a body the exporter would write, a chat imported through the
real importer - and runs ``build_index``, so the spans, the attribution and the
rows are the ones a real run produces. The rule under test is the feature's
own: a quote from someone else's text is attributed to its own author or to
nobody, never to the person quoting it.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.acquire.mime import FORWARDED_OPENING
from email_to_disk.analysis import attribution, store
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    render_manifest,
)
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.index import record_roles
from email_to_disk.index.build import build_index, format_stats
from email_to_disk.index.schema import index_path
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export
from tests.fixtures.mailbox import build_eml

BODY = "message_body.txt"
SUMMER = timezone(timedelta(hours=2))

RALF = "Ralf Bensmann <ralf@example.test>"
ANNA = "Anna Schmidt <anna@example.test>"
BERND = "Bernd Krause <bernd@example.test>"

REPLY_BODY = (
    "Hallo Anna,\n"
    "ich habe die Rechnung am Montag bezahlt.\n"
    "\n"
    "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
    "> Die Miete ist seit März offen.\n"
    "> Bitte zahlen Sie bis Freitag.\n"
)

LETTER = (
    "Hausverwaltung Nord GmbH\n"
    "Berlin, 07.06.2018\n"
    "\n"
    "Sehr geehrte Frau Schmidt,\n"
    "\n"
    "die Miete für März ist offen. Herr Krause hat die Zahlung angekündigt.\n"
    "\n"
    "Mit freundlichen Grüßen\n"
    "\n"
    "i.A. Weber\n"
    "Hausverwaltung Nord GmbH\n"
)


# ---------------------------------------------------------------------------
# Building an archive
# ---------------------------------------------------------------------------


def event(quote: str, *, file: str = BODY, actors: tuple[str, ...] = ()) -> Event:
    return Event(
        date="2018-06-07",
        precision="day",
        kind=EventKind.STATEMENT,
        subtype="",
        description="something was stated",
        actors=actors,
        source=SourceRef(file=file, quote=quote),
        confidence=0.9,
    )


def item(quote: str, *, file: str = BODY) -> ActionItem:
    return ActionItem(
        description="something to do", owner="", due=None, source=SourceRef(file, quote)
    )


def header(name_and_address: str, role: str) -> Participant:
    name, _, address = name_and_address.partition(" <")
    return Participant(name, address.rstrip(">"), role, provenance="headers")


def save(unit: Path, *, events=(), items=(), participants=()) -> None:
    store.save(
        unit,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=unit.name[-4:],
            sent_at="",
            subject="a subject",
            language="German",
            participants=tuple(participants),
            gist="a gist",
            events=tuple(events),
            action_items=tuple(items),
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
    cc: str = "",
    sent: datetime = datetime(2018, 6, 8, 9, 0, tzinfo=SUMMER),
    message_id: str = "",
    replies_to: str = "",
    **fields,
) -> Path:
    """A mail unit as the exporter leaves one: body, ``email.eml``, metadata."""
    unit = root / name
    unit.mkdir(parents=True)
    (unit / BODY).write_text(body, encoding="utf-8")
    eml = build_eml(
        sender=sender,
        to=to,
        date=sent,
        message_id=f"<{message_id or name}@example.test>",
        in_reply_to=f"<{replies_to}@example.test>" if replies_to else None,
        body_text=body,
        extra_headers={"Cc": cc} if cc else None,
    )
    (unit / "email.eml").write_bytes(eml)
    metadata = {
        "kind": "mail",
        "subject": "a subject",
        "date": sent.isoformat(timespec="seconds"),
        "message_id": f"{message_id or name}@example.test",
        "in_reply_to": [f"{replies_to}@example.test"] if replies_to else [],
        "references": [f"{replies_to}@example.test"] if replies_to else [],
        "attachments": [],
        **fields,
    }
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    return unit


def mail_participants(
    *, sender: str = RALF, to: tuple[str, ...] = (ANNA,)
) -> list[Participant]:
    return [header(sender, "sender"), *(header(person, "recipient") for person in to)]


def document_unit(root: Path, name: str, files: dict[str, str], **fields) -> Path:
    unit = root / name
    unit.mkdir(parents=True)
    for filename, text in files.items():
        (unit / filename).write_text(text, encoding="utf-8")
    metadata = {
        "kind": "document",
        "subject": name,
        "date": "2024-05-01T12:00:00+02:00",
        "date_synthesised": True,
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


# ---------------------------------------------------------------------------
# Reading the rows back
# ---------------------------------------------------------------------------


def record(conn: sqlite3.Connection, quote: str, kind: str = "") -> tuple[str, int]:
    """``(record_kind, record_id)`` of the one record with this quote (and kind)."""
    found = [
        *(
            ("event", r[0])
            for r in conn.execute("SELECT id FROM events WHERE quote = ?", (quote,))
        ),
        *(
            ("action_item", r[0])
            for r in conn.execute(
                "SELECT id FROM action_items WHERE quote = ?", (quote,)
            )
        ),
    ]
    found = [hit for hit in found if not kind or hit[0] == kind]
    assert len(found) == 1, (quote, found)
    return found[0]


def statement(conn: sqlite3.Connection, quote: str, kind: str = "") -> sqlite3.Row:
    record_kind, record_id = record(conn, quote, kind)
    return conn.execute(
        "SELECT * FROM statements WHERE record_kind = ? AND record_id = ?",
        (record_kind, record_id),
    ).fetchone()


def parties(
    conn: sqlite3.Connection, quote: str, role: str, kind: str = ""
) -> list[sqlite3.Row]:
    record_kind, record_id = record(conn, quote, kind)
    return conn.execute(
        "SELECT * FROM record_roles WHERE record_kind = ? AND record_id = ? AND role = ? ORDER BY id",
        (record_kind, record_id, role),
    ).fetchall()


def values(
    conn: sqlite3.Connection, quote: str, role: str, kind: str = ""
) -> list[str]:
    return [row["value"] for row in parties(conn, quote, role, kind)]


def person(conn: sqlite3.Connection, address: str) -> int:
    return conn.execute(
        "SELECT id FROM people WHERE address = ?", (address,)
    ).fetchone()[0]


# ---------------------------------------------------------------------------
# Mail: own text, quoted history, header blocks, forwards
# ---------------------------------------------------------------------------


def test_the_reply_s_own_record_is_the_sender_s_and_the_quoted_one_its_author_s(
    tmp_path,
):
    """id: ADR-0008"""
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=REPLY_BODY, cc=BERND)
    save(
        unit,
        events=[
            event("ich habe die Rechnung am Montag bezahlt"),
            event("Die Miete ist seit März offen"),
        ],
        participants=mail_participants(to=(ANNA, BERND)),
    )

    conn = indexed(tmp_path)
    own = statement(conn, "ich habe die Rechnung am Montag bezahlt")
    quoted = statement(conn, "Die Miete ist seit März offen")

    assert (own["location"], own["span_kind"], own["depth"]) == ("quote", "own", 0)
    assert values(conn, "ich habe die Rechnung am Montag bezahlt", "speaker") == [RALF]
    assert values(conn, "ich habe die Rechnung am Montag bezahlt", "addressee") == [
        ANNA,
        BERND,
    ]
    [speaker] = parties(conn, "ich habe die Rechnung am Montag bezahlt", "speaker")
    assert (speaker["evidence"], speaker["resolution"]) == ("headers", "address")
    assert speaker["cue"] == f"From: {RALF}"
    assert speaker["person_id"] == person(conn, "ralf@example.test")

    # The other party's sentence, inside the reply: hers, never the replier's.
    assert (quoted["location"], quoted["span_kind"], quoted["depth"]) == (
        "quote",
        "quoted",
        1,
    )
    assert values(conn, "Die Miete ist seit März offen", "speaker") == [ANNA]
    [author] = parties(conn, "Die Miete ist seit März offen", "speaker")
    assert author["evidence"] == "quoted-header"
    assert author["cue"].startswith("Am 07.06.2018 um 10:00 schrieb")
    assert author["person_id"] == person(conn, "anna@example.test")
    # An attribution line names nobody it was written to, and none is guessed.
    assert values(conn, "Die Miete ist seit März offen", "addressee") == []
    assert quoted["quoted_from_unit"] is None and quoted["duplicate_of"] is None


def test_said_at_is_kept_in_the_three_shapes_units_uses(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_reply_0001",
        body=REPLY_BODY,
        sent=datetime(2018, 6, 8, 7, 0, tzinfo=timezone.utc),
    )
    save(
        unit,
        events=[
            event("ich habe die Rechnung am Montag bezahlt"),
            event("Die Miete ist seit März offen"),
        ],
    )

    conn = indexed(tmp_path)
    own = statement(conn, "ich habe die Rechnung am Montag bezahlt")
    quoted = statement(conn, "Die Miete ist seit März offen")

    # A stated offset: the declared zone's wall clock, the UTC key, the stamp as written.
    assert own["said_at"] == "2018-06-08T09:00:00"
    assert own["said_at_instant"] == "2018-06-08T07:00:00+00:00"
    assert own["said_at_original"] == "2018-06-08T07:00:00+00:00"
    assert (own["said_at_precision"], own["said_at_evidence"]) == ("second", "headers")
    # No zone stated: a wall time in the declared zone.
    assert quoted["said_at"] == "2018-06-07T10:00:00"
    assert quoted["said_at_instant"] == "2018-06-07T08:00:00+00:00"
    assert quoted["said_at_original"] == "2018-06-07T10:00"
    assert (quoted["said_at_precision"], quoted["said_at_evidence"]) == (
        "minute",
        "quoted-header",
    )


def test_a_time_that_does_not_read_is_unknown_and_keeps_its_text(tmp_path):
    """id: ADR-0008"""
    body = "Gut.\n\nAm 7. Juni schrieb Anna Schmidt <anna@example.test>:\n> Die Heizung ist kalt.\n"
    save(
        mail(tmp_path, "2018-06-08_0900_reply_0001", body=body),
        events=[event("Die Heizung ist kalt")],
    )

    row = statement(indexed(tmp_path), "Die Heizung ist kalt")

    assert row["said_at"] is None and row["said_at_instant"] is None
    assert row["said_at_original"] == "7. Juni"


def test_a_date_the_exporter_synthesised_is_not_the_mail_s_statement(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_mail_0001",
        body="Ich zahle morgen.\n",
        date_synthesised=True,
    )
    save(unit, events=[event("Ich zahle morgen")])

    conn = indexed(tmp_path)

    assert statement(conn, "Ich zahle morgen")["said_at"] is None
    assert values(conn, "Ich zahle morgen", "speaker") == [RALF]


def test_a_quoted_copy_of_a_record_its_original_holds_is_marked_and_kept(tmp_path):
    """id: ADR-0008"""
    original = mail(
        tmp_path,
        "2018-06-07_1000_orig_0001",
        body="Die Miete ist seit März offen.\nBitte zahlen Sie bis Freitag.\n",
        sender=ANNA,
        to=RALF,
        sent=datetime(2018, 6, 7, 10, 0, tzinfo=SUMMER),
        message_id="original",
    )
    save(original, events=[event("Die Miete ist seit März offen.")])
    reply = mail(
        tmp_path, "2018-06-08_0900_reply_0002", body=REPLY_BODY, replies_to="original"
    )
    save(
        reply,
        events=[event("Die Miete ist seit März offen")],
        items=[item("Bitte zahlen Sie bis Freitag")],
    )

    conn = indexed(tmp_path)
    copy = statement(conn, "Die Miete ist seit März offen")
    only_copy = statement(conn, "Bitte zahlen Sie bis Freitag")
    original_unit = conn.execute(
        "SELECT id FROM units WHERE path = ?", (original.name,)
    ).fetchone()[0]

    # The same statement as the original's own record: marked, not deleted.
    assert copy["quoted_from_unit"] == original_unit
    assert copy["duplicate_of"] == record(conn, "Die Miete ist seit März offen.")[1]
    assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 2
    # The original holds the words but no such record: the copy is the only one, and stays shown.
    assert only_copy["quoted_from_unit"] == original_unit
    assert only_copy["duplicate_of"] is None


def test_a_quoted_record_whose_original_is_not_here_stays_unlinked(tmp_path):
    """id: ADR-0008"""
    reply = mail(
        tmp_path, "2018-06-08_0900_reply_0002", body=REPLY_BODY, replies_to="missing"
    )
    save(reply, events=[event("Die Miete ist seit März offen")])

    row = statement(indexed(tmp_path), "Die Miete ist seit März offen")

    assert row["quoted_from_unit"] is None and row["duplicate_of"] is None


def test_an_outlook_header_block_states_whom_the_quoted_message_was_written_to(
    tmp_path,
):
    """id: ADR-0008"""
    body = (
        "Danke, erledigt.\n"
        "\n"
        "-----Original Message-----\n"
        "Von: Anna Schmidt <anna@example.test>\n"
        "Gesendet: Donnerstag, 7. Juni 2018 10:00\n"
        "An: Ralf Bensmann <ralf@example.test>\n"
        "Cc: Bernd Krause <bernd@example.test>\n"
        "Betreff: Miete\n"
        "\n"
        "Die Miete ist seit März offen.\n"
    )
    save(
        mail(tmp_path, "2018-06-08_0900_outlook_0001", body=body),
        events=[event("Die Miete ist seit März offen")],
    )

    conn = indexed(tmp_path)
    addressees = parties(conn, "Die Miete ist seit März offen", "addressee")

    assert values(conn, "Die Miete ist seit März offen", "speaker") == [ANNA]
    assert [row["value"] for row in addressees] == [RALF, BERND]
    assert {row["evidence"] for row in addressees} == {"quoted-header"}
    assert [row["cue"] for row in addressees] == [f"An: {RALF}", f"Cc: {BERND}"]
    assert (
        statement(conn, "Die Miete ist seit März offen")["said_at"]
        == "2018-06-07T10:00:00"
    )


def test_an_exporter_forward_is_its_author_s_and_passed_on_by_the_forwarder(tmp_path):
    """id: ADR-0008"""
    inner = build_eml(
        sender="Hausverwaltung Nord <info@hv-nord.test>",
        to=RALF,
        date=datetime(2018, 6, 5, 8, 30, tzinfo=SUMMER),
        message_id="<inner@hv-nord.test>",
        subject="Mahnung",
        body_text="Die Miete für März ist weiterhin offen.",
    )
    outer = build_eml(
        sender=RALF,
        to=BERND,
        date=datetime(2018, 6, 8, 9, 0, tzinfo=SUMMER),
        message_id="<outer@example.test>",
        subject="Fwd: Mahnung",
        body_text="Zur Info, siehe unten.",
        forwarded=inner,
    )
    unit = tmp_path / "2018-06-08_0900_fwd_0001"
    unit.mkdir()
    extract_body_and_attachments(message_from_bytes(outer, policy=policy.default), unit)
    (unit / "email.eml").write_bytes(outer)
    (unit / UNIT_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "kind": "mail",
                "subject": "Fwd: Mahnung",
                "date": "2018-06-08T09:00:00+02:00",
            }
        ),
        encoding="utf-8",
    )
    assert FORWARDED_OPENING in (unit / BODY).read_text(encoding="utf-8")
    save(
        unit,
        events=[
            event("Die Miete für März ist weiterhin offen"),
            event("Zur Info, siehe unten"),
        ],
    )

    conn = indexed(tmp_path)
    forwarded = "Die Miete für März ist weiterhin offen"
    [passer] = parties(conn, forwarded, "passed_on_by")

    assert statement(conn, forwarded)["span_kind"] == "forwarded"
    assert values(conn, forwarded, "speaker") == [
        "Hausverwaltung Nord <info@hv-nord.test>"
    ]
    assert {row["evidence"] for row in parties(conn, forwarded, "speaker")} == {
        "forwarded"
    }
    assert values(conn, forwarded, "addressee") == [RALF]
    assert (passer["value"], passer["evidence"]) == (RALF, "headers")
    assert statement(conn, forwarded)["said_at"] == "2018-06-05T08:30:00"
    assert statement(conn, forwarded)["passed_on_at"] == "2018-06-08T09:00:00"
    # The forwarder's own line around it is his.
    assert values(conn, "Zur Info, siehe unten", "speaker") == [RALF]
    assert values(conn, "Zur Info, siehe unten", "passed_on_by") == []


# ---------------------------------------------------------------------------
# Documents and pages
# ---------------------------------------------------------------------------


def test_a_letter_attached_to_a_mail_is_its_writer_s_passed_on_by_the_sender(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path, "2018-06-08_0900_letter_0001", body="Anbei die Mahnung.\n", to=BERND
    )
    (unit / "mahnung.pdf").write_bytes(b"%PDF-1.4 placeholder")
    (unit / "mahnung.pdf.md").write_text(LETTER, encoding="utf-8")
    (unit / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"mahnung.pdf.md": SidecarRecord(source_file="mahnung.pdf")}),
        encoding="utf-8",
    )
    named = [
        Participant(
            "Hausverwaltung Nord GmbH",
            "",
            "sender",
            provenance="document",
            source=SourceRef("mahnung.pdf.md", "Hausverwaltung Nord GmbH"),
        ),
        Participant(
            "Bernd Krause",
            "",
            "recipient",
            provenance="document",
            source=SourceRef("mahnung.pdf.md", "Herr Krause"),
        ),
        Participant(
            "Bernd Krause",
            "",
            "mentioned",
            provenance="document",
            source=SourceRef(
                "mahnung.pdf.md", "Herr Krause hat die Zahlung angekündigt"
            ),
        ),
    ]
    save(
        unit,
        events=[
            event("die Miete für März ist offen", file="mahnung.pdf.md"),
            event("Anbei die Mahnung"),
        ],
        participants=[*mail_participants(to=(BERND,)), *named],
    )

    conn = indexed(tmp_path)
    quote = "die Miete für März ist offen"
    row = statement(conn, quote)
    addressees = parties(conn, quote, "addressee")
    [signer] = parties(conn, quote, "signer")
    [about] = parties(conn, quote, "about")

    assert (row["location"], row["span_kind"]) == ("quote", "document")
    assert values(conn, quote, "speaker") == ["Hausverwaltung Nord GmbH"]
    assert parties(conn, quote, "speaker")[0]["evidence"] == "letter"
    assert (signer["value"], signer["cue"]) == ("Weber", "i.A. Weber")
    # The salutation and the model name two different people: both kept, both marked.
    assert [(r["value"], r["evidence"], r["disputed"]) for r in addressees] == [
        ("Frau Schmidt", "letter", 1),
        ("Bernd Krause", "named-in-text", 1),
    ]
    assert parties(conn, quote, "speaker")[0]["disputed"] == 0
    assert values(conn, quote, "passed_on_by") == [RALF]
    assert (row["said_at"], row["said_at_precision"], row["said_at_evidence"]) == (
        "2018-06-07T00:00:00",
        "day",
        "letter",
    )
    assert row["said_at_original"] == "2018-06-07"
    assert row["passed_on_at"] == "2018-06-08T09:00:00"
    assert (about["value"], about["evidence"]) == ("Bernd Krause", "named-in-text")
    assert about["cue"] == "Herr Krause hat die Zahlung angekündigt"
    # The mail's own sentence is the sender's, and no document's mentioned people are its subject.
    assert values(conn, "Anbei die Mahnung", "speaker") == [RALF]
    assert values(conn, "Anbei die Mahnung", "about") == []


def test_an_imported_document_has_no_one_passing_it_on(tmp_path):
    """id: ADR-0008"""
    letter = (
        "Berlin, 03.05.2019\n\nSehr geehrter Herr Krause,\n\nich kündige den Vertrag zum Juni.\n\n"
        "Mit freundlichen Grüßen\n\nAnna Schmidt\n"
    )
    unit = document_unit(
        tmp_path,
        "2024-05-01_1200_brief_0001",
        {"brief.md": letter},
        source_path="/import",
    )
    save(unit, events=[event("ich kündige den Vertrag zum Juni", file="brief.md")])

    conn = indexed(tmp_path)
    quote = "ich kündige den Vertrag zum Juni"

    assert statement(conn, quote)["span_kind"] == "document"
    assert values(conn, quote, "speaker") == ["Anna Schmidt"]
    assert values(conn, quote, "addressee") == ["Herr Krause"]
    assert values(conn, quote, "passed_on_by") == []
    assert statement(conn, quote)["passed_on_at"] is None
    assert statement(conn, quote)["said_at"] == "2019-05-03T00:00:00"


def test_an_imported_web_page_is_its_author_s_and_addressed_to_the_public(tmp_path):
    """id: ADR-0008"""
    html = (
        '<html><head><meta name="author" content="Maria Weber">'
        '<meta property="article:published_time" content="2024-03-01T10:00:00+01:00">'
        "</head><body><p>Die Sprechstunde entfällt am Freitag.</p></body></html>"
    )
    unit = document_unit(
        tmp_path,
        "2024-05-01_1200_hinweis_0001",
        {
            "hinweis.html": html,
            "hinweis.html.md": "Die Sprechstunde entfällt am Freitag.\n",
        },
        kind="webpage",
        source_url="https://example.test/hinweis",
        source_url_final="https://www.example.test/hinweis",
    )
    (unit / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"hinweis.html.md": SidecarRecord(source_file="hinweis.html")}),
        encoding="utf-8",
    )
    save(
        unit,
        events=[event("Die Sprechstunde entfällt am Freitag", file="hinweis.html.md")],
    )

    conn = indexed(tmp_path)
    quote = "Die Sprechstunde entfällt am Freitag"

    assert statement(conn, quote)["span_kind"] == "page"
    assert [(r["value"], r["evidence"]) for r in parties(conn, quote, "speaker")] == [
        ("Maria Weber", "page")
    ]
    assert values(conn, quote, "addressee") == []
    assert statement(conn, quote)["said_at"] == "2024-03-01T10:00:00"


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

CHAT = "Familie Schmidt"


def chat_archive(tmp_path: Path, settings_for) -> tuple[Path, list[Path]]:
    """Two bursts of one Telegram conversation, imported for real.

    Burst one: a system note, Anna, Bob replying to her, Bob forwarding Carol.
    Burst two, a day later: Dora alone, under the last three messages of burst
    one as marked context.
    """
    root = tmp_path / "box"
    first = datetime(2024, 3, 1, 10, 0)
    second = datetime(2024, 3, 2, 15, 0)
    spec = ChatExportSpec(
        name=CHAT,
        kind="telegram",
        lines=(
            ChatLine(first, "", "Anna hat die Gruppe erstellt", message_id="message1"),
            ChatLine(
                first + timedelta(minutes=1),
                "Anna",
                "Die Miete ist überwiesen",
                message_id="message2",
            ),
            ChatLine(
                first + timedelta(minutes=2),
                "Bob",
                "Danke dir",
                message_id="message3",
                reply_to="message2",
            ),
            ChatLine(
                first + timedelta(minutes=3),
                "Bob",
                "Ich zahle ab Mai",
                message_id="message4",
                forwarded_from="Carol",
            ),
            ChatLine(
                second, "Dora", "Wer zahlt die Nebenkosten?", message_id="message5"
            ),
            ChatLine(
                second + timedelta(minutes=1),
                "Dora",
                "Anna soll die Nebenkosten zahlen",
                message_id="message6",
            ),
        ),
    )
    run_chat_import(settings_for(root), write_chat_export(tmp_path / CHAT, spec))
    units = sorted(ArchiveStorage(root).list_unit_dirs())
    assert len(units) == 2
    return root, units


def test_chat_records_take_their_message_s_envelope(tmp_path, settings_for):
    """id: ADR-0008"""
    root, (first, second) = chat_archive(tmp_path, settings_for)
    save(
        first,
        events=[
            event("Danke dir", actors=("Anna",)),
            event("Ich zahle ab Mai", actors=("Bob",)),
            event("Anna hat die Gruppe erstellt", actors=("Anna",)),
            event("Die Miete ist überwiesen"),
        ],
    )
    save(
        second,
        events=[event("Wer zahlt die Nebenkosten?"), event("Danke dir Bob")],
        items=[item("Danke dir")],
    )

    conn = indexed(root)
    actors = dict(
        conn.execute(
            "SELECT e.quote, a.actor FROM event_actors a JOIN events e ON e.id = a.event_id"
        )
    )

    # A reply names its target; the speaker replaces the model's actor.
    assert [
        (r["value"], r["evidence"])
        for r in parties(conn, "Danke dir", "speaker", "event")
    ] == [("Bob", "headers")]
    [target] = parties(conn, "Danke dir", "addressee", "event")
    assert (target["value"], target["evidence"]) == ("Anna", "headers")
    assert target["cue"] == "(reply to 2024-03-01 10:01 Anna)"
    assert actors["Danke dir"] == "Bob"
    # A forward is the words of whom it was forwarded from, passed on by the poster.
    assert values(conn, "Ich zahle ab Mai", "speaker") == ["Carol"]
    assert values(conn, "Ich zahle ab Mai", "passed_on_by") == ["Bob"]
    assert values(conn, "Ich zahle ab Mai", "addressee") == []
    assert actors["Ich zahle ab Mai"] == "Carol"
    assert statement(conn, "Ich zahle ab Mai")["passed_on_at"] == "2024-03-01T10:03:00"
    # A system note is located, and nobody said it: the model's actor stays.
    assert statement(conn, "Anna hat die Gruppe erstellt")["location"] == "quote"
    assert values(conn, "Anna hat die Gruppe erstellt", "speaker") == []
    assert actors["Anna hat die Gruppe erstellt"] == "Anna"
    # No target: everyone else in the conversation, across both bursts.
    assert values(conn, "Die Miete ist überwiesen", "addressee") == ["Bob", "Dora"]
    assert {
        r["evidence"] for r in parties(conn, "Die Miete ist überwiesen", "addressee")
    } == {"conversation"}
    assert values(conn, "Wer zahlt die Nebenkosten?", "addressee") == ["Anna", "Bob"]
    assert (
        statement(conn, "Wer zahlt die Nebenkosten?")["said_at"]
        == "2024-03-02T15:00:00"
    )
    # Burst two's record of burst one's message, read from the marked context:
    # still Bob's, and counted as read from context.
    context = statement(conn, "Danke dir", "action_item")
    assert (context["location"], context["reference_only"]) == ("quote", 1)
    assert values(conn, "Danke dir", "speaker", "action_item") == ["Bob"]
    # A quote no single message holds is no one's in a two-speaker burst.
    assert statement(conn, "Danke dir Bob")["location"] == "unlocated"


def test_a_chat_speaker_resolves_inside_the_conversation_that_states_them(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root, (first, _second) = chat_archive(tmp_path, settings_for)
    save(first, events=[event("Danke dir")])

    conn = indexed(root)
    [speaker] = parties(conn, "Danke dir", "speaker")

    assert speaker["resolution"] == "conversation"
    assert (
        conn.execute(
            "SELECT conversation FROM people WHERE id = ?", (speaker["person_id"],)
        ).fetchone()[0]
        == CHAT
    )


# ---------------------------------------------------------------------------
# About whom
# ---------------------------------------------------------------------------


def test_about_is_an_exact_alias_in_the_quote(tmp_path, settings_for):
    """id: ADR-0008"""
    root, (_first, second) = chat_archive(tmp_path, settings_for)
    anna_alone = "Anna <anna@example.test>"
    unit = mail(
        root,
        "2018-06-08_0900_mail_0001",
        body=(
            "Bitte an bernd@example.test schicken.\nBernd Krause hat bezahlt.\nAnna hat bezahlt.\n"
        ),
        to=anna_alone,
        cc=BERND,
    )
    save(
        unit,
        events=[
            event("Bitte an bernd@example.test schicken"),
            event("Bernd Krause hat bezahlt"),
            event("Anna hat bezahlt"),
        ],
        participants=mail_participants(to=(anna_alone, BERND)),
    )
    save(second, events=[event("Anna soll die Nebenkosten zahlen")])

    conn = indexed(root)
    bernd = person(conn, "bernd@example.test")

    [by_address] = parties(conn, "Bitte an bernd@example.test schicken", "about")
    assert (by_address["value"], by_address["evidence"], by_address["person_id"]) == (
        "bernd@example.test",
        "quote",
        bernd,
    )
    assert by_address["resolution"] == "address"
    [by_name] = parties(conn, "Bernd Krause hat bezahlt", "about")
    assert (by_name["person_id"], by_name["cue"]) == (bernd, "Bernd Krause")
    # One word from a mail header is too often a first name many people share.
    assert parties(conn, "Anna hat bezahlt", "about") == []
    # Inside its own chat, the same word is a member's display name.
    [in_chat] = parties(conn, "Anna soll die Nebenkosten zahlen", "about")
    assert in_chat["resolution"] == "conversation"
    assert in_chat["person_id"] != person(conn, "anna@example.test")


def test_record_roles_are_not_name_mentions(tmp_path):
    """id: ADR-0008"""
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=REPLY_BODY)
    save(
        unit,
        events=[event("Die Miete ist seit März offen")],
        participants=mail_participants(),
    )

    conn = indexed(tmp_path)

    # Two header participants are the only mentions; the record's roles are rows of their own.
    assert conn.execute("SELECT count(*) FROM mentions").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM record_roles").fetchone()[0] == 1
    assert (
        conn.execute(
            "SELECT count(*) FROM record_roles WHERE resolution = ''"
        ).fetchone()[0]
        == 0
    )


# ---------------------------------------------------------------------------
# Coverage, failures, and the archive left as it was
# ---------------------------------------------------------------------------


def coverage_archive(root: Path) -> None:
    reply = mail(
        root, "2018-06-08_0900_reply_0001", body=REPLY_BODY, body_from_html=True
    )
    save(
        reply,
        events=[
            event("ich habe die Rechnung am Montag bezahlt"),
            event("Die Miete ist seit März offen"),
            event(
                "Die Heizung ist kalt"
            ),  # in neither the own text nor the quote: unlocated
        ],
        items=[item("Bitte zahlen Sie bis Freitag")],
        participants=mail_participants(),
    )
    letter = mail(root, "2018-06-09_0900_letter_0002", body="Anbei.\n", to=BERND)
    (letter / "mahnung.pdf.md").write_text(LETTER, encoding="utf-8")
    save(
        letter,
        events=[
            event("die Miete für März ist offen", file="mahnung.pdf.md"),
            event("nirgends", file="fehlt.pdf.md"),  # a file the unit does not have
        ],
        participants=[
            *mail_participants(to=(BERND,)),
            Participant(
                "Bernd Krause",
                "",
                "mentioned",
                provenance="document",
                source=SourceRef(
                    "mahnung.pdf.md", "Herr Krause hat die Zahlung angekündigt"
                ),
            ),
        ],
    )


def test_index_prints_how_each_record_was_attributed(tmp_path):
    """id: ADR-0008"""
    coverage_archive(tmp_path)

    stats = build_index(ArchiveStorage(tmp_path))
    found = stats.attribution
    printed = format_stats(stats, index_path(tmp_path))

    assert found.records == 6
    assert dict(found.locations) == {"quote": 4, "unlocated": 1, "no-source": 1}
    assert found.speakers[("mail", "headers")] == 1
    assert found.speakers[("mail", "quoted-header")] == 2
    assert found.speakers[("mail", "unknown")] == 1
    assert found.speakers[("document", "letter")] == 1
    assert found.speakers[("document", "unknown")] == 1
    assert found.addressees[("mail", "headers")] == 1
    assert found.addressees[("document", "letter")] == 1
    assert dict(found.about) == {"named-in-text": 1}
    assert found.records_with_about == 1
    assert (found.from_quoted, found.quoted_from, found.duplicates) == (2, 0, 0)
    assert dict(found.html_only) == {"own text": 1, "quoted history": 2, "elsewhere": 1}
    assert found.failed_units == 0
    assert "records               6" in printed
    assert "located      quote 4, unlocated 1, no-source 1" in printed
    assert "speaker      document: letter 1, unknown 1" in printed
    assert "             mail: headers 1, quoted-header 2, unknown 1" in printed
    assert "about        named-in-text 1  (on 1 record(s))" in printed
    assert (
        "quoted       2 read from quoted history: 0 with the original here, 0 hidden as copies"
        in printed
    )
    assert "HTML-only    own text 1, quoted history 2, elsewhere 1" in printed
    for name in ("Anna", "Ralf", "Bernd", "example.test", "Hausverwaltung", "Weber"):
        assert name not in printed


def test_a_unit_that_breaks_a_builder_is_still_indexed_and_counted(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    real = attribution.mail_spans

    def breaks_on(text, own, **kwargs):
        if "KAPUTT" in text:
            raise RuntimeError("a body this cutter cannot read")
        return real(text, own, **kwargs)

    monkeypatch.setattr(attribution, "mail_spans", breaks_on)
    save(
        mail(tmp_path, "2018-06-08_0900_broken_0001", body="KAPUTT und offen.\n"),
        events=[event("KAPUTT")],
    )
    save(
        mail(tmp_path, "2018-06-09_0900_fine_0002", body="Alles bezahlt.\n"),
        events=[event("Alles bezahlt")],
    )

    stats = build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    conn.row_factory = sqlite3.Row

    assert conn.execute("SELECT count(*) FROM units").fetchone()[0] == 2
    assert statement(conn, "KAPUTT")["location"] == "no-source"
    assert statement(conn, "Alles bezahlt")["location"] == "quote"
    assert stats.attribution.failed_units == 1
    assert "unattributed 1 unit(s) could not be read" in format_stats(
        stats, index_path(tmp_path)
    )


def test_a_unit_whose_rows_cannot_be_built_keeps_a_no_source_row_per_record(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    real_rows, real_spans = record_roles.rows_for, attribution.mail_spans

    def rows_break_on(**kwargs):
        if kwargs["analysis"].events[0].source.quote == "KAPUTT":
            raise ValueError("an envelope this cannot write")
        return real_rows(**kwargs)

    def spans_break_on(text, own, **kwargs):
        if "KAPUTT" in text:
            raise RuntimeError("a body this cutter cannot read")
        return real_spans(text, own, **kwargs)

    monkeypatch.setattr(record_roles, "rows_for", rows_break_on)
    monkeypatch.setattr(attribution, "mail_spans", spans_break_on)
    save(
        mail(tmp_path, "2018-06-08_0900_broken_0001", body="KAPUTT\n"),
        events=[event("KAPUTT")],
        items=[item("KAPUTT")],
    )
    save(
        mail(tmp_path, "2018-06-09_0900_fine_0002", body="Alles bezahlt.\n"),
        events=[event("Alles bezahlt")],
    )

    stats = build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    conn.row_factory = sqlite3.Row

    # Both of its failures are one unit's, counted once; every record still has its row.
    assert stats.attribution.failed_units == 1
    assert statement(conn, "KAPUTT", "event")["location"] == "no-source"
    assert statement(conn, "KAPUTT", "action_item")["location"] == "no-source"
    assert values(conn, "KAPUTT", "speaker", "event") == []
    assert statement(conn, "Alles bezahlt")["location"] == "quote"
    assert stats.attribution.records == 3


def test_attributing_reads_the_archive_and_writes_nothing_into_it(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root, (first, _second) = chat_archive(tmp_path, settings_for)
    save(first, events=[event("Danke dir")])
    coverage_archive(root)
    before = {
        path: (path.stat().st_mtime_ns, path.read_bytes())
        for path in root.rglob("*")
        if path.is_file()
    }

    build_index(ArchiveStorage(root))

    after = {
        path: (path.stat().st_mtime_ns, path.read_bytes())
        for path in root.rglob("*")
        if path.is_file() and path != index_path(root)
    }
    assert after == before


@pytest.mark.parametrize(
    "quote", ["", "   ", "(?", "x" * 5000], ids=["empty", "blank", "regex", "long"]
)
def test_odd_quotes_still_get_a_statement_row(tmp_path, quote):
    """id: ADR-0008"""
    save(
        mail(tmp_path, "2018-06-08_0900_mail_0001", body="Alles bezahlt.\n"),
        events=[event(quote)],
    )

    conn = indexed(tmp_path)

    assert conn.execute("SELECT count(*) FROM statements").fetchone()[0] == 1
    # One author's text, the quote not in it: whoever wrote the file wrote it.
    assert conn.execute("SELECT location FROM statements").fetchone()[0] == "citation"
