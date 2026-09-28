"""A window of records around one event, ordered by the event's own date.

The markdown shards already use that date. Query's Records grain still
pages units. This read is the spine a workshop can center: months outside
the window are counts, and the open stretch carries the notes and one-hop
edges the index already stores.

Event ids change when the index is rebuilt. A record is ``(path, ordinal)``.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from email_to_disk.index.query import open_index

DEFAULT_BEFORE = 8
DEFAULT_AFTER = 8
MONTH_CAP = 80
_MIN_WINDOW = 1
_MAX_WINDOW = 40


def timeline_window(
    root: Path | str,
    *,
    path: str = "",
    ordinal: int | None = None,
    month: str = "",
    before: int = DEFAULT_BEFORE,
    after: int = DEFAULT_AFTER,
) -> dict:
    """Records around a focus, or one month, plus collapsed month counts."""
    conn = open_index(Path(root), quiet=True)
    if conn is None:
        return {
            "error": "No index. Run corpus index.",
            "status": 404,
            "months": [],
            "undated": {"key": "undated", "count": 0, "open": False, "records": []},
            "focus": None,
            "note": "",
        }
    try:
        conn.row_factory = sqlite3.Row
        return _window(
            conn,
            path=str(path or "").strip(),
            ordinal=ordinal,
            month=str(month or "").strip(),
            before=_clamp(before),
            after=_clamp(after),
        )
    finally:
        conn.close()


def _window(
    conn: sqlite3.Connection,
    *,
    path: str,
    ordinal: int | None,
    month: str,
    before: int,
    after: int,
) -> dict:
    dated = list(
        conn.execute(
            """
            SELECT e.id, e.ordinal, e.date, e.kind, e.subtype, e.description,
                   e.verified, e.source_file, e.quote, e.unit_id,
                   u.path, u.subject, u.source_kind
            FROM events e
            JOIN units u ON u.id = e.unit_id
            WHERE e.date IS NOT NULL AND e.date <> ''
            ORDER BY e.date, u.path, e.ordinal
            """
        )
    )
    undated_rows = list(
        conn.execute(
            """
            SELECT e.id, e.ordinal, e.date, e.kind, e.subtype, e.description,
                   e.verified, e.source_file, e.quote, e.unit_id,
                   u.path, u.subject, u.source_kind
            FROM events e
            JOIN units u ON u.id = e.unit_id
            WHERE e.date IS NULL OR e.date = ''
            ORDER BY u.path, e.ordinal
            """
        )
    )
    counts: dict[str, int] = {}
    for row in dated:
        key = _month_key(row["date"])
        counts[key] = counts.get(key, 0) + 1

    note = ""
    focus = None
    chosen: list[sqlite3.Row]
    open_keys: set[str]
    if month == "undated":
        chosen = undated_rows[:MONTH_CAP]
        open_keys = set()
    elif month:
        chosen = [row for row in dated if _month_key(row["date"]) == month][:MONTH_CAP]
        open_keys = {month} if chosen else set()
        if not chosen:
            note = f"No records in {month}."
    elif path and ordinal is not None:
        index = next(
            (
                i
                for i, row in enumerate(dated)
                if row["path"] == path and int(row["ordinal"]) == int(ordinal)
            ),
            None,
        )
        if index is None:
            note = "That record is not in the index."
            chosen, open_keys = _latest_month(dated, counts)
        else:
            start = max(0, index - before)
            stop = min(len(dated), index + after + 1)
            chosen = dated[start:stop]
            open_keys = {_month_key(row["date"]) for row in chosen}
            focus = {"path": path, "ordinal": int(ordinal)}
    else:
        chosen, open_keys = _latest_month(dated, counts)

    records = _materialize(conn, chosen, focus)
    by_month: dict[str, list[dict]] = {}
    for record in records:
        by_month.setdefault(_month_key(record["date"]), []).append(record)

    months = []
    for key in sorted(counts):
        months.append(
            {
                "key": key,
                "count": counts[key],
                "open": key in open_keys,
                "records": by_month.get(key, []) if key in open_keys else [],
            }
        )
    undated_open = month == "undated"
    undated_records = _materialize(conn, chosen, focus) if undated_open else []
    return {
        "focus": focus,
        "note": note,
        "months": months,
        "undated": {
            "key": "undated",
            "count": len(undated_rows),
            "open": undated_open,
            "records": undated_records,
        },
    }


def _latest_month(
    dated: list[sqlite3.Row], counts: dict[str, int]
) -> tuple[list[sqlite3.Row], set[str]]:
    if not counts:
        return [], set()
    key = sorted(counts)[-1]
    rows = [row for row in dated if _month_key(row["date"]) == key][:MONTH_CAP]
    return rows, {key}


def _materialize(
    conn: sqlite3.Connection,
    rows: list[sqlite3.Row],
    focus: dict | None,
) -> list[dict]:
    if not rows:
        return []
    notes = _notes_for(conn, rows)
    edges = _edges_for(conn, rows)
    records = []
    for row in rows:
        key = (row["path"], int(row["ordinal"]))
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
                "kind": row["kind"] or "",
                "subtype": row["subtype"] or "",
                "description": row["description"] or "",
                "verified": bool(row["verified"]),
                "subject": row["subject"] or "",
                "source_kind": row["source_kind"] or "",
                "source_file": row["source_file"] or "",
                "quote": row["quote"] or "",
                "center": center,
                "notes": notes.get((int(row["unit_id"]), row["source_file"] or "", row["quote"] or ""), []),
                "edges": edges.get(int(row["id"]), []),
            }
        )
    return records


def _notes_for(
    conn: sqlite3.Connection, rows: list[sqlite3.Row]
) -> dict[tuple, list[dict]]:
    unit_ids = sorted({int(row["unit_id"]) for row in rows})
    found: dict[tuple, list[dict]] = {}
    placeholders = ",".join("?" * len(unit_ids))
    stored = conn.execute(
        f"""
        SELECT unit_id, source_file, quote, on_date, medium, note, dangling, participants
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
        SELECT r.type, r.derivation, r.from_event, r.to_event,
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
                    "path": edge["from_path"],
                    "ordinal": int(edge["from_ordinal"]),
                    "description": edge["from_description"] or "",
                    "date": edge["from_date"] or "",
                }
            )
    return found


def _month_key(value: str) -> str:
    text = str(value or "")
    if len(text) >= 7 and text[4] == "-":
        return text[:7]
    return "undated"


def _clamp(value: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_BEFORE
    return max(_MIN_WINDOW, min(_MAX_WINDOW, number))
