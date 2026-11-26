"""A chat line's addressees when it names none: everyone else in its conversation.

A chat message that names no reply target is addressed to the other members
of its conversation (feature 40, decision 4). Records carry those addressees
as ``conversation``-evidence rows; passages do not, because one row per member
on every line tripped feature 42's build-time gate (§4, remedy 1). So the
members are read here, at query time, from what the index already holds: the
speakers each chat unit recorded (``participants`` with ``headers``
provenance), gathered over every unit of the same conversation, as
`attribution.conversation_members` gathers them when the index is built.

Two directions: the chat units whose conversation has a given person as a
member (``--said-to`` on passages), and each shown unit's members (the
who-line's ``to``). Both resolve a member by the rule role rows use: a row
the person model resolved is its person, any other row is matched by its
string.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from email_to_disk.index.people import normalise

#: The span kinds that are one chat line's own words: a typed line, or a voice note.
LINE_KINDS: tuple[str, ...] = ("chat", "voice")


@dataclass(frozen=True)
class Member:
    """One conversation member, as the who-line shows an addressee."""

    name: str
    person: str = ""
    resolved: bool = False
    resolution: str = ""


def _conversation_key(unit_id: int, conversation: str) -> str:
    # A unit that recorded no conversation is its own: its members are its speakers.
    return normalise(conversation) or f"unit:{unit_id}"


def _keys(conn: sqlite3.Connection) -> dict[int, str]:
    return {
        int(unit_id): _conversation_key(int(unit_id), conversation or "")
        for unit_id, conversation in conn.execute(
            "SELECT id, conversation FROM units WHERE source_kind = 'chat'"
        )
    }


def member_units(
    conn: sqlite3.Connection, people: Sequence[int], key: str
) -> list[int]:
    """Chat units whose conversation has this person (by ``people``, else by ``key``) as a member."""
    # From the mention side: `mentions` is indexed by person and by string, not by participant.
    participants: set[int] = set()
    if people:
        participants.update(
            int(row[0])
            for row in conn.execute(
                "SELECT DISTINCT participant_id FROM mentions WHERE participant_id IS NOT NULL "
                f"AND person_id IN ({','.join('?' * len(people))})",
                list(people),
            )
        )
    if key:
        participants.update(
            int(row[0])
            for row in conn.execute(
                "SELECT DISTINCT participant_id FROM mentions WHERE participant_id IS NOT NULL "
                "AND person_id IS NULL AND normalised = ?",
                (key,),
            )
        )
    if not participants:
        return []
    found = {
        int(row[0])
        for row in conn.execute(
            "SELECT DISTINCT p.unit_id FROM participants p JOIN units u ON u.id = p.unit_id "
            "WHERE u.source_kind = 'chat' AND p.provenance = 'headers' "
            "AND p.id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(participants)),),
        )
    }
    if not found:
        return []
    keys = _keys(conn)
    wanted = {keys[unit_id] for unit_id in found if unit_id in keys}
    return sorted(unit_id for unit_id, k in keys.items() if k in wanted)


def members_of(
    conn: sqlite3.Connection, unit_ids: Iterable[int]
) -> dict[int, list[Member]]:
    """Each chat unit's conversation members, in the order the archive first records them."""
    asked = set(unit_ids)
    if not asked:
        return {}
    keys = _keys(conn)
    wanted = {keys[unit_id] for unit_id in asked if unit_id in keys}
    if not wanted:
        return {}
    units = [unit_id for unit_id, k in keys.items() if k in wanted]
    by_key: dict[str, list[Member]] = {k: [] for k in wanted}
    seen: dict[str, set[str]] = {k: set() for k in wanted}
    rows = conn.execute(
        """
        SELECT p.id, p.unit_id, p.name, p.address
        FROM participants p
        JOIN units u ON u.id = p.unit_id
        WHERE p.provenance = 'headers' AND p.unit_id IN (SELECT value FROM json_each(?))
        ORDER BY u.path, p.id
        """,
        (json.dumps(units),),
    ).fetchall()
    # One pass over `mentions` (not indexed by participant), the first mention of each.
    resolution_of: dict[int, tuple] = {}
    for participant_id, person_id, resolution, display, person_address in conn.execute(
        """
        SELECT m.participant_id, m.person_id, m.resolution, pe.display_name, pe.address
        FROM mentions m LEFT JOIN people pe ON pe.id = m.person_id
        WHERE m.participant_id IN (SELECT value FROM json_each(?))
        ORDER BY m.id
        """,
        (json.dumps([int(row[0]) for row in rows]),),
    ):
        resolution_of.setdefault(
            int(participant_id), (person_id, resolution, display, person_address)
        )
    for participant_id, unit_id, name, address in rows:
        person_id, resolution, display, person_address = resolution_of.get(
            int(participant_id), (None, "", "", "")
        )
        label = name or address or ""
        k = keys[int(unit_id)]
        if not label or label in seen[k]:
            continue
        seen[k].add(label)
        resolved = person_id is not None
        by_key[k].append(
            Member(
                name=label,
                person=(display or person_address or "") if resolved else "",
                resolved=resolved,
                resolution=resolution or "",
            )
        )
    return {unit_id: by_key[keys[unit_id]] for unit_id in asked if unit_id in keys}
