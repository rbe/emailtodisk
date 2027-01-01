"""The chat people that a name of ``people.json`` joins (ADR-0008).

The index keeps one person for each display name in each conversation. When the
operator writes that name in ``people.json``, it is one person in every
conversation. The Overview, the groups, and the person filters of the query and
the timeline ask this module for the join when they read, so an index stays
valid when the operator accepts a name.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Iterable

from email_to_disk.index.people import normalise


def _marks(values: Collection[int]) -> str:
    return ",".join("?" for _ in values)


def _accepted_spellings(conn: sqlite3.Connection, people: Collection[int]) -> set[str]:
    """The names that ``people.json`` gives to one of ``people`` and to nobody else."""
    rows = conn.execute(
        f"""
        SELECT normalised FROM aliases
        WHERE kind = 'name' AND evidence = 'manual'
        GROUP BY normalised
        HAVING COUNT(DISTINCT person_id) = 1 AND MIN(person_id) IN ({_marks(people)})
        """,
        sorted(people),
    )
    return {str(row[0]) for row in rows}


def chat_people_of(conn: sqlite3.Connection, people: Iterable[int]) -> set[int]:
    """The people of single conversations that carry an accepted name of ``people``.

    The name is read off the person and not off its aliases: a display name
    that is also a demoted header name has no alias row.
    """
    spellings = _accepted_spellings(conn, set(people))
    if not spellings:
        return set()
    rows = conn.execute("SELECT id, display_name FROM people WHERE conversation <> ''")
    return {int(person) for person, name in rows if normalise(name) in spellings}


def with_chat_people(conn: sqlite3.Connection, people: Iterable[int]) -> list[int]:
    """``people``, and the same people in each conversation."""
    found = set(people)
    return sorted(found | chat_people_of(conn, found))


def count_people(conn: sqlite3.Connection, people: Iterable[int]) -> int:
    """How many humans ``people`` are: a person and its chat people are one."""
    found = set(people)
    return len(found - chat_people_of(conn, found))
