"""The routes of the chronologies of `corpus serve` (ADR-2026-12-14-z4w).

A chronology is a file `chronologies/<kind>-<slug>.md` in the archive. The
server lists the files, answers one, writes a draft from the index on a
request, and saves the text that the page sends. It accepts only a file name
that it lists, and it writes only under `chronologies/`. Each function answers
the status and the body, and `serve/http.py` turns them into a response.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from email_to_disk.archive.units import atomic_write_text
from email_to_disk.index.chronology import (
    FOLDER,
    KINDS,
    DraftRefused,
    dispute_draft,
    person_draft,
)

#: The most bytes of a saved text. It stays below the cap of a request body of `serve/http.py`.
TEXT_LIMIT = 500_000
FILE_NAME = re.compile(r"^(person|dispute)-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")

NOT_LISTED = "No chronology of that name is listed."
NEEDS_ONE = "Send exactly one of person and dispute, as text."
NEEDS_TEXT = "text must be text."
TOO_LARGE = f"A chronology has at most {TEXT_LIMIT} bytes."
EXISTS = "That chronology exists. Send replace: true to write the draft again."

Answer = tuple[int, dict]


def _error(status: int, message: str) -> Answer:
    return status, {"error": message}


def _folder(root: Path) -> Path:
    return Path(root) / FOLDER


def _title(path: Path) -> str:
    """The first heading of the file, without its sign; empty when the file has none."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            first = handle.readline().strip()
    except OSError:
        return ""
    return first[2:].strip() if first.startswith("# ") else ""


def _listed(root: Path) -> list[Path]:
    folder = _folder(root)
    if not folder.is_dir():
        return []
    return sorted(
        path
        for path in folder.iterdir()
        if FILE_NAME.fullmatch(path.name) and path.is_file() and not path.is_symlink()
    )


def _entry(path: Path) -> dict:
    stamp = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return {
        "file": path.name,
        "kind": path.name.split("-", 1)[0],
        "title": _title(path),
        "modified": stamp.isoformat(timespec="seconds"),
    }


def chronologies_answer(root: Path) -> Answer:
    """The listed files, by name."""
    return 200, {"files": [_entry(path) for path in _listed(root)]}


def _listed_path(root: Path, name: str) -> tuple[Path | None, Answer | None]:
    for path in _listed(root):
        if path.name == name:
            return path, None
    return None, _error(404, NOT_LISTED)


def chronology_answer(root: Path, name: str) -> Answer:
    """The text of one listed file."""
    path, error = _listed_path(root, str(name or ""))
    if error is not None:
        return error
    assert path is not None
    return 200, {"file": path.name, "text": path.read_text(encoding="utf-8")}


def _wanted(payload: dict) -> tuple[str, str] | None:
    """The kind and the value of the one filter of a draft request, or None when it is not exactly one."""
    given = {
        kind: payload[kind] for kind in KINDS if payload.get(kind) not in (None, "")
    }
    if len(given) != 1:
        return None
    kind, value = next(iter(given.items()))
    if not isinstance(value, str) or not value.strip():
        return None
    return kind, value.strip()


def write_draft(root: Path, payload: dict) -> Answer:
    """Write the draft of one person or one dispute, and answer its file, text and notes."""
    wanted = _wanted(payload)
    replace = payload.get("replace", False)
    if wanted is None or not isinstance(replace, bool):
        return _error(400, NEEDS_ONE)
    kind, value = wanted
    try:
        draft = (person_draft if kind == "person" else dispute_draft)(root, value)
    except DraftRefused as refused:
        return _error(refused.status, refused.message)
    target = _folder(root) / draft.file
    if target.exists() and not replace:
        return _error(409, EXISTS)
    target.parent.mkdir(exist_ok=True)
    atomic_write_text(target, draft.text)
    return 200, {"file": draft.file, "text": draft.text, "notes": list(draft.notes)}


def save_text(root: Path, payload: dict) -> Answer:
    """Replace the text of one listed file with the text that the page sent."""
    text = payload.get("text")
    if not isinstance(text, str):
        return _error(400, NEEDS_TEXT)
    path, error = _listed_path(root, str(payload.get("file") or ""))
    if error is not None:
        return error
    assert path is not None
    if len(text.encode("utf-8")) > TEXT_LIMIT:
        return _error(413, TOO_LARGE)
    atomic_write_text(path, text)
    return 200, {"file": path.name}
