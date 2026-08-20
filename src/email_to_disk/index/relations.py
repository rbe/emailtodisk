"""Typed edges between events - feature 17's second stack, at its cheap end.

The page's argument, restated because it governs every choice here: *no amount
of search produces a relation*. "Which requests were never answered" is a left
join with a null on the right, and it is not expressible at all until the edges
exist. [Feature 19](../../../docs/features/19-absence-queries.md) built the one
edge that needs no inference - *this message replied to that one* - and joined
it to the facts. This module builds the layer above: **which record answered
which record**.

**Three tiers, and only the first two are here.**

1. **Reply edges.** An obligation in one unit, an answering record in a unit the
   reply graph says came after it. No inference: the edge is a header fact and
   the pairing is a kind rule.
2. **Structural heuristics.** Same person, a bounded window afterwards,
   complementary kinds. A *candidate*, and stored saying so.
3. **Model adjudication** - "does B answer A?" - is not built. It belongs on the
   pairs the first two tiers surfaced and could not resolve, which is a set
   orders of magnitude smaller than the pairwise product of the event table. A
   design that asks a model about every pair is not a slower version of this one;
   it is one that does not finish.

**Tier 2 only ever sees what tier 1 could not resolve.** That is the tiering
argument taken literally, and it is also what bounds the work: 3,727 events pair
into 13.9 million combinations, and the only reason this is tractable is that
each tier hands the next a much smaller field.

**A heuristic edge is a candidate, and every reader is told which tier made it.**
`derivation` is on the row, printed by `query`, and never averaged away.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

#: Kinds that create an expectation - the same four
#: [feature 19](../../../docs/features/19-absence-queries.md) restricts itself
#: to, and for its reason: nobody owes a reply to a `statement`.
OBLIGATION_KINDS: dict[str, str] = {
    "request": "response",
    "commitment": "fulfilment",
    "deadline": "action-after",
    "payment": "fulfilment",
}

#: What can answer what. Deliberately narrow: an `appointment` does not answer a
#: `payment`, and a `statement` answers nothing - it is the kind the model
#: reaches for when it is unsure, so admitting it would let noise close
#: obligations.
ANSWERING_KINDS: dict[str, frozenset[str]] = {
    "request": frozenset({"decision", "commitment", "payment", "appointment"}),
    "commitment": frozenset({"payment", "decision", "appointment"}),
    "deadline": frozenset({"payment", "decision", "commitment", "appointment"}),
    "payment": frozenset({"payment", "decision"}),
}

DERIVATION_REPLY = "reply-edge"
DERIVATION_HEURISTIC = "heuristic"

#: How far after an obligation a heuristic candidate may sit. Days, compared as
#: ISO text prefixes rather than parsed - a partial date ("2021-08") still sorts
#: correctly, and a date the model could not write readably is NULL and matches
#: nothing, which is the honest outcome.
HEURISTIC_WINDOW_DAYS = 90

#: At most this many candidates per unanswered obligation. Without a cap one
#: obligation in a busy month pairs with everything after it, and a hundred
#: candidates is not a stronger answer than three - it is no answer.
MAX_HEURISTIC_CANDIDATES = 3


@dataclass
class RelationStats:
    """Counted per *obligation* and per *edge*, because they differ a lot.

    One obligation can collect three candidate edges, so an edge count read as
    an obligation count overstates how much of the corpus is accounted for -
    and, worse, hides how much of it rests on a guess. `answered_by_reply` and
    `answered_by_candidate` are the numbers that answer "how much of this can I
    trust", and they are what gets printed.
    """

    obligations: int = 0
    answered_by_reply: int = 0
    answered_by_candidate: int = 0
    edges_reply: int = 0
    edges_candidate: int = 0
    by_type: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return self.edges_reply + self.edges_candidate

    @property
    def answered(self) -> int:
        return self.answered_by_reply + self.answered_by_candidate

    @property
    def unanswered(self) -> int:
        return self.obligations - self.answered


def _date_of(value: str | None) -> "date | None":
    from datetime import date as _date

    text = (value or "")[:10]
    try:
        return _date.fromisoformat(text)
    except ValueError:
        return None


def _reply_children(conn: sqlite3.Connection) -> dict[int, list[int]]:
    children: dict[int, list[int]] = {}
    for child, parent in conn.execute(
        "SELECT unit_id, parent_unit_id FROM threads WHERE parent_unit_id IS NOT NULL"
    ):
        children.setdefault(int(parent), []).append(int(child))
    return {k: sorted(v) for k, v in children.items()}


def _descendants(children: dict[int, list[int]], root: int) -> list[tuple[int, int]]:
    """``(unit_id, depth)`` for everything downstream of ``root``, breadth first.

    Iterative and visited-guarded: `threads` already breaks cycles when it is
    built, but a graph reconstructed from real headers is not something to walk
    trustingly a second time.
    """
    seen = {root}
    frontier = [(child, 1) for child in children.get(root, ())]
    out: list[tuple[int, int]] = []
    while frontier:
        unit_id, depth = frontier.pop(0)
        if unit_id in seen:
            continue
        seen.add(unit_id)
        out.append((unit_id, depth))
        frontier.extend((c, depth + 1) for c in children.get(unit_id, ()))
    return out


def _events_by_unit(conn: sqlite3.Connection) -> dict[int, list[sqlite3.Row]]:
    grouped: dict[int, list[sqlite3.Row]] = {}
    for row in conn.execute(
        "SELECT id, unit_id, kind, date, ordinal FROM events ORDER BY unit_id, ordinal"
    ):
        grouped.setdefault(int(row["unit_id"]), []).append(row)
    return grouped


def _people_by_unit(conn: sqlite3.Connection) -> dict[int, set[int]]:
    """Resolved people per unit. Unresolved mentions cannot join anything.

    That limit is real and is reported rather than hidden: on a corpus where
    45% of mentions resolve, a person-based heuristic reaches a little under
    half of what is there, and `query` says so.
    """
    people: dict[int, set[int]] = {}
    for unit_id, person_id in conn.execute(
        "SELECT DISTINCT unit_id, person_id FROM mentions WHERE person_id IS NOT NULL"
    ):
        people.setdefault(int(unit_id), set()).add(int(person_id))
    return people


def _answering(kind: str, candidates: list[sqlite3.Row]) -> list[sqlite3.Row]:
    wanted = ANSWERING_KINDS.get(kind, frozenset())
    return [row for row in candidates if row["kind"] in wanted]


def _insert(
    conn: sqlite3.Connection,
    stats: RelationStats,
    *,
    from_event: int,
    to_event: int,
    kind: str,
    derivation: str,
    detail: str,
) -> None:
    relation_type = OBLIGATION_KINDS[kind]
    conn.execute(
        """
        INSERT OR IGNORE INTO relations (from_event, to_event, type, derivation, detail)
        VALUES (?, ?, ?, ?, ?)
        """,
        (from_event, to_event, relation_type, derivation, detail),
    )
    stats.by_type[relation_type] = stats.by_type.get(relation_type, 0) + 1
    if derivation == DERIVATION_REPLY:
        stats.edges_reply += 1
    else:
        stats.edges_candidate += 1


def derive_relations(conn: sqlite3.Connection) -> RelationStats:
    """Link every obligation to what answered it, cheapest evidence first."""
    conn.row_factory = sqlite3.Row
    stats = RelationStats()

    children = _reply_children(conn)
    events = _events_by_unit(conn)
    obligations = [
        row
        for rows in events.values()
        for row in rows
        if row["kind"] in OBLIGATION_KINDS
    ]
    stats.obligations = len(obligations)
    if not obligations:
        return stats

    # Tier 1: the reply graph. One edge per obligation - the first record that
    # could answer it, in the nearest unit that came after it. Later records in
    # the same thread are follow-ups, and a hundred edges from one request is
    # not a stronger answer than one.
    answered: set[int] = set()
    for obligation in obligations:
        best: tuple | None = None
        for unit_id, depth in _descendants(children, int(obligation["unit_id"])):
            for row in _answering(obligation["kind"], events.get(unit_id, [])):
                key = (depth, row["date"] or "9999", int(row["id"]))
                if best is None or key < best[0]:
                    best = (key, row)
        if best is not None:
            _insert(
                conn,
                stats,
                from_event=int(obligation["id"]),
                to_event=int(best[1]["id"]),
                kind=obligation["kind"],
                derivation=DERIVATION_REPLY,
                detail=f"reply depth {best[0][0]}",
            )
            answered.add(int(obligation["id"]))
            stats.answered_by_reply += 1

    # Tier 2: only what tier 1 left. Same resolved person, complementary kind,
    # inside a bounded window afterwards - and capped, because an obligation in
    # a busy month otherwise pairs with everything that follows it.
    people = _people_by_unit(conn)
    dated_units = sorted(events)
    for obligation in obligations:
        if int(obligation["id"]) in answered:
            continue
        start = _date_of(obligation["date"])
        if start is None:
            # An obligation the model could not date has no window, and
            # inventing one would be the fabrication this project refuses.
            continue
        shared_with = people.get(int(obligation["unit_id"]), set())
        if not shared_with:
            continue
        found = 0
        for unit_id in dated_units:
            if unit_id == int(obligation["unit_id"]) or not (people.get(unit_id, set()) & shared_with):
                continue
            for row in _answering(obligation["kind"], events.get(unit_id, [])):
                when = _date_of(row["date"])
                if when is None or not (start <= when):
                    continue
                if (when - start).days > HEURISTIC_WINDOW_DAYS:
                    continue
                _insert(
                    conn,
                    stats,
                    from_event=int(obligation["id"]),
                    to_event=int(row["id"]),
                    kind=obligation["kind"],
                    derivation=DERIVATION_HEURISTIC,
                    detail=f"shared person, {(when - start).days}d later",
                )
                if found == 0:
                    stats.answered_by_candidate += 1
                answered.add(int(obligation["id"]))
                found += 1
                if found >= MAX_HEURISTIC_CANDIDATES:
                    break
            if found >= MAX_HEURISTIC_CANDIDATES:
                break

    return stats
