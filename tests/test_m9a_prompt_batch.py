"""Module 9A: the prompt batch's schema half.

The prompt's ``<output_format>`` example is the schema's shape (RV2, bug 105),
and a payment says which way its money went and whether it moved (bug 119), a
decision whether it accepts or refuses (RQ2). Hermetic: no model, no network.
"""

from __future__ import annotations

from dataclasses import replace
import json
import re
from typing import Any

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.analyzers.structured import parse_extraction
from email_to_disk.analysis.extraction_schema import (
    ANALYSIS_JSON_SCHEMA,
    EXTRACTION_JSON_SCHEMA,
    validate_against_schema,
)
from email_to_disk.analysis.prompts import load_prompt
from email_to_disk.analysis.render import format_event
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    UNSTATED,
    EmailAnalysis,
    Event,
    EventKind,
    SourceRef,
)
from email_to_disk.analysis.serde import (
    analysis_from_dict,
    analysis_to_dict,
    event_from_dict,
    event_to_dict,
)

OUTCOME_FIELDS = ("payment_direction", "payment_state", "decision_outcome")
#: The block itself, not the `<task>` line that names it.
_OUTPUT_FORMAT = re.compile(r"^<output_format>\n(.*?)\n</output_format>$", re.S | re.M)


# ---------------------------------------------------------------------------
# The example is the schema's shape
# ---------------------------------------------------------------------------


def _output_format_example() -> Any:
    match = _OUTPUT_FORMAT.search(load_prompt("structured_system"))
    assert match, "structured_system.md has no <output_format> block"
    return json.loads(match.group(1))


def _disagreements(example: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Where the example departs from the schema, recursively.

    An object shows exactly the schema's keys, in its order (the grammar's
    emission order). An enum shows every allowed value as "a | b | c", in the
    schema's order, so a value added to the enum cannot be missing from what an
    unconstrained model reads. An array shows one item. Anything else must
    validate as the schema's type.
    """
    if "enum" in schema:
        if not isinstance(example, str) or example.split(" | ") != list(schema["enum"]):
            return [
                f"{path}: shows {example!r}, the schema allows {' | '.join(schema['enum'])}"
            ]
        return []
    if schema.get("type") == "object":
        if not isinstance(example, dict):
            return [f"{path}: expected an object"]
        problems = []
        keys, expected = list(example), list(schema["properties"])
        if keys != expected:
            problems.append(f"{path}: keys {keys}, the schema's are {expected}")
        missing = [k for k in schema.get("required", []) if k not in example]
        if missing:
            problems.append(f"{path}: required keys not shown {missing}")
        for key, value in example.items():
            if key in schema["properties"]:
                problems.extend(
                    _disagreements(value, schema["properties"][key], f"{path}.{key}")
                )
        return problems
    if schema.get("type") == "array":
        if not isinstance(example, list) or len(example) != 1:
            return [f"{path}: expected an array showing one item"]
        return _disagreements(example[0], schema["items"], f"{path}[0]")
    return validate_against_schema(example, schema, path)


def test_the_output_format_example_is_the_extraction_schemas_shape():
    """id: ADR-0007"""
    assert _disagreements(_output_format_example(), EXTRACTION_JSON_SCHEMA) == []


def test_the_agreement_check_catches_the_old_flat_example():
    """The RV2 shape - flat quote, no actors, no confidence, due_date - fails it.

    id: ADR-0007
    """
    example = _output_format_example()
    event = dict(example["events"][0])
    event["quote"] = event.pop("source")["quote"]
    del event["actors"]
    broken = {**example, "events": [event]}
    problems = _disagreements(broken, EXTRACTION_JSON_SCHEMA)
    assert any("actors" in p and "quote" in p for p in problems), problems


def test_the_example_names_every_outcome_value():
    """id: ADR-0007"""
    event = _output_format_example()["events"][0]
    assert event["payment_direction"] == "sender_receives | sender_pays | unstated"
    assert event["payment_state"] == "due | paid | unstated"
    assert event["decision_outcome"] == "accepted | refused | unstated"


# ---------------------------------------------------------------------------
# The grammar
# ---------------------------------------------------------------------------


def test_the_grammar_requires_the_outcome_fields_with_exactly_these_values():
    """id: ADR-0007"""
    event_schema = EXTRACTION_JSON_SCHEMA["properties"]["events"]["items"]
    for name in OUTCOME_FIELDS:
        assert name in event_schema["required"]
    props = event_schema["properties"]
    assert props["payment_direction"]["enum"] == [
        "sender_receives",
        "sender_pays",
        "unstated",
    ]
    assert props["payment_state"]["enum"] == ["due", "paid", "unstated"]
    assert props["decision_outcome"]["enum"] == ["accepted", "refused", "unstated"]
    order = list(props)
    assert all(order.index("kind") < order.index(name) for name in OUTCOME_FIELDS), (
        "the kind is chosen before the fields that depend on it"
    )


# ---------------------------------------------------------------------------
# Stored files written before the fields existed
# ---------------------------------------------------------------------------


def _event(kind: EventKind = EventKind.PAYMENT, **overrides: Any) -> Event:
    fields = {
        "date": "2026-11-01",
        "precision": "day",
        "kind": kind,
        "subtype": "",
        "description": "Rechnung",
        "actors": ("Anna",),
        "source": SourceRef(file="message_body.txt", quote="Rechnung über 120 EUR"),
        "confidence": 0.9,
        "amount": 120.0,
        "currency": "EUR",
        **overrides,
    }
    return Event(**fields)


def _analysis(*events: Event) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1",
        sent_at="2026-11-01T10:00:00+01:00",
        subject="s",
        language="de",
        participants=(),
        gist="g",
        events=events,
        action_items=(),
        model="m",
        generated_at="2026-11-01T10:00:00+00:00",
    )


def _old_event_dict(kind: str) -> dict[str, Any]:
    stored = event_to_dict(_event(EventKind(kind)))
    for name in OUTCOME_FIELDS:
        del stored[name]
    return stored


@pytest.mark.parametrize("kind", ["payment", "decision", "statement"])
def test_an_event_stored_before_the_fields_reads_as_unstated(kind):
    """id: ADR-0007"""
    event = event_from_dict(_old_event_dict(kind))
    assert (event.payment_direction, event.payment_state, event.decision_outcome) == (
        UNSTATED,
        UNSTATED,
        UNSTATED,
    )


def test_an_old_file_still_validates_as_stored_and_loads_without_a_rewrite(tmp_path):
    """id: ADR-0007"""
    payload = analysis_to_dict(_analysis(_event()))
    payload["events"] = [_old_event_dict("payment"), _old_event_dict("decision")]
    assert validate_against_schema(payload, ANALYSIS_JSON_SCHEMA) == []
    target = tmp_path / store.ANALYSIS_FILENAME
    written = json.dumps(payload, indent=2, ensure_ascii=False)
    target.write_text(written, encoding="utf-8")

    loaded = store.load(tmp_path, remind_reverify=False)

    assert loaded is not None and len(loaded.events) == 2
    assert {e.payment_state for e in loaded.events} == {UNSTATED}
    assert target.read_text(encoding="utf-8") == written, (
        "same schema version: no migration rewrite"
    )


# ---------------------------------------------------------------------------
# Round trips
# ---------------------------------------------------------------------------


def test_a_payment_and_a_decision_round_trip_through_analysis_json(tmp_path):
    """id: ADR-0007"""
    paid = _event(payment_direction="sender_receives", payment_state="paid")
    refused = _event(
        EventKind.DECISION, amount=None, currency="", decision_outcome="refused"
    )
    analysis = _analysis(paid, refused)

    store.save(tmp_path, analysis)
    on_disk = json.loads(
        (tmp_path / store.ANALYSIS_FILENAME).read_text(encoding="utf-8")
    )
    loaded = store.load(tmp_path, remind_reverify=False)

    assert validate_against_schema(on_disk, ANALYSIS_JSON_SCHEMA) == []
    assert on_disk["events"][0]["payment_direction"] == "sender_receives"
    assert on_disk["events"][0]["payment_state"] == "paid"
    assert on_disk["events"][1]["decision_outcome"] == "refused"
    assert loaded == analysis
    assert analysis_from_dict(analysis_to_dict(analysis)) == analysis


def test_a_model_payload_carries_the_outcome_fields_into_the_record():
    """id: ADR-0007"""
    payload = {
        "language": "de",
        "gist": "g",
        "participants": [],
        "events": [
            {
                **event_to_dict(_event()),
                "payment_direction": "sender_pays",
                "payment_state": "due",
            },
            {
                **event_to_dict(_event(EventKind.DECISION)),
                "decision_outcome": "accepted",
            },
        ],
        "action_items": [],
    }
    records = parse_extraction(payload, "message_body.txt")
    payment, decision = records.events
    assert (payment.payment_direction, payment.payment_state) == ("sender_pays", "due")
    assert decision.decision_outcome == "accepted"


# ---------------------------------------------------------------------------
# Held to their kind
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", [k for k in EventKind if k is not EventKind.PAYMENT])
def test_a_non_payment_cannot_carry_payment_fields(kind):
    """id: ADR-0007"""
    built = _event(kind, payment_direction="sender_receives", payment_state="paid")
    parsed = event_from_dict(
        {**event_to_dict(_event()), "kind": kind.value, "payment_state": "paid"}
    )
    for event in (built, parsed):
        assert (event.payment_direction, event.payment_state) == (UNSTATED, UNSTATED)


@pytest.mark.parametrize("kind", [k for k in EventKind if k is not EventKind.DECISION])
def test_a_non_decision_cannot_carry_an_outcome(kind):
    """id: ADR-0007"""
    assert _event(kind, decision_outcome="refused").decision_outcome == UNSTATED


def test_changing_a_payments_kind_drops_its_payment_fields():
    """`dataclasses.replace` is how a correction changes a kind.

    id: ADR-0007
    """
    paid = _event(payment_direction="sender_receives", payment_state="paid")
    assert paid.payment_state == "paid"
    restated = replace(paid, kind=EventKind.STATEMENT)
    assert (restated.payment_direction, restated.payment_state) == (UNSTATED, UNSTATED)


def test_an_unknown_value_is_unstated():
    """id: ADR-0007"""
    event = _event(payment_direction="incoming", payment_state="PAID ")
    assert event.payment_direction == UNSTATED
    assert event.payment_state == "paid"


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------


def test_render_shows_what_a_payment_and_a_decision_state():
    """id: ADR-0007"""
    paid = format_event(
        _event(payment_direction="sender_receives", payment_state="paid")
    )
    due_only = format_event(_event(payment_state="due"))
    refused = format_event(_event(EventKind.DECISION, decision_outcome="refused"))
    silent = format_event(_event())

    assert "`payment` (paid, sender receives)" in paid
    assert "`payment` (due)" in due_only
    assert "`decision` (refused)" in refused
    assert "(" not in silent.split("`payment`")[1].split("Rechnung")[0]
