"""Pure rendering of stored analyses into Markdown.

Nothing in this module talks to an LLM, reads settings, or looks at the clock.
Given the same analyses it returns byte-identical Markdown - which is the whole
payoff of extracting typed records: the timeline can be regenerated, re-sorted
or filtered by kind at any time, for free, without re-running inference over a
archive that took hours to analyse. ``corpus render`` is exactly that.

Two invariants hold everywhere below, because every string in an analysis is
model-authored and may contain anything at all:

*Structure never depends on content.* No model-authored value is interpolated
raw; it goes through ``_escaped`` (ordinary text) or ``_code_span`` (inside
backticks) first, so the document's skeleton is a function of the *shape* of
the data, not of the characters in it.

*A date is never invented.* Only a strict ISO 8601 date is read; anything else
is reported as unread, with the model's own text shown, rather than being
assigned a position in the chronology the model never claimed.

*One fact, one line.* A record is a bullet that says when and what, and under
it one labelled line for each further fact. A line without content is not
written.

*Who said it is worded here, never worked out here.* Under each record the
lines ``said by:``, ``said to:`` and ``said at:`` name who said it, to whom and
when (feature 40). The caller
computes it with the functions ``index`` uses (``attribution.unit_spans`` and
``attribute``) and hands it in; without it, no renderer writes these lines.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import tzinfo

from email_to_disk.analysis.attribution import (
    LOCATION_AMBIGUOUS,
    LOCATION_CITATION,
    LOCATION_NO_SOURCE,
    LOCATION_QUOTE,
    LOCATION_UNLOCATED,
    Attribution,
)
from email_to_disk.analysis.links import UnitLinks, encode_path as _encode_path
from email_to_disk.analysis.schema import (
    ADDED_FROM_ACTION_ITEM,
    NEAR_MISS_REASON,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    ParticipantSource,
    SourceRef,
    VerificationGrade,
    CONTRADICTED_DATE_MARKER,
    DATE_CHECK_CONTRADICTED,
    filed_date,
    grade_for,
    has_time_of_day,
    parse_date,
)
from email_to_disk.analysis.review import (
    REVIEW_ADDED,
    REVIEW_AMENDED,
    is_hidden,
    was_values,
)
from email_to_disk.analysis.verify import PARTIAL_WORD_REASON
from email_to_disk.archive import time_frame
from email_to_disk.archive.annotations import Annotation
from email_to_disk.archive.envelope import Evidence, Moment, Party, SpanKind
from email_to_disk.settings import AnalysisSettings

# Rendering is a pure function and callable without settings, so it carries the
# project defaults rather than requiring them to be threaded to every call site.
# The pipeline passes its own values; tests/test_time_frame_render.py checks the
# zone reaches the files the pipeline writes.
DEFAULT_NEAR_MISS_THRESHOLD = AnalysisSettings().near_miss_threshold
DEFAULT_ZONE = time_frame.DEFAULT_TIME_ZONE

MASTER_TIMELINE_TITLE = "Master Communication Timeline"

UNDATED_SECTION_TITLE = "Undated Events"
UNDATED_SECTION_NOTE = (
    "_No date, a date that is not ISO 8601, or a date its own quote contradicts"
    " - the model's own text is shown as written._"
)
UNREADABLE_DATE_MARKER = "⚠️ date not recognised"

# One of the ``verification_reason`` values ``verify.py`` writes ("" | quote |
# near-miss | partial-word | missing-source | confidence, as the field's own
# comment in ``schema.py`` and the extraction schema's enum both say). Named
# here because presentation words it differently: it is the reason a record can
# fail with its quote intact.
LOW_CONFIDENCE_REASON = "confidence"

# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

# ``parse_date`` and the strict-ISO rule behind it live in ``schema.py``: what a
# date string may contain is a property of the data, not of this renderer, and
# verification needs the same answer to check ``precision`` against ``date``.

# Sorts after every real date: 99 is not a month, so no readable date can reach
# it, not even year 9999.
_UNDATED_KEY = (9999, 99, 99, 999999)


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
        _date_sort_key(filed_date(event)),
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
_INLINE_ESCAPES = str.maketrans(
    {character: "\\" + character for character in _INLINE_SPECIALS}
)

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


def _truncate(text: str, limit: int = 240) -> str:
    """A quote: flattened, shortened to a visible length, then escaped.

    Escaping last means the limit counts characters the reader sees, and no
    truncation can ever cut an escape sequence in half.
    """
    flat = _flatten(text)
    if len(flat) > limit:
        flat = flat[: limit - 1].rstrip() + "…"
    return _escaped(flat)


def _date_bits(value: str | None, *, contradicted: bool = False) -> list[str]:
    """The date as shown: bold, plus a marker when it could not be read or its quote says otherwise."""
    shown = _escaped(value)
    if not shown:
        return []
    if parse_date(value) is None:
        return [f"**{shown}**", UNREADABLE_DATE_MARKER]
    if contradicted:
        return [f"**{shown}**", CONTRADICTED_DATE_MARKER]
    return [f"**{shown}**"]


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


def _grade_caveat(
    verified: bool,
    overlap: float,
    near_miss_threshold: float,
    verification_reason: str,
) -> str:
    """The visible mark on a record that did not verify, if any.

    ``grade_for`` decides the bucket and is not consulted about the wording:
    the grade stays a function of ``(verified, overlap, near_miss_threshold,
    verification_reason)`` so counts, conversations and ``reverify`` keep
    agreeing with what is shown. The reason reaches ``grade_for`` because a
    ``near-miss`` record grades near-miss at any overlap (audit RV1).

    Which caveat a *failing* record gets does depend on ``verification_reason``,
    because a near-miss is not one thing. ``verify_analysis`` checks the quote
    first and ``min_confidence`` after, so a record whose quote matched verbatim
    and whose confidence was low is stored ``verified=False`` with overlap near
    1.0 - the highest-overlap failure there is, and the one the overlap alone
    reads as "paraphrased". It was not paraphrased. The stored reason is the
    only thing that can tell those two apart, so the caption reads it.
    """
    grade = grade_for(
        verified, overlap, near_miss_threshold, verification_reason=verification_reason
    )
    if grade is VerificationGrade.VERIFIED:
        return ""
    if grade is VerificationGrade.NEAR_MISS:
        if verification_reason == LOW_CONFIDENCE_REASON:
            return "⚠️ low confidence"
        # A one-letter difference can be OCR noise or a changed word ("keine"
        # for "eine"); only the source can say which, so the caption sends the
        # reader there rather than calling it a paraphrase (audit RV1).
        if verification_reason == NEAR_MISS_REASON:
            return "⚠️ one character differs from the source; check the original"
        if verification_reason == PARTIAL_WORD_REASON:
            return "⚠️ found only inside a longer word; check the original"
        return "⚠️ paraphrased, not found verbatim"
    return "⚠️ unverified"


def _caveat_of(
    record: Event | ActionItem | Participant, near_miss_threshold: float
) -> str:
    return _grade_caveat(
        record.verified,
        record.overlap,
        near_miss_threshold,
        record.verification_reason,
    )


def _review_caption(record: object) -> str:
    """The mark on a record a human corrected (feature 41), if any.

    Labelled like an off-channel note so it cannot be read as the model's
    claim, and it names what was replaced so the reader can judge both.
    """
    review = getattr(record, "review", "")
    if review == REVIEW_ADDED:
        return "*added by review*"
    if review != REVIEW_AMENDED:
        return ""
    was = was_values(record)
    if not was:
        return "*amended by review*"
    shown = "; ".join(
        f"{name} {_review_value(value)}" for name, value in sorted(was.items())
    )
    return f"*amended by review* (was: {shown})"


def _review_value(value: object) -> str:
    if value in (None, "", []):
        return "(none)"
    if isinstance(value, list):
        return _code_span(", ".join(str(part) for part in value))
    return _code_span(str(value))


def _source_lines(
    ref: SourceRef, link: str | None, transcript_of: str = "", audio_inside: str = ""
) -> list[str]:
    """The citation: the quote, then the file, as a link when one could be resolved and as code when not.

    ``transcript_of`` is the audio file the cited text is a machine's reading
    of (feature 42): the file's line then ends by saying so. ``audio_inside`` is
    the ZIP whose sidecar mixes machine-heard members with written text: the
    line then says it *may* be a transcript.
    """
    shown = _code_span(ref.file)
    if link:
        shown = f"[{shown}]({link})"
    source = f"source: {shown}"
    if transcript_of:
        source += f" — machine transcript of {_code_span(transcript_of)}"
    elif audio_inside:
        source += (
            f" — may be a machine transcript (audio inside {_code_span(audio_inside)})"
        )
    return [f'quote: "{_truncate(ref.quote)}"', source]


#: What a file in a ``derived`` mapping is: the text is a machine's reading of another file.
DERIVED_TRANSCRIPT = "transcript"
#: ... or a ZIP's sidecar that holds machine-heard members beside written text.
DERIVED_CONTAINS_TRANSCRIPT = "contains_transcript"


def _audio_inside(derived: Mapping[str, str] | None, file: str) -> str:
    """The ZIP whose sidecar ``file`` is, when it holds audio's transcript among written text, or ""."""
    if not derived or derived.get(file) != DERIVED_CONTAINS_TRANSCRIPT:
        return ""
    return file[: -len(".md")] if file.endswith(".md") and len(file) > 3 else file


def _transcript_of(derived: Mapping[str, str] | None, file: str) -> str:
    """The audio file ``file`` is a transcript of (``audio_1.ogg.md`` -> ``audio_1.ogg``), or "".

    ``derived`` maps a cited file to how its text came to be; only
    ``transcript`` marks a record. The caller works it out from the folder
    (`attribution.source_of`): render reads no files.
    """
    if not derived or derived.get(file) != DERIVED_TRANSCRIPT:
        return ""
    return file[: -len(".md")] if file.endswith(".md") and len(file) > 3 else file


class DerivedFiles:
    """Which cited files are derived, for a document that holds records from many units.

    Kept with the analysis *object*, as `WhoSaid` is, since two units can share
    a folder name and a file name. A unit not added is rendered unmarked.
    """

    def __init__(
        self, units: Iterable[tuple[EmailAnalysis, Mapping[str, str]]] = ()
    ) -> None:
        self._units: dict[int, tuple[EmailAnalysis, Mapping[str, str]]] = {}
        for analysis, derived in units:
            self.add(analysis, derived)

    def add(self, analysis: EmailAnalysis, derived: Mapping[str, str]) -> None:
        self._units[id(analysis)] = (analysis, derived)

    def transcript_of(self, analysis: EmailAnalysis, file: str) -> str:
        held = self._units.get(id(analysis))
        return "" if held is None else _transcript_of(held[1], file)

    def audio_inside(self, analysis: EmailAnalysis, file: str) -> str:
        held = self._units.get(id(analysis))
        return "" if held is None else _audio_inside(held[1], file)


# ---------------------------------------------------------------------------
# Who said it, to whom, and when
# ---------------------------------------------------------------------------
#
# Every name here is a string from someone else's file - a display name, an
# attribution line, a salutation, a closing - so it is escaped exactly like
# model text. Nothing is resolved: render has no person model, and a name is
# shown as the source states it.

#: Why nobody can be named, by where the quote was (not) found.
_UNKNOWN_BECAUSE = {
    LOCATION_AMBIGUOUS: "ambiguous: the quote is in text by more than one author",
    LOCATION_UNLOCATED: "unlocated: the quote is not found in any one author's text",
    LOCATION_NO_SOURCE: "no-source: the cited file is missing or empty",
}

#: At most this many parties per role, the rest counted. A chat message with no
#: reply target is addressed to everyone else in the conversation.
SAID_PARTIES_SHOWN = 6

_PARTY_LIMIT = 120
_WRITTEN_LIMIT = 60


class WhoSaid:
    """Who said each record, for a document that holds records from many units.

    A unit's attributions are kept with its analysis *object*, not its folder
    name: two units can share a name (``links.build_unit_paths`` refuses to
    link either), and an attribution is a fact about one unit's own files.
    Within a unit, a record's attribution is a function of its citation - the
    file and the quote - so that is the key there. A unit not added is
    rendered without the line.
    """

    def __init__(
        self,
        units: Iterable[tuple[EmailAnalysis, Mapping[SourceRef, Attribution]]] = (),
    ) -> None:
        self._units: dict[
            int, tuple[EmailAnalysis, Mapping[SourceRef, Attribution]]
        ] = {}
        for analysis, said in units:
            self.add(analysis, said)

    def add(
        self, analysis: EmailAnalysis, said: Mapping[SourceRef, Attribution]
    ) -> None:
        # Held beside its id, so the id cannot pass to another object while this lives.
        self._units[id(analysis)] = (analysis, said)

    def of(self, analysis: EmailAnalysis, source: SourceRef) -> Attribution | None:
        held = self._units.get(id(analysis))
        return None if held is None else held[1].get(source)


def _how(evidence: str) -> str:
    """`` (headers)``: how a claim was known, or nothing when nothing says."""
    if not evidence or evidence == Evidence.UNKNOWN.value:
        return ""
    return f" ({_escaped(evidence)})"


def _parties(parties: Iterable[Party | None], *, disputed: bool = False) -> str:
    """``Anna <a@x>; Bob (headers)``: each party as stated, with how it was known.

    The bracket stands once, at the end, when it holds for every party, and at
    each party when they differ. Parties are parted by a semicolon, so a
    "Nachname, Vorname" cannot be read as two people.
    """
    stated = [party for party in parties if party is not None and _flatten(party.value)]
    known = [_how(party.evidence) for party in stated]
    alike = len(set(known)) == 1
    if not alike:
        # A party without a bracket would read as sharing the next one's.
        known = [how or f" ({Evidence.UNKNOWN.value})" for how in known]
    if disputed:
        known = [f"{how[:-1]}, disputed)" if how else " (disputed)" for how in known]
    text = "; ".join(
        _truncate(party.value, _PARTY_LIMIT) + ("" if alike else how)
        for party, how in zip(stated[:SAID_PARTIES_SHOWN], known)
    )
    if len(stated) > SAID_PARTIES_SHOWN:
        text += f" and {len(stated) - SAID_PARTIES_SHOWN} more"
    return text + known[0] if alike else text


def _clock(moment: Moment | None, zone: tzinfo | str) -> str:
    """A stated time to the precision stated, by ``time_frame.shown``'s rule; "" when it does not read.

    The declared zone's clock, and the source's own where it stated a
    different offset. A day is only the day.
    """
    stamp = (moment.stamp or "").strip() if moment is not None else ""
    if not stamp:
        return ""
    try:
        if time_frame.parse(stamp, zone) is None:
            return ""
        return time_frame.shown(stamp, zone, moment.precision)
    except (ValueError, OverflowError):
        return ""


def _when(moment: Moment | None, zone: tzinfo | str) -> str:
    """When it was said, with how that is known; unknown with what was written when it did not read."""
    shown = _clock(moment, zone)
    if shown:
        return shown + _how(moment.evidence)
    written = _flatten(moment.text or moment.stamp) if moment is not None else ""
    return f'unknown ("{_truncate(written, _WRITTEN_LIMIT)}")' if written else "unknown"


def _is_placed(said: Attribution) -> bool:
    """Whether somebody can be named: the quote was placed, or a correction says who said it.

    A correction (evidence ``review``) counts even where the quote could not be
    placed: the human read the text the cues could not.
    """
    return said.location in (LOCATION_QUOTE, LOCATION_CITATION) or any(
        party.evidence == Evidence.REVIEW.value
        for party in (*said.envelope.authors, *said.envelope.addressees)
    )


def _said_lines(said: Attribution, zone: tzinfo | str) -> list[str]:
    """By whom a record was said, to whom, when, and what kind of text it was read from."""
    if not _is_placed(said):
        reason = (
            _UNKNOWN_BECAUSE.get(said.location)
            or _escaped(said.location)
            or "unlocated"
        )
        return [f"said by: unknown ({reason})"]
    envelope, span = said.envelope, said.span
    by = _parties(envelope.authors, disputed="author" in envelope.disputed)
    to = _parties(envelope.addressees, disputed="addressees" in envelope.disputed)
    lines = [f"said by: {by or 'unknown'}"]
    signer = _parties((envelope.signed_by,))
    if signer:
        lines.append(f"signed by: {signer}")
    lines.append(f"said to: {to or ('the public' if envelope.public else 'unknown')}")
    lines.append(f"said at: {_when(envelope.said_at, zone)}")
    passer = _parties((envelope.passed_on_by,))
    if passer:
        passed_at = _clock(envelope.passed_on_at, zone)
        if passed_at:
            passer += f" at {passed_at}{_how(envelope.passed_on_at.evidence)}"
        lines.append(f"passed on by: {passer}")
    if said.location == LOCATION_CITATION:
        # Its span is only the file's first statement, so says nothing of where the quote is.
        lines.append("read from: the whole file, the quote is not in one passage")
    elif span is not None:
        read_from = []
        if span.kind == SpanKind.QUOTED.value:
            read_from.append("quoted history")
        elif span.kind == SpanKind.FORWARDED.value:
            read_from.append("a forwarded message")
        if span.reference_only:
            read_from.append("the previous burst")
        if read_from:
            lines.append("read from: " + ", ".join(read_from))
    other = sorted(envelope.disputed - {"author", "addressees"})
    if other:
        lines.append("disputed: " + ", ".join(_escaped(field) for field in other))
    return lines


def _shared_said_lines(
    records: Sequence[Event | ActionItem],
    said: Mapping[SourceRef, Attribution] | None,
    zone: tzinfo | str,
) -> list[str]:
    """The lines that most records of one unit share, or [] when no two do.

    A summary states them once, and a record then says only who said it when
    that differs. Nothing is shared when a record has no attribution at all: it
    would read as said by the sender of the others.
    """
    if not said or any(record.source not in said for record in records):
        return []
    counted = Counter(
        tuple(_said_lines(said[record.source], zone))
        for record in records
        if _is_placed(said[record.source])
    )
    lines, count = counted.most_common(1)[0] if counted else ((), 0)
    return list(lines) if count > 1 else []


def _record(headline: str, details: Iterable[str]) -> str:
    """One bullet, with one indented line for each further fact."""
    return "\n  - ".join([f"- {headline}", *details])


def _shared_details(
    record: Event | ActionItem,
    *,
    near_miss_threshold: float,
    source_link: str | None,
    annotations: Sequence[Annotation],
    said: Attribution | None,
    zone: tzinfo | str,
    transcript_of: str,
    audio_inside: str,
    shared_said: Sequence[str],
) -> list[str]:
    """The lines an event and an action item have in common: warnings, notes, citation, who said it."""
    lines = [
        _caveat_of(record, near_miss_threshold),
        _review_caption(record),
        *(
            _annotation_caption(note)
            for note in annotations
            if note.matches(record.source)
        ),
        *_source_lines(record.source, source_link, transcript_of, audio_inside),
    ]
    said_lines = _said_lines(said, zone) if said is not None else []
    if said_lines != list(shared_said):
        lines.extend(said_lines)
    return [line for line in lines if line]


def format_event(
    event: Event,
    *,
    show_date: bool = True,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
    source_link: str | None = None,
    annotations: Sequence[Annotation] = (),
    said: Attribution | None = None,
    zone: tzinfo | str = DEFAULT_ZONE,
    transcript_of: str = "",
    audio_inside: str = "",
    shared_said: Sequence[str] = (),
) -> str:
    """One event as a Markdown bullet: when and what, then one line for each further fact.

    ``said`` adds the lines saying who said it, to whom and when, its times on
    the declared ``zone``'s clock, unless they are ``shared_said``, which the
    document states once. Without ``show_date`` the date stands in the heading
    above, and only a time of day is shown.
    """
    headline = []
    if show_date and event.date:
        headline.extend(
            _date_bits(
                event.date, contradicted=event.date_check == DATE_CHECK_CONTRADICTED
            )
        )
    elif time_of_day := _time_of_day(event.date):
        headline.append(f"**{_escaped(time_of_day)}**")
    headline.append(_escaped(event.description) or "(no description)")

    label = event.kind.value
    if event.kind is EventKind.OTHER and event.subtype:
        label = f"other: {event.subtype}"
    outcome = _outcome_words(event)
    details = [f"kind: {_code_span(label)}" + (f" ({outcome})" if outcome else "")]
    if event.amount is not None:
        details.append(f"amount: {_amount(event.amount, event.currency)}")
    if event.actors:
        details.append(f"about: {'; '.join(_escaped(actor) for actor in event.actors)}")
    if event.added_from == ADDED_FROM_ACTION_ITEM:
        # The model wrote this request only as an action item (wave 123).
        details.append("_added from an action item_")
    details.extend(
        _shared_details(
            event,
            near_miss_threshold=near_miss_threshold,
            source_link=source_link,
            annotations=annotations,
            said=said,
            zone=zone,
            transcript_of=transcript_of,
            audio_inside=audio_inside,
            shared_said=shared_said,
        )
    )
    return _record(" ".join(headline), details)


#: ``YYYY-MM-DD``: how much of a readable date names the day, or all of a partial one.
_DAY_LENGTH = 10


def _day(date: str | None) -> str:
    """The day a readable date names; a partial date is itself."""
    return str(date or "").strip()[:_DAY_LENGTH]


def _time_of_day(date: str | None) -> str:
    """The time a date names after its day, or ""."""
    return str(date or "").strip()[_DAY_LENGTH + 1 :] if has_time_of_day(date) else ""


def _amount(amount: float, currency: str) -> str:
    """``1299.50 EUR``: two decimals, and more only where the text stated more."""
    number = f"{amount:.2f}" if round(amount, 2) == amount else str(amount)
    return f"{number} {_escaped(currency)}".strip()


#: What a stated outcome field reads as beside the kind; "unstated" shows nothing.
_OUTCOME_WORDS = {
    "due": "due",
    "paid": "paid",
    "sender_receives": "sender receives",
    "sender_pays": "sender pays",
    "accepted": "accepted",
    "refused": "refused",
}


def _outcome_words(event: Event) -> str:
    """ "paid, sender receives" on a payment, "refused" on a decision; "" when nothing is stated.

    ``Event`` already holds these to their kind, so reading all three is safe.
    """
    values = (event.payment_state, event.payment_direction, event.decision_outcome)
    return ", ".join(_OUTCOME_WORDS[v] for v in values if v in _OUTCOME_WORDS)


def _beside(filename: str) -> str | None:
    """A link to a file in the same folder as the document being written.

    `unit_summary.md` is written *inside* the unit folder, so
    the cited document is one relative hop away and needs no path resolution at
    all - only encoding, because real attachments are called things like
    `Rechnung_Übersicht_März.pdf`.
    """
    return _encode_path(filename) if filename else None


def format_action_item(
    item: ActionItem,
    *,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
    source_link: str | None = None,
    annotations: Sequence[Annotation] = (),
    said: Attribution | None = None,
    zone: tzinfo | str = DEFAULT_ZONE,
    transcript_of: str = "",
    audio_inside: str = "",
    shared_said: Sequence[str] = (),
) -> str:
    """One action item as a Markdown bullet, with the lines ``format_event`` writes too."""
    details = []
    if item.owner:
        details.append(f"owner: {_escaped(item.owner)}")
    if item.due:
        details.append(f"due: {' '.join(_date_bits(item.due)) or 'unknown'}")
    details.extend(
        _shared_details(
            item,
            near_miss_threshold=near_miss_threshold,
            source_link=source_link,
            annotations=annotations,
            said=said,
            zone=zone,
            transcript_of=transcript_of,
            audio_inside=audio_inside,
            shared_said=shared_said,
        )
    )
    return _record(_escaped(item.description) or "(no description)", details)


def _document_participant_marker(
    participant: Participant, near_miss_threshold: float
) -> str:
    """Provenance italic, then the same caveat events and action items use.

    A participant read from the text is a claim about that text and says so,
    so a reader can tell it from one read off the envelope without opening
    analysis.json. A header participant carries no marker: it is the ordinary
    case and annotating it would make the exception invisible. Whether the
    quote held is ``_grade_caveat``'s job - folding ``verified`` into the
    italic was a second caption that could not see the cut or the reason.
    """
    if participant.provenance != ParticipantSource.DOCUMENT.value:
        return ""
    caveat = _caveat_of(participant, near_miss_threshold)
    return "  _(named in the text)_" + (f" — {caveat}" if caveat else "")


def _annotation_caption(note: Annotation) -> str:
    """A human note, labelled so it cannot be read as a verified source."""
    bits: list[str] = []
    if note.medium.strip():
        bits.append(_escaped(note.medium))
    if note.on.strip():
        bits.append(_escaped(note.on))
    names = [_escaped(person) for person in note.participants if person.strip()]
    if names:
        bits.append("with " + ", ".join(names))
    extra = f" ({', '.join(bits)})" if bits else ""
    return f"*human / off-channel*{extra}: {_escaped(note.note)}"


def _format_dangling_note(note: Annotation) -> str:
    return _record(
        _annotation_caption(note),
        [
            f'quote: "{_truncate(note.quote)}"',
            f"against: {_code_span(note.source_file)}",
        ],
    )


def render_email_summary(
    analysis: EmailAnalysis,
    *,
    include_unverified: bool = False,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
    annotations: Sequence[Annotation] = (),
    zone: tzinfo | str = DEFAULT_ZONE,
    said: Mapping[SourceRef, Attribution] | None = None,
    derived: Mapping[str, str] | None = None,
) -> str:
    """The human-readable ``unit_summary.md`` for one unit.

    An analysis with the strategy "prose", which older versions could make, has no
    typed records - its whole report *is* the gist -
    so its summary is emitted verbatim, byte-for-byte as the model wrote it.
    That keeps such an archive readable,
    and it is the one deliberate exception to escaping: nothing is wrapped
    around that text, so there is no structure of ours for it to break.

    Records whose quote could not be found in the source are hidden unless
    ``include_unverified``. They are still on disk: this is a presentation
    choice, reversible by re-rendering, not a discard.

    ``Sent`` is the archive's declared ``zone``'s clock, with the sender's own
    where it differs (``time_frame.shown``).

    ``said`` is this unit's attributions by citation. What most records share
    stands once above them, a record that differs says so itself, and without
    ``said`` nothing is stated. ``derived`` maps
    a cited file to how its text came to be (``transcript``); a record citing
    one has its ``source:`` line say so, and without it none does.
    """
    if analysis.strategy == "prose":
        return analysis.gist

    lines: list[str] = [f"# {_escaped(analysis.subject) or '(no subject)'}", ""]
    meta = [
        f"- **Sent:** {_escaped(time_frame.shown(analysis.sent_at, zone)) or 'unknown'}",
        f"- **Language:** {_escaped(analysis.language) or 'unknown'}",
    ]
    lines.extend(meta)
    lines.append("")

    lines.append("## Gist")
    lines.append("")
    lines.append(_escaped(analysis.gist) or "_No summary produced._")
    if analysis.gist_review == REVIEW_AMENDED:
        lines.append("")
        lines.append(
            f"_Amended by review; the model wrote:_ {_escaped(analysis.gist_was)}"
        )
    lines.append("")

    def shown(record) -> bool:
        # Hidden by a human correction: never shown, at any cut. Still in
        # analysis.json and in the index, flagged.
        if is_hidden(record):
            return False
        if include_unverified:
            return True
        # A near-miss is grounded enough to show, marked. Only unsupported
        # stays hidden. The caveat, not this filter, says why it failed.
        grade = grade_for(
            record.verified,
            record.overlap,
            near_miss_threshold,
            verification_reason=record.verification_reason,
        )
        return grade is not VerificationGrade.UNSUPPORTED

    lines.append("## Participants")
    lines.append("")
    if analysis.participants:
        for participant in analysis.participants:
            if not shown(participant):
                continue
            # The brackets escaped too: an address is whatever the header or
            # the model wrote, and "img src=x onerror=..." between bare
            # angle brackets is an HTML tag in every Markdown viewer.
            address = (
                f" \\<{_escaped(participant.address)}\\>" if participant.address else ""
            )
            name = _escaped(participant.name) or "(unnamed)"
            marker = _document_participant_marker(participant, near_miss_threshold)
            lines.append(f"- {name}{address} — {_escaped(participant.role)}{marker}")
    else:
        lines.append("_None recorded._")
    lines.append("")

    events = [e for e in analysis.events if shown(e)]
    items = [a for a in analysis.action_items if shown(a)]

    shared_said = _shared_said_lines((*events, *items), said, zone)
    if shared_said:
        lines.append("## Who said it")
        lines.append("")
        lines.append("_This holds for each record below that does not say otherwise._")
        lines.append("")
        lines.extend(f"- {line}" for line in shared_said)
        lines.append("")

    lines.append("## Events")
    lines.append("")
    if events:
        for event in sorted(
            events, key=lambda e: (_date_sort_key(filed_date(e)), e.description)
        ):
            lines.append(
                format_event(
                    event,
                    near_miss_threshold=near_miss_threshold,
                    source_link=_beside(event.source.file),
                    annotations=annotations,
                    said=said.get(event.source) if said else None,
                    zone=zone,
                    transcript_of=_transcript_of(derived, event.source.file),
                    audio_inside=_audio_inside(derived, event.source.file),
                    shared_said=shared_said,
                )
            )
            lines.append("")
    else:
        lines.append("_None recorded._")
        lines.append("")

    lines.append("## Action Items")
    lines.append("")
    if items:
        for item in sorted(items, key=_action_item_sort_key):
            lines.append(
                format_action_item(
                    item,
                    near_miss_threshold=near_miss_threshold,
                    source_link=_beside(item.source.file),
                    annotations=annotations,
                    said=said.get(item.source) if said else None,
                    zone=zone,
                    transcript_of=_transcript_of(derived, item.source.file),
                    audio_inside=_audio_inside(derived, item.source.file),
                    shared_said=shared_said,
                )
            )
            lines.append("")
    else:
        lines.append("_None recorded._")
        lines.append("")

    shown_records = (*events, *items)
    dangling = [
        note
        for note in annotations
        if not any(note.matches(record.source) for record in shown_records)
    ]
    if dangling:
        lines.append("## Off-channel notes")
        lines.append("")
        for note in dangling:
            lines.append(_format_dangling_note(note))
            lines.append("")

    lines.append("## About this analysis")
    lines.append("")
    lines.append(f"- **Message UID:** {_escaped(analysis.message_uid) or 'unknown'}")
    lines.append(
        f"- **Model:** {_escaped(analysis.model) or 'unknown'} "
        f"(strategy: {_escaped(analysis.strategy)})"
    )
    summary = analysis.verification
    if summary.total:
        hidden = summary.total - summary.verified
        note = (
            f"- **Verification:** {summary.verified}/{summary.total} records verified"
        )
        if hidden and not include_unverified:
            note += (
                f" ({hidden} unverified, hidden - re-render with --include-unverified)"
            )
        elif hidden:
            note += f" ({hidden} unverified, shown and marked)"
        if summary.legacy:
            note += " _(counts migrated from schema 1; discarded records are not represented)_"
        lines.append(note)
    lines.append("")

    return "\n".join(lines)


TimelineEntry = tuple[EmailAnalysis, Event]


def collect_timeline_entries(
    analyses: Sequence[EmailAnalysis],
    kinds: Iterable[EventKind | str] | None = None,
    *,
    include_unverified: bool = False,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
) -> tuple[list[TimelineEntry], list[TimelineEntry]]:
    """Every event worth showing, split into (dated, undated) and sorted.

    Split out of ``render_master_timeline`` so the shard writer can partition
    the same entries by month instead of re-deriving which events count - the
    grade filter, the kind filter and the "is this date readable" test are all
    decisions that must not exist in two places.
    """
    wanted = _normalise_kinds(kinds)

    dated: list[TimelineEntry] = []
    undated: list[TimelineEntry] = []
    for analysis in analyses:
        for event in analysis.events:
            if is_hidden(event):
                continue
            if (
                not include_unverified
                and grade_for(
                    event.verified,
                    event.overlap,
                    near_miss_threshold,
                    verification_reason=event.verification_reason,
                )
                is VerificationGrade.UNSUPPORTED
            ):
                continue
            if wanted is not None and event.kind not in wanted:
                continue
            # A date its own quote contradicts files as undated (bug 107).
            readable = parse_date(filed_date(event)) is not None
            (dated if readable else undated).append((analysis, event))

    dated.sort(key=_event_sort_key)
    undated.sort(key=_event_sort_key)
    return dated, undated


def render_timeline_document(
    analyses: Sequence[EmailAnalysis],
    dated: Sequence[TimelineEntry],
    undated: Sequence[TimelineEntry],
    *,
    title: str = MASTER_TIMELINE_TITLE,
    kinds: Iterable[EventKind | str] | None = None,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
    summary_lines: Sequence[str] | None = None,
    links: UnitLinks | None = None,
    zone: tzinfo | str = DEFAULT_ZONE,
    said: WhoSaid | None = None,
    derived: DerivedFiles | None = None,
) -> str:
    """One timeline document over the entries it is handed.

    The whole corpus produces ``MASTER_TIMELINE.md``; one month's entries
    produce ``timeline/YYYY-MM.md``. Same renderer either way, so a shard cannot
    drift from the document it was split out of.

    ``near_miss_threshold`` is the cut the entries were *selected* at, and it is
    taken here too so the caveat on a shown record is computed at the same cut
    that showed it. Passing the entries without it is how a record came to be
    shown as a near-miss and captioned "unverified" (audit A2).

    ``summary_lines`` replaces the two count lines at the top. A shard needs it
    because its two counts are keyed differently - events by their own date,
    messages by when they were sent - and a bare "Messages analyzed" beside
    "Events" invites the reader to think one produced the other.

    The Messages section is in the order the messages were sent - by the
    instant, not by the digits of each sender's clock - and each heading shows
    the declared ``zone``'s time, with the sender's own where it differs.
    Events keep their own dates, as the text states them.

    ``said`` gives an event of a unit it holds the lines saying who said it; ``derived``
    marks a ``source:`` line whose file is a machine transcript.
    """
    wanted = _normalise_kinds(kinds)
    lines: list[str] = [f"# {title}", ""]
    if summary_lines is None:
        lines.append(f"- **Messages analyzed:** {len(analyses)}")
        lines.append(f"- **Events:** {len(dated) + len(undated)}")
    else:
        lines.extend(summary_lines)
    if wanted is not None:
        lines.append(
            f"- **Filtered to kinds:** {', '.join(sorted(k.value for k in wanted))}"
        )
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.append("## Timeline")
    lines.append("")
    if dated:
        current_day: str | None = None
        for analysis, event in dated:
            if _day(event.date) != current_day:
                current_day = _day(event.date)
                lines.append(f"### {_escaped(current_day)}")
                lines.append("")
            lines.append(
                _timeline_entry(
                    analysis,
                    event,
                    show_date=False,
                    near_miss_threshold=near_miss_threshold,
                    links=links,
                    said=said.of(analysis, event.source) if said is not None else None,
                    zone=zone,
                    derived=derived,
                )
            )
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
            lines.append(
                _timeline_entry(
                    analysis,
                    event,
                    near_miss_threshold=near_miss_threshold,
                    links=links,
                    said=said.of(analysis, event.source) if said is not None else None,
                    zone=zone,
                    derived=derived,
                )
            )
            lines.append("")

    if not analyses:
        return "\n".join(lines)

    lines.append("## Messages")
    lines.append("")
    ordered = sorted(
        analyses,
        key=lambda a: (time_frame.instant_key(a.sent_at, zone), a.folder, a.subject),
    )
    for analysis in ordered:
        sent = _escaped(time_frame.shown(analysis.sent_at, zone)) or "unknown date"
        lines.append(f"### [{sent}] {_escaped(analysis.subject) or '(no subject)'}")
        lines.append("")
        if analysis.folder:
            shown = _code_span(analysis.folder)
            unit_link = links.unit(analysis.folder) if links is not None else None
            if unit_link:
                shown = f"[{shown}]({unit_link})"
            lines.append(f"**Folder:** {shown}")
            lines.append("")
        lines.append(_escaped(analysis.gist) or "_No summary produced._")
        lines.append("")

    return "\n".join(lines)


def render_master_timeline(
    analyses: Sequence[EmailAnalysis],
    kinds: Iterable[EventKind | str] | None = None,
    *,
    include_unverified: bool = False,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
    zone: tzinfo | str = DEFAULT_ZONE,
    said: WhoSaid | None = None,
    derived: DerivedFiles | None = None,
) -> str:
    """``MASTER_TIMELINE.md`` as one document: every event, date-ordered.

    Still here, and still byte-for-byte what it always produced, because a
    single document is the right answer for a small corpus and for every test
    that checks how an entry is rendered. What changed is that the pipeline no
    longer writes it at archive scale - see ``analysis/shards.py``.

    ``kinds`` optionally filters to a subset of the event vocabulary. Events
    with no date, and events whose date could not be read, get their own
    section rather than being wedged into an invented position in the
    chronology - but an unread date is still printed, so the user can see what
    the model wrote and judge it.

    ``said`` adds who said each event for the units it holds, and
    ``derived`` marks the ``source:`` line of a transcript.
    """
    dated, undated = collect_timeline_entries(
        analyses,
        kinds,
        include_unverified=include_unverified,
        near_miss_threshold=near_miss_threshold,
    )
    return render_timeline_document(
        analyses,
        dated,
        undated,
        kinds=kinds,
        near_miss_threshold=near_miss_threshold,
        zone=zone,
        said=said,
        derived=derived,
    )


def _timeline_entry(
    analysis: EmailAnalysis,
    event: Event,
    *,
    show_date: bool = True,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
    links: "UnitLinks | None" = None,
    said: Attribution | None = None,
    zone: tzinfo | str = DEFAULT_ZONE,
    derived: DerivedFiles | None = None,
) -> str:
    source_link = (
        links.document(analysis.folder, event.source.file)
        if links is not None and analysis.folder
        else None
    )
    entry = format_event(
        event,
        show_date=show_date,
        near_miss_threshold=near_miss_threshold,
        source_link=source_link,
        said=said,
        zone=zone,
        transcript_of=derived.transcript_of(analysis, event.source.file)
        if derived
        else "",
        audio_inside=derived.audio_inside(analysis, event.source.file)
        if derived
        else "",
    )
    location = analysis.folder or analysis.subject or analysis.message_uid
    if location:
        shown = _code_span(location)
        # The summary, not the folder: a reader following a citation wants the
        # rendered message, not a directory listing. The Messages section below
        # still links the folder, because that line is labelled Folder.
        summary_link = (
            links.summary(analysis.folder)
            if links is not None and analysis.folder
            else None
        )
        if summary_link:
            shown = f"[{shown}]({summary_link})"
        entry += f"\n  - message: {shown}"
    return entry


def _normalise_kinds(kinds: Iterable[EventKind | str] | None) -> set[EventKind] | None:
    if kinds is None:
        return None
    resolved = {EventKind.coerce(k) for k in kinds}
    return resolved or None
