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
`derivation` is on the row, printed by `query`, and never averaged away. Since
review Phase 2 a candidate closes nothing until `relate` confirms it
(`CLOSING_DERIVATIONS`); it is shown as *possibly answered*.

**Every closing edge says how it closed** (`outcome`: responded, fulfilled or
refused, `relation_outcome`), and neither tier pairs a record with one its own
speaker said: a follow-up to one's own request is not its answer.

**A record can say how it stands itself** (module 9, `stated.py`). A payment
that reports the money already paid closes itself, fulfilled, with no edge
(`DERIVATION_PAID`); a `decision` that refuses is a refusal wherever it answers.
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date, timedelta

from email_to_disk.index import stated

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
#: candidates; it was saying no. See feature 17's calibration
#: (docs/features/17-query-and-navigation-ui.md, "The adjudicator does not work
#: on this corpus"); `scripts/bench_prompt.py --dump-reply-edges` / `--relate`
#: repeat it as an instrument since wave 117.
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

#: What may be put to `relate` as a request's answer along a reply edge, though
#: it closes nothing by kind (wave 123, decided 21 November). "Die Vereinbarung
#: haben wir Ihnen heute zugesandt" is, by the vocabulary, an occurrence
#: reported for the record - `other` - and no kind in it means "I did what you
#: asked"; so a reply reporting the asked-for thing done could never close a
#: request. Both kinds are still what the model reaches for when unsure, which
#: is why they answer nothing *by kind*: the pair is a candidate, `possibly
#: answered`, until `relate` decides it. Requests only: deadlines and
#: commitments were not part of the decision.
REPLY_REPORTING_KINDS: dict[str, frozenset[str]] = {
    "request": frozenset({"other", "statement"}),
}

DERIVATION_REPLY = "reply-edge"
DERIVATION_HEURISTIC = "heuristic"
#: A candidate the model was asked about and confirmed.
DERIVATION_MODEL = "model"
#: A candidate the model was asked about and rejected. Kept as a row rather than
#: deleted: "we asked and the answer was no" is worth more than the absence of a
#: row, which is indistinguishable from never having asked.
DERIVATION_REJECTED = "rejected"

#: A payment that reports the money already paid closes itself (bug 119, RQ6;
#: decided 17 November): it stays an obligation, with outcome fulfilled, and no
#: relation row stands for it - nothing answered it, it says it is done. Named
#: as a derivation so every reader says how it closed the same way.
#: `closed_by_itself_sql` is its closing rule; neither tier pairs such a payment.
DERIVATION_PAID = "reported-paid"

#: Derivations that close an obligation. A `heuristic` candidate no longer does
#: (review RQ3, decided: unadjudicated candidates stop closing obligations): it
#: is a shared person and a date window, and on mail the owner is the shared
#: person of every pair. It is listed as *possibly answered* until `relate`
#: decides it. A rejected candidate never closed anything.
CLOSING_DERIVATIONS = (DERIVATION_REPLY, DERIVATION_MODEL)

#: How an answer discharged its obligation (review RQ2 and RW5, decided). A
#: refusal closes the obligation and is reported as refused, never as answered.
OUTCOME_RESPONDED = "responded"
OUTCOME_FULFILLED = "fulfilled"
OUTCOME_REFUSED = "refused"
OUTCOMES = (OUTCOME_RESPONDED, OUTCOME_FULFILLED, OUTCOME_REFUSED)

#: How far after an obligation a heuristic candidate may sit. Days, compared as
#: ISO text prefixes rather than parsed - a partial date ("2021-08") still sorts
#: correctly, and a date the model could not write readably is NULL and matches
#: nothing, which is the honest outcome.
HEURISTIC_WINDOW_DAYS = 90

#: At most this many candidates per unanswered obligation. Without a cap one
#: obligation in a busy month pairs with everything after it, and a hundred
#: candidates is not a stronger answer than three - it is no answer.
MAX_HEURISTIC_CANDIDATES = 3


def relation_outcome(
    *,
    derivation: str,
    answer_kind: str,
    verdict_outcome: str = "",
    decision_outcome: str = "",
) -> str:
    """How one relation discharged its obligation; '' when it closes nothing.

    The first source that has one (decided 16 November): `relate`'s verdict on
    the pair; then a `decision` answer's own yes or no (module 9) - a refusal
    is ``refused``, so a refusal inside a reply edge needs no `relate`; then
    the answering record's kind - a payment fulfils, anything else responded.
    A note's outcome outranks all of these, but a note is not a relation, so
    `query` applies that precedence.
    """
    if derivation not in CLOSING_DERIVATIONS:
        return ""
    if derivation == DERIVATION_MODEL and verdict_outcome in OUTCOMES:
        return verdict_outcome
    if answer_kind == "decision" and decision_outcome == stated.REFUSED:
        return OUTCOME_REFUSED
    return OUTCOME_FULFILLED if answer_kind == "payment" else OUTCOME_RESPONDED


# The closing rule as SQL, for every reader that counts open obligations: the
# summary `index` prints and `query --unanswered`. One copy, so the two cannot
# drift apart again (bug 132). ``event`` names the table or alias whose `id`,
# `unit_id`, `source_file` and `quote` are the obligation's.


def closed_by_relation_sql(event: str = "events") -> str:
    """True when a reply edge or a confirmed verdict closes the obligation."""
    derivations = ", ".join(f"'{d}'" for d in CLOSING_DERIVATIONS)
    return (
        "EXISTS (SELECT 1 FROM relations r "
        f"WHERE r.from_event = {event}.id AND r.derivation IN ({derivations}))"
    )


def closed_by_note_sql(event: str = "events") -> str:
    """True when a note on the obligation's quote states its outcome.

    A note written before the outcome field states none, and closes nothing
    (decided 16 November).
    """
    return (
        "EXISTS (SELECT 1 FROM annotations a "
        f"WHERE a.unit_id = {event}.unit_id AND a.source_file = {event}.source_file "
        f"AND a.quote = {event}.quote AND a.outcome <> '')"
    )


def closed_by_itself_sql(event: str = "events") -> str:
    """True when the obligation is a payment that reports itself paid (`DERIVATION_PAID`)."""
    return f"({event}.kind = 'payment' AND {event}.payment_state = '{stated.PAID}')"


def closes_itself(kind: str, payment_state: str) -> bool:
    """`closed_by_itself_sql` for one record already read."""
    return kind == "payment" and payment_state == stated.PAID


def possibly_answered_sql(event: str = "events") -> str:
    """True when a tier-2 candidate nobody has adjudicated points at an answer."""
    return (
        "EXISTS (SELECT 1 FROM relations r "
        f"WHERE r.from_event = {event}.id AND r.derivation = '{DERIVATION_HEURISTIC}')"
    )


@dataclass
class OpenCounts:
    """Obligations at `query --unanswered`'s default floor, by what closed them.

    Each obligation is counted once, in the first of: a note that states its
    outcome, a payment that reports itself paid, a reply edge, a confirmed
    verdict - the order `query` reads an outcome in. ``unanswered`` is what is
    left, and ``possibly_answered`` is the part of it with an undecided
    candidate beside it, still listed. ``quoted_copies`` are verified
    obligations that repeat an original in the archive; `query` lists the
    original instead, and so does this count.
    """

    verified: int = 0
    quoted_copies: int = 0
    by_note: int = 0
    by_itself: int = 0
    by_reply: int = 0
    by_model: int = 0
    unanswered: int = 0
    possibly_answered: int = 0


@dataclass
class RelationStats:
    """Counted per *obligation* and per *edge*, because they differ a lot.

    One obligation can collect three candidate edges, so an edge count read as
    an obligation count overstates how much of the corpus is accounted for -
    and, worse, hides how much of it rests on a guess. The per-obligation
    counts are the numbers that answer "how much of this can I trust", and
    they are what gets printed.

    Two sets of them. The first is over every obligation, whatever its grade.
    ``floor`` is over the ones `query --unanswered` starts from - verified, and
    not a quoted copy - closed by the same rule, so the summary's
    ``unanswered`` is the count that query lists (bug 132).
    """

    obligations: int = 0
    answered_by_reply: int = 0
    #: Confirmed by `relate` and not already answered by a reply edge.
    answered_by_model: int = 0
    #: Open, with a tier-2 candidate nobody has adjudicated beside it.
    possibly_answered: int = 0
    edges_reply: int = 0
    edges_candidate: int = 0
    confirmed_by_model: int = 0
    rejected_by_model: int = 0
    #: Stored verdicts whose kind/quote no longer match the records under
    #: those ordinals. Not applied, and counted so a reshuffle is visible.
    stale_verdicts: int = 0
    #: Pairs refused because the answer's speaker is the obligation's own
    #: (review RQ2): a requester's follow-up repeats a request, it does not
    #: answer it. Counted per pair considered, in either tier.
    same_speaker: int = 0
    #: The owner's addresses known to this build, and the people they resolved
    #: to, whom tier 2 does not count as a shared person (review RQ3).
    owner_addresses: int = 0
    owner_people: int = 0
    #: Obligations tier 2 could not open a window for: their unit has no date.
    no_window: int = 0
    #: Requests a reply reports done in an `other` or `statement`, paired as a
    #: candidate for `relate` rather than closed (`REPLY_REPORTING_KINDS`).
    reported_in_reply: int = 0
    #: Payments that report themselves paid, every grade: closed by
    #: themselves (bug 119), and paired by neither tier.
    closed_by_itself: int = 0
    #: Payments whose direction is stated, by the owner's side (`stated.py`).
    owner_payer: int = 0
    owner_payee: int = 0
    by_type: dict[str, int] = field(default_factory=dict)
    floor: OpenCounts = field(default_factory=OpenCounts)

    @property
    def total(self) -> int:
        return self.edges_reply + self.edges_candidate

    @property
    def answered(self) -> int:
        return self.answered_by_reply + self.answered_by_model

    @property
    def unanswered(self) -> int:
        return self.obligations - self.answered - self.closed_by_itself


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
    return {
        int(row[0]): row[1] or "" for row in conn.execute("SELECT id, date FROM units")
    }


def _events_by_unit(conn: sqlite3.Connection) -> dict[int, list[sqlite3.Row]]:
    grouped: dict[int, list[sqlite3.Row]] = {}
    for row in conn.execute(
        # The filed date (`index/dates.py`): one its quote contradicts opens no window.
        "SELECT id, unit_id, kind, date_filed AS date, ordinal, payment_state, "
        "decision_outcome FROM events ORDER BY unit_id, ordinal"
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


def _speakers(conn: sqlite3.Connection) -> dict[int, int]:
    """The one resolved person who said each event, where exactly one is known.

    From `record_roles`, resolved before relations are derived. An event with no
    speaker row, an unresolved one, or two different ones (a disputed role) is
    left out: unknown, which the speaker rule lets through, as `_may_answer`
    lets an undated pair through to the graph.
    """
    found: dict[int, set[int | None]] = {}
    for record_id, person_id in conn.execute(
        "SELECT record_id, person_id FROM record_roles "
        "WHERE record_kind = 'event' AND role = 'speaker'"
    ):
        found.setdefault(int(record_id), set()).add(
            None if person_id is None else int(person_id)
        )
    return {
        record_id: next(iter(people))
        for record_id, people in found.items()
        if len(people) == 1 and None not in people
    }


def _same_speaker(speakers: dict[int, int], obligation: int, answer: int) -> bool:
    """True only when both records resolve to the same person (review RQ2).

    The requester's own follow-up repeats a request; it does not answer it.
    Unknown on either side is not "the same", so the pair stays possible.
    """
    said = speakers.get(obligation)
    return said is not None and said == speakers.get(answer)


def _owner_people(conn: sqlite3.Connection, addresses: tuple[str, ...]) -> set[int]:
    """The people the owner's addresses resolved to in this build (review RQ3).

    Read from the address aliases the people model already resolved, compared
    by its own join key, so a `people.json` entry that gathers the owner's
    addresses into one person drops that one person.
    """
    from email_to_disk.index.people import normalise

    keys = sorted({normalise(a) for a in addresses if normalise(a)})
    if not keys:
        return set()
    marks = ",".join("?" * len(keys))
    return {
        int(row[0])
        for row in conn.execute(
            f"SELECT DISTINCT person_id FROM aliases WHERE kind = 'address' "
            f"AND normalised IN ({marks})",
            keys,
        )
    }


@dataclass
class _DatedAnswers:
    """One list of dated events, sorted by date, with the dates beside it for `bisect`."""

    dates: list[date] = field(default_factory=list)
    entries: list[tuple[int, int, date, sqlite3.Row]] = field(default_factory=list)


def _dated_answers(
    events: dict[int, list[sqlite3.Row]],
    people: dict[int, set[int]],
    chat_units: set[int],
) -> dict[tuple[int, str, bool], _DatedAnswers]:
    """Every dated event that could answer something, by ``(person, kind, in a chat)``.

    Built once, so tier 2 asks for the events inside one obligation's window
    instead of testing it against every unit. An entry is ``(unit_id, position
    in the unit's event list, date, row)``; sorting what a window returns by its
    first two puts the events back in the order the unit-by-unit walk took them.
    """
    answer_kinds = frozenset().union(*ANSWERING_KINDS.values())
    found: dict[tuple[int, str, bool], list[tuple[date, int, int, sqlite3.Row]]] = {}
    for unit_id in sorted(events):
        persons = people.get(unit_id)
        if not persons:
            continue
        in_chat = unit_id in chat_units
        for position, row in enumerate(events[unit_id]):
            if row["kind"] not in answer_kinds:
                continue
            when = _date_of(row["date"])
            if when is None:
                continue
            for person in persons:
                found.setdefault((person, row["kind"], in_chat), []).append(
                    (when, unit_id, position, row)
                )
    out: dict[tuple[int, str, bool], _DatedAnswers] = {}
    for key, items in found.items():
        items.sort(key=lambda item: (item[0], item[1], item[2]))
        out[key] = _DatedAnswers(
            dates=[item[0] for item in items],
            entries=[
                (unit_id, position, when, row) for when, unit_id, position, row in items
            ],
        )
    return out


def _window_end(start: date) -> date:
    try:
        return start + timedelta(days=HEURISTIC_WINDOW_DAYS)
    except OverflowError:
        return date.max


def _in_window(
    index: dict[tuple[int, str, bool], _DatedAnswers],
    *,
    shared_with: set[int],
    kinds: frozenset[str],
    chat_too: bool,
    start: date,
) -> list[tuple[int, int, date, sqlite3.Row]]:
    """The events of ``kinds`` a shared person was in, dated ``start`` to the window's end.

    In unit order, then the unit's own order: the order the cap is taken in.
    """
    end = _window_end(start)
    picked: dict[tuple[int, int], tuple[int, int, date, sqlite3.Row]] = {}
    for person in shared_with:
        for kind in kinds:
            for in_chat in (False, True) if chat_too else (False,):
                answers = index.get((person, kind, in_chat))
                if answers is None:
                    continue
                low = bisect_left(answers.dates, start)
                high = bisect_right(answers.dates, end)
                for entry in answers.entries[low:high]:
                    picked.setdefault((entry[0], entry[1]), entry)
    return [picked[key] for key in sorted(picked)]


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
    answer_kind: str,
    derivation: str,
    detail: str,
    decision_outcome: str = "",
) -> None:
    relation_type = OBLIGATION_KINDS[kind]
    conn.execute(
        """
        INSERT OR IGNORE INTO relations (from_event, to_event, type, derivation, detail, outcome)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            from_event,
            to_event,
            relation_type,
            derivation,
            detail,
            relation_outcome(
                derivation=derivation,
                answer_kind=answer_kind,
                decision_outcome=decision_outcome,
            ),
        ),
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
    # Imported here: tier 3 is built on this module and imports it at the top.
    from email_to_disk.index.adjudicate import verdict_holds_for

    rows = conn.execute(
        """
        SELECT r.id AS id, fu.path AS from_path, fe.ordinal AS from_ordinal,
               fe.kind AS from_kind, fe.quote AS from_quote,
               tu.path AS to_path, te.ordinal AS to_ordinal,
               te.kind AS to_kind, te.quote AS to_quote,
               te.decision_outcome AS to_decision_outcome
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
        outcome = relation_outcome(
            derivation=derivation,
            answer_kind=str(row["to_kind"] or ""),
            verdict_outcome=getattr(verdict, "outcome", ""),
            decision_outcome=str(row["to_decision_outcome"] or ""),
        )
        conn.execute(
            "UPDATE relations SET derivation = ?, detail = ?, outcome = ? WHERE id = ?",
            (derivation, verdict.reason[:300], outcome, row["id"]),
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
    placeholders = ",".join("?" * len(CLOSING_DERIVATIONS))
    stats.answered_by_reply = conn.execute(
        "SELECT count(DISTINCT from_event) FROM relations WHERE derivation = ?",
        (DERIVATION_REPLY,),
    ).fetchone()[0]
    answered_any = conn.execute(
        f"SELECT count(DISTINCT from_event) FROM relations WHERE derivation IN ({placeholders})",
        CLOSING_DERIVATIONS,
    ).fetchone()[0]
    stats.answered_by_model = answered_any - stats.answered_by_reply
    stats.possibly_answered = conn.execute(
        f"""
        SELECT count(DISTINCT from_event) FROM relations
        WHERE derivation = ? AND from_event NOT IN (
            SELECT from_event FROM relations WHERE derivation IN ({placeholders}))
        """,
        (DERIVATION_HEURISTIC, *CLOSING_DERIVATIONS),
    ).fetchone()[0]
    stats.edges_reply = conn.execute(
        "SELECT count(*) FROM relations WHERE derivation = ?", (DERIVATION_REPLY,)
    ).fetchone()[0]
    stats.edges_candidate = conn.execute(
        "SELECT count(*) FROM relations WHERE derivation IN (?, ?)",
        (DERIVATION_HEURISTIC, DERIVATION_MODEL),
    ).fetchone()[0]
    stats.closed_by_itself = conn.execute(
        f"SELECT count(*) FROM events WHERE {closed_by_itself_sql()}"
    ).fetchone()[0]
    stats.floor = count_open(conn)


def count_open(conn: sqlite3.Connection) -> OpenCounts:
    """Obligations at `query --unanswered`'s default floor, closed by its rule.

    The floor is `verified = 1` (feature 19's default grade) and not a quoted
    copy of an original the archive holds; the kinds are `OBLIGATION_KINDS`;
    hidden records are not in the `events` view. Kept beside the closing rule
    rather than in `query` so the summary `index` prints and the list `query`
    prints are two readings of one definition (bug 132).
    """
    kinds = sorted(OBLIGATION_KINDS)
    marks = ",".join("?" * len(kinds))
    copy = (
        "EXISTS (SELECT 1 FROM statements s WHERE s.record_kind = 'event' "
        "AND s.record_id = events.id AND s.duplicate_of IS NOT NULL)"
    )
    note = closed_by_note_sql()
    itself = closed_by_itself_sql()
    reply = (
        "EXISTS (SELECT 1 FROM relations r WHERE r.from_event = events.id "
        f"AND r.derivation = '{DERIVATION_REPLY}')"
    )
    closed = closed_by_relation_sql()
    row = conn.execute(
        f"""
        SELECT
            count(*),
            coalesce(sum({copy}), 0),
            coalesce(sum(NOT {copy} AND {note}), 0),
            coalesce(sum(NOT {copy} AND NOT {note} AND {itself}), 0),
            coalesce(sum(NOT {copy} AND NOT {note} AND NOT {itself} AND {reply}), 0),
            coalesce(sum(NOT {copy} AND NOT {note} AND NOT {itself} AND NOT {reply}
                         AND {closed}), 0),
            coalesce(sum(NOT {copy} AND NOT {note} AND NOT {itself} AND NOT {closed}), 0),
            coalesce(sum(NOT {copy} AND NOT {note} AND NOT {itself} AND NOT {closed}
                         AND {possibly_answered_sql()}), 0)
        FROM events
        WHERE kind IN ({marks}) AND verified = 1
        """,
        kinds,
    ).fetchone()
    total, copies, by_note, by_itself, by_reply, by_model, unanswered, possibly = (
        int(v) for v in row
    )
    return OpenCounts(
        verified=total - copies,
        quoted_copies=copies,
        by_note=by_note,
        by_itself=by_itself,
        by_reply=by_reply,
        by_model=by_model,
        unanswered=unanswered,
        possibly_answered=possibly,
    )


def derive_relations(
    conn: sqlite3.Connection,
    verdicts: dict | None = None,
    *,
    owner_addresses: tuple[str, ...] = (),
) -> RelationStats:
    """Link every obligation to what answered it, cheapest evidence first.

    ``owner_addresses`` are the archive owner's (`PipelineSettings.
    archive_owner_addresses`): the person they resolve to is on every mail, so
    tier 2 does not count them as a shared person. None known drops no one,
    and the summary says so. They also say which side of a payment the owner
    is on (`stated.mark_owner_side`), written before the tiers run.
    """
    conn.row_factory = sqlite3.Row
    stats = RelationStats()
    owners = _owner_people(conn, owner_addresses)
    stats.owner_addresses = len({a.casefold() for a in owner_addresses if a})
    stats.owner_people = len(owners)

    children = _reply_children(conn)
    events = _events_by_unit(conn)
    unit_dates = _unit_dates(conn)
    speakers = _speakers(conn)
    stats.owner_payer, stats.owner_payee = stated.mark_owner_side(conn, owners)
    obligations = [
        row
        for rows in events.values()
        for row in rows
        if row["kind"] in OBLIGATION_KINDS
    ]
    stats.obligations = len(obligations)
    # Still obligations, and counted as such; but a payment that reports itself
    # paid is closed by itself (bug 119), so neither tier looks for its answer
    # and `relate` is never asked about it.
    obligations = [
        row
        for row in obligations
        if not closes_itself(row["kind"], row["payment_state"])
    ]
    if not obligations:
        _count_outcomes(conn, stats)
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
        # The nearest record that only reports something done, kept in case
        # nothing answers by kind (`REPLY_REPORTING_KINDS`).
        reported: tuple | None = None
        stated_on = _date_of(unit_dates.get(int(obligation["unit_id"])))
        for unit_id, depth in _descendants(children, int(obligation["unit_id"])):
            for row in _answering(
                obligation["kind"],
                events.get(unit_id, []),
                {
                    kind: answers | REPLY_REPORTING_KINDS.get(kind, frozenset())
                    for kind, answers in REPLY_ANSWERING_KINDS.items()
                },
            ):
                if not _may_answer(stated_on, _date_of(row["date"])):
                    continue
                if _same_speaker(speakers, int(obligation["id"]), int(row["id"])):
                    stats.same_speaker += 1
                    continue
                key = (depth, row["date"] or "9999", int(row["id"]))
                if row["kind"] in REPLY_ANSWERING_KINDS.get(
                    obligation["kind"], frozenset()
                ):
                    if best is None or key < best[0]:
                        best = (key, row)
                elif reported is None or key < reported[0]:
                    reported = (key, row)
        if best is None and reported is not None:
            # Not answered: a candidate, as a tier-2 pair is, so `relate` is
            # asked about it and nothing closes until it confirms. Tier 2 still
            # runs for this obligation.
            _insert(
                conn,
                stats,
                from_event=int(obligation["id"]),
                to_event=int(reported[1]["id"]),
                kind=obligation["kind"],
                answer_kind=reported[1]["kind"],
                derivation=DERIVATION_HEURISTIC,
                detail=f"reply depth {reported[0][0]}, reported in a reply",
            )
            stats.reported_in_reply += 1
        if best is not None:
            _insert(
                conn,
                stats,
                from_event=int(obligation["id"]),
                to_event=int(best[1]["id"]),
                kind=obligation["kind"],
                answer_kind=best[1]["kind"],
                decision_outcome=best[1]["decision_outcome"] or "",
                derivation=DERIVATION_REPLY,
                detail=f"reply depth {best[0][0]}",
            )
            answered.add(int(obligation["id"]))
            stats.answered_by_reply += 1

    # Tier 2: only what tier 1 left. Same resolved person, complementary kind,
    # inside a bounded window afterwards - and capped, because an obligation in
    # a busy month otherwise pairs with everything that follows it.
    #
    # The owner is not a shared person (review RQ3): they are on every mail
    # they sent or received, so "both units name the owner" is true of every
    # pair and carries no information - the argument chat already won, below.
    # Removed from every unit's set rather than only from mail's, because the
    # chat-to-chat pairs are skipped anyway and a mail-to-chat pair that shares
    # only the owner shares nothing either.
    people = {
        unit_id: found - owners for unit_id, found in _people_by_unit(conn).items()
    }
    chat_units = _chat_units(conn)
    # Candidates come from a map by person, kind and date rather than from a
    # walk over every unit, which grew with obligations times units. Only the
    # events the walk's window test let through are returned, in the walk's
    # order, so the cap and the same-speaker count see what they saw before.
    dated_answers = _dated_answers(events, people, chat_units)
    for obligation in obligations:
        if int(obligation["id"]) in answered:
            continue
        # The window opens when the obligation was *stated* - its unit's date -
        # as tier 1's `_may_answer` and `adjudicate._gap_days` measure (review
        # RQ4). Opening it at the event date opened a deadline's window on the
        # day it falls due: the answer before it, which is what a deadline
        # asks for, was missed, and one up to 90 days late was accepted.
        start = _date_of(unit_dates.get(int(obligation["unit_id"])))
        if start is None:
            # A unit with no date gives no moment the obligation was stated.
            # The event date is not a substitute - for a deadline it is the
            # due date, the confusion this replaced - and inventing a window
            # would be the fabrication this project refuses. Counted, so the
            # obligations this tier never looked at are visible.
            stats.no_window += 1
            continue
        shared_with = people.get(int(obligation["unit_id"]), set())
        if not shared_with:
            continue
        own_unit = int(obligation["unit_id"])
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
        from_chat = own_unit in chat_units
        found = 0
        for unit_id, _position, when, row in _in_window(
            dated_answers,
            shared_with=shared_with,
            kinds=ANSWERING_KINDS.get(obligation["kind"], frozenset()),
            chat_too=not from_chat,
            start=start,
        ):
            if unit_id == own_unit:
                continue
            if _same_speaker(speakers, int(obligation["id"]), int(row["id"])):
                stats.same_speaker += 1
                continue
            _insert(
                conn,
                stats,
                from_event=int(obligation["id"]),
                to_event=int(row["id"]),
                kind=obligation["kind"],
                answer_kind=row["kind"],
                decision_outcome=row["decision_outcome"] or "",
                derivation=DERIVATION_HEURISTIC,
                detail=f"shared person, {(when - start).days}d after it was stated",
            )
            found += 1
            if found >= MAX_HEURISTIC_CANDIDATES:
                break

    # Tier 3's stored decisions, re-applied on every rebuild because tier 2
    # regenerates the candidates they were about.
    stats.confirmed_by_model, stats.rejected_by_model, stats.stale_verdicts = (
        apply_verdicts(conn, verdicts or {})
    )
    _count_outcomes(conn, stats)
    return stats
