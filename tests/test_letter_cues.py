"""Letter cues: the salutation, the closing and the date line a document states.

Feature 40, decision 3. The fixtures are literal text in the shapes the
converters write - one paragraph per line, Markdown footnotes and headings,
page markers, OCR noise - with invented names and ``example.test`` addresses.
The one real producer is LibreOffice: ``tests/fixtures/files/letter.*`` read
through the converters this pipeline uses.
"""

from __future__ import annotations

import random
import tempfile
from datetime import date
from pathlib import Path

import pytest

from email_to_disk.archive.envelope import Envelope, Moment, NamedInText, Party
from email_to_disk.archive.letter_cues import (
    CLOSING_WINDOW,
    HEAD_LINES,
    NO_CUES,
    LetterCues,
    document_envelope,
    letter_cues,
)
from email_to_disk.convert.doc import DocConverter
from email_to_disk.convert.opendocument import OpenDocumentConverter

FILES = Path(__file__).parent / "fixtures" / "files"


def compose(*paragraphs: str) -> str:
    """A document as a word processor's text comes out: a paragraph a line, blank lines between."""
    return "\n\n".join(paragraphs) + "\n"


def letter(
    *,
    date_line: str = "Berlin, 07.06.2018",
    salutation: str = "Sehr geehrte Frau Müller,",
    closing: str = "Mit freundlichen Grüßen",
    signature: tuple[str, ...] = ("Anna Schmidt",),
) -> str:
    return compose(
        "Muster Hausverwaltung GmbH",
        date_line,
        "Kündigung des Stellplatzes",
        salutation,
        "hiermit kündigen wir den Stellplatz zum 30.06.2018.",
        closing,
        *signature,
    )


def letter_party(name: str, cue: str | None = None) -> Party:
    return Party(name=name, evidence="letter", cue=name if cue is None else cue)


def day(stamp: str, line: str) -> Moment:
    return Moment(stamp=stamp, precision="day", evidence="letter", text=line)


def unread(line: str) -> Moment:
    return Moment(stamp="", precision="", evidence="letter", text=line)


# ---------------------------------------------------------------------------
# Salutation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "name"),
    [
        ("Sehr geehrte Frau Dr. Müller,", "Frau Dr. Müller"),
        ("Sehr geehrter Herr Schmidt,", "Herr Schmidt"),
        ("Liebe Anna,", "Anna"),
        ("Lieber Herr Meier,", "Herr Meier"),
        ("Hallo Anna,", "Anna"),
        ("Guten Tag Frau Schmidt,", "Frau Schmidt"),
        ("Dear Ms Smith,", "Ms Smith"),
        ("Dear Mr. Smith,", "Mr. Smith"),
        ("Dear Anna,", "Anna"),
        ("Hello Anna,", "Anna"),
        ("Hi Anna,", "Anna"),
        ("Dear Dr. Jones:", "Dr. Jones"),
        ("Hallo Anna!", "Anna"),
        ("Hallo Anna", "Anna"),
        ("Sehr geehrter Herr Prof. Dr. med. Schmidt,", "Herr Prof. Dr. med. Schmidt"),
        ("Sehr geehrte Frau Beispiel-Muster,", "Frau Beispiel-Muster"),
        ("Sehr geehrte Frau von Beispiel,", "Frau von Beispiel"),
        ("Liebe Familie Schmidt,", "Familie Schmidt"),
        ("SEHR GEEHRTE FRAU MÜLLER,", "FRAU MÜLLER"),
        ("Hi Anna, thanks for the quick reply.", "Anna"),
    ],
)
def test_the_salutation_names_the_addressee_as_written(line, name):
    """id: ADR-0012"""
    cues = letter_cues(letter(salutation=line))

    assert cues.addressee == letter_party(name, cue=line)


@pytest.mark.parametrize(
    "line",
    [
        "Sehr geehrte Damen und Herren,",
        "Dear Sir or Madam,",
        "To whom it may concern:",
        "Hallo zusammen,",
        "Hi all,",
        "Liebe Kolleginnen und Kollegen,",
        "Dear Valued Customer,",
        "Dear Sirs,",
        "Sehr geehrter Herr,",
        "Liebe Familie,",
        "Guten Tag,",
        "Hello everyone,",
    ],
)
def test_a_generic_salutation_names_nobody_but_still_anchors_the_letter(line):
    # Still a salutation: the date line above it is the letter's, the one
    # below it is not, and the closing after it is found.
    """id: ADR-0012"""
    text = compose(
        "Berlin, 07.06.2018",
        line,
        "Hamburg, 09.06.2018",
        "Text.",
        "Viele Grüße",
        "Anna Schmidt",
    )

    cues = letter_cues(text)

    assert cues.addressee is None
    assert cues.date == day("2018-06-07", "Berlin, 07.06.2018")
    assert cues.author == letter_party("Anna Schmidt")


@pytest.mark.parametrize(
    "line",
    [
        "Liebe ist ein großes Wort.",
        "Dear me, what a week it has been.",
        "Hallo und herzlich willkommen auf der Seite",
        "Hi-Fi Anlage, gebraucht",
    ],
)
def test_a_line_that_only_starts_like_a_greeting_is_no_salutation(line):
    """id: ADR-0012"""
    text = compose("Berlin, 07.06.2018", line, "Sehr geehrte Frau Müller,", "Text.")

    cues = letter_cues(text)

    assert cues.addressee == letter_party(
        "Frau Müller", cue="Sehr geehrte Frau Müller,"
    )


def test_a_second_addressee_on_the_salutation_line_is_not_read():
    """id: ADR-0012"""
    cues = letter_cues(
        letter(salutation="Sehr geehrte Frau Müller, sehr geehrter Herr Schmidt,")
    )

    assert cues.addressee.name == "Frau Müller"


# ---------------------------------------------------------------------------
# Closing
# ---------------------------------------------------------------------------

CLOSINGS = [
    "Mit freundlichen Grüßen",
    "Mit freundlichen Grüssen",
    "Mit freundlichen Gruessen",
    "Mit freundlichem Gruß",
    "Freundliche Grüße",
    "Viele Grüße",
    "Beste Grüße",
    "Herzliche Grüße",
    "Liebe Grüße",
    "Hochachtungsvoll",
    "MfG",
    "Kind regards",
    "Best regards",
    "Regards",
    "Yours sincerely",
    "Yours faithfully",
    "Sincerely",
    "Mit freundlichen Grüßen,",
    "Kind regards,",
    "Mit freundlichen Grüßen aus Berlin",
    "MIT FREUNDLICHEN GRÜSSEN",
]


@pytest.mark.parametrize("closing", CLOSINGS)
def test_the_name_under_the_closing_is_the_author(closing):
    """id: ADR-0012"""
    cues = letter_cues(letter(closing=closing, signature=("Anna Schmidt",)))

    assert cues.author == letter_party("Anna Schmidt")
    assert cues.signed_by is None


@pytest.mark.parametrize(
    ("closing", "name"),
    [
        ("Viele Grüße, Anna", "Anna"),
        ("Kind regards, John Example", "John Example"),
        ("Gruß Bob", "Bob"),
    ],
)
def test_a_name_on_the_closing_line_itself_is_the_author(closing, name):
    """id: ADR-0012"""
    cues = letter_cues(compose("Liebe Anna,", "Text.", closing, "Tel. 030 1234567"))

    assert cues.author == letter_party(name, cue=closing)


def test_an_organisation_under_the_closing_is_the_author():
    """id: ADR-0012"""
    cues = letter_cues(letter(signature=("Muster Hausverwaltung GmbH",)))

    assert cues.author == letter_party("Muster Hausverwaltung GmbH")


def test_lines_that_are_not_names_are_passed_over_within_the_window():
    """id: ADR-0012"""
    signature = (
        "________________________",
        "(Unterschrift)",
        "Tel. 030 1234567",
        "anna.schmidt@example.test",
        "https://www.example.test",
        "Hauptstraße 1",
        "Anna Schmidt",
    )

    cues = letter_cues(letter(signature=signature))

    assert cues.author == letter_party("Anna Schmidt")


@pytest.mark.parametrize(
    "line",
    [
        "Tel. 030 1234567",
        "Telefon: 030 1234567",
        "Fax 030 7654321",
        "+49 30 1234567",
        "anna.schmidt@example.test",
        "www.example.test",
        "https://example.test/kontakt",
        "Hauptstraße 1",
        "Musterweg 12a",
        "10115 Berlin",
        "(Unterschrift)",
        "[Unterschrift]",
        "(signature)",
        "Anlagen",
        "Anlage: Kopie des Vertrags",
        "Seite 1 von 2",
        "Vielen Dank",
        "Bitte beachten Sie die Rückseite.",
        "Muster GmbH · Hauptstraße 1 · 10115 Berlin",
        "Geschäftsführer: Max Mustermann",
        "- Kopie an die Verwaltung",
    ],
)
def test_a_line_that_is_not_a_name_or_an_organisation_is_not_the_author(line):
    """id: ADR-0012"""
    cues = letter_cues(letter(signature=(line,)))

    assert cues.author is None


def test_a_name_beyond_the_window_is_not_the_author():
    """id: ADR-0012"""
    filler = tuple(f"Tel. 030 {n}" for n in range(CLOSING_WINDOW))

    cues = letter_cues(letter(signature=(*filler, "Anna Schmidt")))

    assert cues.author is None


def test_a_name_on_the_last_line_of_the_window_is_the_author():
    """id: ADR-0012"""
    filler = tuple(f"Tel. 030 {n}" for n in range(CLOSING_WINDOW - 1))

    cues = letter_cues(letter(signature=(*filler, "Anna Schmidt")))

    assert cues.author == letter_party("Anna Schmidt")


@pytest.mark.parametrize(
    ("line", "name"),
    [
        ("Ihre Anna Schmidt", "Anna Schmidt"),
        ("Ihr Max Mustermann", "Max Mustermann"),
        ("Your John Example", "John Example"),
        ("gez. Max Mustermann", "Max Mustermann"),
        ("(Max Mustermann)", "Max Mustermann"),
        ("Dr. Max Mustermann", "Dr. Max Mustermann"),
        ("Max Mustermann, Vertrieb", "Max Mustermann"),
        ("Max Mustermann - Einkauf", "Max Mustermann"),
        ("**Anna Schmidt**", "Anna Schmidt"),
        ("Muster GmbH & Co. KG", "Muster GmbH & Co. KG"),
        ("Beispiel Verein e.V.", "Beispiel Verein e.V."),
        ("Muster UG (haftungsbeschränkt)", "Muster UG (haftungsbeschränkt)"),
    ],
)
def test_the_author_is_the_name_the_line_holds(line, name):
    """id: ADR-0012"""
    cues = letter_cues(letter(signature=(line,)))

    assert cues.author == letter_party(name, cue=line)


def test_two_signatures_side_by_side_name_the_first():
    """id: ADR-0012"""
    line = "Anna Schmidt\t\tBob Beispiel"

    cues = letter_cues(letter(signature=(line,)))

    assert cues.author == letter_party("Anna Schmidt", cue=line)


def test_a_closing_with_no_name_under_it_leaves_the_author_unknown():
    """id: ADR-0012"""
    cues = letter_cues(compose("Liebe Anna,", "Text.", "Viele Grüße"))

    assert cues.author is None


def test_the_closing_before_the_salutation_is_not_read():
    """id: ADR-0012"""
    text = compose("Viele Grüße", "Bob Beispiel", "Liebe Anna,", "Text.")

    cues = letter_cues(text)

    assert cues.addressee == letter_party("Anna", cue="Liebe Anna,")
    assert cues.author is None


def test_without_a_salutation_the_first_closing_is_read():
    """id: ADR-0012"""
    text = compose(
        "Muster GmbH",
        "Rechnung",
        "Bitte zahlen Sie.",
        "Mit freundlichen Grüßen",
        "Muster GmbH",
    )

    cues = letter_cues(text)

    assert cues.addressee is None
    assert cues.author == letter_party("Muster GmbH")


def test_a_sentence_that_starts_like_a_closing_is_not_one():
    """id: ADR-0012"""
    text = compose(
        "Liebe Anna,", "Regards to your family from all of us.", "Anna Schmidt"
    )

    assert letter_cues(text).author is None


# ---------------------------------------------------------------------------
# Writing for someone else: i.A., i.V., ppa.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "marker", ["i.A.", "i. A.", "i.V.", "i. V.", "ppa.", "I.A.", "Ppa."]
)
def test_a_signer_for_an_organisation_above_is_signed_by_and_the_organisation_is_the_author(
    marker,
):
    """id: ADR-0012"""
    signed = f"{marker} Max Mustermann"

    cues = letter_cues(letter(signature=("Muster Hausverwaltung GmbH", signed)))

    assert cues.author == letter_party("Muster Hausverwaltung GmbH")
    assert cues.signed_by == letter_party("Max Mustermann", cue=signed)


def test_the_organisation_may_stand_below_the_signer():
    """id: ADR-0012"""
    cues = letter_cues(
        letter(signature=("i. A. Max Mustermann", "Muster Hausverwaltung GmbH"))
    )

    assert cues.author == letter_party("Muster Hausverwaltung GmbH")
    assert cues.signed_by == letter_party("Max Mustermann", cue="i. A. Max Mustermann")


def test_a_marker_on_its_own_line_signs_with_the_name_below_it():
    """id: ADR-0012"""
    signature = ("i.A.", "(Unterschrift)", "Max Mustermann", "Sachbearbeiter")

    cues = letter_cues(letter(signature=signature))

    assert cues.author is None  # a role is not the organisation
    assert cues.signed_by == letter_party("Max Mustermann")


def test_an_organisation_without_a_company_form_above_the_signer_is_the_author():
    """id: ADR-0012"""
    cues = letter_cues(
        letter(signature=("Stadtwerke Musterstadt", "i.V. Erika Musterfrau"))
    )

    assert cues.author == letter_party("Stadtwerke Musterstadt")
    assert cues.signed_by == letter_party(
        "Erika Musterfrau", cue="i.V. Erika Musterfrau"
    )


def test_a_company_form_is_preferred_to_another_line():
    """id: ADR-0012"""
    signature = ("Kundenbüro Nord", "ppa. Max Mustermann", "Muster Hausverwaltung GmbH")

    cues = letter_cues(letter(signature=signature))

    assert cues.author == letter_party("Muster Hausverwaltung GmbH")


def test_a_role_below_the_signer_is_not_the_organisation():
    """id: ADR-0012"""
    cues = letter_cues(letter(signature=("i.A. Max Mustermann", "Kundenservice")))

    assert cues.author is None
    assert cues.signed_by == letter_party("Max Mustermann", cue="i.A. Max Mustermann")


def test_an_organisation_named_between_the_marker_and_the_signer_does_not_sign():
    """id: ADR-0012"""
    cues = letter_cues(
        letter(signature=("i.A.", "Muster Hausverwaltung GmbH", "Max Mustermann"))
    )

    assert cues.author == letter_party("Muster Hausverwaltung GmbH")
    assert cues.signed_by == letter_party("Max Mustermann")


# ---------------------------------------------------------------------------
# Date line
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "Berlin, 07.06.2018",
        "Berlin, den 07.06.2018",
        "Berlin, 7. Juni 2018",
        "07.06.2018",
        "Datum: 07.06.2018",
        "Date: June 7, 2018",
        "London, 7 June 2018",
        "7 June 2018",
        "Berlin den 07.06.2018",
        "Berlin, 7.6.2018",
        "Frankfurt am Main, 7. Juni 2018",
        "Frankfurt a. M., den 07.06.2018",
        "Halle (Saale), 07.06.2018",
        "Berlin, Donnerstag, 7. Juni 2018",
        "Thursday, June 7, 2018",
        "London, 7th of June 2018",
        "June 7th, 2018",
        "2018-06-07",
        "Berlin, 7. Jun. 2018",
        "Datum 07.06.2018",
        "13/06/2018",
    ],
)
def test_the_date_line_above_the_salutation_is_when_it_was_written(line):
    """id: ADR-0012"""
    expected = "2018-06-13" if line == "13/06/2018" else "2018-06-07"

    cues = letter_cues(letter(date_line=line))

    assert cues.date == day(expected, line)


def test_a_two_digit_year_is_this_century():
    """id: ADR-0012"""
    cues = letter_cues(letter(date_line="Berlin, 07.06.18"))

    assert cues.date == day("2018-06-07", "Berlin, 07.06.18")


@pytest.mark.parametrize(
    "line",
    [
        "Berlin, 31.02.2018",  # no such day
        "Berlin, 07.O6.2018",  # OCR read a letter for a digit
        "Datum: 7. Juno 2018",  # no such month
        "Berlin, im Juni 2018",  # no day
        "07/06/2018",  # day first or month first: the line does not say
        "Berlin, 07.06.0218",  # no such year in a letter
    ],
)
def test_a_date_line_that_does_not_read_keeps_its_text_with_no_stamp(line):
    """id: ADR-0012"""
    cues = letter_cues(letter(date_line=line))

    assert cues.date == unread(line)


@pytest.mark.parametrize(
    "line",
    [
        "Am 07.06.2018 haben wir telefoniert.",
        "Kündigung zum 30.06.2018",
        "Ihre Nachricht vom 01.06.2018",
        "Fällig am 07.06.2018",
        "Stand: 07.06.2018",
        "Rechnungsdatum: 07.06.2018",
        "Seite 2, 2018",
        "Datum: ____________",
        "| 07.06.2018 | Miete | 500 € |",
    ],
)
def test_a_date_inside_a_sentence_or_under_another_label_is_not_the_date_line(line):
    """id: ADR-0012"""
    cues = letter_cues(letter(date_line=line))

    assert cues.date is None


def test_with_a_salutation_a_date_line_below_it_is_not_read():
    """id: ADR-0012"""
    text = compose(
        "Sehr geehrte Frau Müller,",
        "Text.",
        "Berlin, 07.06.2018",
        "Viele Grüße",
        "Anna Schmidt",
    )

    assert letter_cues(text).date is None


def test_the_date_line_nearest_above_the_salutation_is_the_letters():
    """id: ADR-0012"""
    text = compose(
        "Fax vom 01.06.2018",
        "Datum: 05.06.2018",
        "Berlin, 07.06.2018",
        "Liebe Anna,",
        "Text.",
    )

    assert letter_cues(text).date == day("2018-06-07", "Berlin, 07.06.2018")


def test_a_date_beside_the_address_field_is_read_from_its_column():
    """id: ADR-0012"""
    line = "Frau Anna Müller                    Berlin, 07.06.2018"

    cues = letter_cues(letter(date_line=line))

    assert cues.date == day("2018-06-07", "Berlin, 07.06.2018")


def test_without_a_salutation_a_date_line_with_a_place_counts_anywhere():
    """id: ADR-0012"""
    text = compose(
        "Vereinbarung",
        *(f"§ {n} Regelung Nummer {n}." for n in range(1, HEAD_LINES + 3)),
        "Berlin, 07.06.2018",
        "Anna Schmidt",
    )

    assert letter_cues(text).date == day("2018-06-07", "Berlin, 07.06.2018")


def test_without_a_salutation_a_bare_date_counts_only_near_the_top():
    """id: ADR-0012"""
    head = compose("Notiz", "07.06.2018", "Gespräch mit dem Vermieter.")
    far = compose(
        *(f"Zeile {n} der Aufstellung" for n in range(HEAD_LINES + 1)), "07.06.2018"
    )

    assert letter_cues(head).date == day("2018-06-07", "07.06.2018")
    assert letter_cues(far).date is None


@pytest.mark.parametrize(
    ("line", "stamp"),
    [
        ("Berlin, 7. März 2018", "2018-03-07"),
        ("London, 7 March 2018", "2018-03-07"),
        ("Wien, am 7. Jänner 2018", "2018-01-07"),
        ("Berlin, 1. Dezember 2018", "2018-12-01"),
        ("Date: Oct. 7, 2018", "2018-10-07"),
        ("Datum: 29.02.2020", "2020-02-29"),
    ],
)
def test_every_month_is_read_in_german_and_english(line, stamp):
    """id: ADR-0012"""
    assert letter_cues(letter(date_line=line)).date == day(stamp, line)


def test_a_bare_line_whose_month_is_no_month_is_no_date_line():
    """id: ADR-0012"""
    assert letter_cues(letter(date_line="Juno 7, 2018")).date is None


def test_a_slash_date_is_settled_by_the_day_the_letter_was_passed_on():
    # 07/06/2018 is 7 June or 6 July. A letter is not written after the mail
    # that carried it, so a mail sent on 8 June settles it; one sent in
    # December does not, because both readings came before.
    """id: ADR-0012"""
    text = letter(date_line="07/06/2018")

    def sent(stamp: str) -> Moment:
        return Moment(stamp, "second", "headers", "")

    june = document_envelope(text, passed_on_at=sent("2018-06-08T09:15:00+02:00"))
    december = document_envelope(text, passed_on_at=sent("2018-12-01T09:15:00+01:00"))

    assert june.said_at == day("2018-06-07", "07/06/2018")
    assert december.said_at == unread("07/06/2018")
    assert document_envelope(text).said_at == unread("07/06/2018")
    assert letter_cues(text, not_after=date(2018, 6, 8)).date == day(
        "2018-06-07", "07/06/2018"
    )


# ---------------------------------------------------------------------------
# Real documents: several letters, page markers, OCR
# ---------------------------------------------------------------------------


def test_with_several_letters_the_first_salutation_and_the_first_closing_after_it_count():
    """id: ADR-0012"""
    text = "\n".join(
        [
            "<!-- Page 1 (OCR) -->",
            "Berlin, 01.06.2018",
            "Sehr geehrte Frau Müller,",
            "anbei der Vertrag.",
            "Mit freundlichen Grüßen",
            "Anna Schmidt",
            "<!-- Page 2 (OCR) -->",
            "Hamburg, 02.06.2018",
            "Sehr geehrter Herr Meier,",
            "anbei die Rechnung.",
            "Mit freundlichen Grüßen",
            "Bob Beispiel",
        ]
    )

    cues = letter_cues(text)

    assert cues.addressee == letter_party(
        "Frau Müller", cue="Sehr geehrte Frau Müller,"
    )
    assert cues.author == letter_party("Anna Schmidt")
    assert cues.date == day("2018-06-01", "Berlin, 01.06.2018")


@pytest.mark.parametrize(
    "boundary",
    [
        "<!-- Page 2 (OCR) -->",
        "<!-- Page 2 -->",
        "\f",
        "## Footnotes",
        "Sehr geehrter Herr Meier,",
    ],
)
def test_the_closing_window_ends_at_a_page_a_heading_or_the_next_letter(boundary):
    """id: ADR-0012"""
    text = "\n".join(["Liebe Anna,", "Text.", "Viele Grüße", boundary, "Bob Beispiel"])

    assert letter_cues(text).author is None


def test_a_page_break_in_a_pdf_text_layer_is_a_form_feed_at_the_start_of_a_line():
    """id: ADR-0012"""
    text = "Liebe Anna,\nText.\nViele Grüße\n\n\fBob Beispiel\n"

    assert letter_cues(text).author is None


def test_an_ocr_letter_is_read_through_its_noise():
    """id: ADR-0012"""
    text = "\n".join(
        [
            "<!-- Page 1 (OCR) -->",
            "",
            "Muster Hausverwaltung GmbH - Hauptstraße 1 - 10115 Berlin",
            "Frau",
            "Anna Müller",
            "Beispielweg 2",
            "",
            "12345 Musterstadt",
            "                                    Berlin, 07.06.2018",
            "| Sehr geehrte Frau Müller ,",
            "hiermit kündigen wir den Stellplatz.",
            ". Mit freundlichen GrüBen",
            "i. A.",
            "(Unterschrift)",
            "Max Mustermann",
        ]
    )

    cues = letter_cues(text)

    assert cues.addressee == letter_party(
        "Frau Müller", cue="| Sehr geehrte Frau Müller ,"
    )
    assert cues.date == day("2018-06-07", "Berlin, 07.06.2018")
    assert cues.author is None
    assert cues.signed_by == letter_party("Max Mustermann")


def test_footnote_references_are_read_past_and_kept_in_the_cue():
    """id: ADR-0012"""
    text = compose(
        "Sehr geehrte Frau Müller,[^1]",
        "Text.",
        "Mit freundlichen Grüßen[^e1]",
        "Anna Schmidt[^2]",
    )

    cues = letter_cues(text)

    assert cues.addressee == letter_party(
        "Frau Müller", cue="Sehr geehrte Frau Müller,[^1]"
    )
    assert cues.author == letter_party("Anna Schmidt", cue="Anna Schmidt[^2]")


def test_crlf_and_decomposed_umlauts_read_the_same():
    """id: ADR-0012"""
    umlaut = chr(0x0308)  # a combining diaeresis, as PDF text layers often write ü
    text = (
        f"Sehr geehrte Frau Mu{umlaut}ller,\r\nText.\r\n"
        f"Mit freundlichen Gru{umlaut}ßen\r\nAnna Schmidt\r\n"
    )
    assert "ü" not in text

    cues = letter_cues(text)

    assert cues.addressee.name == "Frau Müller"
    assert cues.author == letter_party("Anna Schmidt")


def _converted(name: str) -> str:
    path = FILES / name
    if name.endswith(".fodt"):
        result = OpenDocumentConverter().to_markdown(path, None)
    elif name.endswith(".rtf"):
        # Convert dispatches by suffix; the .doc reader is what reads an RTF sent as a .doc.
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "Brief.doc"
            copy.write_bytes(path.read_bytes())
            result = DocConverter().to_markdown(copy, None)
    else:
        result = DocConverter().to_markdown(path, None)
    assert result.text, result.error_message
    return result.text


@pytest.mark.parametrize("name", ["letter.fodt", "letter.doc", "letter.rtf"])
def test_a_letter_written_in_libreoffice_reads_as_its_salutation(name):
    # The letter has a salutation, a closing with nobody's name under it (an
    # endnote, then the converter's own sections), and a date only inside a
    # sentence ("zum 30.06.2018").
    """id: ADR-0012"""
    text = _converted(name)

    cues = letter_cues(text)

    assert cues == LetterCues(
        addressee=letter_party("Frau Müller", cue="Sehr geehrte Frau Müller,"),
        author=None,
        signed_by=None,
        date=None,
    )


def test_the_libreoffice_letter_joined_with_what_the_model_named():
    """id: ADR-0012"""
    named = (
        NamedInText(
            "Anna Müller",
            "a.mueller@example.test",
            "recipient",
            "Sehr geehrte Frau Müller",
        ),
        NamedInText("Muster GmbH", "", "sender", "Briefkopf Muster GmbH"),
    )

    envelope = document_envelope(_converted("letter.doc"), named=named)

    assert envelope.addressees == (
        Party(
            "Anna Müller",
            "a.mueller@example.test",
            "letter",
            "Sehr geehrte Frau Müller,",
        ),
    )
    assert envelope.authors == (
        Party("Muster GmbH", "", "named-in-text", "Briefkopf Muster GmbH"),
    )
    assert envelope.disputed == frozenset()


# ---------------------------------------------------------------------------
# The envelope: cues joined with the people the model named
# ---------------------------------------------------------------------------


def named(name: str, role: str, *, address: str = "", quote: str = "") -> NamedInText:
    return NamedInText(name=name, address=address, role=role, quote=quote or name)


def test_a_named_recipient_who_agrees_with_the_salutation_settles_the_addressee():
    """id: ADR-0012"""
    text = letter(salutation="Sehr geehrte Frau Dr. Müller,")
    recipient = named(
        "Dr. Anna Müller",
        "recipient",
        address="a.mueller@example.test",
        quote="Frau Dr. Anna Müller",
    )

    envelope = document_envelope(text, named=[recipient])

    assert envelope.addressees == (
        Party(
            "Dr. Anna Müller",
            "a.mueller@example.test",
            "letter",
            "Sehr geehrte Frau Dr. Müller,",
        ),
    )
    assert envelope.disputed == frozenset()


def test_a_named_recipient_who_disagrees_is_shown_beside_the_salutation():
    """id: ADR-0012"""
    recipient = named("Bernd Beispiel", "recipient", quote="an Herrn Bernd Beispiel")

    envelope = document_envelope(letter(), named=[recipient])

    assert envelope.addressees == (
        Party("Frau Müller", "", "letter", "Sehr geehrte Frau Müller,"),
        Party("Bernd Beispiel", "", "named-in-text", "an Herrn Bernd Beispiel"),
    )
    assert envelope.disputed == frozenset({"addressees"})


def test_a_named_sender_who_agrees_with_the_closing_settles_the_author():
    """id: ADR-0012"""
    sender = named("Anna Schmidt", "sender", address="anna.schmidt@example.test")

    envelope = document_envelope(letter(), named=[sender])

    assert envelope.authors == (
        Party("Anna Schmidt", "anna.schmidt@example.test", "letter", "Anna Schmidt"),
    )
    assert envelope.disputed == frozenset()


def test_a_named_sender_who_disagrees_is_shown_beside_the_closing():
    """id: ADR-0012"""
    sender = named("Bob Beispiel", "sender", quote="Bob Beispiel schreibt")

    envelope = document_envelope(letter(), named=[sender])

    assert envelope.authors == (
        Party("Anna Schmidt", "", "letter", "Anna Schmidt"),
        Party("Bob Beispiel", "", "named-in-text", "Bob Beispiel schreibt"),
    )
    assert envelope.disputed == frozenset({"author"})


def test_both_fields_can_be_disputed_at_once():
    """id: ADR-0012"""
    people = [named("Bob Beispiel", "sender"), named("Carla Muster", "recipient")]

    assert document_envelope(letter(), named=people).disputed == frozenset(
        {"author", "addressees"}
    )


@pytest.mark.parametrize(
    ("stated", "named_as", "merged"),
    [
        ("Anna Schmidt", "Schmidt", "Anna Schmidt"),  # the letter's own name says more
        (
            "A. Schmidt",
            "Anna Schmidt",
            "Anna Schmidt",
        ),  # an initial stands for its word
        ("Frau Dr. Müller", "Dr. Anna Müller", "Dr. Anna Müller"),
        ("Muster GmbH", "Muster Hausverwaltung GmbH", "Muster Hausverwaltung GmbH"),
    ],
)
def test_agreement_keeps_the_fuller_name(stated, named_as, merged):
    """id: ADR-0012"""
    envelope = document_envelope(
        letter(signature=(stated,)), named=[named(named_as, "sender")]
    )

    assert envelope.authors == (Party(merged, "", "letter", stated),)
    assert envelope.disputed == frozenset()


@pytest.mark.parametrize(
    ("stated", "named_as"),
    [
        ("A. Schmidt", "Bernd Schmidt"),  # the initial is not his
        ("Muster GmbH", "Muster AG"),
        ("Anna Schmidt", ""),  # an address alone has no name to compare
    ],
)
def test_names_that_do_not_share_their_words_disagree(stated, named_as):
    """id: ADR-0012"""
    sender = NamedInText(named_as, "info@example.test", "sender", "info@example.test")

    envelope = document_envelope(letter(signature=(stated,)), named=[sender])

    assert envelope.disputed == frozenset({"author"})
    assert len(envelope.authors) == 2


def test_with_no_closing_name_every_named_sender_is_an_author_without_dispute():
    """id: ADR-0012"""
    senders = [named("Muster GmbH", "sender"), named("Max Mustermann", "sender")]

    envelope = document_envelope(compose("Liebe Anna,", "Text."), named=senders)

    assert envelope.authors == (
        Party("Muster GmbH", "", "named-in-text", "Muster GmbH"),
        Party("Max Mustermann", "", "named-in-text", "Max Mustermann"),
    )
    assert envelope.disputed == frozenset()


def test_when_one_named_sender_agrees_the_others_are_kept_without_dispute():
    """id: ADR-0012"""
    senders = [
        named("Muster GmbH", "sender"),
        named("Anna Schmidt", "sender", address="a@example.test"),
    ]

    envelope = document_envelope(letter(), named=senders)

    assert envelope.authors == (
        Party("Anna Schmidt", "a@example.test", "letter", "Anna Schmidt"),
        Party("Muster GmbH", "", "named-in-text", "Muster GmbH"),
    )
    assert envelope.disputed == frozenset()


def test_with_neither_cue_nor_named_person_the_fields_are_unknown():
    """id: ADR-0012"""
    envelope = document_envelope("Ein Text ohne Anrede und ohne Gruß.")

    assert envelope == Envelope()


def test_mentioned_people_are_not_authors_or_addressees():
    """id: ADR-0012"""
    mentioned = named("Carla Muster", "mentioned")

    envelope = document_envelope(compose("Text über Frau Muster."), named=[mentioned])

    assert envelope.authors == ()
    assert envelope.addressees == ()


def test_the_same_named_person_twice_is_one_party():
    """id: ADR-0012"""
    twice = [
        named("Bob Beispiel", "sender", quote="Bob"),
        named("Bob Beispiel", "sender", quote="Beispiel"),
    ]

    envelope = document_envelope(compose("Text."), named=twice)

    assert envelope.authors == (Party("Bob Beispiel", "", "named-in-text", "Bob"),)


def test_an_ia_letter_without_an_organisation_line_takes_the_named_sender_who_is_not_the_signer():
    """id: ADR-0012"""
    signature = ("i.A.", "Max Mustermann")
    senders = [named("Muster GmbH", "sender"), named("Max Mustermann", "sender")]

    envelope = document_envelope(letter(signature=signature), named=senders)

    assert envelope.authors == (
        Party("Muster GmbH", "", "named-in-text", "Muster GmbH"),
    )
    assert envelope.signed_by == letter_party("Max Mustermann")
    assert envelope.disputed == frozenset()


def test_an_ia_letter_with_no_organisation_anywhere_keeps_only_the_signer():
    """id: ADR-0012"""
    text = letter(signature=("i.A. Max Mustermann",))

    envelope = document_envelope(text, named=[named("Max Mustermann", "sender")])

    assert envelope.authors == ()
    assert envelope.signed_by == letter_party(
        "Max Mustermann", cue="i.A. Max Mustermann"
    )


def test_an_ia_letter_whose_organisation_line_agrees_with_the_named_sender():
    """id: ADR-0012"""
    signature = ("Muster Hausverwaltung GmbH", "i.A. Max Mustermann")
    senders = [
        named("Muster Hausverwaltung GmbH", "sender", address="info@example.test"),
        named("Max Mustermann", "sender"),
    ]

    envelope = document_envelope(letter(signature=signature), named=senders)

    assert envelope.authors == (
        Party(
            "Muster Hausverwaltung GmbH",
            "info@example.test",
            "letter",
            "Muster Hausverwaltung GmbH",
        ),
    )
    assert envelope.signed_by == letter_party(
        "Max Mustermann", cue="i.A. Max Mustermann"
    )


def test_an_attachment_keeps_who_passed_it_on_and_when():
    """id: ADR-0012"""
    sender = Party(
        "Bob Beispiel",
        "bob@example.test",
        "headers",
        "From: Bob Beispiel <bob@example.test>",
    )
    sent = Moment("2018-06-08T09:15:00+02:00", "second", "headers", "")

    envelope = document_envelope(letter(), passed_on_by=sender, passed_on_at=sent)

    assert envelope.passed_on_by == sender
    assert envelope.passed_on_at == sent
    assert envelope.said_at == day("2018-06-07", "Berlin, 07.06.2018")
    assert envelope.public is False


def test_an_imported_document_has_no_one_passing_it_on():
    """id: ADR-0012"""
    envelope = document_envelope(letter())

    assert envelope.passed_on_by is None
    assert envelope.passed_on_at is None
    assert envelope.authors == (letter_party("Anna Schmidt"),)
    assert envelope.addressees == (
        letter_party("Frau Müller", cue="Sehr geehrte Frau Müller,"),
    )


# ---------------------------------------------------------------------------
# Damage: these run over every document of a real archive
# ---------------------------------------------------------------------------

_NOISE = (
    "aäbcdeéfghijklmnoöpqrsßtuüvwxyzAÄBCDEFGHIJKLMNOÖPQRSTUÜVWXYZ0123456789"
    " .,;:-–—!?()[]<>/\\|\"'„“#*_^\t\n\r\f\x0b\x00€§@&"
    # A soft hyphen, a zero-width space, a byte order mark, a combining diaeresis, a line separator.
    + "".join(map(chr, (0x00AD, 0x200B, 0xFEFF, 0x0308, 0x2028)))
)
_SOURCES = (
    letter(),
    letter(
        signature=(
            "Muster Hausverwaltung GmbH",
            "i.A. Max Mustermann",
            "Sachbearbeiter",
        )
    ),
    letter(
        date_line="Datum: June 7, 2018",
        salutation="Dear Sir or Madam,",
        closing="Kind regards",
    ),
    "<!-- Page 1 (OCR) -->\n| Sehr geehrte Frau Müller ,\n"
    ". Mit freundlichen GrüBen\ni. A.\n\fMax\n",
)


def _damaged_inputs() -> tuple[str, ...]:
    rng = random.Random(40)
    inputs: list[str] = []
    for _ in range(240):
        chars = list(rng.choice(_SOURCES))
        for _ in range(rng.choice((1, 4, 16, 64))):
            position = rng.randrange(len(chars) + 1)
            roll = rng.random()
            if roll < 0.4 or not chars:
                chars.insert(position, rng.choice(_NOISE))
            elif roll < 0.7:
                del chars[min(position, len(chars) - 1)]
            else:
                chars[min(position, len(chars) - 1)] = rng.choice(_NOISE)
        inputs.append("".join(chars))
    for _ in range(60):
        inputs.append("".join(rng.choice(_NOISE) for _ in range(rng.randrange(400))))
    inputs.append("".join(chr(rng.randrange(0x20, 0x2FFF)) for _ in range(2000)))
    inputs.extend(
        [
            "",
            " ",
            "\n" * 5000,
            "x" * 500_000,
            "Liebe Anna,\n" * 3000,
            "Viele Grüße\n" * 3000,
        ]
    )
    return tuple(inputs)


DAMAGED = _damaged_inputs()


def test_damaged_and_random_text_never_raises_and_every_cue_is_in_the_text():
    """id: ADR-0012"""
    people = [
        named("Anna Schmidt", "sender"),
        named("Frau Müller", "recipient"),
        named("", "sender"),
    ]
    for text in DAMAGED:
        cues = letter_cues(text)
        envelope = document_envelope(text, named=people)
        assert isinstance(envelope, Envelope)
        for party in (cues.addressee, cues.author, cues.signed_by):
            if party is not None:
                assert party.name
                assert party.cue in text
        if cues.date is not None:
            assert cues.date.text in text


def test_what_is_not_text_reads_as_no_cues():
    """id: ADR-0012"""
    for value in (None, b"Liebe Anna,", 42):
        assert letter_cues(value) == NO_CUES  # type: ignore[arg-type]
