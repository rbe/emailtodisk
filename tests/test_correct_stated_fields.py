"""A correction can set what a payment or a decision says about itself.

Module 9 (wave 117) gave an event ``payment_direction`` (``sender_receives``,
``sender_pays``, ``unstated``), ``payment_state`` (``due``, ``paid``,
``unstated``) and ``decision_outcome`` (``accepted``, ``refused``,
``unstated``), but ``corpus correct`` could not set them. The owner decided on
18 November that they are editable, so that a wrong answer is fixed by hand and
the index files the fix: a corrected ``paid`` closes the payment by itself
(``reported-paid``), a corrected ``refused`` decision is a refusal.

- A value outside the vocabulary is refused, naming the allowed values, and
  nothing is written.
- Each field belongs to its kind. Setting one on an event of another kind is
  refused, naming the kind the event has (with the unit's corrections applied,
  or the kind the same correction sets). A later correction that changes the
  kind away leaves the earlier one in the file but without effect: the record
  reads ``unstated``, as ``Event.__post_init__`` makes any off-kind value.
- The correction survives a re-run of summarize and reaches the index.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from email_to_disk import cli
from email_to_disk.analysis import review, store
from email_to_disk.analysis.correct import build_correction, run_correct
from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive import corrections
from email_to_disk.archive.corrections import Correction, CorrectionError
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.relations import (
    DERIVATION_PAID,
    DERIVATION_REPLY,
    OUTCOME_FULFILLED,
    OUTCOME_REFUSED,
    OUTCOME_RESPONDED,
)
from email_to_disk.index.schema import index_path
from email_to_disk.serve import corrections as serve_corrections
from tests.test_index_query import ask
from tests.test_index_relations import BODY, event, unit
from tests.test_relations_phase2 import ANNA, BOB, headers

QUOTE = "the quoted span"
PAYING = "2024-01-15_0930_a_1001"
REPLY = "2024-01-16_0930_b_1002"


def payment(state: str = "due", direction: str = "unstated"):
    return replace(
        event(EventKind.PAYMENT, description="Gebuehr"),
        payment_state=state,
        payment_direction=direction,
    )


def decision(outcome: str):
    return replace(
        event(EventKind.DECISION, date="2024-01-16", description="Antwort"),
        decision_outcome=outcome,
    )


def correct(root: Path, settings_for, capsys, unit_name: str, *argv: str) -> str:
    """``corpus correct UNIT --file BODY --quote QUOTE ARGV...``, parsed by the real parser."""
    args = cli.build_parser().parse_args(
        ["correct", unit_name, "--file", BODY, "--quote", QUOTE, *argv]
    )
    run_correct(settings_for(root), args)
    return capsys.readouterr().out


def reviewed_event(unit_dir: Path, position: int = 0):
    analysis = store.load(unit_dir, upgrade_in_place=False)
    return review.reviewed(unit_dir, analysis).events[position]


def build(root: Path) -> sqlite3.Connection:
    build_index(ArchiveStorage(root))
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return conn


def unanswered(root: Path) -> list[str]:
    payload = render_json(ask(root, unanswered=True), QuerySpec(unanswered=True))
    return [r["description"] for u in payload["units"] for r in u["records"]]


def closed_by_itself(root: Path) -> list[tuple[str, str, str]]:
    from email_to_disk.index.query import _obligations_in_scope
    from email_to_disk.index.query_command import open_index

    conn = open_index(root)
    conn.row_factory = sqlite3.Row
    found = _obligations_in_scope(conn, QuerySpec(unanswered=True), {}, None)
    return [
        (o.closed_by.source, o.closed_by.outcome, o.closed_by.derivation)
        for o in found.values()
        if o.closed_by is not None
    ]


def rerun(unit_dir: Path) -> None:
    """What a re-summarise does to the file: rewrites analysis.json with the model's answer."""
    analysis = store.load(unit_dir, upgrade_in_place=False)
    store.save(unit_dir, replace(analysis, generated_at="2024-02-01T10:00:00"))


# ---------------------------------------------------------------------------
# What the CLI takes and refuses
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("assignment", "allowed"),
    [
        ("payment_state=settled", "due, paid, unstated"),
        ("payment_direction=inbound", "sender_receives, sender_pays, unstated"),
        ("payment_state=", "due, paid, unstated"),
    ],
)
def test_a_value_outside_the_vocabulary_is_refused_and_nothing_is_written(
    tmp_path, settings_for, capsys, assignment, allowed
):
    """id: ADR-0008"""
    unit_dir = unit(tmp_path, PAYING, [payment()])

    out = correct(tmp_path, settings_for, capsys, PAYING, "--set", assignment)

    assert allowed in out
    assert not corrections.corrections_path(unit_dir).exists()


def test_decision_outcome_outside_the_vocabulary_is_refused(tmp_path):
    """id: ADR-0008"""
    analysis = store.load(
        unit(tmp_path, REPLY, [decision("accepted")]), upgrade_in_place=False
    )
    with pytest.raises(CorrectionError, match="accepted, refused, unstated"):
        build_correction(
            analysis,
            record="event",
            action="amend",
            position=0,
            values={"decision_outcome": "maybe"},
        )


def test_values_are_read_without_case_or_spaces(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    unit_dir = unit(tmp_path, PAYING, [payment()])

    out = correct(
        tmp_path, settings_for, capsys, PAYING, "--set", "payment_state= PAID "
    )

    assert "Correction 1" in out
    (stored,) = corrections.load(unit_dir)
    assert dict(stored.values) == {"payment_state": "paid"}
    assert dict(stored.was) == {"payment_state": "due"}


@pytest.mark.parametrize(
    ("events", "assignment", "kind"),
    [
        ([decision("accepted")], "payment_state=paid", "decision"),
        ([decision("accepted")], "payment_direction=sender_receives", "decision"),
        ([payment()], "decision_outcome=refused", "payment"),
        ([event(EventKind.STATEMENT)], "payment_state=paid", "statement"),
    ],
)
def test_a_field_set_on_an_event_of_another_kind_is_refused_naming_its_kind(
    tmp_path, settings_for, capsys, events, assignment, kind
):
    """id: ADR-0008"""
    unit_dir = unit(tmp_path, PAYING, events)

    out = correct(tmp_path, settings_for, capsys, PAYING, "--set", assignment)

    assert f"is a {kind}" in out
    assert not corrections.corrections_path(unit_dir).exists()


def test_the_kind_set_in_the_same_correction_is_the_kind_that_counts(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    unit_dir = unit(tmp_path, PAYING, [event(EventKind.STATEMENT)])

    refused = correct(
        tmp_path,
        settings_for,
        capsys,
        PAYING,
        "--set",
        "kind=decision",
        "--set",
        "payment_state=paid",
    )
    assert "is a decision" in refused
    assert not corrections.corrections_path(unit_dir).exists()

    out = correct(
        tmp_path,
        settings_for,
        capsys,
        PAYING,
        "--set",
        "kind=payment",
        "--set",
        "payment_state=paid",
    )
    assert "Correction 1" in out
    record = reviewed_event(unit_dir)
    assert (record.kind, record.payment_state) == (EventKind.PAYMENT, "paid")


def test_a_kind_an_earlier_correction_set_is_the_kind_that_counts(
    tmp_path, settings_for, capsys
):
    """What the workshop shows is the reviewed record; the check reads the same.

    id: ADR-0008
    """
    unit_dir = unit(tmp_path, PAYING, [event(EventKind.STATEMENT)])
    correct(tmp_path, settings_for, capsys, PAYING, "--set", "kind=payment")

    out = correct(tmp_path, settings_for, capsys, PAYING, "--set", "payment_state=paid")

    assert "Correction 2" in out
    assert reviewed_event(unit_dir).payment_state == "paid"


def test_changing_the_kind_away_leaves_the_earlier_correction_without_effect(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    unit_dir = unit(tmp_path, PAYING, [payment()])
    correct(tmp_path, settings_for, capsys, PAYING, "--set", "payment_state=paid")

    out = correct(tmp_path, settings_for, capsys, PAYING, "--set", "kind=statement")

    assert "Correction 2" in out
    record = reviewed_event(unit_dir)
    assert (record.kind, record.payment_state) == (EventKind.STATEMENT, "unstated")
    # Withdrawing the kind brings the payment, and its corrected state, back.
    corrections.withdraw(unit_dir, 2)
    record = reviewed_event(unit_dir)
    assert (record.kind, record.payment_state) == (EventKind.PAYMENT, "paid")


def test_the_replaced_value_is_kept_for_the_was_line(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    unit_dir = unit(tmp_path, PAYING, [payment(direction="sender_receives")])
    correct(
        tmp_path, settings_for, capsys, PAYING, "--set", "payment_direction=sender_pays"
    )

    record = reviewed_event(unit_dir)

    assert record.payment_direction == "sender_pays"
    assert record.review == review.REVIEW_AMENDED
    assert review.was_values(record) == {"payment_direction": "sender_receives"}


def test_the_model_already_saying_it_is_refused_as_for_any_field(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    unit_dir = unit(tmp_path, PAYING, [payment(state="paid")])

    out = correct(tmp_path, settings_for, capsys, PAYING, "--set", "payment_state=paid")

    assert "already says that" in out
    assert not corrections.corrections_path(unit_dir).exists()


def test_an_added_record_carries_the_fields_of_its_kind(tmp_path):
    """id: ADR-0008"""
    analysis = store.load(
        unit(tmp_path, PAYING, [event(EventKind.STATEMENT)]), upgrade_in_place=False
    )
    sources = {BODY: QUOTE}

    made = build_correction(
        analysis,
        record="event",
        action="add",
        source_file=BODY,
        quote=QUOTE,
        sources=sources,
        values={
            "kind": "payment",
            "description": "Gebuehr",
            "payment_state": "paid",
            "payment_direction": "sender_receives",
        },
    )
    added = review.apply(analysis, [made]).analysis.events[-1]
    assert (added.kind, added.payment_state, added.payment_direction) == (
        EventKind.PAYMENT,
        "paid",
        "sender_receives",
    )

    with pytest.raises(CorrectionError, match="is a statement"):
        build_correction(
            analysis,
            record="event",
            action="add",
            source_file=BODY,
            quote=QUOTE,
            sources=sources,
            values={"kind": "statement", "description": "x", "payment_state": "paid"},
        )


def test_the_help_names_the_three_fields_and_their_values(capsys):
    """id: ADR-0008"""
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["correct", "--help"])
    flat = " ".join(capsys.readouterr().out.split())
    for name in ("payment_direction", "payment_state", "decision_outcome"):
        assert name in flat
    for value in (
        "sender_receives",
        "sender_pays",
        "due",
        "paid",
        "accepted",
        "refused",
        "unstated",
    ):
        assert value in flat


# ---------------------------------------------------------------------------
# A stored correction the file holds is checked again when applied
# ---------------------------------------------------------------------------


def test_an_off_vocabulary_value_written_by_hand_reads_as_unstated(tmp_path):
    """id: ADR-0008"""
    analysis = store.load(unit(tmp_path, PAYING, [payment()]), upgrade_in_place=False)
    by_hand = Correction(
        record="event",
        source_file=BODY,
        quote=QUOTE,
        action="amend",
        values={"payment_state": "settled"},
    )

    record = review.apply(analysis, [by_hand]).analysis.events[0]

    assert record.payment_state == "unstated"


# ---------------------------------------------------------------------------
# The index files the correction, and a re-run does not erase it
# ---------------------------------------------------------------------------


def test_a_payment_corrected_to_paid_is_closed_by_itself_and_stays_closed_after_a_rerun(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    unit_dir = unit(
        tmp_path, PAYING, [payment(state="due")], participants=headers(BOB, ANNA)
    )
    build(tmp_path)
    assert unanswered(tmp_path) == ["Gebuehr"]
    assert closed_by_itself(tmp_path) == []

    out = correct(
        tmp_path,
        settings_for,
        capsys,
        PAYING,
        "--set",
        "payment_state=paid",
        "--reason",
        "paid on 20.01.",
    )
    assert "Correction 1" in out
    conn = build(tmp_path)

    assert unanswered(tmp_path) == []
    assert closed_by_itself(tmp_path) == [
        ("itself", OUTCOME_FULFILLED, DERIVATION_PAID)
    ]
    row = conn.execute("SELECT payment_state, review FROM all_events").fetchone()
    assert (row["payment_state"], row["review"]) == ("paid", "amended")

    rerun(unit_dir)
    assert store.load(unit_dir, upgrade_in_place=False).events[0].payment_state == "due"
    build(tmp_path)
    assert unanswered(tmp_path) == []
    assert closed_by_itself(tmp_path) == [
        ("itself", OUTCOME_FULFILLED, DERIVATION_PAID)
    ]


def _request_answered_by(root: Path, answer) -> Path:
    unit(
        root,
        PAYING,
        [event(EventKind.REQUEST, description="bitte um Frist")],
        participants=headers(ANNA, BOB),
        message_id="<one@x>",
    )
    return unit(
        root,
        REPLY,
        [answer],
        participants=headers(BOB, ANNA),
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )


def _edge(conn: sqlite3.Connection) -> tuple[str, str]:
    row = conn.execute("SELECT derivation, outcome FROM relations").fetchone()
    return (row["derivation"], row["outcome"])


def test_a_decision_corrected_to_refused_is_a_refusal_and_stays_one_after_a_rerun(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    reply_dir = _request_answered_by(tmp_path, decision("accepted"))
    assert _edge(build(tmp_path)) == (DERIVATION_REPLY, OUTCOME_RESPONDED)

    out = correct(
        tmp_path, settings_for, capsys, REPLY, "--set", "decision_outcome=refused"
    )
    assert "Correction 1" in out

    assert _edge(build(tmp_path)) == (DERIVATION_REPLY, OUTCOME_REFUSED)
    assert len(ask(tmp_path, unanswered=True).refused) == 1
    assert unanswered(tmp_path) == []

    rerun(reply_dir)
    assert _edge(build(tmp_path)) == (DERIVATION_REPLY, OUTCOME_REFUSED)


# ---------------------------------------------------------------------------
# The workshop writes through the same check
# ---------------------------------------------------------------------------


def test_the_workshop_sets_the_fields_and_is_refused_for_the_same_reasons(tmp_path):
    """id: ADR-0008"""
    unit_dir = unit(tmp_path, PAYING, [payment()])
    storage = ArchiveStorage(tmp_path)

    status, body = serve_corrections.correct(
        storage,
        {
            "path": PAYING,
            "record": "event",
            "action": "amend",
            "position": 0,
            "set": {"payment_state": "paid"},
        },
    )
    assert (status, body["state"]) == (200, "applied")
    assert reviewed_event(unit_dir).payment_state == "paid"

    for values, said in (
        ({"payment_state": "settled"}, "due, paid, unstated"),
        ({"decision_outcome": "refused"}, "is a payment"),
    ):
        status, body = serve_corrections.correct(
            storage,
            {
                "path": PAYING,
                "record": "event",
                "action": "amend",
                "position": 0,
                "set": values,
            },
        )
        assert status == 400 and said in body["error"], body
    assert (
        len(
            json.loads(corrections.corrections_path(unit_dir).read_text())[
                "corrections"
            ]
        )
        == 1
    )


# ---------------------------------------------------------------------------
# The workshop's form (corrections.js, run under node)
# ---------------------------------------------------------------------------

STATED_VOCABULARY = {
    "payment_direction": ["sender_receives", "sender_pays", "unstated"],
    "payment_state": ["due", "paid", "unstated"],
    "decision_outcome": ["accepted", "refused", "unstated"],
}
SHOWN_PAYMENT = {
    "ordinal": 0,
    "kind": "payment",
    "date": "2024-01-15",
    "description": "Gebuehr",
    "payment_direction": "sender_receives",
    "payment_state": "due",
    "decision_outcome": "unstated",
}


def test_the_form_offers_the_three_as_selects_with_exactly_the_vocabulary():
    """id: ADR-0008"""
    from tests.test_serve_corrections_ui import _run

    out = _run(
        {
            "full": ["correctionFields", ["event"]],
            "compact": ["correctionFields", ["event", {"compact": True}]],
        }
    )

    offered = {f["name"]: f for f in out["full"] if f["name"] in STATED_VOCABULARY}
    assert list(offered) == list(STATED_VOCABULARY)
    for name, values in STATED_VOCABULARY.items():
        assert offered[name]["type"] == "select"
        assert offered[name]["options"] == values
    # The timeline's compact form carries only its four fields, as before.
    assert not {f["name"] for f in out["compact"]} & set(STATED_VOCABULARY)


def test_the_form_shows_the_current_answer_says_which_kind_each_belongs_to_and_sends_only_a_change():
    """id: ADR-0008"""
    from tests.test_serve_corrections_ui import _parsed, _run

    fields = _run({"f": ["correctionFields", ["event"]]})["f"]
    unchanged = {name: SHOWN_PAYMENT[name] for name in STATED_VOCABULARY}
    out = _run(
        {
            "form": ["correctForm", [SHOWN_PAYMENT, fields]],
            "same": ["changedValues", [fields, SHOWN_PAYMENT, unchanged]],
            "paid": [
                "changedValues",
                [fields, SHOWN_PAYMENT, dict(unchanged, payment_state="paid")],
            ],
            "was": ["wasText", [{"payment_state": "due"}]],
        }
    )

    assert '<option value="due" selected>' in out["form"]
    assert '<option value="sender_receives" selected>' in out["form"]
    text = " ".join(_parsed(out["form"]).text.split())
    assert (
        "Payment direction and state apply to a payment, decision outcome to a decision"
        in text
    )
    assert out["same"] == {}
    assert out["paid"] == {"payment_state": "paid"}
    assert out["was"] == "payment_state due"
