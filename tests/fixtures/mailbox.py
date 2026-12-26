"""Deterministic, network-free synthetic mailbox generator.

Builds realistic ``.eml`` byte strings and, from those, a full exported-
mailbox tree of the shape ``root/YYYY-MM-DD/<date>_<time>_<subject>_<id>/``
containing ``email.eml``, ``message_body.txt`` (and, when the message has
an HTML part, ``message_body.html``), and raw attachment files.

Design notes
------------
- Nothing here touches the network, IMAP, or Ollama - every byte is
  assembled locally from literals and from ``tests.fixtures.documents``.
- ``build_mailbox`` deliberately reuses the real
  ``ArchiveStorage.create_unit_dir`` and
  ``mail_exporter.extract_body_and_attachments`` to write the tree, rather
  than re-implementing folder-naming or body/attachment-extraction rules
  here. That keeps this fixture in sync with the code under test as it
  changes, instead of silently drifting from it.
- Folder *placement* dates are the fixed ``Message.placement_date`` values
  assigned below - not the result of parsing each message's ``Date``
  header through the real code. ``EmailTools.parse_email_date`` falls back
  to the current time for a missing or unparseable header (ADR-0012
  made the parse itself independent of the host's zone, but not of the
  clock), so calling it here would make this fixture's output depend on
  when the tests run. Using the raw ``.eml`` bytes' ``Date`` header (or
  deliberately omitting/corrupting it) is exactly what lets other tests
  exercise that fallback in isolation - see ``missing_date`` /
  ``unparseable_date`` below and ``tests/test_fixtures.py``.
- Every ``MIMEMultipart`` is given an explicit boundary and every message
  an explicit ``Message-ID``/``Date`` - the stdlib email package injects
  randomness and wall-clock time (``email.generator``'s boundary maker,
  ``email.utils.make_msgid``) unless these are pinned by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email import message_from_bytes
from email.encoders import encode_base64
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import format_datetime
import hashlib
from pathlib import Path
import re
from typing import Callable, Mapping, Sequence

from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.archive.storage import ArchiveStorage

from tests.fixtures.documents import (
    make_corrupt_pdf,
    make_docx,
    make_html,
    make_large_text_pdf,
    make_scanned_pdf,
    make_text_pdf,
    make_txt,
    make_xlsx,
    make_zero_byte_file,
)

# A fixed local timezone (CET, +0100) for realistic Date headers. Never used
# for folder placement - see module docstring.
_TZ = timezone(timedelta(hours=1))

# documents.make_scanned_pdf() renders through Pillow's own PDF writer
# (Image.save(..., format="PDF")), which - unlike every hand-rolled PDF in
# documents.py - stamps /CreationDate and /ModDate with time.gmtime() (see
# PIL/PdfImagePlugin.py). That is real wall-clock non-determinism baked into
# a fixture we are told to leave untouched, so it is neutralised here with a
# same-length substitution (14 digits for 14 digits, so no byte offset
# elsewhere in the PDF shifts) rather than in documents.py itself.
_PDF_TIMESTAMP_PATTERN = re.compile(rb"(/(?:CreationDate|ModDate)\s*\(D:)\d{14}(Z?\))")


def _freeze_pdf_timestamps(pdf_bytes: bytes) -> bytes:
    return _PDF_TIMESTAMP_PATTERN.sub(rb"\g<1>20240101000000\2", pdf_bytes)


@dataclass(frozen=True)
class Attachment:
    """One raw attachment to embed in a synthetic message."""

    filename: str
    content: bytes
    content_type: str = "application/octet-stream"
    disposition: str = "attachment"


@dataclass(frozen=True)
class Message:
    """One synthetic corpus message plus the metadata needed to place it."""

    group: str
    msg_id_str: str
    raw: bytes
    placement_date: datetime
    note: str = ""


def _boundary(message_id: str, tag: str) -> str:
    digest = hashlib.sha1(f"{message_id}:{tag}".encode()).hexdigest()[:24]
    return f"==={digest}==="


def _body_node(
    body_text: str | None, body_html: str | None, charset: str, message_id: str
):
    if body_text is not None and body_html is not None:
        node = MIMEMultipart("alternative", boundary=_boundary(message_id, "alt"))
        node.attach(MIMEText(body_text, "plain", charset))
        node.attach(MIMEText(body_html, "html", charset))
        return node
    if body_text is not None:
        return MIMEText(body_text, "plain", charset)
    if body_html is not None:
        return MIMEText(body_html, "html", charset)
    return MIMEText("", "plain", charset)


def build_eml(
    *,
    subject: str | None = "Synthetic Test Message",
    subject_header: str | None = None,
    sender: str = "Absender <sender@example.test>",
    to: str = "Ralf Bensmann <ralf@bensmann.test>",
    date: datetime | None = datetime(2024, 1, 1, 9, 0, tzinfo=_TZ),
    date_header: str | None = None,
    message_id: str = "<synthetic-default@fixtures.email-to-disk.test>",
    in_reply_to: str | None = None,
    references: Sequence[str] | None = None,
    body_text: str | None = "Synthetic body text.",
    body_html: str | None = None,
    body_charset: str = "utf-8",
    attachments: Sequence[Attachment] = (),
    forwarded: bytes | None = None,
    extra_headers: Mapping[str, str] | None = None,
) -> bytes:
    """Build one synthetic message and return its raw ``.eml`` bytes.

    ``subject_header`` (when given) is stored verbatim as the raw Subject
    header value - use it for RFC 2047 encoded-word literals such as
    ``"=?UTF-8?Q?Terminbest=C3=A4tigung?="`` since Python's own ``Header``
    encoder would pick the encoding for us. ``subject=None`` and
    ``subject_header=None`` together omit the Subject header entirely.

    ``date=None`` (with ``date_header=None``) omits the Date header
    entirely; ``date_header`` (a raw string) injects a deliberately
    unparseable value. Both are used to exercise
    ``EmailTools.parse_email_date``'s fallback path.
    """
    body = _body_node(body_text, body_html, body_charset, message_id)

    # A forwarded message is carried as a real message/rfc822 part, parsed
    # rather than base64-encoded: `mail_exporter.sub_message` reads the inner
    # message out of `get_payload()`, which only returns a Message when the
    # part was parsed as one. Encoding it would produce a part that looks right
    # in a mail client and is invisible to the code under test.
    if forwarded is not None:
        wrapper = MIMEMultipart("mixed", boundary=_boundary(message_id, "fwd"))
        wrapper.attach(body)
        inner = message_from_bytes(forwarded)
        rfc822 = MIMEBase("message", "rfc822")
        rfc822.set_payload([inner])
        wrapper.attach(rfc822)
        body = wrapper

    if attachments:
        msg = MIMEMultipart("mixed", boundary=_boundary(message_id, "mixed"))
        msg.attach(body)
        for att in attachments:
            maintype, _, subtype = att.content_type.partition("/")
            part = MIMEBase(maintype or "application", subtype or "octet-stream")
            part.set_payload(att.content)
            encode_base64(part)
            part.add_header(
                "Content-Disposition", att.disposition, filename=att.filename
            )
            msg.attach(part)
    else:
        msg = body

    if subject_header is not None:
        msg["Subject"] = subject_header
    elif subject is not None:
        msg["Subject"] = subject

    msg["From"] = sender
    msg["To"] = to
    msg["Message-ID"] = message_id
    if in_reply_to is not None:
        msg["In-Reply-To"] = in_reply_to
    if references:
        msg["References"] = " ".join(references)

    if date_header is not None:
        msg["Date"] = date_header
    elif date is not None:
        msg["Date"] = format_datetime(date)

    for name, value in (extra_headers or {}).items():
        msg[name] = value

    return msg.as_bytes()


def _dt(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    """A naive local placement date - never derived from parsing a header."""
    return datetime(year, month, day, hour, minute)


def _dt_tz(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    """An aware date for a realistic ``Date:`` header."""
    return datetime(year, month, day, hour, minute, tzinfo=_TZ)


# --------------------------------------------------------------------------
# Per-group message builders. Each returns a list of
# (placement_date, raw_eml_bytes, note) tuples - most groups produce one
# message, "thread" produces several.
# --------------------------------------------------------------------------

_BuilderResult = list[tuple[datetime, bytes, str]]


def _b_plain_text(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject="Rueckfrage zur Rechnung 4711",
        message_id="<synth-plain-text@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 15, 9, 30),
        body_text=(
            "Hallo Ralf,\n\ndies ist eine einfache Textnachricht ohne Anhaenge.\n\n"
            "Viele Gruesse\nAnna"
        ),
    )
    return [(_dt(2024, 1, 15, 9, 30), raw, "plain text/plain single-part message")]


def _b_multipart_alternative(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject="Meeting Notes",
        message_id="<synth-multipart-alt@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 16, 14, 5),
        body_text="Meeting notes:\n- Item 1\n- Item 2",
        body_html=(
            "<html><body><h1>Meeting Notes</h1><ul><li>Item 1</li>"
            "<li>Item 2</li></ul></body></html>"
        ),
    )
    return [
        (
            _dt(2024, 1, 16, 14, 5),
            raw,
            "multipart/alternative with text/plain and text/html",
        )
    ]


def _b_html_only(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject="Newsletter Update",
        message_id="<synth-html-only@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 17, 8, 0),
        body_text=None,
        body_html=(
            "<html><body><p>Neuigkeiten von <b>Beispiel GmbH</b>.</p>"
            "<p>Second paragraph in English.</p></body></html>"
        ),
    )
    return [(_dt(2024, 1, 17, 8, 0), raw, "HTML-only message, no text/plain part")]


def _b_multipart_mixed_attachments(seed: int) -> _BuilderResult:
    atts = [
        Attachment(
            "Projektbericht.pdf",
            make_text_pdf("Projektbericht\nMARKER-0001"),
            "application/pdf",
        ),
        Attachment(
            "Kalkulation.xlsx",
            make_xlsx([["Posten", "Betrag"], ["Lizenzen", 1200], ["Support", 300]]),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        Attachment(
            "Vertrag.docx",
            make_docx(
                ["Vertragsentwurf", "Bitte pruefen und gegenzeichnen."],
                heading="Vertrag",
            ),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        Attachment("Notizen.txt", make_txt("Kurze Notizen zum Projekt."), "text/plain"),
        Attachment(
            "Seite.html", make_html("<p>Statusseite</p>", "Status"), "text/html"
        ),
    ]
    raw = build_eml(
        subject="Projektunterlagen",
        message_id="<synth-mixed-attachments@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 18, 11, 45),
        body_text="Anbei die Projektunterlagen wie besprochen.",
        attachments=atts,
    )
    return [(_dt(2024, 1, 18, 11, 45), raw, "multipart/mixed with several attachments")]


def _b_encoded_subject_qp(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject_header="=?UTF-8?Q?Terminbest=C3=A4tigung?=",
        message_id="<synth-subject-qp@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 19, 10, 0),
        body_text="Der Termin ist bestaetigt.",
    )
    return [
        (
            _dt(2024, 1, 19, 10, 0),
            raw,
            "RFC 2047 quoted-printable encoded-word Subject (umlaut)",
        )
    ]


def _b_encoded_subject_b64(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject_header="=?UTF-8?B?VGVybWluYmVzdMOkdGlndW5n?=",
        message_id="<synth-subject-b64@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 19, 10, 5),
        body_text="Der Termin ist bestaetigt (Base64 Subject).",
    )
    return [
        (_dt(2024, 1, 19, 10, 5), raw, "RFC 2047 base64 encoded-word Subject (umlaut)")
    ]


def _b_charset_iso8859_1(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject="ISO-8859-1 Body Test",
        message_id="<synth-charset-latin1@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 20, 9, 0),
        body_text="Gruesse aus Muenchen: ä ö ü ß Ä Ö Ü",
        body_charset="iso-8859-1",
    )
    return [(_dt(2024, 1, 20, 9, 0), raw, "non-UTF-8 body charset: iso-8859-1")]


def _b_charset_windows1252(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject="Windows-1252 Body Test",
        message_id="<synth-charset-cp1252@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 20, 9, 30),
        body_text="Preise in Euro: 10€ - Anfuehrungszeichen: “Quote”",
        body_charset="windows-1252",
    )
    return [(_dt(2024, 1, 20, 9, 30), raw, "non-UTF-8 body charset: windows-1252")]


def _b_missing_date(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject="Ohne Datumsangabe",
        message_id="<synth-missing-date@fixtures.email-to-disk.test>",
        date=None,
        body_text="Diese Nachricht hat keinen Date-Header.",
    )
    return [
        (
            _dt(2024, 1, 21, 0, 0),
            raw,
            "missing Date header (EmailTools.parse_email_date falls back to time_frame.now())",
        )
    ]


def _b_unparseable_date(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject="Kaputtes Datum",
        message_id="<synth-unparseable-date@fixtures.email-to-disk.test>",
        date_header="Not a real date at all, 42nd of Nevermonth",
        body_text="Diese Nachricht hat einen kaputten Date-Header.",
    )
    return [(_dt(2024, 1, 21, 0, 30), raw, "unparseable Date header")]


def _b_no_subject(seed: int) -> _BuilderResult:
    raw = build_eml(
        subject=None,
        message_id="<synth-no-subject@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 22, 9, 0),
        body_text="Diese Nachricht hat keinen Subject-Header.",
    )
    return [(_dt(2024, 1, 22, 9, 0), raw, "no Subject header at all")]


def _b_long_subject(seed: int) -> _BuilderResult:
    subject = (
        "Sehr ausfuehrlicher Betreff der eindeutig laenger ist als "
        "fuenfzig Zeichen und die Ordner-Kuerzung testet"
    )
    raw = build_eml(
        subject=subject,
        message_id="<synth-long-subject@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 22, 9, 30),
        body_text="Dieser Betreff ist laenger als die 50-Zeichen-Grenze fuer Ordnernamen.",
    )
    return [
        (
            _dt(2024, 1, 22, 9, 30),
            raw,
            "subject longer than the 50-char folder-name truncation limit",
        )
    ]


def _b_sanitize_stress_attachments(seed: int) -> _BuilderResult:
    long_stem = (
        "Anhang_mit_einem_wirklich_sehr_langen_Dateinamen_der_die_hundert_"
        "Zeichen_Grenze_deutlich_ueberschreitet"
    )
    atts = [
        Attachment(
            "Rechnung_Übersicht_März.pdf",
            make_text_pdf("Rechnungsuebersicht Maerz"),
            "application/pdf",
        ),
        Attachment("Final Report Draft V2.txt", make_txt("draft"), "text/plain"),
        Attachment(
            "../../etc/passwd.txt", make_txt("path traversal attempt"), "text/plain"
        ),
        Attachment(
            "sub\\dir\\evil.txt", make_txt("backslash path attempt"), "text/plain"
        ),
        Attachment(
            f"{long_stem}.pdf", make_text_pdf("long name payload"), "application/pdf"
        ),
    ]
    raw = build_eml(
        subject="Dateinamen-Stresstest",
        message_id="<synth-sanitize-stress@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 23, 10, 0),
        body_text="Anhaenge mit Sonderfaellen im Dateinamen.",
        attachments=atts,
    )
    return [
        (
            _dt(2024, 1, 23, 10, 0),
            raw,
            "attachment filenames stressing EmailTools.sanitize_filename",
        )
    ]


def _b_docx_pdf_name_collision(seed: int) -> _BuilderResult:
    atts = [
        Attachment(
            "report.pdf",
            make_text_pdf("Report content, PDF version."),
            "application/pdf",
        ),
        Attachment(
            "report.docx",
            make_docx(["Report content, DOCX version."], heading="Report"),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
    ]
    raw = build_eml(
        subject="Report Anhaenge",
        message_id="<synth-docx-pdf-collision@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 23, 11, 0),
        body_text="Zwei Formate desselben Reports.",
        attachments=atts,
    )
    return [
        (
            _dt(2024, 1, 23, 11, 0),
            raw,
            "report.pdf + report.docx: same stem, different extension "
            "(historically collided under ArchiveStorage.get_md_path_for_pdf; "
            "see tests/test_fixtures.py)",
        )
    ]


def _b_colliding_sanitized_attachment_names(seed: int) -> _BuilderResult:
    atts = [
        Attachment("Report:v1.txt", b"version A", "text/plain"),
        Attachment("Report?v1.txt", b"version B", "text/plain"),
    ]
    raw = build_eml(
        subject="Zwei kollidierende Dateinamen",
        message_id="<synth-colliding-names@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 23, 12, 0),
        body_text="Zwei Anhaenge, deren Namen nach der Bereinigung identisch waeren.",
        attachments=atts,
    )
    return [
        (
            _dt(2024, 1, 23, 12, 0),
            raw,
            "two attachments colliding after sanitize_filename",
        )
    ]


def _b_zero_byte_attachment(seed: int) -> _BuilderResult:
    atts = [
        Attachment("leer.bin", make_zero_byte_file(), "application/octet-stream"),
        Attachment(
            "begleittext.txt",
            make_txt("Diese Nachricht enthaelt auch einen leeren Anhang."),
            "text/plain",
        ),
    ]
    raw = build_eml(
        subject="Leerer Anhang",
        message_id="<synth-zero-byte@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 24, 9, 0),
        body_text="Ein Anhang in dieser Nachricht ist absichtlich leer.",
        attachments=atts,
    )
    return [(_dt(2024, 1, 24, 9, 0), raw, "zero-byte attachment")]


def _b_corrupt_pdf_attachment(seed: int) -> _BuilderResult:
    atts = [Attachment("beschaedigt.pdf", make_corrupt_pdf(), "application/pdf")]
    raw = build_eml(
        subject="Beschaedigtes PDF",
        message_id="<synth-corrupt-pdf@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 24, 10, 0),
        body_text="Das angehaengte PDF ist absichtlich beschaedigt.",
        attachments=atts,
    )
    return [(_dt(2024, 1, 24, 10, 0), raw, "corrupt/truncated PDF attachment")]


def _b_text_and_scanned_pdf(seed: int) -> _BuilderResult:
    atts = [
        Attachment(
            "Textlayer.pdf",
            make_text_pdf("Hello from a genuine PDF text layer.\nMARKER-0001"),
            "application/pdf",
        ),
        Attachment(
            "Scan.pdf",
            _freeze_pdf_timestamps(
                make_scanned_pdf("Gescanntes Dokument\nMARKER-SCAN-0001")
            ),
            "application/pdf",
        ),
    ]
    raw = build_eml(
        subject="Text- und Scan-PDF",
        message_id="<synth-scanned-vs-text@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 24, 11, 0),
        body_text="Ein echtes Text-PDF und ein gescanntes Bild-PDF im Vergleich.",
        attachments=atts,
    )
    return [
        (
            _dt(2024, 1, 24, 11, 0),
            raw,
            "genuine text-layer PDF alongside an image-only scanned PDF",
        )
    ]


def _b_large_document(seed: int) -> _BuilderResult:
    # num_markers=160 comfortably clears LARGE_DOC_CHUNK_THRESHOLD_CHARS once
    # rendered to a PDF and extracted back out (120, the generator's own
    # default, does not - see tests/test_fixtures.py).
    atts = [
        Attachment(
            "Grosses_Dokument.pdf",
            make_large_text_pdf(seed, num_markers=160),
            "application/pdf",
        )
    ]
    raw = build_eml(
        subject="Umfangreiches Dokument",
        message_id="<synth-large-document@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 25, 9, 0),
        body_text="Anbei ein sehr umfangreiches Dokument.",
        attachments=atts,
    )
    return [
        (_dt(2024, 1, 25, 9, 0), raw, "large document exceeding the chunk threshold")
    ]


def _b_mixed_german_english(seed: int) -> _BuilderResult:
    body = (
        "Hallo Team,\n\nanbei ein kurzes Update auf Deutsch.\n\n"
        "Hi team,\n\nand here is the same update in English for our US colleagues.\n\n"
        "Viele Gruesse / Best regards\nAnna"
    )
    raw = build_eml(
        subject="Quartalsupdate / Quarterly Update",
        message_id="<synth-mixed-lang@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 1, 26, 15, 0),
        body_text=body,
    )
    return [(_dt(2024, 1, 26, 15, 0), raw, "mixed German and English content")]


def _b_thread(seed: int) -> _BuilderResult:
    id_a = "<synth-thread-a@fixtures.email-to-disk.test>"
    id_b = "<synth-thread-b@fixtures.email-to-disk.test>"
    id_c = "<synth-thread-c@fixtures.email-to-disk.test>"
    id_d = "<synth-thread-d@fixtures.email-to-disk.test>"

    raw_a = build_eml(
        subject="Vertragsverhandlung Lieferant XY",
        message_id=id_a,
        date=_dt_tz(2024, 1, 29, 9, 0),
        body_text="Anbei unser erster Entwurf zur Vertragsverhandlung.",
    )
    raw_b = build_eml(
        subject="Re: Vertragsverhandlung Lieferant XY",
        message_id=id_b,
        in_reply_to=id_a,
        references=[id_a],
        date=_dt_tz(2024, 1, 30, 10, 15),
        body_text="Danke, wir haben ein paar Anmerkungen.",
    )
    raw_c = build_eml(
        subject="AW: Vertragsverhandlung Lieferant XY",
        message_id=id_c,
        in_reply_to=id_b,
        references=[id_a, id_b],
        date=_dt_tz(2024, 2, 2, 8, 30),
        body_text="Hier die ueberarbeitete Fassung.",
    )
    raw_d = build_eml(
        subject="Re: AW: Vertragsverhandlung Lieferant XY",
        message_id=id_d,
        in_reply_to=id_c,
        references=[id_a, id_b, id_c],
        date=_dt_tz(2024, 2, 5, 16, 45),
        body_text="Einverstanden, bitte final gegenzeichnen.",
    )

    return [
        (_dt(2024, 1, 29, 9, 0), raw_a, "thread message 1/4 (root)"),
        (_dt(2024, 1, 30, 10, 15), raw_b, "thread message 2/4 (Re:)"),
        (
            _dt(2024, 2, 2, 8, 30),
            raw_c,
            "thread message 3/4 (AW:), different month folder",
        ),
        (_dt(2024, 2, 5, 16, 45), raw_d, "thread message 4/4 (Re: AW:)"),
    ]


# --------------------------------------------------------------------------
# Extraction-fact groups.
#
# Every group above this point tests transport: encodings, charsets, malformed
# headers, attachment naming. None of them tests what the model is supposed to
# get OUT of a message, and a measurement over the 25 analysed fixtures showed
# what that costs: `request` and `other` were produced zero times, and so were
# month- and year-precision dates. `other` is the one that matters most, since
# bug 39 is entirely about it - the signal the prompt work most needs was the
# one no local fixture could show.
#
# These messages are written so the correct extraction is unambiguous, and the
# expectation is recorded next to them in expectations.py rather than left for
# a reader to infer.
# --------------------------------------------------------------------------


def _b_explicit_request(seed: int) -> _BuilderResult:
    """A direct request, beside a deadline that must NOT become an action item.

    The prompt draws that line explicitly ("extract an action item ONLY if the
    text contains an explicit command or direct request"). Both sides of it are
    in one message so the boundary is tested rather than just the easy half.
    """
    raw = build_eml(
        subject="Unterlagen zur Pruefung",
        message_id="<synth-request@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 2, 5, 10, 15),
        body_text=(
            "Hallo Ralf,\n\n"
            "bitte senden Sie mir bis zum 12.02.2024 die unterschriebene "
            "Einverstaendniserklaerung zurueck.\n\n"
            "Die Widerspruchsfrist gegen den Bescheid laeuft unabhaengig davon "
            "am 29.02.2024 ab.\n\n"
            "Viele Gruesse\nSabine Vogt"
        ),
    )
    return [
        (
            _dt(2024, 2, 5, 10, 15),
            raw,
            "an explicit request plus a deadline that is not one",
        )
    ]


def _b_tempting_other(seed: int) -> _BuilderResult:
    """Four events that invite `other` while each fitting a listed kind.

    Bug 39's mechanism, reproduced deliberately: the top `other` subtypes on the
    real corpus named scheduled meetings, i.e. the model reached for the escape
    hatch to unlock a label. Each event here is named something the vocabulary
    does not use, and each one still belongs to a listed kind.
    """
    raw = build_eml(
        subject="Organisatorisches",
        message_id="<synth-tempting-other@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 2, 8, 8, 0),
        body_text=(
            "Hallo zusammen,\n\n"
            "der Jour fixe findet am 20.02.2024 um 09:00 Uhr statt.\n"
            "Die Hospitation im Werk ist fuer den 22.02.2024 vorgesehen.\n"
            "Der Betriebsausflug wurde auf den 05.03.2024 gelegt.\n"
            "Das Abstimmungsgespraech mit der Fachabteilung ist am 27.02.2024 "
            "um 14:00 Uhr angesetzt.\n\n"
            "Gruesse\nMartin"
        ),
    )
    return [
        (
            _dt(2024, 2, 8, 8, 0),
            raw,
            "four appointments named things the vocabulary does not use",
        )
    ]


def _b_genuine_other(seed: int) -> _BuilderResult:
    """One event that really does fit none of the listed kinds."""
    raw = build_eml(
        subject="Stromausfall im Buero",
        message_id="<synth-genuine-other@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 2, 9, 16, 40),
        body_text=(
            "Hallo,\n\n"
            "am 09.02.2024 fiel gegen 15:00 Uhr im gesamten Gebaeude der Strom "
            "aus. Die Ursache war ein Defekt am Hausanschluss.\n\n"
            "Gruesse\nHausverwaltung"
        ),
    )
    return [(_dt(2024, 2, 9, 16, 40), raw, "an incident that fits no listed kind")]


def _b_partial_dates(seed: int) -> _BuilderResult:
    """Month- and year-precision dates, which no fixture produced before.

    `precision_for()` exists so a record claiming date="2024-07" with
    precision="day" is caught, and `reverify` repairs exactly that. Without a
    fixture that produces a partial date, that repair is unit-tested and never
    integration-tested.
    """
    raw = build_eml(
        subject="Zeitplan Sanierung",
        message_id="<synth-partial-dates@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 2, 12, 11, 5),
        body_text=(
            "Hallo Ralf,\n\n"
            "die Sanierung beginnt im Juli 2024. Der Abschluss ist fuer 2025 "
            "vorgesehen.\n\n"
            "Die Zwischenabnahme findet am 15.09.2024 statt.\n\n"
            "Gruesse\nPlanungsbuero"
        ),
    )
    return [
        (_dt(2024, 2, 12, 11, 5), raw, "month, year and day precision in one message")
    ]


def _b_named_times(seed: int) -> _BuilderResult:
    """A message that names clock times, and one that only names a day.

    Feature 30 added
    `minute` precision because a chat burst is minutes long and everything
    extracted from one was rounded to its date. The fixture has to test both
    directions: a time the text states must be *kept*, and a day stated without
    one must not acquire `00:00` - the fabricated precision `DatePrecision`
    exists to prevent.
    """
    raw = build_eml(
        subject="Termine kommende Woche",
        message_id="<synth-named-times@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 3, 4, 8, 15),
        body_text=(
            "Hallo Ralf,\n\n"
            "der Ortstermin ist am 12.03.2024 um 14:30 Uhr.\n"
            "Die Uebergabe der Unterlagen findet am 13.03.2024 statt.\n"
            "Die Besprechung beginnt am 14.03.2024 um 09:00.\n\n"
            "Gruesse\nPlanungsbuero"
        ),
    )
    return [(_dt(2024, 3, 4, 8, 15), raw, "two stated clock times and one bare day")]


#: The two people of `build_answered_thread` (wave 124).
REQUESTER = "Ralf Bensmann <ralf@bensmann.test>"
ANSWERER = "A. Berger <berger@example.test>"


def _b_answered_request(
    seed: int, *, requester: str | None = None, answerer: str | None = None
) -> _BuilderResult:
    """A request and, in the reply, the thing that discharges it.

    ``requester`` and ``answerer`` default to `build_eml`'s one sender for both
    mails, which is how the pinned group was built: its bytes are held by
    ``SHARED_WITH_MAIN``, so they stay. One sender for both makes the reply
    the requester's own follow-up to the index, so `build_answered_thread`
    gives the two mails two people.

    The corpus had no pair standing in an **answer relation**. That gap is why
    tier 3's behaviour could not be judged: on 260 real candidate pairs it
    confirmed none, and there was no case anywhere with a *known* correct
    verdict to tell "the machinery cannot see an answer" from "this archive
    holds few". Feature 23's argument, one layer up.

    Built to be unambiguous on purpose. The reply names the same document, says
    it has been sent, and says nothing else - so a rejection here is a statement
    about the machinery and not about a hard case. The distractor is in the same
    reply and dated earlier, because that is the shape that was silently
    producing backwards edges before `_may_answer`.
    """
    id_request = "<synth-answered-request@fixtures.email-to-disk.test>"
    id_answer = "<synth-answered-reply@fixtures.email-to-disk.test>"
    # Passed only when given, so the pinned group's mails are built exactly as before.
    asking = {"sender": requester, "to": answerer} if requester and answerer else {}
    answering = {"sender": answerer, "to": requester} if requester and answerer else {}

    raw_request = build_eml(
        **asking,
        subject="Unterzeichnete Vereinbarung",
        message_id=id_request,
        date=_dt_tz(2024, 3, 11, 9, 0),
        body_text=(
            "Sehr geehrte Frau Berger,\n\n"
            "bitte senden Sie mir die unterzeichnete Vereinbarung bis zum "
            "20.03.2024 zu.\n\n"
            "Mit freundlichen Gruessen\nRalf Bensmann"
        ),
    )
    raw_answer = build_eml(
        **answering,
        subject="Re: Unterzeichnete Vereinbarung",
        message_id=id_answer,
        in_reply_to=id_request,
        references=[id_request],
        date=_dt_tz(2024, 3, 14, 11, 30),
        body_text=(
            "Sehr geehrter Herr Bensmann,\n\n"
            "die unterzeichnete Vereinbarung haben wir Ihnen heute, am "
            "14.03.2024, zugesandt.\n\n"
            "Zur Erinnerung: unser Kickoff-Termin war am 02.03.2024.\n\n"
            "Mit freundlichen Gruessen\nA. Berger"
        ),
    )
    return [
        (_dt(2024, 3, 11, 9, 0), raw_request, "an explicit request with a deadline"),
        (
            _dt(2024, 3, 14, 11, 30),
            raw_answer,
            "the reply that discharges it, plus an earlier distractor",
        ),
    ]


def _b_amounts_and_currencies(seed: int) -> _BuilderResult:
    """European decimal comma and a non-EUR currency.

    "1.250,00 EUR is amount 1250.00" is a normalisation the prompt states and
    nothing checked end to end.
    """
    raw = build_eml(
        subject="Kostenaufstellung",
        message_id="<synth-amounts@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 2, 14, 9, 20),
        body_text=(
            "Hallo,\n\n"
            "die Rechnung 8842 ueber 12.480,75 EUR ist am 01.03.2024 faellig.\n"
            "Die Zusatzleistung wurde mit 950,00 CHF berechnet.\n"
            "Fuer die Nachbestellung liegt noch kein Betrag vor.\n\n"
            "Gruesse\nBuchhaltung"
        ),
    )
    return [
        (
            _dt(2024, 2, 14, 9, 20),
            raw,
            "decimal comma, a non-EUR currency, and an unpriced item",
        )
    ]


def _b_forwarded_message(seed: int) -> _BuilderResult:
    """A fact carried ONLY inside a forwarded message/rfc822 part.

    `forwarded_text` and the message/rfc822 branch of `collect_body` exist
    because "forwarded mail is often where the substance is", and a grep across
    tests/ for forwarded_text|FORWARDED_OPENING|rfc822 returned nothing. The
    outer body deliberately states no date and no amount, so a regression that
    drops the forwarded part fails on the facts rather than on a byte count.
    """
    inner = build_eml(
        subject="Terminbestaetigung Gutachten",
        sender="Gutachterbuero <gutachten@example.test>",
        to="Sabine Vogt <sabine@example.test>",
        message_id="<synth-forwarded-inner@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 2, 19, 7, 45),
        body_text=(
            "Sehr geehrte Frau Vogt,\n\n"
            "der Ortstermin zur Begutachtung findet am 11.03.2024 um 10:30 Uhr "
            "statt. Die Gutachtenkosten betragen 1.840,00 EUR.\n\n"
            "Mit freundlichen Gruessen\nDipl.-Ing. Keller"
        ),
    )
    raw = build_eml(
        subject="Fwd: Terminbestaetigung Gutachten",
        message_id="<synth-forwarded-outer@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 2, 19, 9, 0),
        body_text="Hallo Ralf,\n\nzur Kenntnis, siehe unten.\n\nGruesse\nSabine",
        forwarded=inner,
    )
    return [
        (
            _dt(2024, 2, 19, 9, 0),
            raw,
            "a date and an amount present only in the forwarded part",
        )
    ]


def _b_decisions_and_commitments(seed: int) -> _BuilderResult:
    """A decision, a commitment and a statement, each unambiguous.

    These three did occur in the corpus before - incidentally, as a by-product
    of messages written to test encodings. Incidental coverage is precisely how
    `request` and `other` reached zero without anyone noticing, so they are
    made deliberate here.
    """
    raw = build_eml(
        subject="Ergebnis der Sitzung",
        message_id="<synth-decisions@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 2, 21, 13, 30),
        body_text=(
            "Hallo Ralf,\n\n"
            "der Antrag auf Fristverlaengerung wurde am 21.02.2024 abgelehnt.\n"
            "Ich uebernehme die Ueberarbeitung der Anlage 3 und liefere sie bis "
            "zum 28.02.2024.\n"
            "Die Messwerte vom 19.02.2024 sind unveraendert gueltig; fruehere "
            "Angaben dazu waren falsch.\n\n"
            "Gruesse\nDr. Meyer"
        ),
    )
    return [
        (_dt(2024, 2, 21, 13, 30), raw, "a refusal, an undertaking and a correction")
    ]


# --------------------------------------------------------------------------
# Module 9: which way a payment went and whether it is still due, a
# decision's yes or no, quoted history (review RV4), and - in directory.py - a
# document's roles. One payment or one decision per message, so the field
# under test is the only thing that can be wrong. The expected values and the
# reasoning for each are in expectations.py.
# --------------------------------------------------------------------------


def _b_fee_received(seed: int) -> _BuilderResult:
    """A fee the sender confirms having received: to the sender, paid."""
    raw = build_eml(
        subject="Zahlungseingang Kursgebuehr",
        sender="Kursbuero Volkshochschule <kurse@vhs.example.test>",
        message_id="<synth-fee-received@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 3, 5, 10, 0),
        body_text=(
            "Sehr geehrter Herr Bensmann,\n\n"
            "Ihre Zahlung von 120,00 EUR fuer den Kurs Holzwerkstatt ist am "
            "04.03.2024 bei uns eingegangen. Vielen Dank.\n\n"
            "Mit freundlichen Gruessen\nKursbuero"
        ),
    )
    return [(_dt(2024, 3, 5, 10, 0), raw, "a fee received by the sender")]


def _b_invoice_due(seed: int) -> _BuilderResult:
    """An invoice from the party that is owed: to the sender, due."""
    raw = build_eml(
        subject="Invoice for April workshop rental",
        sender="Riverside Workshops <accounts@riverside.example.test>",
        message_id="<synth-invoice-due@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 3, 25, 9, 0),
        body_text=(
            "Dear Mr Bensmann,\n\n"
            "please find our invoice 2024-117 for the April workshop rental. "
            "The amount of 480.00 EUR is due on 15.04.2024.\n\n"
            "Kind regards\nRiverside Workshops"
        ),
    )
    return [(_dt(2024, 3, 25, 9, 0), raw, "an invoice the reader owes the sender")]


def _b_deposit_refund_promised(seed: int) -> _BuilderResult:
    """A payment the sender will make: from the sender, due."""
    raw = build_eml(
        subject="Rueckzahlung Kaution",
        sender="Hausverwaltung Krueger <verwaltung@krueger.example.test>",
        message_id="<synth-deposit-refund@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 4, 2, 14, 0),
        body_text=(
            "Sehr geehrter Herr Bensmann,\n\n"
            "die Wohnungsabnahme ist abgeschlossen. Ihre Kaution in Hoehe von "
            "1.500,00 EUR ueberweisen wir Ihnen bis zum 30.04.2024 zurueck.\n\n"
            "Mit freundlichen Gruessen\nHausverwaltung Krueger"
        ),
    )
    return [(_dt(2024, 4, 2, 14, 0), raw, "a refund the sender undertakes to pay")]


def _b_refund_sent(seed: int) -> _BuilderResult:
    """A payment the sender reports having made: from the sender, paid."""
    raw = build_eml(
        subject="Refund issued",
        sender="Northwind Online Shop <support@northwind.example.test>",
        message_id="<synth-refund-sent@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 4, 3, 16, 20),
        body_text=(
            "Hello Ralf,\n\n"
            "we have refunded 75.50 EUR for the returned lamp to your account "
            "on 03.04.2024.\n\n"
            "Best regards\nNorthwind Support"
        ),
    )
    return [(_dt(2024, 4, 3, 16, 20), raw, "a refund the sender has already paid")]


def _b_unsigned_payment(seed: int) -> _BuilderResult:
    """A payment reported without a greeting or a signature: only the headers name anyone."""
    raw = build_eml(
        subject="Fahrrad",
        sender="Miriam Lenz <miriam@lenz.example.test>",
        message_id="<synth-unsigned-payment@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 4, 8, 18, 40),
        body_text="hab dir gerade die 1.350 EUR fuer das Rad ueberwiesen.",
    )
    return [(_dt(2024, 4, 8, 18, 40), raw, "a payment whose payer only From: names")]


def _b_decision_refused(seed: int) -> _BuilderResult:
    """A decision that refuses what it decides on."""
    raw = build_eml(
        subject="Bescheid Kostenerstattung",
        sender="Versicherung Nord <leistung@versicherung.example.test>",
        message_id="<synth-decision-refused@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 3, 20, 11, 0),
        body_text=(
            "Sehr geehrter Herr Bensmann,\n\n"
            "nach Pruefung Ihrer Unterlagen lehnen wir Ihren Antrag vom "
            "01.03.2024 auf Erstattung der Reparaturkosten ab.\n\n"
            "Mit freundlichen Gruessen\nVersicherung Nord"
        ),
    )
    return [(_dt(2024, 3, 20, 11, 0), raw, "a decision that refuses")]


def _b_decision_accepted(seed: int) -> _BuilderResult:
    """A decision that accepts what it decides on."""
    raw = build_eml(
        subject="Handover postponement approved",
        sender="City Housing Office <housing@city.example.test>",
        message_id="<synth-decision-accepted@fixtures.email-to-disk.test>",
        date=_dt_tz(2024, 3, 21, 9, 30),
        body_text=(
            "Dear Mr Bensmann,\n\n"
            "we have approved your request to postpone the handover of the flat "
            "to 20.05.2024.\n\n"
            "Kind regards\nCity Housing Office"
        ),
    )
    return [(_dt(2024, 3, 21, 9, 30), raw, "a decision that accepts")]


#: The original's text, quoted verbatim in the reply below, so the reply's
#: quoted history matches the original's own text whichever way the pipeline
#: recognises an original - by the headers' Message-ID or by the text.
_WATER_DAMAGE_ORIGINAL = (
    "Sehr geehrte Damen und Herren,\n\n"
    "die Miete fuer Maerz ueber 850,00 EUR zahle ich erst nach Behebung des "
    "Schadens in der Kueche.\n\n"
    "Mit freundlichen Gruessen\nRalf Bensmann"
)


def _quoted(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.split("\n"))


def _b_quoted_original_in_archive(seed: int) -> _BuilderResult:
    """A reply whose quoted history's original is in the corpus (RV4).

    The original is emitted first, so it is in the archive before the reply
    under any acquisition order. Its folder matches no expectation: it is the
    original, analysed for itself, and the expectation is about the reply.
    """
    id_original = "<synth-water-damage@fixtures.email-to-disk.test>"
    id_reply = "<synth-water-damage-reply@fixtures.email-to-disk.test>"
    raw_original = build_eml(
        subject="Wasserschaden Kueche",
        sender="Ralf Bensmann <ralf@bensmann.test>",
        to="Hausverwaltung Krueger <verwaltung@krueger.example.test>",
        message_id=id_original,
        date=_dt_tz(2024, 3, 12, 9, 15),
        body_text=_WATER_DAMAGE_ORIGINAL,
    )
    raw_reply = build_eml(
        subject="Re: Wasserschaden Kueche",
        sender="Hausverwaltung Krueger <verwaltung@krueger.example.test>",
        message_id=id_reply,
        in_reply_to=id_original,
        references=[id_original],
        date=_dt_tz(2024, 3, 14, 15, 0),
        body_text=(
            "Sehr geehrter Herr Bensmann,\n\n"
            "der Handwerker kommt am 18.03.2024 um 08:00 Uhr.\n\n"
            "Mit freundlichen Gruessen\nHausverwaltung Krueger\n\n"
            "Am 12.03.2024 um 09:15 schrieb Ralf Bensmann <ralf@bensmann.test>:\n"
            f"{_quoted(_WATER_DAMAGE_ORIGINAL)}\n"
        ),
    )
    return [
        (_dt(2024, 3, 12, 9, 15), raw_original, "the original a later reply quotes"),
        (
            _dt(2024, 3, 14, 15, 0),
            raw_reply,
            "a reply quoting an original that is in the archive",
        ),
    ]


def _b_quoted_original_absent(seed: int) -> _BuilderResult:
    """A reply whose quoted original is not in the corpus: the only copy."""
    raw = build_eml(
        subject="Re: Storage unit rent",
        message_id="<synth-storage-reply@fixtures.email-to-disk.test>",
        in_reply_to="<synth-storage-original-not-in-corpus@fixtures.email-to-disk.test>",
        references=[
            "<synth-storage-original-not-in-corpus@fixtures.email-to-disk.test>"
        ],
        sender="Ralf Bensmann <ralf@bensmann.test>",
        to="Northwind Storage <billing@northwind.example.test>",
        date=_dt_tz(2024, 3, 6, 8, 0),
        body_text=(
            "Thanks, noted.\n\nRalf\n\n"
            "On Tue, 5 Mar 2024 at 10:00, Northwind Storage "
            "<billing@northwind.example.test> wrote:\n"
            "> Dear customer,\n>\n"
            "> your storage unit rent of 95.00 EUR is due on 01.04.2024.\n>\n"
            "> Northwind Storage\n"
        ),
    )
    return [
        (
            _dt(2024, 3, 6, 8, 0),
            raw,
            "a reply quoting an original that is not in the archive",
        )
    ]


ALL_GROUPS: tuple[str, ...] = (
    "plain_text",
    "multipart_alternative",
    "html_only",
    "multipart_mixed_attachments",
    "encoded_subject_qp",
    "encoded_subject_b64",
    "charset_iso8859_1",
    "charset_windows1252",
    "missing_date",
    "unparseable_date",
    "no_subject",
    "long_subject",
    "sanitize_stress_attachments",
    "docx_pdf_name_collision",
    "colliding_sanitized_attachment_names",
    "zero_byte_attachment",
    "corrupt_pdf_attachment",
    "text_and_scanned_pdf",
    "large_document",
    "mixed_german_english",
    "thread",
    "explicit_request",
    "tempting_other",
    "genuine_other",
    "partial_dates",
    "named_times",
    "answered_request",
    "amounts_and_currencies",
    "forwarded_message",
    "decisions_and_commitments",
    # Appended, never inserted: the counter that numbers each folder runs in
    # this order, so a group inserted earlier would rename every later one.
    "fee_received",
    "invoice_due",
    "deposit_refund_promised",
    "refund_sent",
    "decision_refused",
    "decision_accepted",
    "quoted_original_in_archive",
    "quoted_original_absent",
    "unsigned_payment",
)

_BUILDERS: dict[str, Callable[[int], _BuilderResult]] = {
    "plain_text": _b_plain_text,
    "multipart_alternative": _b_multipart_alternative,
    "html_only": _b_html_only,
    "multipart_mixed_attachments": _b_multipart_mixed_attachments,
    "encoded_subject_qp": _b_encoded_subject_qp,
    "encoded_subject_b64": _b_encoded_subject_b64,
    "charset_iso8859_1": _b_charset_iso8859_1,
    "charset_windows1252": _b_charset_windows1252,
    "missing_date": _b_missing_date,
    "unparseable_date": _b_unparseable_date,
    "no_subject": _b_no_subject,
    "long_subject": _b_long_subject,
    "sanitize_stress_attachments": _b_sanitize_stress_attachments,
    "docx_pdf_name_collision": _b_docx_pdf_name_collision,
    "colliding_sanitized_attachment_names": _b_colliding_sanitized_attachment_names,
    "zero_byte_attachment": _b_zero_byte_attachment,
    "corrupt_pdf_attachment": _b_corrupt_pdf_attachment,
    "text_and_scanned_pdf": _b_text_and_scanned_pdf,
    "large_document": _b_large_document,
    "mixed_german_english": _b_mixed_german_english,
    "thread": _b_thread,
    "explicit_request": _b_explicit_request,
    "tempting_other": _b_tempting_other,
    "genuine_other": _b_genuine_other,
    "partial_dates": _b_partial_dates,
    "named_times": _b_named_times,
    "answered_request": _b_answered_request,
    "amounts_and_currencies": _b_amounts_and_currencies,
    "forwarded_message": _b_forwarded_message,
    "decisions_and_commitments": _b_decisions_and_commitments,
    "fee_received": _b_fee_received,
    "invoice_due": _b_invoice_due,
    "deposit_refund_promised": _b_deposit_refund_promised,
    "refund_sent": _b_refund_sent,
    "decision_refused": _b_decision_refused,
    "decision_accepted": _b_decision_accepted,
    "quoted_original_in_archive": _b_quoted_original_in_archive,
    "quoted_original_absent": _b_quoted_original_absent,
    "unsigned_payment": _b_unsigned_payment,
}

assert set(_BUILDERS) == set(ALL_GROUPS)  # keep the two in lockstep


@dataclass(frozen=True)
class MailboxSpec:
    """Controls which message groups ``build_messages``/``build_mailbox`` emit.

    ``seed`` is forwarded to the (few) generators in ``documents.py`` that
    need one - e.g. the large document's procedurally generated filler
    text - so the whole corpus stays reproducible for a given seed.
    """

    seed: int = 1_700_000_000
    groups: frozenset[str] = field(default_factory=lambda: frozenset(ALL_GROUPS))


def build_messages(spec: MailboxSpec | None = None) -> list[Message]:
    """Build the whole corpus in memory, in a fixed, deterministic order."""
    spec = spec or MailboxSpec()
    unknown = spec.groups - set(ALL_GROUPS)
    if unknown:
        raise ValueError(f"Unknown MailboxSpec group(s): {sorted(unknown)}")

    messages: list[Message] = []
    counter = 1000
    for group in ALL_GROUPS:
        if group not in spec.groups:
            continue
        for placement_date, raw, note in _BUILDERS[group](spec.seed):
            counter += 1
            messages.append(
                Message(
                    group=group,
                    msg_id_str=str(counter),
                    raw=raw,
                    placement_date=placement_date,
                    note=note,
                )
            )
    return messages


def eml_bytes(spec: MailboxSpec | None = None) -> list[bytes]:
    """Raw ``.eml`` bytes for every message in the corpus, nothing written to disk.

    For exporter-level tests that want to feed bytes straight to
    ``email.message_from_bytes`` without materialising a tree.
    """
    return [m.raw for m in build_messages(spec)]


def build_mailbox(root: Path, spec: MailboxSpec | None = None) -> Path:
    """Write an exported-mailbox tree as ``mail_exporter`` would have produced it.

    ``root`` stands for one stream's directory, the ``<account>/<folder>/``
    that ``tree_for`` names; below it the tree is the export's. Every later
    stage walks the archive (``list_unit_dirs``), so units rooted here read
    the same as mail filed two levels deeper. Nothing exports into this tree.

    Reuses ``ArchiveStorage.create_unit_dir`` for folder naming and
    ``mail_exporter.extract_body_and_attachments`` for
    ``message_body.txt``/``message_body.html``/attachment writing - see the
    module docstring for why folder *placement* dates are pinned rather
    than derived by parsing each message's Date header.

    Calling this twice with the same ``spec`` (same ``seed`` and
    ``groups``) into two different roots produces byte-identical trees.
    """
    root = Path(root)
    storage = ArchiveStorage(root)

    for message in build_messages(spec):
        msg = message_from_bytes(message.raw)
        subject = EmailTools.decode_header_str(msg.get("Subject"))
        unit_dir = storage.create_unit_dir(
            message.placement_date, subject, message.msg_id_str
        )
        (unit_dir / "email.eml").write_bytes(message.raw)
        extract_body_and_attachments(msg, unit_dir)

    return root


def build_answered_thread(root: Path, seed: int = 1_700_000_000) -> Path:
    """`answered_request` between two people, each unit as an IMAP export writes it (wave 124).

    The pinned group differs from a real thread twice, and the relation fact
    tests failed on both: its two mails share one sender, so the index takes
    the reply for the requester's own follow-up; and `build_mailbox` writes no
    ``unit_metadata.json``, so neither unit has a date and the date check lets
    the earlier kickoff appointment through. Here the request goes from
    `REQUESTER` to `ANSWERER` and the reply back, and each unit gets the
    metadata `write_export_metadata` writes, with its Date and threading.
    """
    from email_to_disk.acquire.imap import write_export_metadata
    from email_to_disk.acquire.mime import extract_threading_headers
    from email.utils import parsedate_to_datetime

    root = Path(root)
    storage = ArchiveStorage(root)
    built = _b_answered_request(seed, requester=REQUESTER, answerer=ANSWERER)
    for uid, (placement_date, raw, _note) in enumerate(built, start=1):
        msg = message_from_bytes(raw)
        subject = EmailTools.decode_header_str(msg.get("Subject"))
        threading = extract_threading_headers(msg)
        unit_dir = storage.create_unit_dir(placement_date, subject, str(1000 + uid))
        (unit_dir / "email.eml").write_bytes(raw)
        body = extract_body_and_attachments(msg, unit_dir)
        write_export_metadata(
            unit_dir,
            uid,
            None,
            "INBOX",
            subject,
            parsedate_to_datetime(msg["Date"]),
            False,
            body,
            threading=threading,
        )
    return root
