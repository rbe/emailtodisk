"""WhatsApp `_chat.txt` exports.

The format is line-based and undocumented, and it varies by the exporting
phone's platform and locale rather than by any version number - so the parser
recognises a *shape* rather than a format, and refuses a line it cannot date.

The two shapes in the wild:

    [12.03.24, 14:32:11] Anna: Nachricht        (iOS: brackets, seconds)
    12.03.24, 14:32 - Anna: Nachricht           (Android: no brackets, dash)

with the date itself being ``d.m.y``, ``d/m/y`` or ``m/d/y`` depending on
locale, and the time optionally carrying ``AM``/``PM``. Exports also contain
invisible marks - U+200E and narrow no-break spaces around the time - which are
stripped before anything is matched, because they are the difference between a
line parsing and a line silently becoming part of the previous message.

**A line that does not start with a timestamp is a continuation** of the message
above it. That is how multi-line messages survive, and getting it wrong is the
failure that quietly truncates every long message in an export to its first
line.
"""

from __future__ import annotations

from datetime import datetime
import re

from email_to_disk.acquire.chat.messages import ChatMessage, ChatConversation

#: Marks an export inserts that carry no information and confuse matching.
_INVISIBLE = dict.fromkeys(map(ord, "‎‏‪‬﻿"), None)

_HEADER = re.compile(
    r"""^\[?                      # iOS wraps the stamp in brackets
        (?P<date>\d{1,4}[./-]\d{1,2}[./-]\d{2,4})
        ,?\s+
        (?P<time>\d{1,2}:\d{2}(?::\d{2})?)
        \s*(?P<meridiem>[APap]\.?[Mm]\.?)?
        \]?
        \s*(?:-\s*)?              # Android separates with " - "
        (?P<body>.*)$""",
    re.VERBOSE,
)

#: "Anna: text" - but only when the name is short enough to be a name. A system
#: note like "Du hast diese Gruppe erstellt: Projekt" also contains a colon, and
#: treating its first clause as a sender would invent a participant.
_SENDER = re.compile(r"^(?P<sender>[^:\n]{1,60}?):\s(?P<text>.*)$", re.DOTALL)

_ATTACHMENT = re.compile(
    r"<(?:angehängt|attached):\s*(?P<name>[^>]+)>"
    r"|(?P<name2>[\w.\-]+\.\w{2,4})\s*\((?:Datei angehängt|file attached)\)",
    re.IGNORECASE,
)

_DATE_FORMATS = (
    "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y", "%d/%m/%y",
    "%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d",
)


def _parse_stamp(date_text: str, time_text: str, meridiem: str | None) -> datetime | None:
    """A timestamp, or None when no known layout fits.

    Day-first is tried before month-first: this project's corpus is German, and
    for an ambiguous pair like ``03/04`` one of the two readings has to win.
    Which one it is matters and is therefore written down rather than left to
    the order of a dict - see [feature 6](../../../../docs/features/06-disambiguate-german-dates.md)
    for the same question one layer up.
    """
    clock = time_text if ":" in time_text else f"{time_text}:00"
    parts = clock.count(":")
    time_format = "%H:%M:%S" if parts == 2 else "%H:%M"
    if meridiem:
        time_format = time_format.replace("%H", "%I") + " %p"
        clock = f"{clock} {meridiem.replace('.', '').upper()}"
    for date_format in _DATE_FORMATS:
        try:
            return datetime.strptime(f"{date_text} {clock}", f"{date_format} {time_format}")
        except ValueError:
            continue
    return None


def _split_attachments(text: str) -> tuple[str, tuple[str, ...]]:
    names = [m.group("name") or m.group("name2") for m in _ATTACHMENT.finditer(text)]
    return text, tuple(n.strip() for n in names if n)


def parse_chat(raw: str, name: str = "chat") -> ChatConversation:
    """Every message in one ``_chat.txt``.

    Lines that carry no timestamp attach to the message above; a run of them
    before the first timestamp is discarded, because there is nothing to attach
    it to and inventing a time for it would put a fabricated date into the
    timeline.
    """
    conversation = ChatConversation(name=name)
    pending: list[str] = []
    stamp: datetime | None = None
    sender = ""

    def flush() -> None:
        if stamp is None:
            return
        body = "\n".join(pending).strip()
        text, attachments = _split_attachments(body)
        conversation.messages.append(
            ChatMessage(sent_at=stamp, sender=sender, text=text, attachments=attachments)
        )

    for line in raw.translate(_INVISIBLE).splitlines():
        header = _HEADER.match(line.strip())
        parsed = _parse_stamp(*header.group("date", "time", "meridiem")) if header else None
        if parsed is None:
            if stamp is not None:
                pending.append(line.rstrip())
            continue

        flush()
        stamp, pending = parsed, []
        body = header.group("body")
        who = _SENDER.match(body)
        if who:
            sender, first = who.group("sender").strip(), who.group("text")
        else:
            sender, first = "", body
        pending.append(first)

    flush()
    return conversation
