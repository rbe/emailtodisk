"""Groups of people: the key ``groups`` of ``people.json``.

A group is a name the operator chose and the people the operator put into it.
A member is the ``name`` of an entry of ``people``. Each function takes the
document and returns ``(document, message)`` as ``people_edit`` does: a message
means the change was refused and the document is the one that came in.
"""

from __future__ import annotations

from email_to_disk.index.disputes import (
    DESCRIPTION_LIMIT,
    DESCRIPTION_TOO_LONG,
    NO_DISPUTE,
)
from email_to_disk.index.people import normalise
from email_to_disk.index.people_draft import _as_list, _people_entries, is_unedited_stub

NO_NAME = "A group needs a name."
NAME_TAKEN = "A group of that name already exists."
NO_GROUP = "No group of that name exists."
NO_PERSON = "That name is not a person in people.json."
STUB_PERSON = "Keep that person in the queue first."
NO_DIRECTION = "direction must be up or down."
NO_PLACE = "The group is already at that end of the list."
NO_COLOUR = "That is not one of the colours of a group."

#: The colours of a group. The page has a style for each name in light and dark mode.
COLOURS = ("blue", "orange", "green", "red", "purple", "brown", "pink", "grey")

#: How far each direction moves a group in the list.
MOVES = {"up": -1, "down": 1}


def group_entries(document: dict) -> list[dict]:
    """Each usable group as ``{"name", "members"}``, in the order of the file."""
    groups: list[dict] = []
    for entry in _as_list(document.get("groups")):
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        members = [
            str(member).strip()
            for member in _as_list(entry.get("members"))
            if str(member).strip()
        ]
        groups.append({**entry, "name": name, "members": members})
    return groups


def eligible_people(document: dict) -> list[str]:
    """The names the browser may put into a group: each person that is not an unedited stub."""
    return [
        str(entry.get("name") or "").strip()
        for entry in _people_entries(document)
        if str(entry.get("name") or "").strip() and not is_unedited_stub(entry)
    ]


def person_names(document: dict) -> dict[str, str]:
    """``normalised name -> name as written`` for each entry of ``people``."""
    names: dict[str, str] = {}
    for entry in _people_entries(document):
        name = str(entry.get("name") or "").strip()
        if name:
            names.setdefault(normalise(name), name)
    return names


def _position(groups: list[dict], name: str) -> int:
    wanted = normalise(name)
    for position, group in enumerate(groups):
        if normalise(group["name"]) == wanted:
            return position
    return -1


def create_group(document: dict, name: str) -> tuple[dict, str]:
    """Add an empty group at the end."""
    tidy = str(name or "").strip()
    if not normalise(tidy):
        return document, NO_NAME
    groups = group_entries(document)
    if _position(groups, tidy) >= 0:
        return document, NAME_TAKEN
    return {**document, "groups": [*groups, {"name": tidy, "members": []}]}, ""


def rename_group(document: dict, name: str, new_name: str) -> tuple[dict, str]:
    """Give a group another name and keep its place and its members."""
    tidy = str(new_name or "").strip()
    if not normalise(tidy):
        return document, NO_NAME
    groups = group_entries(document)
    at = _position(groups, name)
    if at < 0:
        return document, NO_GROUP
    taken = _position(groups, tidy)
    if taken >= 0 and taken != at:
        return document, NAME_TAKEN
    groups[at] = {**groups[at], "name": tidy}
    return {**document, "groups": groups}, ""


def delete_group(document: dict, name: str) -> tuple[dict, str]:
    """Remove a group. The people stay in ``people``."""
    groups = group_entries(document)
    at = _position(groups, name)
    if at < 0:
        return document, NO_GROUP
    return {**document, "groups": groups[:at] + groups[at + 1 :]}, ""


def set_member(
    document: dict, group: str, person: str, member: bool
) -> tuple[dict, str]:
    """Put a person into a group, or take the person out."""
    groups = group_entries(document)
    at = _position(groups, group)
    if at < 0:
        return document, NO_GROUP
    wanted = normalise(person)
    others = [name for name in groups[at]["members"] if normalise(name) != wanted]
    if member:
        written = person_names(document).get(wanted)
        if not written:
            return document, NO_PERSON
        if normalise(written) not in {normalise(n) for n in eligible_people(document)}:
            return document, STUB_PERSON
        others.append(written)
    groups[at] = {**groups[at], "members": others}
    return {**document, "groups": groups}, ""


def move_group(document: dict, name: str, direction: str) -> tuple[dict, str]:
    """Move a group one place up or down in the list. The list order is the order shown."""
    if direction not in MOVES:
        return document, NO_DIRECTION
    groups = group_entries(document)
    at = _position(groups, name)
    if at < 0:
        return document, NO_GROUP
    to = at + MOVES[direction]
    if not 0 <= to < len(groups):
        return document, NO_PLACE
    groups[at], groups[to] = groups[to], groups[at]
    return {**document, "groups": groups}, ""


def _with_detail(document: dict, name: str, key: str, value: str) -> tuple[dict, str]:
    """The group of that name with ``key`` set to ``value``, or without the key for empty."""
    groups = group_entries(document)
    at = _position(groups, name)
    if at < 0:
        return document, NO_GROUP
    group = {k: v for k, v in groups[at].items() if k != key}
    groups[at] = {**group, key: value} if value else group
    return {**document, "groups": groups}, ""


def set_group_dispute(
    document: dict, name: str, dispute: str, known: set[str]
) -> tuple[dict, str]:
    """Make a group a side of one dispute of ``known``, or of none for an empty id."""
    tidy = str(dispute or "").strip()
    if tidy and tidy not in known:
        return document, NO_DISPUTE
    return _with_detail(document, name, "dispute", tidy)


def set_group_colour(document: dict, name: str, colour: str) -> tuple[dict, str]:
    """Give a group one colour of ``COLOURS``, or no colour for an empty name."""
    tidy = str(colour or "").strip()
    if tidy and tidy not in COLOURS:
        return document, NO_COLOUR
    return _with_detail(document, name, "colour", tidy)


def describe_group(document: dict, name: str, description: str) -> tuple[dict, str]:
    """Set the description of a group. An empty text removes it."""
    tidy = str(description or "").strip()
    if len(tidy) > DESCRIPTION_LIMIT:
        return document, DESCRIPTION_TOO_LONG
    return _with_detail(document, name, "description", tidy)


def group_details(group: dict) -> dict:
    """The dispute id, the colour, and the description of a group, each "" when unset."""
    colour = str(group.get("colour") or "").strip()
    return {
        "dispute": str(group.get("dispute") or "").strip(),
        "colour": colour if colour in COLOURS else "",
        "description": str(group.get("description") or "").strip(),
    }


def sides_of(document: dict, dispute_id: str) -> list[str]:
    """The names of the groups that name the dispute ``dispute_id``."""
    return [
        group["name"]
        for group in group_entries(document)
        if group_details(group)["dispute"] == dispute_id
    ]


def _alias_owner(document: dict) -> dict[str, str]:
    """``normalised alias -> name of the person`` for each entry of ``people``."""
    owners: dict[str, str] = {}
    for entry in _people_entries(document):
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        for alias in _as_list(entry.get("aliases")):
            owners.setdefault(normalise(str(alias)), name)
    return owners


def follow_people(before: dict, after: dict) -> dict:
    """``after`` with each group following what the write did to ``people``.

    A member whose person the write renamed or merged gets the new name. A
    member whose person the write removed leaves the group. A member that named
    no person before the write is left as the operator wrote it.
    """
    groups = group_entries(after)
    if not groups:
        return after
    was = person_names(before)
    now = person_names(after)
    owners = _alias_owner(after)
    followed: list[dict] = []
    for group in groups:
        members: list[str] = []
        for member in group["members"]:
            key = normalise(member)
            if key in was and key not in now:
                member = owners.get(key, "")
            if member and normalise(member) not in {normalise(m) for m in members}:
                members.append(member)
        followed.append({**group, "members": members})
    if followed == _as_list(after.get("groups")):
        return after
    return {**after, "groups": followed}
