"""Mutations the people workshop applies to ``people.json``.

The file is the same one ``people --draft`` writes and ``index`` reads.
Keep, ignore, merge, attach, detach and distinct are operator verbs: this module
names both strings and never guesses that two spellings are one human.
Save, status and detach live in ``people_edit`` and are re-exported here. Extra
keys on a person row survive keep, merge, attach and save; ignore, review
and distinct drop the row because those buckets are spellings, not records.
"""

from __future__ import annotations

import sqlite3

from email_to_disk.index.people import LINK_KEY, is_address, normalise
from email_to_disk.index.people_draft import (
    _as_list,
    _people_entries,
    is_unedited_stub,
)

# Explicit aliases: the server and the tests import these names from here.
from email_to_disk.index.people_link import link_of, merged_link
from email_to_disk.index.people_edit import (
    _review_value,
    detach_alias as detach_alias,
    save_person as save_person,
    set_status as set_status,
)


FREQUENT_MENTIONS = 5
QUOTE_LIMIT = 3
ADDRESS_LIMIT = 8
CLUSTER_LIMIT = 6


def queue_items(document: dict, counts: dict[str, int]) -> list[dict]:
    """Unedited stubs and review rows, frequent names first.

    Kept rows, extra aliases and addresses are already decided and stay out.
    """
    items: list[dict] = []
    for entry in _people_entries(document):
        if not is_unedited_stub(entry):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        key = normalise(name)
        mentions = counts.get(key, 0)
        items.append(
            {
                "kind": "stub",
                "name": name,
                "mentions": mentions,
                "frequent": mentions >= FREQUENT_MENTIONS,
            }
        )
    for row in _as_list(document.get("review")):
        if not isinstance(row, dict):
            continue
        name = str(row.get("value") or "").strip()
        if not name:
            continue
        key = normalise(name)
        mentions = counts.get(key, int(row.get("mentions") or 0))
        items.append(
            {
                "kind": "review",
                "name": name,
                "mentions": mentions,
                "frequent": mentions >= FREQUENT_MENTIONS,
            }
        )
    items.sort(key=lambda item: (-int(item["mentions"]), item["name"].casefold()))
    return items


def people_names(document: dict) -> list[str]:
    names: list[str] = []
    for entry in _people_entries(document):
        name = str(entry.get("name") or "").strip()
        if name:
            names.append(name)
    return names


def ignore_name(document: dict, name: str) -> tuple[dict, str]:
    """Move one stub or review row into ignore. ``error`` is empty on success."""
    wanted = normalise(name)
    if not wanted:
        return document, "Name is empty."
    ignore = [
        str(item).strip()
        for item in _as_list(document.get("ignore"))
        if str(item).strip()
    ]
    ignore_keys = {normalise(item) for item in ignore}
    kept: list[dict] = []
    found = ""
    for entry in _people_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) == wanted:
            found = entry_name
            continue
        kept.append(entry)
    review: list[dict] = []
    for row in _as_list(document.get("review")):
        if not isinstance(row, dict):
            continue
        value = str(row.get("value") or "").strip()
        if normalise(value) == wanted:
            found = found or value
            continue
        review.append(row)
    if not found:
        return document, "That name is not in people.json."
    if wanted not in ignore_keys:
        ignore.append(found)
    return {**document, "people": kept, "review": review, "ignore": ignore}, ""


def keep_name(
    document: dict,
    name: str,
    *,
    address: str = "",
    addresses: list[str] | tuple[str, ...] = (),
) -> tuple[dict, str]:
    """Mark a stub as a person. Review rows stay in review — they are ambiguous."""
    wanted = normalise(name)
    if not wanted:
        return document, "Name is empty."
    mailboxes, err = _mailbox_list(address, addresses)
    if err:
        return document, err
    people: list[dict] = []
    found = False
    for entry in _people_entries(document):
        entry_name = str(entry.get("name") or "").strip()
        if normalise(entry_name) != wanted:
            people.append(entry)
            continue
        found = True
        aliases = [
            str(a).strip() for a in _as_list(entry.get("aliases")) if str(a).strip()
        ]
        if entry_name and entry_name not in aliases:
            aliases.insert(0, entry_name)
        seen = {normalise(item) for item in aliases}
        for mailbox in mailboxes:
            key = normalise(mailbox)
            if key in seen:
                continue
            seen.add(key)
            aliases.append(mailbox)
        people.append({**entry, "aliases": aliases, "kept": True})
    if found:
        return {**document, "people": people}, ""
    for row in _as_list(document.get("review")):
        if isinstance(row, dict) and normalise(str(row.get("value") or "")) == wanted:
            return (
                document,
                "Ambiguous names stay in review until you add distinguishing "
                "aliases (usually addresses).",
            )
    return document, "That name is not in people.json."


def _string_list(document: dict, field: str) -> list[str]:
    return [
        str(item).strip() for item in _as_list(document.get(field)) if str(item).strip()
    ]


def _mailbox_list(*parts: object) -> tuple[list[str], str]:
    """Unique email addresses, in the order they were named. Empty is allowed."""
    collected: list[str] = []
    seen: set[str] = set()
    for part in parts:
        values: list[str] = []
        if part is None or part == "":
            continue
        if isinstance(part, str):
            chunk = part.replace(";", ",")
            values = [item.strip() for item in chunk.split(",") if item.strip()]
            if len(values) == 1 and " " in values[0]:
                values = [item for item in values[0].split() if item]
        elif isinstance(part, (list, tuple)):
            values = [str(item).strip() for item in part if str(item).strip()]
        for value in values:
            if not is_address(value):
                return [], "Address must contain @."
            key = normalise(value)
            if key in seen:
                continue
            seen.add(key)
            collected.append(value)
    return collected, ""


def _drop_review(document: dict, key: str) -> list[dict]:
    kept: list[dict] = []
    for row in _as_list(document.get("review")):
        value = _review_value(row)
        if value and normalise(value) == key:
            continue
        if isinstance(row, dict):
            kept.append(row)
    return kept


def merge_names(document: dict, source: str, target: str) -> tuple[dict, str]:
    """Fold ``source`` into ``target``.

    ``source`` may be a stub or a review spelling: that is the operator saying
    this string is that person. ``target`` must already be a person row.
    """
    src_key = normalise(source)
    dst_key = normalise(target)
    if not src_key or not dst_key:
        return document, "Both names are required."
    if src_key == dst_key:
        return document, "A name cannot merge into itself."
    source_entry = None
    target_entry = None
    others: list[dict] = []
    for entry in _people_entries(document):
        key = normalise(str(entry.get("name") or ""))
        if key == src_key:
            source_entry = entry
        elif key == dst_key:
            target_entry = entry
        else:
            others.append(entry)
    review_match = next(
        (
            _review_value(row)
            for row in _as_list(document.get("review"))
            if normalise(_review_value(row)) == src_key
        ),
        "",
    )
    if source_entry is None and review_match:
        source_entry = {"name": review_match, "aliases": [review_match]}
    if target_entry is None:
        return document, "Merge into a person who is already in people.json."
    if source_entry is None:
        return document, "That name is not in people.json."
    link, problem = merged_link(source_entry, target_entry)
    if problem:
        return document, problem
    aliases: list[str] = []
    seen: set[str] = set()
    for raw in (
        str(target_entry.get("name") or ""),
        *_as_list(target_entry.get("aliases")),
        str(source_entry.get("name") or ""),
        *_as_list(source_entry.get("aliases")),
    ):
        value = str(raw).strip()
        key = normalise(value)
        if not value or key in seen:
            continue
        seen.add(key)
        aliases.append(value)
    merged = {
        **source_entry,
        **target_entry,
        **link,
        "aliases": aliases,
        "kept": True,
    }
    return {
        **document,
        "people": [merged, *others],
        "review": _drop_review(document, src_key),
    }, ""


def attach_to_address(
    document: dict,
    name: str,
    address: str = "",
    *,
    display: str = "",
    addresses: list[str] | tuple[str, ...] = (),
) -> tuple[dict, str]:
    """This spelling belongs to these mailboxes — one person."""
    wanted = normalise(name)
    if not wanted:
        return document, "Name is empty."
    mailboxes, err = _mailbox_list(address, addresses)
    if err:
        return document, err
    if not mailboxes:
        return document, "Address must contain @."
    mailbox_keys = {normalise(item) for item in mailboxes}
    label = str(display or "").strip() or str(name).strip()
    spelling = str(name).strip()
    found: dict | None = None
    found_key = ""
    others: list[dict] = []
    for entry in _people_entries(document):
        aliases = [
            str(a).strip() for a in _as_list(entry.get("aliases")) if str(a).strip()
        ]
        keys = {normalise(str(entry.get("name") or ""))} | {
            normalise(a) for a in aliases
        }
        if mailbox_keys & keys:
            entry_key = normalise(str(entry.get("name") or ""))
            if found is not None and entry_key != found_key:
                return document, "Those addresses already belong to different people."
            found = entry
            found_key = entry_key
            continue
        others.append(entry)
    existing_aliases: list[str] = []
    if found is not None:
        existing_aliases = [
            str(a).strip() for a in _as_list(found.get("aliases")) if str(a).strip()
        ]
        label = str(found.get("name") or "").strip() or label
    seen: set[str] = set()
    tidy: list[str] = []
    for raw in (label, spelling, *mailboxes, *existing_aliases):
        value = str(raw).strip()
        key = normalise(value)
        if not value or key in seen:
            continue
        seen.add(key)
        tidy.append(value)
    person = {
        **(found or {}),
        "name": label,
        "aliases": tidy,
        "kept": True,
    }
    return {
        **document,
        "people": [person, *others],
        "review": _drop_review(document, wanted),
    }, ""


def mark_distinct(document: dict, name: str) -> tuple[dict, str]:
    """These are two people: leave the string unresolved, do not offer it again."""
    wanted = normalise(name)
    if not wanted:
        return document, "Name is empty."
    found = ""
    for row in _as_list(document.get("review")):
        value = _review_value(row)
        if normalise(value) == wanted:
            found = value
            break
    if not found:
        return document, "That name is not in review."
    distinct = _string_list(document, "distinct")
    if wanted not in {normalise(item) for item in distinct}:
        distinct.append(found)
    return {
        **document,
        "review": _drop_review(document, wanted),
        "distinct": distinct,
    }, ""


def restore_name(document: dict, name: str) -> tuple[dict, str]:
    """Move a name out of ignore, back to an unedited stub."""
    wanted = normalise(name)
    if not wanted:
        return document, "Name is empty."
    ignore: list[str] = []
    found = ""
    for item in _string_list(document, "ignore"):
        if normalise(item) == wanted:
            found = item
            continue
        ignore.append(item)
    if not found:
        return document, "That name is not in ignore."
    people = _people_entries(document)
    if not any(normalise(str(entry.get("name") or "")) == wanted for entry in people):
        people.append({"name": found, "aliases": [found]})
    return {**document, "people": people, "ignore": ignore}, ""


def list_entries(document: dict, counts: dict[str, int]) -> list[dict]:
    """Everyone the file knows: people, review, ignore, distinct, topics."""
    rows: list[dict] = []
    for entry in _people_entries(document):
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        key = normalise(name)
        aliases = [
            str(a).strip() for a in _as_list(entry.get("aliases")) if str(a).strip()
        ]
        kept = bool(entry.get("kept")) or not is_unedited_stub(entry)
        address = next((item for item in aliases if is_address(item)), "")
        if not address and is_address(name):
            address = name
        rows.append(
            {
                "kind": "person",
                "status": "kept" if kept else "stub",
                "name": name,
                "aliases": aliases,
                "address": address,
                "notes": "" if entry.get("notes") is None else str(entry.get("notes")),
                "mentions": counts.get(key, 0),
                LINK_KEY: link_of(entry),
            }
        )
    for row in _as_list(document.get("review")):
        name = _review_value(row)
        if not name:
            continue
        key = normalise(name)
        mentions = 0
        if isinstance(row, dict):
            mentions = int(row.get("mentions") or 0)
        rows.append(
            {
                "kind": "review",
                "status": "review",
                "name": name,
                "aliases": [],
                "address": "",
                "mentions": counts.get(key, mentions),
            }
        )
    for name in _string_list(document, "ignore"):
        key = normalise(name)
        rows.append(
            {
                "kind": "ignore",
                "status": "ignore",
                "name": name,
                "aliases": [],
                "address": "",
                "mentions": counts.get(key, 0),
            }
        )
    for name in _string_list(document, "distinct"):
        key = normalise(name)
        rows.append(
            {
                "kind": "distinct",
                "status": "distinct",
                "name": name,
                "aliases": [],
                "address": "",
                "mentions": counts.get(key, 0),
            }
        )
    for entry in _as_list(document.get("topics")):
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        key = normalise(name)
        aliases = [
            str(a).strip() for a in _as_list(entry.get("aliases")) if str(a).strip()
        ]
        kind = str(entry.get("kind") or "place").strip() or "place"
        rows.append(
            {
                "kind": "topic",
                "status": kind,
                "name": name,
                "aliases": aliases,
                "address": "",
                "notes": "" if entry.get("notes") is None else str(entry.get("notes")),
                "mentions": counts.get(key, 0),
            }
        )
    rows.sort(key=lambda item: (-int(item["mentions"]), item["name"].casefold()))
    return rows


def _person_for_address(document: dict | None, address: str) -> str:
    if not document or not address:
        return ""
    wanted = normalise(address)
    for entry in _people_entries(document):
        keys = {normalise(str(entry.get("name") or ""))}
        keys.update(normalise(str(item)) for item in _as_list(entry.get("aliases")))
        if wanted in keys:
            return str(entry.get("name") or "").strip()
    return ""


def card_evidence(
    conn: sqlite3.Connection, name: str, document: dict | None = None
) -> dict:
    """Quotes, unit count and co-occurring addresses for one mention string."""
    key = normalise(name)
    empty = {
        "quotes": [],
        "units": 0,
        "addresses": [],
        "identities": [],
        "clusters": [],
    }
    if not key:
        return empty
    units_row = conn.execute(
        "SELECT COUNT(DISTINCT unit_id) FROM mentions WHERE normalised = ?",
        (key,),
    ).fetchone()
    units = int(units_row[0]) if units_row else 0
    quotes: list[dict] = []
    seen_quotes: set[str] = set()
    for row in conn.execute(
        """
        SELECT e.quote, e.source_file, u.path, e.date
        FROM mentions m
        JOIN events e ON e.id = m.event_id
        JOIN units u ON u.id = m.unit_id
        WHERE m.normalised = ? AND e.quote <> ''
        ORDER BY e.date DESC
        """,
        (key,),
    ):
        quote = str(row[0] or "").strip()
        if not quote or quote in seen_quotes:
            continue
        seen_quotes.add(quote)
        quotes.append(
            {
                "quote": quote,
                "source_file": str(row[1] or ""),
                "path": str(row[2] or ""),
                "date": str(row[3] or ""),
            }
        )
        if len(quotes) >= QUOTE_LIMIT:
            break
    addresses: list[dict] = []
    seen_addr: set[str] = set()
    grouped: dict[int, dict] = {}
    for row in conn.execute(
        """
        SELECT m.unit_id, u.path, u.date, p.address, p.name
        FROM mentions m
        JOIN units u ON u.id = m.unit_id
        JOIN participants p ON p.unit_id = m.unit_id
        WHERE m.normalised = ? AND p.address <> ''
        ORDER BY COALESCE(u.instant, '') DESC, m.unit_id
        """,
        (key,),
    ):
        address = str(row[3] or "").strip()
        addr_key = normalise(address)
        if not address or not is_address(address):
            continue
        unit_id = int(row[0])
        bucket = grouped.get(unit_id)
        if bucket is None:
            bucket = {
                "path": str(row[1] or ""),
                "date": str(row[2] or ""),
                "addresses": [],
                "seen": set(),
            }
            grouped[unit_id] = bucket
        if addr_key not in bucket["seen"]:
            bucket["seen"].add(addr_key)
            bucket["addresses"].append(
                {"address": address, "name": str(row[4] or "").strip()}
            )
        if addr_key not in seen_addr and len(addresses) < ADDRESS_LIMIT:
            seen_addr.add(addr_key)
            addresses.append({"address": address, "name": str(row[4] or "").strip()})
    clusters = [
        {
            "path": bucket["path"],
            "date": bucket["date"],
            "addresses": bucket["addresses"],
        }
        for bucket in grouped.values()
        if bucket["addresses"]
    ]
    clusters.sort(
        key=lambda item: (-len(item["addresses"]), str(item["date"]), item["path"])
    )
    clusters = clusters[:CLUSTER_LIMIT]
    identities: list[dict] = []
    seen_ids: set[str] = set()
    for row in conn.execute(
        """
        SELECT people.display_name, people.address, people.key
        FROM aliases
        JOIN people ON people.id = aliases.person_id
        WHERE aliases.normalised = ?
        ORDER BY people.address, people.display_name
        """,
        (key,),
    ):
        address = str(row[1] or "").strip()
        if not is_address(address):
            continue
        ident_key = normalise(address) or str(row[2] or "")
        if ident_key in seen_ids:
            continue
        seen_ids.add(ident_key)
        units_for = conn.execute(
            "SELECT COUNT(DISTINCT unit_id) FROM participants WHERE address = ?",
            (address,),
        ).fetchone()
        identities.append(
            {
                "name": str(row[0] or "").strip(),
                "address": address,
                "person": _person_for_address(document, address),
                "units": int(units_for[0]) if units_for else 0,
            }
        )
    if not identities:
        for row in conn.execute(
            """
            SELECT name, address, COUNT(DISTINCT unit_id)
            FROM participants
            WHERE name <> '' AND address <> ''
            GROUP BY name, address
            """
        ):
            if normalise(str(row[0] or "")) != key:
                continue
            address = str(row[1] or "").strip()
            if not is_address(address):
                continue
            ident_key = normalise(address)
            if ident_key in seen_ids:
                continue
            seen_ids.add(ident_key)
            identities.append(
                {
                    "name": str(row[0] or "").strip(),
                    "address": address,
                    "person": _person_for_address(document, address),
                    "units": int(row[2] or 0),
                }
            )
    return {
        "quotes": quotes,
        "units": units,
        "addresses": addresses,
        "identities": identities,
        "clusters": clusters,
    }
