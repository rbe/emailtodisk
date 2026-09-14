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
from email_to_disk.index.people import normalise
from email_to_disk.index.relations import OBLIGATION_KINDS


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
    verified_only: bool = False
    unanswered: bool = False
    # Weakest grade an unanswered finding may rest on. Empty means verified —
    # the feature 19 default. Ignored unless `unanswered` is set.
    grade: str = ""
    as_of: str = ""
    near_miss_threshold: float = 0.8
    limit: int = 25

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
            or self.unanswered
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
class UnitHit:
    path: str
    date: str
    subject: str
    source_kind: str
    events: list[EventHit] = field(default_factory=list)


@dataclass
class Coverage:
    """How much of the corpus a person query cannot reach, and why."""

    mentions: int = 0
    resolved: int = 0
    ambiguous: int = 0
    shared: int = 0
    unresolved: int = 0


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


def _people_for(conn: sqlite3.Connection, value: str) -> list[int]:
    rows = conn.execute(
        "SELECT DISTINCT person_id FROM aliases WHERE normalised = ?", (normalise(value),)
    ).fetchall()
    return [int(r[0]) for r in rows]


def _units_for_person(
    conn: sqlite3.Connection, value: str, notes: list[str]
) -> set[int]:
    """Units where this person is mentioned, resolved if possible, literally if not."""
    row = conn.execute(
        "SELECT value, owners, domain FROM shared_names WHERE normalised = ?", (normalise(value),)
    ).fetchone()
    if row is not None:
        where = f" all on {row[2]}" if row[2] else ""
        notes.append(
            f"'{value}' is a display name on {row[1]} different addresses{where}, so it names "
            "an organisation or a role rather than a person. Query one of its addresses instead."
        )

    people = _people_for(conn, value)
    if people:
        placeholders = ",".join("?" * len(people))
        rows = conn.execute(
            f"SELECT DISTINCT unit_id FROM mentions WHERE person_id IN ({placeholders})",
            people,
        ).fetchall()
        if len(people) > 1:
            notes.append(
                f"'{value}' names {len(people)} people in this archive; "
                "all of them are included. Use an address to pick one."
            )
        return {int(r[0]) for r in rows}

    # Not a known alias. The string may still occur as an unresolved mention -
    # a model-authored actor nobody has merged yet - and returning those is more
    # honest than reporting nothing found.
    rows = conn.execute(
        "SELECT DISTINCT unit_id FROM mentions WHERE normalised = ?", (normalise(value),)
    ).fetchall()
    if rows:
        notes.append(
            f"'{value}' is not a resolved person; matched {len(rows)} unit(s) "
            "on the literal string only. `people.json` can merge it."
        )
    return {int(r[0]) for r in rows}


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
    """
    minimum = VerificationGrade.coerce(spec.grade or "verified")
    if minimum is VerificationGrade.VERIFIED:
        return "verified = 1", []
    if minimum is VerificationGrade.NEAR_MISS:
        return "(verified = 1 OR overlap >= ?)", [spec.near_miss_threshold]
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

    order = conn.execute(
        f"""
        SELECT id, path, date, subject, source_kind FROM units
        WHERE id IN ({','.join('?' * len(matched))})
        ORDER BY COALESCE(date, '') DESC, path DESC
        """,
        sorted(matched),
    ).fetchall()

    where, params = _event_clauses(spec)
    uncertain_by_unit: dict[int, str] = {}
    if spec.unanswered:
        uncertain_by_unit = {
            int(uid): reason
            for uid, reason in conn.execute(
                "SELECT unit_id, uncertain_because FROM threads WHERE uncertain_because <> ''"
            )
        }
    for row in order:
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
        if len(result.units) < spec.limit:
            result.units.append(
                UnitHit(
                    path=row["path"],
                    date=row["date"] or "",
                    subject=row["subject"] or "",
                    source_kind=row["source_kind"],
                    events=hits,
                )
            )
    result.shown_units = len(result.units)
    return result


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
        else:
            lines = ["Nothing matched."]
        return "\n".join(lines + [""] + [f"note: {n}" for n in result.notes]).rstrip()

    lines: list[str] = []
    for unit in result.units:
        head = f"{unit.date[:10] or '(undated)':<12} {unit.source_kind:<9} {unit.path}"
        lines.append(head)
        if unit.subject:
            lines.append(f"             {unit.subject[:width - 13]}")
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
        summary += f", {result.shown_units} shown (--limit {spec.limit})"
    summary += f" · {result.matched_events} record(s)"
    lines.append(summary)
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
                "subject": unit.subject,
                "source_kind": unit.source_kind,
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
    return payload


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
        verified_only=bool(getattr(args, "verified_only", False)),
        unanswered=bool(getattr(args, "unanswered", False)),
        grade=str(getattr(args, "grade", "") or ""),
        as_of=str(getattr(args, "as_of", "") or ""),
        near_miss_threshold=float(near_miss_threshold),
        limit=int(getattr(args, "limit", 25) or 25),
    )


def open_index(archive_root) -> sqlite3.Connection | None:
    """The index, or None with a printed reason. Never builds one as a side effect.

    Refusing rather than rebuilding is deliberate. `query` is the cheap command;
    silently spending an archive-wide scan because a file was missing would make
    a one-second question occasionally take a minute, and the user would have no
    idea which. The message says exactly what to run.
    """
    from email_to_disk.index.schema import INDEX_VERSION, index_path

    path = index_path(archive_root)
    if not path.exists():
        print(f"No index at {path}.\nBuild one first:  email-pipeline index")
        return None
    conn = sqlite3.connect(path)
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != INDEX_VERSION:
        conn.close()
        print(
            f"The index at {path} was built by index version {version}, "
            f"this is version {INDEX_VERSION}.\nRebuild it:  email-pipeline index"
        )
        return None
    return conn


def run_query(settings, args=None) -> None:
    """``email-pipeline query``. Reads the index, makes no model calls, writes nothing."""
    import json as _json

    from email_to_disk.archive.storage import ArchiveStorage

    storage = ArchiveStorage(settings.output_dir)
    conn = open_index(storage.base_path)
    if conn is None:
        return
    try:
        spec = spec_from_args(
            args, near_miss_threshold=settings.analysis.near_miss_threshold
        )
        result = search(conn, spec)
    finally:
        conn.close()

    if bool(getattr(args, "json", False)):
        print(_json.dumps(render_json(result, spec), indent=2, ensure_ascii=False))
    else:
        print(render_text(result, spec))
