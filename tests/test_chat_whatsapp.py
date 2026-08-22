"""Parsing a WhatsApp `_chat.txt` (feature 13).

The format is undocumented and varies by the exporting phone's platform and
locale, so these tests are the specification: each one pins a shape seen in the
wild, and the continuation-line tests pin the failure that would otherwise
truncate every long message in an export to its first line without a word.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from email_to_disk.acquire.chat.whatsapp import parse_chat


def messages(raw: str):
    return parse_chat(raw, name="test").messages


class TestTheShapesInTheWild:
    def test_ios_brackets_and_seconds(self):
        [m] = messages("[12.03.2024, 14:32:11] Anna: Passt dir Freitag?")

        assert m.sent_at == datetime(2024, 3, 12, 14, 32, 11)
        assert m.sender == "Anna"
        assert m.text == "Passt dir Freitag?"

    def test_android_dash_and_no_seconds(self):
        [m] = messages("12.03.2024, 14:32 - Anna: Passt dir Freitag?")

        assert m.sent_at == datetime(2024, 3, 12, 14, 32)
        assert m.sender == "Anna"

    def test_two_digit_year(self):
        [m] = messages("[12.03.24, 14:32:11] Anna: kurz")

        assert m.sent_at.year == 2024

    def test_twelve_hour_clock(self):
        [m] = messages("3/12/2024, 2:32 PM - Anna: afternoon")

        assert m.sent_at.hour == 14

    def test_invisible_marks_do_not_stop_a_line_parsing(self):
        """Exports carry U+200E and narrow no-break spaces around the time. They
        are the difference between a line parsing and a line silently becoming
        part of the message above it."""
        [m] = messages("‎[12.03.2024, 14:32:11] Anna: mit Marken")

        assert m.sender == "Anna"
        assert m.text == "mit Marken"


class TestContinuationLines:
    def test_a_line_without_a_timestamp_continues_the_message_above(self):
        [m] = messages(
            "[12.03.2024, 14:32:11] Anna: Erste Zeile\nzweite Zeile\ndritte Zeile"
        )

        assert m.text == "Erste Zeile\nzweite Zeile\ndritte Zeile"

    def test_a_continuation_does_not_leak_into_the_next_message(self):
        first, second = messages(
            "[12.03.2024, 14:32:11] Anna: eins\nfortsetzung\n"
            "[12.03.2024, 14:35:00] Ralf: zwei"
        )

        assert first.text == "eins\nfortsetzung"
        assert second.text == "zwei"

    def test_text_before_the_first_timestamp_is_dropped(self):
        """There is nothing to attach it to, and inventing a time for it would
        put a fabricated date into the timeline."""
        assert messages("kopfzeile ohne datum\n[12.03.2024, 14:32:11] Anna: eins") == messages(
            "[12.03.2024, 14:32:11] Anna: eins"
        )


class TestSendersAndSystemNotes:
    def test_a_note_with_no_sender_is_kept_as_a_system_note(self):
        """Kept rather than dropped: it carries a timestamp that anchors the
        messages around it, which is what a gap in a conversation is measured
        against."""
        [m] = messages(
            "[12.03.2024, 14:00:00] Nachrichten sind Ende-zu-Ende-verschluesselt."
        )

        assert m.is_system_note
        assert m.sender == ""
        assert "Ende-zu-Ende" in m.text

    def test_a_long_clause_before_a_colon_is_not_a_sender(self):
        """"Du hast diese Gruppe erstellt: Projekt" contains a colon, and
        reading its first clause as a name would invent a participant who never
        existed and put them in the participant list as ground truth."""
        [m] = messages(
            "[12.03.2024, 14:00:00] " + "x" * 70 + ": etwas"
        )

        assert m.sender == ""

    def test_participants_are_everyone_who_spoke_in_order(self):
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
            ("12.03.2024, 14:00 - Anna: IMG-20240312-WA0001.jpg (Datei angehängt)", "IMG-20240312-WA0001.jpg"),
        ],
    )
    def test_an_attachment_reference_is_recorded(self, line, expected):
        [m] = messages(line)

        assert m.attachments == (expected,)

    def test_a_message_with_no_attachment_records_none(self):
        [m] = messages("[12.03.2024, 14:00:00] Anna: nur Text")

        assert m.attachments == ()


def test_an_empty_export_is_not_an_error():
    assert messages("") == []
