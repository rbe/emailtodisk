"""Draft ``people.json`` from unresolved mentions — stubs, not merges.

``query --unresolved-people`` lists the strings a person query cannot reach and
writes nothing: a listing is how you decide whether a merge pass is worth it,
not how you perform one. This command turns that listing into a file you can
edit. Each *unknown* string becomes ``{name, aliases: [itself]}`` so you can
add the addresses that make it a person. An *ambiguous* string is never a
stub — it already names more than one identity, and writing it as one person
would be the guess the person model exists to refuse.

``shared`` strings stay out, for the same reason the listing omits them: they
name an organisation or a role. Names you have decided are not people go in
``ignore`` and are not offered again.

Feature 17 / old decision 9.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import atomic_write_text
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME, is_address, normalise
from email_to_disk.index.query import (
    QuerySpec,
    UnresolvedPeople,
    open_index,
    unresolved_people,
)


DRAFT_NOTE = (
    "Draft from unresolved mentions. Merge aliases that are one human; "
    "move names that are not people into ignore, or mark a place, role, "
    "organisation or building as a topic. Ambiguous names are in "
    "review and are not applied until you add them to people with "
    "distinguishing aliases (usually addresses)."
)
GENERATOR = "corpus people --draft"

#: Skip one-off strings by default. A name that appears once is usually noise;
#: a name that appears twice is the start of a merge candidate.
DEFAULT_MIN_MENTIONS = 2


def _as_list(value: object) -> list:
    return list(value) if isinstance(value, list) else []


def load_people_document(path: Path) -> dict | None:
    """The existing file as a mapping, or None when it is unusable.

    Missing is empty (a first draft). Unreadable JSON is None so the caller
    can refuse rather than overwrite a hand-edit it could not parse.
    """
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _ignore_keys(document: dict) -> set[str]:
    keys: set[str] = set()
    for item in _as_list(document.get("ignore")):
        key = normalise(str(item))
        if key:
            keys.add(key)
    return keys


def _topic_keys(document: dict) -> set[str]:
    keys: set[str] = set()
    for entry in _as_list(document.get("topics")):
        if not isinstance(entry, dict):
            continue
        for raw in (entry.get("name"), *_as_list(entry.get("aliases"))):
            key = normalise(str(raw or ""))
            if key:
                keys.add(key)
    return keys


def _claimed_keys(people: list) -> set[str]:
    keys: set[str] = set()
    for entry in people:
        if not isinstance(entry, dict):
            continue
        for raw in (entry.get("name"), *(_as_list(entry.get("aliases")))):
            key = normalise(str(raw or ""))
            if key:
                keys.add(key)
    return keys


def _people_entries(document: dict) -> list[dict]:
    entries: list[dict] = []
    for entry in _as_list(document.get("people")):
        if isinstance(entry, dict):
            entries.append(dict(entry))
    return entries


def build_draft(
    listing: UnresolvedPeople,
    existing: dict,
    *,
    replace: bool,
    min_mentions: int,
) -> tuple[dict, int, int]:
    """``(document, stubs_added, review_rows)``.

    ``replace`` rebuilds the people list from the listing; ``ignore`` is kept
    either way so a name you rejected does not come back.
    """
    ignore = [
        str(item).strip()
        for item in _as_list(existing.get("ignore"))
        if str(item).strip()
    ]
    ignore_keys = {normalise(item) for item in ignore}
    distinct = [
        str(item).strip()
        for item in _as_list(existing.get("distinct"))
        if str(item).strip()
    ]
    distinct_keys = {normalise(item) for item in distinct}
    people = [] if replace else _people_entries(existing)
    claimed = (
        _claimed_keys(people) | ignore_keys | distinct_keys | _topic_keys(existing)
    )

    added = 0
    review: list[dict] = []
    for group in listing.groups:
        if group.mentions < min_mentions:
            continue
        if group.normalised in claimed:
            continue
        if group.resolution == "ambiguous":
            review.append(
                {
                    "value": group.value,
                    "resolution": "ambiguous",
                    "mentions": group.mentions,
                }
            )
            continue
        people.append({"name": group.value, "aliases": [group.value]})
        claimed.add(group.normalised)
        added += 1

    document = {
        "people": people,
        "review": review,
        "ignore": ignore,
        "distinct": distinct,
        "generated_by": GENERATOR,
        "note": DRAFT_NOTE,
    }
    topics = [
        dict(entry)
        for entry in _as_list(existing.get("topics"))
        if isinstance(entry, dict) and str(entry.get("name") or "").strip()
    ]
    if topics:
        document["topics"] = topics
    # The groups are the operator's own work (ADR-0016): a draft keeps them.
    if "groups" in existing:
        document["groups"] = existing["groups"]
    return document, added, len(review)


def mention_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """How often each string occurs, including names this index already resolved.

    ``query --unresolved-people`` drops anything that is already a person. After
    ``people --draft`` and ``index``, every stub *is* a person — its own alias —
    so a count taken from that listing is empty and ``--ignore-below`` cannot
    see the junk tail. These counts keep the mentions that resolved as
    ``manual`` or ``name``.
    """
    rows = conn.execute(
        """
        SELECT normalised, COUNT(*)
        FROM mentions
        WHERE normalised <> '' AND resolution <> 'shared'
        GROUP BY normalised
        """
    )
    return {str(row[0]): int(row[1]) for row in rows}


def manual_string_count(conn: sqlite3.Connection) -> int:
    """Distinct strings this index resolved via people.json."""
    row = conn.execute(
        "SELECT COUNT(DISTINCT normalised) FROM mentions WHERE resolution = 'manual'"
    ).fetchone()
    return int(row[0]) if row else 0


def unresolved_keys(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        """
        SELECT DISTINCT normalised FROM mentions
        WHERE normalised <> '' AND resolution IN ('unknown', 'ambiguous')
        """
    )
    return {str(row[0]) for row in rows}


def is_unedited_stub(entry: dict) -> bool:
    """A draft row nobody has kept, given an address, or given an extra alias."""
    if entry.get("kept"):
        return False
    name = str(entry.get("name") or "").strip()
    aliases = [str(a).strip() for a in _as_list(entry.get("aliases")) if str(a).strip()]
    if not name or is_address(name) or any(is_address(a) for a in aliases):
        return False
    return aliases == [name] or aliases == []


def write_people_document(path: Path, document: dict) -> None:
    atomic_write_text(path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")


def ignore_below(
    document: dict,
    counts: dict[str, int],
    *,
    threshold: int,
) -> tuple[dict, int]:
    """Move unedited stubs and review rows with mentions below ``threshold`` into ignore.

    Edited rows (extra aliases, an address) stay. A stub that does not occur in
    the mention table at all is left alone — it was authored by hand, or it
    never appeared. Counts include strings this index already resolved, so a
    draft that has been indexed can still be trimmed.
    """
    ignore = [
        str(item).strip()
        for item in _as_list(document.get("ignore"))
        if str(item).strip()
    ]
    ignore_keys = {normalise(item) for item in ignore}
    kept: list[dict] = []
    moved = 0
    for entry in _people_entries(document):
        name = str(entry.get("name") or "").strip()
        key = normalise(name)
        mentions = counts.get(key, 0)
        if is_unedited_stub(entry) and key in counts and mentions < threshold:
            if key not in ignore_keys:
                ignore.append(name)
                ignore_keys.add(key)
            moved += 1
            continue
        kept.append(entry)

    review: list[dict] = []
    for row in _as_list(document.get("review")):
        if not isinstance(row, dict):
            continue
        value = str(row.get("value") or "").strip()
        key = normalise(value)
        mentions = counts.get(key, int(row.get("mentions") or 0))
        if key in counts and mentions < threshold:
            if key not in ignore_keys and value:
                ignore.append(value)
                ignore_keys.add(key)
            moved += 1
            continue
        review.append(row)

    updated = {
        **document,
        "people": kept,
        "review": review,
        "ignore": ignore,
    }
    return updated, moved


def format_counts(
    document: dict,
    counts: dict[str, int],
    unresolved: set[str] | None = None,
) -> str:
    """How the current stubs sit against mention counts, so --ignore-below has a number."""
    still_open = unresolved or set()
    unedited: list[tuple[int, str]] = []
    edited = 0
    missing = 0
    indexed_as_people = 0
    for entry in _people_entries(document):
        name = str(entry.get("name") or "").strip()
        key = normalise(name)
        if not is_unedited_stub(entry):
            edited += 1
            continue
        if key not in counts:
            missing += 1
            continue
        if key not in still_open:
            indexed_as_people += 1
        unedited.append((counts[key], name))
    buckets: dict[int, int] = {}
    for mentions, _name in unedited:
        buckets[mentions] = buckets.get(mentions, 0) + 1
    lines = [
        f"{len(_people_entries(document))} people, {len(_as_list(document.get('review')))} in "
        f"review, {len(_as_list(document.get('ignore')))} ignored."
    ]
    if edited:
        lines.append(
            f"{edited} already have extra aliases or an address (not counted)."
        )
    if missing:
        lines.append(f"{missing} unedited stub(s) do not occur in this index.")
    if indexed_as_people:
        lines.append(
            f"{indexed_as_people} unedited stub(s) already resolve in this index "
            "(they became people when you last ran index). --ignore-below still sees them."
        )
    if not buckets:
        lines.append("No unedited stubs with mentions.")
        return "\n".join(lines)
    lines.append("Unedited stubs by mention count:")
    width = max(len(str(n)) for n in buckets)
    for mentions in sorted(buckets):
        lines.append(f"  {mentions:>{width}}  {buckets[mentions]}")
    return "\n".join(lines)


def run_people(settings, args=None) -> None:
    """``corpus people``. Writes ``people.json``; makes no model calls."""
    draft = bool(getattr(args, "draft", False) if args is not None else False)
    show_counts = bool(getattr(args, "counts", False) if args is not None else False)
    raw_below = getattr(args, "ignore_below", None) if args is not None else None
    ignore_threshold = int(raw_below) if raw_below is not None else None
    actions = sum((draft, show_counts, ignore_threshold is not None))
    if actions == 0:
        print("people needs --draft, --counts or --ignore-below.")
        return
    if actions > 1:
        print("Choose one: --draft, --counts or --ignore-below.")
        return

    from email_to_disk.archive.storage import ArchiveStorage

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    path = storage.base_path / MANUAL_PEOPLE_FILENAME

    if not draft:
        existing = load_people_document(path)
        if existing is None:
            print(
                f"{MANUAL_PEOPLE_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than overwriting a merge file."
            )
            return
        if not path.exists():
            print(
                f"No {MANUAL_PEOPLE_FILENAME}. Draft one first:  corpus people --draft"
            )
            return
        conn = open_index(storage.base_path)
        if conn is None:
            return
        try:
            counts = mention_counts(conn)
            still_open = unresolved_keys(conn)
        finally:
            conn.close()
        if show_counts:
            print(format_counts(existing, counts, still_open))
            return
        if ignore_threshold < 1:
            print("--ignore-below must be at least 1.")
            return
        # people_groups imports this module, so a top-level import is a cycle.
        from email_to_disk.index.people_groups import follow_people

        document, moved = ignore_below(existing, counts, threshold=ignore_threshold)
        document = follow_people(existing, document)
        atomic_write_text(
            path, json.dumps(document, indent=2, ensure_ascii=False) + "\n"
        )
        print(
            f"Moved {moved} name(s) to ignore (mentions < {ignore_threshold}). "
            f"{len(document['people'])} people remain, "
            f"{len(document['ignore'])} ignored."
        )
        print("Then:  corpus index")
        return

    add = bool(getattr(args, "add", False) if args is not None else False)
    replace = bool(getattr(args, "replace", False) if args is not None else False)
    if add and replace:
        print("Choose one: --add (keep edits) or --force (replace the people list).")
        return
    raw_min = getattr(args, "min_mentions", None) if args is not None else None
    min_mentions = DEFAULT_MIN_MENTIONS if raw_min is None else int(raw_min)
    if min_mentions < 1:
        print("--min-mentions must be at least 1.")
        return

    existing = load_people_document(path)
    if existing is None:
        print(
            f"{MANUAL_PEOPLE_FILENAME} exists but is not readable JSON. "
            "Fix it by hand rather than overwriting a merge file."
        )
        return
    if path.exists() and not add and not replace:
        print(
            f"{MANUAL_PEOPLE_FILENAME} already exists. "
            "Pass --add to append new unknown stubs, or --force to replace "
            "the people list (ignore is kept)."
        )
        return

    conn = open_index(storage.base_path)
    if conn is None:
        return
    try:
        listing = unresolved_people(conn, QuerySpec(unresolved_people=True, limit=0))
        leftover_manual = manual_string_count(conn)
    finally:
        conn.close()

    document, added, review_n = build_draft(
        listing, existing, replace=replace, min_mentions=min_mentions
    )
    if leftover_manual and not document["people"]:
        print(
            f"This index still resolves {leftover_manual} name(s) via a previous "
            "people.json, so unknown stubs look empty. Wrote nothing. Rebuild, "
            "then draft:"
        )
        print("  corpus index")
        print("  corpus people --draft")
        return
    atomic_write_text(path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    print(
        f"Wrote {len(document['people'])} people stub(s) to "
        f"{shown_path(path, storage.archive_root)} "
        f"({added} new, {review_n} in review, {len(document['ignore'])} ignored)."
    )
    print(
        "Edit aliases that are one human; move names that are not people into "
        '"ignore". Then:  corpus index'
    )
