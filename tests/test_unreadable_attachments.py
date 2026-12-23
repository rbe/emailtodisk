"""Nothing an email carried disappears without a count (review RC8).

Two ways content went missing without a word:

- **At export.** A part with no filename and no ``Content-Disposition`` was an
  attachment only when marked inline, so a scanner's PDF sent bare, an image in
  ``multipart/related`` or a ``text/calendar`` invite was neither body nor
  attachment. A message holding only such a part then reported its body outcome
  as ``empty``: "nothing was lost, because there was nothing to convert".
- **At conversion.** A ``.heic``, ``.xls``, ``winmail.dat`` or voice message has
  no extractor, and was neither converted nor counted. (``.doc``, ``.ics`` and
  ``.zip`` had none either when this was written; they have since gained one.)

Every message here is written by hand, header by header, because the case is
precisely the headers a mailer left out.
"""

from __future__ import annotations

import email
import mimetypes
from pathlib import Path

from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.archive.body_outcome import BodyOutcome, classify_body
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.convert.driver import run_extraction
from email_to_disk.convert.registry import default_registry

#: The suffix set `convert` and `stats` pass: every format a registered extractor reads.
SUFFIXES = default_registry().suffixes()


def parse(raw: str):
    return email.message_from_bytes(raw.replace("\n", "\r\n").encode("ascii"))


def exported(tmp_path: Path, raw: str):
    target = tmp_path / "msg"
    target.mkdir()
    return target, extract_body_and_attachments(parse(raw), target)


HEAD = "From: a@example.test\nTo: b@example.test\nSubject: Scan\nMIME-Version: 1.0\n"

#: A scanner's mail: a PDF part with a Content-Type and nothing else.
BARE_PDF = (
    HEAD
    + 'Content-Type: multipart/mixed; boundary="b"\n\n'
    + "--b\nContent-Type: text/plain; charset=utf-8\n\nSiehe Anhang.\n"
    + "--b\nContent-Type: application/pdf\nContent-Transfer-Encoding: base64\n\nJVBERi0xLjQK\n"
    + "--b--\n"
)


def test_a_part_with_no_name_and_no_disposition_is_kept(tmp_path):
    """id: ADR-0006"""
    target, result = exported(tmp_path, BARE_PDF)

    assert result.attachments == ["attachment_1.pdf"]
    assert (target / "attachment_1.pdf").read_bytes() == b"%PDF-1.4\n"
    assert (target / "message_body.txt").read_text(encoding="utf-8") == "Siehe Anhang."


def test_a_message_that_is_only_such_a_part_is_not_reported_empty(tmp_path):
    """id: ADR-0006"""
    raw = (
        HEAD
        + "Content-Type: application/pdf\nContent-Transfer-Encoding: base64\n\nJVBERi0xLjQK\n"
    )

    _, result = exported(tmp_path, raw)

    outcome = classify_body(
        body_chars=result.body_chars,
        has_html_body=result.has_html_body,
        body_from_html=result.body_from_html,
        attachment_count=len(result.attachments),
    )
    assert result.attachments == ["attachment_1.pdf"]
    assert outcome is BodyOutcome.ATTACHMENTS_ONLY


def test_an_invite_beside_the_body_is_kept_as_a_file(tmp_path):
    """Outlook's shape: the invite is a third alternative with no disposition.

    id: ADR-0006
    """
    raw = (
        HEAD
        + 'Content-Type: multipart/alternative; boundary="b"\n\n'
        + "--b\nContent-Type: text/plain; charset=utf-8\n\nTermin am Freitag.\n"
        + "--b\nContent-Type: text/html; charset=utf-8\n\n<p>Termin am Freitag.</p>\n"
        + "--b\nContent-Type: text/calendar; method=REQUEST; charset=utf-8\n\n"
        + "BEGIN:VCALENDAR\nEND:VCALENDAR\n"
        + "--b--\n"
    )

    target, result = exported(tmp_path, raw)

    assert result.attachments == ["attachment_1.ics"]
    assert (target / "message_body.txt").read_text(
        encoding="utf-8"
    ) == "Termin am Freitag."


def test_an_image_in_multipart_related_is_kept(tmp_path):
    """id: ADR-0006"""
    raw = (
        HEAD
        + 'Content-Type: multipart/related; boundary="b"\n\n'
        + '--b\nContent-Type: text/html; charset=utf-8\n\n<p>Foto: <img src="cid:foto1"></p>\n'
        + "--b\nContent-Type: image/png\nContent-ID: <foto1>\nContent-Transfer-Encoding: base64\n\n"
        + "iVBORw0KGgo=\n"
        + "--b--\n"
    )

    _, result = exported(tmp_path, raw)

    assert result.attachments == ["attachment_1.png"]


def test_a_forwarded_message_is_still_read_into_the_body_and_not_written_twice(
    tmp_path,
):
    """id: ADR-0006"""
    raw = (
        HEAD
        + 'Content-Type: multipart/mixed; boundary="b"\n\n'
        + "--b\nContent-Type: text/plain; charset=utf-8\n\nZur Info.\n"
        + "--b\nContent-Type: message/rfc822\n\n"
        + "From: c@example.test\nSubject: Alt\nContent-Type: text/plain; charset=utf-8\n\n"
        + "Die alte Nachricht.\n"
        + "--b--\n"
    )

    target, result = exported(tmp_path, raw)

    assert result.attachments == []
    assert "Die alte Nachricht." in (target / "message_body.txt").read_text(
        encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Conversion counts what it cannot read
# ---------------------------------------------------------------------------

UNREADABLE = (
    "Tabelle.xls",
    "IMG_0001.heic",
    "Videonachricht.wmv",
    "archiv.7z",
    "winmail.dat",
)


def unit_with_formats(root: Path) -> Path:
    folder = root / "2024-01-15" / "2024-01-15_0930_Scan_1001"
    folder.mkdir(parents=True)
    (folder / "message_body.txt").write_text("Anbei.", encoding="utf-8")
    (folder / "notiz.txt").write_text("lesbar", encoding="utf-8")
    for name in UNREADABLE:
        (folder / name).write_bytes(b"\x00\x01")
    return folder


def test_convert_counts_every_attachment_no_extractor_reads(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    unit_with_formats(tmp_path)

    history = run_extraction(settings_for(tmp_path))

    assert sorted(Path(name).name for name in history.unreadable) == sorted(UNREADABLE)
    assert history.total_found == 1 and history.converted == 1
    assert (
        " No Extractor For Format  : 5 (.7z 1, .dat 1, .heic 1, .wmv 1, .xls 1)"
        in capsys.readouterr().out
    )


def test_and_lists_them_when_asked(tmp_path, settings_for, capsys):
    """id: ADR-0006"""
    unit_with_formats(tmp_path)

    run_extraction(settings_for(tmp_path, verbose=True))

    out = capsys.readouterr().out
    assert "ATTACHMENTS NO EXTRACTOR READS (kept, not converted):" in out
    assert "winmail.dat" in out


def test_only_narrows_what_is_converted_not_what_is_unreadable(tmp_path, settings_for):
    """``--only pdf`` does not make a text file unreadable: an extractor for it
    exists, this run just was not asked to use it.

    id: ADR-0006
    """
    unit_with_formats(tmp_path)

    history = run_extraction(settings_for(tmp_path), only=["pdf"])

    assert sorted(Path(name).name for name in history.unreadable) == sorted(UNREADABLE)


def test_stats_reads_the_same_count_from_the_archive(tmp_path):
    """id: ADR-0006"""
    unit_with_formats(tmp_path)

    history = ArchiveStorage(tmp_path).load_history(SUFFIXES)

    assert sorted(Path(name).name for name in history.unreadable) == sorted(UNREADABLE)
    assert history.unreadable_by_suffix() == {
        ".7z": 1,
        ".dat": 1,
        ".heic": 1,
        ".wmv": 1,
        ".xls": 1,
    }


def test_a_signature_an_icon_and_a_sticker_are_counted_as_not_documents_not_as_gaps(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    folder = unit_with_formats(tmp_path)
    (folder / "smime.p7s").write_bytes(b"\x30\x82")
    (folder / "Logo.ICO").write_bytes(b"\x00\x00\x01\x00")
    (folder / "AnimatedSticker.tgs").write_bytes(b"\x1f\x8b")
    # An opaque-signed or encrypted S/MIME message is its content, not a signature.
    (folder / "smime.p7m").write_bytes(b"\x30\x82")

    history = run_extraction(settings_for(tmp_path))

    assert sorted(Path(n).name for n in history.unreadable) == sorted(
        [*UNREADABLE, "smime.p7m"]
    )
    assert sorted(Path(n).name for n in history.not_documents) == [
        "AnimatedSticker.tgs",
        "Logo.ICO",
        "smime.p7s",
    ]
    out = capsys.readouterr().out
    assert (
        " No Extractor For Format  : 6 (.7z 1, .dat 1, .heic 1, .p7m 1, .wmv 1, .xls 1)"
        in out
    )
    assert " Not A Document           : 3 (.ico 1, .p7s 1, .tgs 1)" in out


def test_stats_reads_the_same_split_from_the_archive(tmp_path):
    """id: ADR-0006"""
    folder = unit_with_formats(tmp_path)
    (folder / "smime.p7s").write_bytes(b"\x30\x82")

    history = ArchiveStorage(tmp_path).load_history(SUFFIXES)

    assert history.not_documents_by_suffix() == {".p7s": 1}
    assert ".p7s" not in history.unreadable_by_suffix()


def test_a_suffix_with_a_registered_reader_is_that_readers_not_a_non_document(tmp_path):
    """id: ADR-0006"""
    folder = unit_with_formats(tmp_path)
    (folder / "Logo.ico").write_bytes(b"\x00\x00\x01\x00")
    storage = ArchiveStorage(tmp_path)

    assert [p.name for p in storage.find_non_documents({".txt", ".ico"})] == []
    assert "Logo.ico" in [
        p.name for p in storage.find_convertible_attachments({".txt", ".ico"})
    ]


def test_pipeline_output_is_not_counted_as_unreadable(tmp_path):
    """id: ADR-0006"""
    folder = unit_with_formats(tmp_path)
    (folder / "analysis.json").write_text("{}", encoding="utf-8")
    (folder / "email.eml").write_text("x", encoding="utf-8")
    (folder / ".sidecars.json").write_text("{}", encoding="utf-8")

    unreadable = ArchiveStorage(tmp_path).find_unreadable_attachments(SUFFIXES)

    assert sorted(p.name for p in unreadable) == sorted(UNREADABLE)


def test_an_invite_is_named_ics_on_a_machine_without_a_mime_table(
    tmp_path, monkeypatch
):
    """The name of a part with no file name does not depend on /etc/mime.types.

    id: ADR-0005
    """
    monkeypatch.setattr(mimetypes, "guess_extension", lambda *_a, **_k: None)
    raw = (
        HEAD
        + 'Content-Type: multipart/mixed; boundary="b"\n\n'
        + "--b\nContent-Type: text/plain; charset=utf-8\n\nTermin am Freitag.\n"
        + "--b\nContent-Type: text/calendar; method=REQUEST; charset=utf-8\n\n"
        + "BEGIN:VCALENDAR\nEND:VCALENDAR\n"
        + "--b\nContent-Type: application/vnd.openxmlformats-officedocument"
        + ".wordprocessingml.document\nContent-Transfer-Encoding: base64\n\nUEsDBA==\n"
        + "--b\nContent-Type: application/x-unknown-to-everyone\n\nxyz\n"
        + "--b--\n"
    )

    _, result = exported(tmp_path, raw)

    assert result.attachments == [
        "attachment_1.ics",
        "attachment_2.docx",
        "attachment_3.bin",
    ]
