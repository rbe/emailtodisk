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

A note closes its obligation only when it states an **outcome** (decided 16
November, bug 124): ``responded``, ``fulfilled`` or ``refused``. A note written
before the field existed has none and reads as ``""``; ``set_outcome`` gives it
one without retyping it. An outcome outside ``OUTCOMES`` is refused on write;
found in the file it loads as ``""`` with a warning, and a write to that file is
refused until it is fixed by hand, so a hand-edited value is never silently
dropped. The note's date (``on``) must be ``YYYY``, ``YYYY-MM`` or
``YYYY-MM-DD`` on write; a note already stored with another date still loads.

A write keeps what it does not understand (bug 123): a note's unknown keys, the
file's unknown top-level keys, and an entry the reader cannot use (a note with
no quote, a mistyped key, a stray value), in its place. A note this write does
not change is written back exactly as it was read; the one it changes keeps
every field but those changed.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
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

#: 2 added ``outcome`` and ``outcome_at``. A version-1 file reads as notes
#: with no outcome; the version is not checked on read.
SCHEMA_VERSION = 2

#: How an off-channel resolution ended. The index's relation outcomes
#: (``index.relations.OUTCOMES``) use the same three words; this module is the
#: archive's copy because ``archive`` does not import ``index``.
OUTCOMES = ("responded", "fulfilled", "refused")

# The calendar shapes a note's date may take; parse_date then rejects 2024-02-30.
_NOTE_DATE = re.compile(r"\d{4}(?:-\d{2}(?:-\d{2})?)?")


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
    #: "" (not stated) or one of ``OUTCOMES``.
    outcome: str = ""
    #: When the outcome was last set or cleared; "" when it never was.
    outcome_at: str = ""
    #: The entry as the file held it, unknown keys included; None for a note
    #: this process made. Written back with only the changed fields replaced.
    #: Not part of a note's identity, and never mutated.
    raw: dict | None = field(default=None, compare=False, repr=False)

    def matches(self, source: SourceRef) -> bool:
        return self.source_file == source.file and self.quote == source.quote


def check_outcome(value: str | None) -> str:
    """The outcome as stored, or ``AnnotationError`` when it is not one of ``OUTCOMES``."""
    outcome = str(value or "").strip().lower()
    if outcome and outcome not in OUTCOMES:
        raise AnnotationError(
            f"{str(value).strip()!r} is not an outcome: say {', '.join(OUTCOMES)}, "
            "or leave it out when the note does not say how it ended."
        )
    return outcome


def check_date(value: str | None) -> str:
    """The note's date as stored, or ``AnnotationError`` when it is not ISO.

    ``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD``, read by the rule every record date
    is (``analysis.schema.parse_date``). Empty is allowed: a note need not say
    when.
    """
    from email_to_disk.analysis.schema import parse_date

    on = str(value or "").strip()
    if on and (_NOTE_DATE.fullmatch(on) is None or parse_date(on) is None):
        raise AnnotationError(
            f"{on!r} is not a date this archive reads. Write the note's date as "
            "YYYY, YYYY-MM or YYYY-MM-DD (for example 2024-06-03)."
        )
    return on


def annotations_path(unit_dir: Path) -> Path:
    return Path(unit_dir) / ANNOTATIONS_FILENAME


def load(unit_dir: Path, *, archive_root: str | Path | None = None) -> list[Annotation]:
    """Read ``annotations.json``, or an empty list when there is nothing usable.

    Missing is silence. Unreadable, not JSON, or the wrong shape warn and
    return empty so index and render never crash on a hand-edited file.
    ``add`` / ``save`` must not use this path: they refuse to overwrite
    corruption rather than clobber a human note. ``archive_root`` is what the
    warning names the file relative to; without it, the bare file name.

    An outcome outside ``OUTCOMES`` warns and reads as not stated; the rest of
    that note, and the file, still load.
    """
    path = annotations_path(unit_dir)
    if not path.exists():
        return []
    where = (
        shown_path(path, archive_root)
        if archive_root is not None
        else ANNOTATIONS_FILENAME
    )
    try:
        document = _read_file(path)
    except AnnotationError as e:
        print(f"⚠️  Ignoring {where}: {e}")
        return []
    for problem in document.problems:
        print(f"⚠️  {where}: {problem}; read as outcome not stated.")
    skipped = len(document.unreadable_rows())
    if skipped:
        entries = "1 entry" if skipped == 1 else f"{skipped} entries"
        print(
            f"⚠️  {where}: {entries} with no quote or no note (a mistyped key?) "
            "could not be read as a note; left out here, and kept in the file."
        )
    return document.notes


def load_silently(unit_dir: Path) -> list[Annotation]:
    """The notes of ``annotations.json`` as ``load`` reads them, with no warning printed.

    For the server, which reads the file for each request and must not print a
    path. A file that is missing or cannot be read gives an empty list.
    """
    path = annotations_path(unit_dir)
    if not path.exists():
        return []
    try:
        return _read_file(path).notes
    except AnnotationError:
        return []


def save(unit_dir: Path, annotations: Sequence[Annotation]) -> Path:
    """Replace the notes. Refuses when the existing file is corrupt.

    Also refuses a note whose outcome is not in ``OUTCOMES``. A stored date is
    not re-checked here: notes written before dates were validated keep theirs.
    The file's unknown top-level keys are kept, and so is every entry it held
    that does not read as a note, after the notes given: the caller never saw
    those, so cannot have meant to drop them.
    """
    path = annotations_path(unit_dir)
    document = _read_strict(path) if path.exists() else None
    for item in annotations:
        check_outcome(item.outcome)
    rows = [_to_dict(item) for item in annotations]
    if document is not None:
        rows += document.unreadable_rows()
    return _write(path, document, rows)


def _write(path: Path, document: _Document | None, rows: list) -> Path:
    """The file with ``rows`` as its entries, every other top-level key as read."""
    payload = dict(document.top) if document is not None else {}
    payload["schema_version"] = SCHEMA_VERSION
    payload["annotations"] = rows
    return atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False))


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
    outcome: str = "",
) -> Annotation:
    """Append a note, or return the existing identical one.

    Identity is ``(source_file, quote, on, note)``. The same quote with a
    different note is a second entry. Empty quote or note is refused, as is a
    date that is not ``YYYY[-MM[-DD]]`` and an outcome outside ``OUTCOMES``. A
    corrupt file is refused rather than overwritten.

    Adding an identical note again with an outcome sets that outcome on the
    stored note; without one it leaves the stored note as it is.
    """
    source_file = str(source_file or "").strip()
    quote = str(quote or "").strip()
    note = str(note or "").strip()
    on = check_date(on)
    medium = str(medium or "").strip()
    outcome = check_outcome(outcome)
    people = tuple(str(p).strip() for p in participants if str(p).strip())
    if not quote:
        raise AnnotationError("An annotation needs a quote to attach to.")
    if not note:
        raise AnnotationError("An annotation needs a note.")

    path = annotations_path(unit_dir)
    document = _read_strict(path) if path.exists() else None
    existing = document.notes if document is not None else []
    for position, item in enumerate(existing):
        if (item.source_file, item.quote, item.on, item.note) == (
            source_file,
            quote,
            on,
            note,
        ):
            if not outcome or outcome == item.outcome:
                return item
            return _replace_outcome(path, document, position, outcome)

    created = str(created_at or "").strip() or timestamps.now()
    annotation = Annotation(
        source_file=source_file,
        quote=quote,
        note=note,
        on=on,
        medium=medium,
        participants=people,
        created_at=created,
        outcome=outcome,
        outcome_at=created if outcome else "",
    )
    rows = list(document.rows) if document is not None else []
    _write(path, document, [*rows, _to_dict(annotation)])
    return annotation


def set_outcome(
    unit_dir: Path,
    *,
    source_file: str,
    quote: str,
    outcome: str,
    on: str | None = None,
    note: str | None = None,
) -> Annotation:
    """Set (or, with ``""``, clear) the outcome of one stored note, in place.

    The note is found the way ``add`` keys it: ``(source_file, quote)``,
    narrowed by its date and its exact text when given. No match, or more than
    one, is refused and nothing is written. Its text, date, medium,
    participants and ``created_at`` are kept; ``outcome_at`` records the
    change. Setting the outcome it already has writes nothing.
    """
    source_file = str(source_file or "").strip()
    quote = str(quote or "").strip()
    outcome = check_outcome(outcome)
    if not quote:
        raise AnnotationError("Name the note by the quote it is attached to.")
    path = annotations_path(unit_dir)
    document = _read_strict(path) if path.exists() else None
    existing = document.notes if document is not None else []
    found = [
        position
        for position, item in enumerate(existing)
        if item.source_file == source_file
        and item.quote == quote
        and (on is None or item.on == str(on).strip())
        and (note is None or item.note == str(note).strip())
    ]
    if not found:
        raise AnnotationError(
            "No note against that quote in this unit"
            + (" with that date or text" if on is not None or note is not None else "")
            + ". Give the note's text to write a new one."
        )
    if len(found) > 1:
        dates = ", ".join(existing[p].on or "undated" for p in found)
        raise AnnotationError(
            f"{len(found)} notes are against that quote ({dates}). "
            "Name one by its date, or by its exact text."
        )
    position = found[0]
    if existing[position].outcome == outcome:
        return existing[position]
    return _replace_outcome(path, document, position, outcome)


def _replace_outcome(
    path: Path, document: _Document, position: int, outcome: str
) -> Annotation:
    """The note at ``position`` with a new outcome, written in its place; nothing else moves."""
    changed = replace(
        document.notes[position], outcome=outcome, outcome_at=timestamps.now()
    )
    rows = list(document.rows)
    rows[document.positions[position]] = _to_dict(changed)
    _write(path, document, rows)
    return changed


def is_dangling(
    unit_dir: Path,
    source_file: str,
    quote: str,
    *,
    archive_root: str | Path | None = None,
) -> bool:
    """True when no event or action item cites this ``(file, quote)``.

    No analysis, or one that cannot be read without rewriting it, counts as
    dangling. The note is still stored; this is a warning, not a refusal.
    ``archive_root`` is what a warning from reading the analysis names its
    file relative to.
    """
    cited = _cited_pairs(unit_dir, archive_root=archive_root)
    if cited is None:
        return True
    return (source_file, quote) not in cited


def resolve_unit_dirs(storage: ArchiveStorage, tokens: Sequence[str]) -> list[Path]:
    """Resolve each token to a unit directory. The first missing token raises.

    Each token goes through ``find_unit_dir``. Callers that already know a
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
    direct = _unit_at(storage.base_path, needle)
    if direct is not None:
        return direct
    if "/" in needle:
        raise AnnotationError(f"No unit at {needle!r} in this archive.")
    indexed = _indexed_unit_named(storage.base_path, needle)
    if indexed is not None:
        return indexed
    return _listed_unit_named(storage, needle)


def _unit_at(base_path: Path, relative: str) -> Path | None:
    """The unit folder at ``relative`` below ``base_path``, found without a walk.

    The rule is the one ``iter_unit_dirs`` walks by: no part is hidden, only
    the last part carries ``_``, and it is a folder.
    """
    parts = PurePosixPath(relative).parts
    if not parts or PurePosixPath(relative).is_absolute():
        return None
    if any(part.startswith(".") for part in parts):
        return None
    if "_" not in parts[-1] or any("_" in part for part in parts[:-1]):
        return None
    path = base_path.joinpath(*parts)
    return path if path.is_dir() else None


def _indexed_unit_named(base_path: Path, name: str) -> Path | None:
    """The one unit folder named ``name`` that the index lists and that still exists.

    None when the index is missing, lists no such unit, or lists more than
    one: the caller then lists the folders, which also finds a unit written
    after the index was built and names every unit of an ambiguous name.
    """
    from email_to_disk.index.unit_paths import indexed_unit_paths

    found = [
        path
        for path in (
            _unit_at(base_path, rel) for rel in indexed_unit_paths(base_path, name)
        )
        if path is not None
    ]
    return found[0] if len(found) == 1 else None


def _listed_unit_named(storage: ArchiveStorage, needle: str) -> Path:
    """The one unit folder named ``needle``, found by listing every unit folder."""
    named = [d for d in storage.list_unit_dirs() if d.name == needle]
    if len(named) == 1:
        return named[0]
    if len(named) > 1:
        listed = ", ".join(storage.relative_dir(d) for d in named)
        raise AnnotationError(
            f"{needle!r} names {len(named)} units ({listed}). "
            "Pass the archive-relative path to pick one."
        )
    raise AnnotationError(f"No unit named {needle!r} in this archive.")


def _cited_pairs(
    unit_dir: Path, *, archive_root: str | Path | None = None
) -> set[tuple[str, str]] | None:
    """Pairs an analysis cites, or None when there is no usable analysis.

    Reads with ``upgrade_in_place=False`` so annotate never migrates
    ``analysis.json``.
    """
    from email_to_disk.analysis import store

    if not store.analysis_path(unit_dir).exists():
        return None
    try:
        analysis = store.load(
            unit_dir, upgrade_in_place=False, archive_root=archive_root
        )
    except store.AnalysisStoreError:
        return None
    if analysis is None:
        return None
    pairs = {(event.source.file, event.source.quote) for event in analysis.events}
    pairs.update(
        (item.source.file, item.source.quote) for item in analysis.action_items
    )
    return pairs


@dataclass
class _Document:
    """``annotations.json`` as read: every top-level key, every entry in order,
    and the notes among the entries, each with its position in ``rows``."""

    top: dict
    rows: list
    notes: list[Annotation]
    positions: list[int]
    #: What was read past: an outcome outside ``OUTCOMES``.
    problems: list[str]

    def unreadable_rows(self) -> list:
        """The entries that do not read as a note, in file order."""
        taken = set(self.positions)
        return [row for index, row in enumerate(self.rows) if index not in taken]


def _read_strict(path: Path) -> _Document:
    """The file, for a writer: any problem refuses, so nothing is clobbered."""
    document = _read_file(path)
    if document.problems:
        raise AnnotationError(
            f"{ANNOTATIONS_FILENAME}: {document.problems[0]}. Fix it by hand "
            f"({', '.join(OUTCOMES)}, or remove the field); nothing was written."
        )
    return document


def _read_file(path: Path) -> _Document:
    """The file as read, or ``AnnotationError`` when it is not a notes file at all."""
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
    positions: list[int] = []
    problems: list[str] = []
    for index, entry in enumerate(rows):
        parsed = _from_dict(entry)
        if parsed is None:
            continue
        raw = str(entry.get("outcome") or "").strip()
        try:
            check_outcome(raw)
        except AnnotationError:
            problems.append(
                f"the note against {parsed.quote[:40]!r} has outcome {raw!r}, "
                f"which is not one of {', '.join(OUTCOMES)}"
            )
        notes.append(parsed)
        positions.append(index)
    return _Document(
        top=data, rows=list(rows), notes=notes, positions=positions, problems=problems
    )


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
    outcome = str(entry.get("outcome") or "").strip().lower()
    return Annotation(
        source_file=str(entry.get("source_file") or "").strip(),
        quote=quote,
        note=note,
        on=str(entry.get("on") or "").strip(),
        medium=str(entry.get("medium") or "").strip(),
        participants=people,
        created_at=str(entry.get("created_at") or "").strip(),
        outcome=outcome if outcome in OUTCOMES else "",
        outcome_at=str(entry.get("outcome_at") or "").strip(),
        raw=entry,
    )


def _to_dict(item: Annotation) -> dict:
    """The entry to write: the note as read, with only the fields that changed replaced.

    A field is replaced when the note's value differs from what its entry
    reads as, so an untouched note is written back exactly as it was, unknown
    keys, spacing and odd types included.
    """
    fields = _fields(item)
    if item.raw is None:
        return fields
    as_read = _from_dict(item.raw)
    read = _fields(as_read) if as_read is not None else {}
    entry = dict(item.raw)
    for key, value in fields.items():
        if key not in read or read[key] != value:
            entry[key] = value
    return entry


def _fields(item: Annotation) -> dict:
    return {
        "source_file": item.source_file,
        "quote": item.quote,
        "on": item.on,
        "medium": item.medium,
        "participants": list(item.participants),
        "note": item.note,
        "created_at": item.created_at,
        "outcome": item.outcome,
        "outcome_at": item.outcome_at,
    }
