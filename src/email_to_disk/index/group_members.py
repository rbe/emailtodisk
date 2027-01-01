"""The index people of one group of ``people.json`` (ADR-0016).

The query and the timeline both filter by group. A group is read from
``people.json`` for each request, and each member resolves as the Overview
resolves it (`overview.group_member`): a member that names no entry of ``people``,
or that the index does not hold yet, matches nothing.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from email_to_disk.index.overview import MEMBER_COUNTED, chat_people, group_member
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME, normalise
from email_to_disk.index.people_draft import load_people_document
from email_to_disk.index.people_groups import group_entries, person_names


def unknown_group(name: str) -> str:
    return f"No group named '{name}' in people.json."


def group_people(conn: sqlite3.Connection, root: Path, group: str) -> list[int] | None:
    """The index people of the members of one group, or None when no group has that name."""
    document = load_people_document(Path(root) / MANUAL_PEOPLE_FILENAME) or {}
    written = person_names(document)
    in_chats = chat_people(conn)
    for entry in group_entries(document):
        if normalise(entry["name"]) != normalise(group):
            continue
        found: list[int] = []
        for name in entry["members"]:
            member = group_member(conn, name, written, in_chats)
            if member["state"] == MEMBER_COUNTED:
                found.extend(member["ids"])
        return sorted(set(found))
    return None
