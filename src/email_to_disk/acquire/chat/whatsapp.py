"""WhatsApp `_chat.txt` exports.

The format is line-based and undocumented, and it varies by the exporting
phone's platform and locale rather than by any version number - so the parser
recognises a *shape* rather than a format, and refuses a line it cannot date.

The two shapes in the wild:

    [12.03.24, 14:32:11] Anna: Nachricht        (iOS: brackets, seconds)
    12.03.24, 14:32 - Anna: Nachricht           (Android: no brackets, dash)

with the date itself being ``d.m.y``, ``d-m-y``, ``y-m-d``, ``d/m/y`` or
``m/d/y`` depending on locale, and the time optionally carrying ``AM``/``PM``.
Exports also contain invisible marks - U+200E and narrow no-break spaces around
the time - which are stripped before anything is matched, because they are the
difference between a line parsing and a line silently becoming part of the
previous message.

**A line that does not start with a timestamp is a continuation** of the message
above it. That is how multi-line messages survive, and getting it wrong is the
failure that quietly truncates every long message in an export to its first
line.

**A header needs the whole shape, not just a date and a time.** Either the
bracket closes after the time (iOS) or `` - `` follows it (Android; the comma
before the time is optional, since some locales omit it). With every delimiter
optional, as it once was, a pasted appointment list inside a message -
``15.03.24 10:00 Zahnarzt`` - started a sender-less message at that date, and
every line after it attached to the fake instead of to the person who wrote it.
A continuation line that does carry the full shape is still read as a header;
that ambiguity is the format's, and no rule on this side can remove it.

**A system note is recognised by its words, not by a missing colon.** A line
whose body is ``Name: text`` names its sender, unless what stands before the
colon is a system note's clause - "Anna hat den Gruppennamen geändert zu: X" -
which ``SYSTEM_NOTE_PHRASES`` lists in German and English and is where another
phrase is added. iOS also files some notes *under a name*: a group's under the
group's (``Projektgruppe: <U+200E>Anna hat die Gruppe erstellt``), a one-to-one
chat's encryption note under the contact's. Those are told from a person's
message by the export's own mark - U+200E straight after the colon, which a
person typing never writes - together with a note's words; an attachment or a
deleted message carries the mark too, and stays its sender's.

**Messages are returned in time order** (bug 116), those with the same time in
the order the file gives them, so an export already in order reads exactly as
it always did. A phone that wrote a message late - sent offline, written on
arrival - no longer puts it out of place in a burst. The autumn's repeated
hour is read in file order first, since only the file says which pass a time
belongs to.

**Day and month order is a property of the file, not of a line.** The phone's
locale writes one order throughout, so it is decided once, from the header
dates that can only be read one way: whichever field is above 12 is the day.
Deciding per line - day-first, then month-first when
that failed, as this parser once did - read ``1/3/24`` as 1 March and
``1/13/24`` as 13 January in one and the same US export. When no date in the
file is above 12 it cannot say, and the file is refused unless the operator
states the order; when it says both, it is refused outright. Only slash dates
have the question: a dotted or dashed date is day-first and an ISO date is
year-first in every locale that writes them, so a German export needs no flag
and reads exactly as it always did.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone, tzinfo
from typing import NamedTuple
import re

from email_to_disk.acquire.chat.messages import ChatMessage, ChatConversation
from email_to_disk.archive import layout, time_frame

#: Marks an export inserts that carry no information and confuse matching.
_INVISIBLE = dict.fromkeys(map(ord, "‎‏‪‬﻿"), None)

_DATE = r"\d{1,4}[./-]\d{1,2}[./-]\d{2,4}"
_TIME = r"\d{1,2}:\d{2}(?::\d{2})?"
_MERIDIEM = r"[APap]\.?[Mm]\.?"

#: ``[date, time] body``. The bracket that opens must close. A dash after it
#: was accepted before the shape was tightened, and still is, so no export
#: that parsed then reads differently now.
_IOS_HEADER = re.compile(
    rf"""^\[(?P<date>{_DATE}),?\s+(?P<time>{_TIME})(?:\s*(?P<meridiem>{_MERIDIEM}))?\]
        \s*(?:-\s*)?
        (?P<body>.*)$""",
    re.VERBOSE,
)

#: ``date, time - body``. The `` - `` is required: it is what separates a
#: header from a line that merely begins with a date.
_ANDROID_HEADER = re.compile(
    rf"""^(?P<date>{_DATE}),?\s+(?P<time>{_TIME})(?:\s*(?P<meridiem>{_MERIDIEM}))?
        \s+-(?:\s+|$)
        (?P<body>.*)$""",
    re.VERBOSE,
)

#: "Anna: text" - but only when the name is short enough to be a name, and only
#: when it is no system note's clause (``SYSTEM_NOTE_PHRASES``).
_SENDER = re.compile(r"^(?P<sender>[^:\n]{1,60}?):\s(?P<text>.*)$", re.DOTALL)

#: What a system note says where a message would name its sender (review RC18,
#: A5-chat). "Anna hat den Gruppennamen geändert zu: X" holds ": ", and its
#: first clause read as a sender invented a participant the export never had.
#: Each entry is a regular expression, matched case-insensitively against the
#: clause before the first ": " - never against a message's text, so a person
#: who writes "Bob hat die Gruppe verlassen: schade" is still its sender. A
#: name never says "hat ... geändert", which is what makes the list safe.
#:
#: **To recognise another note, add its phrase here**, in the language the
#: exporting phone used, and a case to ``tests/test_chat_text_integrity.py``'s
#: ``SYSTEM_NOTES``. An archive imported before the addition needs
#: ``import-chat --refresh --reparse`` for that conversation.
SYSTEM_NOTE_PHRASES: tuple[str, ...] = (
    # German. "hat"/"hast": Anna hat ..., Du hast ...
    r"\bha(?:t|st)\b.*\bge(?:ä|ae)ndert\b",  # Gruppenname, Betreff, Beschreibung, Bild, Einstellungen
    r"\bha(?:t|st)\b.*\b(?:erstellt|hinzugef(?:ü|ue)gt|entfernt|verlassen|gewechselt|gel(?:ö|oe)scht)\b",
    r"\b(?:ist|bist)\b.*\bbeigetreten\b",
    r"\bSicherheitsnummer\b",
    r"\bEnde-zu-Ende-verschl(?:ü|ue)sselt\b",
    r"\b(?:ist|bist) jetzt (?:ein )?Admin\b",
    r"\bwurde(?:st|n)?\b.*\b(?:hinzugef(?:ü|ue)gt|entfernt)\b",  # Du wurdest hinzugefügt
    # English.
    r"\bchanged\b.*\b(?:group|subject|description|icon|settings|number)\b",
    r"\bcreated\b.*\bgroup\b",
    r"\b(?:added|removed)\b",
    r"\bleft(?: the group)?$",
    r"\bjoined\b",
    r"\bsecurity code\b",
    r"\bend-to-end encrypted\b",
    r"\bdeleted this message\b",
    r"\b(?:are|is) now an admin\b",
)

_SYSTEM_NOTE = re.compile(
    "|".join(f"(?:{p})" for p in SYSTEM_NOTE_PHRASES), re.IGNORECASE
)


def is_system_clause(clause: str) -> bool:
    """Is ``clause`` - what stands before a line's first ": " - a system note's words?"""
    return _SYSTEM_NOTE.search(clause) is not None


#: What an iOS export writes straight after the colon of a line it wrote
#: itself: U+200E, LEFT-TO-RIGHT MARK. A person typing a message never puts
#: one there. Stripped with the other invisible marks before a line is
#: matched, so it is looked for in the line as the file has it.
_EXPORT_MARK = re.compile(r":[^\S\n]*" + chr(0x200E))

#: Lines the export marks that are still their sender's: a message its sender
#: deleted is theirs, deleted ("Anna: <U+200E>Diese Nachricht wurde gelöscht.").
_STILL_THEIRS = re.compile(
    r"\bdeleted this message\b|\bmessage was deleted\b"
    r"|\bNachricht wurde gel(?:ö|oe)scht\b|\bhast diese Nachricht gel(?:ö|oe)scht\b",
    re.IGNORECASE,
)


def _note_under_a_name(raw_line: str, sender: str, text: str) -> bool:
    """Is ``sender: text`` a system note iOS filed under a name?

    iOS writes a group's notes under the group's name (``Projektgruppe: <U+200E>Anna
    hat die Gruppe erstellt``) and a one-to-one chat's encryption note under
    the contact's. All three must hold: the export's mark straight after this
    sender's colon, the words of a note (``SYSTEM_NOTE_PHRASES``), and neither
    an attachment nor a deleted message, which the export marks too and which
    stay their sender's. A person who types a note's words has no mark, and
    stays the sender.
    """
    mark = _EXPORT_MARK.search(raw_line)
    if mark is None or not raw_line[: mark.start()].translate(
        _INVISIBLE
    ).rstrip().endswith(sender):
        return False
    if _ATTACHMENT.search(text) or _STILL_THEIRS.search(text):
        return False
    return is_system_clause(text)


_ATTACHMENT = re.compile(
    r"<(?:angehängt|attached):\s*(?P<name>[^>]+)>"
    r"|(?P<name2>[\w.\-]+\.\w{2,4})\s*\((?:Datei angehängt|file attached)\)",
    re.IGNORECASE,
)

#: A slash date whose first two fields could each be a day or a month.
#: ``2024/03/12`` is not one of them, and was never a layout this parser read.
_SLASH_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/\d{2,4}$")

#: The orders an operator can state for a file that does not state its own.
DATE_ORDERS = ("dmy", "mdy")


class DateOrderError(ValueError):
    """A file whose slash dates cannot all be read in one day/month order.

    Raised rather than resolved: a guessed order misdates every message whose
    day is 12 or less, and nothing downstream could tell.
    """


class _Header(NamedTuple):
    line: str
    date: str
    time: str
    meridiem: str | None
    body: str


def _header(line: str) -> _Header | None:
    """The parts of a header line, or None when the line continues a message."""
    found = _IOS_HEADER.match(line) or _ANDROID_HEADER.match(line)
    if found is None:
        return None
    return _Header(line, *found.group("date", "time", "meridiem", "body"))


def holds_a_header(raw: str) -> bool:
    """Does any line of ``raw`` have a message header's shape? What tells an export from a text file."""
    return any(_header(line.strip()) for line in raw.translate(_INVISIBLE).splitlines())


def _date_formats(date_text: str, order: str | None) -> tuple[str, ...]:
    """The layouts one date may be read in, given the file's day/month order."""
    separators = set(re.sub(r"\d", "", date_text))
    if len(separators) != 1:
        return ()
    separator = separators.pop()
    leading = date_text.split(separator, 1)[0]
    if separator == ".":
        return ("%d.%m.%Y", "%d.%m.%y")
    if separator == "-":
        return ("%Y-%m-%d",) if len(leading) == 4 else ("%d-%m-%Y", "%d-%m-%y")
    if len(leading) > 2:
        return ()
    if order == "dmy":
        return ("%d/%m/%Y", "%d/%m/%y")
    if order == "mdy":
        return ("%m/%d/%Y", "%m/%d/%y")
    return ()


def _parse_stamp(
    date_text: str, time_text: str, meridiem: str | None, order: str | None
) -> datetime | None:
    """A timestamp, or None when no layout fits.

    ``order`` is the file's, decided once by ``decide_date_order``; one line
    never gets to choose its own. See
    [feature 6](../../../../docs/features/06-disambiguate-german-dates.md) for
    the same question one layer up.
    """
    clock = time_text if ":" in time_text else f"{time_text}:00"
    parts = clock.count(":")
    time_format = "%H:%M:%S" if parts == 2 else "%H:%M"
    if meridiem:
        time_format = time_format.replace("%H", "%I") + " %p"
        clock = f"{clock} {meridiem.replace('.', '').upper()}"
    for date_format in _date_formats(date_text, order):
        try:
            return datetime.strptime(
                f"{date_text} {clock}", f"{date_format} {time_format}"
            )
        except ValueError:
            continue
    return None


def decide_date_order(headers: list[_Header], stated: str | None = None) -> str | None:
    """The day/month order of this file's slash dates, or a refusal.

    Only header lines are evidence: a date inside a message is somebody's text,
    not the phone's locale. Returns ``stated`` unchanged when the file has no
    slash dates, since then there is nothing for an order to decide.
    """
    if stated is not None and stated not in DATE_ORDERS:
        raise ValueError(
            f"date order must be one of {', '.join(DATE_ORDERS)}, not {stated!r}"
        )
    # The first line of each kind, kept to be named in a refusal.
    day_first = month_first = undecided = ""
    undecided_fields = ("", "")
    for header in headers:
        fields = _SLASH_DATE.match(header.date)
        if fields is None:
            continue
        first, second = int(fields.group(1)), int(fields.group(2))
        if first > 12 >= second:
            day_first = day_first or header.line
        elif second > 12 >= first:
            month_first = month_first or header.line
        elif first <= 12 and second <= 12 and not undecided:
            undecided, undecided_fields = header.line, fields.groups()[:2]
        # Both above 12 is no date in either order; that line stays a
        # continuation and is evidence of nothing.

    if day_first and month_first:
        raise DateOrderError(
            f"its dates are written both ways round. '{day_first}' can only be "
            f"day/month (no month is above 12) and '{month_first}' can only be "
            f"month/day. One phone writes one order, so this file mixes exports or "
            f"was edited, and either reading would misdate part of it."
        )
    found = "dmy" if day_first else "mdy" if month_first else None
    if found and stated and stated != found:
        example = day_first or month_first
        raise DateOrderError(
            f"--date-order {stated} was given, but '{example}' can only be read "
            f"{'day/month' if found == 'dmy' else 'month/day'}. Drop the flag, "
            f"or check that this is the export you meant."
        )
    if found or not undecided or stated:
        return found or stated
    first, second = undecided_fields
    raise DateOrderError(
        f"no date in it has a day above 12, so it cannot say whether "
        f"'{undecided}' is day/month or month/day. Pass --date-order dmy "
        f"(day {first} of month {second}) or --date-order mdy (month {first}, "
        f"day {second}), whichever the exporting phone used."
    )


def _split_attachments(text: str) -> tuple[str, tuple[str, ...]]:
    names = [m.group("name") or m.group("name2") for m in _ATTACHMENT.finditer(text)]
    return text, tuple(n.strip() for n in names if n)


def parse_chat(
    raw: str,
    name: str = "chat",
    *,
    date_order: str | None = None,
    zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE,
) -> ChatConversation:
    """Every message in one ``_chat.txt``.

    Lines that carry no timestamp attach to the message above; a run of them
    before the first timestamp is discarded, because there is nothing to attach
    it to and inventing a time for it would put a fabricated date into the
    timeline.

    ``date_order`` ("dmy" or "mdy") is the operator's statement for a file
    whose slash dates never say; ``DateOrderError`` is raised when the file
    cannot be read in one order, before anything is returned.

    The file states no offset. Its times are the exporting phone's clock at
    export time, so they are read in ``zone`` - the archive's declared zone,
    or ``import-chat --zone`` for an export made elsewhere (DECISIONS #32) -
    and every ``sent_at`` returned is aware.

    Messages are returned in time order, those with the same time in file
    order (bug 116), after ``_second_pass`` has read the autumn's repeated
    hour.
    """
    marked = raw.splitlines()
    lines = [line.translate(_INVISIBLE) for line in marked]
    headers = [_header(line.strip()) for line in lines]
    order = decide_date_order([h for h in headers if h is not None], date_order)

    conversation = ChatConversation(name=name, platform=layout.WHATSAPP)
    pending: list[str] = []
    stamp: datetime | None = None
    with_seconds = False
    sender = ""

    def flush() -> None:
        if stamp is None:
            return
        body = "\n".join(pending).strip()
        text, attachments = _split_attachments(body)
        conversation.messages.append(
            ChatMessage(
                sent_at=time_frame.read_in(stamp, zone),
                sender=sender,
                text=text,
                attachments=attachments,
                second_stated=with_seconds,
            )
        )

    for raw_line, line, header in zip(marked, lines, headers):
        parsed = (
            _parse_stamp(header.date, header.time, header.meridiem, order)
            if header
            else None
        )
        if parsed is None:
            if stamp is not None:
                pending.append(line.rstrip())
            continue

        flush()
        stamp, pending = parsed, []
        # iOS writes ``14:32:11``; Android and the twelve-hour forms ``14:32``.
        with_seconds = header.time.count(":") == 2
        who = _SENDER.match(header.body)
        if who is None or is_system_clause(who.group("sender")):
            sender, first = "", header.body
        elif _note_under_a_name(raw_line, who.group("sender"), who.group("text")):
            # The name is where iOS filed the note, not who said it: nobody did.
            sender, first = "", who.group("text")
        else:
            sender, first = who.group("sender").strip(), who.group("text")
        pending.append(first)

    flush()
    conversation.messages = _in_time_order(conversation.messages)
    return conversation


def _second_pass(messages: list[ChatMessage]) -> list[ChatMessage]:
    """The messages, with each one in the autumn's repeated hour's second pass marked so.

    A WhatsApp time states no offset, and in the hour the clocks go back -
    02:00 to 03:00 in Berlin - every wall time happens twice. Read without
    help, all of them are the first pass, and sorting by time would put 02:05
    after the change before 02:50 before it. The file order is the only
    evidence: inside that hour, a time earlier than one already seen means the
    clocks went back, and it and every later time in the hour are the second
    pass (``fold=1``). Leaving the hour forgets it.
    """
    settled: list[ChatMessage] = []
    latest: datetime | None = None
    second = False
    for message in messages:
        moment = message.sent_at
        if moment.replace(fold=0).utcoffset() == moment.replace(fold=1).utcoffset():
            latest, second = None, False
            settled.append(message)
            continue
        wall = moment.replace(tzinfo=None, fold=0)
        second = second or (latest is not None and wall < latest)
        latest = wall if latest is None else max(latest, wall)
        settled.append(
            replace(message, sent_at=moment.replace(fold=1)) if second else message
        )
    return settled


def _in_time_order(messages: list[ChatMessage]) -> list[ChatMessage]:
    """Sorted by the instant, ties in file order (bug 116).

    By the instant, not the wall clock: two aware times in one zone compare by
    their wall clocks, which is wrong in the repeated hour. Python's sort is
    stable, so an export already in order is returned exactly as it was.
    """
    return sorted(
        _second_pass(messages), key=lambda m: m.sent_at.astimezone(timezone.utc)
    )
