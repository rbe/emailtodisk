"""The words of each language live in one TOML file per language (ADR-0003)."""

from __future__ import annotations

import tomllib
from datetime import date
from pathlib import Path

import pytest

import email_to_disk.archive as archive_package
from email_to_disk.analysis.quote_dates import dates_in
from email_to_disk.archive import language_words
from email_to_disk.archive.envelope import Envelope, Party
from email_to_disk.archive.letter_cues import letter_cues
from email_to_disk.archive.month_names import MONTH_NAMES
from email_to_disk.archive.quoted_history import mail_spans

LANGUAGES = Path(archive_package.__file__).parent / "languages"


def _tables() -> dict[str, dict]:
    return {
        path.stem: tomllib.loads(path.read_text("utf-8"))
        for path in LANGUAGES.glob("*.toml")
    }


def test_every_language_file_parses_and_german_and_english_exist():
    """id: ADR-0003"""
    tables = _tables()

    assert {"de", "en"} <= set(tables)
    assert all(table for table in tables.values())


def test_every_language_file_has_the_same_tables_and_keys():
    """id: ADR-0003"""
    shapes = {
        name: {module: sorted(keys) for module, keys in table.items()}
        for name, table in _tables().items()
    }

    first = next(iter(shapes.values()))
    assert all(shape == first for shape in shapes.values())


def test_the_merged_month_table_reads_both_languages():
    """id: ADR-0003"""
    assert MONTH_NAMES["märz"] == 3
    assert MONTH_NAMES["march"] == 3


def test_merged_words_hold_the_words_of_every_language():
    """id: ADR-0003"""
    particles = language_words.words("letter_cues", "particles")

    assert {"und", "and"} <= particles
    assert language_words.mapping("quoted_history", "header_names")["von"] == "from"
    assert language_words.mapping("quoted_history", "header_names")["from"] == "from"


@pytest.mark.parametrize(
    "module, key, expected",
    [
        ("stop_words", "function_words", {"und", "and"}),
        (
            "phantoms",
            "certain",
            {"Untertitelung des ZDF", "Subtitles by the Amara.org community"},
        ),
        ("phantoms", "suspect", {"Vielen Dank", "Thanks for watching"}),
        ("compounds", "prefixes", {"ab", "ein"}),
        ("compounds", "denied", {"legende"}),
        ("attachment_claim", "claims", {"im anhang", "attached"}),
        ("whatsapp", "file_attached", {"Datei angehängt", "file attached"}),
        ("letter_cues", "date_connectors", {"den", "on"}),
    ],
)
def test_each_word_list_holds_words_of_its_languages(module, key, expected):
    """id: ADR-0003"""
    assert expected <= language_words.words(module, key)


def test_an_alternation_puts_the_longer_word_first():
    """id: ADR-0003"""
    assert (
        language_words.alternation({"bis", "bis zum"}, spaces="flexible")
        == r"bis\s+zum|bis"
    )


@pytest.mark.parametrize(
    "quote", ["am 3., 4. und 5. Juli 2024", "on 3, 4 and 5 July 2024"]
)
def test_a_range_word_of_each_language_joins_days(quote):
    """id: ADR-0003"""
    assert all(found.joined for found in dates_in(quote) if found.day in (3, 4))


@pytest.mark.parametrize(
    "salutation, name",
    [("Sehr geehrte Frau Müller,", "Frau Müller"), ("Dear Ms Smith,", "Ms Smith")],
)
def test_a_salutation_word_of_each_language_names_the_addressee(salutation, name):
    """id: ADR-0003"""
    text = f"Berlin, 07.06.2018\n\n{salutation}\n\nhiermit die Kündigung.\n"

    cues = letter_cues(text, not_after=date(2020, 1, 1))

    assert cues.addressee is not None
    assert cues.addressee.name == name


@pytest.mark.parametrize(
    "separator, key, sent",
    [
        ("-----Ursprüngliche Nachricht-----", "Von", "Gesendet"),
        ("-----Original Message-----", "From", "Sent"),
    ],
)
def test_a_quote_header_of_each_language_names_the_quoted_author(separator, key, sent):
    """id: ADR-0003"""
    own = Envelope(
        authors=(Party("Ralf Bensmann", "ralf@example.test", "headers", "x"),)
    )
    text = (
        "Passt.\n\n"
        f"{separator}\n"
        f"{key}: Anna Schmidt <anna@example.test>\n"
        f"{sent}: Thursday, June 7, 2018 10:00\n\n"
        "Wann?\n"
    )

    spans = mail_spans(text, own, zone="Europe/Berlin")

    quoted = [span for span in spans if span.kind == "quoted"]
    assert [party.name for party in quoted[0].envelope.authors] == ["Anna Schmidt"]
