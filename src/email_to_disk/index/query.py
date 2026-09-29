"""``query``: the four example queries, answered from the index, with no socket.

[Feature 17](../../../docs/features/17-query-and-navigation-ui.md) is written as
a UI, and its own analysis is the reason this is a command instead: three of the
four example queries are structured joins and only one clause anywhere needs
text matching, so "a search box over the corpus" gets the architecture backwards.
A terminal command answers all four today and opens nothing - no bind address,
no fail-closed gate to get wrong, no first network-facing surface. A UI over the
same tables stays possible and is no longer the cheapest way to ask a question.

**Every person query prints its own blind spot.** Feature 17's warning is that a
person query returning 6 of 11 documents *without saying so* is worse than none,
so any query that goes through the person model reports how many name mentions
in the corpus could not be resolved. The answer is incomplete either way; the
difference is whether the reader knows.

**Unverified records are shown, marked, not hidden — except on an absence
query.** A search reports what is present, and silently dropping records the
model produced would make the corpus look emptier than it is - the exact failure
[bug 39](../../../docs/bugs/analysis.md) was. `--verified-only` is one flag away.
`--unanswered` is the opposite kind of claim: it reports what is *missing*,
where an unconfirmed quote can invent a silence, so it defaults to verified
records only ([feature 19](../../../docs/features/19-absence-queries.md)).
`--grade` lowers that floor; `--as-of` marks the ones already past their date.

**Each absence question is asked alone.** `--unanswered`, `--says-attached` and
`--unresolved-people` are computed against three different denominators, and one
list of units printed under two sets of notes is a report nobody can read. Two of
them together is refused with a sentence saying why.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from email_to_disk.analysis.schema import (
    VerificationGrade,
    exclusive_after,
    grade_for,
    parse_date,
)
from email_to_disk.archive import time_frame
from email_to_disk.index.people import normalise
from email_to_disk.index.relations import OBLIGATION_KINDS
from email_to_disk.index.schema import index_zone


@dataclass(frozen=True)
class QuerySpec:
    """One question. Every field is a filter; empty means "do not filter"."""

    person: tuple[str, ...] = ()
    sender: tuple[str, ...] = ()
    recipient: tuple[str, ...] = ()
    text: str = ""
    kinds: tuple[str, ...] = ()
    since: str = ""
    until: str = ""
    source_kinds: tuple[str, ...] = ()
    registers: tuple[str, ...] = ()
    verified_only: bool = False
    unanswered: bool = False
    says_attached: bool = False
    unresolved_people: bool = False
    # Weakest grade an unanswered finding may rest on. Empty means verified —
    # the feature 19 default. Ignored unless `unanswered` is set.
    grade: str = ""
    as_of: str = ""
    near_miss_threshold: float = 0.8
    limit: int = 25
    #: Skip this many matched units before filling ``limit``. Paging, not a
    #: filter: ``matched_units`` is still the full count. Empty means 0.
    offset: int = 0

    @property
    def uses_people(self) -> bool:
        return bool(self.person or self.sender or self.recipient)

    @property
    def is_empty(self) -> bool:
        return not (
            self.person
            or self.sender
            or self.recipient
            or self.text
            or self.kinds
            or self.since
            or self.until
            or self.source_kinds
            or self.registers
            or self.unanswered
            or self.says_attached
            or self.unresolved_people
        )


@dataclass
class EventHit:
    date: str
    kind: str
    subtype: str
    description: str
    amount: float | None
    currency: str
    verified: bool
    source_file: str
    grade: str = ""
    uncertain_because: str = ""
    overdue: bool = False


@dataclass
class ParticipantHit:
    name: str
    address: str
    role: str


@dataclass
class UnitHit:
    path: str
    #: The declared zone's wall clock (``units.date``): its day is the filing day.
    date: str
    subject: str
    source_kind: str
    gist: str = ""
    conversation: str = ""
    #: The stamp as the unit recorded it, and how a reader is shown it: the
    #: declared zone's clock with the sender's own where it differs.
    date_original: str = ""
    date_shown: str = ""
    #: The sender's own clock, only where it differs (``2024-03-13 23:30 +00:00``).
    sent_as: str = ""
    events: list[EventHit] = field(default_factory=list)
    #: The span that claims a file came with this message. Set by
    #: `--says-attached`, which is a unit-level finding: no event asserts it.
    attachment_claim: str = ""
    participants: list[ParticipantHit] = field(default_factory=list)
    thread_mates: list[str] = field(default_factory=list)


@dataclass
class Coverage:
    """How much of the corpus a person query cannot reach, and why."""

    mentions: int = 0
    resolved: int = 0
    ambiguous: int = 0
    shared: int = 0
    unresolved: int = 0


@dataclass
class AttachmentAudit:
    """The denominator behind `--says-attached`, so the finding can be weighed.

    `unknown` is the number of units that recorded no attachments list at all.
    They are not findings and not counted as clean: the question cannot be put
    to them.
    """

    recorded: int = 0
    claiming: int = 0
    findings: int = 0
    unknown: int = 0


@dataclass
class QueryResult:
    units: list[UnitHit] = field(default_factory=list)
    matched_units: int = 0
    shown_units: int = 0
    matched_events: int = 0
    coverage: Coverage = field(default_factory=Coverage)
    notes: list[str] = field(default_factory=list)
    uncertain: int = 0
    overdue: int = 0
    off_channel: int = 0
    attachments: AttachmentAudit = field(default_factory=AttachmentAudit)


def _people_for(conn: sqlite3.Connection, value: str) -> list[int]:
    rows = conn.execute(
        "SELECT DISTINCT person_id FROM aliases WHERE normalised = ?", (normalise(value),)
    ).fetchall()
    return [int(r[0]) for r in rows]


def _topic_kind_for(conn: sqlite3.Connection, value: str) -> str:
    """Collective kind from people.json beside this index, or empty."""
    import json
    from pathlib import Path

    from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
    from email_to_disk.index.people_edit import topic_kind

    row = conn.execute("PRAGMA database_list").fetchone()
    file = str(row[2] if row else "")
    if not file:
        return ""
    path = Path(file).resolve().parent / MANUAL_PEOPLE_FILENAME
    if not path.is_file():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    return topic_kind(data, value)


def _units_for_person(
    conn: sqlite3.Connection, value: str, notes: list[str]
) -> set[int]:
    """Units where this person is mentioned, resolved if possible, literally if not."""
    from email_to_disk.index.people_edit import TOPIC_LABELS

    topic = _topic_kind_for(conn, value)
    row = conn.execute(
        "SELECT value, owners, domain FROM shared_names WHERE normalised = ?", (normalise(value),)
    ).fetchone()
    if row is not None and not topic:
        where = f" all on {row[2]}" if row[2] else ""
        notes.append(
            f"'{value}' is a display name on {row[1]} different addresses{where}. "
            "Units below mention that string; people on those messages are listed "
            "as participants."
        )

    units: set[int] = set()
    people = _people_for(conn, value)
    if people:
        placeholders = ",".join("?" * len(people))
        rows = conn.execute(
            f"SELECT DISTINCT unit_id FROM mentions WHERE person_id IN ({placeholders})",
            people,
        ).fetchall()
        units.update(int(r[0]) for r in rows)
        if not topic and len(people) > 1:
            notes.append(
                f"'{value}' names {len(people)} people in this archive; "
                "all of them are included. Use an address to pick one."
            )
        if not topic:
            return units

    # A collective, or a string that is not a known alias. Mentions of that
    # spelling still name the units; people on those messages are participants.
    rows = conn.execute(
        "SELECT DISTINCT unit_id FROM mentions WHERE normalised = ?", (normalise(value),)
    ).fetchall()
    units.update(int(r[0]) for r in rows)
    if topic:
        label = TOPIC_LABELS.get(topic, topic)
        notes.append(
            f"'{value}' is a {label} in people.json, not a person. "
            f"Matched {len(units)} unit(s) that mention it; people on those "
            "messages are listed as participants."
        )
    elif not people and rows:
        notes.append(
            f"'{value}' is not a resolved person; matched {len(rows)} unit(s) "
            "on the literal string only. `people.json` can merge it."
        )
    return units


def _units_for_role(conn: sqlite3.Connection, value: str, role: str) -> set[int]:
    """Units where someone in this role matches, by address, by name, or by person."""
    key = normalise(value)
    rows = conn.execute(
        """
        SELECT DISTINCT p.unit_id
        FROM participants p
        LEFT JOIN mentions m ON m.participant_id = p.id
        LEFT JOIN aliases a ON a.person_id = m.person_id
        WHERE p.role = ?
          AND (lower(p.address) = ? OR lower(p.name) = ? OR a.normalised = ?)
        """,
        (role, key, key, key),
    ).fetchall()
    return {int(r[0]) for r in rows}


def _fts_phrase(text: str) -> str:
    """A literal phrase FTS5 will accept, whatever punctuation the user typed."""
    return '"' + text.replace('"', '""') + '"'


def _units_for_text(conn: sqlite3.Connection, text: str, notes: list[str]) -> set[int]:
    has_fts = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE name = 'fts'"
    ).fetchone()[0]
    if has_fts:
        rows = conn.execute(
            "SELECT DISTINCT unit_id FROM fts WHERE fts MATCH ?", (_fts_phrase(text),)
        ).fetchall()
        return {int(r[0]) for r in rows}

    notes.append("No FTS5 in this SQLite: text matched with LIKE, which is slower.")
    like = f"%{text}%"
    rows = conn.execute(
        """
        SELECT DISTINCT unit_id FROM events WHERE description LIKE ? OR quote LIKE ?
        UNION SELECT id FROM units WHERE subject LIKE ? OR gist LIKE ?
        """,
        (like, like, like, like),
    ).fetchall()
    return {int(r[0]) for r in rows}


def _event_clauses(spec: QuerySpec, *, exclude_annotated: bool = True) -> tuple[str, list]:
    """The event-level filters, shared by selection and by what gets displayed."""
    clauses: list[str] = []
    params: list = []
    if spec.kinds:
        clauses.append(f"kind IN ({','.join('?' * len(spec.kinds))})")
        params.extend(spec.kinds)
    if spec.since:
        # A partial date sorts correctly against a full one as text ("2021-08" <
        # "2021-08-11"), which is what ISO 8601 is for. An event whose date the
        # model could not produce has NULL here and is excluded by any date
        # filter - not silently: see the note added in `search`.
        clauses.append("date >= ?")
        params.append(spec.since)
    if spec.until:
        # ``date <= "2024-12"`` excludes December: a full day sorts *after* the
        # prefix. Cut at the start of the next period so the named one is in.
        bound = exclusive_after(spec.until)
        if bound is None:
            clauses.append("date <= ?")
            params.append(spec.until)
        else:
            clauses.append("date < ?")
            params.append(bound)
    if spec.verified_only:
        clauses.append("verified = 1")
    if spec.unanswered:
        # An obligation with no outgoing edge. Restricted to the four kinds that
        # create an expectation, for feature 19's reason: nobody owes a reply to
        # a statement.
        kinds = ",".join("?" * len(OBLIGATION_KINDS))
        clauses.append(
            f"kind IN ({kinds}) AND id NOT IN ("
            "SELECT from_event FROM relations WHERE derivation <> 'rejected')"
        )
        params.extend(sorted(OBLIGATION_KINDS))
        grade_sql, grade_params = _minimum_grade_clause(spec)
        if grade_sql:
            clauses.append(grade_sql)
            params.extend(grade_params)
        if exclude_annotated:
            clauses.append(
                "NOT EXISTS ("
                "SELECT 1 FROM annotations a "
                "WHERE a.unit_id = events.unit_id "
                "AND a.source_file = events.source_file "
                "AND a.quote = events.quote)"
            )
    return (" AND ".join(clauses), params)


def _count_off_channel(conn: sqlite3.Connection, spec: QuerySpec) -> int:
    """Obligations at this grade floor that a human note closed."""
    where, params = _event_clauses(spec, exclude_annotated=False)
    if not where:
        return 0
    row = conn.execute(
        f"SELECT count(*) FROM events WHERE {where} AND EXISTS ("
        "SELECT 1 FROM annotations a "
        "WHERE a.unit_id = events.unit_id "
        "AND a.source_file = events.source_file "
        "AND a.quote = events.quote)",
        params,
    ).fetchone()
    return int(row[0])


def _minimum_grade_clause(spec: QuerySpec) -> tuple[str, list]:
    """SQL for feature 19's floor: a finding may not rest on a weaker grade.

    Empty `--grade` is verified. An unrecognised string coerces to verified
    rather than widening the alarm.

    The near-miss floor is `grade_for` written as SQL, and has to stay exactly
    that or the rows admitted here and the grade printed on them disagree: a
    `near-miss` reason grades near-miss at any overlap (audit RV1), and the
    index stores the reason in `events.verification_reason`.
    """
    from email_to_disk.analysis.schema import NEAR_MISS_REASON

    minimum = VerificationGrade.coerce(spec.grade or "verified")
    if minimum is VerificationGrade.VERIFIED:
        return "verified = 1", []
    if minimum is VerificationGrade.NEAR_MISS:
        return (
            "(verified = 1 OR overlap >= ? OR verification_reason = ?)",
            [spec.near_miss_threshold, NEAR_MISS_REASON],
        )
    return "", []


def _is_overdue(date: str, as_of: str) -> bool:
    """True only when both dates are readable and the record's date is already past.

    Cannot-tell is not overdue: an unparseable `--as-of` marks nothing rather
    than everything, and an unreadable event date is excluded rather than guessed.
    """
    now = parse_date(as_of)
    if now is None:
        return False
    stamp = parse_date(date)
    return stamp is not None and stamp[:3] < now[:3]


def _units_for_events(conn: sqlite3.Connection, spec: QuerySpec) -> set[int] | None:
    where, params = _event_clauses(spec)
    if not where:
        return None
    rows = conn.execute(f"SELECT DISTINCT unit_id FROM events WHERE {where}", params).fetchall()
    return {int(r[0]) for r in rows}


def _units_for_source_kinds(conn: sqlite3.Connection, kinds: tuple[str, ...]) -> set[int]:
    rows = conn.execute(
        f"SELECT id FROM units WHERE source_kind IN ({','.join('?' * len(kinds))})", kinds
    ).fetchall()
    return {int(r[0]) for r in rows}


def _units_for_registers(conn: sqlite3.Connection, registers: tuple[str, ...]) -> set[int]:
    rows = conn.execute(
        f"SELECT id FROM units WHERE register IN ({','.join('?' * len(registers))})",
        registers,
    ).fetchall()
    return {int(r[0]) for r in rows}


def _units_says_attached(conn: sqlite3.Connection) -> set[int]:
    """Units whose text claims a file that acquisition recorded none of.

    Two recorded facts compared, and the comparison is only possible where both
    exist: a NULL `attachment_count` is excluded here and counted in the audit.
    """
    rows = conn.execute(
        "SELECT id FROM units WHERE claims_attachment = 1 AND attachment_count = 0"
    ).fetchall()
    return {int(r[0]) for r in rows}


def _attachment_audit(conn: sqlite3.Connection) -> AttachmentAudit:
    row = conn.execute(
        """
        SELECT
            sum(attachment_count IS NOT NULL),
            sum(attachment_count IS NOT NULL AND claims_attachment = 1),
            sum(attachment_count = 0 AND claims_attachment = 1),
            sum(attachment_count IS NULL)
        FROM units
        """
    ).fetchone()
    return AttachmentAudit(*(int(value or 0) for value in row))


def _note_attachment_denominator(result: QueryResult) -> None:
    """What "says attached, nothing attached" is computed against, every time."""
    audit = result.attachments
    result.notes.append(
        f"{audit.recorded} unit(s) recorded an attachments list; {audit.claiming} of "
        f"those claim an attachment in the body or subject; {audit.findings} of those "
        "recorded no filename at all."
    )
    if audit.unknown:
        result.notes.append(
            f"{audit.unknown} unit(s) record no attachments list, so they cannot answer "
            "the question either way and are excluded - chat units and imported "
            "documents record `documents` instead."
        )
    result.notes.append(
        "The claim is matched lexically, not by a model, and this is the comparison "
        "rather than a judgement: the words may refer to a file sent with an earlier "
        "message in the thread."
    )


def coverage(conn: sqlite3.Connection) -> Coverage:
    rows = dict(
        conn.execute("SELECT resolution, count(*) FROM mentions GROUP BY resolution").fetchall()
    )
    resolved = sum(
        v for k, v in rows.items() if k in {"address", "name", "manual", "conversation"}
    )
    return Coverage(
        mentions=sum(rows.values()),
        resolved=resolved,
        ambiguous=rows.get("ambiguous", 0),
        shared=rows.get("shared", 0),
        unresolved=rows.get("unknown", 0),
    )


def _note_absence_denominator(conn: sqlite3.Connection, result: QueryResult) -> None:
    """Say what an absence answer is computed *against*, every time.

    A gap in the archive is not silence. An obligation answered in a unit that
    was never analysed is reported here as unanswered, and an answer reached
    only through a person the model could not resolve is invisible to the
    heuristic tier. Both are stated rather than left for the reader to assume
    they do not apply - which is the same refusal
    [feature 19](../../../docs/features/19-absence-queries.md) is built on.
    """
    missing = conn.execute(
        "SELECT count(*) FROM units WHERE analysis_state <> 'analysed'"
    ).fetchone()[0]
    if missing:
        result.notes.append(
            f"{missing} unit(s) carry no analysis. An obligation answered in one of "
            "them is reported here as unanswered."
        )
    coverage_now = result.coverage
    if coverage_now.mentions and coverage_now.resolved < coverage_now.mentions:
        share = 100.0 * coverage_now.resolved / coverage_now.mentions
        result.notes.append(
            f"{share:.0f}% of name mentions resolve to a person; the candidate tier "
            "cannot follow an answer through the rest."
        )
    heuristics = conn.execute(
        "SELECT count(*) FROM relations WHERE derivation = 'heuristic'"
    ).fetchone()[0]
    if heuristics:
        result.notes.append(
            f"{heuristics} obligation(s) were closed by an *unadjudicated* candidate edge "
            "rather than a reply edge, and are therefore not listed here. They are guesses; "
            "`relate` asks the model about them."
        )
    rejected = conn.execute(
        "SELECT count(*) FROM relations WHERE derivation = 'rejected'"
    ).fetchone()[0]
    if rejected:
        result.notes.append(
            f"{rejected} candidate edge(s) were adjudicated and rejected, so the "
            "obligations they pointed at are listed here as unanswered."
        )


def thread_mates(conn: sqlite3.Connection, unit_path: str) -> list[str]:
    """Other unit paths sharing a reply chain with ``unit_path``.

    Walks only ``threads.parent_unit_id`` / ``threads.unit_id``: the parent,
    the children, and anything reachable through those edges. No subject
    matching and no invented links. Returns [] when the unit is missing from
    the index, when ``threads`` is absent, or when the unit sits alone.
    """
    try:
        row = conn.execute(
            "SELECT id FROM units WHERE path = ?", (unit_path,)
        ).fetchone()
    except sqlite3.OperationalError:
        return []
    if row is None:
        return []
    uid = int(row[0] if not isinstance(row, sqlite3.Row) else row["id"])

    try:
        edges = conn.execute(
            "SELECT unit_id, parent_unit_id FROM threads "
            "WHERE parent_unit_id IS NOT NULL"
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    children: dict[int, list[int]] = {}
    parent_of: dict[int, int] = {}
    for child, parent in edges:
        child_id, parent_id = int(child), int(parent)
        children.setdefault(parent_id, []).append(child_id)
        parent_of[child_id] = parent_id

    seen = {uid}
    cursor = uid
    while cursor in parent_of:
        cursor = parent_of[cursor]
        if cursor in seen:
            break
        seen.add(cursor)

    component = {cursor}
    stack = [cursor]
    while stack:
        node = stack.pop()
        for child in children.get(node, ()):
            if child not in component:
                component.add(child)
                stack.append(child)

    component.discard(uid)
    if not component:
        return []
    placeholders = ",".join("?" * len(component))
    paths = conn.execute(
        f"SELECT path FROM units WHERE id IN ({placeholders}) ORDER BY path",
        sorted(component),
    ).fetchall()
    return [str(r[0] if not isinstance(r, sqlite3.Row) else r["path"]) for r in paths]


def _participants_for_unit(
    conn: sqlite3.Connection, unit_id: int
) -> list[ParticipantHit]:
    rows = conn.execute(
        "SELECT name, address, role FROM participants WHERE unit_id = ? ORDER BY id",
        (unit_id,),
    ).fetchall()
    hits: list[ParticipantHit] = []
    for row in rows:
        if isinstance(row, sqlite3.Row):
            hits.append(
                ParticipantHit(
                    name=row["name"] or "",
                    address=row["address"] or "",
                    role=row["role"] or "",
                )
            )
        else:
            hits.append(
                ParticipantHit(
                    name=row[0] or "",
                    address=row[1] or "",
                    role=row[2] or "",
                )
            )
    return hits


def search(conn: sqlite3.Connection, spec: QuerySpec) -> QueryResult:
    """Every unit matching every filter, with the events that matched inside it.

    Filters intersect rather than union: adding a term narrows. Each predicate
    produces a set of unit ids and they are intersected in Python, because at
    this corpus size the sets are small and a five-way join built by string
    concatenation is the thing that goes subtly wrong in a year.
    """
    conn.row_factory = sqlite3.Row
    result = QueryResult(coverage=coverage(conn))

    selections: list[set[int]] = []
    for value in spec.person:
        selections.append(_units_for_person(conn, value, result.notes))
    for value in spec.sender:
        selections.append(_units_for_role(conn, value, "sender"))
    for value in spec.recipient:
        selections.append(_units_for_role(conn, value, "recipient"))
    if spec.text:
        selections.append(_units_for_text(conn, spec.text, result.notes))
    if spec.source_kinds:
        selections.append(_units_for_source_kinds(conn, spec.source_kinds))
    if spec.registers:
        selections.append(_units_for_registers(conn, spec.registers))
    if spec.says_attached:
        result.attachments = _attachment_audit(conn)
        _note_attachment_denominator(result)
        selections.append(_units_says_attached(conn))
    from_events = _units_for_events(conn, spec)
    if from_events is not None:
        selections.append(from_events)

    if selections:
        matched = set.intersection(*selections)
    else:
        matched = {int(r[0]) for r in conn.execute("SELECT id FROM units").fetchall()}

    if spec.unanswered:
        _note_absence_denominator(conn, result)
        result.off_channel = _count_off_channel(conn, spec)
        if result.off_channel:
            result.notes.append(
                f"{result.off_channel} obligation(s) were closed by an off-channel "
                "note and are therefore not listed here."
            )
    elif spec.grade or spec.as_of:
        result.notes.append(
            "--grade and --as-of apply to --unanswered; this query did not filter by them."
        )

    if spec.unanswered and spec.as_of and parse_date(spec.as_of) is None:
        result.notes.append(
            f"--as-of {spec.as_of!r} is not a readable date, so nothing was marked overdue."
        )

    if (spec.since or spec.until) and not spec.verified_only:
        undated = conn.execute("SELECT count(*) FROM events WHERE date IS NULL").fetchone()[0]
        if undated:
            result.notes.append(
                f"{undated} event(s) in the archive carry no readable date and "
                "cannot match a date filter."
            )

    result.matched_units = len(matched)
    if not matched:
        return result

    # Newest first by the instant, not by the digits of each sender's clock
    # (DECISIONS #32); a unit with no readable time still comes last.
    order = conn.execute(
        f"""
        SELECT id, path, date, date_original, subject, source_kind, gist, conversation,
               attachment_claim FROM units
        WHERE id IN ({','.join('?' * len(matched))})
        ORDER BY COALESCE(instant, '') DESC, path DESC
        """,
        sorted(matched),
    ).fetchall()
    zone = index_zone(conn)

    where, params = _event_clauses(spec)
    uncertain_by_unit: dict[int, str] = {}
    if spec.unanswered:
        uncertain_by_unit = {
            int(uid): reason
            for uid, reason in conn.execute(
                "SELECT unit_id, uncertain_because FROM threads WHERE uncertain_because <> ''"
            )
        }
    offset = spec.offset if spec.offset > 0 else 0
    position = -1
    for row in order:
        position += 1
        events = conn.execute(
            "SELECT * FROM events WHERE unit_id = ?"
            + (f" AND {where}" if where else "")
            + " ORDER BY COALESCE(date, ''), ordinal",
            [row["id"], *params],
        ).fetchall()
        hits: list[EventHit] = []
        for e in events:
            hit = EventHit(
                date=e["date"] or "",
                kind=e["kind"],
                subtype=e["subtype"],
                description=e["description"],
                amount=e["amount"],
                currency=e["currency"],
                verified=bool(e["verified"]),
                source_file=e["source_file"],
                grade=grade_for(
                    bool(e["verified"]),
                    float(e["overlap"]),
                    spec.near_miss_threshold,
                    verification_reason=e["verification_reason"],
                ).value,
                uncertain_because=uncertain_by_unit.get(int(row["id"]), ""),
                overdue=spec.unanswered and _is_overdue(e["date"] or "", spec.as_of),
            )
            if hit.uncertain_because:
                result.uncertain += 1
            if hit.overdue:
                result.overdue += 1
            hits.append(hit)
        result.matched_events += len(hits)
        if position < offset:
            continue
        if len(result.units) < spec.limit:
            unit_id = int(row["id"])
            original = row["date_original"] or ""
            result.units.append(
                UnitHit(
                    path=row["path"],
                    date=row["date"] or "",
                    subject=row["subject"] or "",
                    source_kind=row["source_kind"],
                    gist=row["gist"] or "",
                    conversation=row["conversation"] or "",
                    date_original=original,
                    date_shown=time_frame.shown(original, zone) if original else "",
                    sent_as=_sent_as(original, zone),
                    events=hits,
                    attachment_claim=(
                        row["attachment_claim"] if spec.says_attached else ""
                    ),
                    participants=_participants_for_unit(conn, unit_id),
                    thread_mates=thread_mates(conn, row["path"]),
                )
            )
    result.shown_units = len(result.units)
    return result


def _sent_as(original: str, zone: str) -> str:
    """The sender's own clock, to the minute, only where it differs from the zone's."""
    if not original or not time_frame.stated_offset_differs(original, zone):
        return ""
    moment = time_frame.parse(original, zone)
    if moment is None:
        return ""
    return f"{moment:%Y-%m-%d %H:%M} {time_frame.offset_text(moment)}"


def _amount(hit: EventHit) -> str:
    if hit.amount is None:
        return ""
    return f"{hit.currency} {hit.amount:,.2f}".strip()


def render_text(result: QueryResult, spec: QuerySpec, width: int = 96) -> str:
    if not result.matched_units:
        if spec.unanswered:
            grade = VerificationGrade.coerce(spec.grade or "verified").value
            lines = [
                f"Nothing matched at grade {grade}.",
                "(Nothing here means nothing at this grade went unanswered - "
                "lower --grade to include records whose quote could not be confirmed.)",
            ]
        elif spec.says_attached:
            lines = [
                "Nothing matched.",
                "(Nothing here means no unit that recorded an attachments list claims "
                "an attachment the list does not hold.)",
            ]
        else:
            lines = ["Nothing matched."]
        return "\n".join(lines + [""] + [f"note: {n}" for n in result.notes]).rstrip()

    lines: list[str] = []
    for unit in result.units:
        head = f"{unit.date[:10] or '(undated)':<12} {unit.source_kind:<9} {unit.path}"
        lines.append(head)
        if unit.sent_as:
            # The day above is the archive's; this is what the message itself said.
            lines.append(f"             sent {unit.sent_as} by the sender's clock")
        if unit.subject:
            lines.append(f"             {unit.subject[:width - 13]}")
        if unit.attachment_claim:
            lines.append(f"             claims: \"{unit.attachment_claim}\" - nothing recorded")
        for hit in unit.events:
            # An unverified record is shown and marked. Dropping it would make
            # the corpus look emptier than it is.
            mark = " " if hit.verified else "~"
            label = hit.subtype if hit.kind == "other" and hit.subtype else hit.kind
            money = _amount(hit)
            body = f"{hit.description} ({money})" if money else hit.description
            extra = ""
            if spec.unanswered:
                if hit.uncertain_because:
                    extra += "  ⚠️ uncertain"
                if hit.overdue:
                    extra += "  ⏰ overdue"
            lines.append(
                f"  {mark} {hit.date[:10] or '?':<10} {label:<11} {body[:width - 28]}{extra}"
            )
            if spec.unanswered and hit.uncertain_because:
                lines.append(f"             {hit.uncertain_because}")
        lines.append("")

    summary = f"{result.matched_units} unit(s) matched"
    if result.shown_units < result.matched_units:
        paging = f"--limit {spec.limit}"
        if spec.offset:
            paging += f", --offset {spec.offset}"
        summary += f", {result.shown_units} shown ({paging})"
    summary += f" · {result.matched_events} record(s)"
    lines.append(summary)
    if spec.says_attached:
        audit = result.attachments
        lines.append(
            f"Of {audit.recorded} unit(s) that recorded an attachments list, "
            f"{audit.findings} unit(s) claim a file the list does not hold "
            f"({audit.unknown} more recorded no list and cannot say)."
        )
    if spec.unanswered and spec.as_of:
        lines.append(
            f"Of those, already past their own date as of {spec.as_of}: {result.overdue}"
        )
    if spec.unanswered and result.uncertain:
        lines.append(
            f"{result.uncertain} marked uncertain because the thread graph is incomplete."
        )
    if any(not hit.verified for unit in result.units for hit in unit.events):
        lines.append("~ marks a record whose quote did not verify. --verified-only excludes them.")

    if spec.uses_people:
        c = result.coverage
        share = 100.0 * c.resolved / c.mentions if c.mentions else 0.0
        lines.append(
            f"People: {c.resolved} of {c.mentions} name mentions resolved ({share:.1f}%); "
            f"{c.ambiguous} ambiguous, {c.shared} naming an organisation or role, "
            f"{c.unresolved} unresolved and unreachable by this query."
        )
    for note in result.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines).rstrip()


def render_json(result: QueryResult, spec: QuerySpec) -> dict:
    payload = {
        "matched_units": result.matched_units,
        "shown_units": result.shown_units,
        "matched_records": result.matched_events,
        "offset": spec.offset if spec.offset > 0 else 0,
        "limit": spec.limit,
        "uncertain": result.uncertain,
        "overdue": {"as_of": spec.as_of, "total": result.overdue},
        "people_coverage": {
            "mentions": result.coverage.mentions,
            "resolved": result.coverage.resolved,
            "ambiguous": result.coverage.ambiguous,
            "shared": result.coverage.shared,
            "unresolved": result.coverage.unresolved,
        },
        "notes": list(result.notes),
        "units": [
            {
                "path": unit.path,
                "date": unit.date,
                "date_original": unit.date_original,
                "date_shown": unit.date_shown,
                "subject": unit.subject,
                "source_kind": unit.source_kind,
                "gist": unit.gist,
                "conversation": unit.conversation,
                "attachment_claim": unit.attachment_claim,
                "participants": [
                    {
                        "name": person.name,
                        "address": person.address,
                        "role": person.role,
                    }
                    for person in unit.participants
                ],
                "thread_mates": list(unit.thread_mates),
                "records": [
                    {
                        "date": hit.date,
                        "kind": hit.kind,
                        "subtype": hit.subtype,
                        "description": hit.description,
                        "amount": hit.amount,
                        "currency": hit.currency,
                        "verified": hit.verified,
                        "grade": hit.grade,
                        "source": hit.source_file,
                        "uncertain_because": hit.uncertain_because,
                        "overdue": hit.overdue,
                    }
                    for hit in unit.events
                ],
            }
            for unit in result.units
        ],
    }
    if spec.unanswered:
        payload["minimum_grade"] = VerificationGrade.coerce(spec.grade or "verified").value
        payload["off_channel"] = result.off_channel
    if spec.says_attached:
        payload["says_attached"] = {
            "units_with_a_recorded_list": result.attachments.recorded,
            "claiming": result.attachments.claiming,
            "findings": result.attachments.findings,
            "unknown": result.attachments.unknown,
        }
    return payload


@dataclass
class UnresolvedGroup:
    """One string the person model could not reach, and why it could not."""

    value: str
    normalised: str
    resolution: str
    mentions: int


@dataclass
class UnresolvedPeople:
    groups: list[UnresolvedGroup] = field(default_factory=list)
    total_groups: int = 0
    shared_mentions: int = 0
    shared_names: int = 0
    notes: list[str] = field(default_factory=list)


def unresolved_people(conn: sqlite3.Connection, spec: QuerySpec) -> UnresolvedPeople:
    """Which strings a person query cannot reach - the names behind the count.

    `index` prints how many mentions went unresolved and never which, because a
    build report is not the place a name belongs. The count alone cannot tell you
    what to do with it: unreachable mentions are either merge-shaped (one actor
    written two ways, which `people.json` can settle by hand) or not people at
    all. So the strings are listed here, where an operator asked for them.

    `shared` is left out on purpose. Those strings name an organisation or a role
    - the demotion `shared_names` records - and merging one into `people.json` as
    a person would write down something untrue. They are counted and explained
    instead of listed as candidates.
    """
    conn.row_factory = sqlite3.Row
    spellings = conn.execute(
        """
        SELECT normalised, resolution, value, count(*) AS mentions
        FROM mentions
        WHERE resolution IN ('unknown', 'ambiguous') AND normalised <> ''
        GROUP BY normalised, resolution, value
        """
    ).fetchall()

    totals: dict[tuple[str, str], int] = {}
    # (count, spelling) per group, so the representative is the commonest
    # spelling with ties broken alphabetically rather than by row order.
    written: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for row in spellings:
        key = (row["normalised"], row["resolution"])
        totals[key] = totals.get(key, 0) + int(row["mentions"])
        written.setdefault(key, []).append((int(row["mentions"]), row["value"]))

    groups = [
        UnresolvedGroup(
            value=sorted(written[key], key=lambda pair: (-pair[0], pair[1]))[0][1],
            normalised=key[0],
            resolution=key[1],
            mentions=count,
        )
        for key, count in totals.items()
    ]
    groups.sort(key=lambda g: (-g.mentions, g.value))

    listing = UnresolvedPeople(total_groups=len(groups))
    listing.groups = groups[: spec.limit] if spec.limit > 0 else groups

    shared = conn.execute(
        "SELECT count(*), count(DISTINCT normalised) FROM mentions WHERE resolution = 'shared'"
    ).fetchone()
    listing.shared_mentions, listing.shared_names = int(shared[0]), int(shared[1])
    if listing.shared_mentions:
        listing.notes.append(
            f"{listing.shared_mentions} mention(s) of {listing.shared_names} further "
            "string(s) resolve to `shared`: they are display names on enough different "
            "addresses to name an organisation or a role. They are not listed, because "
            "merging one as a person would record something untrue - query one of its "
            "addresses instead."
        )
    listing.notes.append(
        "Nothing was written. Draft stubs with `corpus people --draft`, revise, "
        "then rebuild with `corpus index`."
    )
    return listing


def render_unresolved_text(listing: UnresolvedPeople, spec: QuerySpec) -> str:
    if not listing.total_groups:
        lines = ["Every name mention in this index resolves to a person."]
        return "\n".join(lines + [""] + [f"note: {n}" for n in listing.notes]).rstrip()

    lines = [f"{'mentions':>8}  {'reason':<10} string"]
    for group in listing.groups:
        lines.append(f"{group.mentions:>8}  {group.resolution:<10} {group.value}")
    lines.append("")
    summary = f"{listing.total_groups} unresolved string(s)"
    if len(listing.groups) < listing.total_groups:
        summary += f", {len(listing.groups)} shown (--limit {spec.limit})"
    lines.append(summary)
    for note in listing.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines).rstrip()


def render_unresolved_json(listing: UnresolvedPeople) -> dict:
    return {
        "groups": listing.total_groups,
        "shared_excluded": {
            "mentions": listing.shared_mentions,
            "strings": listing.shared_names,
        },
        "unresolved": [
            {
                "value": group.value,
                "normalised": group.normalised,
                "resolution": group.resolution,
                "mentions": group.mentions,
            }
            for group in listing.groups
        ],
        "notes": list(listing.notes),
    }


#: The three flags that each answer a different absence question, with a
#: different denominator. Combining two would print one set of units under both
#: sets of notes, and the reader would have no way to tell which number belonged
#: to which question.
_ABSENCE_FLAGS = ("unanswered", "says_attached", "unresolved_people")


def combination_refusal(spec: QuerySpec) -> str:
    """Why this invocation is two questions, or '' when it is one."""
    asked = [name for name in _ABSENCE_FLAGS if getattr(spec, name)]
    if len(asked) < 2:
        return ""
    flags = " ".join("--" + name.replace("_", "-") for name in asked)
    return (
        f"{flags} are separate questions with separate denominators. "
        "Ask one per invocation."
    )


def spec_from_args(args, *, near_miss_threshold: float = 0.8) -> QuerySpec:
    def many(name: str) -> tuple[str, ...]:
        return tuple(getattr(args, name, None) or ())

    return QuerySpec(
        person=many("person"),
        sender=many("sender"),
        recipient=many("recipient"),
        text=str(getattr(args, "text", "") or ""),
        kinds=many("kinds"),
        since=str(getattr(args, "since", "") or ""),
        until=str(getattr(args, "until", "") or ""),
        source_kinds=many("source_kinds"),
        registers=many("registers"),
        verified_only=bool(getattr(args, "verified_only", False)),
        unanswered=bool(getattr(args, "unanswered", False)),
        says_attached=bool(getattr(args, "says_attached", False)),
        unresolved_people=bool(getattr(args, "unresolved_people", False)),
        grade=str(getattr(args, "grade", "") or ""),
        as_of=str(getattr(args, "as_of", "") or ""),
        near_miss_threshold=float(near_miss_threshold),
        limit=int(getattr(args, "limit", 25) or 25),
        offset=max(0, int(getattr(args, "offset", 0) or 0)),
    )


def open_index(archive_root, *, quiet: bool = False) -> sqlite3.Connection | None:
    """The index, or None with a printed reason. Never builds one as a side effect.

    Refusing rather than rebuilding is deliberate. `query` is the cheap command;
    silently spending an archive-wide scan because a file was missing would make
    a one-second question occasionally take a minute, and the user would have no
    idea which. The message says exactly what to run. ``quiet`` is for a
    caller that will surface the absence itself (the UI), not for hiding it.
    """
    from email_to_disk.index.schema import INDEX_VERSION, index_path

    path = index_path(archive_root)
    if not path.exists():
        if not quiet:
            print(f"No index at {path}.\nBuild one first:  corpus index")
        return None
    conn = sqlite3.connect(path)
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != INDEX_VERSION:
        conn.close()
        if not quiet:
            print(
                f"The index at {path} was built by index version {version}, "
                f"this is version {INDEX_VERSION}.\nRebuild it:  corpus index"
            )
        return None
    return conn


def run_query(settings, args=None) -> None:
    """``corpus query``. Reads the index; ``--save`` writes ``queries.json``."""
    import json as _json

    from email_to_disk.archive.storage import ArchiveStorage
    from email_to_disk.index.saved_queries import (
        SAVED_QUERIES_FILENAME,
        canonical_name,
        get_payload,
        load_queries_document,
        put_query,
        spec_from_payload,
        write_queries_document,
    )

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    path = storage.base_path / SAVED_QUERIES_FILENAME
    save_as = str(getattr(args, "save_as", "") or "") if args is not None else ""
    load_name = str(getattr(args, "load_name", "") or "") if args is not None else ""
    list_saved = bool(getattr(args, "list_saved", False) if args is not None else False)

    if list_saved and (save_as or load_name):
        print("Choose one: --list, --save, or --load.")
        return
    if save_as and load_name:
        print("Choose one: --save or --load, not both.")
        return

    if list_saved:
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than listing a file we could not parse."
            )
            return
        names = sorted(str(name) for name in (document.get("queries") or {}))
        if not names:
            print(f"No saved queries in {path}.")
            return
        print("\n".join(names))
        return

    flags = spec_from_args(args, near_miss_threshold=settings.analysis.near_miss_threshold)
    if load_name:
        key = canonical_name(load_name)
        if key is None:
            print(
                "A saved query name is lowercase letters, digits and hyphens "
                f"(got {load_name!r})."
            )
            return
        extra = (
            not flags.is_empty
            or flags.verified_only
            or bool(flags.grade)
            or bool(flags.as_of)
        )
        if extra:
            print(
                "A loaded query already is the question. Drop the other filters, "
                "or --save a new name."
            )
            return
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than loading a file we could not parse."
            )
            return
        payload = get_payload(document, key)
        if payload is None:
            known = ", ".join(sorted(str(n) for n in (document.get("queries") or {}))) or "(none)"
            print(f"No saved query {key!r}. Saved: {known}")
            return
        spec = spec_from_payload(
            payload,
            near_miss_threshold=settings.analysis.near_miss_threshold,
            limit=flags.limit,
            offset=flags.offset,
        )
    else:
        spec = flags

    refusal = combination_refusal(spec)
    if refusal:
        print(refusal)
        return

    if save_as:
        key = canonical_name(save_as)
        if key is None:
            print(
                "A saved query name is lowercase letters, digits and hyphens "
                f"(got {save_as!r})."
            )
            return
        if spec.is_empty:
            print("Nothing to save: add a filter, then --save NAME.")
            return
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than overwriting a named question."
            )
            return
        write_queries_document(path, put_query(document, key, spec))
        print(f"Saved {key!r} to {path}.")

    conn = open_index(storage.base_path)
    if conn is None:
        return

    as_json = bool(getattr(args, "json", False))
    try:
        if spec.unresolved_people:
            listing = unresolved_people(conn, spec)
            payload = render_unresolved_json(listing) if as_json else None
            printed = None if as_json else render_unresolved_text(listing, spec)
        else:
            result = search(conn, spec)
            payload = render_json(result, spec) if as_json else None
            printed = None if as_json else render_text(result, spec)
    finally:
        conn.close()

    if as_json:
        print(_json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(printed)
