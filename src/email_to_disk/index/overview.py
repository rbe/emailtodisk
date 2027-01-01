"""The overview of an archive: its time span, its counts, and its most recorded people.

The browser page Overview shows this and counts nothing itself. Each number is
one aggregate over the index, and a hidden record is not counted, because the
views `events` and `participants` leave it out.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable

from email_to_disk.index.accepted_names import with_chat_people
from email_to_disk.index.people import normalise
from email_to_disk.index.disputes import dispute_entries
from email_to_disk.index.people_groups import group_details, group_entries, person_names

#: How many people the overview lists.
PEOPLE_SHOWN = 10

#: The states of a member of a group. The page shows a text for each.
MEMBER_COUNTED = "counted"
MEMBER_NOT_INDEXED = "not_indexed"
MEMBER_UNKNOWN = "unknown"


def _time_span(conn: sqlite3.Connection) -> dict:
    first, last = conn.execute(
        "SELECT MIN(date_filed), MAX(date_filed) FROM events WHERE date_filed IS NOT NULL"
    ).fetchone()
    return {"first": first or "", "last": last or ""}


def _records_by_kind(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT kind, COUNT(*) FROM events GROUP BY kind ORDER BY COUNT(*) DESC, kind"
    )
    return [{"kind": str(kind), "records": int(count)} for kind, count in rows]


def _marks(values: Iterable[int]) -> str:
    return ",".join("?" for _ in values)


def _most_recorded_people(
    conn: sqlite3.Connection, limit: int, *, without: Iterable[int] = ()
) -> list[dict]:
    """People by the records of the units that mention them, as `query --person` selects.

    A chat display name is one person for each conversation, so two rows can
    share a name. `key` tells them apart, and `conversation` says which chat.
    `without` leaves out the people of those ids.
    """
    left_out = sorted(set(without))
    rows = conn.execute(
        f"""
        SELECT people.key, people.display_name, people.address, people.conversation,
            COUNT(DISTINCT events.id)
        FROM people
        JOIN (SELECT DISTINCT person_id, unit_id FROM mentions) AS mentioned
            ON mentioned.person_id = people.id
        JOIN events ON events.unit_id = mentioned.unit_id
        WHERE people.id NOT IN ({_marks(left_out)})
        GROUP BY people.id
        ORDER BY COUNT(DISTINCT events.id) DESC, people.display_name, people.id
        LIMIT ?
        """,
        (*left_out, limit),
    )
    return [
        {
            "key": str(key),
            "name": str(name or address),
            "address": str(address),
            "conversation": str(conversation),
            "records": int(count),
        }
        for key, name, address, conversation, count in rows
    ]


def _index_people(conn: sqlite3.Connection, name: str) -> list[int]:
    """The people of the index that `people.json` names `name`, in each conversation too."""
    rows = conn.execute(
        """
        SELECT DISTINCT person_id FROM aliases
        WHERE normalised = ? AND kind = 'name' AND evidence = 'manual'
        ORDER BY person_id
        """,
        (normalise(name),),
    )
    return with_chat_people(conn, [int(row[0]) for row in rows])


def _records_of(conn: sqlite3.Connection, people: Iterable[int]) -> int:
    """The records of the units that mention one of `people`, each counted once."""
    ids = sorted(set(people))
    if not ids:
        return 0
    row = conn.execute(
        f"""
        SELECT COUNT(DISTINCT events.id)
        FROM mentions
        JOIN events ON events.unit_id = mentions.unit_id
        WHERE mentions.person_id IN ({_marks(ids)})
        """,
        ids,
    ).fetchone()
    return int(row[0])


def _member(conn: sqlite3.Connection, name: str, written: dict[str, str]) -> dict:
    """One member with its count and its state: counted, not_indexed, or unknown."""
    known = written.get(normalise(name))
    ids = _index_people(conn, known) if known else []
    state = MEMBER_COUNTED if ids else (MEMBER_NOT_INDEXED if known else MEMBER_UNKNOWN)
    return {
        "name": known or name,
        "records": _records_of(conn, ids),
        "state": state,
        "ids": ids,
    }


def _groups(conn: sqlite3.Connection, document: dict) -> tuple[list[dict], set[int]]:
    """Each group of `people.json` with its counts, and the index people in a group."""
    written = person_names(document)
    grouped: set[int] = set()
    groups: list[dict] = []
    for group in group_entries(document):
        members = [_member(conn, name, written) for name in group["members"]]
        ids = {person for member in members for person in member["ids"]}
        grouped |= ids
        groups.append(
            {
                "name": group["name"],
                **group_details(group),
                "records": _records_of(conn, ids),
                "members": [
                    {key: member[key] for key in ("name", "records", "state")}
                    for member in members
                ],
            }
        )
    return groups, grouped


def archive_overview(
    conn: sqlite3.Connection,
    document: dict | None = None,
    disputes: dict | None = None,
) -> dict:
    """What the page Overview shows, from an open index, `people.json`, and `disputes.json`.

    Each group names its dispute by id. The page shows the groups of one
    dispute beside each other, in the order of `groups`.
    """
    by_kind = _records_by_kind(conn)
    groups, grouped = _groups(conn, document or {})
    return {
        "disputes": [
            {key: dispute[key] for key in ("id", "name", "description")}
            for dispute in dispute_entries(disputes or {})
        ],
        "time_span": _time_span(conn),
        "units": int(conn.execute("SELECT COUNT(*) FROM units").fetchone()[0]),
        "records": sum(row["records"] for row in by_kind),
        "records_by_kind": by_kind,
        "people": _most_recorded_people(conn, PEOPLE_SHOWN),
        "groups": groups,
        "people_in_no_group": _most_recorded_people(
            conn, PEOPLE_SHOWN, without=grouped
        ),
    }
