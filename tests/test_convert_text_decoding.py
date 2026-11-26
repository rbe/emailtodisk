"""How a text attachment's bytes become text (audit RC17, conversion part).

The decoder used to try UTF-8 and then read anything else as latin-1. That
never raised, and that was the trouble: cp1252's `€` and `„“` came out as C1
control characters, and a UTF-16 `.txt` came out with a NUL between every two
letters - text that looks converted and is not. Now a byte-order mark is
honoured, BOM-less UTF-16 is recognised by its NULs, a byte that is not UTF-8
is read as Windows-1252 - only that byte, so the UTF-8 around it stays - and
anything but plain UTF-8 says so on the progress line. The decoder is
``archive.text_decoding``'s, shared with the chat importer.
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from email_to_disk.convert.base import decode_text
from email_to_disk.convert.plain import PlainTextConverter
from email_to_disk.convert.sidecar import convert_file
from email_to_disk.settings import PipelineSettings

LETTER = "Die „Kaution“ von 1.500 € – fällig am 30.06.\nGrüße\n"
C1_CONTROLS = {chr(c) for c in range(0x80, 0xA0)}


def make_settings(tmp_path: Path) -> PipelineSettings:
    return PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": tmp_path}
    )


@pytest.mark.parametrize(
    "data, note",
    [
        (LETTER.encode("utf-8"), ""),
        (LETTER.encode("utf-8-sig"), "utf-8 (BOM)"),
        (LETTER.encode("utf-16"), "utf-16-le (BOM)"),
        (b"\xfe\xff" + LETTER.encode("utf-16-be"), "utf-16-be (BOM)"),
        (LETTER.encode("utf-32"), "utf-32-le (BOM)"),
        (b"\x00\x00\xfe\xff" + LETTER.encode("utf-32-be"), "utf-32-be (BOM)"),
        (LETTER.encode("utf-16-le"), "utf-16-le (NUL pattern)"),
        (LETTER.encode("utf-16-be"), "utf-16-be (NUL pattern)"),
        (LETTER.encode("cp1252"), "cp1252 (fallback)"),
    ],
    ids=[
        "utf-8",
        "utf-8-bom",
        "utf-16-le-bom",
        "utf-16-be-bom",
        "utf-32-le-bom",
        "utf-32-be-bom",
        "utf-16-le-bare",
        "utf-16-be-bare",
        "cp1252",
    ],
)
def test_every_encoding_reads_the_same_letter_and_says_how(data, note):
    """id: ADR-0006"""
    decoded = decode_text(data)

    assert decoded.text == LETTER
    assert decoded.note == note


def test_cp1252_quotes_and_the_euro_sign_are_not_control_characters():
    """id: ADR-0006"""
    text = decode_text("„Kaution“ 1.500 € – ‚ok‘ … ™".encode("cp1252")).text

    assert text == "„Kaution“ 1.500 € – ‚ok‘ … ™"
    assert not C1_CONTROLS & set(text)


def test_a_byte_cp1252_leaves_undefined_costs_only_itself():
    # 0x81 is undefined in Windows-1252. Every other high byte is still read
    # as cp1252, and 0x81 is written visibly: latin-1 would make it the C1
    # control U+0081, which no viewer shows.
    """id: ADR-0006"""
    decoded = decode_text("„Kaution“ 1.500 €".encode("cp1252") + b" \x81")

    assert decoded.text == "„Kaution“ 1.500 € \\x81"
    assert decoded.note == "cp1252, undefined bytes as \\xNN (fallback)"
    assert not C1_CONTROLS & set(decoded.text)


def test_one_stray_byte_costs_only_itself_and_the_utf8_around_it_stays():
    # The whole-file cp1252 reading this replaced made every umlaut of a
    # UTF-8 file mojibake ("GrÃ¼ÃŸe") because of one byte that was not UTF-8.
    """id: ADR-0006"""
    data = LETTER.encode("utf-8") * 3 + b"kostet 5 \x80\n"

    decoded = decode_text(data)

    assert decoded.text == LETTER * 3 + "kostet 5 €\n"
    assert decoded.note == "utf-8 with cp1252 bytes (fallback)"
    assert (decoded.replaced, decoded.first_line) == (1, 7)


def test_a_cp1252_file_counts_every_byte_it_read_as_cp1252():
    """id: ADR-0006"""
    decoded = decode_text(LETTER.encode("cp1252"))

    assert decoded.encoding == "cp1252"
    assert (decoded.replaced, decoded.first_line) == (
        sum(ord(ch) > 0x7F for ch in LETTER),
        1,
    )


def test_latin1_text_reads_unchanged_through_the_cp1252_fallback():
    # Every printable latin-1 character is the same byte in Windows-1252.
    """id: ADR-0006"""
    decoded = decode_text("Beschlüsse, Prüfung, Maßnahme, ½ ©".encode("latin-1"))

    assert decoded.text == "Beschlüsse, Prüfung, Maßnahme, ½ ©"


def test_a_damaged_file_that_declares_its_encoding_keeps_it_and_says_so():
    """id: ADR-0006"""
    decoded = decode_text(b"\xef\xbb\xbfGr\xc3\xbc\xc3e")

    assert decoded.text == "Grü�e"
    assert decoded.note == "utf-8 (BOM), with replacements"


def test_nul_bytes_that_do_not_read_as_text_are_not_taken_for_utf16():
    # The NUL pattern matches, but the result would be control characters.
    """id: ADR-0006"""
    data = b"\x01\x00\x02\x00\x03\x00\x04\x00" * 8

    decoded = decode_text(data)

    assert decoded.encoding != "utf-16-le"


@pytest.mark.parametrize("seed", range(20))
def test_random_bytes_never_raise(seed):
    """id: ADR-0006"""
    rng = random.Random(seed)
    data = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 600)))

    assert isinstance(decode_text(data).text, str)


def test_empty_bytes_are_empty_text():
    """id: ADR-0006"""
    assert decode_text(b"").text == ""


def test_a_cp1252_text_file_converts_faithfully_and_names_its_encoding(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "Brief.txt"
    path.write_bytes(LETTER.encode("cp1252"))

    result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert result.text == LETTER
    assert result.detail == "Direct, read as cp1252 (fallback)"


def test_a_utf16_text_file_is_not_read_as_nul_interleaved_text(tmp_path):
    """id: ADR-0006"""
    bare = tmp_path / "ohne.txt"
    bare.write_bytes(LETTER.encode("utf-16-le"))
    marked = tmp_path / "mit.txt"
    marked.write_bytes(LETTER.encode("utf-16"))

    for path in (bare, marked):
        result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))
        assert result.text == LETTER
        assert "\x00" not in result.text


def test_a_utf8_text_file_says_nothing_extra(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "notes.txt"
    path.write_bytes(LETTER.encode("utf-8"))

    result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))

    assert result.text == LETTER
    assert result.detail == ""


def test_an_html_attachment_in_utf16_is_decoded_before_it_is_parsed(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "Seite.html"
    path.write_bytes(
        "<html><body><p>Kaution: 1.500 €</p></body></html>".encode("utf-16")
    )

    result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))

    assert "Kaution: 1.500 €" in result.text
    assert result.detail == "Direct, read as utf-16-le (BOM)"


def test_the_progress_line_shows_a_fallback(tmp_path, capsys):
    """id: ADR-0006"""
    path = tmp_path / "Brief.txt"
    path.write_bytes(LETTER.encode("cp1252"))

    status, sidecar, _ = convert_file(path, make_settings(tmp_path))

    assert status == "converted"
    assert sidecar.read_text(encoding="utf-8") == LETTER
    assert "Converted (Direct, read as cp1252 (fallback))" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The same defect elsewhere in convert/: calendar lines and PDF text strings
# ---------------------------------------------------------------------------

CP1252_CALENDAR = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:1@example.test\r\n"
    "SUMMARY:„Übergabe“ – 1.500 €\r\nLOCATION:Köln\r\nDTSTART;VALUE=DATE:20180607\r\n"
    "END:VEVENT\r\nEND:VCALENDAR\r\n"
)


def test_a_calendar_line_in_cp1252_keeps_its_quotes_and_euro_sign(tmp_path):
    """id: ADR-0006"""
    from email_to_disk.convert.ics import CalendarConverter

    path = tmp_path / "Termin.ics"
    path.write_bytes(CP1252_CALENDAR.encode("cp1252"))

    text = CalendarConverter().to_markdown(path, make_settings(tmp_path)).text

    assert "## „Übergabe“ – 1.500 €" in text.split("\n")
    assert not C1_CONTROLS & set(text)


def test_pdf_doc_encoding_reads_its_typographic_block_not_control_characters():
    """id: ADR-0006"""
    from email_to_disk.convert.pdf import _decode_pdf_text

    # „ “ ” – — € • ™ Š œ in PDFDocEncoding (ISO 32000-1, table D.2).
    raw = b"\x8cBitte\x8d \x8eja\x8e \x85 \x84 \xa0 \x80 \x92 \x97 \x9c caf\xe9"

    assert _decode_pdf_text(raw) == "„Bitte“ ”ja” – — € • ™ Š œ café"


def test_pdf_doc_encoding_matches_pdfminers_table_wherever_the_spec_defines_a_byte():
    # An independent copy of table D.2. They differ only where the spec
    # defines nothing (0x7F, 0x9F, 0xAD: pdfminer gives U+0000, this keeps the
    # byte as latin-1 reads it) and at the control code 0x16.
    """id: ADR-0006"""
    from pdfminer.utils import PDFDocEncoding

    from email_to_disk.convert.pdf import _decode_pdf_text

    differ = {
        byte
        for byte in range(256)
        if _decode_pdf_text(bytes([byte])) != PDFDocEncoding[byte]
    }

    assert differ == {0x16, 0x7F, 0x9F, 0xAD}


def test_a_pdf_2_text_string_in_utf8_drops_its_byte_order_mark():
    """id: ADR-0006"""
    from email_to_disk.convert.pdf import _decode_pdf_text

    assert _decode_pdf_text(b"\xef\xbb\xbf" + "Grüße €".encode("utf-8")) == "Grüße €"
