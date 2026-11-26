""".doc attachments: Word 97-2003 read with the stdlib, and what else travels under the name.

The real letter in `tests/fixtures/files/` was written by LibreOffice, so the
reader is checked against a producer that is not this code: its table, notes,
link, comment and header are pinned as exact text. Everything a writer will
not produce on demand - 8-bit pieces, pieces stored out of order, the password
flag, Word 6.0/95, damage - is assembled by `tests/fixtures/word97.py`.
"""

from __future__ import annotations

import email.policy
import random
import struct
from email.message import EmailMessage
from pathlib import Path

from email_to_disk.convert.base import STATUS_EXTRACTED, STATUS_FAILED
from email_to_disk.convert.doc import DocConverter
from email_to_disk.convert.driver import run_extraction
from email_to_disk.convert.registry import build_default_registry
from tests.fixtures.documents import make_docx
from tests.fixtures.word97 import SECTOR, compound_file, word6, word97

FILES = Path(__file__).parent / "fixtures" / "files"

LETTER = "\n".join(
    [
        "Kündigung des Mietvertrags",
        "",
        "Sehr geehrte Frau Müller,",
        "",
        "hiermit kündigen wir zum 30.06.2018 – fristgerecht[^1]. Die „Kaution“ von 1.500 €"
        " wird verrechnet.",
        "",
        "Erste Zeile",
        "Zweite Zeile\tmit Tab",
        "",
        "| Posten | Betrag | Notiz |",
        "|---|---|---|",
        "| Miete |  | offen seit Mai |",
        "| Kaution | 1.500 € |  |",
        "",
        "Siehe [die Hinweise](https://example.org/mietrecht).[^c1]",
        "",
        "Mit freundlichen Grüßen[^e1]",
        "",
        "## Footnotes",
        "",
        "[^1]: Gemäß § 573c BGB.",
        "",
        "## Endnotes",
        "",
        "[^e1]: Endnote: Kopie an die Hausverwaltung.",
        "",
        "## Comments",
        "",
        "[^c1]: Bitte prüfen.",
        "",
        "## Headers and footers",
        "",
        "Briefkopf Muster GmbH · Hauptstraße 1",
        "",
        "Seite 1",
    ]
)


def write(tmp_path: Path, data: bytes, name: str = "Brief.doc") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def convert(path: Path):
    return DocConverter().to_markdown(path, None)


def text_of(path: Path) -> str:
    result = convert(path)
    assert result.status == STATUS_EXTRACTED, result.error_message
    assert result.extractor == "doc"
    return result.text


def refusal(path: Path) -> str:
    result = convert(path)
    assert result.status == STATUS_FAILED
    assert result.text == ""
    return result.error_message


# ---------------------------------------------------------------------------
# A real Word 97 file
# ---------------------------------------------------------------------------


def test_a_real_word97_letter_reads_as_its_text():
    # The empty cell stays a cell: in the text a row end and an empty cell are
    # both 0x07, and only the paragraph properties tell them apart.
    """id: ADR-0006"""
    assert text_of(FILES / "letter.doc") == LETTER


def test_the_same_letter_as_rtf_reads_the_same(tmp_path):
    # RTF names the comment's author, which the Word file keeps elsewhere.
    """id: ADR-0006"""
    expected = LETTER.replace("[^c1]: Bitte prüfen.", "[^c1]: A. Prüfer: Bitte prüfen.")
    rtf = write(tmp_path, (FILES / "letter.rtf").read_bytes())

    assert text_of(rtf) == expected


# ---------------------------------------------------------------------------
# The piece table
# ---------------------------------------------------------------------------


def test_compressed_text_is_windows_1252(tmp_path):
    """id: ADR-0006"""
    doc = write(tmp_path, word97([("„Kaution“ – 1.500 € für Müller", True)]))

    assert text_of(doc) == "„Kaution“ – 1.500 € für Müller"


def test_pieces_read_in_text_order_whatever_order_they_are_stored_in(tmp_path):
    """id: ADR-0006"""
    doc = write(
        tmp_path,
        word97(
            [("Erstens ", True), ("zweitens Привет ", False), ("drittens.", True)],
            stored_order=[2, 0, 1],
        ),
    )

    assert text_of(doc) == "Erstens zweitens Привет drittens."


def test_a_character_beyond_the_basic_plane_survives(tmp_path):
    """id: ADR-0006"""
    doc = write(tmp_path, word97([("Daumen 👍 hoch", False)]))

    assert text_of(doc) == "Daumen 👍 hoch"


def test_paragraph_marks_become_blocks_and_specials_their_meaning(tmp_path):
    """id: ADR-0006"""
    doc = write(
        tmp_path,
        word97(
            [
                (
                    "Eins\rZwei\x0cDrei\rZeile\x0bneu\x1eGeschütz\x1fter\xa0Raum\x01\x08",
                    True,
                )
            ]
        ),
    )

    assert text_of(doc) == "Eins\n\nZwei\n\nDrei\n\nZeile\nneu-Geschützter Raum"


def test_a_field_shows_its_result_not_its_instruction(tmp_path):
    """id: ADR-0006"""
    doc = write(
        tmp_path,
        word97(
            [
                (
                    'Stand: \x13 DATE \\@ "dd.MM.yyyy" \x1405.10.2018\x15 \x13 SEQ Abb \x15fertig',
                    True,
                )
            ]
        ),
    )

    assert text_of(doc) == "Stand: 05.10.2018 fertig"


def test_a_link_keeps_its_address_and_a_bookmark_link_does_not(tmp_path):
    """id: ADR-0006"""
    doc = write(
        tmp_path,
        word97(
            [
                (
                    '\x13 HYPERLINK "https://example.org/a" \x14Seite A\x15 und'
                    ' \x13 HYPERLINK \\l "Anker" \x14Abschnitt\x15',
                    True,
                )
            ]
        ),
    )

    assert text_of(doc) == "[Seite A](https://example.org/a) und Abschnitt"


def test_a_nested_field_shows_only_the_outer_result(tmp_path):
    """id: ADR-0006"""
    doc = write(
        tmp_path,
        word97(
            [
                (
                    'Antwort: \x13 IF \x13 MERGEFIELD x \x14wert\x15 = 1 "ja" "nein" \x14ja\x15.',
                    True,
                )
            ]
        ),
    )

    assert text_of(doc) == "Antwort: ja."


def test_cells_without_paragraph_properties_stay_together(tmp_path):
    # Without the property pages a row end cannot be told from an empty cell,
    # so the cells are kept on one line rather than split into wrong rows.
    """id: ADR-0006"""
    doc = write(tmp_path, word97([("Kopf\rA\x07B\x07\x07C\x07D\x07\x07Ende", True)]))

    assert text_of(doc) == "Kopf\n\nA | B |  | C | D |\n\nEnde"


# ---------------------------------------------------------------------------
# What is refused, and how
# ---------------------------------------------------------------------------


def test_a_password_protected_document_is_refused_by_name(tmp_path):
    """id: ADR-0006"""
    doc = write(tmp_path, word97([("geheim", True)], encrypted=True))

    assert "password-protected" in refusal(doc)


def test_an_unknown_word_version_is_refused(tmp_path):
    """id: ADR-0006"""
    doc = write(tmp_path, word97([("Text", True)], nfib=0x0070))

    assert "unknown Word version" in refusal(doc)


def test_a_compound_file_with_no_word_text_says_what_it_holds(tmp_path):
    """id: ADR-0006"""
    workbook = write(tmp_path, compound_file({"Workbook": b"\x09\x08" * 100}))

    message = refusal(workbook)
    assert "no WordDocument stream" in message
    assert "Workbook" in message


def test_stream_names_are_matched_without_case(tmp_path):
    """id: ADR-0006"""
    data = word97([("Kleinbuchstaben", True)])
    for name in ("WordDocument", "1Table"):
        encoded = name.encode("utf-16-le")
        data = data.replace(encoded, name.swapcase().encode("utf-16-le"), 1)

    assert text_of(write(tmp_path, data)) == "Kleinbuchstaben"


def test_a_piece_table_outside_its_stream_is_a_failure(tmp_path):
    """id: ADR-0006"""
    data = bytearray(word97([("Text", True)]))
    fib = data.find(struct.pack("<HH", 0xA5EC, 0x00C1))
    struct.pack_into("<I", data, fib + 154 + 8 * 33 + 4, 0x7FFFFF)  # lcbClx

    assert "piece table" in refusal(write(tmp_path, bytes(data)))


def test_a_sector_chain_that_loops_fails_instead_of_hanging(tmp_path):
    """id: ADR-0006"""
    data = bytearray(word97([("Text", True)]))
    fat_sector = struct.unpack_from("<I", data, 0x4C)[0]
    # Sector 1 is the WordDocument stream's first: point it back at itself.
    struct.pack_into("<I", data, (fat_sector + 1) * SECTOR + 4 * 1, 1)

    assert "loops" in refusal(write(tmp_path, bytes(data)))


def test_a_truncated_file_fails_cleanly(tmp_path):
    """id: ADR-0006"""
    data = (FILES / "letter.doc").read_bytes()

    refusal(write(tmp_path, data[:1500]))


def test_damaged_files_are_a_failure_never_an_exception(tmp_path):
    """id: ADR-0006"""
    original = (FILES / "letter.doc").read_bytes()
    rng = random.Random(20181005)
    for trial in range(150):
        data = bytearray(original)
        for _ in range(rng.choice((1, 8, 64))):
            data[rng.randrange(len(data))] = rng.randrange(256)
        result = convert(write(tmp_path, bytes(data), f"damaged_{trial}.doc"))
        assert result.status in (STATUS_EXTRACTED, STATUS_FAILED)


# ---------------------------------------------------------------------------
# Word 6.0 and 95
# ---------------------------------------------------------------------------


def test_word6_text_is_read(tmp_path):
    """id: ADR-0006"""
    doc = write(tmp_path, word6("Grüße aus Word 6.\rZweiter Absatz.".encode("cp1252")))

    assert text_of(doc) == "Grüße aus Word 6.\n\nZweiter Absatz."


def test_word6_text_in_a_cyrillic_font_is_read_in_its_code_page(tmp_path):
    """id: ADR-0006"""
    fonts = (("Times New Roman", 0), ("Symbol", 2), ("Times New Roman Cyr", 204))
    doc = write(tmp_path, word6("Установка программы.".encode("cp1251"), fonts=fonts))

    assert text_of(doc) == "Установка программы."


def test_an_east_asian_font_does_not_turn_western_text_into_another_script(tmp_path):
    # Word lists fonts of every installed script; an English or German document
    # with a Japanese font in its table is still Windows-1252.
    """id: ADR-0006"""
    fonts = (("Times New Roman", 0), ("MS Mincho", 128), ("Arial CE", 238))
    doc = write(tmp_path, word6("Grüße, schön.".encode("cp1252"), fonts=fonts))

    assert text_of(doc) == "Grüße, schön."


def test_an_east_asian_word95_document_is_refused_rather_than_cut_wrongly(tmp_path):
    # Two bytes for some characters: a character position is not a byte offset.
    """id: ADR-0006"""
    doc = write(tmp_path, word6("中文 text".encode("cp950"), extended_characters=True))

    assert "East Asian" in refusal(doc)


def test_a_fast_saved_word6_document_reads_its_pieces_in_order(tmp_path):
    """id: ADR-0006"""
    stored = "Ende.Anfang, Mitte, ".encode("cp1252")  # pieces out of reading order
    doc = write(tmp_path, word6(stored, pieces=[(5, 8), (13, 7), (0, 5)]))

    assert text_of(doc) == "Anfang, Mitte, Ende."


# ---------------------------------------------------------------------------
# What else arrives named .doc
# ---------------------------------------------------------------------------


def test_html_named_doc_is_read_as_html(tmp_path):
    """id: ADR-0006"""
    page = (
        '<html xmlns:o="urn:schemas-microsoft-com:office:office"><head>'
        '<meta charset="windows-1252"></head><body><p>Sehr geehrter Herr Müller,</p>'
        "<p>anbei das Angebot.</p></body></html>"
    ).encode("cp1252")

    text = text_of(write(tmp_path, page))
    assert "Sehr geehrter Herr Müller," in text
    assert "anbei das Angebot." in text
    assert "<" not in text


def test_a_single_file_web_page_named_doc_is_read_as_html(tmp_path):
    """id: ADR-0006"""
    message = EmailMessage(policy=email.policy.default)
    message["MIME-Version"] = "1.0"
    message.set_content(
        "<html><body><p>Web-Archiv für Müller</p></body></html>", subtype="html"
    )
    message.make_related()

    assert "Web-Archiv für Müller" in text_of(write(tmp_path, message.as_bytes()))


def test_a_renamed_docx_is_read_as_docx(tmp_path):
    """id: ADR-0006"""
    docx = make_docx(["Absatz aus einem umbenannten docx."], heading="Brief")

    text = text_of(write(tmp_path, docx))
    assert "# Brief" in text
    assert "Absatz aus einem umbenannten docx." in text


def test_a_zip_that_is_not_a_word_document_is_refused(tmp_path):
    """id: ADR-0006"""
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("notes.txt", "kein Word")

    assert "not a Word document" in refusal(write(tmp_path, buffer.getvalue()))


def test_plain_text_named_doc_is_read_as_text(tmp_path):
    """id: ADR-0006"""
    doc = write(
        tmp_path, "Nur Text, als .doc gespeichert.\nZweite Zeile.".encode("cp1252")
    )

    assert text_of(doc) == "Nur Text, als .doc gespeichert.\nZweite Zeile."


def test_word_2_is_refused_by_name(tmp_path):
    """id: ADR-0006"""
    assert "Word 2.0" in refusal(write(tmp_path, b"\xdb\xa5" + bytes(range(256)) * 4))


def test_random_bytes_are_refused(tmp_path):
    """id: ADR-0006"""
    rng = random.Random(7)
    noise = bytes(rng.randrange(256) for _ in range(4096))

    assert "unrecognised content" in refusal(write(tmp_path, noise))


def test_a_run_of_printable_high_bytes_is_not_taken_for_text(tmp_path):
    # Every one of these is a printable character in Windows-1252 ("¥").
    """id: ADR-0006"""
    assert "unrecognised content" in refusal(write(tmp_path, b"\xa5" * 4096))


def test_an_empty_file_is_refused(tmp_path):
    """id: ADR-0006"""
    assert refusal(write(tmp_path, b"")) == "The file is empty"


# ---------------------------------------------------------------------------
# In the pipeline
# ---------------------------------------------------------------------------


def test_a_doc_inside_a_zip_is_read_by_the_same_reader(tmp_path, settings_for):
    """id: ADR-0006"""
    import zipfile

    path = tmp_path / "Unterlagen.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Kündigung.doc", (FILES / "letter.doc").read_bytes())
    registry = build_default_registry()

    # The ZIP names its members in progress lines by its own place in the archive.
    result = registry.for_path(path).to_markdown(path, settings_for(tmp_path))

    assert result.status == STATUS_EXTRACTED, result.error_message
    assert "## Kündigung.doc\n\nKündigung des Mietvertrags" in result.text
    assert "| Miete |  | offen seit Mai |" in result.text


def test_convert_reads_doc_ics_and_zip_and_no_longer_counts_them_unreadable(
    tmp_path, settings_for
):
    """id: ADR-0006"""
    import zipfile

    folder = tmp_path / "2018-06-07" / "2018-06-07_1000_Termin_1"
    folder.mkdir(parents=True)
    (folder / "message_body.txt").write_text("Anbei.", encoding="utf-8")
    (folder / "Brief.doc").write_bytes((FILES / "letter.doc").read_bytes())
    (folder / "invite.ics").write_text(
        "BEGIN:VCALENDAR\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\nSUMMARY:Übergabe\r\n"
        "DTSTART;TZID=Europe/Berlin:20180607T100000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
        encoding="utf-8",
    )
    with zipfile.ZipFile(folder / "Anlagen.zip", "w") as archive:
        archive.writestr("Notiz.txt", "Bitte unterschreiben.")
        archive.writestr("daten.bin", b"\x00\x01")

    history = run_extraction(settings_for(tmp_path))

    assert history.unreadable == []
    assert history.converted == 3 and history.failed == 0
    assert "Kündigung des Mietvertrags" in (folder / "Brief.doc.md").read_text(
        encoding="utf-8"
    )
    assert "## Übergabe" in (folder / "invite.ics.md").read_text(encoding="utf-8")
    sidecar = (folder / "Anlagen.zip.md").read_text(encoding="utf-8")
    assert "Bitte unterschreiben." in sidecar
    assert "- daten.bin: no extractor for .bin" in sidecar
