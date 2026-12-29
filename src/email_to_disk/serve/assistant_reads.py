"""What the read tools of the OrgMe assistant answer (ADR-2026-12-22-z3g).

OrgMe passes at most 20,000 characters of a tool answer on to the model, and
the routes of the pages answer more than that. These answers hold what a model
needs to answer a question and to name a record, and each stays below
``ANSWER_CHARS``. An answer that leaves something out says so and says where
the next part starts. Nothing here writes a file.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive import annotations
from email_to_disk.archive.storage import BODY_FILENAME, ArchiveStorage
from email_to_disk.archive.units import UnitKind
from email_to_disk.index.disputes import (
    DISPUTES_FILENAME,
    dispute_entries,
    load_disputes_document,
)
from email_to_disk.index.people import normalise
from email_to_disk.index.people_draft import load_people_document, mention_counts
from email_to_disk.index.people_groups import group_entries
from email_to_disk.index.people_queue import list_entries
from email_to_disk.index.query import HIT_ROLES, search
from email_to_disk.index.query_command import index_unavailable, open_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec, date_refusal
from email_to_disk.index.unit_view import unit_detail, unit_file_target
from email_to_disk.serve.groups import PEOPLE_UNREADABLE, people_path

Answer = tuple[int, dict]
Query = Mapping[str, str]

#: The most characters of one answer. OrgMe cuts at 20,000.
ANSWER_CHARS = 18_000
#: The most characters of one part of a text, before JSON escapes it.
TEXT_CHARS = 12_000
_LONG_CHARS = 3_000
_SHORT_CHARS = 400
_UNITS = 10
_RECORDS_OF_A_HIT = 5
_PASSAGES_OF_A_HIT = 2
_PEOPLE = 20
_NAMES = 30
_NOTES = 5
#: The most digits of a place to start from: no archive holds more of anything.
_DIGITS = 9
#: The room of each part of ``read_unit``, so that a record always fits too.
_TEXT_ROOM = 4_000
_PARTICIPANTS_ROOM = 1_500
_OWNER_ROOM = 1_500
_FILES_ROOM = 2_500

#: The files whose bytes are text. The text of another file is in the sidecar
#: that ``convert`` wrote beside it.
TEXT_SUFFIXES = frozenset(
    {".md", ".txt", ".csv", ".html", ".htm", ".ics", ".vcf", ".vtt", ".srt", ".xml"}
)


OFFSET_REFUSED = "offset must be a whole number of 0 or more."


def _error(status: int, message: str) -> Answer:
    return status, {"error": message}


def shortened(value: object, limit: int = _SHORT_CHARS) -> str:
    """``value`` as text of at most ``limit`` characters, marked when it was cut."""
    text = str(value or "")
    return text if len(text) <= limit else f"{text[:limit]}…"


def _filled(fields: dict) -> dict:
    """``fields`` without the empty ones: a model reads a missing key as nothing known."""
    return {
        key: value for key, value in fields.items() if value not in ("", None, [], {})
    }


def _size(value: object) -> int:
    """The length of ``value`` as OrgMe counts it: JSON in UTF-16 units, where an emoji is two."""
    return len(json.dumps(value, ensure_ascii=False).encode("utf-16-le")) // 2


def _fitting(items: list, room: int) -> list:
    """The first of ``items`` that fit into ``room`` characters, in their order."""
    kept: list = []
    for item in items:
        room -= _size(item) + 2
        if room < 0:
            break
        kept.append(item)
    return kept


def _start(query: Query, name: str) -> int | None:
    """A place to start from: 0 when it is missing, None when it is no whole number."""
    text = str(query.get(name) or "").strip()
    if not text:
        return 0
    if len(text) > _DIGITS or not text.isascii() or not text.isdigit():
        return None
    return int(text)


def _names(value: str | None) -> tuple[str, ...]:
    text = str(value or "").strip()
    return (text,) if text else ()


# -- search -------------------------------------------------------------------


def records_answer(root: Path, query: Query, *, word_list: str = "") -> Answer:
    """The units that match the question, each with its matching records and passages."""
    return _search_answer(
        root,
        query,
        QuerySpec(
            person=_names(query.get("person")),
            said_by=_names(query.get("said_by")),
            said_to=_names(query.get("said_to")),
            group=str(query.get("group") or "").strip(),
            text=str(query.get("text") or "").strip(),
            kinds=_names(query.get("kind")),
            source_kinds=_names(query.get("source_kind")),
            since=str(query.get("since") or "").strip(),
            until=str(query.get("until") or "").strip(),
            said_since=str(query.get("said_since") or "").strip(),
            said_until=str(query.get("said_until") or "").strip(),
            word_list=word_list,
        ),
    )


def unanswered_answer(root: Path, query: Query) -> Answer:
    """The requests, commitments, deadlines, and payments that nothing in the archive closes."""
    return _search_answer(
        root,
        query,
        QuerySpec(
            person=_names(query.get("person")),
            kinds=_names(query.get("kind")),
            since=str(query.get("since") or "").strip(),
            until=str(query.get("until") or "").strip(),
            unanswered=True,
        ),
    )


def _spec_problem(spec: QuerySpec) -> str:
    kinds = [member.value for member in EventKind]
    if set(spec.kinds) - set(kinds):
        return f"kind is one of {', '.join(kinds)}."
    source_kinds = [member.value for member in UnitKind]
    if set(spec.source_kinds) - set(source_kinds):
        return f"source_kind is one of {', '.join(source_kinds)}."
    return date_refusal(spec)


def _search_answer(root: Path, query: Query, spec: QuerySpec) -> Answer:
    offset = _start(query, "offset")
    if offset is None:
        return _error(400, OFFSET_REFUSED)
    problem = _spec_problem(spec)
    if problem:
        return _error(400, problem)
    spec = replace(spec, limit=_UNITS, offset=offset, passages=_PASSAGES_OF_A_HIT)
    conn = open_index(root, quiet=True)
    if conn is None:
        return _error(404, index_unavailable(root))
    try:
        found = render_json(search(conn, spec), spec)
    finally:
        conn.close()
    return 200, _hits(found, offset)


def _hits(found: dict, offset: int) -> dict:
    answer = {
        "matched_units": found["matched_units"],
        "matched_records": found["matched_records"],
        "notes": [shortened(note) for note in found["notes"][:_NOTES]],
    }
    units = _fitting(
        [_hit(unit) for unit in found["units"]], ANSWER_CHARS - _size(answer) - 100
    )
    following = offset + len(units)
    more = following < found["matched_units"] and bool(units)
    return {**answer, "units": units, "next_offset": following if more else None}


def _hit(unit: dict) -> dict:
    records = unit["records"]
    return _filled(
        {
            "path": unit["path"],
            "date": unit["date_shown"] or unit["date"],
            "subject": shortened(unit["subject"], 200),
            "source_kind": unit["source_kind"],
            "gist": shortened(unit["gist"]),
            "participants": _participants(unit["participants"], 6),
            "records": [_record_hit(record) for record in records[:_RECORDS_OF_A_HIT]],
            "records_left_out": max(0, len(records) - _RECORDS_OF_A_HIT) or None,
            "passages": [_passage(passage) for passage in unit["passages"]],
        }
    )


def _participants(people: list[dict], limit: int) -> list[dict]:
    return [
        _filled(
            {
                "name": shortened(person["name"], 100),
                "address": shortened(person["address"], 100),
                "role": person["role"],
            }
        )
        for person in people[:limit]
    ]


def _parties(roles: Mapping[str, list[dict]]) -> dict:
    """Each role with the persons that hold it, by the name a reader knows them by."""
    return {
        role: [shortened(party["person"] or party["value"], 100) for party in held[:3]]
        for role in HIT_ROLES
        if (held := roles.get(role))
    }


def _record_hit(record: dict) -> dict:
    return _filled(
        {
            "position": record["ordinal"],
            "kind": record["kind"],
            "date": record["date"],
            "description": shortened(record["description"]),
            "amount": record["amount"],
            "currency": record["currency"],
            "file": record["source"],
            "quote": shortened(record["quote"]),
            "said_at": record["said_at_shown"],
            "verified": record["verified"],
            "review": record["review"],
            "possibly_answered": record.get("possibly_answered") or None,
            "note_texts": [
                shortened(note["note"], 200) for note in record.get("notes", [])[:3]
            ],
            **_parties(record["roles"]),
        }
    )


def _passage(passage: dict) -> dict:
    return _filled(
        {
            "file": passage["file"],
            "text": shortened(passage["snippet"]),
            "said_at": passage["said_at_shown"],
            **_parties(passage["roles"]),
        }
    )


# -- one unit and its texts -----------------------------------------------------


def unit_answer(storage: ArchiveStorage, query: Query) -> Answer:
    """One unit: who, when, its text, its records, its notes, and its files."""
    first_record = _start(query, "records_from")
    first_file = _start(query, "files_from")
    if first_record is None or first_file is None:
        return _error(
            400, "records_from and files_from must be whole numbers of 0 or more."
        )
    detail = unit_detail(storage, str(query.get("path") or ""))
    if detail.get("error"):
        return _error(int(detail.get("status") or 404), str(detail["error"]))
    answer = {
        **_unit_head(detail),
        **_newest(
            "action_items", [_unit_action_item(i) for i in detail["action_items"]]
        ),
        **_newest("notes", _unit_notes(storage, detail["path"])),
        **_newest(
            "corrections",
            [
                _unit_correction(i)
                for i in detail["corrections"]
                if not i["withdrawn_at"]
            ],
        ),
        **_part(
            "files", [_unit_file(i) for i in detail["files"]], first_file, _FILES_ROOM
        ),
    }
    room = ANSWER_CHARS - _size(answer) - 100
    records = [_unit_record(record) for record in detail["events"]]
    return 200, {**answer, **_part("records", records, first_record, room)}


def _part(name: str, items: list, first: int, room: int) -> dict:
    """The items from ``first`` on that fit, how many there are, and where the next part starts."""
    kept = _fitting(items[first:], room)
    following = first + len(kept)
    return {
        name: kept,
        f"{name}_total": len(items),
        f"next_{name}_from": following if kept and following < len(items) else None,
    }


def _newest(name: str, items: list) -> dict:
    """The newest items that fit, newest first, and how many older ones are left out."""
    kept = _fitting(items[::-1], _OWNER_ROOM)
    return _filled({name: kept, f"{name}_left_out": len(items) - len(kept) or None})


def _unit_head(detail: dict) -> dict:
    body = detail["body"]
    return _filled(
        {
            "path": detail["path"],
            "date": detail["date_shown"] or detail["date"],
            "subject": shortened(detail["subject"], 200),
            "source_kind": detail["source_kind"],
            "source_url": detail["origin"].get("url", ""),
            "register": detail["register"],
            "gist": shortened(detail["gist"], 500),
            "participants": _fitting(
                _participants(detail["participants"], 10), _PARTICIPANTS_ROOM
            ),
            "text": _text_within(
                shortened(body or detail["summary"], _LONG_CHARS), _TEXT_ROOM
            ),
            "text_file": f"{detail['path']}/{BODY_FILENAME}" if body else "",
        }
    )


def _unit_record(record: dict) -> dict:
    source = record.get("source") or {}
    return _filled(
        {
            "position": record["ordinal"],
            "kind": record["kind"],
            "subtype": record["subtype"],
            "date": record["date"],
            "description": shortened(record["description"]),
            "actors": [shortened(actor, 100) for actor in record["actors"][:5]],
            "amount": record["amount"],
            "currency": record["currency"],
            "file": source.get("file"),
            "quote": shortened(source.get("quote")),
            "verified": record["verified"],
            "review": record["review"],
        }
    )


def _unit_action_item(item: dict) -> dict:
    return _filled(
        {
            "position": item["ordinal"],
            "description": shortened(item["description"], 200),
            "owner": shortened(item["owner"], 100),
            "due": item["due"],
            "review": item["review"],
        }
    )


def _unit_notes(storage: ArchiveStorage, path: str) -> list[dict]:
    stored = annotations.load_silently(Path(storage.base_path) / path)
    return [
        _filled(
            {
                "number": number,
                "file": note.source_file,
                "quote": shortened(note.quote, 200),
                "note": shortened(note.note, 200),
                "on": note.on,
                "outcome": note.outcome,
            }
        )
        for number, note in enumerate(stored, start=1)
    ]


def _unit_correction(item: dict) -> dict:
    return _filled(
        {
            "number": item["number"],
            "record": item["record"],
            "position": item["index"],
            "action": item["action"],
            "set": {name: shortened(value, 200) for name, value in item["set"].items()},
            "reason": shortened(item["reason"], 200),
        }
    )


def _unit_file(item: dict) -> dict:
    return {
        "path": shortened(item["path"], 300),
        "readable": Path(item["filename"]).suffix.lower() in TEXT_SUFFIXES,
    }


def text_answer(storage: ArchiveStorage, query: Query) -> Answer:
    """One part of the text of a file of a unit, from the character ``offset`` on."""
    offset = _start(query, "offset")
    if offset is None:
        return _error(400, OFFSET_REFUSED)
    root, target, refusal = unit_file_target(storage, str(query.get("path") or ""))
    if refusal:
        return _error(int(refusal["status"]), str(refusal["error"]))
    if target.suffix.lower() not in TEXT_SUFFIXES:
        return _error(
            400,
            f"{target.name} is not a text file. read_unit marks the files of its "
            "unit that are readable; the text of a document is in the file that "
            "convert wrote beside it.",
        )
    with target.open(encoding="utf-8", errors="replace", newline="") as handle:
        handle.read(offset)
        ahead = handle.read(TEXT_CHARS + 1)
    text = _text_within(ahead[:TEXT_CHARS], ANSWER_CHARS - 1_000)
    return 200, {
        "path": str(target.relative_to(root)),
        "offset": offset,
        "text": text,
        "next_offset": offset + len(text) if len(ahead) > len(text) else None,
    }


def _text_within(text: str, room: int) -> str:
    """``text``, halved until it fits: JSON escapes quotes and line ends."""
    while _size(text) > room:
        text = text[: len(text) // 2]
    return text


# -- people and groups -------------------------------------------------------------


def _with_people(root: Path, answer: Callable[[dict], dict]) -> Answer:
    document = load_people_document(people_path(root))
    if document is None:
        return _error(409, PEOPLE_UNREADABLE)
    return 200, answer(document)


def people_answer(root: Path, query: Query) -> Answer:
    """The persons whose name, alias, or address holds ``q``, most mentions first."""
    wanted = normalise(str(query.get("q") or ""))
    offset = _start(query, "offset")
    if not wanted:
        return _error(400, "q is required.")
    if offset is None:
        return _error(400, OFFSET_REFUSED)
    return _with_people(
        root, lambda document: _people_found(root, document, wanted, offset)
    )


def indexed_mentions(root: Path) -> dict[str, int]:
    """How often the index names each person; empty without an index."""
    conn: sqlite3.Connection | None = open_index(root, quiet=True)
    if conn is None:
        return {}
    try:
        return mention_counts(conn)
    finally:
        conn.close()


def _people_found(root: Path, document: dict, wanted: str, offset: int) -> dict:
    found = [
        entry
        for entry in list_entries(document, indexed_mentions(root))
        if any(
            wanted in normalise(text)
            for text in (entry["name"], entry.get("address", ""), *entry["aliases"])
        )
    ]
    groups = group_entries(document)
    people = [_person(entry, groups) for entry in found[offset : offset + _PEOPLE]]
    return _page_of("people", people, offset, len(found))


def _page_of(name: str, items: list, offset: int, matched: int) -> dict:
    kept = _fitting(items, ANSWER_CHARS - 100)
    following = offset + len(kept)
    return {
        "matched": matched,
        name: kept,
        "next_offset": following if kept and following < matched else None,
    }


def _person(entry: dict, groups: list[dict]) -> dict:
    key = normalise(entry["name"])
    return _filled(
        {
            "name": entry["name"],
            "status": entry["status"],
            "address": entry.get("address", ""),
            "aliases": [shortened(alias, 100) for alias in entry["aliases"][:10]],
            "mentions": entry["mentions"],
            "notes": shortened(entry.get("notes")),
            "groups": [
                group["name"]
                for group in groups
                if key in {normalise(member) for member in group["members"]}
            ],
        }
    )


def groups_answer(root: Path, query: Query) -> Answer:
    """The groups with their members, and the dispute that each is a side of."""
    offset = _start(query, "offset")
    if offset is None:
        return _error(400, OFFSET_REFUSED)
    return _with_people(root, lambda document: _groups_found(root, document, offset))


def _groups_found(root: Path, document: dict, offset: int) -> dict:
    disputes = load_disputes_document(root / DISPUTES_FILENAME) or {}
    names = {entry["id"]: entry["name"] for entry in dispute_entries(disputes)}
    groups = group_entries(document)
    shown = [_group(group, names) for group in groups[offset:]]
    return _page_of("groups", shown, offset, len(groups))


def _group(group: dict, disputes: Mapping[str, str]) -> dict:
    members = group["members"]
    return _filled(
        {
            "name": group["name"],
            "description": shortened(group.get("description")),
            "dispute": disputes.get(str(group.get("dispute") or ""), ""),
            "members": members[:_NAMES],
            "members_left_out": max(0, len(members) - _NAMES) or None,
        }
    )
