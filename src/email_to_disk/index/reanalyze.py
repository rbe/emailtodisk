"""Operator list of units to convert and summarise again.

A workshop card can be scrambled OCR rather than a person. Those units live
in ``reanalyze.json`` at the archive root, next to ``people.json`` and
``queries.json``: user-authored, not derived. Convert and summarise still
need ``--unit`` (or a later HTTP button) to touch only those folders.
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path

from email_to_disk.archive.storage import atomic_write_text


REANALYZE_FILENAME = "reanalyze.json"


def archive_relative_path(value: str) -> str:
    """Normalise to a posix path inside the archive, or refuse.

    Absolute paths and ``..`` would name something this file does not own.
    """
    raw = str(value or "").strip().replace("\\", "/")
    if not raw:
        raise ValueError("A reanalyze entry needs an archive-relative unit path.")
    if raw.startswith("/") or raw.startswith("~"):
        raise ValueError("A reanalyze path must be archive-relative, not absolute.")
    path = Path(raw)
    if path.is_absolute() or path.anchor:
        raise ValueError("A reanalyze path must be archive-relative, not absolute.")
    parts: list[str] = []
    for part in path.parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise ValueError("A reanalyze path may not contain '..'.")
        parts.append(part)
    if not parts:
        raise ValueError("A reanalyze entry needs an archive-relative unit path.")
    return "/".join(parts)


def load_document(path: Path) -> dict | None:
    """Existing file as a mapping, or None when it is unusable.

    Missing is empty. Unreadable JSON is None so the caller can refuse rather
    than overwrite a list it could not parse.
    """
    if not path.exists():
        return {"units": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # ValueError: not JSON, or not UTF-8
        return None
    if not isinstance(data, dict):
        return None
    units = data.get("units")
    if units is None:
        units = []
    if not isinstance(units, list):
        return None
    return {"units": list(units), **{k: v for k, v in data.items() if k != "units"}}


def write_document(path: Path, document: dict) -> None:
    atomic_write_text(path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")


def add_unit(document: dict, path: str, reason: str = "") -> dict:
    """Append ``path`` if it is not already listed. Dedupe is by normalised path."""
    normalised = archive_relative_path(path)
    units = _unit_entries(document)
    for entry in units:
        if str(entry.get("path") or "") == normalised:
            return {**document, "units": units}
    units.append({"path": normalised, "reason": str(reason or "")})
    return {**document, "units": units}


def remove_unit(document: dict, path: str) -> dict:
    normalised = archive_relative_path(path)
    units = [
        entry
        for entry in _unit_entries(document)
        if str(entry.get("path") or "") != normalised
    ]
    return {**document, "units": units}


def rewrite_unit_paths(archive_root: Path, renames: Mapping[str, str]) -> int:
    """Point listed units at the folders a move put them in. Returns how many changed.

    ``renames`` maps a unit's archive-relative path before a move to the one
    after (``nest``, ``nest-mail`` and ``reorganize`` all move units). Without
    this the list would name folders that are not there any more, and a unit
    an operator queued to be redone would silently drop out of the queue.

    Only the path of a matching entry changes; its reason, the order and any
    other key stay as written. An entry whose path is not one this file could
    hold is left alone. A missing file is nothing to do; an unreadable one is
    left exactly as it is, with a warning, as ``corpus serve`` refuses to
    overwrite it.
    """
    path = Path(archive_root) / REANALYZE_FILENAME
    if not renames or not path.exists():
        return 0
    document = load_document(path)
    if document is None:
        print(
            f"⚠️  {REANALYZE_FILENAME} is not readable JSON, so the units it lists "
            "still name their old folders. Fix it by hand."
        )
        return 0

    moved = {
        archive_relative_path(old): archive_relative_path(new)
        for old, new in renames.items()
    }
    changed = 0
    units: list = []
    for entry in document["units"]:
        if isinstance(entry, dict):
            try:
                current = archive_relative_path(str(entry.get("path") or ""))
            except ValueError:
                current = ""
            if current in moved:
                entry = {**entry, "path": moved[current]}
                changed += 1
        units.append(entry)
    if changed:
        write_document(path, {**document, "units": units})
    return changed


def list_units(document: dict) -> list[dict]:
    return [
        dict(entry)
        for entry in _unit_entries(document)
        if str(entry.get("path") or "").strip()
    ]


def _unit_entries(document: dict) -> list[dict]:
    raw = document.get("units") if isinstance(document, dict) else None
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, dict)]
