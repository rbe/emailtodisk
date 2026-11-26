"""Parsing a Telegram HTML export (feature 13).

Parsed with the standard library's HTMLParser, for the reason bug 18 records
about `html_text.py`: a C-extension HTML dependency is a large thing to take
into a project whose premise is local, auditable processing.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from email_to_disk.acquire.chat.telegram import parse_export, parse_html
from tests.fixtures.chat import (
    COVERAGE_SPECS,
    as_messages,
    parse_written,
    write_chat_export,
)

BERLIN = ZoneInfo("Europe/Berlin")


def at(*fields: int) -> datetime:
    """A Berlin wall time. Every stamp below states ``UTC+01:00``, which is
    what Berlin was in March 2024 before the change, so the two are one instant."""
    return datetime(*fields, tzinfo=BERLIN)


def page(*bodies: str) -> str:
    return "<html><body>" + "".join(bodies) + "</body></html>"


def message(
    stamp: str, sender: str | None, text: str, *, joined=False, service=False, media=""
) -> str:
    classes = "message default clearfix" + (" joined" if joined else "")
    if service:
        classes = "message service"
    name = f'<div class="from_name">{sender}</div>' if sender else ""
    link = f'<a class="photo_wrap" href="{media}">Photo</a>' if media else ""
    return (
        f'<div class="{classes}"><div class="body">'
        f'<div class="pull_right date details" title="{stamp} UTC+01:00">x</div>'
        f'{name}<div class="text">{text}</div>{link}'
        f"</div></div>"
    )


class TestOneMessage:
    def test_sender_time_and_text(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(message("12.03.2024 14:32:11", "Anna", "Passt dir Freitag?"))
        )

        assert m.sent_at == at(2024, 3, 12, 14, 32, 11)
        assert m.sender == "Anna"
        assert m.text == "Passt dir Freitag?"

    def test_markup_inside_the_text_does_not_leak(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(
                message(
                    "12.03.2024 14:32:11",
                    "Anna",
                    'siehe <a href="http://x.test">hier</a> bitte',
                )
            )
        )

        assert "<a" not in m.text
        assert "hier" in m.text

    def test_a_line_break_survives(self):
        """id: ADR-0005"""
        [m] = parse_html(page(message("12.03.2024 14:32:11", "Anna", "eins<br/>zwei")))

        assert m.text == "eins\nzwei"

    def test_a_bare_br_is_a_line_break_too(self):
        """Telegram Desktop writes ``<br>``, not ``<br/>``. Only the
        self-closing spelling was read, so "Erste Zeile<br>Zweite Zeile"
        became one run-on line and a quote spanning the break matched
        nothing.

        id: ADR-0005
        """
        [m] = parse_html(
            page(message("12.03.2024 14:32:11", "Anna", "Erste Zeile<br>Zweite Zeile"))
        )

        assert m.text == "Erste Zeile\nZweite Zeile"


def voice_message(stamp: str, href: str, *, ident: str = "message103") -> str:
    """A voice note as Telegram Desktop writes it: media, and no ``div.text``.

    Joined, because the case that bit is the same speaker following a text
    with a voice note. The anchor holds divs of its own (``body``, ``title``)
    which are not the message text and must not be read as it.
    """
    return (
        f'<div class="message default clearfix joined" id="{ident}"><div class="body">'
        f'<div class="pull_right date details" title="{stamp} UTC+01:00">14:41</div>'
        f'<div class="media_wrap clearfix">'
        f'<a class="media clearfix pull_left block_link media_voice_message" href="{href}">'
        f'<div class="fill pull_left"></div><div class="body">'
        f'<div class="title bold">Voice message</div>'
        f'<div class="status details">00:05, 7.6 KB</div>'
        f"</div></a></div>"
        f"</div></div>"
    )


def test_two_text_divs_in_one_message_are_both_kept():
    """With the buffer emptied per message rather than per text div, a second
    text div must neither run into the first nor, as before, replace it.

    id: ADR-0005
    """
    two = (
        '<div class="message default clearfix"><div class="body">'
        '<div class="pull_right date details" title="12.03.2024 14:32:11 UTC+01:00">x</div>'
        '<div class="from_name">Anna</div><div class="text">eins</div><div class="text">zwei</div>'
        "</div></div>"
    )

    [m] = parse_html(page(two))

    assert m.text == "eins\nzwei"


def not_exported(
    stamp: str, kind: str, title: str, *, ident: str = "message104"
) -> str:
    """A media block whose file the export left out: a div, not a link, and
    Telegram's own "Not included" note where the file would have been."""
    return (
        f'<div class="message default clearfix joined" id="{ident}"><div class="body">'
        f'<div class="pull_right date details" title="{stamp} UTC+01:00">14:41</div>'
        f'<div class="media_wrap clearfix">'
        f'<div class="media clearfix pull_left media_{kind}">'
        f'<div class="fill pull_left"></div><div class="body">'
        f'<div class="title bold">{title}</div>'
        f'<div class="description">Not included, change data exporting settings to download.</div>'
        f'<div class="status details">00:05, 7.6 KB</div>'
        f"</div></div></div>"
        f"</div></div>"
    )


class TestAMessageWithoutText:
    def test_a_voice_note_does_not_inherit_the_text_before_it(self):
        """RC1. The text buffer was reset only when a text div opened, so a
        message with none - voice, photo, sticker - was written with the words
        of the message before it: a voice note became a second "Ich zahle
        nichts mehr" that nobody sent. The exported file is its attachment,
        and the text names the kind, so the burst line is not blank.

        id: ADR-0005
        """
        href = "voice_messages/audio_1@12-03-2024_14-41-00.ogg"
        first, second = parse_html(
            page(
                message("12.03.2024 14:40:00", "Anna", "Ich zahle nichts mehr"),
                voice_message("12.03.2024 14:41:00", href),
            )
        )

        assert first.text == "Ich zahle nichts mehr"
        assert second.text == "<voice message>"
        assert second.attachments == (href,)
        assert second.sender == "Anna"
        assert second.sent_at == at(2024, 3, 12, 14, 41)

    def test_a_voice_note_the_export_left_out_is_still_a_message(self):
        """That Anna sent a voice note at 14:41 is a fact whether or not the
        file came with the export. Dropping the message for having no text
        and no file erased it without a word.

        id: ADR-0005
        """
        first, second = parse_html(
            page(
                message("12.03.2024 14:40:00", "Anna", "Ich zahle nichts mehr"),
                not_exported("12.03.2024 14:41:00", "voice_message", "Voice message"),
            )
        )

        assert first.text == "Ich zahle nichts mehr"
        assert second.text == "<voice message, not included in the export>"
        assert second.attachments == ()
        assert (second.sender, second.sent_at) == ("Anna", at(2024, 3, 12, 14, 41))
        assert second.message_id == "message104"

    @pytest.mark.parametrize(
        "kind, title, expected",
        [
            ("photo", "Photo", "<photo, not included in the export>"),
            ("video", "Video file", "<video, not included in the export>"),
            ("file", "File", "<file, not included in the export>"),
            ("audio_file", "Audio file", "<audio file, not included in the export>"),
            # These carry no file to leave out; the kind is the whole record.
            ("location", "Location", "<location>"),
            ("contact", "Anna Beispiel", "<contact>"),
            ("poll", "Poll", "<poll>"),
            # Any other kind is named by its own class, never guessed.
            ("live_location", "Live location", "<live location>"),
        ],
    )
    def test_the_placeholder_names_the_kind_its_class_states(
        self, kind, title, expected
    ):
        """id: ADR-0005"""
        [m] = parse_html(page(not_exported("12.03.2024 14:41:00", kind, title)))

        assert m.text == expected

    def test_an_exported_photo_without_a_caption_says_photo(self):
        """id: ADR-0005"""
        href = "photos/photo_1@12-03-2024_14-39-00.jpg"
        photo = (
            '<div class="message default clearfix"><div class="body">'
            '<div class="pull_right date details" title="12.03.2024 14:39:00 UTC+01:00">x</div>'
            '<div class="from_name">Anna</div>'
            f'<div class="media_wrap clearfix"><a class="photo_wrap clearfix pull_left" href="{href}">'
            '<img class="photo" src="thumb.jpg"/></a></div>'
            "</div></div>"
        )

        [m] = parse_html(page(photo))

        assert (m.text, m.attachments) == ("<photo>", (href,))

    def test_a_caption_is_the_text_and_gets_no_placeholder(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(
                message(
                    "12.03.2024 14:39:00",
                    "Anna",
                    "Rechnung anbei",
                    media="photos/photo_1.jpg",
                )
            )
        )

        assert (m.text, m.attachments) == ("Rechnung anbei", ("photos/photo_1.jpg",))


FORWARDED = (
    '<div class="message default clearfix" id="message102"><div class="body">'
    '<div class="pull_right date details" title="12.03.2024 14:40:00 UTC+01:00">14:40</div>'
    '<div class="from_name">Bob</div>'
    '<div class="forwarded body"><div class="from_name">Carol Example '
    '<span class="date details" title="10.03.2024 08:00:00 UTC+01:00">10.03.2024 08:00:00</span>'
    '</div><div class="text">Ich zahle nichts mehr</div></div>'
    "</div></div>"
)


def forwarded_joined(stamp: str, ident: str) -> str:
    """A forward by whoever spoke last: no outer ``from_name`` at all."""
    return (
        f'<div class="message default clearfix joined" id="{ident}"><div class="body">'
        f'<div class="pull_right date details" title="{stamp} UTC+01:00">x</div>'
        '<div class="forwarded body"><div class="from_name">Carol Example '
        '<span class="date details" title="10.03.2024 08:00:00 UTC+01:00">10.03.2024 08:00:00</span>'
        '</div><div class="text">weitergeleitet</div></div>'
        "</div></div>"
    )


class TestAForwardedMessage:
    def test_the_forwarder_is_the_sender_and_the_author_is_recorded(self):
        """RC2. The nested ``from_name`` of the forwarded body overwrote the
        outer one, so Bob forwarding Carol's words was recorded as Carol
        saying them, at Bob's time, under a name with a date glued on.

        id: ADR-0005
        """
        [m] = parse_html(page(FORWARDED))

        assert m.sender == "Bob"
        assert m.forwarded_from == "Carol Example"
        assert m.text == "Ich zahle nichts mehr"
        assert m.sent_at == at(2024, 3, 12, 14, 40)
        assert m.message_id == "message102"

    def test_the_forwarded_author_is_not_a_participant(self, tmp_path):
        """Carol never spoke in this chat. Participants are ground truth for
        who took part, so a name that only arrived inside a forward is not
        one of them.

        id: ADR-0005
        """
        (tmp_path / "messages.html").write_text(page(FORWARDED), encoding="utf-8")

        assert parse_export(tmp_path).participants == ("Bob",)

    def test_a_joined_forward_keeps_the_previous_sender(self):
        """id: ADR-0005"""
        first, second = parse_html(
            page(
                message("12.03.2024 14:39:00", "Bob", "schau mal"),
                forwarded_joined("12.03.2024 14:40:00", "message102"),
            )
        )

        assert (first.sender, second.sender) == ("Bob", "Bob")
        assert second.forwarded_from == "Carol Example"

    def test_the_next_joined_message_is_still_the_forwarders(self):
        """The joined carry-forward reads the last sender, so an author name
        taken as the sender leaked into every following line of the monologue.

        id: ADR-0005
        """
        _, after = parse_html(
            page(
                FORWARDED,
                message("12.03.2024 14:41:00", None, "Das ist neu", joined=True),
            )
        )

        assert after.sender == "Bob"
        assert after.forwarded_from == ""


def test_every_telegram_coverage_spec_round_trips_exactly(tmp_path):
    """Every field, compared whole. A containment check (``want.text in
    got.text``) is true for an empty expected text, which is exactly the shape
    RC1 took; and the hour alone passes a wrong day.

    id: ADR-0005
    """
    specs = [spec for spec in COVERAGE_SPECS if spec.kind == "telegram"]
    assert any(line.forwarded_from for spec in specs for line in spec.lines)
    assert any(line.missing_media for spec in specs for line in spec.lines)
    assert any("\n" in line.text for spec in specs for line in spec.lines)
    # What a text-less message reads as, stated here rather than recomputed
    # with the parser's own rule. A text-less line missing from this map fails.
    placeholders = {
        "message102": "<voice message>",
        "message105": "<voice message, not included in the export>",
        "message202": "<voice message>",
        "message203": "<audio file>",
        "message204": "<voice message>",
    }

    for spec in specs:
        parsed = parse_written(write_chat_export(tmp_path / spec.name, spec), spec)
        expected = [
            m if m.text else replace(m, text=placeholders[m.message_id])
            for m in as_messages(spec)
        ]

        assert [asdict(m) for m in parsed.messages] == [asdict(m) for m in expected], (
            spec.name
        )


class TestJoinedMessages:
    def test_a_joined_message_keeps_the_previous_sender(self):
        """Telegram omits from_name when the same person speaks twice in a row.
        Reading that as anonymous would drop the sender from every line of a
        monologue.

        id: ADR-0005
        """
        first, second = parse_html(
            page(
                message("12.03.2024 14:32:11", "Anna", "eins"),
                message("12.03.2024 14:32:40", None, "zwei", joined=True),
            )
        )

        assert first.sender == "Anna"
        assert second.sender == "Anna"

    def test_a_service_note_carries_no_sender(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(message("12.03.2024 14:00:00", None, "Anna joined", service=True))
        )

        assert m.is_system_note


class TestMedia:
    def test_a_media_reference_is_recorded_as_an_attachment(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(
                message(
                    "12.03.2024 14:32:11",
                    "Anna",
                    "schau mal",
                    media="photos/photo_1@12-03-2024.jpg",
                )
            )
        )

        assert m.attachments == ("photos/photo_1@12-03-2024.jpg",)

    def test_an_ordinary_link_is_not_an_attachment(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(
                message(
                    "12.03.2024 14:32:11",
                    "Anna",
                    'siehe <a href="https://example.test">dort</a>',
                )
            )
        )

        assert m.attachments == ()


class TestAnExportDirectory:
    def test_pages_are_read_in_numeric_order_not_lexical(self, tmp_path):
        """A plain sort puts messages10 before messages2, which reorders a year
        of conversation and makes every gap measurement between them nonsense.

        id: ADR-0005
        """
        (tmp_path / "messages.html").write_text(
            page(message("01.01.2024 09:00:00", "Anna", "erste")), encoding="utf-8"
        )
        (tmp_path / "messages2.html").write_text(
            page(message("01.02.2024 09:00:00", "Anna", "zweite")), encoding="utf-8"
        )
        (tmp_path / "messages10.html").write_text(
            page(message("01.10.2024 09:00:00", "Anna", "zehnte")), encoding="utf-8"
        )

        conversation = parse_export(tmp_path)

        assert [m.text for m in conversation.messages] == ["erste", "zweite", "zehnte"]

    def test_participants_come_from_the_export_not_the_model(self, tmp_path):
        """id: ADR-0005"""
        (tmp_path / "messages.html").write_text(
            page(
                message("01.01.2024 09:00:00", "Anna", "eins"),
                message("01.01.2024 09:01:00", "Ralf", "zwei"),
            ),
            encoding="utf-8",
        )

        assert parse_export(tmp_path).participants == ("Anna", "Ralf")

    def test_an_empty_directory_is_not_an_error(self, tmp_path):
        """id: ADR-0005"""
        assert parse_export(tmp_path).messages == []


def test_a_message_with_no_usable_timestamp_is_skipped():
    """Never fabricated - the same rule the mail exporter follows for a missing
    Date header.

    id: ADR-0005
    """
    broken = (
        '<div class="message default clearfix"><div class="body">'
        '<div class="pull_right date details" title="nonsense">x</div>'
        '<div class="from_name">Anna</div><div class="text">eins</div>'
        "</div></div>"
    )

    assert parse_html(page(broken)) == []
