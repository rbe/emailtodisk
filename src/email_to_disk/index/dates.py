"""When a record is filed in time: the rule the index, `query` and the timeline share.

A record's ``date`` is what the model wrote, and it is always shown as written.
It *files* the record - is compared by ``--since``/``--until``, groups it on the
timeline, makes it overdue - only when both hold:

- it is a date this archive reads (`analysis.schema.parse_date`: ISO ``YYYY``,
  ``YYYY-MM``, ``YYYY-MM-DD``, optionally with a time). "unbekannt" or "Anfang
  März" compared as text matched ``--since 2025-01`` (bug 130);
- its own quote does not contradict it (bug 107, decided 15 November). An event
  quoting "am 12.07.2024" dated ``2024-12-07`` stays, verified, and is filed as
  undated with its date marked as contradicting the quote.

Anything else is undated. The index stores the result as ``events.date_filed``
so every reader compares the same thing, and ``date`` keeps the raw text.
`analysis.schema.filed_date` is the same contradiction rule for what reads
``analysis.json`` directly (the markdown shards); the ISO half is the index's.
"""

from __future__ import annotations

from email_to_disk.analysis.schema import (
    DATE_CHECK_ABSENT,
    DATE_CHECK_CONFIRMED,
    DATE_CHECK_CONTRADICTED,
    exclusive_after,
    parse_date,
)

#: `Event.date_check` values (bug 107). ``""`` is never checked.
CONFIRMED = DATE_CHECK_CONFIRMED
CONTRADICTED = DATE_CHECK_CONTRADICTED
ABSENT = DATE_CHECK_ABSENT
#: What `query --date-check` calls ``""``.
UNCHECKED = "unchecked"

#: Why a record with a date is filed as undated.
UNREADABLE = "unreadable"


def period_over(date: str | None, today: tuple[int, int, int]) -> bool:
    """True once the whole period ``date`` names has ended by ``today`` (bug 108).

    A partial date names a period, not its first day: ``2024-07`` is due by the
    end of July, so it is overdue from 1 August, and ``2024`` from 1 January
    2025. Compared by day, because ``as_of`` is a day: a time on the date does
    not make it overdue the same afternoon.
    """
    stamp = parse_date(date)
    if stamp is None:
        return False
    year, month, day, _ = stamp
    period = (
        f"{year:04d}"
        + (f"-{month:02d}" if month else "")
        + (f"-{day:02d}" if day else "")
    )
    after = parse_date(exclusive_after(period))
    return after is not None and after[:3] <= today


def filed_date(date: str | None, date_check: str = "") -> str | None:
    """The date that files a record, or None when it counts as undated."""
    text = str(date or "").strip()
    if not text or date_check == CONTRADICTED or parse_date(text) is None:
        return None
    return text


def date_problem(date: str | None, date_check: str = "") -> str:
    """Why a record that has a date is filed as undated: '' | contradicted | unreadable."""
    text = str(date or "").strip()
    if not text:
        return ""
    if date_check == CONTRADICTED:
        return CONTRADICTED
    if parse_date(text) is None:
        return UNREADABLE
    return ""


def known_to(filed: str | None) -> str:
    """How much of a filed date is known: '' (undated) | year | month | day."""
    text = str(filed or "")
    if not text:
        return ""
    if len(text) >= 10:
        return "day"
    if len(text) >= 7:
        return "month"
    return "year"


def period_key(filed: str | None) -> str:
    """The timeline group a filed date belongs to: ``2024-07``, or ``2024`` for a year only.

    A year-only date sorts before its year's first month (``"2024" < "2024-01"``),
    which is where `parse_date` already orders a partial date: at the start of
    the period it names. Undated is not a key; it has its own block.
    """
    text = str(filed or "")
    return text[:7] if len(text) >= 7 else text[:4]


def date_problem_text(date: str, problem: str) -> str:
    """One line for a reader: what is wrong with a shown date, and where it is filed."""
    if problem == CONTRADICTED:
        return f"date {date} contradicts its quote - filed as undated"
    if problem == UNREADABLE:
        return f'date "{date}" is not a date this archive reads - filed as undated'
    return ""
