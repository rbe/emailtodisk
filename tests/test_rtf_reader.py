"""RTF to Markdown, for the .doc attachments that are RTF under a Word name.

The whole LibreOffice letter is pinned in `test_doc_converter.py`. These pin the
parts of RTF a stripper gets wrong one at a time: fallback characters printed
twice, bytes decoded in the wrong code page or one at a time, footnotes dropped
with the ignorable groups, binary data read as text.

Every RTF here is an ordinary string with its backslashes doubled.
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from email_to_disk.convert.rtf import RtfError, rtf_to_markdown

FILES = Path(__file__).parent / "fixtures" / "files"


def read(rtf: str) -> str:
    return rtf_to_markdown(rtf.encode("latin-1"))


def test_a_unicode_character_drops_its_fallback():
    """id: ADR-0006"""
    assert read(
        "{\\rtf1\\ansi\\uc1 Preis 100 \\u8364\\'80, Gr\\u252\\'fc\\u223\\'dfe\\par}"
    ) == ("Preis 100 €, Grüße")


@pytest.mark.parametrize(
    ("rtf", "shown"),
    [
        ("{\\rtf1\\uc2 A\\u8364??B\\par}", "A€B"),
        ("{\\rtf1\\uc0 A\\u8364 B\\par}", "A€B"),
        (
            "{\\rtf1 A{\\uc2 \\u8364??}\\u8364?B\\par}",
            "A€€B",
        ),  # \\uc is scoped to its group
    ],
)
def test_uc_says_how_many_fallback_characters_follow(rtf, shown):
    """id: ADR-0006"""
    assert read(rtf) == shown


def test_a_character_beyond_the_basic_plane_is_joined_from_its_halves():
    """id: ADR-0006"""
    assert (
        read("{\\rtf1 Smiley \\u-10179?\\u-8704? Ende\\par}")
        == "Smiley \U0001f600 Ende"
    )


def test_hex_bytes_are_in_the_document_code_page():
    """id: ADR-0006"""
    assert (
        read("{\\rtf1\\ansi\\ansicpg1251 \\'cf\\'f0\\'e8\\'e2\\'e5\\'f2\\par}")
        == "Привет"
    )


def test_a_fonts_charset_decides_the_code_page_of_its_bytes():
    """id: ADR-0006"""
    rtf = (
        "{\\rtf1\\ansi\\ansicpg1252{\\fonttbl{\\f0\\fswiss\\fcharset0 Arial;}"
        "{\\f1\\froman\\fcharset204 Times New Roman Cyr;}}"
        "\\f1 \\'cf\\'f0\\'e8\\'e2\\'e5\\'f2\\f0  und Gr\\'fc\\'dfe\\par}"
    )

    assert read(rtf) == "Привет und Grüße"


def test_east_asian_bytes_are_decoded_in_pairs():
    # Shift-JIS spends two bytes on each character; the second byte of 本 is
    # 0x7b, a brace, which is why bytes are collected before decoding.
    """id: ADR-0006"""
    rtf = "{\\rtf1{\\fonttbl{\\f1\\fcharset128 MS Mincho;}}\\f1 \\'93\\'fa\\'96\\'7b\\par}"

    assert read(rtf) == "日本"


def test_what_describes_the_document_is_not_its_text():
    """id: ADR-0006"""
    rtf = (
        "{\\rtf1\\ansi{\\fonttbl{\\f0 Arial;}}{\\colortbl;\\red0\\green0\\blue0;}"
        "{\\stylesheet{\\s0 Normal;}}{\\info{\\title Geheimer Titel}{\\author A}}"
        "{\\*\\generator Writer;}{\\*\\unbekannt verschwindet}"
        "{\\pict\\wmetafile8 0123456789abcdef}Sichtbar\\par}"
    )

    assert read(rtf) == "Sichtbar"


def test_binary_data_is_skipped_by_its_length():
    # Without counting \\bin's bytes, the brace inside them would end the
    # picture early and "Text" would leak into the document.
    """id: ADR-0006"""
    assert read("{\\rtf1 Vor{\\pict\\bin6 x}Text}Nach\\par}") == "VorNach"


def test_list_numbers_written_for_older_readers_are_kept():
    """id: ADR-0006"""
    rtf = "{\\rtf1{\\listtext 1.\\tab}Erster Punkt\\par{\\listtext 2.\\tab}Zweiter Punkt\\par}"

    assert read(rtf) == "1.\tErster Punkt\n\n2.\tZweiter Punkt"


def test_lines_tabs_dashes_and_quotes():
    # One space after a control word ends it and is not text; a second one is.
    """id: ADR-0006"""
    rtf = (
        "{\\rtf1 Zeile\\line neu\\tab Tab \\emdash  \\ldblquote zitiert\\rdblquote"
        "  \\{Klammer\\}\\rquote s Silben\\-trennung\\~Raum\\par}"
    )

    assert read(rtf) == "Zeile\nneu\tTab — “zitiert” {Klammer}’s Silbentrennung Raum"


def test_a_backslash_before_a_line_break_ends_a_paragraph():
    """id: ADR-0006"""
    assert read("{\\rtf1 Eins\\\r\nZwei\\par}") == "Eins\n\nZwei"


def test_notes_and_comments_become_markdown_footnotes():
    """id: ADR-0006"""
    rtf = (
        "{\\rtf1 Frist{\\super\\chftn{\\footnote\\pard\\plain{\\super\\chftn} Gesetzlich.}}"
        " endet bald{\\super\\chftn{\\*\\footnote\\ftnalt\\chftn Siehe Anlage.}}."
        "{\\*\\atnauthor A. Pr\\'fcfer}\\chatn{\\*\\annotation Bitte pr\\'fcfen.}\\par}"
    )

    assert read(rtf) == "\n".join(
        [
            "Frist[^1] endet bald[^e1].[^c1]",
            "",
            "## Footnotes",
            "",
            "[^1]: Gesetzlich.",
            "",
            "## Endnotes",
            "",
            "[^e1]: Siehe Anlage.",
            "",
            "## Comments",
            "",
            "[^c1]: A. Prüfer: Bitte prüfen.",
        ]
    )


def test_a_link_keeps_its_address_and_a_bookmark_link_does_not():
    """id: ADR-0006"""
    rtf = (
        '{\\rtf1 {\\field{\\*\\fldinst { HYPERLINK "https://example.org/a" }}{\\fldrslt {\\ul Seite A}}}'
        ' und {\\field{\\*\\fldinst HYPERLINK \\\\l "Anker"}{\\fldrslt Abschnitt}}'
        " und {\\field{\\*\\fldinst PAGE}{\\fldrslt 3}}\\par}"
    )

    assert read(rtf) == "[Seite A](https://example.org/a) und Abschnitt und 3"


def test_a_table_becomes_a_markdown_table():
    """id: ADR-0006"""
    rtf = (
        "{\\rtf1 Vorher\\par"
        "\\trowd\\cellx1000\\cellx2000\\pard\\intbl Posten\\cell Betrag\\cell\\row"
        "\\trowd\\cellx1000\\cellx2000\\pard\\intbl Miete\\cell\\cell\\row"
        "\\trowd\\cellx1000\\cellx2000\\pard\\intbl Kaution\\cell 1.500\\par Euro\\cell\\row"
        "\\pard Nachher\\par}"
    )

    assert read(rtf) == "\n".join(
        [
            "Vorher",
            "",
            "| Posten | Betrag |",
            "|---|---|",
            "| Miete |  |",
            "| Kaution | 1.500 Euro |",
            "",
            "Nachher",
        ]
    )


def test_headers_and_footers_follow_the_body_once():
    """id: ADR-0006"""
    rtf = (
        "{\\rtf1{\\header\\pard Briefkopf\\par}{\\headerf\\pard Briefkopf\\par}"
        "{\\footer\\pard Seite {\\field{\\*\\fldinst PAGE}{\\fldrslt 1}}\\par}Text\\par}"
    )

    assert read(rtf) == "Text\n\n## Headers and footers\n\nBriefkopf\n\nSeite 1"


def test_what_is_not_rtf_is_refused():
    """id: ADR-0006"""
    with pytest.raises(RtfError):
        rtf_to_markdown(b"Kein RTF, nur Text.")


def test_damaged_rtf_reads_as_something_or_is_refused_never_crashes():
    """id: ADR-0006"""
    original = (FILES / "letter.rtf").read_bytes()
    rng = random.Random(1981)
    for _ in range(200):
        data = bytearray(original)
        for _ in range(rng.choice((1, 8, 64))):
            data[rng.randrange(len(data))] = rng.randrange(256)
        if rng.random() < 0.3:
            data = data[: rng.randrange(len(data))]
        try:
            assert isinstance(rtf_to_markdown(bytes(data)), str)
        except RtfError:
            pass
