"""The archive's one frame of time: moments are instants, days belong to one declared zone.

Decided by the owner as ADR-0012 (a) and
closing audit L4. Before it, every source
time was converted to the importing machine's local clock and stored without an
offset, so the same archive filed and ordered differently depending on whose
laptop ran the import, and a mail from a UTC server at 23:30 landed on a
different day from the chat line it answered.

Three rules, and this module is the only place they are spelled out:

1. **A moment is an instant.** Ordering compares instants (``instant_key``),
   never wall-clock strings: ``23:30 +00:00`` comes before ``00:40 +01:00`` on
   the next day, whatever the digits say.
2. **A day belongs to one declared zone.** ``time_zone`` (a setting, default
   ``Europe/Berlin``) decides which calendar day and month a moment is filed
   under: folder names, day headings, month shards, and any date filter over
   send times. It is never the machine's own zone.
3. **What the source stated is kept.** A mail ``Date`` header's own offset stays
   in ``unit_metadata.json`` (the owner's settled half of #32), and a reader is
   shown it where it differs from the declared zone (``shown``). A source that
   states no offset - a WhatsApp line, a file's mtime, a stamp written by this
   archive before #32 - is read *in* the declared zone.

**Not for extracted dates.** An ``Event.date`` is what the text says, in its
writer's frame, which the archive cannot know; it is kept and compared exactly
as written (feature 30).
**Not for the pipeline's own clock** either: ``timestamps.now()`` records when
this machine did something, which is a fact about the machine.

A wall time that a zone skips (the spring-forward gap) or repeats (the
fall-back hour) is read with ``fold=0``: the earlier of the two readings, the
offset in force before the change. That is deterministic, which is the property
that matters when nothing in the source can say which was meant.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

#: The zone an archive files in unless ``time_zone`` names another. The one the
#: archive's owner lives in, and the one every naive stamp in an archive written
#: before #32 was taken in.
DEFAULT_TIME_ZONE = "Europe/Berlin"


@lru_cache(maxsize=None)
def load_zone(name: str) -> ZoneInfo:
    """The IANA zone ``name``, or ``ValueError`` saying what to write instead."""
    text = str(name or "").strip()
    if not text:
        raise ValueError(
            "time_zone: empty. Name an IANA time zone such as 'Europe/Berlin'."
        )
    try:
        return ZoneInfo(text)
    except (ZoneInfoNotFoundError, ValueError):
        # ValueError is what ZoneInfo raises for a malformed key ("../etc").
        raise ValueError(
            f"time_zone: {text!r} is not a time zone this machine knows. Use an IANA "
            f"name such as 'Europe/Berlin' or 'America/New_York'. If every name "
            f"fails, this system has no time zone database: install the 'tzdata' "
            f"package."
        ) from None


def zone_of(zone: tzinfo | str) -> tzinfo:
    """``zone`` as a ``tzinfo``, loading it when it is a name."""
    return load_zone(zone) if isinstance(zone, str) else zone


def zone_name(zone: tzinfo | str) -> str:
    """The name a zone is written down under: its IANA key where it has one."""
    if isinstance(zone, str):
        return zone
    return str(getattr(zone, "key", "") or zone)


def read_in(value: datetime, zone: tzinfo | str) -> datetime:
    """``value`` as an aware moment. A naive value is wall time in ``zone``."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=zone_of(zone))
    return value


def parse(text: object, zone: tzinfo | str) -> datetime | None:
    """A stored ISO 8601 stamp as an aware moment, or None when it is not one.

    An offset-less stamp is read in ``zone``. A trailing ``Z`` is accepted, which
    ``datetime.fromisoformat`` only learned in Python 3.11.
    """
    if isinstance(text, datetime):
        return read_in(text, zone)
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        value = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return read_in(value, zone)


def filed(value: object, zone: tzinfo | str) -> datetime | None:
    """The moment on the declared zone's wall clock (aware), or None if unreadable."""
    moment = parse(value, zone)
    return None if moment is None else moment.astimezone(zone_of(zone))


def stamp_in(value: object, zone: tzinfo | str) -> str:
    """ISO 8601 to the second in the declared zone, with its offset; "" if unreadable.

    ``2024-03-14T00:30:00+01:00``. Its first ten characters are the filing day
    and its first seven the filing month, which is what lets a derived store keep
    comparing prefixes.
    """
    moment = filed(value, zone)
    return "" if moment is None else moment.isoformat(timespec="seconds")


def instant_key(value: object, zone: tzinfo | str) -> str:
    """UTC ISO 8601 to the second; "" if unreadable. Sorts exactly as the instants do.

    Every key carries the same ``+00:00`` suffix, so comparing two keys as text
    compares the instants - including inside the fall-back hour, where two
    declared-zone stamps can share a wall time.
    """
    moment = filed(value, zone)
    if moment is None:
        return ""
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def day_of(value: object, zone: tzinfo | str) -> str:
    """``YYYY-MM-DD`` the moment is filed under, or ""."""
    return stamp_in(value, zone)[:10]


def month_of(value: object, zone: tzinfo | str) -> str:
    """``YYYY-MM`` the moment is filed under, or ""."""
    return stamp_in(value, zone)[:7]


def offset_text(moment: datetime) -> str:
    """``+01:00`` / ``-04:00`` / ``+05:45``: the offset as ISO 8601 writes it."""
    offset = moment.utcoffset() or timedelta(0)
    sign = "-" if offset < timedelta(0) else "+"
    minutes = abs(int(offset.total_seconds())) // 60
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def stated_offset_differs(value: object, zone: tzinfo | str) -> bool:
    """Does the stamp state an offset other than the declared zone's at that instant?

    A stamp that states none (read in the zone) never differs.
    """
    if isinstance(value, datetime):
        stated = value
    else:
        raw = str(value or "").strip()
        if raw.endswith(("Z", "z")):
            raw = raw[:-1] + "+00:00"
        try:
            stated = datetime.fromisoformat(raw)
        except ValueError:
            return False
    if stated.tzinfo is None or stated.utcoffset() is None:
        return False
    return stated.utcoffset() != stated.astimezone(zone_of(zone)).utcoffset()


#: How ``shown`` writes a moment, by the precision its source stated.
_CLOCKS = {"second": "%Y-%m-%d %H:%M:%S", "minute": "%Y-%m-%d %H:%M"}


def shown(value: object, zone: tzinfo | str, precision: str = "second") -> str:
    """For a reader: the declared zone's wall clock, and the source's own where it differs.

    ``2024-03-14 00:30:00``, or, for a mail whose ``Date`` said ``+0000``,
    ``2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)``. A value that is
    not a readable stamp is returned as it was written rather than hidden.
    ``precision`` is "second", "minute" or "day"; an unknown one is "second".
    A day is only the day in the declared zone, without the source's clock.
    """
    original = parse(value, zone)
    if original is None:
        return str(value or "").strip()
    filed = original.astimezone(zone_of(zone))
    if precision == "day":
        return filed.strftime("%Y-%m-%d")
    pattern = _CLOCKS.get(precision, _CLOCKS["second"])
    text = filed.strftime(pattern)
    if not stated_offset_differs(value, zone):
        return text
    return f"{text} (sent {original.strftime(pattern)} {offset_text(original)})"


def as_written(value: object) -> str:
    """The stamp's own wall clock without its offset: ``2024-03-13T23:30:00``.

    What the extraction prompt's ``Message timestamp`` line shows. The model
    uses it only to resolve words like "morgen" and "diesen Freitag", which
    mean the *writer's* day, so a mail is shown the sender's own clock; and the
    line keeps the shape it had before stamps carried offsets. An unreadable
    value is returned as written.
    """
    raw = str(value or "").strip()
    probe = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        moment = datetime.fromisoformat(probe)
    except ValueError:
        return raw
    return moment.replace(tzinfo=None).isoformat()


def from_timestamp(epoch: float, zone: tzinfo | str) -> datetime:
    """A POSIX timestamp (a file's mtime) as an aware moment in the declared zone."""
    return datetime.fromtimestamp(epoch, tz=zone_of(zone))


def now(zone: tzinfo | str) -> datetime:
    """This instant in the declared zone, to the second.

    For a moment the archive has to invent (a mail with no ``Date``), which is
    then marked ``date_synthesised`` by its caller.
    """
    return datetime.now(tz=zone_of(zone)).replace(microsecond=0)
