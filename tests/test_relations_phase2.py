"""Review Phase 2 for relations: who answered, which window, how it closed.

Module 5 of the old decision list → Next: bugs 114 (a speaker answers their own
obligation), 115 (the owner is the shared person of every mail), 118 (tier 2's
window opened at a due date) and 132 (`index` and `query --unanswered` counted
obligations differently), and the outcome of an answer (`responded | fulfilled
| refused`), decided 9 and 16 November.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

from email_to_disk.analysis.schema import EventKind, Participant
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.adjudicate import (
    ADJUDICATION_SCHEMA,
    RELATIONS_FILENAME,
    Verdict,
    adjudicate,
    build_prompt,
    candidates,
    read_verdicts,
    shown_date,
    write_verdicts,
)
from email_to_disk.index.build import build_index, format_stats
from email_to_disk.index.relations import (
    CLOSING_DERIVATIONS,
    DERIVATION_HEURISTIC,
    DERIVATION_MODEL,
    DERIVATION_REJECTED,
    DERIVATION_REPLY,
    OUTCOME_FULFILLED,
    OUTCOME_REFUSED,
    OUTCOME_RESPONDED,
    OUTCOMES,
    count_open,
    relation_outcome,
)
from email_to_disk.index.schema import index_path

from tests.test_index_relations import event, unit


def headers(sender: str, *recipients: str) -> tuple[Participant, ...]:
    """Header participants, so each record's speaker resolves (feature 40)."""

    def person(address: str, role: str) -> Participant:
        name = address.split("@")[0].title()
        return Participant(name, address, role, provenance="headers")

    return (person(sender, "sender"), *(person(r, "recipient") for r in recipients))


ANNA = "anna@example.test"
BOB = "bob@example.test"
ZOE = "zoe@example.test"


def build(root: Path, **kwargs):
    stats = build_index(ArchiveStorage(root), **kwargs)
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return stats, conn


def edges(conn) -> list[tuple[str, str, str]]:
    return [
        (r["kind"], r["derivation"], r["outcome"])
        for r in conn.execute(
            "SELECT e.kind AS kind, r.derivation AS derivation, r.outcome AS outcome "
            "FROM relations r JOIN events e ON e.id = r.from_event ORDER BY r.id"
        )
    ]


# ---------------------------------------------------------------------------
# Bug 114 (RQ2): the speaker of an obligation does not answer it
# ---------------------------------------------------------------------------


def test_a_requesters_own_follow_up_in_a_reply_does_not_answer_the_request(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST)],
        participants=headers(ANNA, BOB),
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.DECISION, date="2024-01-16")],
        participants=headers(ANNA, BOB),
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    stats, conn = build(tmp_path)

    assert edges(conn) == []
    # Refused once by each tier: tier 1 left it open, so tier 2 looked too.
    assert stats.relations.same_speaker == 2


def test_the_other_partys_later_reply_still_answers_past_the_follow_up(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST)],
        participants=headers(ANNA, BOB),
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.DECISION, date="2024-01-16")],
        participants=headers(ANNA, BOB),
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )
    unit(
        tmp_path,
        "2024-01-17_0930_c_1003",
        [event(EventKind.DECISION, date="2024-01-17")],
        participants=headers(BOB, ANNA),
        message_id="<three@x>",
        in_reply_to=["<two@x>"],
        date="2024-01-17T09:30:00",
    )

    _, conn = build(tmp_path)

    assert edges(conn) == [("request", DERIVATION_REPLY, OUTCOME_RESPONDED)]
    answer = conn.execute(
        "SELECT te.date FROM relations r JOIN events te ON te.id = r.to_event"
    ).fetchone()[0]
    assert answer == "2024-01-17"


def test_a_speaker_does_not_make_a_tier_two_candidate_for_their_own_obligation(
    tmp_path,
):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
        participants=headers(ANNA, BOB),
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        participants=headers(ANNA, BOB),
        date="2024-02-01T09:30:00",
    )

    stats, conn = build(tmp_path)

    assert edges(conn) == []
    assert stats.relations.same_speaker == 1


def test_an_unknown_speaker_on_either_side_lets_the_pair_through(tmp_path):
    """Only two records resolved to one person are blocked; unknown is not "same".

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
        participants=headers(ANNA, BOB),
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )  # participants without provenance: no speaker

    stats, conn = build(tmp_path)

    assert edges(conn) == [("commitment", DERIVATION_HEURISTIC, "")]
    assert stats.relations.same_speaker == 0


# ---------------------------------------------------------------------------
# Bug 115 (RQ3): the owner is not a shared person
# ---------------------------------------------------------------------------


def _owner_corpus(root: Path) -> None:
    """Anna writes to Bob; weeks later Zoe writes to Anna. Only Anna is shared."""
    unit(
        root,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, date="2024-01-15")],
        participants=headers(ANNA, BOB),
    )
    unit(
        root,
        "2024-02-03_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-02-03")],
        participants=headers(ZOE, ANNA),
        date="2024-02-03T09:30:00",
    )


def test_a_mail_that_shares_only_the_owner_is_no_candidate(tmp_path):
    """id: ADR-0008"""
    _owner_corpus(tmp_path)

    stats, conn = build(tmp_path, owner_addresses=("Anna@Example.test",))

    assert edges(conn) == []
    assert (stats.relations.owner_addresses, stats.relations.owner_people) == (1, 1)


def test_with_no_owner_known_no_one_is_dropped_and_the_summary_says_so(tmp_path):
    """id: ADR-0008"""
    _owner_corpus(tmp_path)

    stats, conn = build(tmp_path)

    assert edges(conn) == [("commitment", DERIVATION_HEURISTIC, "")]
    printed = format_stats(stats, "index")
    assert (
        'owner: no address known, so tier 2 drops no one from "shared person"'
        in printed
    )


def test_an_owner_address_not_in_the_archive_is_said_to_drop_no_one(tmp_path):
    """id: ADR-0008"""
    _owner_corpus(tmp_path)

    stats, conn = build(tmp_path, owner_addresses=("me@elsewhere.example",))

    assert edges(conn) == [("commitment", DERIVATION_HEURISTIC, "")]
    assert "none of them in this archive" in format_stats(stats, "index")


def test_run_index_reads_the_owner_from_the_settings(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    from email_to_disk.index.build import run_index

    _owner_corpus(tmp_path)
    settings = settings_for(tmp_path, owner_addresses=(ANNA,))

    run_index(settings)

    conn = sqlite3.connect(index_path(tmp_path))
    assert conn.execute("SELECT count(*) FROM relations").fetchone()[0] == 0
    assert "owner: 1 person(s) from 1 address(es)" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Bug 118 (RQ4): tier 2's window opens when the obligation was stated
# ---------------------------------------------------------------------------


def test_a_deadline_met_before_it_falls_due_gets_a_candidate(tmp_path):
    """Stated on the 11th, due on the 20th, paid on the 14th in another thread.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-03-11_0900_a_1001",
        [event(EventKind.DEADLINE, date="2024-03-20")],
        date="2024-03-11T09:00:00",
    )
    unit(
        tmp_path,
        "2024-03-14_1130_b_1002",
        [event(EventKind.PAYMENT, date="2024-03-14")],
        date="2024-03-14T11:30:00",
    )

    _, conn = build(tmp_path)

    assert edges(conn) == [("deadline", DERIVATION_HEURISTIC, "")]
    detail = conn.execute("SELECT detail FROM relations").fetchone()[0]
    assert detail == "shared person, 3d after it was stated"


def test_an_answer_ninety_days_past_the_statement_is_outside_even_if_near_the_due_date(
    tmp_path,
):
    """Stated on 2 January, due 1 June, paid 15 July: 195 days after it was said.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-02_0900_a_1001",
        [event(EventKind.DEADLINE, date="2024-06-01")],
        date="2024-01-02T09:00:00",
    )
    unit(
        tmp_path,
        "2024-07-15_0900_b_1002",
        [event(EventKind.PAYMENT, date="2024-07-15")],
        date="2024-07-15T09:00:00",
    )

    _, conn = build(tmp_path)

    assert edges(conn) == []


# ---------------------------------------------------------------------------
# The outcome of an answer
# ---------------------------------------------------------------------------


def test_relation_outcome_reads_the_verdict_then_the_kind():
    """id: ADR-0008"""
    assert CLOSING_DERIVATIONS == (DERIVATION_REPLY, DERIVATION_MODEL)
    assert OUTCOMES == (OUTCOME_RESPONDED, OUTCOME_FULFILLED, OUTCOME_REFUSED)
    model = DERIVATION_MODEL
    assert (
        relation_outcome(
            derivation=model, answer_kind="decision", verdict_outcome="refused"
        )
        == "refused"
    )
    assert (
        relation_outcome(derivation=model, answer_kind="payment", verdict_outcome="")
        == "fulfilled"
    )
    assert (
        relation_outcome(derivation=DERIVATION_REPLY, answer_kind="decision")
        == "responded"
    )
    assert (
        relation_outcome(derivation=DERIVATION_REPLY, answer_kind="payment")
        == "fulfilled"
    )
    assert (
        relation_outcome(derivation=DERIVATION_HEURISTIC, answer_kind="payment") == ""
    )
    assert relation_outcome(derivation=DERIVATION_REJECTED, answer_kind="payment") == ""


def test_a_reply_edge_says_how_it_closed(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT)],
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.PAYMENT, date="2024-01-16")],
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    _, conn = build(tmp_path)

    rows = edges(conn)
    assert ("commitment", DERIVATION_REPLY, OUTCOME_FULFILLED) in rows


class FakeLLM:
    def __init__(self, answer):
        self.answer = answer
        self.prompts: list[str] = []
        self.schemas: list[dict] = []

    def generate_structured(self, prompt, system_prompt="", schema=None):
        self.prompts.append(prompt)
        self.schemas.append(schema)
        return self.answer


def _candidate(root: Path) -> None:
    unit(
        root,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST, date="2024-01-15", description="bitte zahlen")],
    )
    unit(
        root,
        "2024-02-01_0930_b_1002",
        [event(EventKind.DECISION, date="2024-02-01", description="wir lehnen ab")],
        date="2024-02-01T09:30:00",
    )
    build_index(ArchiveStorage(root))


def _ask(root: Path, answer: dict) -> FakeLLM:
    llm = FakeLLM(answer)
    conn = sqlite3.connect(index_path(root))
    try:
        adjudicate(conn, llm, root, model="test")
    finally:
        conn.close()
    return llm


def test_a_refusal_closes_the_obligation_and_is_labelled_refused(tmp_path):
    """id: ADR-0008"""
    _candidate(tmp_path)
    llm = _ask(tmp_path, {"answers": True, "outcome": "refused", "reason": "abgelehnt"})

    assert llm.schemas[0]["properties"]["outcome"]["enum"] == [*OUTCOMES, "none"]
    assert "outcome" in ADJUDICATION_SCHEMA["required"]
    assert next(iter(read_verdicts(tmp_path).values())).outcome == OUTCOME_REFUSED

    stats, conn = build(tmp_path)
    assert edges(conn) == [("request", DERIVATION_MODEL, OUTCOME_REFUSED)]
    assert stats.relations.floor.by_model == 1


def test_a_no_stores_no_outcome_and_a_bad_one_falls_back_to_the_kind(tmp_path):
    """id: ADR-0008"""
    _candidate(tmp_path)
    _ask(tmp_path, {"answers": False, "outcome": "refused", "reason": "nein"})
    assert next(iter(read_verdicts(tmp_path).values())).outcome == ""
    _, conn = build(tmp_path)
    assert edges(conn) == [("request", DERIVATION_REJECTED, "")]

    (tmp_path / RELATIONS_FILENAME).unlink()
    build_index(ArchiveStorage(tmp_path))  # the candidate is undecided again
    _ask(tmp_path, {"answers": True, "outcome": "maybe", "reason": "ja"})
    assert next(iter(read_verdicts(tmp_path).values())).outcome == ""
    _, conn = build(tmp_path)
    assert edges(conn) == [("request", DERIVATION_MODEL, OUTCOME_RESPONDED)]


def test_a_verdict_from_before_the_outcome_field_still_reads_and_applies(tmp_path):
    """An old relations.json is not re-asked: no outcome reads as "", and the
    answer's kind decides.

    id: ADR-0008
    """
    _candidate(tmp_path)
    (tmp_path / RELATIONS_FILENAME).write_text(
        json.dumps(
            {
                "file_version": 1,
                "relations": [
                    {
                        "from": "2024-01-15_0930_a_1001#0",
                        "to": "2024-02-01_0930_b_1002#0",
                        "answers": True,
                        "reason": "ja",
                        "model": "old",
                        "decided_at": "2024-06-01T00:00:00+00:00",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    assert next(iter(read_verdicts(tmp_path).values())).outcome == ""
    _, conn = build(tmp_path)
    assert edges(conn) == [("request", DERIVATION_MODEL, OUTCOME_RESPONDED)]


def test_the_outcome_round_trips_through_the_file(tmp_path):
    """id: ADR-0008"""
    verdict = Verdict(
        from_key="u#0",
        to_key="v#0",
        answers=True,
        reason="r",
        model="m",
        decided_at="t",
        outcome=OUTCOME_FULFILLED,
    )
    write_verdicts(tmp_path, {("u#0", "v#0"): verdict})

    assert read_verdicts(tmp_path)[("u#0", "v#0")] == verdict


def test_the_prompt_says_a_refusal_answers():
    """id: ADR-0008"""
    from email_to_disk.analysis.prompts import load_template

    template, _ = load_template("relation_adjudication", None)
    assert "A\nrefusal answers" in template or "A refusal answers" in template.replace(
        "\n", " "
    )
    assert "Say false when you are unsure" in template
    assert '"none"' in template


# ---------------------------------------------------------------------------
# `relate` is shown the filed date (module 5 of the old decision list)
# ---------------------------------------------------------------------------


def test_shown_date_marks_a_date_that_does_not_file():
    """id: ADR-0008"""
    assert shown_date("2024-01-15", "2024-01-15", "confirmed") == "2024-01-15"
    assert shown_date(None, None) == "undated"
    assert "its own quote contradicts" in shown_date("2024-12-07", None, "contradicted")
    assert "as written" in shown_date("Anfang März", None, "")


def test_relate_is_shown_a_contradicted_obligation_date_marked(tmp_path):
    """The window opens at the unit date, so such an obligation now reaches `relate`.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [
            replace(
                event(EventKind.REQUEST, date="2024-12-07"), date_check="contradicted"
            )
        ],
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.DECISION, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    conn.row_factory = sqlite3.Row
    try:
        prompt = build_prompt(candidates(conn)[0])
    finally:
        conn.close()

    assert (
        "dated 2024-12-07, which its own quote contradicts, so treat it as undated"
        in prompt
    )
    assert "17 days after the first was written" in prompt


def test_a_contradicted_answer_date_gives_no_gap():
    """id: ADR-0008"""
    row = {
        "from_kind": "request",
        "from_date": "2024-01-15",
        "from_date_filed": "2024-01-15",
        "from_date_check": "",
        "from_description": "d1",
        "from_quote": "q1",
        "from_unit_date": "2024-01-15T09:30:00",
        "to_kind": "decision",
        "to_date": "2024-02-02",
        "to_date_filed": None,
        "to_date_check": "contradicted",
        "to_description": "d2",
        "to_quote": "q2",
    }

    prompt = build_prompt(row)

    assert "dated 2024-02-02, which its own quote contradicts" in prompt
    assert "an unknown number of days after the first was written" in prompt


def test_candidates_carry_the_filed_dates(tmp_path):
    """id: ADR-0008"""
    _candidate(tmp_path)
    conn = sqlite3.connect(index_path(tmp_path))
    try:
        row = candidates(conn)[0]
    finally:
        conn.close()

    assert row["from_date_filed"] == "2024-01-15"
    assert row["to_date_filed"] == "2024-02-01"
    assert "17 days after the first was written" in build_prompt(row)


# ---------------------------------------------------------------------------
# Bug 132 and RQ3's decision: what the summary counts as answered
# ---------------------------------------------------------------------------


def test_a_candidate_no_longer_closes_an_obligation(tmp_path):
    """Decided: unadjudicated candidates stop closing obligations.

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
        [event(EventKind.STATEMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )
    unit(
        tmp_path,
        "2024-02-02_0930_c_1003",
        [event(EventKind.PAYMENT, date="2024-02-02")],
        date="2024-02-02T09:30:00",
    )

    stats, conn = build(tmp_path)
    rel = stats.relations

    # The commitment has a candidate; the payment (an obligation too) has none.
    assert edges(conn) == [("commitment", DERIVATION_HEURISTIC, "")]
    assert (rel.obligations, rel.answered, rel.possibly_answered) == (2, 0, 1)
    assert (rel.floor.unanswered, rel.floor.possibly_answered) == (2, 1)


def test_the_summary_counts_at_the_verified_floor_and_shows_every_grade(tmp_path):
    """Bug 132: `index` counted every grade, `query --unanswered` verified only.

    id: ADR-0008
    """
    unverified = replace(
        event(EventKind.REQUEST, description="unbestaetigt"),
        verified=False,
        verification_reason="not-found",
        overlap=0.1,
    )
    unit(tmp_path, "2024-01-15_0930_a_1001", [event(EventKind.REQUEST), unverified])

    stats, _ = build(tmp_path)
    printed = format_stats(stats, "index")

    assert stats.relations.obligations == 2
    assert (stats.relations.floor.verified, stats.relations.floor.unanswered) == (1, 1)
    words = " ".join(printed.split())
    assert "obligations 2 (every grade)" in words
    assert (
        "verified 1 (query --unanswered's floor; 1 below it, --grade lowers it)"
        in words
    )
    assert "unanswered 1 (what query --unanswered lists)" in words


def test_only_a_note_that_states_its_outcome_closes_an_obligation(tmp_path):
    """Decided 16 November. `index` writes `Annotation.outcome` into the column.

    id: ADR-0008
    """
    from email_to_disk.archive import annotations

    first = unit(tmp_path, "2024-01-15_0930_a_1001", [event(EventKind.REQUEST)])
    second = unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [event(EventKind.REQUEST, date="2024-01-16")],
        date="2024-01-16T09:30:00",
    )
    annotations.add(
        first,
        source_file="message_body.txt",
        quote="the quoted span",
        note="am Telefon besprochen",
    )
    annotations.add(
        second,
        source_file="message_body.txt",
        quote="the quoted span",
        note="bar bezahlt",
        outcome=OUTCOME_FULFILLED,
    )

    stats, conn = build(tmp_path)

    stored = sorted(r[0] for r in conn.execute("SELECT outcome FROM annotations"))
    assert stored == ["", OUTCOME_FULFILLED]
    assert (stats.relations.floor.by_note, stats.relations.floor.unanswered) == (1, 1)
    assert count_open(conn) == stats.relations.floor


def test_count_open_agrees_with_query_unanswered(tmp_path):
    """The two readings of one rule: what the summary says query lists, it lists.

    id: ADR-0008
    """
    from email_to_disk.index.query import search
    from email_to_disk.index.query_command import open_index
    from email_to_disk.index.query_spec import QuerySpec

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
        "2024-02-01_0930_c_1003",
        [event(EventKind.COMMITMENT, date="2024-02-01")],
        date="2024-02-01T09:30:00",
    )
    unit(
        tmp_path,
        "2024-02-10_0930_d_1004",
        [event(EventKind.PAYMENT, date="2024-02-10")],
        date="2024-02-10T09:30:00",
    )
    # Far apart and with no one in common, so no candidates cross these three.
    alone = (Participant("Solo", "solo@example.test", "sender"),)
    silent = unit(
        tmp_path,
        "2025-01-10_0930_e_1005",
        [event(EventKind.REQUEST, date=None)],
        participants=alone,
        date="2025-01-10T09:30:00",
    )
    settled = unit(
        tmp_path,
        "2025-06-10_0930_f_1006",
        [event(EventKind.REQUEST, date=None)],
        participants=alone,
        date="2025-06-10T09:30:00",
    )
    unverified = replace(
        event(EventKind.REQUEST, date=None),
        verified=False,
        verification_reason="not-found",
        overlap=0.1,
    )
    unit(
        tmp_path,
        "2025-12-10_0930_g_1007",
        [unverified],
        participants=alone,
        date="2025-12-10T09:30:00",
    )
    from email_to_disk.archive import annotations

    annotations.add(
        silent, source_file="message_body.txt", quote="the quoted span", note="n"
    )
    annotations.add(
        settled,
        source_file="message_body.txt",
        quote="the quoted span",
        note="n",
        outcome=OUTCOME_RESPONDED,
    )
    stats, _ = build(tmp_path)

    conn = open_index(tmp_path)
    try:
        result = search(conn, QuerySpec(unanswered=True))
    finally:
        conn.close()

    # c's commitment (possibly answered by d), d's payment, e's request (its
    # note states no outcome). Not a's (replied), f's (noted), g's (unverified).
    listed = sorted(u.path for u in result.units)
    assert listed == [
        "2024-02-01_0930_c_1003",
        "2024-02-10_0930_d_1004",
        "2025-01-10_0930_e_1005",
    ]
    assert (
        sum(len(u.events) for u in result.units)
        == stats.relations.floor.unanswered
        == 3
    )
    assert stats.relations.floor.possibly_answered == 1
    assert stats.relations.floor.by_note == 1
    assert stats.relations.obligations == 6
