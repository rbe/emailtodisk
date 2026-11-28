"""Disputes: the file ``disputes.json`` at the archive root.

A dispute is one subject that the people argue about. The operator writes each
dispute on the page Groups. A group names a dispute by its id, and is then a
side of that dispute. Each change takes the document and returns
``(document, message)`` as ``people_groups`` does: a message means the change
was refused and the document is the one that came in.
"""

from __future__ import annotations

import json
from pathlib import Path

from email_to_disk.archive.units import atomic_write_text
from email_to_disk.index.people import normalise
from email_to_disk.index.people_draft import _as_list

DISPUTES_FILENAME = "disputes.json"

#: The most characters of a name or a description of a dispute or a group.
NAME_LIMIT = 200
DESCRIPTION_LIMIT = 1000

ID_PREFIX = "d-"

NO_NAME = "A dispute needs a name."
NAME_TAKEN = "A dispute of that name already exists."
NO_DISPUTE = "No dispute of that id exists."
NAME_TOO_LONG = f"A name has at most {NAME_LIMIT} characters."
DESCRIPTION_TOO_LONG = f"A description has at most {DESCRIPTION_LIMIT} characters."
UNREADABLE = "disputes.json exists but is not readable JSON. Fix it by hand."


def load_disputes_document(path: Path) -> dict | None:
    """The file as a mapping, empty when it is missing, None when it is not readable JSON."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def write_disputes_document(path: Path, document: dict) -> None:
    atomic_write_text(path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")


def dispute_entries(document: dict) -> list[dict]:
    """Each usable dispute as ``{"id", "name", "description"}``, in the order of the file."""
    disputes: list[dict] = []
    for entry in _as_list(document.get("disputes")):
        if not isinstance(entry, dict):
            continue
        dispute_id = str(entry.get("id") or "").strip()
        name = str(entry.get("name") or "").strip()
        if not dispute_id or not name:
            continue
        description = str(entry.get("description") or "").strip()
        disputes.append(
            {**entry, "id": dispute_id, "name": name, "description": description}
        )
    return disputes


def _at(disputes: list[dict], dispute_id: str) -> int:
    wanted = str(dispute_id or "").strip()
    for position, dispute in enumerate(disputes):
        if dispute["id"] == wanted:
            return position
    return -1


def _name_problem(disputes: list[dict], name: str, own: int = -1) -> str:
    if not normalise(name):
        return NO_NAME
    if len(name) > NAME_LIMIT:
        return NAME_TOO_LONG
    wanted = normalise(name)
    for position, dispute in enumerate(disputes):
        if position != own and normalise(dispute["name"]) == wanted:
            return NAME_TAKEN
    return ""


def _next_id(disputes: list[dict]) -> str:
    """One more than the highest number of an id ``d-<number>`` in the file."""
    highest = 0
    for dispute in disputes:
        number = dispute["id"].removeprefix(ID_PREFIX)
        if dispute["id"].startswith(ID_PREFIX) and number.isdigit():
            highest = max(highest, int(number))
    return f"{ID_PREFIX}{highest + 1}"


def create_dispute(document: dict, name: str) -> tuple[dict, str]:
    """Add a dispute with a new id at the end."""
    tidy = str(name or "").strip()
    disputes = dispute_entries(document)
    problem = _name_problem(disputes, tidy)
    if problem:
        return document, problem
    created = {"id": _next_id(disputes), "name": tidy, "description": ""}
    return {**document, "disputes": [*disputes, created]}, ""


def rename_dispute(document: dict, dispute_id: str, new_name: str) -> tuple[dict, str]:
    """Give a dispute another name. Its id stays, so each group still names it."""
    tidy = str(new_name or "").strip()
    disputes = dispute_entries(document)
    at = _at(disputes, dispute_id)
    if at < 0:
        return document, NO_DISPUTE
    problem = _name_problem(disputes, tidy, at)
    if problem:
        return document, problem
    disputes[at] = {**disputes[at], "name": tidy}
    return {**document, "disputes": disputes}, ""


def describe_dispute(
    document: dict, dispute_id: str, description: str
) -> tuple[dict, str]:
    """Set the description of a dispute. An empty text removes it."""
    tidy = str(description or "").strip()
    if len(tidy) > DESCRIPTION_LIMIT:
        return document, DESCRIPTION_TOO_LONG
    disputes = dispute_entries(document)
    at = _at(disputes, dispute_id)
    if at < 0:
        return document, NO_DISPUTE
    disputes[at] = {**disputes[at], "description": tidy}
    return {**document, "disputes": disputes}, ""


def delete_dispute(
    document: dict, dispute_id: str, sides: list[str]
) -> tuple[dict, str]:
    """Remove a dispute that no group names. ``sides`` are the groups that name it."""
    disputes = dispute_entries(document)
    at = _at(disputes, dispute_id)
    if at < 0:
        return document, NO_DISPUTE
    if sides:
        named = ", ".join(sides)
        return document, (
            f"These groups name this dispute: {named}. "
            "Choose no dispute for them first."
        )
    return {**document, "disputes": disputes[:at] + disputes[at + 1 :]}, ""


def dispute_ids(document: dict) -> set[str]:
    return {dispute["id"] for dispute in dispute_entries(document)}
