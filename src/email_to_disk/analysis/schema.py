"""Typed analysis records — the dataclasses, enums, and constants.

Design
------
The model is never asked to *write a timeline*.  It is asked to emit typed
records; the timeline is rendered deterministically in ``render.py``.  That
split is what makes the output filterable, dedupable, verifiable against the
source text, and re-renderable without a single LLM call.

The JSON Schema blobs that constrain the model and describe ``analysis.json``
live in ``extraction_schema.py`` (next to the prompt machinery).
Serialisation lives in ``serde.py`` (next to the store).

Vocabulary is deliberately domain-neutral.  ``EventKind`` is a small fixed enum
— a controlled vocabulary is what makes filtering, dedupe, and constrained
decoding reliable — with ``OTHER`` plus a free-text ``subtype`` as the last
resort for what genuinely does not fit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
from enum import Enum
import re
from typing import Any

from email_to_disk.analysis.event_kind_text import (
    PACKAGED_EVENT_KINDS,
    parse_event_kinds,
)

SCHEMA_VERSION = 7

# Only unambiguous ISO 8601 (or a leading-truncated prefix of it - "2024",
# "2024-07") is accepted. A German "15.07.2024" is readable to a human but
# "03/04/2024" is not readable to anyone - day-month or month-day is a coin
# flip - and neither a sort key nor a precision claim is the place to gamble,
# so the whole class is refused rather than the safe half of it guessed at.
#
# This lives in the schema module rather than in render.py because it describes
# what ``Event.date`` may contain, which is a property of the data. Both the
# renderer (for sort order) and verification (for checking ``precision`` against
# ``date``) read it from here, so there is exactly one date parser.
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


def has_time_of_day(value: str | None) -> bool:
    """Whether the date string names a time, not merely whether one parses.

    ``parse_date`` returns seconds-into-day, which is 0 both for "no time given"
    and for "midnight" - so the tuple cannot answer this and the string has to.
    """
    if value is None:
        return False
    match = _ISO_DATE.fullmatch(str(value).strip())
    return match is not None and match["hour"] is not None


def precision_for(date: str | None) -> str:
    """The precision a date string actually has, derived from the string itself.

    ``DatePrecision.coerce`` only checks that the model's ``precision`` is one
    of the four enum members, never that it agrees with ``date`` - so nothing
    stopped a stored record claiming ``date="2024-07"`` with ``precision="day"``.
    This is the second opinion that makes the disagreement detectable.

    An unreadable or missing date has no precision to derive, which is exactly
    what ``unknown`` means.
    """
    parsed = parse_date(date)
    if parsed is None:
        return DatePrecision.UNKNOWN.value
    _, month, day, _ = parsed
    if day and has_time_of_day(date):
        return DatePrecision.MINUTE.value
    if day:
        return DatePrecision.DAY.value
    if month:
        return DatePrecision.MONTH.value
    return DatePrecision.YEAR.value


def exclusive_after(value: str | None) -> str | None:
    """The first ISO prefix strictly after the period ``value`` names.

    ``date < exclusive_after("2024-12")`` includes every timestamp in December.
    A partial ``--until`` compared with ``<=`` otherwise excludes the period it
    names: ``"2024-12-15" <= "2024-12"`` is false in lexicographic order.
    Unreadable input returns None.
    """
    if value is None:
        return None
    text = str(value).strip()
    match = _ISO_DATE.fullmatch(text)
    if match is None or parse_date(text) is None:
        return None
    year = int(match["year"])
    month = match["month"]
    day = match["day"]
    hour = match["hour"]
    minute = match["minute"]
    second = match["second"]
    if second is not None:
        stamp = datetime.datetime(
            year, int(month), int(day), int(hour), int(minute), int(second)
        ) + datetime.timedelta(seconds=1)
        return stamp.strftime("%Y-%m-%dT%H:%M:%S")
    if minute is not None:
        stamp = datetime.datetime(
            year, int(month), int(day), int(hour), int(minute)
        ) + datetime.timedelta(minutes=1)
        return stamp.strftime("%Y-%m-%dT%H:%M")
    if hour is not None:
        stamp = datetime.datetime(
            year, int(month), int(day), int(hour)
        ) + datetime.timedelta(hours=1)
        return stamp.strftime("%Y-%m-%dT%H")
    if day is not None:
        return (
            datetime.date(year, int(month), int(day)) + datetime.timedelta(days=1)
        ).isoformat()
    if month is not None:
        month_n = int(month)
        if month_n == 12:
            return f"{year + 1:04d}-01"
        return f"{year:04d}-{month_n + 1:02d}"
    return f"{year + 1:04d}"


def _member_by_value(
    cls: type[Enum], value: Any, *, dash_as_underscore: bool = False
) -> Any:
    """The member whose value is ``value`` stripped and lower-cased, or None. Each ``coerce`` uses it."""
    text = str(value or "").strip().lower()
    if dash_as_underscore:
        text = text.replace("-", "_")
    return next((member for member in cls if member.value == text), None)


class EventKind(str, Enum):
    """Fixed, generic, domain-neutral event vocabulary."""

    APPOINTMENT = "appointment"
    DEADLINE = "deadline"
    PAYMENT = "payment"
    DECISION = "decision"
    REQUEST = "request"
    COMMITMENT = "commitment"
    STATEMENT = "statement"
    OTHER = "other"

    @classmethod
    def coerce(cls, value: Any) -> "EventKind":
        """Best-effort parse; anything unrecognised becomes OTHER rather than raising."""
        if isinstance(value, cls):
            return value
        return _member_by_value(cls, value) or cls.OTHER


# What each member means, in the words of prompts/event_kinds.md. Deliberately
# general: this pipeline processes any correspondence, so no definition may borrow
# vocabulary from the kind of correspondence its owner happens to have.
#
# Four wordings there are measured results. The model reads the opening clause of a
# definition and stops, so what decides a case has to come first:
#
# - deadline opened "a point in time by which something must be done", and every
#   request with a date came back as a deadline (bug 42).
# - payment was read as a payment *instruction* until the concrete nouns led, so an
#   invoice became a deadline and a calculated charge a statement.
# - request carries the request-versus-deadline rule itself. In deadline alone the
#   rule moved nothing across two prompt iterations.
# - statement opened "a position or FACT", took 47% of all events, and other was
#   used to attach a label rather than because no kind fitted (bug 39).
EVENT_KIND_DEFINITIONS: dict[EventKind, str] = {
    EventKind(kind): definition
    for kind, definition in parse_event_kinds(
        PACKAGED_EVENT_KINDS.read_text(encoding="utf-8"),
        [kind.value for kind in EventKind],
        source=str(PACKAGED_EVENT_KINDS),
    ).items()
}


# Stamped on an OTHER event that arrived without a subtype. The escape hatch has
# a price - naming the sort of event - and a record that skipped it is kept and
# marked rather than dropped or silently blessed, the same bargain verify.py
# strikes with an unsupported quote.
UNSPECIFIED_SUBTYPE = "unspecified"

# A record whose quote could not be found is not one thing. Measured over 191
# events from 40 real messages, of 45 unverified records 11 were >80% present
# in the source (paraphrased but grounded) and 18 were under 40% (effectively
# invented). Hiding both identically buries the first group with the second.
#
# `overlap` stores the measurement - the longest contiguous run of the quote
# found in the cited source, as a fraction of the quote - and the grade is
# *derived* from it at render time. Two consequences worth the indirection:
# the grade can never contradict `verified`, because it is computed from it;
# and retuning the threshold is a re-render, not a rewrite of every file.
UNMEASURED_OVERLAP = -1.0


class VerificationGrade(str, Enum):
    """How well a record's quote is supported by the source it cites."""

    VERIFIED = "verified"
    NEAR_MISS = "near_miss"
    UNSUPPORTED = "unsupported"

    @classmethod
    def coerce(cls, value: Any) -> "VerificationGrade":
        """Best-effort parse, matching the other enums here.

        Falls back to VERIFIED rather than to the weakest member: this parses
        user input for "how much am I willing to trust", and an unrecognised
        answer must not quietly widen that to include unsupported records.
        """
        if isinstance(value, cls):
            return value
        return _member_by_value(cls, value, dash_as_underscore=True) or cls.VERIFIED


# The `verification_reason` verify.py stamps on a quote that matched only
# through its near-miss path: the same words in the same order, one of them a
# single character out, identical digits. Defined here rather than in verify.py
# because `grade_for` reads it and verify.py already imports this module; the
# index's SQL floor (index/query.py) compares against the same constant.
NEAR_MISS_REASON = "near-miss"

# `Event.date_check` (bug 107): what the event's quote says about its date.
# Only a contradiction is acted on - most quotes state no date, because the
# model takes it from the send date or the context, and a mark on most events
# would stop meaning anything. `quote_dates.py` reads the quote; verify.py sets
# the field on every event.
DATE_CHECK_CONFIRMED = "confirmed"
DATE_CHECK_CONTRADICTED = "contradicted"
DATE_CHECK_ABSENT = "absent"
DATE_CHECK_UNCHECKED = ""
# Beside the model's date wherever it is shown and its quote contradicts it.
# Here rather than in render.py because `conversations` lists such dates too.
CONTRADICTED_DATE_MARKER = "⚠️ contradicts its quote"
DATE_CHECK_VALUES = (
    DATE_CHECK_CONFIRMED,
    DATE_CHECK_CONTRADICTED,
    DATE_CHECK_ABSENT,
    DATE_CHECK_UNCHECKED,
)

#: ``Event.added_from`` on a `request` the analyzer added for an action item
#: the model wrote without one (wave 123). "" is a record the model wrote.
ADDED_FROM_ACTION_ITEM = "action_item"
ADDED_FROM_VALUES = ("", ADDED_FROM_ACTION_ITEM)


def filed_date(event: "Event") -> str | None:
    """The date an event is filed under: its own, unless its quote contradicts it.

    A contradicted date is kept on the record and shown, marked; the timeline
    and the date filters treat the event as undated (bug 107, decided 15
    November).
    """
    return None if event.date_check == DATE_CHECK_CONTRADICTED else event.date


def grade_for(
    verified: bool,
    overlap: float,
    near_miss_threshold: float,
    *,
    verification_reason: str = "",
) -> VerificationGrade:
    """Classify a record. VERIFIED is exactly `verified` - the gate is unchanged.

    Only the failing set is partitioned, so nothing that failed before can pass
    here. An unmeasured overlap (a file written before the measurement existed)
    grades UNSUPPORTED: provisional, and conservative in the safe direction
    until `reverify` measures it.

    A ``NEAR_MISS_REASON`` record grades NEAR_MISS whatever its overlap
    (audit RV1). It used to be certified outright; now it is stored unverified
    with the overlap actually measured, and that measurement is a poor witness
    for it: the longest verbatim run stops at the damaged character, so one
    typo mid-quote reads as 0.5, "mostly invented". By construction it is the
    grounded-but-not-exact case this grade exists to show marked - neither
    hidden with the inventions nor passed off as verbatim. The reason is a
    keyword defaulting to "" so a caller that has no reason to hand keeps the
    overlap-only behaviour, but every caller grading a stored record must pass
    it, or the grade disagrees with the one shown elsewhere.
    """
    if verified:
        return VerificationGrade.VERIFIED
    if verification_reason == NEAR_MISS_REASON:
        return VerificationGrade.NEAR_MISS
    if overlap >= near_miss_threshold >= 0:
        return VerificationGrade.NEAR_MISS
    return VerificationGrade.UNSUPPORTED


class DatePrecision(str, Enum):
    #: Finest, and added by
    #: feature 30: chat
    #: bursts are minutes long and their segmentation is built entirely on the
    #: gaps between minute-stamped messages, so rounding every extracted fact to
    #: a day made an afternoon's bursts simultaneous. Recorded only when the
    #: text names a time - a meeting "on Thursday" does not become Thursday at
    #: 00:00, which would be a fabricated precision and is exactly what this
    #: enum exists to prevent.
    MINUTE = "minute"
    DAY = "day"
    MONTH = "month"
    YEAR = "year"
    UNKNOWN = "unknown"

    @classmethod
    def coerce(cls, value: Any) -> str:
        return (_member_by_value(cls, value) or cls.UNKNOWN).value


#: The answer on an outcome field when the text does not say - and the only
#: answer an event of another kind may carry (``Event.__post_init__``). A record
#: stored before the fields existed reads as this too: the model was never asked.
UNSTATED = "unstated"


class _Outcome(str, Enum):
    """An outcome field: a few values plus ``unstated``, which anything unknown becomes."""

    @classmethod
    def coerce(cls, value: Any) -> str:
        member = _member_by_value(cls, value)
        return member.value if member is not None else UNSTATED


class PaymentDirection(_Outcome):
    """Whether whoever the text is from receives the money, or pays it (bug 119).

    Named for what the sender does, not where the money goes: as
    ``to_sender``/``from_sender`` the model read the direction backwards on
    two of four fixtures (wave 122).
    """

    SENDER_RECEIVES = "sender_receives"
    SENDER_PAYS = "sender_pays"
    UNSTATED = UNSTATED


class PaymentState(_Outcome):
    """Still owed, requested or falling due - or reported as already moved (bug 119)."""

    DUE = "due"
    PAID = "paid"
    UNSTATED = UNSTATED


class DecisionOutcome(_Outcome):
    """Whether a decision accepts or refuses what it decides on (RQ2's third source)."""

    ACCEPTED = "accepted"
    REFUSED = "refused"
    UNSTATED = UNSTATED


class ParticipantRole(str, Enum):
    SENDER = "sender"
    RECIPIENT = "recipient"
    MENTIONED = "mentioned"

    @classmethod
    def coerce(cls, value: Any) -> str:
        return (_member_by_value(cls, value) or cls.MENTIONED).value


class ParticipantSource(str, Enum):
    """Where the knowledge that this person is involved came from.

    The distinction is the whole of it. A sender read off an envelope is ground
    truth and costs nothing, which is why participants have never been left to
    the model. A chat export states who spoke in the same sense, and that list
    is stamped ``headers`` too — it is not a claim about the contents. A unit
    imported from a directory has neither, and its documents routinely name the
    people involved - an issuer block on an invoice, a letterhead, a signature.
    Discarding those would mean an imported unit has no participants at all,
    which is a worse answer than the documents already contain.

    So the model may name one, on a condition: it must point at the text that
    says so, and that quote is verified exactly like any event's. This is not a
    second, softer quality regime - it is a citation, and an unverifiable one
    fails the same way an unverifiable event does.

    UNRECORDED is the third state, and it is not a synonym for either: a record
    written before schema 7 merged header and model participants into one list,
    and nothing can now say which any given entry was.
    """

    HEADERS = "headers"
    DOCUMENT = "document"
    UNRECORDED = "unrecorded"

    @classmethod
    def coerce(cls, value: Any) -> str:
        return (_member_by_value(cls, value) or cls.UNRECORDED).value


@dataclass(frozen=True)
class SourceRef:
    """Where a claim came from, and the verbatim span that supports it.

    ``file`` is a filename *inside the email folder* (``message_body.txt``,
    ``report.pdf.md``, ...), never an absolute path - the mailbox has to stay
    movable. ``quote`` must appear in that file; ``verify.py`` enforces it.
    """

    file: str
    quote: str


@dataclass(frozen=True)
class Event:
    date: str | None  # ISO 8601, possibly partial: "2024-07"
    precision: str  # day | month | year | unknown
    kind: EventKind
    subtype: str  # free text, only meaningful when kind is OTHER
    description: str
    actors: tuple[str, ...]
    source: SourceRef
    confidence: float
    # Only meaningful on a payment. A `payment` event described in prose cannot
    # be summed, filtered by size, or reconciled - "what am I owed" needs a
    # number, not a sentence. None means the text named no amount.
    amount: float | None = None
    # ISO 4217 where the text says so ("EUR"), else "".
    currency: str = ""
    # Which way a payment's money went and whether it has moved, and whether a
    # decision accepts or refuses. Unlike `amount`, these are held to their
    # kind: `__post_init__` makes them "unstated" on any other kind, so a
    # statement can never read as paid, however it was built or corrected.
    payment_direction: str = UNSTATED
    payment_state: str = UNSTATED
    decision_outcome: str = UNSTATED
    # Set by verify.py. Since schema 2 an unverified record is *stored* with
    # verified=False rather than discarded, and filtered at render time - so
    # nothing the model produced is lost to an expensive re-run.
    verified: bool = True
    # Why verification failed: "" when verified, else quote | near-miss |
    # partial-word | missing-source | confidence.
    verification_reason: str = ""
    # Fraction of the quote found contiguously in the cited source; see
    # UNMEASURED_OVERLAP above. Only meaningful when `verified` is False.
    overlap: float = UNMEASURED_OVERLAP
    # Whether the quote states `date`: confirmed | contradicted | absent, set
    # by verify.py; "" on a record no verifier has checked (bug 107). See
    # DATE_CHECK_* below. A contradicted date stays here, and stays verified:
    # it is filed as undated and shown marked.
    date_check: str = ""
    # Who wrote the record: "" for the model, ADDED_FROM_ACTION_ITEM for a
    # `request` the analyzer added because the model wrote the request only as
    # an action item (wave 123). Never read from a model's answer.
    added_from: str = ""
    # Set only by `review.apply`, never stored: "" | amended | added | hidden,
    # the replaced values as JSON, and who a human said said it, to whom, as
    # JSON. `store.save` refuses a record carrying any, so a correction can
    # never become model output (feature 41).
    review: str = ""
    review_was: str = ""
    review_said: str = ""

    def __post_init__(self) -> None:
        # The grammar cannot say "only on a payment" (it has no conditionals),
        # so the model writes all three on every event; this is where an
        # off-kind or unknown value becomes "unstated". `dataclasses.replace`
        # runs it too, so a kind changed by a correction drops them.
        is_payment = self.kind == EventKind.PAYMENT
        is_decision = self.kind == EventKind.DECISION
        for name, coerce, applies in (
            ("payment_direction", PaymentDirection.coerce, is_payment),
            ("payment_state", PaymentState.coerce, is_payment),
            ("decision_outcome", DecisionOutcome.coerce, is_decision),
        ):
            object.__setattr__(
                self, name, coerce(getattr(self, name)) if applies else UNSTATED
            )


@dataclass(frozen=True)
class Participant:
    name: str
    address: str
    role: str  # sender | recipient | mentioned
    #: headers | document | unrecorded - see ``ParticipantSource``.
    provenance: str = ParticipantSource.UNRECORDED.value
    #: The text that names this person, when the model found them rather than
    #: the envelope. None for a header participant, which needs no quote
    #: because it was never a claim about the contents.
    source: SourceRef | None = None
    verified: bool = True
    verification_reason: str = ""
    overlap: float = UNMEASURED_OVERLAP
    #: As on ``Event``: set by `review.apply`, never stored.
    review: str = ""
    review_was: str = ""


@dataclass(frozen=True)
class ActionItem:
    description: str
    owner: str
    due: str | None
    source: SourceRef
    verified: bool = True
    verification_reason: str = ""
    overlap: float = UNMEASURED_OVERLAP
    #: As on ``Event``: set by `review.apply`, never stored.
    review: str = ""
    review_was: str = ""
    review_said: str = ""


# What a field reads as when `analysis.json` does not hold it. The stored file
# leaves a field out at exactly this value, so a record says only what applies to
# it: no payment fields on a statement, no `source` on a header participant. By
# value and not by kind, because an amount may stand on a deadline. The storage
# schema requires every other field. `verified` is not here: a verdict is always
# written.
EVENT_FIELDS_LEFT_OUT: dict[str, Any] = {
    "subtype": "",
    "amount": None,
    "currency": "",
    "payment_direction": UNSTATED,
    "payment_state": UNSTATED,
    "decision_outcome": UNSTATED,
    "verification_reason": "",
    "overlap": UNMEASURED_OVERLAP,
    "date_check": DATE_CHECK_UNCHECKED,
    "added_from": "",
}
PARTICIPANT_FIELDS_LEFT_OUT: dict[str, Any] = {
    "address": "",
    "source": None,
    "verification_reason": "",
    "overlap": UNMEASURED_OVERLAP,
}
ACTION_ITEM_FIELDS_LEFT_OUT: dict[str, Any] = {
    "verification_reason": "",
    "overlap": UNMEASURED_OVERLAP,
}


@dataclass(frozen=True)
class VerificationSummary:
    """Counts from the quote-verification pass, stored alongside the records.

    Kept on the artifact rather than only printed, so drop rate is queryable
    across a whole mailbox afterwards instead of scrolling past in a log.

    ``legacy`` marks a summary reconstructed by migration from a schema-1 file,
    where unverified records had already been discarded: its counts describe
    only the survivors and understate what the model actually produced.
    """

    total: int = 0
    verified: int = 0
    unverified: int = 0
    low_confidence: int = 0
    missing_sources: tuple[str, ...] = ()
    legacy: bool = False

    @property
    def drop_rate(self) -> float:
        if self.total == 0:
            return 0.0
        return (self.unverified + self.low_confidence) / self.total


@dataclass(frozen=True)
class EmailAnalysis:
    """One message's analysis - the whole content of its ``analysis.json``."""

    schema_version: int
    message_uid: str
    sent_at: str
    subject: str
    language: str  # detected source language of the message
    participants: tuple[Participant, ...]
    gist: str  # 1-2 sentences (the whole report in an old "prose" analysis)
    events: tuple[Event, ...]
    action_items: tuple[ActionItem, ...]
    model: str  # which model produced this, for reproducibility
    generated_at: str
    # How this was made. Rendering needs it (an old "prose" analysis has
    # no typed records to render, so its summary is emitted verbatim) and it
    # belongs with `model` as reproducibility metadata anyway.
    strategy: str = "structured"
    # Short digest of the system prompt that produced this analysis. Belongs
    # with `model` and `strategy` as reproducibility metadata, and earns its
    # place beyond that: it is what lets `summarize --redo-changed-prompt` find
    # the messages a prompt edit actually invalidated. Empty on anything
    # analysed before schema 5, which reads as "unknown", not "current".
    prompt_hash: str = ""
    # Where these facts were computed. Schema 6, and the highest-stakes instance
    # of the argument prompt_hash already makes: record it when it is produced,
    # because it cannot be reconstructed. Getting prompt_hash wrong costs a
    # re-run; getting this wrong costs a disclosure that cannot be enumerated.
    #
    # ``inference_local`` is the privacy gate's verdict, not a stronger claim -
    # it means the host was this machine. ``inference_host`` is kept beside it so
    # the claim can be judged rather than trusted. None means no value was
    # recorded (schema 5 and earlier), which is not the same as False.
    inference_provider: str = ""
    inference_host: str = ""
    inference_local: bool | None = None
    # Mailbox-relative folder name, so the timeline can point back at a message
    # without the renderer needing filesystem access.
    folder: str = ""
    verification: VerificationSummary = field(default_factory=VerificationSummary)
    # The gist's review mark and the gist it replaced, as on ``Event.review``:
    # set by `review.apply`, never stored.
    gist_review: str = ""
    gist_was: str = ""


# ---------------------------------------------------------------------------
# Array and token budget constants
# ---------------------------------------------------------------------------

# Upper bounds on the model-facing arrays. These are grammar constraints, not
# preferences: without them the compiled sampling grammar allows an array to
# grow without limit, so a model that starts repeating itself only stops when
# ``num_predict`` truncates the JSON - which discards the whole chunk, having
# spent the entire budget producing it.
#
# Measured on a real 434-message run: one call decoded the full 8192-token
# num_predict budget at 6.5 tokens/s - **22 minutes**, ending in truncated JSON
# that was worth nothing - against a corpus average of 2.4 events per message
# over the previous complete run (419 messages, 1025 events).
#
# The numbers below are chosen against that measured speed, because at 6.5
# tokens/s bounding the output *is* bounding the wall clock: every 1000 tokens
# is about 2.5 minutes. 25 events at roughly 120 tokens each is ~3000 tokens,
# so a worst case costs about 8 minutes instead of 22. They still sit ten times
# above the corpus average, so they cannot bite on real output.
# Typical serialised size of one record, measured over 38 events and 11 action
# items from real analyses: events came out at a median of 113 tokens and a
# maximum of 133, action items at 87 and 95. The medians are used here because
# this estimate exists to answer "can a full response fit in num_predict", and
# answering that with worst-case sizes would warn about budgets that are fine.
#: The three outcome fields (payment_direction, payment_state,
#: decision_outcome) postdate that measurement and are written on every event,
#: "unstated" on most: declared at 24 tokens, the estimate for the three keys
#: with that value. Revisit from data once a real run has stored them.
TOKENS_PER_EVENT_OUTCOMES = 24
TOKENS_PER_EVENT = 113 + TOKENS_PER_EVENT_OUTCOMES
TOKENS_PER_ACTION_ITEM = 87
#: language, gist, participants and the enclosing object.
TOKENS_PER_ENVELOPE = 120

#: A participant costs a quote now (schema 7), which is most of its size. Not
#: measured from stored records the way an event is, because no archive has a
#: quoted participant in it yet - a declared allowance with its basis written
#: down beats a measurement of a field that did not exist. Revisit from data
#: once a real run has produced some.
TOKENS_PER_PARTICIPANT = 60


def worst_case_response_tokens() -> int:
    """Tokens a response filling the schema's own limits would need.

    The point of comparing this to ``llm.num_predict`` is that the two are set
    independently and nothing has ever related them. A schema that permits more
    than the budget allows makes truncation a *design* outcome for any message
    rich enough to reach the caps - and the truncation error then advises
    lowering num_predict, which is exactly the wrong direction.

    Participants are counted here from schema 7 onwards. Before it they were
    three short strings and lived inside the flat envelope allowance; now each
    one carries a verbatim quote, and twenty of them are no longer a rounding
    error. Leaving them in the envelope would have made this check - the one
    that found the original truncation - quietly under-report the thing it
    exists to catch.
    """
    return (
        MAX_EVENTS * TOKENS_PER_EVENT
        + MAX_ACTION_ITEMS * TOKENS_PER_ACTION_ITEM
        + MAX_PARTICIPANTS * TOKENS_PER_PARTICIPANT
        + TOKENS_PER_ENVELOPE
    )


MAX_EVENTS = 25
MAX_ACTION_ITEMS = 15
MAX_PARTICIPANTS = 20
