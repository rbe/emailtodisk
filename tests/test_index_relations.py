"""Typed edges between events - which record answered which record.

Feature 17's second stack, at its cheap end. The tests that matter are the
refusals: a `statement` answers nothing, an obligation the model could not date
gets no window invented for it, and a candidate edge is stored as a candidate.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.index.build import build_index
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.relations import (
    DERIVATION_HEURISTIC,
    DERIVATION_REPLY,
    HEURISTIC_WINDOW_DAYS,
    count_open,
)
from email_to_disk.index.schema import index_path
from email_to_disk.archive.storage import ArchiveStorage

BODY = "message_body.txt"
ANNA = Participant("Anna Beispiel", "anna@example.test", "sender")
BOB = Participant("Bob Muster", "bob@example.test", "recipient")


def event(kind, date="2024-01-15", description="a record") -> Event:
    return Event(
        date=date,
        precision="day" if date else "unknown",
        kind=kind,
        subtype="",
        description=description,
        actors=(),
        source=SourceRef(file=BODY, quote="the quoted span"),
        confidence=0.9,
    )


def unit(
    base: Path,
    name: str,
    events,
    *,
    participants=(ANNA, BOB),
    message_id="",
    in_reply_to=(),
    date="2024-01-15T09:30:00",
    action_items=(),
) -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    (d / BODY).write_text("the quoted span", encoding="utf-8")
    (d / "unit_metadata.json").write_text(
        json.dumps(
            {
                "kind": "mail",
                "subject": "a subject",
                "date": date,
                "message_id": message_id,
                "in_reply_to": list(in_reply_to),
            }
        ),
        encoding="utf-8",
    )
    store.save(
        d,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=name[-4:],
            sent_at=date,
            subject="a subject",
            language="German",
            participants=tuple(participants),
            gist="a gist",
            events=tuple(events),
            action_items=tuple(action_items),
            model="gemma4:12b",
            generated_at="2024-06-01T00:00:00+00:00",
            folder=name,
        ),
    )
    return d


def indexed(root: Path) -> sqlite3.Connection:
    build_index(ArchiveStorage(root))
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return conn


def relations(conn) -> list[tuple[str, str, str]]:
    return [
        (r["kind_from"], r["type"], r["derivation"])
        for r in conn.execute(
            """
            SELECT e.kind AS kind_from, r.type AS type, r.derivation AS derivation
            FROM relations r JOIN events e ON e.id = r.from_event
            ORDER BY r.id
            """
        )
    ]


# ---------------------------------------------------------------------------
# Tier 1: the reply graph
# ---------------------------------------------------------------------------


def test_a_request_answered_in_a_reply_is_a_deterministic_edge(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST)],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.DECISION, date="2024-01-16")],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    assert relations(indexed(tmp_path)) == [("request", "response", DERIVATION_REPLY)]


def test_a_statement_answers_nothing(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST)],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.STATEMENT, date="2024-01-16")],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    # `statement` is what the model reaches for when it is unsure. Admitting it
    # as an answer would let noise close obligations. Since wave 123 it is put
    # to `relate` as a candidate along a reply edge (decided 21 November) -
    # still closing nothing until `relate` confirms it.
    assert relations(indexed(tmp_path)) == [
        ("request", "response", DERIVATION_HEURISTIC)
    ]
    conn = sqlite3.connect(index_path(tmp_path))
    try:
        assert count_open(conn).unanswered == 1
    finally:
        conn.close()


def test_one_obligation_gets_one_edge_not_a_thread_full(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST)],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [
            event(EventKind.DECISION, date="2024-01-16"),
            event(EventKind.PAYMENT, date="2024-01-17"),
        ],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    # The first record that could answer it is the answer; the rest are
    # follow-ups, and a hundred edges is not a stronger answer than one.
    assert len(relations(indexed(tmp_path))) == 1


# ---------------------------------------------------------------------------
# L5: ActionItem is a summary projection, not a graph node
# ---------------------------------------------------------------------------


def _task(description="send the papers") -> ActionItem:
    return ActionItem(
        description=description,
        owner="Bob Muster",
        due="2024-02-01",
        source=SourceRef(file=BODY, quote="the quoted span"),
    )


def test_a_dual_written_request_is_one_obligation(tmp_path):
    """The prompt writes an explicit command as both a request and a task.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST, description="bitte um Frist")],
        action_items=[_task()],
    )

    conn = indexed(tmp_path)
    assert conn.execute("SELECT count(*) FROM action_items").fetchone()[0] == 1
    assert (
        conn.execute("SELECT count(*) FROM events WHERE kind = 'request'").fetchone()[0]
        == 1
    )

    qconn = open_index(tmp_path)
    try:
        result = search(qconn, QuerySpec(unanswered=True))
    finally:
        qconn.close()
    assert [e.description for u in result.units for e in u.events] == ["bitte um Frist"]


def test_an_action_item_alone_is_not_an_obligation(tmp_path):
    """The graph stays Event-only. A task without a request event is not unanswered.

    id: ADR-0008
    """
    unit(tmp_path, "2024-01-15_0930_a_1001", [], action_items=[_task()])

    conn = indexed(tmp_path)
    assert conn.execute("SELECT count(*) FROM action_items").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 0

    qconn = open_index(tmp_path)
    try:
        result = search(qconn, QuerySpec(unanswered=True))
    finally:
        qconn.close()
    assert [e for u in result.units for e in u.events] == []


# ---------------------------------------------------------------------------
# Tier 2: candidates, and what it refuses
# ---------------------------------------------------------------------------


def test_a_shared_person_and_a_close_date_make_a_candidate_not_a_fact(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )

    found = relations(indexed(tmp_path))

    assert found == [("commitment", "fulfilment", DERIVATION_HEURISTIC)]


def test_a_candidate_outside_the_window_is_not_made(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
    )
    unit(
        tmp_path,
        "2025-01-15_0930_b_1002",
        [event(EventKind.PAYMENT, date="2025-01-15")],
        date="2025-01-15T09:30:00",
    )

    assert relations(indexed(tmp_path)) == []
    assert HEURISTIC_WINDOW_DAYS < 366


def test_an_obligation_whose_unit_has_no_date_gets_no_window_invented(tmp_path):
    """Review RQ4: the window opens when the obligation was stated - its unit's
    date. A unit with no date states no moment, and the event date is no
    substitute: for a deadline it is the due date, the confusion RQ4 removed.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
        date="",
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )

    assert relations(indexed(tmp_path)) == []


def test_an_undated_obligation_in_a_dated_unit_still_gets_its_window(tmp_path):
    """The model not dating the record does not move when it was said.

    id: ADR-0008
    """
    unit(tmp_path, "2024-01-15_0930_a_1001", [event(EventKind.COMMITMENT, date=None)])
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )

    assert relations(indexed(tmp_path)) == [
        ("commitment", "fulfilment", DERIVATION_HEURISTIC)
    ]


def test_no_shared_person_means_no_candidate(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
        participants=(ANNA,),
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        participants=(Participant("Zoe", "zoe@example.test", "sender"),),
        date="2024-02-01T09:30:00",
    )

    assert relations(indexed(tmp_path)) == []


def test_the_cheap_tier_wins_and_the_expensive_one_only_sees_the_rest(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST)],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.DECISION, date="2024-01-16")],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )
    unit(
        tmp_path,
        "2024-01-20_0930_c_1003",
        [event(EventKind.PAYMENT, date="2024-01-20")],
        date="2024-01-20T09:30:00",
    )

    found = relations(indexed(tmp_path))

    # Answered by a reply edge, so the heuristic tier never considers it - which
    # is what keeps the pairwise problem tractable.
    assert found == [("request", "response", DERIVATION_REPLY)]


# ---------------------------------------------------------------------------
# Asking about it
# ---------------------------------------------------------------------------


def test_unanswered_lists_the_obligation_and_states_its_denominator(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST, description="bitte um Frist")],
    )
    no_analysis = tmp_path / "2024-01-16_0930_b_1002"
    no_analysis.mkdir()
    (no_analysis / BODY).write_text("nothing analysed here", encoding="utf-8")

    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    try:
        result = search(conn, QuerySpec(unanswered=True))
    finally:
        conn.close()
    printed = render_text(result, QuerySpec(unanswered=True))

    assert [e.description for u in result.units for e in u.events] == ["bitte um Frist"]
    # A gap in the archive is not silence.
    assert any("carry no analysis" in note for note in result.notes)
    assert "carry no analysis" in printed


def test_an_answered_obligation_drops_out_of_unanswered(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST)],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.DECISION, date="2024-01-16")],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    try:
        result = search(conn, QuerySpec(unanswered=True))
    finally:
        conn.close()

    assert result.matched_units == 0


def test_a_candidate_closing_an_obligation_is_declared_as_a_guess(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )

    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    try:
        result = search(conn, QuerySpec(unanswered=True))
    finally:
        conn.close()

    assert any("They are guesses" in note for note in result.notes)
    # And it names the way to stop them being guesses.
    assert any("`relate` asks the model" in note for note in result.notes)


# ---------------------------------------------------------------------------
# Tightened by measurement
# ---------------------------------------------------------------------------


def test_a_reply_may_still_answer_with_an_appointment(tmp_path):
    """Tier 1 may pair more loosely than tier 2, because it has more behind it.

    A reply edge is a header fact; against that, "the reply scheduled a meeting"
    is a reasonable answer to "can we talk?". The measurement that cut
    `appointment` was taken entirely on tier-2 candidates, and applying it to
    tier 1 as well threw away 33 deterministic edges on evidence that never
    looked at them.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST)],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.APPOINTMENT, date="2024-01-16")],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    assert relations(indexed(tmp_path)) == [("request", "response", DERIVATION_REPLY)]


def test_an_appointment_answers_nothing_on_a_guess(tmp_path):
    """A judgement, labelled as one: a scheduled meeting is a thing that was
    *arranged*, not a thing that discharged an obligation.

    It was briefly believed to be measured - tier 3 rejected all 133 of these it
    was asked about - until the adjudicator was calibrated against the
    deterministic tier and rejected 20 of 20 pairs backed by a header fact. The
    evidence was withdrawn; the argument stands on its own and is cheap to
    reverse.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.APPOINTMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )

    assert relations(indexed(tmp_path)) == []


def test_tier_two_does_not_guess_inside_a_chat(tmp_path):
    """ "A shared person" is true of every pair in a conversation, so the
    predicate carries no information and this tier has nothing to go on.

    id: ADR-0008
    """
    for name, kind, date in (
        ("2018-11-21_1614_chat_c111", EventKind.COMMITMENT, "2018-11-21"),
        ("2018-11-28_1614_chat_c222", EventKind.PAYMENT, "2018-11-28"),
    ):
        d = tmp_path / name
        d.mkdir(parents=True, exist_ok=True)
        (d / BODY).write_text("the quoted span", encoding="utf-8")
        (d / "unit_metadata.json").write_text(
            json.dumps(
                {
                    "kind": "chat",
                    "conversation": "N",
                    "subject": "N",
                    "date": f"{date}T16:14:00",
                }
            ),
            encoding="utf-8",
        )
        store.save(
            d,
            EmailAnalysis(
                schema_version=SCHEMA_VERSION,
                message_uid=name[-4:],
                sent_at=f"{date}T16:14:00",
                subject="N",
                language="German",
                participants=(ANNA, BOB),
                gist="a gist",
                events=(event(kind, date=date),),
                action_items=(),
                model="m",
                generated_at="2024-06-01T00:00:00+00:00",
                folder=name,
            ),
        )

    assert relations(indexed(tmp_path)) == []


def test_mail_still_gets_its_candidates(tmp_path):
    """The chat rule must not switch the tier off everywhere.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )

    assert relations(indexed(tmp_path)) == [
        ("commitment", "fulfilment", DERIVATION_HEURISTIC)
    ]


def test_an_answer_may_not_predate_the_obligation(tmp_path):
    """ "A reply-descendant unit is genuinely later" is true of the *message* and
    says nothing about the *events* inside it.

    A reply that mentions a meeting from 2020 was being paired as the answer to
    a request from 2024. On the owner's archive 8 of 17 datable tier-1 edges
    pointed backwards, one by 1,336 days - and each was then handed to the
    adjudicator as though it were ground truth, which is how a working
    adjudicator came to look broken.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST, date="2024-01-15")],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [
            event(EventKind.DECISION, date="2020-03-02"),
            event(EventKind.DECISION, date="2024-01-20"),
        ],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )
    # Compared against when the obligation was *stated* (its unit's date), not
    # when its event falls due - see the deadline case below.

    conn = indexed(tmp_path)
    row = conn.execute(
        """
        SELECT te.date AS answer_date FROM relations r
        JOIN events te ON te.id = r.to_event WHERE r.derivation = 'reply-edge'
        """
    ).fetchone()

    assert row["answer_date"] == "2024-01-20"


def test_an_undated_event_falls_back_to_the_graph(tmp_path):
    """Refusing the pair because the model could not date one of its events
    would discard a real edge over a missing field.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST, date=None)],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.DECISION, date="2024-01-16")],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    assert relations(indexed(tmp_path)) == [("request", "response", DERIVATION_REPLY)]


def test_a_deadline_is_answered_by_something_that_happens_before_it(tmp_path):
    """The case the first version of the date check rejected.

    A `deadline`'s event date is when it falls *due*, in the future, so the
    action that satisfies it happens **before** it - which is what a deadline
    is. Comparing event dates threw that pair away; comparing against the day
    the obligation was written keeps it. Found by `answered_request`, the
    fixture built to have a known correct verdict; nothing on the real archive
    could have shown it, because there a rejection is indistinguishable from a
    pair that genuinely is not an answer.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-03-11_0900_a_1001",
        [event(EventKind.DEADLINE, date="2024-03-20")],
        message_id="<one@x>",
        date="2024-03-11T09:00:00",
    )
    unit(
        tmp_path,
        "2024-03-14_1130_b_1002",
        [event(EventKind.COMMITMENT, date="2024-03-14")],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-03-14T11:30:00",
    )

    assert relations(indexed(tmp_path)) == [
        ("deadline", "action-after", DERIVATION_REPLY)
    ]


# ---------------------------------------------------------------------------
# Bug 107: a date its own quote contradicts is undated here too
# ---------------------------------------------------------------------------


def _checked(kind, date, check):
    return replace(event(kind, date=date), date_check=check)


@pytest.mark.parametrize(
    ("check", "expected"),
    [
        ("contradicted", [("commitment", "fulfilment", DERIVATION_HEURISTIC)]),
        ("confirmed", [("commitment", "fulfilment", DERIVATION_HEURISTIC)]),
    ],
)
def test_the_obligation_date_does_not_open_the_tier_two_window(
    tmp_path, check, expected
):
    """Review RQ4: the window opens at the unit date, so the obligation's own
    date - contradicted or not - no longer decides it (wave 113 read the filed
    event date here; the unit date replaced it).

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [_checked(EventKind.COMMITMENT, "2024-01-15", check)],
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )

    assert relations(indexed(tmp_path)) == expected


@pytest.mark.parametrize(
    ("check", "expected"),
    [
        ("contradicted", []),
        ("", [("commitment", "fulfilment", DERIVATION_HEURISTIC)]),
    ],
)
def test_a_contradicted_answer_date_is_not_inside_a_tier_two_window(
    tmp_path, check, expected
):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [_checked(EventKind.PAYMENT, "2024-02-01", check)],
        date="2024-02-01T09:30:00",
    )

    assert relations(indexed(tmp_path)) == expected


@pytest.mark.parametrize(
    ("check", "expected"),
    [
        # Undated: the reply graph decides, as for any undated answer.
        ("contradicted", [("request", "response", DERIVATION_REPLY)]),
        # Readable and uncontradicted: still refused for predating the request.
        ("confirmed", []),
    ],
)
def test_tier_one_checks_only_a_date_its_quote_does_not_contradict(
    tmp_path, check, expected
):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST, date="2024-01-15")],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [_checked(EventKind.DECISION, "2020-03-02", check)],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    assert relations(indexed(tmp_path)) == expected
