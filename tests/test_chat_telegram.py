"""Parsing a Telegram HTML export (feature 13).

Parsed with the standard library's HTMLParser, for the reason bug 18 records
about `html_text.py`: a C-extension HTML dependency is a large thing to take
into a project whose premise is local, auditable processing.
"""

from __future__ import annotations

from datetime import datetime

from email_to_disk.acquire.chat.telegram import parse_export, parse_html


def page(*bodies: str) -> str:
    return "<html><body>" + "".join(bodies) + "</body></html>"


def message(stamp: str, sender: str | None, text: str, *, joined=False, service=False, media="") -> str:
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
        [m] = parse_html(page(message("12.03.2024 14:32:11", "Anna", "Passt dir Freitag?")))

        assert m.sent_at == datetime(2024, 3, 12, 14, 32, 11)
        assert m.sender == "Anna"
        assert m.text == "Passt dir Freitag?"

    def test_markup_inside_the_text_does_not_leak(self):
        [m] = parse_html(
            page(message("12.03.2024 14:32:11", "Anna", 'siehe <a href="http://x.test">hier</a> bitte'))
        )

        assert "<a" not in m.text
        assert "hier" in m.text

    def test_a_line_break_survives(self):
        [m] = parse_html(page(message("12.03.2024 14:32:11", "Anna", "eins<br/>zwei")))

        assert m.text == "eins\nzwei"


class TestJoinedMessages:
    def test_a_joined_message_keeps_the_previous_sender(self):
        """Telegram omits from_name when the same person speaks twice in a row.
        Reading that as anonymous would drop the sender from every line of a
        monologue."""
        first, second = parse_html(
            page(
                message("12.03.2024 14:32:11", "Anna", "eins"),
                message("12.03.2024 14:32:40", None, "zwei", joined=True),
            )
        )

        assert first.sender == "Anna"
        assert second.sender == "Anna"

    def test_a_service_note_carries_no_sender(self):
        [m] = parse_html(page(message("12.03.2024 14:00:00", None, "Anna joined", service=True)))

        assert m.is_system_note


class TestMedia:
    def test_a_media_reference_is_recorded_as_an_attachment(self):
        [m] = parse_html(
            page(message("12.03.2024 14:32:11", "Anna", "schau mal", media="photos/photo_1@12-03-2024.jpg"))
        )

        assert m.attachments == ("photos/photo_1@12-03-2024.jpg",)

    def test_an_ordinary_link_is_not_an_attachment(self):
        [m] = parse_html(
            page(message("12.03.2024 14:32:11", "Anna", 'siehe <a href="https://example.test">dort</a>'))
        )

        assert m.attachments == ()


class TestAnExportDirectory:
    def test_pages_are_read_in_numeric_order_not_lexical(self, tmp_path):
        """A plain sort puts messages10 before messages2, which reorders a year
        of conversation and makes every gap measurement between them nonsense."""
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
        (tmp_path / "messages.html").write_text(
            page(
                message("01.01.2024 09:00:00", "Anna", "eins"),
                message("01.01.2024 09:01:00", "Ralf", "zwei"),
            ),
            encoding="utf-8",
        )

        assert parse_export(tmp_path).participants == ("Anna", "Ralf")

    def test_an_empty_directory_is_not_an_error(self, tmp_path):
        assert parse_export(tmp_path).messages == []


def test_a_message_with_no_usable_timestamp_is_skipped():
    """Never fabricated - the same rule the mail exporter follows for a missing
    Date header."""
    broken = (
        '<div class="message default clearfix"><div class="body">'
        '<div class="pull_right date details" title="nonsense">x</div>'
        '<div class="from_name">Anna</div><div class="text">eins</div>'
        "</div></div>"
    )

    assert parse_html(page(broken)) == []
