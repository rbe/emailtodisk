"""Which records name given people, or the members of a group, in given roles.

The timeline filters by person and by group with the rule of ``query``'s
``--said-by``, ``--said-to`` and ``--about``: a value resolves to the people
of the index (`query._role_filter_for`, notes included), and a record matches
when a ``record_roles`` row of the ticked roles holds one of them. A group is
read from ``people.json`` for each request (ADR-0016) and its members resolve
as the Overview resolves them (`overview._member`).

A record matches when any named person, or any member of the group, holds any
ticked role. Quoted copies are records of the timeline, so they are not hidden.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from email_to_disk.index.group_members import group_people, unknown_group
from email_to_disk.index.query import (
    _role_filter_for,
    _RoleFilter,
    ticked_roles,
)
from email_to_disk.index.query_spec import QuerySpec

NO_RECORD_MATCHES = "No record matches this filter."

__all__ = ["PersonSelection", "select_records", "ticked_roles", "unknown_group"]


@dataclass(frozen=True)
class PersonSelection:
    """The event ids a filter selects, and what to tell the reader about it."""

    event_ids: frozenset[int]
    notes: tuple[str, ...]


def _clean(values: Iterable[str] | None) -> list[str]:
    seen: list[str] = []
    for value in values or ():
        text = str(value or "").strip()
        if text and text not in seen:
            seen.append(text)
    return seen


def _clauses(
    conn: sqlite3.Connection,
    root: Path,
    people: Sequence[str],
    group: str,
    flags: Sequence[str],
    notes: list[str],
) -> tuple[list[str], list]:
    clauses: list[str] = []
    params: list = []
    spec = QuerySpec(with_quoted_copies=True)
    for value in people:
        for flag in flags:
            sql, found = _role_filter_for(conn, spec, flag, value, notes).clause()
            clauses.append(sql)
            params.extend(found)
    if group:
        members = group_people(conn, root, group)
        if members is None:
            notes.append(unknown_group(group))
        for flag in flags if members else ():
            sql, found = _RoleFilter(flag, tuple(members), "").clause()
            clauses.append(sql)
            params.extend(found)
    return clauses, params


def select_records(
    conn: sqlite3.Connection,
    root: Path | str,
    *,
    people: Iterable[str] | None = None,
    group: str = "",
    roles: Iterable[str] | None = None,
) -> PersonSelection | None:
    """The records that name the people or the group in the ticked roles; None without a filter."""
    names = _clean(people)
    wanted_group = str(group or "").strip()
    if not names and not wanted_group:
        return None
    notes: list[str] = []
    clauses, params = _clauses(
        conn, Path(root), names, wanted_group, ticked_roles(roles), notes
    )
    ids: frozenset[int] = frozenset()
    if clauses:
        rows = conn.execute(
            "SELECT id FROM events WHERE " + " OR ".join(f"({c})" for c in clauses),
            params,
        )
        ids = frozenset(int(row[0]) for row in rows)
    if not ids:
        notes.append(NO_RECORD_MATCHES)
    return PersonSelection(ids, tuple(dict.fromkeys(notes)))
