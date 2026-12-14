"""A window of records around one event, ordered by the event's own date.

The markdown shards already use that date. Query's Records grain still
pages units. This read is the spine a workshop can center: months outside
the window are counts, and the open stretch carries the notes and one-hop
edges the index already stores.

Event ids change when the index is rebuilt. A record is ``(path, ordinal)``.

A record is filed by ``events.date_filed`` (`index/dates.py`). A month-only
date sits in its month marked ``known_to: month``; a year-only date is a group
of its own keyed ``2024``, which sorts at the start of its year, where
`parse_date` orders a partial date and where the centred window already puts
it. A date that is not ISO, or that its quote contradicts, is in the undated
block with its text shown. A group over `MONTH_CAP` says how many it left out.

Every record also says who said it, to whom, about whom and when
(feature 40), read from
``statements`` and ``record_roles`` by event id. `record_statements` is that
reader, and the unit view uses it too, so a record reads the same in a query
hit, on the timeline and in its unit. An index whose tables hold nothing for a
record leaves its fields empty, and the workshop then shows what it showed
before records had roles.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from email_to_disk.index.dates import date_problem, known_to, period_key
from email_to_disk.index.query import HIT_ROLES, _json_object, said_at_shown
from email_to_disk.index.query_command import index_unavailable, open_index
from email_to_disk.index.role_people import PersonSelection, select_records
from email_to_disk.index.schema import TRANSCRIBED_MIXED, index_zone

DEFAULT_BEFORE = 8
DEFAULT_AFTER = 8
MONTH_CAP = 80
_MIN_WINDOW = 1
_MAX_WINDOW = 40
#: Event ids per ``IN (...)``: well under SQLite's bound on host parameters.
_CHUNK = 500


def timeline_window(
    root: Path | str,
    *,
    path: str = "",
    ordinal: int | None = None,
    month: str = "",
    before: int = DEFAULT_BEFORE,
    after: int = DEFAULT_AFTER,
    people: Iterable[str] | None = None,
    group: str = "",
    roles: Iterable[str] | None = None,
) -> dict:
    """Records around a focus, or one month, plus collapsed month counts.

    ``people`` and ``group`` keep only the records that one of those people, or a
    member of the group, holds a role in (`index/role_people.py`); ``roles`` is
    a subset of said_by, said_to and about, all three when empty.
    """
    conn = open_index(Path(root), quiet=True)
    if conn is None:
        return {
            "error": index_unavailable(Path(root)),
            "status": 404,
            "months": [],
            "undated": {"key": "undated", "count": 0, "open": False, "records": []},
            "focus": None,
            "note": "",
        }
    try:
        conn.row_factory = sqlite3.Row
        selection = select_records(conn, root, people=people, group=group, roles=roles)
        return _window(
            conn,
            path=str(path or "").strip(),
            ordinal=ordinal,
            month=str(month or "").strip(),
            before=_clamp(before),
            after=_clamp(after),
            selection=selection,
        )
    finally:
        conn.close()


_RECORDS = """
    SELECT e.id, e.ordinal, e.date, e.date_filed, e.date_check, e.kind, e.subtype,
           e.description, e.verified, e.source_file, e.quote, e.unit_id,
           e.review, e.review_was, e.document_id,
           u.path, u.subject, u.source_kind
    FROM events e
    JOIN units u ON u.id = e.unit_id
"""


def _window(
    conn: sqlite3.Connection,
    *,
    path: str,
    ordinal: int | None,
    month: str,
    before: int,
    after: int,
    selection: PersonSelection | None = None,
) -> dict:
    # Filed by `events.date_filed` (`index/dates.py`): a date that is not ISO,
    # or that its quote contradicts, is in the undated block, shown as written.
    dated = _selected(
        conn.execute(
            _RECORDS
            + "WHERE e.date_filed IS NOT NULL ORDER BY e.date_filed, u.path, e.ordinal"
        ),
        selection,
    )
    undated_rows = _selected(
        conn.execute(
            _RECORDS + "WHERE e.date_filed IS NULL ORDER BY u.path, e.ordinal"
        ),
        selection,
    )
    counts: dict[str, int] = {}
    for row in dated:
        key = period_key(row["date_filed"])
        counts[key] = counts.get(key, 0) + 1

    note = ""
    focus = None
    chosen: list[sqlite3.Row] = []
    open_keys: set[str] = set()
    undated_open = False
    if month == UNDATED:
        chosen = undated_rows[:MONTH_CAP]
        undated_open = True
    elif month:
        chosen = _period_rows(dated, month)
        open_keys = {month} if chosen else set()
        if not chosen:
            note = f"No records in {month}."
    elif path and ordinal is not None:
        focus = {"path": path, "ordinal": int(ordinal)}
        index = _position(dated, path, ordinal)
        if index is not None:
            chosen = dated[max(0, index - before) : min(len(dated), index + after + 1)]
            open_keys = {period_key(row["date_filed"]) for row in chosen}
        elif (index := _position(undated_rows, path, ordinal)) is not None:
            chosen = undated_rows[max(0, index - before) : index + after + 1]
            undated_open = True
        else:
            focus = None
            note = (
                "That record is not in the index."
                if selection is None
                else "That record does not match the filter."
            )
            chosen, open_keys = _latest(dated, counts)
    else:
        chosen, open_keys = _latest(dated, counts)

    records = _materialize(conn, chosen, focus)
    by_period: dict[str, list[dict]] = {}
    for record in records:
        by_period.setdefault(record["period"] or UNDATED, []).append(record)

    months = []
    for key in sorted(counts):
        shown = by_period.get(key, []) if key in open_keys else []
        months.append(
            {
                "key": key,
                "label": _label(key),
                "count": counts[key],
                "open": key in open_keys,
                "records": shown,
                # Left out of an open group by the cap, not by the window.
                "more": counts[key] - len(shown)
                if key in open_keys and not focus
                else 0,
            }
        )
    undated_records = by_period.get(UNDATED, []) if undated_open else []
    undated = {
        "key": UNDATED,
        "label": "Undated",
        "count": len(undated_rows),
        "open": undated_open,
        "records": undated_records,
        "more": len(undated_rows) - len(undated_records)
        if undated_open and not focus
        else 0,
    }
    capped = [group for group in (*months, undated) if group["more"]]
    if capped and not note:
        note = _cap_note(capped[0])
    if selection is not None:
        note = " ".join(part for part in (note, *selection.notes) if part)
    return {"focus": focus, "note": note, "months": months, "undated": undated}


#: The undated block's key. Never a period: `period_key` yields digits only.
UNDATED = "undated"


def _selected(
    rows: Iterable[sqlite3.Row], selection: PersonSelection | None
) -> list[sqlite3.Row]:
    """The rows a person or group filter keeps; all of them without a filter."""
    if selection is None:
        return list(rows)
    return [row for row in rows if int(row["id"]) in selection.event_ids]


def _position(rows: list[sqlite3.Row], path: str, ordinal: int) -> int | None:
    return next(
        (
            i
            for i, row in enumerate(rows)
            if row["path"] == path and int(row["ordinal"]) == int(ordinal)
        ),
        None,
    )


def _period_rows(dated: list[sqlite3.Row], key: str) -> list[sqlite3.Row]:
    return [row for row in dated if period_key(row["date_filed"]) == key][:MONTH_CAP]


def _latest(
    dated: list[sqlite3.Row], counts: dict[str, int]
) -> tuple[list[sqlite3.Row], set[str]]:
    """The latest month, or the latest year-only group when no record names its month.

    A month is preferred because it is what a reader expects to open on; a
    year-only group is the coarser bucket and sorts before its year's months.
    The undated block never opens by default.
    """
    if not counts:
        return [], set()
    months = [key for key in counts if len(key) == 7]
    key = max(months) if months else max(counts)
    return _period_rows(dated, key), {key}


def _label(key: str) -> str:
    """``2024-07``, or ``2024 · month unknown`` for the year-only group."""
    return key if len(key) == 7 else f"{key} · month unknown"


def _cap_note(group: dict) -> str:
    """How many records the cap left out of an open group, and how to reach them."""
    shown = len(group["records"])
    text = (
        f"{shown} of {group['count']} records in {group['label']} are shown. "
        "Select the last one to move the window on"
    )
    if group["key"] == UNDATED:
        return text + "."
    return f"{text}, or list them all: corpus query --since {group['key']} --until {group['key']}"


def _materialize(
    conn: sqlite3.Connection,
    rows: list[sqlite3.Row],
    focus: dict | None,
) -> list[dict]:
    if not rows:
        return []
    notes = _notes_for(conn, rows)
    edges = _edges_for(conn, rows)
    stated = record_statements(conn, [int(row["id"]) for row in rows])
    edited = {
        int(found[0])
        for found in conn.execute("SELECT id FROM documents WHERE edited = 1")
    }
    transcribed = {
        int(found[0])
        for found in conn.execute("SELECT id FROM documents WHERE transcribed = 1")
    }
    mixed = {
        int(found[0])
        for found in conn.execute(
            "SELECT id FROM documents WHERE transcribed = ?", (TRANSCRIBED_MIXED,)
        )
    }
    records = []
    for row in rows:
        center = bool(
            focus
            and focus["path"] == row["path"]
            and int(focus["ordinal"]) == int(row["ordinal"])
        )
        records.append(
            {
                "path": row["path"],
                "ordinal": int(row["ordinal"]),
                "date": row["date"] or "",
                # What files it (`index/dates.py`), how much of that is known,
                # the group it sits in ('' = undated), and why a date it has
                # does not file it.
                "date_filed": row["date_filed"] or "",
                "known_to": known_to(row["date_filed"]),
                "period": period_key(row["date_filed"]),
                "date_check": row["date_check"] or "",
                "date_problem": date_problem(row["date"], row["date_check"] or ""),
                "kind": row["kind"] or "",
                "subtype": row["subtype"] or "",
                "description": row["description"] or "",
                "verified": bool(row["verified"]),
                "subject": row["subject"] or "",
                "source_kind": row["source_kind"] or "",
                "source_file": row["source_file"] or "",
                "quote": row["quote"] or "",
                "center": center,
                "notes": notes.get(
                    (int(row["unit_id"]), row["source_file"] or "", row["quote"] or ""),
                    [],
                ),
                "edges": edges.get(int(row["id"]), []),
                # Feature 41: what a correction did to it, and whether its
                # quote is in a sidecar corrected by hand.
                "review": row["review"] or "",
                "review_was": _json_object(row["review_was"]),
                "from_edited_text": row["document_id"] in edited,
                "from_transcript": row["document_id"] in transcribed,
                "may_be_transcript": row["document_id"] in mixed,
                **stated[int(row["id"])],
            }
        )
    return records


def unstated() -> dict:
    """The fields of a record nothing in the index says anything about: all empty."""
    return {
        "roles": {role: [] for role in HIT_ROLES},
        "said_at": "",
        "said_at_shown": "",
        "said_at_original": "",
        "said_at_precision": "",
        "said_at_evidence": "",
        "passed_on_at": "",
        "location": "",
        "span_kind": "",
        "quoted_from": "",
        "quoted_copy": False,
        "copy_of": "",
    }


_STATEMENTS = """
    SELECT s.record_id, s.location, s.span_kind, s.said_at, s.said_at_original,
           s.said_at_precision, s.said_at_evidence, s.passed_on_at, s.duplicate_of,
           q.path, o.ordinal, ou.path
    FROM statements s
    LEFT JOIN units q ON q.id = s.quoted_from_unit
    LEFT JOIN events o ON o.id = s.duplicate_of
    LEFT JOIN units ou ON ou.id = o.unit_id
    WHERE s.record_kind = 'event' AND s.record_id IN ({marks})
"""

_ROLES = """
    SELECT r.record_id, r.role, r.value, r.name, r.address, r.person_id,
           r.resolution, r.evidence, r.disputed, r.cue, p.display_name, p.address
    FROM record_roles r LEFT JOIN people p ON p.id = r.person_id
    WHERE r.record_kind = 'event' AND r.record_id IN ({marks})
    ORDER BY r.id
"""


def record_statements(
    conn: sqlite3.Connection, event_ids: Iterable[int]
) -> dict[int, dict]:
    """Who said each event, to whom, about whom and when, by event id.

    The fields and rules of a query hit's JSON (`query.render_json`): the five
    roles a hit knows always present, any other under its own name; each party
    as stated, and as the person it resolved to; the time at the precision its
    source stated, in the frame the index filed it in (`said_at_shown`); and a
    quoted copy's original as ``<unit path>#<ordinal>``. An event the tables
    hold nothing for keeps `unstated`'s empty fields, as does every event of an
    index without the tables.
    """
    found = {int(event_id): unstated() for event_id in event_ids}
    if not found or not _has_statements(conn):
        return found
    zone = index_zone(conn)
    ids = list(found)
    for start in range(0, len(ids), _CHUNK):
        chunk = ids[start : start + _CHUNK]
        marks = ",".join("?" * len(chunk))
        for (
            record_id,
            location,
            span_kind,
            said_at,
            original,
            precision,
            evidence,
            passed_on_at,
            duplicate_of,
            quoted_from,
            copy_ordinal,
            copy_path,
        ) in conn.execute(_STATEMENTS.format(marks=marks), chunk):
            record = found[int(record_id)]
            record.update(
                location=location or "",
                span_kind=span_kind or "",
                said_at=said_at or "",
                said_at_shown=said_at_shown(
                    said_at or "", original or "", precision or "", zone
                ),
                said_at_original=original or "",
                said_at_precision=precision or "",
                said_at_evidence=evidence or "",
                passed_on_at=passed_on_at or "",
                quoted_from=quoted_from or "",
                quoted_copy=duplicate_of is not None,
                copy_of=f"{copy_path}#{copy_ordinal}" if copy_path is not None else "",
            )
        for (
            record_id,
            role,
            value,
            name,
            address,
            person_id,
            resolution,
            evidence,
            disputed,
            cue,
            display_name,
            person_address,
        ) in conn.execute(_ROLES.format(marks=marks), chunk):
            resolved = person_id is not None
            found[int(record_id)]["roles"].setdefault(role, []).append(
                {
                    "value": value or name or address or "",
                    "person": (display_name or person_address or "")
                    if resolved
                    else "",
                    "resolved": resolved,
                    "evidence": evidence or "",
                    "resolution": resolution or "",
                    "disputed": bool(disputed),
                    "cue": cue or "",
                }
            )
    return found


def _has_statements(conn: sqlite3.Connection) -> bool:
    """Whether this index has feature 40's two tables; one `index` built always has."""
    names = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name IN ('statements', 'record_roles')"
        )
    }
    return names == {"statements", "record_roles"}


def _notes_for(
    conn: sqlite3.Connection, rows: list[sqlite3.Row]
) -> dict[tuple, list[dict]]:
    unit_ids = sorted({int(row["unit_id"]) for row in rows})
    found: dict[tuple, list[dict]] = {}
    placeholders = ",".join("?" * len(unit_ids))
    stored = conn.execute(
        f"""
        SELECT unit_id, source_file, quote, on_date, medium, note, dangling, participants,
               outcome
        FROM annotations
        WHERE unit_id IN ({placeholders})
        """,
        unit_ids,
    )
    for note in stored:
        key = (int(note["unit_id"]), note["source_file"] or "", note["quote"] or "")
        try:
            people = json.loads(note["participants"] or "[]")
        except json.JSONDecodeError:
            people = []
        found.setdefault(key, []).append(
            {
                "on": note["on_date"] or "",
                "medium": note["medium"] or "",
                "note": note["note"] or "",
                "dangling": bool(note["dangling"]),
                "participants": people if isinstance(people, list) else [],
                # "" is a note that does not say how it ended, and closes nothing.
                "outcome": note["outcome"] or "",
            }
        )
    return found


def _edges_for(
    conn: sqlite3.Connection, rows: list[sqlite3.Row]
) -> dict[int, list[dict]]:
    ids = [int(row["id"]) for row in rows]
    placeholders = ",".join("?" * len(ids))
    found: dict[int, list[dict]] = {event_id: [] for event_id in ids}
    stored = conn.execute(
        f"""
        SELECT r.type, r.derivation, r.outcome, r.from_event, r.to_event,
               ef.ordinal AS from_ordinal, ef.description AS from_description,
               ef.date AS from_date, uf.path AS from_path,
               et.ordinal AS to_ordinal, et.description AS to_description,
               et.date AS to_date, ut.path AS to_path
        FROM relations r
        JOIN events ef ON ef.id = r.from_event
        JOIN units uf ON uf.id = ef.unit_id
        JOIN events et ON et.id = r.to_event
        JOIN units ut ON ut.id = et.unit_id
        WHERE r.derivation <> 'rejected'
          AND (r.from_event IN ({placeholders}) OR r.to_event IN ({placeholders}))
        """,
        [*ids, *ids],
    )
    wanted = set(ids)
    for edge in stored:
        if int(edge["from_event"]) in wanted:
            found[int(edge["from_event"])].append(
                {
                    "direction": "out",
                    "type": edge["type"] or "",
                    "derivation": edge["derivation"] or "",
                    "outcome": edge["outcome"] or "",
                    "path": edge["to_path"],
                    "ordinal": int(edge["to_ordinal"]),
                    "description": edge["to_description"] or "",
                    "date": edge["to_date"] or "",
                }
            )
        if int(edge["to_event"]) in wanted:
            found[int(edge["to_event"])].append(
                {
                    "direction": "in",
                    "type": edge["type"] or "",
                    "derivation": edge["derivation"] or "",
                    "outcome": edge["outcome"] or "",
                    "path": edge["from_path"],
                    "ordinal": int(edge["from_ordinal"]),
                    "description": edge["from_description"] or "",
                    "date": edge["from_date"] or "",
                }
            )
    return found


def _clamp(value: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_BEFORE
    return max(_MIN_WINDOW, min(_MAX_WINDOW, number))
