"""The notes of an archive for the page Notes of `corpus serve`.

The index names each note and the records that cite its quote. The file
`annotations.json` of the unit is authoritative for the outcome, so an outcome
that was set after the last build of the index is shown at once. When an
outcome in a file differs from the index, the index is older than the notes.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from email_to_disk.archive.annotations import OUTCOMES, Annotation, load_silently

_NOTES_SQL = """
    SELECT a.unit_id, u.path, a.source_file, a.quote, a.on_date, a.medium,
           a.participants, a.note, a.outcome
    FROM annotations a
    JOIN units u ON u.id = a.unit_id
    ORDER BY u.path, a.id
"""

_NOTE_COLUMNS = (
    "unit_id",
    "path",
    "source_file",
    "quote",
    "on_date",
    "medium",
    "participants",
    "note",
    "outcome",
)

_RECORDS_SQL = """
    SELECT kind, date, description
    FROM events
    WHERE unit_id = ? AND source_file = ? AND quote = ?
    ORDER BY ordinal
"""

_ITEMS_SQL = """
    SELECT 1 FROM action_items
    WHERE unit_id = ? AND source_file = ? AND quote = ?
    LIMIT 1
"""


def archive_notes(conn: sqlite3.Connection, archive_root: Path | str) -> dict:
    """Each note with its outcome and its records, and the counts of both lists.

    The notes stand in the order of their units, so a note keeps its place
    when its outcome changes. ``index_older`` is True when a file holds
    another outcome than the index.
    """
    root = Path(archive_root)
    stored: dict[str, list[Annotation]] = {}
    notes: list[dict] = []
    index_older = False
    for values in conn.execute(_NOTES_SQL).fetchall():
        row = dict(zip(_NOTE_COLUMNS, values))
        path = str(row["path"])
        if path not in stored:
            stored[path] = load_silently(root / path)
        indexed = str(row["outcome"] or "")
        outcome = _stored_outcome(stored[path], row, indexed)
        index_older = index_older or outcome != indexed
        notes.append(_note(conn, row, path, outcome))
    with_outcome = sum(1 for note in notes if note["outcome"])
    return {
        "outcomes": list(OUTCOMES),
        "index_older": index_older,
        "without_outcome": len(notes) - with_outcome,
        "with_outcome": with_outcome,
        "notes": notes,
    }


def no_notes() -> dict:
    """What the route answers for an archive with no index."""
    return {
        "outcomes": list(OUTCOMES),
        "index_older": False,
        "without_outcome": 0,
        "with_outcome": 0,
        "notes": [],
    }


def _stored_outcome(stored: list[Annotation], row: dict, indexed: str) -> str:
    """The outcome that the file holds for this note, or the indexed one when the file has no such note."""
    for note in stored:
        if (
            note.source_file == (row["source_file"] or "")
            and note.quote == (row["quote"] or "")
            and note.on == (row["on_date"] or "")
            and note.note == (row["note"] or "")
        ):
            return note.outcome
    return indexed


def _note(conn: sqlite3.Connection, row: dict, path: str, outcome: str) -> dict:
    key = (int(row["unit_id"]), row["source_file"] or "", row["quote"] or "")
    records = [
        {
            "kind": str(kind),
            "date": str(date or ""),
            "description": str(description or ""),
        }
        for kind, date, description in conn.execute(_RECORDS_SQL, key).fetchall()
    ]
    cited = bool(records) or conn.execute(_ITEMS_SQL, key).fetchone() is not None
    return {
        "path": path,
        "source_file": row["source_file"] or "",
        "quote": row["quote"] or "",
        "note": row["note"] or "",
        "on": row["on_date"] or "",
        "medium": row["medium"] or "",
        "participants": _participants(row["participants"]),
        "outcome": outcome,
        "cited": cited,
        "records": records,
    }


def _participants(stored: str | None) -> list[str]:
    try:
        people = json.loads(stored or "[]")
    except json.JSONDecodeError:
        return []
    return [str(person) for person in people] if isinstance(people, list) else []
