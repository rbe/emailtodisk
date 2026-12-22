"""The short answer of a change that the OrgMe assistant makes, and its undo (ADR-2026-12-22-z3g).

A page gets the whole list of people or groups after a change, and the undo
snapshot with it. A model gets neither: it gets the id of the undo, and
``corpus serve`` keeps the snapshot. The last ``KEPT_UNDOS`` are in memory
until the server ends. Every caller holds the write lock of ``serve/http.py``.

A model names a record by its position and a note by its number. The server
looks up the file and the quote that ``archive.annotations`` finds them by,
because a model gets a long quote cut and would copy it cut.
"""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
import secrets

from email_to_disk.archive import annotations
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.unit_view import unit_detail

KEPT_UNDOS = 20

_UNDOS: OrderedDict[str, dict] = OrderedDict()


def change_answer(status: int, body: dict) -> tuple[int, dict]:
    """``body`` of a change of ``people.json``, cut down to whether it changed and its undo."""
    if status != 200:
        return status, {"error": str(body.get("error") or "The change failed.")}
    undo = body.get("undo") or {}
    if not undo.get("keys"):
        return 200, {"done": True, "undo_id": None}
    return 200, {"done": True, "undo_id": _keep(undo)}


def _keep(undo: dict) -> str:
    undo_id = secrets.token_hex(8)
    _UNDOS[undo_id] = undo
    while len(_UNDOS) > KEPT_UNDOS:
        _UNDOS.popitem(last=False)
    return undo_id


def stored_undo(undo_id: str) -> dict | None:
    """The snapshot kept under ``undo_id``, or None when the server does not know it."""
    return _UNDOS.get(undo_id)


def _numbered(items: list, number: object, first: int) -> object | None:
    """The item of ``items`` that ``number`` names, counted from ``first``."""
    if isinstance(number, bool) or not isinstance(number, int):
        return None
    at = number - first
    return items[at] if 0 <= at < len(items) else None


def note_for_record(storage: ArchiveStorage, payload: dict) -> tuple[int, dict]:
    """``payload`` of ``/api/annotate`` for the record at ``position``, or the refusal."""
    detail = unit_detail(storage, str(payload.get("path") or ""))
    if detail.get("error"):
        return int(detail.get("status") or 404), {"error": str(detail["error"])}
    record = _numbered(detail["events"], payload.get("position"), 0)
    if record is None:
        return 404, {"error": "No record at that position. read_unit answers them."}
    fields = ("note", "on", "medium", "with", "outcome")
    return 200, {
        "path": detail["path"],
        "source_file": record["source"]["file"],
        "quote": record["source"]["quote"],
        **{name: payload[name] for name in fields if name in payload},
    }


def outcome_for_note(storage: ArchiveStorage, payload: dict) -> tuple[int, dict]:
    """``payload`` of ``/api/annotate`` for the outcome of note ``number``, or the refusal."""
    detail = unit_detail(storage, str(payload.get("path") or ""))
    if detail.get("error"):
        return int(detail.get("status") or 404), {"error": str(detail["error"])}
    stored = annotations.load_silently(Path(storage.base_path) / detail["path"])
    note = _numbered(stored, payload.get("number"), 1)
    if note is None:
        return 404, {"error": "No note with that number. read_unit answers them."}
    return 200, {
        "path": detail["path"],
        "set_outcome": True,
        "source_file": note.source_file,
        "quote": note.quote,
        "on": note.on,
        "note": note.note,
        "outcome": payload.get("outcome") or "",
    }
