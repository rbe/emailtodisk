"""``query --unanswered`` closes an obligation only on an answer, and says how it ended.

Module 5 of the old decision list → Next (review Phase 2, decided 9 and 16 November):

- an unadjudicated candidate closes nothing: the obligation is listed as
  *possibly answered*, with the candidate beside it (bugs 114 and 115);
- a refusal closes the obligation and is reported apart, as refused, never as
  answered, and the owner's note outranks any relation;
- a note closes its obligation only when it states its outcome; one that does
  not is shown beside the obligation, *outcome not stated* (RW5, bug 124);
- the notes about candidates and rejected edges count obligations, inside the
  query's own filters, and never say "listed" of what is not (RQ8, bug 121).

Notes go through ``annotations.json`` as `annotate` writes them. Relations are
written into the built index by hand, so these tests pin what ``query`` reads
whatever the tiers that write them do; one test lets tier 2 make its own.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from email_to_disk.analysis.schema import EventKind, Participant
from email_to_disk.archive.annotations import add
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.schema import index_path
from tests.test_index_query import ANNA, BODY, ask, event, unit

CARL = Participant("Carl Dritter", "carl@example.test", "sender")
DORA = Participant("Dora Vierte", "dora@example.test", "sender")

OBLIGATION = "2024-01-15_0930_a_1001"
OTHER_OBLIGATION = "2024-01-20_0930_c_1003"
ANSWERS = "2024-02-01_0930_b_1002"


def archive(root: Path) -> Path:
    """Two obligations nobody answers, and a unit of three records a relation can name.

    No reply chain and no person in common, so the index derives no relation
    of its own: each test writes the ones it is about.
    """
    unit(
        root,
        OBLIGATION,
        [ANNA],
        [
            event(
                kind=EventKind.REQUEST, description="bitte um Frist", date="2024-01-15"
            )
        ],
    )
    unit(
        root,
        OTHER_OBLIGATION,
        [DORA],
        [
            event(
                kind=EventKind.COMMITMENT,
                description="wir zahlen bis Ende Januar",
                date="2024-01-20",
            )
        ],
        date="2024-01-20T09:30:00",
    )
    unit(
        root,
        ANSWERS,
        [CARL],
        [
            event(
                kind=EventKind.DECISION,
                description="Frist abgelehnt",
                date="2024-02-01",
            ),
            # Not obligations themselves: the answering unit adds nothing to the list.
            event(
                kind=EventKind.APPOINTMENT,
                description="Termin vereinbart",
                date="2024-02-01",
            ),
            event(
                kind=EventKind.STATEMENT,
                description="wir melden uns",
                date="2024-02-01",
            ),
        ],
        date="2024-02-01T09:30:00",
    )
    build_index(ArchiveStorage(root))
    with sqlite3.connect(index_path(root)) as conn:
        conn.execute("DELETE FROM relations")
    return root


def _event_id(conn: sqlite3.Connection, path: str, ordinal: int = 0) -> int:
    return int(
        conn.execute(
            "SELECT e.id FROM all_events e JOIN units u ON u.id = e.unit_id "
            "WHERE u.path = ? AND e.ordinal = ?",
            (path, ordinal),
        ).fetchone()[0]
    )


def relate(
    root: Path,
    to_ordinal: int,
    derivation: str,
    *,
    outcome: str = "",
    detail: str = "",
    obligation: str = OBLIGATION,
) -> None:
    """One relation row, as the index would hold it."""
    with sqlite3.connect(index_path(root)) as conn:
        conn.execute(
            "INSERT INTO relations (from_event, to_event, type, derivation, detail, outcome) "
            "VALUES (?, ?, 'response', ?, ?, ?)",
            (
                _event_id(conn, obligation),
                _event_id(conn, ANSWERS, to_ordinal),
                derivation,
                detail,
                outcome,
            ),
        )


def note(
    root: Path, text: str, outcome: str = "", *, obligation: str = OBLIGATION
) -> None:
    """A note on the obligation's quote, written to `annotations.json` the way
    `annotate` writes one, and indexed. The rebuild's own relations are cleared."""
    add(
        root / obligation,
        source_file=BODY,
        quote="the quoted span",
        note=text,
        on="2024-08-14",
        medium="phone",
        outcome=outcome,
    )
    build_index(ArchiveStorage(root))
    with sqlite3.connect(index_path(root)) as conn:
        conn.execute("DELETE FROM relations")


def listed(result) -> list[str]:
    return [e.description for u in result.units for e in u.events]


def unanswered(root: Path, **kwargs):
    spec = QuerySpec(unanswered=True, **kwargs)
    result = ask(root, unanswered=True, **kwargs)
    return result, render_text(result, spec), render_json(result, spec)


# ---------------------------------------------------------------------------
# A candidate does not close (bugs 114, 115; RQ3)
# ---------------------------------------------------------------------------


def test_a_candidate_alone_leaves_the_obligation_listed_as_possibly_answered(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    relate(root, 0, "heuristic", detail="shared person, 17d later")

    result, printed, payload = unanswered(root)

    assert "bitte um Frist" in listed(result)
    hit = next(
        e for u in result.units for e in u.events if e.description == "bitte um Frist"
    )
    assert hit.possibly_answered
    assert [(c.path, c.kind, c.description, c.detail) for c in hit.candidates] == [
        (ANSWERS, "decision", "Frist abgelehnt", "shared person, 17d later")
    ]
    assert "possibly answered" in printed
    assert f"{ANSWERS}#0" in printed
    assert "shared person, 17d later" in printed
    assert "`corpus relate`" in printed
    record = next(
        r
        for u in payload["units"]
        for r in u["records"]
        if r["description"] == "bitte um Frist"
    )
    assert record["possibly_answered"] is True
    assert record["candidates"][0]["record"] == f"{ANSWERS}#0"
    assert record["candidates"][0]["detail"] == "shared person, 17d later"
    assert payload["possibly_answered"] == 1


def test_a_candidate_the_index_derives_is_shown_not_counted_as_an_answer(tmp_path):
    """End to end: tier 2 pairs two of Anna's mails by person and date, and
    `query` lists the request with that candidate rather than hiding it (bug 115).

    id: ADR-0008
    """
    unit(
        tmp_path,
        OBLIGATION,
        [ANNA],
        [
            event(
                kind=EventKind.REQUEST, description="bitte um Frist", date="2024-01-15"
            )
        ],
    )
    unit(
        tmp_path,
        "2024-01-20_0930_d_1004",
        [ANNA],
        [
            event(
                kind=EventKind.DECISION,
                description="ein anderer Vorgang",
                date="2024-01-20",
            )
        ],
        date="2024-01-20T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))
    with sqlite3.connect(index_path(tmp_path)) as conn:
        derived = conn.execute("SELECT derivation FROM relations").fetchall()
    assert derived == [("heuristic",)]

    result, printed, _ = unanswered(tmp_path)

    assert listed(result) == ["bitte um Frist"]
    hit = result.units[0].events[0]
    assert [c.record for c in hit.candidates] == ["2024-01-20_0930_d_1004#0"]
    assert hit.candidates[0].detail.startswith("shared person")
    assert result.answered == 0
    assert "possibly answered" in printed


def test_a_reply_edge_and_a_confirmed_candidate_still_close(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    relate(root, 2, "reply-edge", outcome="responded", detail="reply depth 1")
    relate(root, 1, "model", outcome="fulfilled", obligation=OTHER_OBLIGATION)

    result, _, payload = unanswered(root)

    assert result.matched_units == 0
    assert result.answered == 2
    assert payload["answered"] == 2
    assert payload["refused"]["total"] == 0


# ---------------------------------------------------------------------------
# Refused is not answered (RQ2, decided)
# ---------------------------------------------------------------------------


def test_a_refusal_by_relate_is_reported_as_refused_not_answered(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    relate(
        root, 0, "model", outcome="refused", detail="the reply turns the request down"
    )

    result, printed, payload = unanswered(root)

    assert "bitte um Frist" not in listed(result)
    assert result.answered == 0
    assert [r.hit.description for r in result.refused] == ["bitte um Frist"]
    closed = result.refused[0].hit.closed_by
    assert (closed.source, closed.outcome, closed.record.record) == (
        "record",
        "refused",
        f"{ANSWERS}#0",
    )
    assert "Refused" in printed
    assert f"{ANSWERS}#0" in printed
    assert "Frist abgelehnt" in printed
    assert payload["refused"]["total"] == 1
    entry = payload["refused"]["obligations"][0]
    assert entry["path"] == OBLIGATION
    assert entry["record"]["closed_by"]["source"] == "record"
    assert entry["record"]["closed_by"]["record"] == f"{ANSWERS}#0"
    assert entry["record"]["closed_by"]["outcome"] == "refused"
    assert payload["answered"] == 0


def test_a_refusal_shows_even_when_nothing_is_left_unanswered(tmp_path):
    """The empty answer keeps its own sentence, and its people line (bug 113).

    id: ADR-0008
    """
    root = archive(tmp_path)
    relate(root, 0, "model", outcome="refused")
    relate(root, 2, "reply-edge", outcome="responded", obligation=OTHER_OBLIGATION)

    result, printed, _ = unanswered(root, person=("anna@example.test",))

    assert result.matched_units == 0
    assert printed.startswith("Nothing matched at grade verified.")
    assert "People:" in printed
    assert "Refused" in printed
    assert "bitte um Frist" in printed


def test_a_note_that_refuses_outranks_a_relation_that_answers(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    note(root, "Sie haben am Telefon abgelehnt.", "refused")
    relate(root, 2, "reply-edge", outcome="responded")

    result, printed, payload = unanswered(root)

    assert [r.hit.description for r in result.refused] == ["bitte um Frist"]
    closed = result.refused[0].hit.closed_by
    assert (closed.source, closed.note.note) == (
        "note",
        "Sie haben am Telefon abgelehnt.",
    )
    assert result.answered == 0
    assert result.off_channel == 0
    assert "Sie haben am Telefon abgelehnt." in printed
    assert (
        payload["refused"]["obligations"][0]["record"]["closed_by"]["source"] == "note"
    )


def test_a_note_that_answers_outranks_a_relation_that_refuses(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    note(root, "Später doch telefonisch erledigt.", "fulfilled")
    relate(root, 0, "model", outcome="refused")

    result, _, payload = unanswered(root)

    assert result.refused == []
    assert result.off_channel == 1
    assert payload["off_channel"] == 1
    assert "bitte um Frist" not in listed(result)


# ---------------------------------------------------------------------------
# A note closes only when it states its outcome (RW5, bug 124)
# ---------------------------------------------------------------------------


def test_a_note_without_an_outcome_closes_nothing_and_stands_beside_the_obligation(
    tmp_path,
):
    """id: ADR-0008"""
    root = archive(tmp_path)
    note(root, "Resolved by telephone.")

    result, printed, payload = unanswered(root)

    assert "bitte um Frist" in listed(result)
    hit = next(
        e for u in result.units for e in u.events if e.description == "bitte um Frist"
    )
    assert [(n.note, n.outcome) for n in hit.notes] == [("Resolved by telephone.", "")]
    assert result.off_channel == 0
    assert result.outcome_not_stated == 1
    assert "Resolved by telephone." in printed
    assert "outcome not stated" in printed
    assert "corpus annotate --outcome responded|fulfilled|refused" in printed
    record = next(
        r
        for u in payload["units"]
        for r in u["records"]
        if r["description"] == "bitte um Frist"
    )
    assert record["notes"][0]["note"] == "Resolved by telephone."
    assert record["notes"][0]["outcome"] == ""
    assert payload["outcome_not_stated"] == 1
    assert payload["off_channel"] == 0


def test_a_note_that_states_an_answer_closes_and_is_counted_off_channel(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    note(root, "Done by phone.", "responded")

    result, printed, _ = unanswered(root)

    assert "bitte um Frist" not in listed(result)
    assert result.off_channel == 1
    assert "off-channel note" in printed


def test_a_refused_or_closed_obligation_below_the_grade_floor_is_not_counted(tmp_path):
    """The floor that keeps an unconfirmed quote off the list keeps it out of the counts.

    id: ADR-0008
    """
    unit(
        tmp_path,
        OBLIGATION,
        [ANNA],
        [
            event(
                kind=EventKind.REQUEST,
                description="unbestätigt",
                verified=False,
                overlap=0.1,
            )
        ],
    )
    note(tmp_path, "Abgelehnt.", "refused")

    at_verified, _, _ = unanswered(tmp_path)
    at_unsupported, _, _ = unanswered(tmp_path, grade="unsupported")

    assert at_verified.refused == []
    assert [r.hit.description for r in at_unsupported.refused] == ["unbestätigt"]


# ---------------------------------------------------------------------------
# The notes count obligations, in the query's scope (RQ8, bug 121)
# ---------------------------------------------------------------------------


def test_three_candidates_on_one_obligation_are_one_obligation(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    for ordinal in (0, 1, 2):
        relate(
            root, ordinal, "heuristic", detail=f"shared person, {17 + ordinal}d later"
        )

    result, _, _ = unanswered(root)

    assert result.possibly_answered == 1
    assert any(
        note.startswith("1 obligation(s)") and "possibly answered" in note
        for note in result.notes
    )
    hit = next(
        e for u in result.units for e in u.events if e.description == "bitte um Frist"
    )
    assert len(hit.candidates) == 3


def test_the_notes_count_only_obligations_the_query_selects(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    relate(root, 0, "heuristic", detail="shared person, 17d later")
    relate(
        root,
        1,
        "heuristic",
        detail="shared person, 12d later",
        obligation=OTHER_OBLIGATION,
    )
    relate(root, 0, "rejected", detail="no", obligation=OTHER_OBLIGATION)

    result, _, _ = unanswered(root, kinds=("request",))

    assert listed(result) == ["bitte um Frist"]
    assert result.possibly_answered == 1
    assert result.rejected_open == 0
    assert not any("rejected" in note for note in result.notes)


def test_a_rejected_candidate_is_counted_by_obligation_and_never_said_to_be_listed_when_closed(
    tmp_path,
):
    """id: ADR-0008"""
    root = archive(tmp_path)
    relate(root, 0, "rejected", detail="no")
    relate(root, 1, "rejected", detail="no")
    relate(root, 0, "rejected", detail="no", obligation=OTHER_OBLIGATION)
    relate(root, 2, "model", outcome="responded", obligation=OTHER_OBLIGATION)

    result, _, payload = unanswered(root)

    assert listed(result) == ["bitte um Frist"]
    assert result.rejected_open == 1
    rejected = [note for note in result.notes if "rejected" in note]
    assert len(rejected) == 1
    assert rejected[0].startswith("1 obligation(s)")
    assert "are listed" not in rejected[0]
    assert payload["rejected"] == 1
