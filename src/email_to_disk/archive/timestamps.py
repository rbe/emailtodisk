"""One way to write a timestamp, so every artifact agrees on what one looks like.

Raised by the project owner: *"any timestamp should include date, time with
seconds."* It was a real inconsistency rather than a preference - the archive
held four different renderings of the same idea:

- ``datetime.now().isoformat()`` in eight places, carrying **microseconds**,
  which is noise nobody reads and diff churn in files that are otherwise stable;
- ``isoformat(timespec="seconds")`` in two;
- ``time.strftime("%Y-%m-%dT%H:%M:%S")`` in `control.py`;
- and a display path in `storage.py` that dropped **seconds entirely**.

**Seconds, always, and never more.** Second precision is what a human reads and
what an operator needs to line an artifact up against a log line; microseconds
say a run happened at a moment no clock in this system meaningfully measures.

**This is for the pipeline's own timestamps, not for extracted dates.** A record
extracted from a document gets the precision its text supports and no more -
inventing ``00:00:00`` for a day named without a time is exactly the fabrication
[feature 30](../../../docs/features/30-time-of-day-on-records.md) is built to
refuse. ``DatePrecision`` governs those; this module governs "when did this
pipeline do this".
"""

from __future__ import annotations

from datetime import datetime

#: The one format: ISO 8601, local time, seconds.
TIMESPEC = "seconds"


def now() -> str:
    """This moment, as every artifact in the archive writes it."""
    return datetime.now().isoformat(timespec=TIMESPEC)


def stamp(moment: datetime) -> str:
    """A given moment in the same shape as ``now()``."""
    return moment.isoformat(timespec=TIMESPEC)


def readable(moment: datetime) -> str:
    """For display beside prose, where the ``T`` reads as noise.

    Keeps the seconds. The display path this replaces dropped them, so two
    events in the same minute were indistinguishable in a rendered summary -
    which is the same information loss `DatePrecision` exists to make visible
    rather than silent.
    """
    return moment.strftime("%Y-%m-%d %H:%M:%S")
