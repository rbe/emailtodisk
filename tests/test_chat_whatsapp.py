"""Parsing a WhatsApp `_chat.txt` (feature 13).

The format is undocumented and varies by the exporting phone's platform and
locale, so these tests are the specification: each one pins a shape seen in the
wild, and the continuation-line tests pin the failure that would otherwise
truncate every long message in an export to its first line without a word.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from email_to_disk.acquire.chat.whatsapp import DateOrderError, parse_chat
from tests.fixtures.chat import (
    COVERAGE_SPECS,
    as_messages,
    parse_written,
    write_chat_export,
)


#: The zone a file is read in when nobody says otherwise: the archive's default.
BERLIN = ZoneInfo("Europe/Berlin")


def at(*fields: int) -> datetime:
    """A time as the exporting phone showed it, in the zone it is read in."""
    return datetime(*fields, tzinfo=BERLIN)


def messages(raw: str, date_order: str | None = None):
    return parse_chat(raw, name="test", date_order=date_order).messages


class TestTheShapesInTheWild:
    def test_ios_brackets_and_seconds(self):
        """id: ADR-0005"""
        [m] = messages("[12.03.2024, 14:32:11] Anna: Passt dir Freitag?")

        assert m.sent_at == at(2024, 3, 12, 14, 32, 11)
        assert m.sender == "Anna"
        assert m.text == "Passt dir Freitag?"

    def test_android_dash_and_no_seconds(self):
        """id: ADR-0005"""
        [m] = messages("12.03.2024, 14:32 - Anna: Passt dir Freitag?")

        assert m.sent_at == at(2024, 3, 12, 14, 32)
        assert m.sender == "Anna"

    def test_two_digit_year(self):
        """id: ADR-0005"""
        [m] = messages("[12.03.24, 14:32:11] Anna: kurz")

        assert m.sent_at.year == 2024

    def test_twelve_hour_clock(self):
        """The whole stamp, not the hour: the hour alone passes a day/month
        swap, which is how RC4 went unseen. 3/12 never says which order it is
        in, so the order is stated here as an operator would.

        id: ADR-0005
        """
        [m] = messages("3/12/2024, 2:32 PM - Anna: afternoon", date_order="mdy")

        assert m.sent_at == at(2024, 3, 12, 14, 32)

    @pytest.mark.parametrize(
        "clock, expected",
        [
            ("12:05 AM", at(2024, 3, 13, 0, 5)),
            ("12:05 PM", at(2024, 3, 13, 12, 5)),
            ("11:59 PM", at(2024, 3, 13, 23, 59)),
            ("9:05 a.m.", at(2024, 3, 13, 9, 5)),
        ],
    )
    def test_twelve_hour_edges(self, clock, expected):
        """id: ADR-0005"""
        [m] = messages(f"3/13/24, {clock} - Anna: x")

        assert m.sent_at == expected

    @pytest.mark.parametrize(
        "line, expected",
        [
            # Every shape the parser accepted before RC5 tightened the header,
            # and still must.
            ("[12.03.24, 14:32:11] Anna: x", at(2024, 3, 12, 14, 32, 11)),
            ("[12.03.24, 14:32] Anna: x", at(2024, 3, 12, 14, 32)),
            ("[12.03.24 14:32:11] Anna: x", at(2024, 3, 12, 14, 32, 11)),
            ("[12.03.24, 14:32:11] - Anna: x", at(2024, 3, 12, 14, 32, 11)),
            ("[3/13/24, 2:32:11 PM] Anna: x", at(2024, 3, 13, 14, 32, 11)),
            ("[3/13/24, 2:32:11 PM] Anna: x", at(2024, 3, 13, 14, 32, 11)),
            ("12.03.24, 14:32 - Anna: x", at(2024, 3, 12, 14, 32)),
            ("12.03.2024, 14:32 - Anna: x", at(2024, 3, 12, 14, 32)),
            ("12.03.24 14:32 - Anna: x", at(2024, 3, 12, 14, 32)),
            ("3/13/24, 2:32 PM - Anna: x", at(2024, 3, 13, 14, 32)),
            ("13/3/24, 14:32 - Anna: x", at(2024, 3, 13, 14, 32)),
            ("2024-03-12, 14:32 - Anna: x", at(2024, 3, 12, 14, 32)),
        ],
    )
    def test_every_accepted_shape_is_still_accepted(self, line, expected):
        """id: ADR-0005"""
        [m] = messages(line)

        assert (m.sent_at, m.sender, m.text) == (expected, "Anna", "x")

    def test_a_dashed_date_is_day_first(self):
        """Some locales write ``31-12-2019 23:59 - Anna`` with no comma. That
        shape had no format at all, so every line was read as a continuation
        of nothing and the export imported empty.

        id: ADR-0005
        """
        [m] = messages("31-12-2019 23:59 - Anna: Frohes Neues")

        assert m.sent_at == at(2019, 12, 31, 23, 59)

    def test_invisible_marks_do_not_stop_a_line_parsing(self):
        """Exports carry U+200E and narrow no-break spaces around the time. They
        are the difference between a line parsing and a line silently becoming
        part of the message above it.

        id: ADR-0005
        """
        [m] = messages("‎[12.03.2024, 14:32:11] Anna: mit Marken")

        assert m.sender == "Anna"
        assert m.text == "mit Marken"


class TestContinuationLines:
    def test_a_line_without_a_timestamp_continues_the_message_above(self):
        """id: ADR-0005"""
        [m] = messages(
            "[12.03.2024, 14:32:11] Anna: Erste Zeile\nzweite Zeile\ndritte Zeile"
        )

        assert m.text == "Erste Zeile\nzweite Zeile\ndritte Zeile"

    def test_a_continuation_does_not_leak_into_the_next_message(self):
        """id: ADR-0005"""
        first, second = messages(
            "[12.03.2024, 14:32:11] Anna: eins\nfortsetzung\n"
            "[12.03.2024, 14:35:00] Ralf: zwei"
        )

        assert first.text == "eins\nfortsetzung"
        assert second.text == "zwei"

    def test_text_before_the_first_timestamp_is_dropped(self):
        """There is nothing to attach it to, and inventing a time for it would
        put a fabricated date into the timeline.

        id: ADR-0005
        """
        assert messages(
            "kopfzeile ohne datum\n[12.03.2024, 14:32:11] Anna: eins"
        ) == messages("[12.03.2024, 14:32:11] Anna: eins")

    def test_a_date_like_line_inside_a_message_is_not_a_new_message(self):
        """RC5. Brackets, comma and dash were all optional, so a pasted list of
        appointments became sender-less messages at those dates, and the lines
        after them attached to the fakes instead of to Anna.

        id: ADR-0005
        """
        first, second = messages(
            "12.03.24, 14:32 - Anna: Termine:\n"
            "15.03.24 10:00 Zahnarzt\n"
            "20.03.24 08:30 Treffen\n"
            "Bitte bestaetigen\n"
            "12.03.24, 14:40 - Bob: ok\n"
        )

        assert (first.sender, first.sent_at) == ("Anna", at(2024, 3, 12, 14, 32))
        assert (
            first.text
            == "Termine:\n15.03.24 10:00 Zahnarzt\n20.03.24 08:30 Treffen\nBitte bestaetigen"
        )
        assert (second.sender, second.text) == ("Bob", "ok")

    @pytest.mark.parametrize(
        "pasted",
        [
            "15.03.24 10:00 Zahnarzt",
            "15.03.24, 10:00 Zahnarzt",
            "15.03.24 10:00: Zahnarzt",
            "[15.03.24, 10:00 Zahnarzt",
            "15.03.24, 10:00 -Zahnarzt",
            "3/15/24 10:00 AM Zahnarzt",
        ],
    )
    def test_a_pasted_date_without_the_full_header_shape_continues(self, pasted):
        """id: ADR-0005"""
        [m] = messages(f"[12.03.24, 14:32:11] Anna: Termine:\n{pasted}")

        assert m.text == f"Termine:\n{pasted}"


class TestTheDateOrderIsAFileProperty:
    """RC4. Day and month order used to be decided line by line - day-first,
    and month-first when that failed - so one US export read ``1/3/24`` as
    1 March and ``1/13/24`` as 13 January. The order is the phone's locale, one
    per export, so it is decided once per file from the lines that state it.
    """

    US = "1/3/24, 9:05 AM - Anna: erste\n1/13/24, 9:06 AM - Bob: zweite\n3/4/24, 10:00 PM - Anna: dritte\n"

    def test_a_us_export_is_read_month_first_throughout(self):
        """id: ADR-0005"""
        stamps = [m.sent_at for m in messages(self.US)]

        assert stamps == [
            at(2024, 1, 3, 9, 5),
            at(2024, 1, 13, 9, 6),
            at(2024, 3, 4, 22, 0),
        ]

    def test_a_day_first_slash_export_is_read_day_first_throughout(self):
        """id: ADR-0005"""
        raw = "3/1/24, 09:05 - Anna: erste\n13/1/24, 09:06 - Bob: zweite\n4/3/24, 22:00 - Anna: dritte\n"

        assert [m.sent_at for m in messages(raw)] == [
            at(2024, 1, 3, 9, 5),
            at(2024, 1, 13, 9, 6),
            at(2024, 3, 4, 22, 0),
        ]

    def test_a_file_that_reads_both_ways_is_refused_naming_a_line_of_each(self):
        """id: ADR-0005"""
        raw = "13/1/24, 09:05 - Anna: tag zuerst\n1/14/24, 09:06 - Bob: monat zuerst\n"

        with pytest.raises(DateOrderError) as refused:
            messages(raw)

        assert "13/1/24, 09:05 - Anna: tag zuerst" in str(refused.value)
        assert "1/14/24, 09:06 - Bob: monat zuerst" in str(refused.value)

    def test_a_file_that_never_says_is_refused_and_names_the_flag(self):
        """id: ADR-0005"""
        raw = "1/3/24, 9:05 AM - Anna: erste\n3/4/24, 10:00 PM - Anna: dritte\n"

        with pytest.raises(DateOrderError) as refused:
            messages(raw)

        assert "--date-order" in str(refused.value)
        assert "1/3/24, 9:05 AM - Anna: erste" in str(refused.value)

    @pytest.mark.parametrize(
        "order, expected",
        [("mdy", at(2024, 1, 3, 9, 5)), ("dmy", at(2024, 3, 1, 9, 5))],
    )
    def test_the_operator_can_state_the_order_a_file_cannot(self, order, expected):
        """id: ADR-0005"""
        [m, _] = messages(
            "1/3/24, 9:05 AM - Anna: erste\n3/4/24, 10:00 PM - Anna: dritte\n", order
        )

        assert m.sent_at == expected

    def test_a_stated_order_the_file_contradicts_is_refused(self):
        """id: ADR-0005"""
        with pytest.raises(DateOrderError) as refused:
            messages("13/1/24, 09:05 - Anna: tag zuerst\n", date_order="mdy")

        assert "13/1/24, 09:05 - Anna: tag zuerst" in str(refused.value)

    def test_dotted_dates_are_day_first_whatever_was_stated(self):
        """A dotted date is the German layout and has one reading. The flag is
        about slash dates and must not reorder anything else.

        id: ADR-0005
        """
        [m] = messages("[03.04.24, 08:00:00] Anna: april", date_order="mdy")

        assert m.sent_at == at(2024, 4, 3, 8, 0)

    def test_a_german_export_reads_exactly_as_before(self):
        """Byte-identical to the stamps the per-line parser produced for the
        same bytes (recorded from it before RC4 changed anything). A German
        export needs no flag and must not move.

        id: ADR-0005
        """
        raw = (
            "[12.03.24, 14:32:11] Anna: kurz\n"
            "[12.03.2024, 14:33:00] Ralf: lang\n"
            "zweite Zeile\n"
            "12.03.24, 14:40 - Anna: android\n"
            "12.03.2024, 23:59 - Ralf: spaet\n"
            "[01.02.24, 09:05:07] Anna: februar\n"
            "‎[03.04.24, 08:00:00] Ralf: april\n"
            "[05.06.24, 7:05:00] Anna: einstellige Stunde\n"
            "13.12.23, 00:00 - Ralf: mitternacht\n"
            "[12.03.24, 14:32:11] Nachrichten sind Ende-zu-Ende-verschluesselt.\n"
        )

        # The wall clocks are the export's, digit for digit; the offsets are
        # the ones Berlin had on each day (#32), summer time included. Since
        # bug 116 they come back in time order, the two at 14:32:11 in the
        # order the file gives them; every stamp is the one recorded before.
        assert [(m.sent_at.isoformat(), m.sender, m.text) for m in messages(raw)] == [
            ("2023-12-13T00:00:00+01:00", "Ralf", "mitternacht"),
            ("2024-02-01T09:05:07+01:00", "Anna", "februar"),
            ("2024-03-12T14:32:11+01:00", "Anna", "kurz"),
            (
                "2024-03-12T14:32:11+01:00",
                "",
                "Nachrichten sind Ende-zu-Ende-verschluesselt.",
            ),
            ("2024-03-12T14:33:00+01:00", "Ralf", "lang\nzweite Zeile"),
            ("2024-03-12T14:40:00+01:00", "Anna", "android"),
            ("2024-03-12T23:59:00+01:00", "Ralf", "spaet"),
            ("2024-04-03T08:00:00+02:00", "Ralf", "april"),
            ("2024-06-05T07:05:00+02:00", "Anna", "einstellige Stunde"),
        ]

    def test_a_date_like_continuation_is_not_evidence(self):
        """Only header lines say what the phone's locale was. A pasted "1/13"
        inside a message is somebody's text, and must neither decide the
        order nor contradict it.

        id: ADR-0005
        """
        raw = "3/13/24, 9:05 AM - Anna: Termine\n14/1/24 10:00 Treffen\n"

        [m] = messages(raw)

        assert m.sent_at == at(2024, 3, 13, 9, 5)
        assert m.text == "Termine\n14/1/24 10:00 Treffen"


def test_every_whatsapp_coverage_spec_round_trips_exactly(tmp_path):
    """Every field, compared whole: the hour alone passes a day/month swap.

    id: ADR-0005
    """
    specs = [spec for spec in COVERAGE_SPECS if spec.kind == "whatsapp"]
    assert {spec.clock for spec in specs} == {"ios", "android", "twelve_hour"}

    for spec in specs:
        parsed = parse_written(write_chat_export(tmp_path / spec.name, spec), spec)
        # The attachment marker stays in the text as the export wrote it; the
        # parser records the name beside it and removes nothing.
        expected = [
            replace(
                m,
                text=" ".join(
                    [m.text, *(f"<angehängt: {a}>" for a in m.attachments)]
                ).strip(),
            )
            for m in as_messages(spec)
        ]

        assert [asdict(m) for m in parsed.messages] == [asdict(m) for m in expected], (
            spec.name
        )


class TestSendersAndSystemNotes:
    def test_a_note_with_no_sender_is_kept_as_a_system_note(self):
        """Kept rather than dropped: it carries a timestamp that anchors the
        messages around it, which is what a gap in a conversation is measured
        against.

        id: ADR-0005
        """
        [m] = messages(
            "[12.03.2024, 14:00:00] Nachrichten sind Ende-zu-Ende-verschluesselt."
        )

        assert m.is_system_note
        assert m.sender == ""
        assert "Ende-zu-Ende" in m.text

    def test_a_long_clause_before_a_colon_is_not_a_sender(self):
        """ "Du hast diese Gruppe erstellt: Projekt" contains a colon, and
        reading its first clause as a name would invent a participant who never
        existed and put them in the participant list as ground truth.

        id: ADR-0005
        """
        [m] = messages("[12.03.2024, 14:00:00] " + "x" * 70 + ": etwas")

        assert m.sender == ""

    def test_participants_are_everyone_who_spoke_in_order(self):
        """id: ADR-0005"""
        chat = parse_chat(
            "[12.03.2024, 14:00:00] Anna: eins\n"
            "[12.03.2024, 14:01:00] Ralf: zwei\n"
            "[12.03.2024, 14:02:00] Anna: drei\n"
            "[12.03.2024, 14:03:00] Systemhinweis ohne Absender",
            name="test",
        )

        assert chat.participants == ("Anna", "Ralf")


class TestAttachments:
    @pytest.mark.parametrize(
        "line, expected",
        [
            ("[12.03.2024, 14:00:00] Anna: <angehängt: IMG-0001.jpg>", "IMG-0001.jpg"),
            ("[12.03.2024, 14:00:00] Anna: <attached: doc.pdf>", "doc.pdf"),
            (
                "12.03.2024, 14:00 - Anna: IMG-20240312-WA0001.jpg (Datei angehängt)",
                "IMG-20240312-WA0001.jpg",
            ),
        ],
    )
    def test_an_attachment_reference_is_recorded(self, line, expected):
        """id: ADR-0005"""
        [m] = messages(line)

        assert m.attachments == (expected,)

    def test_a_message_with_no_attachment_records_none(self):
        """id: ADR-0005"""
        [m] = messages("[12.03.2024, 14:00:00] Anna: nur Text")

        assert m.attachments == ()


def test_an_empty_export_is_not_an_error():
    """id: ADR-0005"""
    assert messages("") == []
