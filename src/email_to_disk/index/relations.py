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
   reply graph says came after it. The *edge* carries no inference - it is a
   header fact - but the **pairing does**: choosing which event in that reply
   answers which obligation is a kind rule applied on top, and a kind rule is a
   guess. This module called the result "deterministic" for a while, and then
   used it as ground truth to calibrate tier 3, which is how a working
   adjudicator came to look broken. It is a header edge paired by kind, and
   nothing stronger.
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

from email_to_disk.index.adjudicate import verdict_holds_for

#: Kinds that create an expectation - the same four
#: [feature 19](../../../docs/features/19-absence-queries.md) restricts itself
#: to, and for its reason: nobody owes a reply to a `statement`.
OBLIGATION_KINDS: dict[str, str] = {
    "request": "response",
    "commitment": "fulfilment",
    "deadline": "action-after",
    "payment": "fulfilment",
}

#: What can answer what. Deliberately narrow, and narrowed further by
#: measurement: a `statement` answers nothing - it is the kind the model reaches
#: for when it is unsure, so admitting it would let noise close obligations -
#: and **an `appointment` answers nothing either**.
#:
#: **The second one is a judgement, and the measurement that seemed to support it
#: has been withdrawn.** `appointment` sat in three of the four sets on the
#: reasoning that "please schedule a call" is fairly answered by a meeting, and
#: it produced 2,449 of 3,793 candidates on the owner's archive; tier 3 was
#: asked about 133 of them and confirmed none, which read as confirmation.
#:
#: It was not. Calibrating the adjudicator against the *deterministic* tier -
#: twenty pairs where a header fact says one message replied to the other and
#: the kinds are complementary - it rejected **20 of 20**. An adjudicator that
#: says no to the strongest evidence in the corpus was not measuring these
#: candidates; it was saying no. See [decision 29](../../../docs/DECISIONS.md).
#:
#: The cut stays, on the argument rather than the evidence: a scheduled meeting
#: is a thing that was *arranged*, not a thing that discharged an obligation.
#: That is a judgement, it is labelled as one, and it is cheap to reverse.
ANSWERING_KINDS: dict[str, frozenset[str]] = {
    "request": frozenset({"decision", "commitment", "payment"}),
    "commitment": frozenset({"payment", "decision"}),
    "deadline": frozenset({"payment", "decision", "commitment"}),
    "payment": frozenset({"payment", "decision"}),
}

#: Tier 1 may pair more loosely than tier 2, because it has more behind it.
#:
#: A reply edge is a header fact: this message came after that one, in the same
#: conversation, as an answer to it. Against that, "the reply scheduled a
#: meeting" is a reasonable answer to "can we talk?". Tier 2 has no such fact -
#: only a shared person and a date window - so it cannot afford the same
#: latitude, and the measurement that cut `appointment` was taken entirely on
#: tier-2 candidates. Applying it to tier 1 as well would have thrown away 33
#: deterministic edges on evidence that never looked at them.
#:
#: The principle, stated once: the stronger the evidence for the link, the
#: looser the kind rule may be.
REPLY_ANSWERING_KINDS: dict[str, frozenset[str]] = {
    kind: answers | {"appointment"} for kind, answers in ANSWERING_KINDS.items()
}

DERIVATION_REPLY = "reply-edge"
DERIVATION_HEURISTIC = "heuristic"
#: A candidate the model was asked about and confirmed.
DERIVATION_MODEL = "model"
#: A candidate the model was asked about and rejected. Kept as a row rather than
#: deleted: "we asked and the answer was no" is worth more than the absence of a
#: row, which is indistinguishable from never having asked.
DERIVATION_REJECTED = "rejected"

#: Derivations that actually close an obligation. A rejected candidate does not.
ANSWERING_DERIVATIONS = (DERIVATION_REPLY, DERIVATION_HEURISTIC, DERIVATION_MODEL)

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
    confirmed_by_model: int = 0
    rejected_by_model: int = 0
    #: Stored verdicts whose kind/quote no longer match the records under
    #: those ordinals. Not applied, and counted so a reshuffle is visible.
    stale_verdicts: int = 0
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


def _may_answer(stated_on, answer_date) -> bool:
    """An answer may not predate the moment the obligation was *stated*.

    Compared against the obligation's **unit** date, not its event date, and
    that distinction is the whole rule. A `deadline`'s event date is when it
    falls *due* - in the future - so the action that satisfies it happens
    **before** it, by definition. Comparing event dates rejected exactly the
    case a deadline exists for: a request due on the 20th, answered on the 14th.
    Comparing against the day the obligation was written keeps that pair and
    still rejects the one this check was added for, an event in a reply dated
    years before the conversation began.

    Caught by `answered_request`, the fixture built to have a known correct
    verdict. Nothing on the real archive could have shown it: there, a rejection
    is indistinguishable from a pair that genuinely is not an answer.

    Either date being unreadable falls back to the graph, which is the honest
    default - the reply *is* later, and refusing the pair because the model
    could not date one of its events would discard a real edge over a missing
    field.
    """
    if stated_on is None or answer_date is None:
        return True
    return answer_date >= stated_on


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


def _unit_dates(conn: sqlite3.Connection) -> dict[int, str]:
    """When each unit was written - the moment anything in it was stated."""
    return {int(row[0]): row[1] or "" for row in conn.execute("SELECT id, date FROM units")}


def _events_by_unit(conn: sqlite3.Connection) -> dict[int, list[sqlite3.Row]]:
    grouped: dict[int, list[sqlite3.Row]] = {}
    for row in conn.execute(
        # The filed date (`index/dates.py`): one its quote contradicts opens no window.
        "SELECT id, unit_id, kind, date_filed AS date, ordinal FROM events "
        "ORDER BY unit_id, ordinal"
    ):
        grouped.setdefault(int(row["unit_id"]), []).append(row)
    return grouped


def _chat_units(conn: sqlite3.Connection) -> set[int]:
    return {
        int(row[0])
        for row in conn.execute("SELECT id FROM units WHERE source_kind = 'chat'")
    }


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


def _answering(
    kind: str, candidates: list[sqlite3.Row], vocabulary: dict | None = None
) -> list[sqlite3.Row]:
    wanted = (vocabulary or ANSWERING_KINDS).get(kind, frozenset())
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


def apply_verdicts(conn: sqlite3.Connection, verdicts: dict) -> tuple[int, int, int]:
    """Stamp tier 3's stored decisions onto the candidates they were about.

    Tier 2 regenerates its candidates on every rebuild, so a verdict has to be
    re-applied every time rather than being a one-off edit. Keys are the
    archive-relative ones `adjudicate.py` stores, because a row id is assigned
    by whatever order the rebuild walked the tree.

    A verdict that also stored kind and quote is refused when those no longer
    match the records under the ordinals — a re-summarise reshuffles positions,
    and applying the ``yes`` to a different obligation is the worse failure.
    """
    if not verdicts:
        return (0, 0, 0)
    rows = conn.execute(
        """
        SELECT r.id AS id, fu.path AS from_path, fe.ordinal AS from_ordinal,
               fe.kind AS from_kind, fe.quote AS from_quote,
               tu.path AS to_path, te.ordinal AS to_ordinal,
               te.kind AS to_kind, te.quote AS to_quote
        FROM relations r
        JOIN events fe ON fe.id = r.from_event
        JOIN events te ON te.id = r.to_event
        JOIN units  fu ON fu.id = fe.unit_id
        JOIN units  tu ON tu.id = te.unit_id
        WHERE r.derivation = ?
        """,
        (DERIVATION_HEURISTIC,),
    ).fetchall()

    confirmed = rejected = stale = 0
    for row in rows:
        key = (
            f"{row['from_path']}#{row['from_ordinal']}",
            f"{row['to_path']}#{row['to_ordinal']}",
        )
        verdict = verdicts.get(key)
        if verdict is None:
            continue
        if not verdict_holds_for(verdict, row):
            stale += 1
            continue
        derivation = DERIVATION_MODEL if verdict.answers else DERIVATION_REJECTED
        conn.execute(
            "UPDATE relations SET derivation = ?, detail = ? WHERE id = ?",
            (derivation, verdict.reason[:300], row["id"]),
        )
        if verdict.answers:
            confirmed += 1
        else:
            rejected += 1
    return (confirmed, rejected, stale)


def _count_outcomes(conn: sqlite3.Connection, stats: RelationStats) -> None:
    """Recompute per-obligation outcomes from the table, after any verdicts.

    Counted here rather than accumulated during derivation because a tier-3
    rejection can turn an answered obligation back into an unanswered one, and a
    counter incremented on the way past cannot be un-incremented.
    """
    placeholders = ",".join("?" * len(ANSWERING_DERIVATIONS))
    stats.answered_by_reply = conn.execute(
        f"""
        SELECT count(DISTINCT from_event) FROM relations WHERE derivation = ?
        """,
        (DERIVATION_REPLY,),
    ).fetchone()[0]
    answered_any = conn.execute(
        f"SELECT count(DISTINCT from_event) FROM relations WHERE derivation IN ({placeholders})",
        ANSWERING_DERIVATIONS,
    ).fetchone()[0]
    stats.answered_by_candidate = answered_any - stats.answered_by_reply
    stats.edges_reply = conn.execute(
        "SELECT count(*) FROM relations WHERE derivation = ?", (DERIVATION_REPLY,)
    ).fetchone()[0]
    stats.edges_candidate = conn.execute(
        "SELECT count(*) FROM relations WHERE derivation IN (?, ?)",
        (DERIVATION_HEURISTIC, DERIVATION_MODEL),
    ).fetchone()[0]


def derive_relations(conn: sqlite3.Connection, verdicts: dict | None = None) -> RelationStats:
    """Link every obligation to what answered it, cheapest evidence first."""
    conn.row_factory = sqlite3.Row
    stats = RelationStats()

    children = _reply_children(conn)
    events = _events_by_unit(conn)
    unit_dates = _unit_dates(conn)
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
    #
    # The dates are checked as well as the graph, which they were not at first.
    # "A reply-descendant unit is genuinely later" is true of the *message* and
    # says nothing about the *events* inside it: a reply that mentions a meeting
    # from 2020 was being paired as the answer to a request from 2024. On the
    # owner's archive 8 of 17 datable tier-1 edges pointed backwards, one by
    # 1,336 days - and every one of those was then put to the adjudicator as
    # though it were ground truth.
    answered: set[int] = set()
    for obligation in obligations:
        best: tuple | None = None
        stated_on = _date_of(unit_dates.get(int(obligation["unit_id"])))
        for unit_id, depth in _descendants(children, int(obligation["unit_id"])):
            for row in _answering(
                obligation["kind"], events.get(unit_id, []), REPLY_ANSWERING_KINDS
            ):
                if not _may_answer(stated_on, _date_of(row["date"])):
                    continue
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
    chat_units = _chat_units(conn)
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
        from_chat = int(obligation["unit_id"]) in chat_units
        found = 0
        for unit_id in dated_units:
            if unit_id == int(obligation["unit_id"]) or not (people.get(unit_id, set()) & shared_with):
                continue
            # Inside a chat, "a shared person" is true of every pair by
            # construction - a conversation's units all have the same
            # participants - so the predicate carries no information and this
            # tier has nothing to go on. This one is structural rather than
            # measured, which is why it survives the withdrawal above: the
            # predicate is vacuous by construction, whatever any adjudicator
            # says about the 2,516 candidates it produced. Chat's real answer is
            # a reply edge from the export itself, which Telegram records and
            # [feature 33](../../../docs/features/33-chat-replies-and-repeated-messages.md)
            # now captures - so tier 1 above applies to conversations, and this
            # tier is the guess it was always a substitute for.
            if from_chat and unit_id in chat_units:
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

    # Tier 3's stored decisions, re-applied on every rebuild because tier 2
    # regenerates the candidates they were about.
    stats.confirmed_by_model, stats.rejected_by_model, stats.stale_verdicts = (
        apply_verdicts(conn, verdicts or {})
    )
    _count_outcomes(conn, stats)
    return stats
