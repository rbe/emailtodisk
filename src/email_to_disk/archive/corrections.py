"""Human corrections to a unit's records, kept where a re-run cannot erase them.

A wrong date, a record that should not exist, a gist that misreads the
message: these are mistakes in ``analysis.json``, and editing that file is
pointless because every ``--force``, ``--redo-changed-prompt`` and
``--redo-changed-model`` rewrites it. So a correction lives in
``corrections.json`` *beside* it, the way ``annotations.json`` does, and is
applied on the way to every reader that shows records
(``analysis/review.py``). Nothing that writes ``analysis.json`` reads it.

This module is the file and nothing else: read, write, append, withdraw.
What a correction may say and which record it lands on is ``review.py``'s.
Feature 41 has the design.

Keyed on ``(record, source_file, quote)``, the identity annotations use,
narrowed by ``was`` when one sentence carries two records of the same kind.
A correction is never deleted: withdrawing one stamps ``withdrawn_at``, so the
file keeps who hid what and when.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from email_to_disk.archive import timestamps
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.units import CORRECTIONS_FILENAME, atomic_write_text

SCHEMA_VERSION = 1

RECORD_EVENT = "event"
RECORD_ACTION_ITEM = "action_item"
RECORD_PARTICIPANT = "participant"
RECORD_GIST = "gist"
RECORDS = (RECORD_EVENT, RECORD_ACTION_ITEM, RECORD_PARTICIPANT, RECORD_GIST)

ACTION_AMEND = "amend"
ACTION_HIDE = "hide"
ACTION_ADD = "add"
ACTIONS = (ACTION_AMEND, ACTION_HIDE, ACTION_ADD)


class CorrectionError(Exception):
    """A correction could not be read, was refused, or must not be overwritten."""


@dataclass(frozen=True)
class Correction:
    """One human correction. ``values`` is the file's ``set``; ``was`` what it replaced.

    Not hashable in practice (two dict fields); nothing needs it to be.
    """

    record: str
    source_file: str
    quote: str
    action: str
    values: Mapping[str, Any] = field(default_factory=dict)
    was: Mapping[str, Any] = field(default_factory=dict)
    reason: str = ""
    created_at: str = ""
    withdrawn_at: str = ""

    @property
    def active(self) -> bool:
        return not self.withdrawn_at


def corrections_path(unit_dir: Path) -> Path:
    return Path(unit_dir) / CORRECTIONS_FILENAME


def load(unit_dir: Path, *, archive_root: str | Path | None = None) -> list[Correction]:
    """Every correction in the file, withdrawn ones included, in file order.

    Missing is silence. Unreadable, not JSON, or the wrong shape warn and
    return empty, so a hand-edited file can never stop render or index. The
    writers below must not use this: they refuse to overwrite a corrupt file.
    ``archive_root`` is what the warning names the file relative to.
    """
    path = corrections_path(unit_dir)
    if not path.exists():
        return []
    try:
        return _read_strict(path)
    except CorrectionError as e:
        where = shown_path(path, archive_root) if archive_root is not None else path
        print(f"⚠️  Ignoring {where}: {e}")
        return []


def load_strict(unit_dir: Path) -> list[Correction]:
    """``load`` that raises instead of warning; for callers about to write."""
    path = corrections_path(unit_dir)
    return _read_strict(path) if path.exists() else []


def save(unit_dir: Path, corrections: Sequence[Correction]) -> Path:
    """Replace the file. Refuses when the existing file is corrupt."""
    path = corrections_path(unit_dir)
    if path.exists():
        _read_strict(path)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "corrections": [_to_dict(item) for item in corrections],
    }
    return atomic_write_text(
        path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    )


def add(unit_dir: Path, correction: Correction) -> tuple[Correction, int]:
    """Append a correction and return it with its 1-based number in the file.

    An active correction saying exactly the same thing is returned instead of
    a second copy. ``created_at`` is stamped when empty. A corrupt file is
    refused rather than overwritten.
    """
    existing = load_strict(unit_dir)
    for number, item in enumerate(existing, start=1):
        if item.active and _same_claim(item, correction):
            return item, number
    stamped = correction
    if not stamped.created_at:
        stamped = replace(stamped, created_at=timestamps.now())
    save(unit_dir, (*existing, stamped))
    return stamped, len(existing) + 1


def withdraw(unit_dir: Path, number: int, *, at: str = "") -> Correction:
    """Stamp correction ``number`` (1-based) withdrawn. It stays in the file.

    Withdrawing one already withdrawn is refused, so the first stamp is never
    overwritten.
    """
    existing = load_strict(unit_dir)
    if not 1 <= number <= len(existing):
        raise CorrectionError(
            f"There is no correction {number} here; this unit has {len(existing)}."
        )
    target = existing[number - 1]
    if not target.active:
        raise CorrectionError(
            f"Correction {number} was already withdrawn at {target.withdrawn_at}."
        )
    withdrawn = replace(target, withdrawn_at=at or timestamps.now())
    updated = list(existing)
    updated[number - 1] = withdrawn
    save(unit_dir, updated)
    return withdrawn


def _same_claim(first: Correction, second: Correction) -> bool:
    return (
        first.record == second.record
        and first.source_file == second.source_file
        and first.quote == second.quote
        and first.action == second.action
        and dict(first.values) == dict(second.values)
        and dict(first.was) == dict(second.was)
    )


def _read_strict(path: Path) -> list[Correction]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise CorrectionError(f"could not read it: {e}") from e
    except json.JSONDecodeError as e:
        raise CorrectionError(f"not JSON ({e})") from e
    if not isinstance(data, dict):
        raise CorrectionError("expected a JSON object")
    version = data.get("schema_version", SCHEMA_VERSION)
    if (
        not isinstance(version, int)
        or isinstance(version, bool)
        or version > SCHEMA_VERSION
    ):
        raise CorrectionError(
            f"schema_version {version!r} is not one this build reads (up to {SCHEMA_VERSION})"
        )
    rows = data.get("corrections")
    if not isinstance(rows, list):
        raise CorrectionError("no 'corrections' list in it")
    # An entry that cannot be read is kept as a refusal, not skipped: dropping
    # it would renumber every correction after it, and `--withdraw N` would
    # then stamp the wrong one.
    corrections: list[Correction] = []
    for position, entry in enumerate(rows, start=1):
        parsed = _from_dict(entry)
        if parsed is None:
            raise CorrectionError(
                f"entry {position} is not a correction this build reads"
            )
        corrections.append(parsed)
    return corrections


def _from_dict(entry: object) -> Correction | None:
    if not isinstance(entry, dict):
        return None
    record = str(entry.get("record") or "").strip()
    action = str(entry.get("action") or "").strip()
    if record not in RECORDS or action not in ACTIONS:
        return None
    values = entry.get("set", {})
    was = entry.get("was", {})
    if not isinstance(values, dict) or not isinstance(was, dict):
        return None
    return Correction(
        record=record,
        source_file=str(entry.get("source_file") or ""),
        quote=str(entry.get("quote") or ""),
        action=action,
        values=dict(values),
        was=dict(was),
        reason=str(entry.get("reason") or ""),
        created_at=str(entry.get("created_at") or ""),
        withdrawn_at=str(entry.get("withdrawn_at") or ""),
    )


def _to_dict(item: Correction) -> dict:
    row: dict[str, Any] = {
        "record": item.record,
        "source_file": item.source_file,
        "quote": item.quote,
        "was": dict(item.was),
        "action": item.action,
        "set": dict(item.values),
        "reason": item.reason,
        "created_at": item.created_at,
    }
    if item.withdrawn_at:
        row["withdrawn_at"] = item.withdrawn_at
    return row
