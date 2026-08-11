"""Pure rendering of stored analyses into Markdown.

Nothing in this module talks to an LLM, reads settings, or looks at the clock.
Given the same analyses it returns byte-identical Markdown - which is the whole
payoff of extracting typed records: the timeline can be regenerated, re-sorted
or filtered by kind at any time, for free, without re-running inference over a
mailbox that took hours to analyse. ``email-pipeline render`` is exactly that.

Two invariants hold everywhere below, because every string in an analysis is
model-authored and may contain anything at all:

*Structure never depends on content.* No model-authored value is interpolated
raw; it goes through ``_escaped`` (ordinary text) or ``_code_span`` (inside
backticks) first, so the document's skeleton is a function of the *shape* of
the data, not of the characters in it.

*A date is never invented.* Only a strict ISO 8601 date is read; anything else
is reported as unread, with the model's own text shown, rather than being
assigned a position in the chronology the model never claimed.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterable, Sequence

from email_to_disk.analysis.schema import (
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    VerificationGrade,
    grade_for,
)
from email_to_disk.settings import AnalysisSettings

# Rendering is a pure function and callable without settings, so it carries the
# project default rather than requiring one to be threaded to every call site.
DEFAULT_NEAR_MISS_THRESHOLD = AnalysisSettings().near_miss_threshold

MASTER_TIMELINE_TITLE = "Master Communication Timeline"

UNDATED_SECTION_TITLE = "Undated Events"
UNDATED_SECTION_NOTE = (
    "_No date, or a date that is not ISO 8601 - the model's own text is shown as written._"
)
UNREADABLE_DATE_MARKER = "⚠️ date not recognised"

# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

# Strict ISO 8601: YYYY[-MM[-DD[(T| )hh[:mm[:ss[.frac]]][zone]]]]. Nothing else
# is accepted. A German "15.07.2024" is readable to a human but "03/04/2024" is
# not readable to anyone - day-month or month-day is a coin flip - and a sort
# key is the wrong place to gamble, so the whole class is refused rather than
# the safe half of it guessed at.
_ISO_DATE = re.compile(
    r"""
    (?P<year>\d{4})
    (?: - (?P<month>\d{2})
        (?: - (?P<day>\d{2})
            (?: [Tt ] (?P<hour>\d{2})
                (?: : (?P<minute>\d{2}) (?: : (?P<second>\d{2}) (?: \.\d+ )? )? )?
                (?: [Zz] | [+-] \d{2} :? \d{2} )?
            )?
        )?
    )?
    """,
    re.VERBOSE,
)

# Sorts after every real date: 99 is not a month, so no readable date can reach
# it, not even year 9999.
_UNDATED_KEY = (9999, 99, 99, 999999)


def parse_date(value: str | None) -> tuple[int, int, int, int] | None:
    """``(year, month, day, seconds-into-day)`` for a readable date, else ``None``.

    Absent components are 0, so a partial date sorts to the *start* of the
    period it names: ``2024`` < ``2024-07`` < ``2024-07-15`` < ``2024-07-15T09:30``.
    That ordering is derived from the string itself and not from ``Event.precision``,
    which is a separate model-authored field and can disagree with the date it
    describes; the string is also what the timeline prints as its date heading,
    and heading order must not contradict heading text.

    A datetime's offset is parsed but deliberately not applied: the entry is
    filed under the calendar date the model wrote, which is the date the reader
    sees. Time-of-day breaks ties within a day.
    """
    if value is None:
        return None
    match = _ISO_DATE.fullmatch(str(value).strip())
    if match is None:
        return None
    year = int(match["year"])
    month = int(match["month"] or 0)
    day = int(match["day"] or 0)
    hour = int(match["hour"] or 0)
    minute = int(match["minute"] or 0)
    second = int(match["second"] or 0)
    if year < 1 or (month and not 1 <= month <= 12):
        return None
    if day:
        try:
            datetime.date(year, month, day)  # rejects 2024-02-30 and friends
        except ValueError:
            return None
    if hour > 23 or minute > 59 or second > 60:  # 60: leap second
        return None
    return (year, month, day, hour * 3600 + minute * 60 + second)


def _date_sort_key(date: str | None) -> tuple[int, ...]:
    """Sort key for a model-authored date.

    Missing *and* unreadable dates both sort last. Sorting an unreadable value
    to the front - where it lands ahead of every real date - is the worst
    available answer for a value the code failed to read.
    """
    parsed = parse_date(date)
    return _UNDATED_KEY if parsed is None else parsed


def _event_sort_key(entry: tuple[EmailAnalysis, Event]) -> tuple:
    analysis, event = entry
    return (
        _date_sort_key(event.date),
        event.kind.value,
        event.description,
        analysis.folder,
        event.source.file,
    )


def _action_item_sort_key(item: ActionItem) -> tuple:
    return (_date_sort_key(item.due), item.description, item.source.file)


# ---------------------------------------------------------------------------
# Escaping
# ---------------------------------------------------------------------------
#
# Every string in an analysis is written by the model, including the date. A
# newline ends a table or a bullet, a leading "#" opens a heading, a backtick
# closes a code span, a "|" splits a row. All of it is escaped rather than
# stripped: the user has to be able to read what the model actually said,
# especially for a record that failed verification.

# Dangerous anywhere on the line: they close a code span, split a table row,
# open raw HTML, or re-read our own escapes. Backslash must be translated
# first, which str.translate does by construction (one pass, no re-scanning).
_INLINE_SPECIALS = "\\`|<>[]*_~"
_INLINE_ESCAPES = str.maketrans({character: "\\" + character for character in _INLINE_SPECIALS})

# Dangerous only as the first character of a line, so escaped only there.
_BLOCK_STARTERS = ("#", "-", "+", "=", "!", ":")
_ORDERED_ITEM = re.compile(r"^(\d{1,9})([.)])")


def _flatten(text: str | None) -> str:
    """One line, whatever the source did with whitespace.

    ``str.split`` splits on every Unicode whitespace character, so U+2028 and
    U+0085 cannot smuggle a line break past this either.
    """
    return " ".join(str(text or "").split())


def _escaped(text: str | None) -> str:
    """Model-authored text, safe to interpolate into ordinary Markdown."""
    flat = _flatten(text).translate(_INLINE_ESCAPES)
    if flat[:1] in _BLOCK_STARTERS:
        return "\\" + flat
    return _ORDERED_ITEM.sub(r"\1\\\2", flat, count=1)


def _code_span(text: str | None) -> str:
    """Model-authored text inside backticks.

    Backslash escapes do not work inside a code span - the only thing that ends
    one is a backtick run of the opening length - so the fence is widened past
    the longest run in the content instead.
    """
    flat = _flatten(text)
    if not flat:
        return "` `"  # an empty pair of backticks is not a code span at all
    longest = max((len(run) for run in re.findall(r"`+", flat)), default=0)
    fence = "`" * (longest + 1)
    # A code span whose content starts or ends with a backtick needs one space
    # of padding; the renderer strips a single leading+trailing pair back off.
    pad = " " if flat.startswith("`") or flat.endswith("`") else ""
    return f"{fence}{pad}{flat}{pad}{fence}"


def _quote_line(text: str) -> str:
    """A quote flattened onto one line, so a reflowed source cannot break the list."""
    return _flatten(text)


def _truncate(text: str, limit: int = 240) -> str:
    """A quote: flattened, shortened to a visible length, then escaped.

    Escaping last means the limit counts characters the reader sees, and no
    truncation can ever cut an escape sequence in half.
    """
    flat = _quote_line(text)
    if len(flat) > limit:
        flat = flat[: limit - 1].rstrip() + "…"
    return _escaped(flat)


def _date_bits(value: str | None) -> list[str]:
    """The date as shown: bold, plus a marker when it could not be read."""
    shown = _escaped(value)
    if not shown:
        return []
    if parse_date(value) is None:
        return [f"**{shown}**", UNREADABLE_DATE_MARKER]
    return [f"**{shown}**"]


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


def _grade_caveat(verified: bool, overlap: float, near_miss_threshold: float) -> str:
    """The visible mark on a record that did not verify, if any."""
    grade = grade_for(verified, overlap, near_miss_threshold)
    if grade is VerificationGrade.VERIFIED:
        return ""
    if grade is VerificationGrade.NEAR_MISS:
        return " — ⚠️ paraphrased, not found verbatim"
    return " — ⚠️ unverified"


def format_event(
    event: Event, *, show_date: bool = True, near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD
) -> str:
    """One event as a Markdown bullet."""
    label = event.kind.value
    if event.kind is EventKind.OTHER and event.subtype:
        label = f"other: {event.subtype}"
    bits = []
    if show_date and event.date:
        bits.extend(_date_bits(event.date))
    bits.append(_code_span(label))
    bits.append(_escaped(event.description) or "(no description)")
    line = f"- {' '.join(bits)}"
    if event.actors:
        line += f" — {', '.join(_escaped(actor) for actor in event.actors)}"
    line += _grade_caveat(event.verified, event.overlap, near_miss_threshold)
    line += f"\n  - source: {_code_span(event.source.file)} — \"{_truncate(event.source.quote)}\""
    return line


def format_action_item(item: ActionItem) -> str:
    line = f"- {_escaped(item.description) or '(no description)'}"
    if item.owner:
        line += f" — owner: {_escaped(item.owner)}"
    due_bits = _date_bits(item.due) if item.due else []
    if due_bits:
        line += f" — due: {' '.join(due_bits)}"
    if not item.verified:
        line += " — ⚠️ unverified"
    line += f"\n  - source: {_code_span(item.source.file)} — \"{_truncate(item.source.quote)}\""
    return line


def render_email_summary(
    analysis: EmailAnalysis,
    *,
    include_unverified: bool = False,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
) -> str:
    """The human-readable ``email_summary.md`` for one message.

    The prose strategy has no typed records - its whole report *is* the gist -
    so its summary is emitted verbatim, byte-for-byte as the model wrote it.
    That is what keeps the old behaviour switchable rather than approximated,
    and it is the one deliberate exception to escaping: nothing is wrapped
    around that text, so there is no structure of ours for it to break.

    Records whose quote could not be found in the source are hidden unless
    ``include_unverified``. They are still on disk: this is a presentation
    choice, reversible by re-rendering, not a discard.
    """
    if analysis.strategy == "prose":
        return analysis.gist

    lines: list[str] = [f"# {_escaped(analysis.subject) or '(no subject)'}", ""]
    meta = [
        f"- **Sent:** {_escaped(analysis.sent_at) or 'unknown'}",
        f"- **Message UID:** {_escaped(analysis.message_uid) or 'unknown'}",
        f"- **Language:** {_escaped(analysis.language) or 'unknown'}",
        f"- **Model:** {_escaped(analysis.model) or 'unknown'} "
        f"(strategy: {_escaped(analysis.strategy)})",
    ]
    lines.extend(meta)
    lines.append("")

    lines.append("## Gist")
    lines.append("")
    lines.append(_escaped(analysis.gist) or "_No summary produced._")
    lines.append("")

    lines.append("## Participants")
    lines.append("")
    if analysis.participants:
        for participant in analysis.participants:
            address = f" <{_escaped(participant.address)}>" if participant.address else ""
            name = _escaped(participant.name) or "(unnamed)"
            lines.append(f"- {name}{address} — {_escaped(participant.role)}")
    else:
        lines.append("_None recorded._")
    lines.append("")

    def shown(record) -> bool:
        if include_unverified:
            return True
        # A near-miss is grounded but paraphrased: worth showing, marked.
        # Only an unsupported record stays hidden.
        return grade_for(record.verified, record.overlap, near_miss_threshold) is not VerificationGrade.UNSUPPORTED

    events = [e for e in analysis.events if shown(e)]
    items = [a for a in analysis.action_items if shown(a)]

    lines.append("## Events")
    lines.append("")
    if events:
        for event in sorted(events, key=lambda e: (_date_sort_key(e.date), e.description)):
            lines.append(format_event(event))
    else:
        lines.append("_None recorded._")
    lines.append("")

    lines.append("## Action Items")
    lines.append("")
    if items:
        for item in sorted(items, key=_action_item_sort_key):
            lines.append(format_action_item(item))
    else:
        lines.append("_None recorded._")
    lines.append("")

    summary = analysis.verification
    if summary.total:
        hidden = summary.total - summary.verified
        note = f"- **Verification:** {summary.verified}/{summary.total} records verified"
        if hidden and not include_unverified:
            note += f" ({hidden} unverified, hidden - re-render with --include-unverified)"
        elif hidden:
            note += f" ({hidden} unverified, shown and marked)"
        if summary.legacy:
            note += " _(counts migrated from schema 1; discarded records are not represented)_"
        lines.append("## Verification")
        lines.append("")
        lines.append(note)
        lines.append("")

    return "\n".join(lines)


def render_master_timeline(
    analyses: Sequence[EmailAnalysis],
    kinds: Iterable[EventKind | str] | None = None,
    *,
    include_unverified: bool = False,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
) -> str:
    """``MASTER_TIMELINE.md``: every event across every message, date-ordered.

    ``kinds`` optionally filters to a subset of the event vocabulary. Events
    with no date, and events whose date could not be read, get their own
    section rather than being wedged into an invented position in the
    chronology - but an unread date is still printed, so the user can see what
    the model wrote and judge it.
    """
    wanted = _normalise_kinds(kinds)

    dated: list[tuple[EmailAnalysis, Event]] = []
    undated: list[tuple[EmailAnalysis, Event]] = []
    for analysis in analyses:
        for event in analysis.events:
            if not include_unverified and grade_for(
                event.verified, event.overlap, near_miss_threshold
            ) is VerificationGrade.UNSUPPORTED:
                continue
            if wanted is not None and event.kind not in wanted:
                continue
            readable = parse_date(event.date) is not None
            (dated if readable else undated).append((analysis, event))

    dated.sort(key=_event_sort_key)
    undated.sort(key=_event_sort_key)

    lines: list[str] = [f"# {MASTER_TIMELINE_TITLE}", ""]
    lines.append(f"- **Messages analyzed:** {len(analyses)}")
    lines.append(f"- **Events:** {len(dated) + len(undated)}")
    if wanted is not None:
        lines.append(f"- **Filtered to kinds:** {', '.join(sorted(k.value for k in wanted))}")
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.append("## Timeline")
    lines.append("")
    if dated:
        current_date: str | None = None
        for analysis, event in dated:
            if event.date != current_date:
                current_date = event.date
                lines.append(f"### {_escaped(current_date)}")
                lines.append("")
            lines.append(_timeline_entry(analysis, event))
        lines.append("")
    else:
        lines.append("_No dated events._")
        lines.append("")

    if undated:
        lines.append(f"## {UNDATED_SECTION_TITLE}")
        lines.append("")
        lines.append(UNDATED_SECTION_NOTE)
        lines.append("")
        for analysis, event in undated:
            lines.append(_timeline_entry(analysis, event))
        lines.append("")

    lines.append("## Messages")
    lines.append("")
    for analysis in sorted(analyses, key=lambda a: (a.sent_at, a.folder, a.subject)):
        sent = _escaped(analysis.sent_at) or "unknown date"
        lines.append(f"### [{sent}] {_escaped(analysis.subject) or '(no subject)'}")
        lines.append("")
        if analysis.folder:
            lines.append(f"**Folder:** {_code_span(analysis.folder)}")
            lines.append("")
        lines.append(_escaped(analysis.gist) or "_No summary produced._")
        lines.append("")

    return "\n".join(lines)


def _timeline_entry(analysis: EmailAnalysis, event: Event, *, show_date: bool = True) -> str:
    entry = format_event(event, show_date=show_date)
    location = analysis.folder or analysis.subject or analysis.message_uid
    if location:
        entry += f"\n  - message: {_code_span(location)}"
    return entry


def _normalise_kinds(kinds: Iterable[EventKind | str] | None) -> set[EventKind] | None:
    if kinds is None:
        return None
    resolved = {EventKind.coerce(k) for k in kinds}
    return resolved or None
