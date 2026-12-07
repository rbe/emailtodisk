"""The routes under `/api/notes` of `corpus serve`: list the notes, set one outcome.

The write goes to `annotations.json` of the unit and builds no index. The page
Notes asks for the index once, with the route `POST /api/index`.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.archive.annotations import (
    AnnotationError,
    find_unit_dir,
    set_outcome,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.freshness import index_freshness
from email_to_disk.index.notes_view import archive_notes, no_notes
from email_to_disk.index.query_command import open_index

NOT_FOUND = ("No unit", "No note against that quote")


def notes_answer(root: Path) -> dict:
    """What the page Notes shows. An archive with no index is not an error."""
    conn = open_index(root, quiet=True)
    if conn is None:
        return {"has_index": False, "built_at": "", **no_notes()}
    try:
        notes = archive_notes(conn, root)
    finally:
        conn.close()
    return {
        "has_index": True,
        "built_at": index_freshness(root)["built_at"],
        **notes,
    }


def set_note_outcome(
    storage: ArchiveStorage, root: Path, payload: dict
) -> tuple[int, dict]:
    """Set the outcome of the note that the payload names. Answers the status and the body.

    The payload names the note by its unit, file, quote, date, and text, so the
    write changes that one note.
    """
    try:
        unit_dir = find_unit_dir(storage, str(payload.get("path") or ""))
        set_outcome(
            unit_dir,
            source_file=str(payload.get("source_file") or ""),
            quote=str(payload.get("quote") or ""),
            outcome=str(payload.get("outcome") or ""),
            on=str(payload["on"]) if payload.get("on") is not None else None,
            note=str(payload["note"]) if payload.get("note") is not None else None,
        )
    except AnnotationError as exc:
        message = str(exc)
        return (404 if message.startswith(NOT_FOUND) else 400), {"error": message}
    return 200, notes_answer(root)
