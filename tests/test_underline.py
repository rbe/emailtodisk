"""Underlines that a PDF draws as underscore characters over its text.

MarkItDown and pdfplumber run for real against generated PDFs. No OCR runs.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.convert import PdfConverter, underline
from email_to_disk.convert import pdf as pdf_mod
from email_to_disk.settings import PipelineSettings
from tests.fixtures.documents import make_placed_pdf

INVOICE = [
    (50, 700, "Pos"),
    (110, 700, "Leistung"),
    (300, 700, "Menge"),
    (420, 700, "Betrag EUR"),
    (50, 680, "1"),
    (110, 680, "Beratung"),
    (300, 680, "10"),
    (420, 680, "1.200,00"),
    (110, 660, "Gesamtbetrag"),
    (420, 660, "1.299,50"),
]


def _converted(tmp_path: Path, *pages: list[tuple[float, float, str]]) -> str:
    path = tmp_path / "rechnung.pdf"
    path.write_bytes(make_placed_pdf(pages))
    result = PdfConverter().to_markdown(path, PipelineSettings(output_dir=tmp_path))
    assert result.ok, result.error
    return result.text


@pytest.mark.parametrize(
    "x, y, line",
    [
        (420, 660, "________"),
        (420, 658.5, "_______________"),  # longer than the amount
        (416, 658, "________"),  # starts before the amount
    ],
)
def test_an_underlined_amount_in_a_table_is_read_without_its_underline(
    tmp_path, x, y, line
):
    """id: ADR-0006"""
    text = _converted(tmp_path, [*INVOICE, (x, y, line)])

    assert "1.299,50" in text
    assert "_" not in text


def test_an_underlined_text_with_blanks_is_read_without_its_underline(tmp_path):
    """id: ADR-0006"""
    total = [(110, 640, "Summe in EUR"), (110, 639, "____________")]
    text = _converted(tmp_path, [*INVOICE, *total])

    assert "Summe in EUR" in text
    assert "_" not in text


def test_an_underline_on_a_page_without_columns_is_removed_too(tmp_path):
    """A document with one page of columns gets every page from pdfplumber.

    id: ADR-0006
    """
    letter = [(50, 700, "Offen sind 75,00 EUR"), (50, 699, "____________________")]
    text = _converted(tmp_path, INVOICE, letter)

    assert "Offen sind 75,00 EUR" in text
    assert "_" not in text


def test_underscores_with_a_place_of_their_own_stay(tmp_path):
    """id: ADR-0006"""
    own = [(110, 640, "Konto_Nr: ______"), (420, 640, "__75,00__")]
    text = _converted(tmp_path, [*INVOICE, *own, (420, 660, "________")])

    assert "Konto_Nr: ______" in text
    assert "__75,00__" in text
    assert "1.299,50" in text


def test_a_text_with_only_names_that_hold_underscores_stays(tmp_path):
    """id: ADR-0006"""
    text = _converted(tmp_path, [*INVOICE, (110, 640, "konto_nr_alt")])

    assert "konto_nr_alt" in text
    assert "1.299,50" in text


def test_a_pdf_without_mixed_in_underscores_is_not_read_a_second_time(
    tmp_path, monkeypatch
):
    """id: ADR-0006"""
    monkeypatch.setattr(
        underline, "_underlined_words", lambda _path: pytest.fail("read again")
    )

    assert "1.299,50" in _converted(tmp_path, INVOICE)


def test_the_text_layer_stays_when_the_underline_check_fails(
    tmp_path, monkeypatch, capsys
):
    """id: ADR-0006"""

    def fail(_text, _path):
        raise ValueError("damaged page")

    monkeypatch.setattr(pdf_mod, "remove_underlines", fail)

    assert "Gesamtbetrag" in _converted(tmp_path, INVOICE)
    assert "damaged page" in capsys.readouterr().out


def test_a_marked_amount_is_quoted_without_its_underline():
    """The words a PDF comment marks come from the same characters.

    id: ADR-0006
    """

    class Page:
        def extract_words(self, return_chars: bool) -> list[dict]:
            assert return_chars
            chars = [
                {"text": "5", "x0": 0.0, "x1": 5.5},
                {"text": "_", "x0": 0.0, "x1": 5.5},
            ]
            return [{"text": "5_", "chars": chars, "x0": 0.0, "x1": 5.5}]

    assert [word["text"] for word in pdf_mod._page_words(Page())] == ["5"]
