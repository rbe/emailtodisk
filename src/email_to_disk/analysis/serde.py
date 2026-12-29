"""Serialisation and deserialisation of the analysis dataclasses.

Coerce-and-default: a stored record or a model payload is read tolerantly,
missing fields are filled in from the dataclass defaults, and nothing raises
on unexpected keys.  The analysis is a versioned artifact and must survive a
schema bump without losing its content.
"""

from __future__ import annotations

from typing import Any

from email_to_disk.analysis.schema import (
    ACTION_ITEM_FIELDS_LEFT_OUT,
    ADDED_FROM_VALUES,
    DATE_CHECK_UNCHECKED,
    DATE_CHECK_VALUES,
    EVENT_FIELDS_LEFT_OUT,
    PARTICIPANT_FIELDS_LEFT_OUT,
    SCHEMA_VERSION,
    UNMEASURED_OVERLAP,
    UNSTATED,
    ActionItem,
    DatePrecision,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    ParticipantRole,
    ParticipantSource,
    SourceRef,
    VerificationSummary,
)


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
        "payment_direction": str(event.payment_direction),
        "payment_state": str(event.payment_state),
        "decision_outcome": str(event.decision_outcome),
        "verified": bool(event.verified),
        "verification_reason": str(event.verification_reason),
        "overlap": float(event.overlap),
        "date_check": str(event.date_check),
        "added_from": str(event.added_from),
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
        # Missing on a file written before the fields existed, and read as
        # "unstated" - the model was never asked - with no migration: the
        # answer needs nothing a schema bump would add. `Event` coerces them
        # and clears them on any other kind.
        payment_direction=str(data.get("payment_direction", UNSTATED) or UNSTATED),
        payment_state=str(data.get("payment_state", UNSTATED) or UNSTATED),
        decision_outcome=str(data.get("decision_outcome", UNSTATED) or UNSTATED),
        verified=bool(data.get("verified", True)),
        verification_reason=str(data.get("verification_reason", "") or ""),
        overlap=_as_float(data.get("overlap", UNMEASURED_OVERLAP), UNMEASURED_OVERLAP),
        date_check=_date_check(data.get("date_check")),
        # Missing on a file written before wave 123: written by the model.
        added_from=_added_from(data.get("added_from")),
    )


def _added_from(value: Any) -> str:
    """A stored ``added_from``; anything unrecognised, or missing, is "" - the model's."""
    text = str(value or "").strip().lower()
    return text if text in ADDED_FROM_VALUES else ""


def _date_check(value: Any) -> str:
    """A stored ``date_check``; anything unrecognised, or missing, is "" - never checked.

    Unrecognised is not read as ``absent``: that is a verdict, and a value no
    verifier wrote is not one. ``reverify`` fills it in.
    """
    text = str(value or "").strip().lower()
    return text if text in DATE_CHECK_VALUES else DATE_CHECK_UNCHECKED


def participant_to_dict(participant: Participant) -> dict[str, Any]:
    return {
        "name": participant.name,
        "address": participant.address,
        "role": participant.role,
        "provenance": participant.provenance,
        "source": source_ref_to_dict(participant.source)
        if participant.source
        else None,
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
        raw_source = (
            {"file": "", "quote": str(quote)}
            if isinstance(quote, str) and quote
            else None
        )
    return Participant(
        name=str(data.get("name", "") or ""),
        address=str(data.get("address", "") or ""),
        role=ParticipantRole.coerce(data.get("role")),
        provenance=ParticipantSource.coerce(data.get("provenance")),
        source=source_ref_from_dict(raw_source)
        if isinstance(raw_source, dict)
        else None,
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
        missing_sources=tuple(str(x) for x in sources)
        if isinstance(sources, list)
        else (),
        legacy=bool(data.get("legacy", False)),
    )


def _stored(record: dict[str, Any], left_out: dict[str, Any]) -> dict[str, Any]:
    """A record without the fields that hold what a missing one reads as."""
    return {
        name: value
        for name, value in record.items()
        if name not in left_out or value != left_out[name]
    }


def analysis_to_dict(analysis: EmailAnalysis) -> dict[str, Any]:
    """The stored form, which leaves empty record fields out.

    ``event_to_dict`` and its siblings keep every field: the browser API sends them.
    """
    return {
        "schema_version": int(analysis.schema_version),
        "message_uid": analysis.message_uid,
        "sent_at": analysis.sent_at,
        "subject": analysis.subject,
        "language": analysis.language,
        "participants": [
            _stored(participant_to_dict(p), PARTICIPANT_FIELDS_LEFT_OUT)
            for p in analysis.participants
        ],
        "gist": analysis.gist,
        "events": [
            _stored(event_to_dict(e), EVENT_FIELDS_LEFT_OUT) for e in analysis.events
        ],
        "action_items": [
            _stored(action_item_to_dict(a), ACTION_ITEM_FIELDS_LEFT_OUT)
            for a in analysis.action_items
        ],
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
        events=tuple(event_from_dict(e) for e in events)
        if isinstance(events, list)
        else (),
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
            None
            if data.get("inference_local") is None
            else bool(data["inference_local"])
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
