"""A reply that reports doing what was asked is put to `relate` (wave 123).

"die unterzeichnete Vereinbarung haben wir Ihnen heute zugesandt" is, by the
vocabulary, an occurrence reported for the record: `other`. Only a decision, a
commitment or a payment answered a request, so such a reply could never close
one. Decided 21 November: along a reply edge, an `other` or `statement` in the
reply pairs with the request as a candidate - possibly answered, closed by
nothing until `relate` confirms it.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from email_to_disk.index.adjudicate import Verdict, write_verdicts
from email_to_disk.index.build import format_stats
from email_to_disk.index.relations import (
    DERIVATION_HEURISTIC,
    DERIVATION_REPLY,
    count_open,
)
from email_to_disk.analysis.schema import EventKind
from tests.test_index_relations import event, unit
from tests.test_m9c_index_reads_stated_fields import build
from tests.test_relations_phase2 import ANNA, BOB, headers

REQUEST = "2024-01-15_0930_a_1001"
REPLY = "2024-01-16_0930_b_1002"


def _thread(root: Path, obligation, answers, *, reply_from: str = BOB) -> None:
    unit(
        root,
        REQUEST,
        [obligation],
        participants=headers(ANNA, BOB),
        message_id="<one@x>",
    )
    unit(
        root,
        REPLY,
        list(answers),
        participants=headers(reply_from, ANNA),
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )


def _rows(conn) -> list[tuple[str, str, str, str]]:
    return [
        (r["from_kind"], r["to_kind"], r["derivation"], r["outcome"])
        for r in conn.execute(
            "SELECT fe.kind AS from_kind, te.kind AS to_kind, r.derivation AS derivation, "
            "r.outcome AS outcome FROM relations r "
            "JOIN events fe ON fe.id = r.from_event JOIN events te ON te.id = r.to_event "
            "ORDER BY r.id"
        )
    ]


def test_a_reported_occurrence_in_a_reply_is_a_candidate_for_the_request(tmp_path):
    """id: ADR-0008"""
    for kind in (EventKind.OTHER, EventKind.STATEMENT):
        root = tmp_path / kind.value
        _thread(
            root,
            event(EventKind.REQUEST, description="bitte senden"),
            [event(kind, date="2024-01-16", description="zugesandt")],
        )

        stats, conn = build(root)

        assert _rows(conn) == [("request", kind.value, DERIVATION_HEURISTIC, "")], kind
        floor = count_open(conn)
        assert (floor.by_reply, floor.unanswered, floor.possibly_answered) == (
            0,
            1,
            1,
        ), kind
        assert stats.relations.reported_in_reply == 1
        assert "reported in a reply" in format_stats(stats, "index")


def test_an_answer_by_kind_still_closes_and_takes_precedence(tmp_path):
    """id: ADR-0008"""
    _thread(
        tmp_path,
        event(EventKind.REQUEST),
        [
            event(EventKind.OTHER, date="2024-01-16"),
            event(EventKind.COMMITMENT, date="2024-01-16"),
        ],
    )

    stats, conn = build(tmp_path)

    assert _rows(conn) == [("request", "commitment", DERIVATION_REPLY, "responded")]
    assert stats.relations.reported_in_reply == 0


def test_only_a_request_takes_a_reported_answer(tmp_path):
    """Decided for requests; a deadline or a commitment is not widened.

    id: ADR-0008
    """
    for kind in (EventKind.DEADLINE, EventKind.COMMITMENT):
        root = tmp_path / kind.value
        _thread(root, event(kind), [event(EventKind.OTHER, date="2024-01-16")])
        _, conn = build(root)
        assert _rows(conn) == [], kind


def test_the_tier_one_checks_still_apply(tmp_path):
    # Dated before the request was stated: not its answer.
    """id: ADR-0008"""
    early = tmp_path / "early"
    _thread(
        early, event(EventKind.REQUEST), [event(EventKind.OTHER, date="2024-01-02")]
    )
    assert _rows(build(early)[1]) == []

    # Said by the requester: a follow-up, not an answer.
    own = tmp_path / "own"
    _thread(
        own,
        event(EventKind.REQUEST),
        [event(EventKind.OTHER, date="2024-01-16")],
        reply_from=ANNA,
    )
    stats, conn = build(own)
    assert _rows(conn) == [] and stats.relations.same_speaker == 1


def test_one_candidate_per_request_the_nearest_first(tmp_path):
    """id: ADR-0008"""
    _thread(
        tmp_path,
        event(EventKind.REQUEST),
        [
            event(EventKind.OTHER, date="2024-01-17", description="later"),
            event(EventKind.STATEMENT, date="2024-01-16", description="first"),
        ],
    )

    _, conn = build(tmp_path)

    rows = conn.execute(
        "SELECT te.description FROM relations r JOIN events te ON te.id = r.to_event"
    ).fetchall()
    assert [r[0] for r in rows] == ["first"]


def test_a_confirmed_verdict_closes_it(tmp_path):
    """id: ADR-0008"""
    _thread(
        tmp_path, event(EventKind.REQUEST), [event(EventKind.OTHER, date="2024-01-16")]
    )
    key = (f"{REQUEST}#0", f"{REPLY}#0")
    write_verdicts(
        tmp_path,
        {
            key: replace(
                Verdict(*key, True, "sent as asked", "m", "2024-01-17T00:00:00"),
                outcome="fulfilled",
            )
        },
    )

    _, conn = build(tmp_path)

    assert _rows(conn) == [("request", "other", "model", "fulfilled")]
    assert count_open(conn).unanswered == 0
