"""The routes under `/api/groups` and `/api/disputes` of `corpus serve`.

The groups are the key `groups` of `people.json`, and the disputes are the file
`disputes.json`. Each write changes one file and answers with what the page
Groups shows and with an undo of that write. Each function answers the status
and the body, and `serve/http.py` turns them into a response.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.index.disputes import (
    DISPUTES_FILENAME,
    UNREADABLE,
    create_dispute,
    delete_dispute,
    describe_dispute,
    dispute_entries,
    dispute_ids,
    load_disputes_document,
    rename_dispute,
    write_disputes_document,
)
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME, normalise
from email_to_disk.index.people_draft import load_people_document, write_people_document
from email_to_disk.index.people_groups import (
    COLOURS,
    create_group,
    delete_group,
    describe_group,
    eligible_people,
    group_details,
    group_entries,
    move_group,
    person_names,
    rename_group,
    set_group_colour,
    set_group_dispute,
    set_member,
    sides_of,
)
from email_to_disk.index.people_undo import CONFLICT, apply_undo, undo_snapshot

PEOPLE_UNREADABLE = "people.json exists but is not readable JSON. Fix it by hand."
NO_PEOPLE_FILE = "No people.json. Draft one first: corpus people --draft"
DISPUTES_CONFLICT = (
    "disputes.json changed since that action, so it cannot be put back exactly. "
    "Nothing was undone."
)

Answer = tuple[int, dict]


def people_path(root: Path) -> Path:
    return root / MANUAL_PEOPLE_FILENAME


def _disputes_path(root: Path) -> Path:
    return root / DISPUTES_FILENAME


def _error(status: int, message: str) -> Answer:
    return status, {"error": message}


def groups_payload(root: Path, document: dict, disputes: dict | None) -> dict:
    """The groups, the disputes, and the people that can be members, as the page Groups shows them."""
    written = person_names(document)
    return {
        "has_people_file": people_path(root).exists(),
        "people": sorted(eligible_people(document), key=str.casefold),
        "colours": list(COLOURS),
        "disputes": [
            {key: dispute[key] for key in ("id", "name", "description")}
            for dispute in dispute_entries(disputes or {})
        ],
        "disputes_problem": "" if disputes is not None else UNREADABLE,
        "groups": [
            {
                "name": group["name"],
                **group_details(group),
                "members": [
                    {
                        "name": written.get(normalise(member), member),
                        "known": normalise(member) in written,
                    }
                    for member in group["members"]
                ],
            }
            for group in group_entries(document)
        ],
    }


def groups_answer(root: Path) -> Answer:
    """The groups of people.json. An archive with no people.json has no group."""
    document = load_people_document(people_path(root))
    if document is None:
        return _error(409, PEOPLE_UNREADABLE)
    disputes = load_disputes_document(_disputes_path(root))
    return 200, groups_payload(root, document, disputes)


def load_people(root: Path) -> tuple[dict | None, Answer | None]:
    """``people.json`` for a change, or the error: 409 when unreadable, 404 when missing."""
    document = load_people_document(people_path(root))
    if document is None:
        return None, _error(409, PEOPLE_UNREADABLE)
    if not people_path(root).exists():
        return None, _error(404, NO_PEOPLE_FILE)
    return document, None


def _changed_groups(
    document: dict, path: str, payload: dict, disputes: dict | None
) -> tuple[dict, str] | None:
    """The document after one group change, or None when no such change exists."""
    name = str(payload.get("name") or "")
    if path == "/api/groups/create":
        return create_group(document, name)
    if path == "/api/groups/rename":
        return rename_group(document, name, str(payload.get("new_name") or ""))
    if path == "/api/groups/delete":
        return delete_group(document, name)
    if path == "/api/groups/move":
        return move_group(document, name, str(payload.get("direction") or ""))
    if path == "/api/groups/dispute":
        known = dispute_ids(disputes or {})
        return set_group_dispute(
            document, name, str(payload.get("dispute") or ""), known
        )
    if path == "/api/groups/colour":
        return set_group_colour(document, name, str(payload.get("colour") or ""))
    if path == "/api/groups/describe":
        return describe_group(document, name, str(payload.get("description") or ""))
    if path == "/api/groups/member":
        if not isinstance(payload.get("member"), bool):
            return document, "member must be true or false."
        return set_member(
            document,
            str(payload.get("group") or ""),
            str(payload.get("person") or ""),
            payload["member"],
        )
    return None


def change_groups(root: Path, path: str, payload: dict) -> Answer:
    """One change of the groups. The answer holds the groups and the undo of the change."""
    before, error = load_people(root)
    if error is not None:
        return error
    assert before is not None
    disputes = load_disputes_document(_disputes_path(root))
    if path == "/api/groups/undo":
        after, message = apply_undo(before, payload.get("undo"))
        if message:
            return _error(409, message)
        write_people_document(people_path(root), after)
        return 200, groups_payload(root, after, disputes)
    if path == "/api/groups/dispute" and disputes is None:
        return _error(409, UNREADABLE)
    changed = _changed_groups(before, path, payload, disputes)
    if changed is None:
        return _error(404, "No such group action.")
    after, message = changed
    if message:
        return _error(400, message)
    write_people_document(people_path(root), after)
    return 200, {
        **groups_payload(root, after, disputes),
        "undo": undo_snapshot(before, after),
    }


def _changed_disputes(
    disputes: dict, path: str, payload: dict, people: dict
) -> tuple[dict, str] | None:
    """The disputes after one change, or None when no such change exists."""
    dispute_id = str(payload.get("id") or "")
    if path == "/api/disputes/create":
        return create_dispute(disputes, str(payload.get("name") or ""))
    if path == "/api/disputes/rename":
        return rename_dispute(disputes, dispute_id, str(payload.get("new_name") or ""))
    if path == "/api/disputes/describe":
        return describe_dispute(
            disputes, dispute_id, str(payload.get("description") or "")
        )
    if path == "/api/disputes/delete":
        return delete_dispute(disputes, dispute_id, sides_of(people, dispute_id))
    return None


def change_disputes(root: Path, path: str, payload: dict) -> Answer:
    """One change of disputes.json. The answer holds the groups, the disputes, and the undo."""
    people, error = load_people(root)
    if error is not None:
        return error
    assert people is not None
    before = load_disputes_document(_disputes_path(root))
    if before is None:
        return _error(409, UNREADABLE)
    if path == "/api/disputes/undo":
        after, message = apply_undo(before, payload.get("undo"))
        if message == CONFLICT:
            return _error(409, DISPUTES_CONFLICT)
        if message:
            return _error(409, message)
        write_disputes_document(_disputes_path(root), after)
        return 200, groups_payload(root, people, after)
    changed = _changed_disputes(before, path, payload, people)
    if changed is None:
        return _error(404, "No such dispute action.")
    after, message = changed
    if message:
        return _error(400, message)
    write_disputes_document(_disputes_path(root), after)
    return 200, {
        **groups_payload(root, people, after),
        "undo": undo_snapshot(before, after),
    }
