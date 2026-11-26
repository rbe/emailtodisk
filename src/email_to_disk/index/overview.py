"""The overview of an archive: its time span, its counts, and its most recorded people.

The browser page Overview shows this and counts nothing itself. Each number is
one aggregate over the index, and a hidden record is not counted, because the
views `events` and `participants` leave it out.
"""

from __future__ import annotations

import sqlite3

#: How many people the overview lists.
PEOPLE_SHOWN = 10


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


def _most_recorded_people(conn: sqlite3.Connection, limit: int) -> list[dict]:
    """People by the records of the units that mention them, as `query --person` selects.

    A chat display name is one person for each conversation, so two rows can
    share a name. `key` tells them apart, and `conversation` says which chat.
    """
    rows = conn.execute(
        """
        SELECT people.key, people.display_name, people.address, people.conversation,
            COUNT(DISTINCT events.id)
        FROM people
        JOIN (SELECT DISTINCT person_id, unit_id FROM mentions) AS mentioned
            ON mentioned.person_id = people.id
        JOIN events ON events.unit_id = mentioned.unit_id
        GROUP BY people.id
        ORDER BY COUNT(DISTINCT events.id) DESC, people.display_name, people.id
        LIMIT ?
        """,
        (limit,),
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


def archive_overview(conn: sqlite3.Connection) -> dict:
    """What the page Overview shows, from an open index."""
    by_kind = _records_by_kind(conn)
    return {
        "time_span": _time_span(conn),
        "units": int(conn.execute("SELECT COUNT(*) FROM units").fetchone()[0]),
        "records": sum(row["records"] for row in by_kind),
        "records_by_kind": by_kind,
        "people": _most_recorded_people(conn, PEOPLE_SHOWN),
    }
