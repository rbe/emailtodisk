"""Human corrections, applied on the way to a reader (feature 41).

``apply(analysis, corrections)`` returns the analysis a human should see: a
corrected date in place of the model's, a hidden record flagged, the
replaced values kept so a reader can say "was 15.05., corrected to 15.03.".

**What writes ``analysis.json`` reads it raw; what shows it reads it
reviewed.** Raw: summarize's reuse path (``store.load_for_update``),
``reverify``, refile's re-summarise. Reviewed: ``render``, the timeline
summarize writes at the end of a run, ``index``, the workshop's unit view and
``report``. ``store.save`` refuses a reviewed analysis, so the split cannot be
crossed by writing; ``tests/test_review.py`` lists the readers, so it cannot be
crossed by a reader added later either.

A hidden record stays where it was, flagged ``hidden``, rather than being
dropped: the index keys records by position (``relations.json`` stores
``<unit>#<ordinal>``), and removing one would hand its verdicts to its
neighbour. Every view filters it with ``is_hidden``.

Matching is against the model's own values, never against another
correction's result, so the order corrections were written in decides only
which value wins when two set the same field.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from email_to_disk.analysis.schema import (
    ActionItem,
    DatePrecision,
    DecisionOutcome,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    PaymentDirection,
    PaymentState,
    SourceRef,
    parse_date,
    precision_for,
)
from email_to_disk.archive import corrections as correction_file
from email_to_disk.archive.envelope import Evidence, Party
from email_to_disk.archive.corrections import (
    ACTION_ADD,
    ACTION_AMEND,
    ACTION_HIDE,
    RECORD_ACTION_ITEM,
    RECORD_EVENT,
    RECORD_GIST,
    RECORD_PARTICIPANT,
    Correction,
    CorrectionError,
)

REVIEW_AMENDED = "amended"
REVIEW_ADDED = "added"
REVIEW_HIDDEN = "hidden"

STATE_APPLIED = "applied"
STATE_AGREES = "agrees"
STATE_CHANGED = "changed"
STATE_AMBIGUOUS = "ambiguous"
STATE_DANGLING = "dangling"
#: In the order ``index`` reports them.
STATES = (STATE_APPLIED, STATE_AGREES, STATE_CHANGED, STATE_AMBIGUOUS, STATE_DANGLING)
#: ``changed`` still applies: the human read the sentence, and a new prompt
#: does not change what it says (decision 2). ``index`` lists it for re-check.
APPLYING_STATES = frozenset({STATE_APPLIED, STATE_CHANGED})

#: What ``amend`` may set, per record. A participant can only be hidden: a
#: misspelt name is an identity question, and ``people.json`` answers it.
AMENDABLE: dict[str, tuple[str, ...]] = {
    RECORD_EVENT: (
        "date",
        "precision",
        "kind",
        "subtype",
        "description",
        "amount",
        "currency",
        "actors",
        "payment_direction",
        "payment_state",
        "decision_outcome",
    ),
    RECORD_ACTION_ITEM: ("description", "owner", "due"),
    RECORD_GIST: ("gist",),
    RECORD_PARTICIPANT: (),
}
#: What a payment or a decision states about itself (module 9), the values a
#: correction may set, and the one kind each belongs to. Off its kind a field
#: reads ``unstated`` (``Event.__post_init__``), so setting one there is refused.
STATED_FIELDS: dict[str, tuple[tuple[str, ...], EventKind]] = {
    "payment_direction": (tuple(m.value for m in PaymentDirection), EventKind.PAYMENT),
    "payment_state": (tuple(m.value for m in PaymentState), EventKind.PAYMENT),
    "decision_outcome": (tuple(m.value for m in DecisionOutcome), EventKind.DECISION),
}
#: Who said a record and to whom (feature 40), overridable on the records
#: that carry a ``said:`` line. Applied by the attribution step, not here.
OVERRIDES = ("said_by", "said_to")
_OVERRIDABLE_RECORDS = frozenset({RECORD_EVENT, RECORD_ACTION_ITEM})
#: What ``add`` needs at the least, beyond its quote.
_REQUIRED_TO_ADD: dict[str, tuple[str, ...]] = {
    RECORD_EVENT: ("kind", "description"),
    RECORD_ACTION_ITEM: ("description",),
}


@dataclass(frozen=True)
class Outcome:
    """What became of one correction against the current analysis.

    ``number`` is its 1-based position in ``corrections.json``, the number
    ``corpus correct --withdraw`` takes. ``index`` is the record's position
    in its list of the reviewed analysis (``events``, ``action_items`` or
    ``participants``), None for a gist or when nothing was found.
    """

    number: int
    correction: Correction
    state: str
    index: int | None = None

    @property
    def applied(self) -> bool:
        return self.state in APPLYING_STATES


@dataclass(frozen=True)
class Review:
    analysis: EmailAnalysis
    outcomes: tuple[Outcome, ...] = ()


def is_hidden(record: object) -> bool:
    return getattr(record, "review", "") == REVIEW_HIDDEN


def was_values(record: object) -> dict[str, Any]:
    """The values a correction replaced, or {} when none did."""
    raw = getattr(record, "review_was", "") or ""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def said_overrides(record: object) -> dict[str, Any]:
    """``{"said_by": ..., "said_to": [...]}`` a correction set on this record, or {}."""
    raw = getattr(record, "review_said", "") or ""
    try:
        parsed = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def with_said(attribution, record: object):
    """``attribution`` with who said it and to whom replaced as a correction says.

    Replaced, not merged: the human read the text the cues were read from.
    The parties carry evidence ``review``, so every view says how they were
    known, and the index resolves them through the person model like any
    other party. Where the quote lies (``location``) is not changed: that is
    a fact about the file, and the correction is not a claim about it.
    """
    found = said_overrides(record)
    if not found:
        return attribution
    envelope = attribution.envelope
    disputed = set(envelope.disputed)
    changes: dict[str, Any] = {}
    if found.get("said_by"):
        changes["authors"] = (
            Party(name=str(found["said_by"]), evidence=Evidence.REVIEW.value),
        )
        changes["signed_by"] = None
        disputed.discard("author")
    if "said_to" in found:
        changes["addressees"] = tuple(
            Party(name=str(name), evidence=Evidence.REVIEW.value)
            for name in found["said_to"] or ()
        )
        disputed.discard("addressees")
    return replace(
        attribution, envelope=replace(envelope, **changes, disputed=frozenset(disputed))
    )


def reviewed(
    unit_dir: Path, analysis: EmailAnalysis, *, archive_root: str | Path | None = None
) -> EmailAnalysis:
    """The unit's analysis with its ``corrections.json`` applied."""
    return review_unit(unit_dir, analysis, archive_root=archive_root).analysis


def review_unit(
    unit_dir: Path,
    analysis: EmailAnalysis,
    *,
    sources: Mapping[str, str] | None = None,
    readings: Mapping[str, Sequence[str]] | None = None,
    archive_root: str | Path | None = None,
) -> Review:
    """``apply`` with the unit's own corrections, read quietly.

    ``archive_root`` is only what a warning about an unreadable corrections
    file is relative to.
    """
    return apply(
        analysis,
        correction_file.load(unit_dir, archive_root=archive_root),
        sources=sources,
        readings=readings,
    )


def field_values(record_type: str, record: object) -> dict[str, Any]:
    """A record's correctable fields as JSON values: what ``was`` and ``set`` hold.

    For a gist, ``record`` is the analysis.
    """
    if record_type == RECORD_EVENT:
        assert isinstance(record, Event)
        return {
            "date": record.date,
            "precision": record.precision,
            "kind": record.kind.value,
            "subtype": record.subtype,
            "description": record.description,
            "amount": record.amount,
            "currency": record.currency,
            "actors": list(record.actors),
            "payment_direction": record.payment_direction,
            "payment_state": record.payment_state,
            "decision_outcome": record.decision_outcome,
        }
    if record_type == RECORD_ACTION_ITEM:
        assert isinstance(record, ActionItem)
        return {
            "description": record.description,
            "owner": record.owner,
            "due": record.due,
        }
    if record_type == RECORD_PARTICIPANT:
        assert isinstance(record, Participant)
        return {"name": record.name, "address": record.address, "role": record.role}
    if record_type == RECORD_GIST:
        assert isinstance(record, EmailAnalysis)
        return {"gist": record.gist}
    raise CorrectionError(f"Unknown record {record_type!r}.")


def records_of(analysis: EmailAnalysis, record_type: str) -> tuple:
    if record_type == RECORD_EVENT:
        return analysis.events
    if record_type == RECORD_ACTION_ITEM:
        return analysis.action_items
    if record_type == RECORD_PARTICIPANT:
        return analysis.participants
    if record_type == RECORD_GIST:
        return (analysis,)
    raise CorrectionError(f"Unknown record {record_type!r}.")


def candidates(
    analysis: EmailAnalysis, record_type: str, source_file: str, quote: str
) -> list[int]:
    """Positions of the records citing exactly ``(source_file, quote)``.

    A participant read off the envelope cites nothing and is never a
    candidate: it is not an extraction, so there is nothing to correct.
    """
    if record_type == RECORD_GIST:
        return [0]
    found: list[int] = []
    for position, record in enumerate(records_of(analysis, record_type)):
        source = getattr(record, "source", None)
        if source is not None and source.file == source_file and source.quote == quote:
            found.append(position)
    return found


def locate(analysis: EmailAnalysis, correction: Correction) -> tuple[str, int | None]:
    """The state of one correction against the model's records, and its record.

    ``add`` is not located here: it names no existing record.
    """
    record_type = correction.record
    found = candidates(analysis, record_type, correction.source_file, correction.quote)
    if not found:
        return STATE_DANGLING, None
    records = records_of(analysis, record_type)
    values_of = {i: field_values(record_type, records[i]) for i in found}
    targets = _amended_fields(correction)
    if len(found) > 1:
        narrowed = [
            i for i in found if correction.was and holds(values_of[i], correction.was)
        ]
        if not narrowed and targets:
            # The model may now say what the human said for exactly one of them.
            narrowed = [i for i in found if holds(values_of[i], targets)]
            if len(narrowed) == 1:
                return STATE_AGREES, narrowed[0]
        if len(narrowed) != 1:
            return STATE_AMBIGUOUS, None
        found = narrowed
    position = found[0]
    current = values_of[position]
    if correction.action == ACTION_AMEND and targets and holds(current, targets):
        return STATE_AGREES, position
    if correction.was and not holds(current, correction.was):
        return STATE_CHANGED, position
    return STATE_APPLIED, position


def apply(
    analysis: EmailAnalysis,
    corrections: Iterable[Correction],
    *,
    sources: Mapping[str, str] | None = None,
    readings: Mapping[str, Sequence[str]] | None = None,
) -> Review:
    """Apply every active correction. Withdrawn ones are skipped and get no outcome.

    ``sources`` (file name -> text) lets an ``add`` be checked against the
    text it cites again; without it the check made when it was written stands.
    ``readings`` are the same files' marker-free quoted blocks
    (`quoted_readings.marker_free_readings`), read as verification reads them.
    """
    numbered = [
        (number, item)
        for number, item in enumerate(corrections, start=1)
        if item.active
    ]
    if not numbered:
        return Review(analysis)

    outcomes: list[Outcome] = []
    # (record type, position) -> fields to set, in file order; and hidden ones.
    changes: dict[tuple[str, int], dict[str, Any]] = {}
    hidden: set[tuple[str, int]] = set()
    additions: list[tuple[int, Correction]] = []
    # (file, quote) -> who said it and to whom. Keyed by the sentence, not the
    # record: who said a sentence is one answer for every record citing it.
    said: dict[tuple[str, str], dict[str, Any]] = {}

    for number, item in numbered:
        if item.action == ACTION_ADD:
            additions.append((number, item))
            continue
        state, position = locate(analysis, item)
        outcomes.append(Outcome(number, item, state, position))
        if state not in APPLYING_STATES or position is None:
            continue
        key = (item.record, position)
        if item.action == ACTION_HIDE:
            hidden.add(key)
        else:
            changes.setdefault(key, {}).update(_amended_fields(item))
            overrides = {
                name: item.values[name] for name in OVERRIDES if name in item.values
            }
            if overrides:
                said.setdefault((item.source_file, item.quote), {}).update(overrides)

    events = list(analysis.events)
    items = list(analysis.action_items)
    participants = list(analysis.participants)
    lists = {
        RECORD_EVENT: events,
        RECORD_ACTION_ITEM: items,
        RECORD_PARTICIPANT: participants,
    }
    gist, gist_review, gist_was = analysis.gist, "", ""
    for key in sorted({*changes, *hidden}):
        record_type, position = key
        fields = changes.get(key, {})
        if record_type == RECORD_GIST:
            if "gist" in fields:
                gist_was, gist, gist_review = (
                    analysis.gist,
                    str(fields["gist"]),
                    REVIEW_AMENDED,
                )
            continue
        target = lists[record_type]
        original = field_values(record_type, target[position])
        updated = replace(target[position], **_as_record_fields(record_type, fields))
        now = field_values(record_type, updated)
        # Only what actually changed, read off the record as it now is: a date
        # set with the precision it already had replaced the date, not the
        # precision, and a payment state on what is no longer a payment reads
        # "unstated" (`Event.__post_init__`), so it replaced nothing.
        was = {
            name: original[name]
            for name in fields
            if name in original and not _same(original[name], now[name])
        }
        target[position] = replace(
            updated,
            review=REVIEW_HIDDEN if key in hidden else REVIEW_AMENDED,
            review_was=json.dumps(was, ensure_ascii=False, sort_keys=True)
            if was
            else "",
        )
    if said:
        for target in (events, items):
            for position, record in enumerate(target):
                found = said.get((record.source.file, record.source.quote))
                if found:
                    target[position] = replace(
                        record,
                        review=record.review or REVIEW_AMENDED,
                        review_said=json.dumps(
                            found, ensure_ascii=False, sort_keys=True
                        ),
                    )

    for number, item in additions:
        record = _added_record(item, sources, readings)
        if record is None:
            outcomes.append(Outcome(number, item, STATE_DANGLING))
            continue
        existing = candidates(analysis, item.record, item.source_file, item.quote)
        records = records_of(analysis, item.record)
        if any(
            holds(field_values(item.record, records[i]), _amended_fields(item))
            for i in existing
        ):
            outcomes.append(Outcome(number, item, STATE_AGREES, existing[0]))
            continue
        target = lists[item.record]
        target.append(record)
        outcomes.append(Outcome(number, item, STATE_APPLIED, len(target) - 1))

    outcomes.sort(key=lambda outcome: outcome.number)
    return Review(
        replace(
            analysis,
            events=tuple(events),
            action_items=tuple(items),
            participants=tuple(participants),
            gist=gist,
            gist_review=gist_review,
            gist_was=gist_was,
        ),
        tuple(outcomes),
    )


def normalise_values(
    record_type: str, action: str, values: Mapping[str, Any]
) -> dict[str, Any]:
    """Check what a correction sets and return it in stored form, or raise.

    Called when a correction is written, so the file holds only values
    ``apply`` can use. A date given without a precision gets the precision
    the date has, so the file says exactly what is applied.
    """
    if action == ACTION_HIDE:
        if values:
            raise CorrectionError("A hide sets nothing; drop the values or use amend.")
        return {}
    allowed = set(AMENDABLE.get(record_type, ()))
    if record_type in _OVERRIDABLE_RECORDS:
        allowed.update(OVERRIDES)
    if record_type == RECORD_PARTICIPANT:
        raise CorrectionError(
            "A participant can only be hidden. A misspelt or merged name is people.json's."
        )
    if action == ACTION_ADD and record_type not in _REQUIRED_TO_ADD:
        raise CorrectionError(
            f"Only an event or an action item can be added, not a {record_type}."
        )
    unknown = sorted(set(values) - allowed)
    if unknown:
        raise CorrectionError(
            f"A {record_type} correction cannot set {', '.join(unknown)}; "
            f"it can set {', '.join(sorted(allowed))}."
        )
    if not values:
        raise CorrectionError("An amend needs at least one value to set.")

    clean: dict[str, Any] = {}
    for name, value in values.items():
        clean[name] = _clean_value(name, value)
    if record_type == RECORD_EVENT and clean.get("date") and "precision" not in clean:
        clean["precision"] = precision_for(clean["date"])
    if record_type == RECORD_EVENT and "kind" in clean:
        check_stated_kind(clean, clean["kind"])
    if action == ACTION_ADD:
        missing = [
            name for name in _REQUIRED_TO_ADD[record_type] if not clean.get(name)
        ]
        if missing:
            raise CorrectionError(f"An added {record_type} needs {', '.join(missing)}.")
    return clean


def check_stated_kind(values: Mapping[str, Any], kind: EventKind | str) -> None:
    """Refuse a stated field set on an event of a kind it does not belong to.

    ``kind`` is the kind the event will have: the one the same correction sets,
    else the one it has with the unit's corrections applied. Off its kind the
    field reads ``unstated`` whatever is set, so accepting it would write a
    correction that changes nothing.
    """
    kind = EventKind.coerce(kind)
    for name, (_, belongs_to) in STATED_FIELDS.items():
        if name in values and kind != belongs_to:
            article = "an" if kind.value[0] in "aeiou" else "a"
            raise CorrectionError(
                f"{name} belongs to a {belongs_to.value}, and this event is {article} {kind.value}. "
                f"Set kind={belongs_to.value} in the same correction if that is what it is."
            )


def _clean_value(name: str, value: Any) -> Any:
    text = "" if value is None else value
    if name in STATED_FIELDS:
        allowed = STATED_FIELDS[name][0]
        cleaned = str(text).strip().lower()
        if cleaned not in allowed:
            raise CorrectionError(
                f"{name} {cleaned!r} is not one of {', '.join(allowed)}."
            )
        return cleaned
    if name in ("date", "due"):
        text = str(text).strip()
        if text.lower() in ("", "none", "null"):
            return None
        if parse_date(text) is None:
            raise CorrectionError(
                f"{name} {text!r} is not an ISO date: write 2026-03-15, 2026-03 or 2026-03-15T09:30."
            )
        return text
    if name == "precision":
        text = str(text).strip().lower()
        if text not in {member.value for member in DatePrecision}:
            raise CorrectionError(
                f"precision {text!r} is not one of {', '.join(m.value for m in DatePrecision)}."
            )
        return text
    if name == "kind":
        text = str(text).strip().lower()
        if text not in {member.value for member in EventKind}:
            raise CorrectionError(
                f"kind {text!r} is not one of {', '.join(m.value for m in EventKind)}."
            )
        return text
    if name == "amount":
        if isinstance(text, (int, float)) and not isinstance(text, bool):
            return float(text)
        raw = str(text).strip()
        if raw.lower() in ("", "none", "null"):
            return None
        try:
            return float(raw.replace(",", "."))
        except ValueError:
            raise CorrectionError(f"amount {raw!r} is not a number.") from None
    if name == "currency":
        return str(text).strip().upper()
    if name in ("actors", "said_to"):
        if isinstance(text, (list, tuple)):
            names = [str(part).strip() for part in text]
        else:
            names = [part.strip() for part in str(text).split(",")]
        return [part for part in names if part]
    if name in ("description", "gist"):
        cleaned = str(text).strip()
        if not cleaned:
            raise CorrectionError(f"{name} cannot be empty; hide the record instead.")
        return cleaned
    if name == "said_by":
        cleaned = str(text).strip()
        if not cleaned:
            raise CorrectionError("said_by needs a name: who said it.")
        return cleaned
    return str(text).strip()


def _amended_fields(correction: Correction) -> dict[str, Any]:
    """The record fields a correction sets, without the attribution overrides."""
    allowed = AMENDABLE.get(correction.record, ())
    return {name: value for name, value in correction.values.items() if name in allowed}


def _as_record_fields(record_type: str, fields: Mapping[str, Any]) -> dict[str, Any]:
    converted: dict[str, Any] = {}
    for name, value in fields.items():
        if name == "kind":
            converted[name] = EventKind.coerce(value)
        elif name == "actors":
            converted[name] = tuple(str(part) for part in value or ())
        elif name == "precision":
            converted[name] = DatePrecision.coerce(value)
        elif name in ("date", "due"):
            converted[name] = str(value) if value not in (None, "") else None
        elif name == "amount":
            converted[name] = None if value is None else float(value)
        else:
            converted[name] = "" if value is None else str(value)
    if record_type == RECORD_EVENT and "date" in fields:
        # The stored check was of the model's date (bug 107); the human's
        # replaces it, so no verdict is carried over.
        converted["date_check"] = ""
    return converted


def _added_record(
    correction: Correction,
    sources: Mapping[str, str] | None,
    readings: Mapping[str, Sequence[str]] | None = None,
) -> Event | ActionItem | None:
    """The record an ``add`` puts in, or None when its quote is gone from ``sources``.

    It carries ``verified`` because its quote passed the matcher ``verify.py``
    uses, when it was written and again here when the text is to hand; that is
    all *verified* has ever meant. ``added`` says a human, not the model, made
    the claim, and ``report`` counts it apart. A quote that wraps across two
    ``>``-quoted lines is found in ``readings``, as the verifier finds it.
    """
    if sources is not None:
        from email_to_disk.analysis.verify import quote_occurs_in_file

        text = sources.get(correction.source_file)
        if text is None or not quote_occurs_in_file(
            correction.quote, text, (readings or {}).get(correction.source_file, ())
        ):
            return None
    fields = _as_record_fields(correction.record, _amended_fields(correction))
    source = SourceRef(file=correction.source_file, quote=correction.quote)
    if correction.record == RECORD_EVENT:
        date = fields.get("date")
        return Event(
            date=date,
            precision=fields.get("precision") or precision_for(date),
            kind=fields.get("kind", EventKind.OTHER),
            subtype=fields.get("subtype", ""),
            description=fields.get("description", ""),
            actors=fields.get("actors", ()),
            source=source,
            confidence=1.0,
            amount=fields.get("amount"),
            currency=fields.get("currency", ""),
            **{name: fields[name] for name in STATED_FIELDS if name in fields},
            verified=True,
            overlap=1.0,
            review=REVIEW_ADDED,
        )
    return ActionItem(
        description=fields.get("description", ""),
        owner=fields.get("owner", ""),
        due=fields.get("due"),
        source=source,
        verified=True,
        overlap=1.0,
        review=REVIEW_ADDED,
    )


def holds(values: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    """Every expected field has its expected value, compared as stored JSON."""
    return all(_same(values.get(name), want) for name, want in expected.items())


def _same(first: Any, second: Any) -> bool:
    if first in (None, "") and second in (None, ""):
        return True
    if _is_number(first) and _is_number(second):
        return float(first) == float(second)
    if isinstance(first, (list, tuple)) or isinstance(second, (list, tuple)):
        if not isinstance(first, (list, tuple)) or not isinstance(
            second, (list, tuple)
        ):
            return False
        return [str(part) for part in first] == [str(part) for part in second]
    return first == second


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def visible(records: Sequence) -> list:
    """The records a view shows: everything but the hidden."""
    return [record for record in records if not is_hidden(record)]
