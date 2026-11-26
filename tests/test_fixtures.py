"""Prove the synthetic fixtures actually exercise what they claim to.

Known source bugs exposed here (source files are owned by other
concurrently-working agents - not fixed in this file, see the task
constraints):

- Zero-byte attachments are silently dropped by
  ``mail_exporter.write_attachment`` (``if not payload: return None``
  treats ``b""`` as "no payload") instead of writing an empty file -
  marked ``xfail(strict=True)`` below asserting the *correct* behaviour;
  flip to a plain assertion once fixed.

Everything else below documents current, already-correct behaviour. Two
bugs described in the original task brief were fixed by other concurrently
working agents while this test suite was being written, and the tests
below were updated to match:

- HTML-only messages used to produce no ``message_body.txt`` at all;
  ``mail_exporter`` now has an ``html_to_text()`` fallback.
- ``report.pdf``/``report.docx`` used to collide onto a single
  ``report.md`` sidecar via ``ArchiveStorage.get_md_path_for_pdf``
  (``with_suffix('.md')``); ``get_md_path_for_pdf`` is now a deprecated
  alias for ``sidecar_path_for``, which *appends* ``.md`` instead of
  replacing the extension, so ``report.pdf.md``/``report.docx.md`` no
  longer collide. The old, colliding behaviour survives on purpose as
  ``ArchiveStorage.legacy_sidecar_path_for``, used only to recognise
  sidecars an older version of the pipeline already wrote - tested below
  too, so a future refactor cannot silently reintroduce the collision.
"""

from __future__ import annotations

import email
from pathlib import Path

import pytest
from pdfminer.high_level import extract_text as pdfminer_extract_text

from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.archive.storage import ArchiveStorage

from tests.fixtures import (
    LARGE_DOC_CHUNK_THRESHOLD_CHARS,
    Attachment,
    MailboxSpec,
    build_eml,
    build_mailbox,
    build_messages,
    make_corrupt_pdf,
    make_large_text_pdf,
    make_scanned_pdf,
    make_text_pdf,
    make_zero_byte_file,
)


def _extract_into(raw: bytes, target: Path):
    msg = email.message_from_bytes(raw)
    target.mkdir(parents=True, exist_ok=True)
    return msg, extract_body_and_attachments(msg, target)


# --------------------------------------------------------------------------
# report.pdf / report.docx: no longer collide under get_md_path_for_pdf,
# but the legacy (pre-fix) lookup still deliberately reproduces the
# collision - existing_sidecar_for() relies on that to recognise sidecars
# an older pipeline run already wrote.
# --------------------------------------------------------------------------


def test_report_pdf_and_report_docx_no_longer_collide_under_get_md_path_for_pdf(
    tmp_path,
):
    """id: ADR-0002"""
    pdf_path = tmp_path / "report.pdf"
    docx_path = tmp_path / "report.docx"

    md_from_pdf = ArchiveStorage.get_md_path_for_pdf(pdf_path)
    md_from_docx = ArchiveStorage.get_md_path_for_pdf(docx_path)

    assert md_from_pdf != md_from_docx
    assert md_from_pdf == tmp_path / "report.pdf.md"
    assert md_from_docx == tmp_path / "report.docx.md"


def test_legacy_sidecar_path_for_still_collides_report_pdf_and_docx(tmp_path):
    """The pre-fix with_suffix('.md') behaviour is kept on purpose, under a
    new name, purely so an already-converted mailbox from an older version
    of the pipeline is still recognised - it must keep colliding.

    id: ADR-0002
    """
    legacy_pdf = ArchiveStorage.legacy_sidecar_path_for(tmp_path / "report.pdf")
    legacy_docx = ArchiveStorage.legacy_sidecar_path_for(tmp_path / "report.docx")

    assert legacy_pdf == legacy_docx == tmp_path / "report.md"


def test_docx_pdf_name_collision_fixture_message_has_distinct_sidecars(tmp_path):
    """Both raw attachments land on disk fine (their sanitized names differ),
    and - now that get_md_path_for_pdf no longer collapses the extension -
    so do their Markdown sidecar paths.

    id: ADR-0002
    """
    messages = build_messages(
        MailboxSpec(groups=frozenset({"docx_pdf_name_collision"}))
    )
    assert len(messages) == 1

    _, result = _extract_into(messages[0].raw, tmp_path / "msg")

    assert sorted(result.attachments) == ["report.docx", "report.pdf"]
    md_from_pdf = ArchiveStorage.get_md_path_for_pdf(tmp_path / "msg" / "report.pdf")
    md_from_docx = ArchiveStorage.get_md_path_for_pdf(tmp_path / "msg" / "report.docx")
    assert md_from_pdf != md_from_docx


# --------------------------------------------------------------------------
# scanned vs. genuine text-layer PDF
# --------------------------------------------------------------------------


def test_text_pdf_has_extractable_text_scanned_pdf_does_not(tmp_path):
    """id: ADR-0002"""
    text_pdf = tmp_path / "text.pdf"
    text_pdf.write_bytes(
        make_text_pdf("Hello from a genuine PDF text layer.\nMARKER-0001")
    )
    scanned_pdf = tmp_path / "scan.pdf"
    scanned_pdf.write_bytes(make_scanned_pdf("Gescanntes Dokument\nMARKER-SCAN-0001"))

    text_layer = pdfminer_extract_text(str(text_pdf))
    scanned_layer = pdfminer_extract_text(str(scanned_pdf))

    assert "MARKER-0001" in text_layer
    assert scanned_layer.strip() == ""


def test_fixture_text_and_scanned_pdf_message_has_both_kinds(tmp_path):
    """id: ADR-0002"""
    messages = build_messages(MailboxSpec(groups=frozenset({"text_and_scanned_pdf"})))
    assert len(messages) == 1

    _, result = _extract_into(messages[0].raw, tmp_path / "msg")

    assert set(result.attachments) == {"Textlayer.pdf", "Scan.pdf"}
    text_layer = pdfminer_extract_text(str(tmp_path / "msg" / "Textlayer.pdf"))
    scanned_layer = pdfminer_extract_text(str(tmp_path / "msg" / "Scan.pdf"))
    assert "MARKER-0001" in text_layer
    assert scanned_layer.strip() == ""


# --------------------------------------------------------------------------
# Large document exceeds the chunk threshold
# --------------------------------------------------------------------------


def test_large_document_exceeds_threshold_and_keeps_markers(tmp_path):
    """id: ADR-0002"""
    pdf_path = tmp_path / "large.pdf"
    pdf_path.write_bytes(make_large_text_pdf(seed=4242, num_markers=160))

    text = pdfminer_extract_text(str(pdf_path))

    assert len(text) > LARGE_DOC_CHUNK_THRESHOLD_CHARS
    assert "MARKER-0001" in text
    assert "MARKER-0080" in text  # a middle marker
    assert "MARKER-0160" in text  # the final marker


# --------------------------------------------------------------------------
# HTML-only message body handling
# --------------------------------------------------------------------------


def test_html_only_message_produces_body_via_html_to_text_fallback(tmp_path):
    """NOTE: at the time this task was written the exporter had no
    text/plain fallback and HTML-only messages produced no message_body.txt
    at all. That has since been fixed (concurrently, by another agent) with
    an html_to_text() fallback - this test asserts the current, working
    behaviour: message_body.txt is synthesised from the HTML, and the
    original markup is kept alongside in message_body.html.

    id: ADR-0002
    """
    raw = build_eml(
        subject="HTML Only",
        body_text=None,
        body_html="<html><body><p>Hallo <b>Welt</b></p></body></html>",
    )
    _, result = _extract_into(raw, tmp_path / "msg")

    assert (tmp_path / "msg" / "message_body.txt").read_text(
        encoding="utf-8"
    ) == "Hallo Welt"
    assert (tmp_path / "msg" / "message_body.html").exists()
    assert result.body_from_html is True
    assert result.has_html_body is True


def test_fixture_html_only_message_has_no_text_plain_part():
    """id: ADR-0002"""
    messages = build_messages(MailboxSpec(groups=frozenset({"html_only"})))
    assert len(messages) == 1
    msg = email.message_from_bytes(messages[0].raw)

    plain_parts = [p for p in msg.walk() if p.get_content_type() == "text/plain"]
    html_parts = [p for p in msg.walk() if p.get_content_type() == "text/html"]
    assert plain_parts == []
    assert len(html_parts) == 1


# --------------------------------------------------------------------------
# Determinism
# --------------------------------------------------------------------------


def test_build_mailbox_is_byte_identical_across_runs(tmp_path):
    """id: ADR-0002"""
    spec = MailboxSpec()
    root_a = build_mailbox(tmp_path / "a", spec)
    root_b = build_mailbox(tmp_path / "b", spec)

    files_a = {p.relative_to(root_a): p for p in root_a.rglob("*") if p.is_file()}
    files_b = {p.relative_to(root_b): p for p in root_b.rglob("*") if p.is_file()}

    assert set(files_a) == set(files_b)
    for rel, path_a in files_a.items():
        assert path_a.read_bytes() == files_b[rel].read_bytes(), (
            f"byte mismatch in {rel}"
        )


def test_build_messages_raw_bytes_are_deterministic():
    """id: ADR-0002"""
    spec = MailboxSpec()
    raws_a = [m.raw for m in build_messages(spec)]
    raws_b = [m.raw for m in build_messages(spec)]
    assert raws_a == raws_b


# --------------------------------------------------------------------------
# RFC 2047 encoded-word subjects round-trip to the expected umlaut text
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "header",
    [
        "=?UTF-8?Q?Terminbest=C3=A4tigung?=",
        "=?UTF-8?B?VGVybWluYmVzdMOkdGlndW5n?=",
    ],
    ids=["quoted-printable", "base64"],
)
def test_encoded_word_subject_decodes_to_umlaut(header):
    """id: ADR-0002"""
    assert EmailTools.decode_header_str(header) == "Terminbestätigung"


def test_fixture_encoded_subject_messages_decode_to_umlaut():
    """id: ADR-0002"""
    messages = build_messages(
        MailboxSpec(groups=frozenset({"encoded_subject_qp", "encoded_subject_b64"}))
    )
    assert len(messages) == 2
    for m in messages:
        msg = email.message_from_bytes(m.raw)
        assert EmailTools.decode_header_str(msg.get("Subject")) == "Terminbestätigung"


# --------------------------------------------------------------------------
# Non-UTF-8 body charsets decode correctly through the exporter
# --------------------------------------------------------------------------


def test_iso_8859_1_body_decodes_through_exporter(tmp_path):
    """id: ADR-0002"""
    body = "Gruesse aus Muenchen: ä ö ü ß Ä Ö Ü"
    raw = build_eml(subject="ISO Test", body_text=body, body_charset="iso-8859-1")

    _extract_into(raw, tmp_path / "msg")

    assert (tmp_path / "msg" / "message_body.txt").read_text(encoding="utf-8") == body


def test_windows_1252_body_decodes_through_exporter(tmp_path):
    """id: ADR-0002"""
    body = "Preise in Euro: 10€ - Anfuehrungszeichen: “Quote”"
    raw = build_eml(subject="CP1252 Test", body_text=body, body_charset="windows-1252")

    _extract_into(raw, tmp_path / "msg")

    assert (tmp_path / "msg" / "message_body.txt").read_text(encoding="utf-8") == body


# --------------------------------------------------------------------------
# Attachment name collisions at write time are resolved via
# EmailTools.unique_path - both attachments survive under distinct names.
# --------------------------------------------------------------------------


def test_colliding_sanitized_attachment_names_are_both_preserved(tmp_path):
    """id: ADR-0002"""
    raw = build_eml(
        subject="Collide",
        body_text="...",
        attachments=[
            Attachment("Report:v1.txt", b"version A", "text/plain"),
            Attachment("Report?v1.txt", b"version B", "text/plain"),
        ],
    )
    _, result = _extract_into(raw, tmp_path / "msg")

    assert len(result.attachments) == 2
    contents = {(tmp_path / "msg" / name).read_bytes() for name in result.attachments}
    assert contents == {b"version A", b"version B"}


def test_corrupt_pdf_attachment_is_written_byte_for_byte(tmp_path):
    """id: ADR-0002"""
    raw = build_eml(
        subject="Corrupt",
        body_text="...",
        attachments=[Attachment("bad.pdf", make_corrupt_pdf(), "application/pdf")],
    )
    _extract_into(raw, tmp_path / "msg")

    assert (tmp_path / "msg" / "bad.pdf").read_bytes() == make_corrupt_pdf()


# --------------------------------------------------------------------------
# Known bug: zero-byte attachments are silently dropped, not written empty.
# --------------------------------------------------------------------------


def test_zero_byte_attachment_is_preserved_not_silently_dropped(tmp_path):
    """id: ADR-0002"""
    raw = build_eml(
        subject="Zero byte",
        body_text="One attachment is intentionally empty.",
        attachments=[
            Attachment("leer.bin", make_zero_byte_file(), "application/octet-stream")
        ],
    )
    _, result = _extract_into(raw, tmp_path / "msg")

    assert "leer.bin" in result.attachments
    assert (tmp_path / "msg" / "leer.bin").exists()


# --------------------------------------------------------------------------
# The synthetic mailbox tree itself
# --------------------------------------------------------------------------


def test_build_mailbox_thread_spans_two_months_of_day_folders(tmp_path):
    """The thread is placed across a month boundary on purpose. Since feature
    14b the shard is a day, so the boundary shows up as day folders in two
    different months rather than as two month folders.

    id: ADR-0002
    """
    root = build_mailbox(tmp_path / "mbox", MailboxSpec(groups=frozenset({"thread"})))
    day_folders = sorted(p.name for p in root.iterdir() if p.is_dir())

    assert day_folders == ["2024-01-29", "2024-01-30", "2024-02-02", "2024-02-05"]
    assert sorted({name[:7] for name in day_folders}) == ["2024-01", "2024-02"]


def test_synthetic_mailbox_and_settings_for_fixtures_are_hermetic(
    synthetic_mailbox, settings_for
):
    """id: ADR-0002"""
    assert synthetic_mailbox.is_dir()
    assert any(synthetic_mailbox.rglob("email.eml"))

    settings = settings_for(synthetic_mailbox)

    assert settings.output_dir == synthetic_mailbox
    # The real project-root config.json has a non-empty IMAP_SERVER - this
    # fixture must never see it.
    assert settings.imap.server == ""
    assert settings.imap.username == ""
