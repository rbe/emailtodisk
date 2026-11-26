"""Editor verbs for a person row in ``people.json``.

Save and status sit here so ``people_queue`` stays the queue, merge and
list. Extra keys on a person row survive save; ignore, review and distinct
still drop the row because those buckets are spellings, not records.
"""

from __future__ import annotations

from email_to_disk.index.people import is_address, normalise
from email_to_disk.index.people_draft import _as_list, _people_entries


TOPIC_KINDS = ("place", "role", "org", "building")
TOPIC_LABELS = {
    "place": "place",
    "role": "role",
    "org": "organisation",
    "building": "building",
}
TOPIC_BUTTON_LABELS = {
    "place": "Place",
    "role": "Role",
    "org": "Organisation",
    "building": "Building",
}
PERSON_STATUSES = (
    ("kept", "kept person"),
    ("stub", "stub (back in the queue)"),
    ("ignore", "ignore"),
    ("review", "review (identity question)"),
    ("distinct", "two different people"),
    ("place", "place"),
    ("role", "role"),
    ("org", "organisation"),
    ("building", "building"),
)


def save_person(
    document: dict,
    name: str,
    *,
    aliases: list[str],
    address: str = "",
    notes: str = "",
    display: str = "",
) -> tuple[dict, str]:
    """Replace aliases, notes and display name on an existing person row."""
    wanted = normalise(name)
    if not wanted:
        return document, "Name is empty."
    tidy = [str(item).strip() for item in aliases if str(item).strip()]
    extra = str(address or "").strip()
    if extra:
        if not is_address(extra):
            return document, "Address must contain @."
        if extra not in tidy:
            tidy.append(extra)
    notes_text = "" if notes is None else str(notes)
    display_name = str(display or "").strip()
    people: list[dict] = []
    found = False
    for entry in _people_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) != wanted:
            people.append(entry)
            continue
        found = True
        new_name = (
            display_name if display_name and display_name != entry_name else entry_name
        )
        if new_name != entry_name and _display_taken(document, new_name, skip=wanted):
            return document, "That name already belongs to another person."
        if new_name and new_name not in tidy:
            tidy.insert(0, new_name)
        if entry_name and entry_name not in tidy:
            at = 1 if new_name and tidy and tidy[0] == new_name else 0
            tidy.insert(at, entry_name)
        people.append(
            {
                **entry,
                "name": new_name,
                "aliases": tidy or [new_name or entry_name],
                "notes": notes_text,
                "kept": True,
            }
        )
    if found:
        return {**document, "people": people}, ""
    return _save_topic(
        document,
        name,
        aliases=tidy,
        notes=notes_text,
        display=display_name,
    )


def detach_alias(document: dict, name: str, alias: str) -> tuple[dict, str]:
    """Drop one identity from a person.

    A leftover name becomes a stub so it can be filed again. An address is
    only removed; it is not a person by itself. The display name stays.
    """
    wanted = normalise(name)
    dropped = str(alias or "").strip()
    drop_key = normalise(dropped)
    if not wanted or not drop_key:
        return document, "Name and identity are required."
    if drop_key == wanted:
        return (
            document,
            "The display name is the person. Rename it instead of removing it.",
        )
    people: list[dict] = []
    found = False
    for entry in _people_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) != wanted:
            people.append(entry)
            continue
        found = True
        aliases = [
            str(item).strip()
            for item in _as_list(entry.get("aliases"))
            if str(item).strip() and normalise(item) != drop_key
        ]
        if entry_name and entry_name not in aliases:
            aliases.insert(0, entry_name)
        people.append({**entry, "aliases": aliases})
    if not found:
        return document, "That name is not in people.json."
    if not is_address(dropped) and not _display_taken(document, dropped, skip=wanted):
        occupied = {normalise(item) for item in _string_list(document, "ignore")}
        occupied.update(normalise(item) for item in _string_list(document, "distinct"))
        occupied.update(
            normalise(_review_value(row)) for row in _as_list(document.get("review"))
        )
        if drop_key not in occupied:
            people.append({"name": dropped, "aliases": [dropped]})
    return {**document, "people": people}, ""


def set_status(document: dict, name: str, status: str) -> tuple[dict, str]:
    """Move a spelling between kept, stub, ignore, review, distinct and collectives."""
    from email_to_disk.index.people_queue import (
        ignore_name,
        keep_name,
        mark_distinct,
        restore_name,
    )

    wanted_status = str(status or "").strip().casefold()
    if wanted_status in TOPIC_KINDS:
        return mark_topic(document, name, wanted_status)
    if wanted_status not in {"kept", "stub", "ignore", "review", "distinct"}:
        return document, (
            "Status must be kept, stub, ignore, review, distinct, "
            "place, role, org or building."
        )
    wanted = normalise(name)
    if not wanted:
        return document, "Name is empty."
    if wanted_status == "ignore":
        document, err = ignore_name(document, name)
        if not err:
            return document, err
        document, err = _topic_to_stub(document, name)
        if err:
            return document, err
        return ignore_name(document, name)
    if wanted_status == "kept":
        if _in_ignore(document, wanted):
            document, err = restore_name(document, name)
            if err:
                return document, err
        document, err = keep_name(document, name)
        if not err:
            return document, err
        document, err = _topic_to_stub(document, name)
        if err:
            return document, err
        return keep_name(document, name)
    if wanted_status == "stub":
        document, err = _unkeep_person(document, name)
        if not err:
            return document, err
        return _spelling_to_stub(document, name)
    if wanted_status == "review":
        return _move_to_review(document, name)
    return mark_distinct(document, name)


def _display_taken(document: dict, display: str, *, skip: str) -> bool:
    key = normalise(display)
    if not key:
        return False
    for entry in _people_entries(document):
        entry_key = normalise(str(entry.get("name") or ""))
        if entry_key and entry_key != skip and entry_key == key:
            return True
    return False


def _string_list(document: dict, field: str) -> list[str]:
    return [
        str(item).strip() for item in _as_list(document.get(field)) if str(item).strip()
    ]


def _review_value(row: object) -> str:
    if not isinstance(row, dict):
        return ""
    return str(row.get("value") or "").strip()


def _in_ignore(document: dict, wanted: str) -> bool:
    return wanted in {normalise(item) for item in _string_list(document, "ignore")}


def _unkeep_person(document: dict, name: str) -> tuple[dict, str]:
    from email_to_disk.index.people_queue import restore_name

    wanted = normalise(name)
    if _in_ignore(document, wanted):
        return restore_name(document, name)
    people: list[dict] = []
    found = False
    for entry in _people_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) != wanted:
            people.append(entry)
            continue
        found = True
        people.append({**entry, "kept": False})
    if not found:
        return document, "That name is not in people.json."
    return {**document, "people": people}, ""


def _spelling_to_stub(document: dict, name: str) -> tuple[dict, str]:
    """Review, distinct, ignore or a collective becomes an unedited stub."""
    wanted = normalise(name)
    found, aliases, notes, lifted = _lift_spelling(document, wanted)
    if not found:
        return document, "That name is not in people.json."
    people = _people_entries(lifted)
    if not any(normalise(str(entry.get("name") or "")) == wanted for entry in people):
        row = {"name": found, "aliases": aliases or [found]}
        if notes:
            row["notes"] = notes
        people.append(row)
    return {**lifted, "people": people}, ""


def _move_to_review(document: dict, name: str) -> tuple[dict, str]:
    """The spelling is an identity question, not a person record."""
    from email_to_disk.index.people_queue import restore_name

    wanted = normalise(name)
    if _in_ignore(document, wanted):
        document, err = restore_name(document, name)
        if err:
            return document, err
    found = ""
    people: list[dict] = []
    for entry in _people_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) == wanted:
            found = entry_name
            continue
        people.append(entry)
    distinct: list[str] = []
    for item in _string_list(document, "distinct"):
        if normalise(item) == wanted:
            found = found or item
            continue
        distinct.append(item)
    review: list[dict] = []
    already = False
    mentions = 0
    for row in _as_list(document.get("review")):
        value = _review_value(row)
        if value and normalise(value) == wanted:
            already = True
            found = found or value
            if isinstance(row, dict):
                mentions = int(row.get("mentions") or 0)
                review.append(row)
            continue
        if isinstance(row, dict):
            review.append(row)
    if not found:
        document, err = _topic_to_stub(document, name)
        if err:
            return document, "That name is not in people.json."
        return _move_to_review(document, name)
    if not already:
        review.append({"value": found, "mentions": mentions})
    return {
        **document,
        "people": people,
        "review": review,
        "ignore": _string_list(document, "ignore"),
        "distinct": distinct,
    }, ""


def topic_kind(document: dict, name: str) -> str:
    """The collective kind for this spelling, or empty if it is not a topic."""
    wanted = normalise(name)
    if not wanted:
        return ""
    for entry in _topic_entries(document):
        keys = {normalise(str(entry.get("name") or ""))}
        keys.update(
            normalise(str(item))
            for item in _as_list(entry.get("aliases"))
            if str(item).strip()
        )
        if wanted in keys:
            kind = str(entry.get("kind") or "place").strip().casefold()
            return kind if kind in TOPIC_KINDS else "place"
    return ""


def mark_topic(document: dict, name: str, kind: str) -> tuple[dict, str]:
    """The spelling names a place, role, organisation or building, not a person."""
    wanted_kind = str(kind or "").strip().casefold()
    if wanted_kind not in TOPIC_KINDS:
        return document, "Kind must be place, role, org or building."
    wanted = normalise(name)
    if not wanted:
        return document, "Name is empty."
    found, aliases, notes, document = _lift_spelling(document, wanted)
    if not found:
        return document, "That name is not in people.json."
    topics: list[dict] = []
    replaced = False
    for entry in _topic_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) == wanted:
            topics.append(
                {
                    **entry,
                    "name": found,
                    "aliases": aliases or entry.get("aliases") or [found],
                    "kind": wanted_kind,
                    "notes": notes
                    if notes is not None
                    else str(entry.get("notes") or ""),
                }
            )
            replaced = True
            continue
        topics.append(entry)
    if not replaced:
        topics.append(
            {
                "name": found,
                "aliases": aliases or [found],
                "kind": wanted_kind,
                "notes": notes or "",
            }
        )
    return {**document, "topics": topics}, ""


def _topic_entries(document: dict) -> list[dict]:
    rows: list[dict] = []
    for entry in _as_list(document.get("topics")):
        if isinstance(entry, dict) and str(entry.get("name") or "").strip():
            rows.append(dict(entry))
    return rows


def _save_topic(
    document: dict,
    name: str,
    *,
    aliases: list[str],
    notes: str,
    display: str,
) -> tuple[dict, str]:
    wanted = normalise(name)
    topics: list[dict] = []
    found = False
    for entry in _topic_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) != wanted:
            topics.append(entry)
            continue
        found = True
        new_name = display if display and display != entry_name else entry_name
        tidy = list(aliases)
        if new_name and new_name not in tidy:
            tidy.insert(0, new_name)
        if entry_name and entry_name not in tidy:
            tidy.insert(1 if tidy and tidy[0] == new_name else 0, entry_name)
        topics.append(
            {
                **entry,
                "name": new_name,
                "aliases": tidy or [new_name or entry_name],
                "notes": notes,
            }
        )
    if not found:
        return document, "That name is not in people.json."
    return {**document, "topics": topics}, ""


def _topic_to_stub(document: dict, name: str) -> tuple[dict, str]:
    wanted = normalise(name)
    topics: list[dict] = []
    found = ""
    aliases: list[str] = []
    for entry in _topic_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) == wanted:
            found = entry_name
            aliases = [
                str(item).strip()
                for item in _as_list(entry.get("aliases"))
                if str(item).strip()
            ]
            continue
        topics.append(entry)
    if not found:
        return document, "That name is not in people.json."
    people = _people_entries(document)
    if not any(normalise(str(entry.get("name") or "")) == wanted for entry in people):
        people.append({"name": found, "aliases": aliases or [found]})
    return {**document, "people": people, "topics": topics}, ""


def _lift_spelling(
    document: dict, wanted: str
) -> tuple[str, list[str], str | None, dict]:
    """Take a spelling out of people/review/ignore/distinct/topics."""
    found = ""
    aliases: list[str] = []
    notes: str | None = None
    people: list[dict] = []
    for entry in _people_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) == wanted:
            found = entry_name
            aliases = [
                str(item).strip()
                for item in _as_list(entry.get("aliases"))
                if str(item).strip()
            ]
            notes = "" if entry.get("notes") is None else str(entry.get("notes"))
            continue
        people.append(entry)
    review: list[dict] = []
    for row in _as_list(document.get("review")):
        value = _review_value(row)
        if value and normalise(value) == wanted:
            found = found or value
            continue
        if isinstance(row, dict):
            review.append(row)
    ignore: list[str] = []
    for item in _string_list(document, "ignore"):
        if normalise(item) == wanted:
            found = found or item
            continue
        ignore.append(item)
    distinct: list[str] = []
    for item in _string_list(document, "distinct"):
        if normalise(item) == wanted:
            found = found or item
            continue
        distinct.append(item)
    topics: list[dict] = []
    for entry in _topic_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) == wanted:
            found = found or entry_name
            aliases = aliases or [
                str(item).strip()
                for item in _as_list(entry.get("aliases"))
                if str(item).strip()
            ]
            notes = str(entry.get("notes") or "") if notes is None else notes
            continue
        topics.append(entry)
    return (
        found,
        aliases,
        notes,
        {
            **document,
            "people": people,
            "review": review,
            "ignore": ignore,
            "distinct": distinct,
            "topics": topics,
        },
    )
