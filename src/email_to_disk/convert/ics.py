"""iCalendar (`.ics`) to Markdown, with the stdlib only.

A meeting invitation is correspondence - who asked whom to be where, and when.
Outlook and Google send it as a `text/calendar` part, which the exporter keeps
as `invite.ics` or `attachment_1.ics` ([RC8](../../../docs/AUDIT-2026-09-28.md#rc8)).
With no extractor registered, `convert` counted those files and analysis never
read one.

**Stdlib only.** iCalendar is lines of text and `zoneinfo` knows the zones, so a
calendar package would be a dependency for a parser this size - the bar
`opendocument.py` sets.

**Unfolded as bytes, decoded line by line.** RFC 5545 folds lines at 75 octets,
and producers fold inside a multi-byte UTF-8 character. Decoding first turns
every such fold into mojibake, or pushes the whole file onto the latin-1
fallback - text that reads as a conversion that worked. A line that is not
UTF-8 falls back on its own, so one stray byte does not garble the rest.

**The declared zone's clock, and what was written.** A time in a zone this
machine knows, or in UTC, is shown on the `time_zone` setting's clock, with the
source's own wall clock beside it where the offset differs - the rule
`time_frame.shown` applies to a mail's `Date`. A Windows zone name (Outlook's
`W. Europe Standard Time`) is not such a zone: that time stays as written,
labelled with the name. A Windows-to-IANA table would be a guess wherever it is
wrong, and evaluating the file's own `VTIMEZONE` rules is a recurrence engine.
A time that names no zone is floating, and says so.

**Described, not expanded.** A repeating event shows its rule, not its
occurrences: expanding it would write dates nobody wrote, and the extraction
stage reads every date as a candidate event. That is also why `DTSTAMP` (when
the file was generated) is left out with the rest of the bookkeeping - `UID`,
`SEQUENCE`, `X-` properties, the HTML copy of the description - and why an
alarm's `DESCRIPTION`, a reminder text, never reaches its event. `COMMENT`
stays: in a reply or a counter-proposal it is where a person's own words go.

**An unstated reply is not "no reply yet".** RFC 5545 defaults `PARTSTAT` to
`NEEDS-ACTION`. An attendee whose line states nothing is shown without a
status, so the text never says what the file did not.
"""

from __future__ import annotations

import codecs
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple
from zoneinfo import ZoneInfo

from email_to_disk.archive.html_text import html_to_text
from email_to_disk.archive.time_frame import DEFAULT_TIME_ZONE, load_zone
from email_to_disk.archive.text_decoding import decode_text
from email_to_disk.convert.base import Converter, ConversionResult

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

#: A line break followed by one space or tab continues the line (RFC 5545 3.1).
#: ``\r*`` also takes the doubled CR a text-mode copy on Windows leaves behind.
_FOLD = re.compile(rb"\r*\n[ \t]")
_LINE_BREAK = re.compile(rb"\r*\n")
_NAME = re.compile(r"[A-Za-z0-9_-]+")
_UNQUOTED = re.compile(r"[^;:,]*")
_ESCAPE = re.compile(r"\\([\\;,nN])")
_MAILTO = re.compile(r"^mailto:", re.IGNORECASE)
#: Tags Google Calendar and others put into DESCRIPTION. Narrow on purpose, so
#: a plain-text "3 < 4" is never mistaken for markup.
_HTML_TAG = re.compile(
    r"<(?:a\s[^>]*|/a|br\s*/?|/?(?:b|i|u|p|div|span|ul|ol|li|strong|em))>",
    re.IGNORECASE,
)
_DATE_TIME = re.compile(
    r"([0-9]{4})([0-9]{2})([0-9]{2})(?:T([0-9]{2})([0-9]{2})([0-9]{2})?(Z)?)?",
    re.IGNORECASE,
)
_DURATION = re.compile(
    r"([+-])?P(?:([0-9]+)W)?(?:([0-9]+)D)?(?:T(?:([0-9]+)H)?(?:([0-9]+)M)?(?:([0-9]+)S)?)?",
    re.IGNORECASE,
)

#: The components that are rendered, with the prefix each one's heading carries.
_ITEMS = {"VEVENT": "", "VTODO": "Task: ", "VJOURNAL": "Note: "}
#: Components that only ever sit directly in a calendar.
_TOP_LEVEL = frozenset({*_ITEMS, "VFREEBUSY", "VTIMEZONE"})
#: Zone keys that name this machine's own setting rather than a place.
_MACHINE_ZONES = frozenset({"localtime", "posixrules"})

_HEADINGS = {
    "REQUEST": "Invitation",
    "CANCEL": "Cancellation",
    "REPLY": "Reply",
    "COUNTER": "Counter-proposal",
    "DECLINECOUNTER": "Counter-proposal declined",
    "ADD": "Added occurrences",
    "REFRESH": "Request for the latest version",
}
_STATUS = {
    "CANCELLED": "cancelled",
    "TENTATIVE": "tentative",
    "CONFIRMED": "confirmed",
    "NEEDS-ACTION": "open",
    "IN-PROCESS": "in progress",
    "COMPLETED": "completed",
    "DRAFT": "draft",
    "FINAL": "final",
}
_PARTICIPATION = {
    "ACCEPTED": "accepted",
    "DECLINED": "declined",
    "TENTATIVE": "tentative",
    "DELEGATED": "delegated",
    "NEEDS-ACTION": "no reply yet",
    "IN-PROCESS": "in progress",
    "COMPLETED": "completed",
}
_FREQUENCY = {
    "SECONDLY": "every second",
    "MINUTELY": "every minute",
    "HOURLY": "hourly",
    "DAILY": "daily",
    "WEEKLY": "weekly",
    "MONTHLY": "monthly",
    "YEARLY": "yearly",
}
_FLOATING = "no time zone given"


class _Property(NamedTuple):
    name: str
    params: dict[str, str]
    value: str


@dataclass
class _Component:
    name: str
    properties: list[_Property] = field(default_factory=list)
    children: list["_Component"] = field(default_factory=list)

    def first(self, name: str) -> _Property | None:
        return next((line for line in self.properties if line.name == name), None)

    def every(self, name: str) -> list[_Property]:
        return [line for line in self.properties if line.name == name]


@dataclass(frozen=True)
class _Moment:
    """One DATE or DATE-TIME as the file states it.

    ``value`` is a ``date`` for an all-day value, an aware ``datetime`` when the
    zone is known, and a naive one when it is not. ``label`` names the zone it
    was written in: ``UTC``, the zone's key, the TZID as written when no zone
    loads, or "" when the value named none.
    """

    value: date
    label: str = ""


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def _content_lines(data: bytes) -> list[_Property]:
    """Every well-formed content line, unfolded, in file order."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        try:
            data = data.decode("utf-16").encode("utf-8")
        except UnicodeError:
            pass
    if data.startswith(codecs.BOM_UTF8):
        data = data[len(codecs.BOM_UTF8) :]
    lines: list[_Property] = []
    for raw in _LINE_BREAK.split(_FOLD.sub(b"", data.lstrip())):
        line = _content_line(_decode(raw))
        if line is not None:
            lines.append(line)
    return lines


def _decode(raw: bytes) -> str:
    """One content line, by ``archive.text_decoding``: UTF-8, its other bytes as Windows-1252."""
    return decode_text(raw).text


def _content_line(line: str) -> _Property | None:
    """``NAME *(;PARAM=VALUE) : VALUE``, or None for a line that is not one.

    The value starts at the first colon outside a quoted parameter value:
    ``CN="Schmidt, Anna: Büro"`` holds a comma and a colon of its own.
    """
    match = _NAME.match(line)
    if match is None:
        return None
    name, position = match.group(0).upper(), match.end()
    params: dict[str, str] = {}
    while line.startswith(";", position):
        match = _NAME.match(line, position + 1)
        if match is None:
            return None
        key, position = match.group(0).upper(), match.end()
        values: list[str] = []
        if line.startswith("=", position):
            while True:
                position += 1
                if line.startswith('"', position):
                    close = line.find('"', position + 1)
                    if close < 0:
                        return None
                    values.append(line[position + 1 : close])
                    position = close + 1
                else:
                    match = _UNQUOTED.match(line, position)
                    values.append(match.group(0))
                    position = match.end()
                if not line.startswith(",", position):
                    break
        params.setdefault(key, ",".join(values))
    if not line.startswith(":", position):
        return None
    return _Property(name, params, line[position + 1 :])


def _calendars(lines: list[_Property]) -> list[_Component]:
    """The ``VCALENDAR`` objects, built from BEGIN and END.

    An END with nothing of its name open is ignored, and one that skips a level
    closes that level too. A component that can only sit directly in a calendar
    closes whatever was left open when it begins, so one missing ``END:VALARM``
    cannot swallow every event after it.
    """
    roots: list[_Component] = []
    stack: list[_Component] = []
    for line in lines:
        if line.name == "BEGIN":
            kind = line.value.strip().upper()
            if kind == "VCALENDAR":
                stack.clear()
            elif kind in _TOP_LEVEL:
                while stack and stack[-1].name != "VCALENDAR":
                    stack.pop()
            component = _Component(kind)
            (stack[-1].children if stack else roots).append(component)
            stack.append(component)
        elif line.name == "END":
            kind = line.value.strip().upper()
            if any(open_component.name == kind for open_component in stack):
                while stack.pop().name != kind:
                    pass
        elif stack:
            stack[-1].properties.append(line)
    return [root for root in roots if root.name == "VCALENDAR"]


@lru_cache(maxsize=64)
def _zone(tzid: str) -> ZoneInfo | None:
    """The zone a TZID names, if this machine knows it.

    A Mozilla-style id (``/mozilla.org/20070129_1/Europe/Berlin``) ends in the
    IANA name. A Windows name loads under none of these, and is not guessed at.
    """
    parts = [part for part in tzid.split("/") if part]
    for candidate in dict.fromkeys((tzid, "/".join(parts[-3:]), "/".join(parts[-2:]))):
        if not candidate or candidate in _MACHINE_ZONES:
            continue
        try:
            return ZoneInfo(candidate)
        except (KeyError, ValueError, OSError):
            continue
    return None


def _moment(line: _Property) -> _Moment | None:
    """A DATE or DATE-TIME value, or None when the line does not hold one."""
    match = _DATE_TIME.fullmatch(line.value.strip().replace("-", "").replace(":", ""))
    if match is None:
        return None
    year, month, day, hour, minute, second, utc = match.groups()
    try:
        if hour is None or line.params.get("VALUE", "").upper() == "DATE":
            return _Moment(date(int(year), int(month), int(day)))
        value = datetime(
            int(year), int(month), int(day), int(hour), int(minute), int(second or 0)
        )
    except ValueError:
        return None
    if utc:
        return _Moment(value.replace(tzinfo=timezone.utc), "UTC")
    tzid = line.params.get("TZID", "").strip()
    if not tzid:
        return _Moment(value)
    zone = _zone(tzid)
    if zone is None:
        return _Moment(value, tzid)
    return _Moment(value.replace(tzinfo=zone), zone.key)


def _duration(text: str) -> tuple[timedelta, timedelta] | None:
    """A DURATION as (weeks and days, hours to seconds): RFC 5545 adds them differently."""
    match = _DURATION.fullmatch(text.strip())
    if match is None or not any(match.groups()[1:]):
        return None
    sign = -1 if match.group(1) == "-" else 1
    weeks, days, hours, minutes, seconds = (
        int(part or 0) for part in match.groups()[1:]
    )
    return (
        sign * timedelta(weeks=weeks, days=days),
        sign * timedelta(hours=hours, minutes=minutes, seconds=seconds),
    )


def _end(start: _Moment, line: _Property) -> _Moment | None:
    """Where ``line`` puts the end: its own value, or ``start`` plus a DURATION."""
    if line.name != "DURATION":
        return _moment(line)
    length = _duration(line.value)
    if length is None:
        return None
    nominal, exact = length
    # Days and weeks move the wall clock, hours to seconds move the instant
    # (RFC 5545 3.3.6): across a DST change one day is 23 or 25 hours.
    value = start.value + nominal
    if exact and isinstance(value, datetime) and value.tzinfo is not None:
        value = (value.astimezone(timezone.utc) + exact).astimezone(value.tzinfo)
    elif exact:
        value = value + exact
    return _Moment(value, start.label)


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def _plain(line: _Property | None) -> str:
    return line.value.strip() if line is not None else ""


def _text(line: _Property | None) -> str:
    """A TEXT value, unescaped (RFC 5545 3.3.11)."""
    if line is None:
        return ""
    value = _ESCAPE.sub(
        lambda m: "\n" if m.group(1) in "nN" else m.group(1), line.value
    )
    return value.replace("\r", "\n").strip()


def _description(line: _Property) -> str:
    """A DESCRIPTION as text, its HTML read as HTML when it carries any.

    Its line breaks become ``<br>`` first: they are the file's own paragraphs,
    which HTML reading would otherwise run together.
    """
    text = _text(line)
    if not _HTML_TAG.search(text):
        return text
    return html_to_text(text.replace("\n", "<br>")).strip()


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _place(line: _Property | None) -> str:
    return ", ".join(part.strip() for part in _text(line).splitlines() if part.strip())


def _clock(value: datetime) -> str:
    return value.replace(tzinfo=None).isoformat(sep=" ", timespec="minutes")


def _span(first: datetime, last: datetime) -> str:
    if first.date() == last.date():
        return f"{_clock(first)} – {last.hour:02d}:{last.minute:02d}"
    return f"{_clock(first)} – {_clock(last)}"


def _kind(moment: _Moment) -> str:
    if not isinstance(moment.value, datetime):
        return "date"
    return "aware" if moment.value.tzinfo is not None else "naive"


def _single(moment: _Moment, zone: ZoneInfo) -> str:
    """One moment for a reader: the declared zone's clock, and the source's where it differs."""
    value = moment.value
    if not isinstance(value, datetime):
        return value.isoformat()
    if value.tzinfo is None:
        return f"{_clock(value)} ({moment.label or _FLOATING})"
    local = value.astimezone(zone)
    if local.utcoffset() == value.utcoffset():
        return _clock(local)
    return f"{_clock(local)} (as written: {_clock(value)} {moment.label})"


def _range(start: _Moment, end: _Moment | None, zone: ZoneInfo) -> str:
    """A start and an end, sharing their day and their zone label where they can."""
    kind = _kind(start)
    if end is None or end.value == start.value:
        text = _single(start, zone)
        return f"{text} (all day)" if kind == "date" else text
    if kind != _kind(end) or (kind == "naive" and start.label != end.label):
        return f"{_single(start, zone)} – {_single(end, zone)}"
    if kind == "date":
        last_day = end.value - timedelta(days=1)  # the DTEND of a DATE is exclusive
        if last_day <= start.value:
            return f"{start.value.isoformat()} (all day)"
        return f"{start.value.isoformat()} to {last_day.isoformat()} (all day)"
    if kind == "naive":
        return f"{_span(start.value, end.value)} ({start.label or _FLOATING})"
    first, last = start.value.astimezone(zone), end.value.astimezone(zone)
    text = _span(first, last)
    if (
        first.utcoffset() == start.value.utcoffset()
        and last.utcoffset() == end.value.utcoffset()
    ):
        return text
    if start.label == end.label:
        written = f"{_span(start.value, end.value)} {start.label}"
    else:
        written = (
            f"{_clock(start.value)} {start.label} – {_clock(end.value)} {end.label}"
        )
    return f"{text} (as written: {written})"


def _at(line: _Property | None, zone: ZoneInfo) -> str:
    """One date or time for a reader, or the value as written when it is not one."""
    if line is None:
        return ""
    moment = _moment(line)
    try:
        return _single(moment, zone) if moment is not None else _plain(line)
    except (OverflowError, ValueError):
        return _plain(line)


def _period(item: _Component, zone: ZoneInfo) -> str:
    """``DTSTART`` to ``DTEND``, or to ``DTSTART`` plus ``DURATION``."""
    start_line = item.first("DTSTART")
    if start_line is None:
        return ""
    end_line = item.first("DTEND") or item.first("DURATION")
    try:
        start = _moment(start_line)
        end = (
            _end(start, end_line)
            if start is not None and end_line is not None
            else None
        )
        if start is not None and (end_line is None or end is not None):
            return _range(start, end, zone)
    except (OverflowError, ValueError):
        pass
    # An unreadable value costs this line its formatting, never the file.
    return " – ".join(
        _at(line, zone) for line in (start_line, end_line) if line is not None
    )


def _due(item: _Component, zone: ZoneInfo) -> str:
    """A task's ``DUE``, or its ``DTSTART`` plus ``DURATION``."""
    due, start_line, duration = (
        item.first("DUE"),
        item.first("DTSTART"),
        item.first("DURATION"),
    )
    if due is not None or start_line is None or duration is None:
        return _at(due, zone)
    try:
        start = _moment(start_line)
        end = _end(start, duration) if start is not None else None
        if end is not None:
            return _single(end, zone)
    except (OverflowError, ValueError):
        pass
    return f"{_at(start_line, zone)} + {_plain(duration)}"


def _person(line: _Property | None) -> str:
    """``Name <address>``, or whichever half the line has."""
    if line is None:
        return ""
    name = _one_line(line.params.get("CN", ""))
    address = _MAILTO.sub("", line.value.strip()).strip()
    if "@" not in address:
        address = ""  # `invalid:nomail` and the like name no mailbox
    if name and address and name.lower() != address.lower():
        return f"{name} <{address}>"
    return address or name or line.value.strip()


def _attendee(line: _Property) -> str:
    who = _person(line)
    if not who:
        return ""
    notes = []
    stated = line.params.get("PARTSTAT", "").strip().upper()
    if stated:
        notes.append(_PARTICIPATION.get(stated, stated.lower()))
    if line.params.get("ROLE", "").strip().upper() == "OPT-PARTICIPANT":
        notes.append("optional")
    return f"{who} ({', '.join(notes)})" if notes else who


def _status(item: _Component, method: str) -> str:
    if method == "CANCEL":
        return "cancelled"
    status = _plain(item.first("STATUS")).upper()
    return _STATUS.get(status, status.lower())


def _repeats(line: _Property | None) -> str:
    if line is None:
        return ""
    rule = line.value.strip()
    parts = dict(part.partition("=")[::2] for part in rule.upper().split(";"))
    word = _FREQUENCY.get(parts.get("FREQ", "").strip())
    return f"{word} ({rule})" if word else rule


def _item(item: _Component, method: str, zone: ZoneInfo) -> str:
    """One event, task or note: a heading, what the file states about it, its text."""
    title = _one_line(_text(item.first("SUMMARY"))) or "(no title)"
    if item.name == "VEVENT":
        timing = [("When", _period(item, zone))]
    elif item.name == "VTODO":
        timing = [
            ("Starts", _at(item.first("DTSTART"), zone)),
            ("Due", _due(item, zone)),
        ]
    else:
        timing = [("Date", _at(item.first("DTSTART"), zone))]
    attendees = (_attendee(line) for line in item.every("ATTENDEE"))
    fields = [
        *timing,
        ("Where", _place(item.first("LOCATION"))),
        ("Organizer", _person(item.first("ORGANIZER"))),
        ("Attendees", "; ".join(who for who in attendees if who)),
        ("Status", _status(item, method)),
        ("Completed", _at(item.first("COMPLETED"), zone)),
        ("Repeats", _repeats(item.first("RRULE"))),
        ("Changed occurrence of", _at(item.first("RECURRENCE-ID"), zone)),
        ("Link", _plain(item.first("URL"))),
    ]
    blocks = [f"## {_ITEMS[item.name]}{title}"]
    bullets = [f"- {label}: {value}" for label, value in fields if value]
    if bullets:
        blocks.append("\n".join(bullets))
    descriptions = (_description(line) for line in item.every("DESCRIPTION"))
    blocks.extend(dict.fromkeys(text for text in descriptions if text))
    comments = (_text(line) for line in item.every("COMMENT"))
    blocks.extend(f"Comment: {text}" for text in comments if text)
    return "\n\n".join(blocks)


def _render(calendars: list[_Component], zone: ZoneInfo) -> str:
    blocks: list[str] = []
    for calendar in calendars:
        items = [child for child in calendar.children if child.name in _ITEMS]
        if not items:
            continue
        method = _plain(calendar.first("METHOD")).upper()
        heading = _HEADINGS.get(method, "Calendar")
        name = _one_line(_text(calendar.first("X-WR-CALNAME")))
        blocks.append(f"# {heading}: {name}" if name else f"# {heading}")
        blocks.append(f"Times are in {zone.key} unless marked otherwise.")
        blocks.extend(_item(item, method, zone) for item in items)
    return "\n\n".join(blocks)


class CalendarConverter(Converter):
    """`.ics`: invitations, replies, cancellations, tasks and notes."""

    name = "calendar"
    suffixes = (".ics",)

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        try:
            zone = load_zone(getattr(settings, "time_zone", None) or DEFAULT_TIME_ZONE)
        except ValueError as e:
            return ConversionResult.failure(self.name, str(e))
        try:
            data = path.read_bytes()
        except OSError as e:
            return ConversionResult.failure(self.name, f"Could not read the file: {e}")
        if not data.strip():
            return ConversionResult.failure(
                self.name, "Not an iCalendar file (the file is empty)"
            )
        try:
            calendars = _calendars(_content_lines(data))
            if not calendars:
                return ConversionResult.failure(self.name, "Not an iCalendar file")
            text = _render(calendars, zone)
        except Exception as e:  # a parser bug costs this file, never the batch
            return ConversionResult.failure(
                self.name, f"Calendar could not be read: {e}"
            )
        if not text:
            return ConversionResult.failure(
                self.name, "Calendar file contains no events, tasks or notes"
            )
        return ConversionResult.success(text, self.name)
