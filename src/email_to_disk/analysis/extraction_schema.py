"""JSON Schema blobs handed to the model and used to validate stored records.

Two schemas:

``EXTRACTION_JSON_SCHEMA``
    The model-facing contract, passed to
    ``BaseLLMProvider.generate_structured(..., schema=...)`` so Ollama's
    sampling is constrained to valid JSON.  It is a strict subset: it omits
    everything the pipeline knows for itself (uid, subject, timestamps, model
    name) and everything only verification may set (``verified``).

``ANALYSIS_JSON_SCHEMA``
    The storage contract - the full shape of ``analysis.json``.

Drift between the hand-written schemas and the dataclasses is not a review
problem, it is an import-time error: ``_assert_schemas_in_sync()`` runs at the
bottom of this module and compares field names both ways.

A small JSON Schema validator (``validate_against_schema``) also lives here:
deliberately dependency-free, covering the subset this project writes
(type / properties / required / items / enum).
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from typing import Any

from email_to_disk.analysis.schema import (
    ADDED_FROM_VALUES,
    DATE_CHECK_VALUES,
    EVENT_KIND_DEFINITIONS,
    MAX_ACTION_ITEMS,
    MAX_EVENTS,
    MAX_PARTICIPANTS,
    ActionItem,
    DatePrecision,
    DecisionOutcome,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    ParticipantRole,
    ParticipantSource,
    PaymentDirection,
    PaymentState,
    SourceRef,
    VerificationSummary,
)

# ---------------------------------------------------------------------------
# String-length bounds for model-authored fields
# ---------------------------------------------------------------------------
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
    missing = [
        m.value for m in EventKind if not EVENT_KIND_DEFINITIONS.get(m, "").strip()
    ]
    if missing:
        raise AssertionError(f"EventKind members with no definition: {sorted(missing)}")
    defined = "; ".join(f"'{m.value}' = {EVENT_KIND_DEFINITIONS[m]}" for m in EventKind)
    return (
        "What happened - not the medium it happened through and not who was "
        f"involved. {defined}. Pick the most specific value that fits; "
        "'statement' covers what was merely asserted, 'other' only what none of "
        "the others describe."
    )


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
        # Who said it is derived without the model (feature 40); this field is
        # whom the record is about, which the index reads as `about`.
        "description": "The people the record is about, not who said or wrote it.",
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
    # The outcome fields. Required on every event, as `amount` is, because the
    # grammar has no conditionals; the kind they belong to is said here and in
    # the prompt, and enforced by `Event.__post_init__`, which makes them
    # "unstated" on any other kind. After `kind` in emission order, so the
    # model has chosen the kind before it writes them.
    "payment_direction": {
        "type": "string",
        "enum": [m.value for m in PaymentDirection],
        "description": (
            "On a payment: 'sender_receives' when whoever the document is from gets "
            "the money, 'sender_pays' when they pay it. "
            "'unstated' when the "
            "text does not say, and on every other kind."
        ),
    },
    "payment_state": {
        "type": "string",
        "enum": [m.value for m in PaymentState],
        "description": (
            "On a payment: 'due' when the money is still owed, requested or "
            "falling due, 'paid' when the text reports it already moved. "
            "'unstated' when the text does not say, and on every other kind."
        ),
    },
    "decision_outcome": {
        "type": "string",
        "enum": [m.value for m in DecisionOutcome],
        "description": (
            "On a decision: 'accepted' or 'refused' - whether it accepts or "
            "refuses what it decides on. 'unstated' when the text does not say, "
            "and on every other kind."
        ),
    },
}

#: Event properties a stored file may lack because it was written before they
#: existed; each reads as its default (``serde.event_from_dict``). Not required
#: in the storage schema, for the reason ``date_check`` is not (bug 107).
_EVENT_PROPERTIES_ADDED_LATER = (
    "payment_direction",
    "payment_state",
    "decision_outcome",
)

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

_DATE_CHECK_PROPERTY: dict[str, Any] = {
    "type": "string",
    "enum": list(DATE_CHECK_VALUES),
    "description": "Whether the quote states the event's date; empty when never checked.",
}

_ADDED_FROM_PROPERTY: dict[str, Any] = {
    "type": "string",
    "enum": list(ADDED_FROM_VALUES),
    "description": (
        "Empty when the model wrote the record; 'action_item' for a request the "
        "analyzer added for an action item the model wrote without one."
    ),
}

_VERIFICATION_REASON_PROPERTY: dict[str, Any] = {
    "type": "string",
    "enum": ["", "quote", "near-miss", "partial-word", "missing-source", "confidence"],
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
                    "date_check": _DATE_CHECK_PROPERTY,
                    "added_from": _ADDED_FROM_PROPERTY,
                },
                # date_check is not required: a file written before it existed
                # lacks it, and reads as "" - never checked (bug 107). The
                # outcome fields likewise, reading as "unstated", and
                # added_from, reading as "" - written by the model.
                "required": sorted(
                    [
                        *(
                            p
                            for p in _EVENT_PROPERTIES
                            if p not in _EVENT_PROPERTIES_ADDED_LATER
                        ),
                        "verified",
                        "verification_reason",
                        "overlap",
                    ]
                ),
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
                "required": sorted(
                    [
                        *_ACTION_ITEM_PROPERTIES,
                        "verified",
                        "verification_reason",
                        "overlap",
                    ]
                ),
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


def validate_against_schema(
    instance: Any, schema: dict[str, Any], path: str = "$"
) -> list[str]:
    """Validate ``instance`` against the subset of JSON Schema used in this module."""
    errors: list[str] = []

    expected = schema.get("type")
    if expected is not None:
        allowed = [expected] if isinstance(expected, str) else list(expected)
        if not any(_TYPE_CHECKS.get(t, lambda _v: True)(instance) for t in allowed):
            errors.append(
                f"{path}: expected type {allowed}, got {type(instance).__name__}"
            )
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
                errors.extend(
                    validate_against_schema(value, properties[name], f"{path}.{name}")
                )
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected property {name!r}")

    if isinstance(instance, list) and "items" in schema:
        for index, item in enumerate(instance):
            errors.extend(
                validate_against_schema(item, schema["items"], f"{path}[{index}]")
            )

    return errors


# ---------------------------------------------------------------------------
# Drift guard
# ---------------------------------------------------------------------------


#: Dataclass fields that ``review.apply`` sets on the way to a reader and
#: ``store.save`` refuses to write (feature 41). They are not part of the
#: stored shape, so the storage schemas leave them out; named here so that
#: any other unlisted field is still drift.
_REVIEW_ONLY_FIELDS = frozenset(
    {"review", "review_was", "review_said", "gist_review", "gist_was"}
)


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
        expected = _field_names(cls) - _REVIEW_ONLY_FIELDS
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
        extra = (
            _schema_property_names(schema)
            - _field_names(cls)
            - _EXTRACTION_ONLY.get(cls, set())
        )
        if extra:
            raise AssertionError(
                f"Extraction schema for {cls.__name__} has properties the dataclass "
                f"does not define: {sorted(extra)}"
            )

    top_level_extra = _schema_property_names(EXTRACTION_JSON_SCHEMA) - _field_names(
        EmailAnalysis
    )
    if top_level_extra:
        raise AssertionError(
            f"Extraction schema has top-level properties EmailAnalysis does not define: "
            f"{sorted(top_level_extra)}"
        )


_assert_schemas_in_sync()
