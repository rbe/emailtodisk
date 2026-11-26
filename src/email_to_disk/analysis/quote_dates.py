"""The dates a quote states, and whether one of them is the event's date (bug 107).

Verification checks that a quote is in its source; nothing checked the ``date``
the model attached to it, so an event quoting "am 12.07.2024" with
``date=2024-12-07`` was verified and filed under December. This module reads
the dates a quote holds and compares them with the event's.

The forms read are listed here and nowhere else, so ``verify.py`` stays
language-neutral - it calls ``date_check`` and knows no month name:

- digit dates: ``12.07.2024``, ``12.7.24`` (a two-digit year is read as no
  year), ``12.07.`` with no year, ``2024-07-12``;
- month names, from ``MONTH_NAMES`` (German and English, extendable):
  ``12. Juli 2024``, ``12 July 2024``, ``July 12, 2024``, ``July 12th``,
  ``12. Juli`` with no year, and ``Juli 2024`` with no day.

Deliberately not read, so they count as no date:

- slash dates (``7/12/24``): day-month or month-day is a coin flip;
- a month name with neither a day nor a year beside it ("im Juli", "May"):
  too often not a date at all;
- a bare year.

A date joined to a day by a range or a list ("12.-14.07.2024", "3., 4. und
5. Juli", "July 12-14") is read, but marked ``joined``: it may confirm the
event's date and never contradicts it, because only the end carrying the month
is read, and an event dated the first day of the range is not wrong.

A form not read can only miss a contradiction, never invent one - that is the
direction every rule here is biased in, because a contradiction is the one
outcome that is shown.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import datetime
import re

from email_to_disk.analysis.schema import (
    DATE_CHECK_ABSENT,
    DATE_CHECK_CONFIRMED,
    DATE_CHECK_CONTRADICTED,
    parse_date,
)

GERMAN_MONTHS: Mapping[str, int] = {
    "januar": 1,
    "jänner": 1,
    "jaenner": 1,
    "jan": 1,
    "februar": 2,
    "feber": 2,
    "feb": 2,
    "märz": 3,
    "maerz": 3,
    "mär": 3,
    "mrz": 3,
    "april": 4,
    "apr": 4,
    "mai": 5,
    "juni": 6,
    "jun": 6,
    "juli": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "oktober": 10,
    "okt": 10,
    "november": 11,
    "nov": 11,
    "dezember": 12,
    "dez": 12,
}

ENGLISH_MONTHS: Mapping[str, int] = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

#: Every month name read, casefolded. Add a language by adding its dict here.
MONTH_NAMES: Mapping[str, int] = {**GERMAN_MONTHS, **ENGLISH_MONTHS}

#: Words that join two days into a range or a list. Add a language's here.
RANGE_WORDS: tuple[str, ...] = (
    "bis zum",
    "bis",
    "und",
    "oder",
    "through",
    "until",
    "till",
    "and",
    "to",
    "or",
)
#: Marks that do the same: dashes of every width, a slash, an ampersand.
RANGE_MARKS = "-‐‑‒–—―/&"


@dataclass(frozen=True)
class QuotedDate:
    """A date as a quote states it. A part the quote does not state is None.

    ``joined``: the date is one end of a range or one item of a list, so it
    can confirm an event's date but not contradict it.
    """

    year: int | None
    month: int
    day: int | None
    joined: bool = False


_ORDINAL = r"(?:st|nd|rd|th)"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"


def _build_reader(names: Mapping[str, int]) -> re.Pattern[str]:
    # Longest first, so "juli" is tried before "jul"; never inside a longer
    # word, so "Julius" and "Junior" name no month.
    month = (
        "(?:"
        + "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
        + r")(?!\w)\.?"
    )
    # Not after a letter, digit or dot: "1.250.000" and "Version 3.2.1" hold
    # no date, and neither does a number inside a word.
    start = r"(?<![\w.])"
    year = r"(?:\s*,?\s*(?P<{}>\d{{4}})(?!\d))?"
    alternatives = [
        # 2024-07-12
        rf"{start}(?P<iso_y>\d{{4}})-(?P<iso_m>\d{{2}})-(?P<iso_d>\d{{2}})(?!\d)",
        # 12.07.2024, 12.7.24, 12.07.
        rf"{start}(?P<dot_d>\d{{1,2}})\.\s?(?P<dot_m>\d{{1,2}})\."
        rf"(?:\s?(?P<dot_y>\d{{4}}|\d{{2}})(?!\d))?(?![\d.])",
        # 12. Juli 2024, 12 July 2024, 12th of July, 12. Juli
        rf"{start}(?P<dm_d>{_DAY})(?:\.|{_ORDINAL})?\s*(?:of\s+)?(?P<dm_m>{month})"
        + year.format("dm_y"),
        # July 12, 2024, July 12th, July 12
        rf"(?<!\w)(?P<md_m>{month})\s*(?P<md_d>{_DAY}){_ORDINAL}?(?![\d.]\d)(?!\d)"
        + year.format("md_y"),
        # Juli 2024, July 2024
        rf"(?<!\w)(?P<my_m>{month})\s*,?\s*(?P<my_y>\d{{4}})(?!\d)",
    ]
    return re.compile("|".join(alternatives), re.IGNORECASE)


_READER = _build_reader(MONTH_NAMES)

_WORDS = "|".join(
    re.escape(word).replace(r"\ ", r"\s+")
    for word in sorted(RANGE_WORDS, key=len, reverse=True)
)
_MARKS = "[" + re.escape(RANGE_MARKS) + "]"
# A number and a joining word or mark directly before the date. A comma counts
# here - "3., 4. und 5. Juli" - and not after the date, which is followed by
# ", 10:00 Uhr" far more often than by a list of days.
_JOINED_BEFORE = re.compile(
    rf"\d\.?{_ORDINAL}?\s*(?:,|{_MARKS}|\b(?:{_WORDS})\b)\s*$", re.IGNORECASE
)
_JOINED_AFTER = re.compile(rf"^\s*(?:{_MARKS}|\b(?:{_WORDS})\b)\s*\d", re.IGNORECASE)


def dates_in(quote: str) -> list[QuotedDate]:
    """Every date ``quote`` states in a form this module reads, in order."""
    text = quote or ""
    found: list[QuotedDate] = []
    for match in _READER.finditer(text):
        quoted = _quoted_date(match)
        if quoted is None:
            continue
        joined = bool(
            _JOINED_BEFORE.search(text[: match.start()])
            or _JOINED_AFTER.match(text[match.end() :])
        )
        found.append(QuotedDate(quoted.year, quoted.month, quoted.day, joined))
    return found


def _quoted_date(match: re.Match[str]) -> QuotedDate | None:
    groups = match.groupdict()
    if groups["iso_y"]:
        return _valid(int(groups["iso_y"]), int(groups["iso_m"]), int(groups["iso_d"]))
    if groups["dot_d"]:
        raw_year = groups["dot_y"]
        # A two-digit year names no century, so it is read as no year at all.
        year = int(raw_year) if raw_year and len(raw_year) == 4 else None
        return _valid(year, int(groups["dot_m"]), int(groups["dot_d"]))
    if groups["dm_d"]:
        year = int(groups["dm_y"]) if groups["dm_y"] else None
        return _valid(year, _month_number(groups["dm_m"]), int(groups["dm_d"]))
    if groups["md_m"]:
        year = int(groups["md_y"]) if groups["md_y"] else None
        return _valid(year, _month_number(groups["md_m"]), int(groups["md_d"]))
    return _valid(int(groups["my_y"]), _month_number(groups["my_m"]), None)


def _month_number(name: str) -> int:
    return MONTH_NAMES[name.rstrip(".").casefold()]


def _valid(year: int | None, month: int, day: int | None) -> QuotedDate | None:
    """The date, or None when it names no real day: 31.02., 12.30. (a clock time)."""
    if not 1 <= month <= 12:
        return None
    if year is not None and year < 1:
        return None
    if day is not None:
        try:
            # 2000 is a leap year, so a yearless 29.02. stands.
            datetime.date(year if year is not None else 2000, month, day)
        except ValueError:
            return None
    return QuotedDate(year=year, month=month, day=day)


def _agrees(quoted: QuotedDate, event: tuple[int, int, int]) -> bool | None:
    """Whether ``quoted`` agrees with the event's date; None when they share no part.

    Compared at the event's precision, on the parts both state: a ``2024-07``
    event is agreed with by "12.07.2024", a ``2024-07-12`` event by "12.07."
    and by "Juli 2024", and a ``2024`` event shares nothing with "12.07." -
    which is no evidence either way.
    """
    year, month, day = event
    pairs = []
    if quoted.year is not None:
        pairs.append((quoted.year, year))
    if month:
        pairs.append((quoted.month, month))
        if day and quoted.day is not None:
            pairs.append((quoted.day, day))
    if not pairs:
        return None
    return all(mine == theirs for mine, theirs in pairs)


def date_check(date: str | None, quote: str) -> str:
    """``confirmed``, ``contradicted`` or ``absent`` for an event's date against its quote.

    Confirmed when a date the quote states agrees with ``date``; contradicted
    when the quote states a comparable date, none agrees, and none is part of
    a range or list; absent otherwise - including when the event has no
    readable date.
    """
    parsed = parse_date(date)
    if parsed is None:
        return DATE_CHECK_ABSENT
    event = parsed[:3]
    compared = [(quoted, _agrees(quoted, event)) for quoted in dates_in(quote)]
    compared = [
        (quoted, verdict) for quoted, verdict in compared if verdict is not None
    ]
    if any(verdict for _quoted, verdict in compared):
        return DATE_CHECK_CONFIRMED
    if compared and not any(quoted.joined for quoted, _verdict in compared):
        return DATE_CHECK_CONTRADICTED
    return DATE_CHECK_ABSENT
