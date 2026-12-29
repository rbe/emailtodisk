"""Deterministic, network-free chat export generator.

Writes WhatsApp ``_chat.txt`` and Telegram ``messages.html`` trees of the
shapes the real parsers accept, then (optionally) runs the real importer so a
later stage sees the same ``unit_metadata.json`` production writes.

The coverage matrix is the point: iOS and Android clocks, 12-hour time, group
and 1:1, system notes, media placeholders, Telegram reply edges, forwards,
text-less voice notes and ``<br>`` line breaks. A generator that only emitted
the happy path would leave [L3] unfixed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from email_to_disk.acquire.chat.messages import ChatConversation, ChatMessage
from email_to_disk.acquire.chat.telegram import parse_export
from email_to_disk.acquire.chat.whatsapp import parse_chat
from email_to_disk.archive import time_frame

WhatsAppClock = Literal["ios", "android", "twelve_hour"]

#: The zone every synthetic export's clock shows: the archive's default, so a
#: naive ``ChatLine.sent_at`` is what a phone in Berlin displayed (#32).
EXPORT_ZONE = time_frame.DEFAULT_TIME_ZONE


@dataclass(frozen=True)
class ChatLine:
    """One line of a synthetic export, format-neutral."""

    sent_at: datetime
    sender: str
    text: str
    attachments: tuple[str, ...] = ()
    message_id: str = ""
    reply_to: str = ""
    #: Telegram only: the author of a forwarded message. ``sender`` stays the
    #: person who posted the forward in this chat.
    forwarded_from: str = ""
    #: Telegram only: a media kind as its class names it ("voice_message",
    #: "photo") written as a block whose file the export left out.
    missing_media: str = ""

    @property
    def is_system_note(self) -> bool:
        return not self.sender


@dataclass(frozen=True)
class ChatExportSpec:
    """One conversation export. ``kind`` chooses the bytes on disk."""

    name: str
    kind: Literal["whatsapp", "telegram"]
    lines: tuple[ChatLine, ...]
    clock: WhatsAppClock = "ios"


def _hour12(stamp: datetime) -> str:
    hour = stamp.hour % 12 or 12
    meridiem = "AM" if stamp.hour < 12 else "PM"
    return f"{hour}:{stamp:%M} {meridiem}"


def format_whatsapp_line(line: ChatLine, clock: WhatsAppClock) -> str:
    """One ``_chat.txt`` line in a clock shape the parser is specified against."""
    if clock == "ios":
        prefix = f"[{line.sent_at:%d.%m.%Y, %H:%M:%S}]"
    elif clock == "android":
        prefix = f"{line.sent_at:%d.%m.%Y, %H:%M} -"
    elif clock == "twelve_hour":
        prefix = (
            f"{line.sent_at.month}/{line.sent_at.day}/{line.sent_at.year}, "
            f"{_hour12(line.sent_at)} -"
        )
    else:
        raise ValueError(f"unknown WhatsApp clock {clock!r}")

    body = line.text
    if line.attachments:
        attached = " ".join(f"<angehängt: {name}>" for name in line.attachments)
        body = f"{body} {attached}".strip()
    if line.sender:
        return f"{prefix} {line.sender}: {body}"
    return f"{prefix} {body}"


def write_whatsapp(directory: Path, spec: ChatExportSpec) -> Path:
    """Write ``_chat.txt`` and any media placeholders the lines name."""
    if spec.kind != "whatsapp":
        raise ValueError(f"write_whatsapp got kind={spec.kind!r}")
    directory.mkdir(parents=True, exist_ok=True)
    text = "\n".join(format_whatsapp_line(line, spec.clock) for line in spec.lines)
    (directory / "_chat.txt").write_text(text + "\n", encoding="utf-8")
    for line in spec.lines:
        for name in line.attachments:
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_bytes(b"placeholder")
    return directory


#: What a ``files/`` link is written as an audio file for.
_AUDIO_FILE_SUFFIXES = frozenset({".ogg", ".mp3", ".m4a", ".opus"})


def _telegram_media(name: str) -> str:
    """One media reference, in the markup Telegram uses for its kind.

    A voice note's anchor holds divs of its own (``body``, ``title``); they
    are not message text, and the parser has to walk past them without
    reading them as such.
    """
    if name.startswith("files/") and Path(name).suffix.lower() in _AUDIO_FILE_SUFFIXES:
        # An audio file sent as a file, not recorded in the app: Telegram
        # names its kind "audio file", and the parser writes "<audio file>".
        return (
            f'<div class="media_wrap clearfix">'
            f'<a class="media clearfix pull_left block_link media_audio_file" href="{name}">'
            f'<div class="fill pull_left"></div><div class="body">'
            f'<div class="title bold">{Path(name).name}</div>'
            f'<div class="status details">00:42, 310.2 KB</div>'
            f"</div></a></div>"
        )
    if name.startswith("voice_messages/"):
        return (
            f'<div class="media_wrap clearfix">'
            f'<a class="media clearfix pull_left block_link media_voice_message" href="{name}">'
            f'<div class="fill pull_left"></div><div class="body">'
            f'<div class="title bold">Voice message</div>'
            f'<div class="status details">00:05, 7.6 KB</div>'
            f"</div></a></div>"
        )
    return f'<a class="photo_wrap" href="{name}">Photo</a>'


def _telegram_stamp(moment: datetime) -> str:
    """A Telegram ``title``: the wall clock, and the offset the zone had then.

    Telegram states it, so a fixture that wrote ``UTC+01:00`` on a summer
    date would be describing a phone that does not exist.
    """
    aware = time_frame.read_in(moment, EXPORT_ZONE)
    return f"{moment:%d.%m.%Y %H:%M:%S} UTC{time_frame.offset_text(aware)}"


def _telegram_message(line: ChatLine, *, joined: bool) -> str:
    classes = "message default clearfix" + (" joined" if joined else "")
    if line.is_system_note:
        classes = "message service"
    name = (
        ""
        if joined or line.is_system_note
        else f'<div class="from_name">{line.sender}</div>'
    )
    reply = (
        f'<div class="reply_to details">In reply to '
        f'<a href="#go_to_{line.reply_to}" onclick="return GoToMessage(1)">this message</a></div>'
        if line.reply_to
        else ""
    )
    media = "".join(_telegram_media(ref) for ref in line.attachments)
    if line.missing_media:
        # Not a link: Telegram writes a div, and a note where the file would be.
        title = line.missing_media.replace("_", " ").capitalize()
        media += (
            f'<div class="media_wrap clearfix">'
            f'<div class="media clearfix pull_left media_{line.missing_media}">'
            f'<div class="fill pull_left"></div><div class="body">'
            f'<div class="title bold">{title}</div>'
            f'<div class="description">Not included, change data exporting settings to download.</div>'
            f"</div></div></div>"
        )
    ident = f' id="{line.message_id}"' if line.message_id else ""
    stamp = _telegram_stamp(line.sent_at)
    # Telegram writes a bare <br> for a line break, and no text div at all for
    # a message that is only media - the two shapes RC1 and RC3 were about.
    text = (
        f'<div class="text">{line.text.replace(chr(10), "<br>")}</div>'
        if line.text
        else ""
    )
    if line.forwarded_from:
        # The author sits in a second from_name inside the forwarded body, with
        # the original date as a span glued to the name.
        original = line.sent_at - timedelta(days=2)
        text = (
            f'<div class="forwarded body"><div class="from_name">{line.forwarded_from} '
            f'<span class="date details" title="{_telegram_stamp(original)}">'
            f"{original:%d.%m.%Y %H:%M:%S}</span></div>{text}</div>"
        )
    return (
        f'<div class="{classes}"{ident}><div class="body">'
        f'<div class="pull_right date details" title="{stamp}">x</div>'
        f"{name}{reply}{text}{media}"
        f"</div></div>"
    )


def write_telegram(directory: Path, spec: ChatExportSpec) -> Path:
    """Write ``messages.html`` and any media placeholders the lines name."""
    if spec.kind != "telegram":
        raise ValueError(f"write_telegram got kind={spec.kind!r}")
    directory.mkdir(parents=True, exist_ok=True)
    chunks: list[str] = []
    last_sender = ""
    for line in spec.lines:
        joined = (
            bool(line.sender) and line.sender == last_sender and not line.is_system_note
        )
        chunks.append(_telegram_message(line, joined=joined))
        if line.sender:
            last_sender = line.sender
    (directory / "messages.html").write_text(
        "<html><body>" + "".join(chunks) + "</body></html>\n", encoding="utf-8"
    )
    for line in spec.lines:
        for name in line.attachments:
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_bytes(b"placeholder")
    return directory


def write_chat_export(directory: Path, spec: ChatExportSpec) -> Path:
    if spec.kind == "whatsapp":
        return write_whatsapp(directory, spec)
    if spec.kind == "telegram":
        return write_telegram(directory, spec)
    raise ValueError(f"unknown chat kind {spec.kind!r}")


def parse_written(directory: Path, spec: ChatExportSpec) -> ChatConversation:
    """Round-trip through the production parser, not a second reader."""
    if spec.kind == "whatsapp":
        return parse_chat(
            (directory / "_chat.txt").read_text(encoding="utf-8"), name=spec.name
        )
    conversation = parse_export(directory)
    conversation.name = spec.name
    return conversation


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2024, 3, day, hour, minute)


def ios_one_to_one() -> ChatExportSpec:
    start = _at(12, 9)
    return ChatExportSpec(
        name="WhatsApp mit Anna",
        kind="whatsapp",
        clock="ios",
        lines=(
            ChatLine(start, "Anna", "Passt dir Freitag?"),
            ChatLine(start + timedelta(minutes=4), "Ralf", "Ja, nach 14 Uhr."),
        ),
    )


def android_group() -> ChatExportSpec:
    start = _at(12, 10)
    return ChatExportSpec(
        name="Projektgruppe",
        kind="whatsapp",
        clock="android",
        lines=(
            ChatLine(start, "Anna", "Wer kommt zum Jour fixe?"),
            ChatLine(start + timedelta(minutes=3), "Ralf", "Ich."),
            ChatLine(start + timedelta(minutes=6), "Sabine", "Ich auch."),
        ),
    )


def twelve_hour_one_to_one() -> ChatExportSpec:
    # The 13th, not the 12th: "3/13/2024" can only be month-first, so the file
    # states its own date order. A US export whose every day is 12 or less
    # cannot, and is refused without --date-order (RC4) - that case is pinned
    # in test_chat_whatsapp.py rather than hidden in the coverage matrix.
    start = datetime(2024, 3, 13, 14, 32)
    return ChatExportSpec(
        name="Afternoon chat",
        kind="whatsapp",
        clock="twelve_hour",
        lines=(
            ChatLine(start, "Anna", "afternoon"),
            ChatLine(start + timedelta(minutes=5), "Ralf", "noted"),
        ),
    )


def whatsapp_system_and_media() -> ChatExportSpec:
    start = _at(12, 14)
    return ChatExportSpec(
        name="Gruppe mit Hinweis",
        kind="whatsapp",
        clock="ios",
        lines=(
            ChatLine(start, "", "Nachrichten sind Ende-zu-Ende-verschluesselt."),
            ChatLine(
                start + timedelta(minutes=1),
                "Anna",
                "schau mal",
                attachments=("IMG-0001.jpg",),
            ),
            ChatLine(start + timedelta(minutes=2), "Ralf", "gesehen"),
        ),
    )


def telegram_one_to_one_with_replies() -> ChatExportSpec:
    start = _at(12, 14, 32)
    return ChatExportSpec(
        name="Telegram mit Anna",
        kind="telegram",
        lines=(
            ChatLine(start, "Anna", "Passt dir Freitag?", message_id="message10"),
            ChatLine(
                start + timedelta(minutes=3),
                "Ralf",
                "Ja, nach 14 Uhr.",
                message_id="message11",
                reply_to="message10",
            ),
        ),
    )


def telegram_group_with_service_and_media() -> ChatExportSpec:
    start = _at(12, 15)
    return ChatExportSpec(
        name="Telegram Gruppe",
        kind="telegram",
        lines=(
            ChatLine(start, "", "Anna joined", message_id="message1"),
            ChatLine(
                start + timedelta(minutes=1),
                "Anna",
                "schau mal",
                message_id="message2",
                attachments=("photos/photo_1.jpg",),
            ),
            ChatLine(start + timedelta(minutes=2), "Ralf", "ok", message_id="message3"),
            ChatLine(
                start + timedelta(minutes=3),
                "Sabine",
                "danke",
                message_id="message4",
                reply_to="message2",
            ),
        ),
    )


def telegram_forward_voice_and_line_break() -> ChatExportSpec:
    """The three Telegram shapes the audit found misread (RC1-RC3), and one more.

    A voice note straight after a text (no ``div.text``: it inherited the
    text), a forward (the author's nested ``from_name`` replaced the
    forwarder), a message with a bare ``<br>`` (the break was lost), and a
    voice note whose file the export left out (once dropped as empty).
    """
    start = _at(12, 14, 40)
    return ChatExportSpec(
        name="Telegram Weiterleitung",
        kind="telegram",
        lines=(
            ChatLine(start, "Anna", "Ich zahle nichts mehr", message_id="message101"),
            ChatLine(
                start + timedelta(minutes=1),
                "Anna",
                "",
                message_id="message102",
                # The name a real export gives a voice note: its stamp in it.
                attachments=("voice_messages/audio_1@12-03-2024_14-41-00.ogg",),
            ),
            ChatLine(
                start + timedelta(minutes=2),
                "Bob",
                "Das hat Carol geschrieben",
                message_id="message103",
                forwarded_from="Carol Example",
            ),
            ChatLine(
                start + timedelta(minutes=3),
                "Bob",
                "Erste Zeile\nZweite Zeile",
                message_id="message104",
            ),
            ChatLine(
                start + timedelta(minutes=4),
                "Bob",
                "",
                message_id="message105",
                missing_media="voice_message",
            ),
        ),
    )


#: The WhatsApp voice note's file, as an iPhone export names it.
WHATSAPP_VOICE_FILE = "00000012-AUDIO-2024-03-12-14-41-00.opus"


def whatsapp_voice_note() -> ChatExportSpec:
    """A WhatsApp voice note: a line with no words of its own, only the marker.

    Every other WhatsApp spec attaches a picture or nothing, and a voice note
    is the file whose line feature 42 has to find again.
    """
    start = _at(12, 14, 40)
    return ChatExportSpec(
        name="WhatsApp Sprachnachricht",
        kind="whatsapp",
        clock="ios",
        lines=(
            ChatLine(start, "Anna", "Ich sprech dir das kurz drauf"),
            ChatLine(
                start + timedelta(minutes=1),
                "Anna",
                "",
                attachments=(WHATSAPP_VOICE_FILE,),
            ),
            ChatLine(start + timedelta(minutes=2), "Ralf", "Hör ich mir an"),
        ),
    )


def telegram_voice_notes() -> ChatExportSpec:
    """A forwarded voice note, an audio file sent as a file, and one more voice note.

    The forward is passed on by Bob and was recorded by Carol. The ``.ogg``
    under ``files/`` is what Telegram writes ``<audio file>`` for, not a voice
    note. The last voice note's file is one a test can delete, to leave its
    line beside the audio file with nothing of its own.
    """
    start = _at(12, 15, 1)
    return ChatExportSpec(
        name="Telegram Sprachnachrichten",
        kind="telegram",
        lines=(
            ChatLine(start, "Anna", "Hör dir das an", message_id="message201"),
            ChatLine(
                start + timedelta(minutes=1),
                "Bob",
                "",
                message_id="message202",
                attachments=("voice_messages/audio_2@12-03-2024_15-02-00.ogg",),
                forwarded_from="Carol Example",
            ),
            ChatLine(
                start + timedelta(minutes=2),
                "Anna",
                "",
                message_id="message203",
                attachments=("files/aufnahme.ogg",),
            ),
            ChatLine(
                start + timedelta(minutes=3),
                "Anna",
                "",
                message_id="message204",
                attachments=("voice_messages/audio_3@12-03-2024_15-04-00.ogg",),
            ),
        ),
    )


COVERAGE_SPECS: tuple[ChatExportSpec, ...] = (
    ios_one_to_one(),
    android_group(),
    twelve_hour_one_to_one(),
    whatsapp_system_and_media(),
    whatsapp_voice_note(),
    telegram_one_to_one_with_replies(),
    telegram_group_with_service_and_media(),
    telegram_forward_voice_and_line_break(),
    telegram_voice_notes(),
)


def as_messages(spec: ChatExportSpec) -> tuple[ChatMessage, ...]:
    return tuple(
        ChatMessage(
            sent_at=time_frame.read_in(line.sent_at, EXPORT_ZONE),
            sender=line.sender,
            text=line.text,
            attachments=line.attachments,
            message_id=line.message_id,
            reply_to=line.reply_to,
            forwarded_from=line.forwarded_from,
            # Telegram's title and WhatsApp's iOS clock state the second; the others do not.
            second_stated=spec.kind == "telegram" or spec.clock == "ios",
        )
        for line in spec.lines
    )


def conversation_from_spec(spec: ChatExportSpec) -> ChatConversation:
    conversation = ChatConversation(name=spec.name, platform=spec.kind)
    conversation.messages.extend(as_messages(spec))
    return conversation


def fact_whatsapp_request() -> ChatExportSpec:
    """Chat-shaped twin of the mail ``explicit_request`` fixture."""
    start = datetime(2024, 2, 5, 10, 15)
    return ChatExportSpec(
        name="Chat_Unterlagen",
        kind="whatsapp",
        clock="ios",
        lines=(
            ChatLine(
                start,
                "Sabine Vogt",
                "bitte senden Sie mir bis zum 12.02.2024 die unterschriebene "
                "Einverstaendniserklaerung zurueck.",
            ),
            ChatLine(
                start + timedelta(minutes=8),
                "Sabine Vogt",
                "Die Widerspruchsfrist gegen den Bescheid laeuft unabhaengig davon "
                "am 29.02.2024 ab.",
            ),
        ),
    )


def fact_telegram_payment() -> ChatExportSpec:
    """Chat-shaped twin of the mail ``amounts_and_currencies`` fixture."""
    start = datetime(2024, 2, 14, 9, 20)
    return ChatExportSpec(
        name="Chat_Kostenaufstellung",
        kind="telegram",
        lines=(
            ChatLine(
                start,
                "Buchhaltung",
                "die Rechnung 8842 ueber 12.480,75 EUR ist am 01.03.2024 faellig.",
                message_id="message20",
            ),
            ChatLine(
                start + timedelta(minutes=4),
                "Buchhaltung",
                "Die Zusatzleistung wurde mit 950,00 CHF berechnet. "
                "Fuer die Nachbestellung liegt noch kein Betrag vor.",
                message_id="message21",
            ),
        ),
    )


def fact_private_chat() -> ChatExportSpec:
    """A private chat with a promise and a denial, and nothing about business."""
    start = datetime(2024, 4, 6, 19, 5)
    return ChatExportSpec(
        name="Chat_Wochenende",
        kind="whatsapp",
        clock="ios",
        lines=(
            ChatLine(
                start,
                "Miriam",
                "Ich hole die Kinder am Samstag um 10 Uhr ab, versprochen.",
            ),
            ChatLine(
                start + timedelta(minutes=3),
                "Jonas",
                "Das stimmt nicht, dass ich dir das Auto zugesagt habe. "
                "Das habe ich nie gesagt.",
            ),
        ),
    )


FACT_SPECS: tuple[ChatExportSpec, ...] = (
    fact_whatsapp_request(),
    fact_telegram_payment(),
    fact_private_chat(),
)
