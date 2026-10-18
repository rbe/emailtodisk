"""Human notes about a resolution that never reached the archive.

A phone call, a meeting, a letter that was never mailed here: the obligation
is settled and ``query --unanswered`` cannot see it. These notes are that
missing evidence. They live in ``annotations.json`` *beside* ``analysis.json``,
never inside it, because a re-analysis rewrites the latter and must not
destroy the former.

Keyed on ``(source_file, quote)`` — the same identity ``verify.py`` uses —
so a reworded description does not orphan the note. They never become events,
never enter the verified set, and never look like a cited source when
rendered. A note whose quote matches nothing is stored anyway and reported
as dangling.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.archive import timestamps
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import ANNOTATIONS_FILENAME, atomic_write_text

if TYPE_CHECKING:
    # Type-only: importing `analysis` at load time runs its package __init__,
    # which renders, which imports this module back half-initialised - the
    # cycle that stopped the `convert-pdfs` console script from starting.
    from email_to_disk.analysis.schema import SourceRef

SCHEMA_VERSION = 1


class AnnotationError(Exception):
    """A human note could not be read, was refused, or must not be overwritten."""


@dataclass(frozen=True)
class Annotation:
    """One off-channel note, attached to a cited span rather than a record key."""

    source_file: str
    quote: str
    note: str
    on: str = ""
    medium: str = ""
    participants: tuple[str, ...] = ()
    created_at: str = ""

    def matches(self, source: SourceRef) -> bool:
        return self.source_file == source.file and self.quote == source.quote


def annotations_path(unit_dir: Path) -> Path:
    return Path(unit_dir) / ANNOTATIONS_FILENAME


def load(unit_dir: Path, *, archive_root: str | Path | None = None) -> list[Annotation]:
    """Read ``annotations.json``, or an empty list when there is nothing usable.

    Missing is silence. Unreadable, not JSON, or the wrong shape warn and
    return empty so index and render never crash on a hand-edited file.
    ``add`` / ``save`` must not use this path: they refuse to overwrite
    corruption rather than clobber a human note. ``archive_root`` is what the
    warning names the file relative to; without it, the bare file name.
    """
    path = annotations_path(unit_dir)
    if not path.exists():
        return []
    try:
        return _read_strict(path)
    except AnnotationError as e:
        where = shown_path(path, archive_root) if archive_root is not None else ANNOTATIONS_FILENAME
        print(f"⚠️  Ignoring {where}: {e}")
        return []


def save(unit_dir: Path, annotations: Sequence[Annotation]) -> Path:
    """Replace the file. Refuses when the existing file is corrupt."""
    path = annotations_path(unit_dir)
    if path.exists():
        _read_strict(path)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "annotations": [_to_dict(item) for item in annotations],
    }
    return atomic_write_text(
        path, json.dumps(payload, indent=2, ensure_ascii=False)
    )


def add(
    unit_dir: Path,
    *,
    source_file: str,
    quote: str,
    note: str,
    on: str = "",
    medium: str = "",
    participants: Sequence[str] = (),
    created_at: str = "",
) -> Annotation:
    """Append a note, or return the existing identical one.

    Identity is ``(source_file, quote, on, note)``. The same quote with a
    different note is a second entry. Empty quote or note is refused. A
    corrupt file is refused rather than overwritten.
    """
    source_file = str(source_file or "").strip()
    quote = str(quote or "").strip()
    note = str(note or "").strip()
    on = str(on or "").strip()
    medium = str(medium or "").strip()
    people = tuple(str(p).strip() for p in participants if str(p).strip())
    if not quote:
        raise AnnotationError("An annotation needs a quote to attach to.")
    if not note:
        raise AnnotationError("An annotation needs a note.")

    path = annotations_path(unit_dir)
    existing = _read_strict(path) if path.exists() else []
    for item in existing:
        if (item.source_file, item.quote, item.on, item.note) == (
            source_file,
            quote,
            on,
            note,
        ):
            return item

    annotation = Annotation(
        source_file=source_file,
        quote=quote,
        note=note,
        on=on,
        medium=medium,
        participants=people,
        created_at=str(created_at or "").strip() or timestamps.now(),
    )
    save(unit_dir, (*existing, annotation))
    return annotation


def is_dangling(unit_dir: Path, source_file: str, quote: str) -> bool:
    """True when no event or action item cites this ``(file, quote)``.

    No analysis, or one that cannot be read without rewriting it, counts as
    dangling. The note is still stored; this is a warning, not a refusal.
    """
    cited = _cited_pairs(unit_dir)
    if cited is None:
        return True
    return (source_file, quote) not in cited


def resolve_unit_dirs(storage: ArchiveStorage, tokens: Sequence[str]) -> list[Path]:
    """Resolve each token to a unit directory. The first missing token raises.

    One walk per token, through ``find_unit_dir``. Callers that already know a
    folder is absent should not fall through to converting or summarising the
    rest of the archive.
    """
    found: list[Path] = []
    seen: set[Path] = set()
    for token in tokens:
        path = find_unit_dir(storage, token)
        key = path.resolve()
        if key in seen:
            continue
        seen.add(key)
        found.append(path)
    return found


def find_unit_dir(storage: ArchiveStorage, token: str) -> Path:
    """Resolve a folder name or archive-relative path to one unit directory."""
    needle = str(token or "").strip().rstrip("/\\")
    if not needle:
        raise AnnotationError(
            "annotate needs a unit folder name or an archive-relative path."
        )
    needle = needle.replace("\\", "/")
    units = list(storage.list_unit_dirs())
    relatives = [(storage.relative_dir(d).replace("\\", "/"), d) for d in units]

    exact = [d for rel, d in relatives if rel == needle]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        listed = ", ".join(rel for rel, _ in relatives if rel == needle)
        raise AnnotationError(
            f"{needle!r} names {len(exact)} units ({listed}). "
            "Pass the archive-relative path to pick one."
        )
    if "/" in needle:
        raise AnnotationError(f"No unit at {needle!r} in this archive.")

    named = [d for d in units if d.name == needle]
    if len(named) == 1:
        return named[0]
    if len(named) > 1:
        listed = ", ".join(storage.relative_dir(d) for d in named)
        raise AnnotationError(
            f"{needle!r} names {len(named)} units ({listed}). "
            "Pass the archive-relative path to pick one."
        )
    raise AnnotationError(f"No unit named {needle!r} in this archive.")


def _cited_pairs(unit_dir: Path) -> set[tuple[str, str]] | None:
    """Pairs an analysis cites, or None when there is no usable analysis.

    Reads with ``upgrade_in_place=False`` so annotate never migrates
    ``analysis.json``.
    """
    from email_to_disk.analysis import store

    if not store.analysis_path(unit_dir).exists():
        return None
    try:
        analysis = store.load(unit_dir, upgrade_in_place=False)
    except store.AnalysisStoreError:
        return None
    if analysis is None:
        return None
    pairs = {(event.source.file, event.source.quote) for event in analysis.events}
    pairs.update((item.source.file, item.source.quote) for item in analysis.action_items)
    return pairs


def _read_strict(path: Path) -> list[Annotation]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise AnnotationError(f"could not read it: {e.strerror or e}") from e
    except json.JSONDecodeError as e:
        raise AnnotationError(f"not JSON ({e})") from e
    if not isinstance(data, dict):
        raise AnnotationError("expected a JSON object")
    rows = data.get("annotations")
    if not isinstance(rows, list):
        raise AnnotationError("no 'annotations' list in it")
    notes: list[Annotation] = []
    for entry in rows:
        parsed = _from_dict(entry)
        if parsed is not None:
            notes.append(parsed)
    return notes


def _from_dict(entry: object) -> Annotation | None:
    if not isinstance(entry, dict):
        return None
    quote = str(entry.get("quote") or "").strip()
    note = str(entry.get("note") or "").strip()
    if not quote or not note:
        return None
    raw_people = entry.get("participants")
    if isinstance(raw_people, list):
        people = tuple(str(p).strip() for p in raw_people if str(p).strip())
    else:
        people = ()
    return Annotation(
        source_file=str(entry.get("source_file") or "").strip(),
        quote=quote,
        note=note,
        on=str(entry.get("on") or "").strip(),
        medium=str(entry.get("medium") or "").strip(),
        participants=people,
        created_at=str(entry.get("created_at") or "").strip(),
    )


def _to_dict(item: Annotation) -> dict:
    return {
        "source_file": item.source_file,
        "quote": item.quote,
        "on": item.on,
        "medium": item.medium,
        "participants": list(item.participants),
        "note": item.note,
        "created_at": item.created_at,
    }
