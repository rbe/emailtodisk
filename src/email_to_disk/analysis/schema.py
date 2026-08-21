"""Typed analysis records plus the JSON Schema handed to the model.

Design
------
The model is never asked to *write a timeline*. It is asked to emit typed
records; the timeline is rendered deterministically in ``render.py``. That
split is what makes the output filterable, dedupable, verifiable against the
source text, and re-renderable without a single LLM call.

Two schemas live here, deliberately next to the dataclasses they describe:

``ANALYSIS_JSON_SCHEMA``
    The *storage* contract - the full shape of ``analysis.json``.

``EXTRACTION_JSON_SCHEMA``
    The *model-facing* contract, passed to
    ``BaseLLMProvider.generate_structured(..., schema=...)`` so Ollama's
    sampling is constrained to valid JSON. It is a strict subset: it omits
    everything the pipeline knows for itself (uid, subject, timestamps, model
    name) and everything only verification may set (``verified``).

Drift between the hand-written schemas and the dataclasses is not a review
problem, it is an import-time error: ``_assert_schemas_in_sync()`` runs at the
bottom of this module and compares field names both ways.

Vocabulary is deliberately domain-neutral. ``EventKind`` is a small fixed enum
- a controlled vocabulary is what makes filtering, dedupe, and constrained
decoding reliable - with ``OTHER`` plus a free-text ``subtype`` as the last
resort for what genuinely does not fit.

``OTHER`` was described here as "the escape hatch that keeps it general" until a
run over a real corpus measured it at 90% of all extracted events, with
``STATEMENT`` never emitted once. The cause was on this side of the wire: the
enum reached the model as eight bare strings with no per-value meaning, while
the only prose instruction about the vocabulary explained ``other`` and nothing
else. So ``EVENT_KIND_DEFINITIONS`` now defines every member. Those definitions
are folded into the ``kind`` property's ``description`` too, as correct (if
unverifiable) documentation of the schema - but a JSON Schema ``description``
is prose that Ollama's GBNF grammar compiler has no known reason to carry
through, so the definitions actually reach the model via
``event_kind_vocabulary_lines()`` below, generated from this same dict into
``structured.SYSTEM_PROMPT`` as plain instruction text. An ``OTHER`` event
that arrives with no ``subtype`` is kept but marked ``UNSPECIFIED_SUBTYPE``
rather than accepted in silence.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
import datetime
from enum import Enum
import re
from typing import Any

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
        text = str(value or "").strip().lower()
        for member in cls:
            if member.value == text:
                return member
        return cls.OTHER


# What each member means, in words the model actually receives (see
# _EVENT_KIND_PROPERTY below). Deliberately general: this pipeline processes any
# correspondence, so no definition may borrow vocabulary from the kind of
# correspondence its owner happens to have.
EVENT_KIND_DEFINITIONS: dict[EventKind, str] = {
    EventKind.APPOINTMENT: (
        "a meeting, call or visit scheduled for a specific time or day, past or future"
    ),
    # Reordered, not appended - the distinction PAYMENT's fix already proved.
    # This definition used to open "a point in time by which something must be
    # done", which is *literally* what "please send it to me by the 12th" is,
    # so every request carrying a date came back as a deadline. Appending the
    # exclusion changed nothing, measured: the model reads the opening clause
    # and stops, exactly as the --explain trace caught it doing with PAYMENT.
    # The date-as-the-fact case now leads and the trap clause is gone (bug 42).
    EventKind.DEADLINE: (
        "a date that is itself the fact being recorded - a limitation period "
        "running out, an offer or entitlement lapsing, a cutoff after which "
        "something is no longer possible. Not every dated sentence: something "
        "asked for by a date is a request, and money falling due is a payment"
    ),
    # Reordered, not reworded, after a --explain trace caught the model
    # paraphrasing this definition as "money transferred/demanded" and dropping
    # the rest - which is exactly the part that decides the two cases it then
    # got wrong. An invoice falling due became a `deadline`, and a charge
    # already calculated became a `statement`, both because the model had read
    # `payment` as meaning a payment *instruction*. The concrete nouns now come
    # first, and the two confusions are named rather than left to inference.
    EventKind.PAYMENT: (
        "an invoice, a fee, a charge or an amount owed, paid or falling due - "
        "any sum of money the text names. An invoice with a due date is a "
        "payment, not a deadline, and a charge already calculated is still a "
        "payment"
    ),
    EventKind.DECISION: (
        "an outcome that was settled and communicated - an approval, a refusal, "
        "a cancellation, a choice made between options"
    ),
    # The rule that decides request-versus-deadline lives here, in the kind
    # that should win, because that is where PAYMENT's fix worked. Saying it
    # only in DEADLINE ("something asked for by a date is a request") was
    # measured across two prompt iterations and moved nothing: the model was
    # never reading DEADLINE's definition for this event - it had already
    # decided, and it was REQUEST it needed convincing to reach for.
    EventKind.REQUEST: (
        "someone asking another person or organisation to do, provide, answer "
        "or confirm something - and it stays a request when it names a date by "
        "which to do it: 'please return it by the 12th' is a request, not a "
        "deadline"
    ),
    EventKind.COMMITMENT: (
        "someone undertaking to do something themselves - a promise, an offer "
        "made, an obligation accepted"
    ),
    # 47% of all events on the real corpus (bug 39): this had inherited the
    # catch-all role `other` used to hold. The old wording opened "a position
    # or FACT put on the record", and an incident report is a fact put on the
    # record, so the exclusion two clauses later never got read. Now the
    # position/occurrence distinction leads and "fact" is gone from the
    # opening, since that single word was doing the damage.
    EventKind.STATEMENT: (
        "someone's position, asserted so that they can be held to it or "
        "another can rely on it - a confirmation, a denial, a correction, a "
        "refusal. An occurrence is not a statement: something that merely "
        "happened was described, not asserted, however factual the report"
    ),
    # Bug 39's mechanism, from the subtype evidence: the commonest `other`
    # subtypes on the real corpus named scheduled meetings - the model reached
    # for the escape hatch to attach a label the vocabulary does not use, not
    # because no kind fitted. So the escape hatch now says what it is not for.
    EventKind.OTHER: (
        "last resort, for an event that genuinely fits none of the above; "
        "requires a short 'subtype' naming what sort of event it is. An "
        "unfamiliar name is not a reason to choose it - classify by what the "
        "event is, not by what the text calls it. An occurrence reported for "
        "the record does belong here - an outage, a disruption, an incident"
    ),
}

def event_kind_vocabulary_lines() -> list[str]:
    """One ``"<value>: <definition>"`` line per ``EventKind`` member, in enum order.

    ``EVENT_KIND_DEFINITIONS`` is the single source of truth for what each
    member means; this is the one place that turns it into text, so the two
    places that need that text - the schema's ``kind`` description
    (``_kind_description`` below) and ``structured.SYSTEM_PROMPT``, which is
    what actually reaches the model (see the note on ``_kind_description``) -
    stay generated from the same dict instead of hand-typed twice and free to
    drift the moment a member is added or reworded.
    """
    missing = [m.value for m in EventKind if not EVENT_KIND_DEFINITIONS.get(m, "").strip()]
    if missing:
        raise AssertionError(f"EventKind members with no definition: {sorted(missing)}")
    return [f"{m.value}: {EVENT_KIND_DEFINITIONS[m]}" for m in EventKind]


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
        text = str(value or "").strip().lower().replace("-", "_")
        for member in cls:
            if member.value == text:
                return member
        return cls.VERIFIED


def grade_for(verified: bool, overlap: float, near_miss_threshold: float) -> VerificationGrade:
    """Classify a record. VERIFIED is exactly `verified` - the gate is unchanged.

    Only the failing set is partitioned, so nothing that failed before can pass
    here. An unmeasured overlap (a file written before the measurement existed)
    grades UNSUPPORTED: provisional, and conservative in the safe direction
    until `reverify` measures it.
    """
    if verified:
        return VerificationGrade.VERIFIED
    if overlap >= near_miss_threshold >= 0:
        return VerificationGrade.NEAR_MISS
    return VerificationGrade.UNSUPPORTED


class DatePrecision(str, Enum):
    #: Finest, and added by
    #: [feature 30](../../../docs/features/30-time-of-day-on-records.md): chat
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
        text = str(value or "").strip().lower()
        for member in cls:
            if member.value == text:
                return member.value
        return cls.UNKNOWN.value


class ParticipantRole(str, Enum):
    SENDER = "sender"
    RECIPIENT = "recipient"
    MENTIONED = "mentioned"

    @classmethod
    def coerce(cls, value: Any) -> str:
        text = str(value or "").strip().lower()
        for member in cls:
            if member.value == text:
                return member.value
        return cls.MENTIONED.value


class ParticipantSource(str, Enum):
    """Where the knowledge that this person is involved came from.

    The distinction is the whole of it. A sender read off an envelope is ground
    truth and costs nothing, which is why participants have never been left to
    the model. But a unit imported from a directory has no envelope, and its
    documents routinely name the people involved - an issuer block on an
    invoice, a letterhead, a signature. Discarding those would mean an imported
    unit has no participants at all, which is a worse answer than the documents
    already contain.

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
        text = str(value or "").strip().lower()
        for member in cls:
            if member.value == text:
                return member.value
        return cls.UNRECORDED.value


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
    # Set by verify.py. Since schema 2 an unverified record is *stored* with
    # verified=False rather than discarded, and filtered at render time - so
    # nothing the model produced is lost to an expensive re-run.
    verified: bool = True
    # Why verification failed: "" when verified, else quote | missing-source |
    # confidence.
    verification_reason: str = ""
    # Fraction of the quote found contiguously in the cited source; see
    # UNMEASURED_OVERLAP above. Only meaningful when `verified` is False.
    overlap: float = UNMEASURED_OVERLAP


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


@dataclass(frozen=True)
class ActionItem:
    description: str
    owner: str
    due: str | None
    source: SourceRef
    verified: bool = True
    verification_reason: str = ""
    overlap: float = UNMEASURED_OVERLAP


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
    gist: str  # 1-2 sentences (or, for the prose strategy, the whole report)
    events: tuple[Event, ...]
    action_items: tuple[ActionItem, ...]
    model: str  # which model produced this, for reproducibility
    generated_at: str
    # Which Analyzer produced this. Rendering needs it (the prose strategy has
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
    # it means the host was loopback. ``inference_host`` is kept beside it so
    # the claim can be judged rather than trusted. None means no value was
    # recorded (schema 5 and earlier), which is not the same as False.
    inference_provider: str = ""
    inference_host: str = ""
    inference_local: bool | None = None
    # Mailbox-relative folder name, so the timeline can point back at a message
    # without the renderer needing filesystem access.
    folder: str = ""
    verification: VerificationSummary = field(default_factory=VerificationSummary)


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------


def source_ref_to_dict(ref: SourceRef) -> dict[str, Any]:
    return {"file": ref.file, "quote": ref.quote}


def source_ref_from_dict(data: Any) -> SourceRef:
    data = data if isinstance(data, dict) else {}
    return SourceRef(file=str(data.get("file", "")), quote=str(data.get("quote", "")))


def event_to_dict(event: Event) -> dict[str, Any]:
    return {
        "date": event.date,
        "precision": event.precision,
        "kind": event.kind.value,
        "subtype": event.subtype,
        "description": event.description,
        "actors": list(event.actors),
        "source": source_ref_to_dict(event.source),
        "confidence": float(event.confidence),
        "amount": None if event.amount is None else float(event.amount),
        "currency": str(event.currency),
        "verified": bool(event.verified),
        "verification_reason": str(event.verification_reason),
        "overlap": float(event.overlap),
    }


#: What a model writes into a string field when it means "nothing". Told to
#: leave `subtype` null for kinds other than `other`, this model wrote the word
#: - and a literal "null" would have been counted as a subtype by `report` and
#: printed as one by `render`. Normalised here rather than trusted to phrasing.
_EMPTY_SUBTYPE_WORDS = {"null", "none", "nil", "n/a", "na", "-", "undefined"}


def _clean_subtype(value: Any) -> str:
    """A subtype, with the model's ways of writing "nothing" mapped to empty."""
    text = str(value or "").strip()
    return "" if text.lower() in _EMPTY_SUBTYPE_WORDS else text


def event_from_dict(data: Any) -> Event:
    data = data if isinstance(data, dict) else {}
    raw_date = data.get("date")
    actors = data.get("actors")
    return Event(
        date=str(raw_date) if raw_date not in (None, "") else None,
        precision=DatePrecision.coerce(data.get("precision")),
        kind=EventKind.coerce(data.get("kind")),
        subtype=_clean_subtype(data.get("subtype")),
        description=str(data.get("description", "") or ""),
        actors=tuple(str(a) for a in actors) if isinstance(actors, list) else (),
        source=source_ref_from_dict(data.get("source")),
        confidence=_as_float(data.get("confidence")),
        amount=_optional_float(data.get("amount")),
        currency=str(data.get("currency", "") or ""),
        verified=bool(data.get("verified", True)),
        verification_reason=str(data.get("verification_reason", "") or ""),
        overlap=_as_float(data.get("overlap", UNMEASURED_OVERLAP), UNMEASURED_OVERLAP),
    )


def participant_to_dict(participant: Participant) -> dict[str, Any]:
    return {
        "name": participant.name,
        "address": participant.address,
        "role": participant.role,
        "provenance": participant.provenance,
        "source": source_ref_to_dict(participant.source) if participant.source else None,
        "verified": bool(participant.verified),
        "verification_reason": participant.verification_reason,
        "overlap": participant.overlap,
    }


def participant_from_dict(data: Any) -> Participant:
    """Read a participant from a stored record or from a model payload.

    The two differ in one key, and deliberately: a stored record carries the
    whole ``source`` it was verified against, while the model is asked only for
    ``quote`` - the file half is filled in by the caller that knows which file
    is being read, so asking for it would spend tokens on a discarded value.
    Accepting both here keeps that asymmetry in one place instead of giving the
    extraction path a parser of its own.
    """
    data = data if isinstance(data, dict) else {}
    raw_source = data.get("source")
    if not isinstance(raw_source, dict):
        quote = data.get("quote")
        raw_source = {"file": "", "quote": str(quote)} if isinstance(quote, str) and quote else None
    return Participant(
        name=str(data.get("name", "") or ""),
        address=str(data.get("address", "") or ""),
        role=ParticipantRole.coerce(data.get("role")),
        provenance=ParticipantSource.coerce(data.get("provenance")),
        source=source_ref_from_dict(raw_source) if isinstance(raw_source, dict) else None,
        verified=bool(data.get("verified", True)),
        verification_reason=str(data.get("verification_reason", "") or ""),
        overlap=float(data.get("overlap", UNMEASURED_OVERLAP)),
    )


def action_item_to_dict(item: ActionItem) -> dict[str, Any]:
    return {
        "description": item.description,
        "owner": item.owner,
        "due": item.due,
        "source": source_ref_to_dict(item.source),
        "verified": bool(item.verified),
        "verification_reason": str(item.verification_reason),
        "overlap": float(item.overlap),
    }


def action_item_from_dict(data: Any) -> ActionItem:
    data = data if isinstance(data, dict) else {}
    due = data.get("due")
    return ActionItem(
        description=str(data.get("description", "") or ""),
        owner=str(data.get("owner", "") or ""),
        due=str(due) if due not in (None, "") else None,
        source=source_ref_from_dict(data.get("source")),
        verified=bool(data.get("verified", True)),
        verification_reason=str(data.get("verification_reason", "") or ""),
        overlap=_as_float(data.get("overlap", UNMEASURED_OVERLAP), UNMEASURED_OVERLAP),
    )


def verification_to_dict(summary: VerificationSummary) -> dict[str, Any]:
    return {
        "total": int(summary.total),
        "verified": int(summary.verified),
        "unverified": int(summary.unverified),
        "low_confidence": int(summary.low_confidence),
        "missing_sources": list(summary.missing_sources),
        "legacy": bool(summary.legacy),
    }


def verification_from_dict(data: Any) -> VerificationSummary:
    data = data if isinstance(data, dict) else {}
    sources = data.get("missing_sources")
    return VerificationSummary(
        total=int(data.get("total", 0) or 0),
        verified=int(data.get("verified", 0) or 0),
        unverified=int(data.get("unverified", 0) or 0),
        low_confidence=int(data.get("low_confidence", 0) or 0),
        missing_sources=tuple(str(x) for x in sources) if isinstance(sources, list) else (),
        legacy=bool(data.get("legacy", False)),
    )


def analysis_to_dict(analysis: EmailAnalysis) -> dict[str, Any]:
    return {
        "schema_version": int(analysis.schema_version),
        "message_uid": analysis.message_uid,
        "sent_at": analysis.sent_at,
        "subject": analysis.subject,
        "language": analysis.language,
        "participants": [participant_to_dict(p) for p in analysis.participants],
        "gist": analysis.gist,
        "events": [event_to_dict(e) for e in analysis.events],
        "action_items": [action_item_to_dict(a) for a in analysis.action_items],
        "model": analysis.model,
        "generated_at": analysis.generated_at,
        "strategy": analysis.strategy,
        "prompt_hash": analysis.prompt_hash,
        "inference_provider": analysis.inference_provider,
        "inference_host": analysis.inference_host,
        "inference_local": analysis.inference_local,
        "folder": analysis.folder,
        "verification": verification_to_dict(analysis.verification),
    }


def analysis_from_dict(data: Any) -> EmailAnalysis:
    data = data if isinstance(data, dict) else {}
    participants = data.get("participants")
    events = data.get("events")
    action_items = data.get("action_items")
    return EmailAnalysis(
        schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
        message_uid=str(data.get("message_uid", "") or ""),
        sent_at=str(data.get("sent_at", "") or ""),
        subject=str(data.get("subject", "") or ""),
        language=str(data.get("language", "") or ""),
        participants=tuple(participant_from_dict(p) for p in participants)
        if isinstance(participants, list)
        else (),
        gist=str(data.get("gist", "") or ""),
        events=tuple(event_from_dict(e) for e in events) if isinstance(events, list) else (),
        action_items=tuple(action_item_from_dict(a) for a in action_items)
        if isinstance(action_items, list)
        else (),
        model=str(data.get("model", "") or ""),
        generated_at=str(data.get("generated_at", "") or ""),
        strategy=str(data.get("strategy", "structured") or "structured"),
        prompt_hash=str(data.get("prompt_hash", "") or ""),
        inference_provider=str(data.get("inference_provider", "") or ""),
        inference_host=str(data.get("inference_host", "") or ""),
        # Not coerced with bool(): a missing value must stay None ("nobody
        # recorded this") rather than becoming False ("this left the machine").
        inference_local=(
            None if data.get("inference_local") is None else bool(data["inference_local"])
        ),
        folder=str(data.get("folder", "") or ""),
        verification=verification_from_dict(data.get("verification")),
    )


def _optional_float(value: Any) -> float | None:
    """A number, or None when the model named no amount. Never guesses zero."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# JSON Schema
# ---------------------------------------------------------------------------

# Bounds on how long any one string in a response may be.
#
# [Bug 54](../../../docs/bugs/analysis.md): the schema bounded how many records
# could come back and not how long any of them could be, so under constrained
# decoding a model repeating itself inside a single `quote` stayed grammar-valid
# for as long as it was allowed to generate. Two units in a 1,384-unit run were
# lost that way, at 436s and 535s, with `num_predict` already set to 1.5x the
# largest response the schema could legitimately contain.
#
# **Chosen from measurement, with headroom.** These are the lengths real records
# actually reach across 3,778 events in the owner's archive, and each bound sits
# roughly 2-4x above the observed maximum:
#
#     field          median   p99    observed max   bound
#     quote              86    433           1160    2000
#     description        78    190            274    1000
#     gist              158    369            479    2000
#     subtype            11     34             51     120
#     actor              11     33             60     150
#     participant name   12     39             97     200
#     address            27     75            175     320
#
# The bound exists to make a runaway impossible, not to shape a record, so it is
# deliberately generous: one that clipped a legitimate quote would trade a rare
# loud failure for a frequent silent one.
#
# It does **not** on its own guarantee a response fits `llm.num_predict` - 25
# maximal events still would not. What it removes is the unbounded case, where
# one field grows without limit; a response that reaches the cap now has to do
# it with many individually plausible records, which is a different and far
# rarer failure. `worst_case_response_tokens()` remains the check for the other
# half, and models a realistic full response rather than these ceilings.
MAX_QUOTE_CHARS = 2000
MAX_DESCRIPTION_CHARS = 1000
MAX_GIST_CHARS = 2000
MAX_SUBTYPE_CHARS = 120
MAX_ACTOR_CHARS = 150
MAX_NAME_CHARS = 200
MAX_ADDRESS_CHARS = 320
MAX_FILENAME_CHARS = 300
MAX_DATE_CHARS = 32
MAX_CURRENCY_CHARS = 8


_SOURCE_REF_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "file": {
            "type": "string",
            "maxLength": MAX_FILENAME_CHARS,
            "description": "Filename inside the email folder that the quote comes from.",
        },
        "quote": {
            "type": "string",
            "maxLength": MAX_QUOTE_CHARS,
            "description": "Verbatim span from that file, copied exactly, in the source language.",
        },
    },
    "required": ["file", "quote"],
}

def _kind_description() -> str:
    """The `kind` property's description: every member defined, in one string.

    A bare ``enum`` carries no per-value meaning, and that omission - not the
    vocabulary - is what pushed 90% of a real corpus into ``other``. The
    definitions go in ``description`` rather than the ``oneOf``-of-``const``
    form that would carry one description per value, for two reasons. This
    schema is handed to Ollama's ``format`` field and compiled into a sampling
    grammar: a plain string ``enum`` compiles to an alternation of literals and
    demonstrably works today, whereas ``oneOf`` support cannot be confirmed
    without a live model, and a schema that fails to compile fails closed on
    every extraction. Second, ``validate_against_schema`` below implements
    ``type``/``properties``/``required``/``items``/``enum`` and nothing else, so
    a ``oneOf`` would pass this project's own validator by not being read at
    all. Same information, no new failure modes.

    Whether this text actually reaches the model at all is a separate, open
    question: Ollama compiles ``format`` into a GBNF sampling grammar, which
    encodes structure and permitted literal values but has no known mechanism
    for carrying ``description`` prose along with them. So
    ``structured.SYSTEM_PROMPT`` spells the same definitions out as plain
    instruction text - the one delivery path that is unambiguous - and no
    longer tells the model to come here for them. This copy stays anyway: it
    is correct documentation of the schema, it costs nothing if a grammar
    drops it, and it is free upside the day a future Ollama does pass
    descriptions through.
    """
    missing = [m.value for m in EventKind if not EVENT_KIND_DEFINITIONS.get(m, "").strip()]
    if missing:
        raise AssertionError(f"EventKind members with no definition: {sorted(missing)}")
    defined = "; ".join(f"'{m.value}' = {EVENT_KIND_DEFINITIONS[m]}" for m in EventKind)
    return (
        "What happened - not the medium it happened through and not who was "
        f"involved. {defined}. Pick the most specific value that fits; "
        "'statement' covers what was merely asserted, 'other' only what none of "
        "the others describe."
    )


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
TOKENS_PER_EVENT = 113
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

_EVENT_PROPERTIES: dict[str, Any] = {
    "date": {
        "type": ["string", "null"],
        "maxLength": MAX_DATE_CHARS,
        "description": (
            "ISO 8601 date, possibly partial (2024-07-15, 2024-07, 2024), or null. "
            "Append a time only when the text names one: 2024-07-15T14:30."
        ),
    },
    "precision": {"type": "string", "enum": [m.value for m in DatePrecision]},
    "kind": {
        "type": "string",
        "enum": [m.value for m in EventKind],
        "description": _kind_description(),
    },
    "subtype": {
        "type": "string",
        "maxLength": MAX_SUBTYPE_CHARS,
        "description": (
            "Short free-text refinement, required and non-empty when kind is "
            "'other' and empty otherwise. Name the sort of event, not the "
            "medium, the sender or the topic."
        ),
    },
    "description": {"type": "string", "maxLength": MAX_DESCRIPTION_CHARS},
    "actors": {
        "type": "array",
        "items": {"type": "string", "maxLength": MAX_ACTOR_CHARS},
    },
    "source": _SOURCE_REF_SCHEMA,
    "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
    "amount": {
        "type": ["number", "null"],
        "description": "Numeric amount when the text names one, else null. Digits only - no currency symbol, no thousands separator.",
    },
    "currency": {
        "type": "string",
        "maxLength": MAX_CURRENCY_CHARS,
        "description": "Currency code when the text names one (EUR, CHF, USD), else an empty string.",
    },
}

_ACTION_ITEM_PROPERTIES: dict[str, Any] = {
    "description": {"type": "string", "maxLength": MAX_DESCRIPTION_CHARS},
    "owner": {"type": "string", "maxLength": MAX_NAME_CHARS},
    "due": {"type": ["string", "null"], "maxLength": MAX_DATE_CHARS},
    "source": _SOURCE_REF_SCHEMA,
}

_VERIFIED_PROPERTY: dict[str, Any] = {
    "type": "boolean",
    "description": "False when verify.py could not find the quote in the named source file.",
}

_OVERLAP_PROPERTY: dict[str, Any] = {
    "type": "number",
    "description": "Fraction of the quote found in the cited source; -1 when unmeasured.",
}

_VERIFICATION_REASON_PROPERTY: dict[str, Any] = {
    "type": "string",
    "enum": ["", "quote", "missing-source", "confidence"],
    "description": "Empty when verified; otherwise why the record failed verification.",
}

_PARTICIPANT_EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "maxLength": MAX_NAME_CHARS},
        "address": {"type": "string", "maxLength": MAX_ADDRESS_CHARS},
        "role": {"type": "string", "enum": [m.value for m in ParticipantRole]},
        # Required, and that is the enforcement rather than the prompt: under
        # constrained decoding the model cannot name a person without pointing
        # at the text that names them. A participant it cannot quote is a
        # participant it does not get to claim.
        #
        # A flat string rather than a nested SourceRef, for a reason that also
        # applies to events and action items: the `file` half of a SourceRef is
        # *always* overwritten with the file actually being read (see
        # `_as_document_participant`), so asking the model for it spends tokens
        # on a value that is discarded before anything reads it. Twenty
        # participants is twenty discarded values.
        #
        # It also keeps the participants array from being an array of nested
        # objects, which matters exactly when the grammar is not in force: with
        # constrained decoding defeated, a model returned that array *as the
        # whole response* on two of the owner's messages - valid JSON of the
        # wrong shape, which parses and satisfies nothing.
        "quote": {
            "type": "string",
            "maxLength": MAX_QUOTE_CHARS,
            "description": "Verbatim text naming this person - a signature, a letterhead, an issuer line.",
        },
    },
    "required": ["name", "address", "role", "quote"],
}

_PARTICIPANT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "address": {"type": "string"},
        "role": {"type": "string", "enum": [m.value for m in ParticipantRole]},
        "provenance": {
            "type": "string",
            "enum": [m.value for m in ParticipantSource],
            "description": "Where this participant came from: the envelope, the text, or unrecorded.",
        },
        "source": {
            "anyOf": [_SOURCE_REF_SCHEMA, {"type": "null"}],
            "description": "The quote naming this person; null for a header participant.",
        },
        "verified": _VERIFIED_PROPERTY,
        "verification_reason": _VERIFICATION_REASON_PROPERTY,
        "overlap": _OVERLAP_PROPERTY,
    },
    "required": ["name", "address", "role", "provenance"],
}

_VERIFICATION_SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "total": {"type": "integer"},
        "verified": {"type": "integer"},
        "unverified": {"type": "integer"},
        "low_confidence": {"type": "integer"},
        "missing_sources": {"type": "array", "items": {"type": "string"}},
        "legacy": {"type": "boolean"},
    },
    "required": [
        "total",
        "verified",
        "unverified",
        "low_confidence",
        "missing_sources",
        "legacy",
    ],
}

# The model-facing contract. Passed to generate_structured(schema=...) so
# sampling is constrained: "the model returned prose instead of JSON" stops
# being a failure mode. Everything the pipeline already knows is left out.
EXTRACTION_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "language": {
            "type": "string",
            # Was "e.g. 'German', 'English'", which contradicted the system
            # prompt's rule 1 ("work ENTIRELY in the source language") and left
            # the model to reconcile them. A --explain trace caught it doing
            # exactly that, at length: it reasoned its way from 'de' to 'German'
            # to 'Deutsch' and picked the last one to be safe. One authority now.
            "maxLength": 8,
            "description": "Lowercase ISO 639-1 code for the source text, e.g. 'de', 'en'.",
        },
        "gist": {
            "type": "string",
            "maxLength": MAX_GIST_CHARS,
            "description": "One or two sentences, in the source language.",
        },
        "participants": {
            "type": "array",
            "items": _PARTICIPANT_EXTRACTION_SCHEMA,
            "maxItems": MAX_PARTICIPANTS,
        },
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": _EVENT_PROPERTIES,
                "required": sorted(_EVENT_PROPERTIES),
            },
            "maxItems": MAX_EVENTS,
        },
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": _ACTION_ITEM_PROPERTIES,
                "required": sorted(_ACTION_ITEM_PROPERTIES),
            },
            "maxItems": MAX_ACTION_ITEMS,
        },
    },
    "required": ["language", "gist", "participants", "events", "action_items"],
}

# The storage contract: the full shape of analysis.json.
ANALYSIS_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "schema_version": {"type": "integer"},
        "message_uid": {"type": "string"},
        "sent_at": {"type": "string"},
        "subject": {"type": "string"},
        "language": {"type": "string"},
        "participants": {"type": "array", "items": _PARTICIPANT_SCHEMA},
        "gist": {"type": "string"},
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    **_EVENT_PROPERTIES,
                    "verified": _VERIFIED_PROPERTY,
                    "verification_reason": _VERIFICATION_REASON_PROPERTY,
                    "overlap": _OVERLAP_PROPERTY,
                },
                "required": sorted([*_EVENT_PROPERTIES, "verified", "verification_reason", "overlap"]),
            },
        },
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    **_ACTION_ITEM_PROPERTIES,
                    "verified": _VERIFIED_PROPERTY,
                    "verification_reason": _VERIFICATION_REASON_PROPERTY,
                    "overlap": _OVERLAP_PROPERTY,
                },
                "required": sorted([*_ACTION_ITEM_PROPERTIES, "verified", "verification_reason", "overlap"]),
            },
        },
        "model": {"type": "string"},
        "generated_at": {"type": "string"},
        "strategy": {"type": "string"},
        "prompt_hash": {"type": "string"},
        "inference_provider": {"type": "string"},
        "inference_host": {"type": "string"},
        "inference_local": {"type": ["boolean", "null"]},
        "folder": {"type": "string"},
        "verification": _VERIFICATION_SUMMARY_SCHEMA,
    },
    "required": [
        "schema_version",
        "message_uid",
        "sent_at",
        "subject",
        "language",
        "participants",
        "gist",
        "events",
        "action_items",
        "model",
        "generated_at",
        "strategy",
        "prompt_hash",
        "inference_provider",
        "inference_host",
        "inference_local",
        "folder",
        "verification",
    ],
}


# ---------------------------------------------------------------------------
# A small JSON Schema validator
# ---------------------------------------------------------------------------
#
# Deliberately dependency-free: this project ships no jsonschema dependency and
# only needs the subset it actually writes above (type / properties / required
# / items / enum). Returns a list of human-readable problems, empty when valid.


_TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def validate_against_schema(instance: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Validate ``instance`` against the subset of JSON Schema used in this module."""
    errors: list[str] = []

    expected = schema.get("type")
    if expected is not None:
        allowed = [expected] if isinstance(expected, str) else list(expected)
        if not any(_TYPE_CHECKS.get(t, lambda _v: True)(instance) for t in allowed):
            errors.append(f"{path}: expected type {allowed}, got {type(instance).__name__}")
            return errors

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} is not one of {schema['enum']}")

    if isinstance(instance, dict):
        properties = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in instance:
                errors.append(f"{path}: missing required property {name!r}")
        for name, value in instance.items():
            if name in properties:
                errors.extend(validate_against_schema(value, properties[name], f"{path}.{name}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected property {name!r}")

    if isinstance(instance, list) and "items" in schema:
        for index, item in enumerate(instance):
            errors.extend(validate_against_schema(item, schema["items"], f"{path}[{index}]"))

    return errors


# ---------------------------------------------------------------------------
# Drift guard
# ---------------------------------------------------------------------------


def _field_names(cls: type) -> set[str]:
    assert is_dataclass(cls)
    return {f.name for f in fields(cls)}


def _schema_property_names(schema: dict[str, Any]) -> set[str]:
    return set(schema.get("properties", {}))


def _assert_schemas_in_sync() -> None:
    """Fail at import time if a dataclass and its JSON Schema have drifted apart.

    Hand-written schemas are clearer than reflectively derived ones, but only
    if "clearer" cannot quietly become "wrong". Storage schemas must match
    their dataclass exactly; the model-facing extraction schema must be a
    subset (it omits fields the pipeline fills in itself).
    """
    storage_pairs = [
        (EmailAnalysis, ANALYSIS_JSON_SCHEMA),
        (Participant, _PARTICIPANT_SCHEMA),
        (SourceRef, _SOURCE_REF_SCHEMA),
        (VerificationSummary, _VERIFICATION_SUMMARY_SCHEMA),
        (Event, ANALYSIS_JSON_SCHEMA["properties"]["events"]["items"]),
        (ActionItem, ANALYSIS_JSON_SCHEMA["properties"]["action_items"]["items"]),
    ]
    for cls, schema in storage_pairs:
        expected = _field_names(cls)
        actual = _schema_property_names(schema)
        if expected != actual:
            raise AssertionError(
                f"JSON Schema for {cls.__name__} has drifted from the dataclass: "
                f"missing {sorted(expected - actual)}, extra {sorted(actual - expected)}"
            )

    # Keys the model is asked for that are not dataclass fields, because the
    # pipeline maps them onto one. Listed explicitly so the sync check stays a
    # check rather than becoming a suggestion: anything not named here is still
    # drift and still fails at import time.
    _EXTRACTION_ONLY: dict[type, set[str]] = {
        # -> SourceRef(file=<the file being read>, quote=<this>). The file half
        # is ours to fill, so the model is not asked for it.
        Participant: {"quote"},
    }

    extraction_pairs = [
        (Event, EXTRACTION_JSON_SCHEMA["properties"]["events"]["items"]),
        (ActionItem, EXTRACTION_JSON_SCHEMA["properties"]["action_items"]["items"]),
        (Participant, EXTRACTION_JSON_SCHEMA["properties"]["participants"]["items"]),
    ]
    for cls, schema in extraction_pairs:
        extra = _schema_property_names(schema) - _field_names(cls) - _EXTRACTION_ONLY.get(cls, set())
        if extra:
            raise AssertionError(
                f"Extraction schema for {cls.__name__} has properties the dataclass "
                f"does not define: {sorted(extra)}"
            )

    top_level_extra = _schema_property_names(EXTRACTION_JSON_SCHEMA) - _field_names(EmailAnalysis)
    if top_level_extra:
        raise AssertionError(
            f"Extraction schema has top-level properties EmailAnalysis does not define: "
            f"{sorted(top_level_extra)}"
        )


_assert_schemas_in_sync()
