"""``--said-since`` and ``--said-until`` against a time that states a day, a minute or a second.

A stored ``said_at`` is the declared zone's wall clock to the second, and
``said_at_precision`` says what the source stated: a ``day`` (the clock reads
midnight and means nothing), a ``minute`` (the seconds read 00 and mean
nothing) or a ``second``. A bound may be a year, a month, a day or a time down
to the second.

**The rule: a time matches a bound when any instant of the period it states
could.** A line stated as 14:41 may have been sent at 14:41:00 or 14:41:59, so
``--said-since 14:41:30`` keeps it and so does ``--said-until 14:41:30``;
dropping it would claim it was said outside a window it may well lie in. The
period of a time is ``[said_at, said_at + one unit of its precision)``:

- ``--said-since B`` keeps a time whose period ends after the start of ``B``;
- ``--said-until B`` keeps a time whose period starts before the first instant
  after ``B`` (`analysis.schema.exclusive_after`, so a partial bound still
  includes the period it names: ``--said-until 2024-12`` keeps December).

A bound no finer than the time's precision decides as the plain comparison
always did; only a bound finer than the precision (a time of day against a
day-precise time, a second against a minute-precise one) differs, and there
only by keeping what the plain comparison dropped. A time nothing dated
(NULL) matches neither bound.
"""

from __future__ import annotations

import re

from email_to_disk.analysis.schema import exclusive_after, parse_date

_PREFIX = re.compile(
    r"(?P<year>\d{4})"
    r"(?:-(?P<month>\d{2})"
    r"(?:-(?P<day>\d{2})"
    r"(?:[Tt ](?P<hour>\d{2})"
    r"(?::(?P<minute>\d{2})"
    r"(?::(?P<second>\d{2}))?)?)?)?)?"
)

_WALL = "%Y-%m-%dT%H:%M:%S"


def floor(value: str) -> str | None:
    """The first instant of the period ``value`` names, ``YYYY-MM-DDTHH:MM:SS``; None if unreadable.

    ``2024-12`` is ``2024-12-01T00:00:00``; ``2024-03-12 14:41`` and
    ``2024-03-12T14:41`` are both ``2024-03-12T14:41:00``. A zone or offset
    suffix is not read: bounds are on the declared zone's wall clock.
    """
    match = _PREFIX.match((value or "").strip())
    if match is None or parse_date(value) is None:
        return None
    parts = match.groupdict(default="")
    return (
        f"{parts['year']}-{parts['month'] or '01'}-{parts['day'] or '01'}"
        f"T{parts['hour'] or '00'}:{parts['minute'] or '00'}:{parts['second'] or '00'}"
    )


def said_at_bounds(column: str, precision: str, since: str, until: str) -> tuple[str, list]:
    """``(SQL, params)`` keeping the rows whose stated period could lie inside the bounds; ``("", [])`` for none.

    ``column`` and ``precision`` are the ``said_at`` and ``said_at_precision``
    expressions of one table alias. A bound that does not read falls back to
    the plain comparison, as it did before.
    """
    clauses: list[str] = []
    params: list = []
    if since:
        start = floor(since)
        if start is None:
            clauses.append(f"{column} >= ?")
            params.append(since)
        else:
            clauses.append(f"strftime('{_WALL}', {column}, {_step(precision)}) > ?")
            params.append(start)
    if until:
        after = exclusive_after(until)
        if after is None:
            clauses.append(f"{column} <= ?")
            params.append(until)
        else:
            clauses.append(f"strftime('{_WALL}', {column}) < ?")
            params.append(floor(after) or after)
    return " AND ".join(clauses), params


def _step(precision: str) -> str:
    """The SQLite modifier that moves a time to the end of the period its precision states."""
    return (
        f"CASE {precision} WHEN 'day' THEN '+1 day' WHEN 'minute' THEN '+1 minute' ELSE '+1 second' END"
    )
