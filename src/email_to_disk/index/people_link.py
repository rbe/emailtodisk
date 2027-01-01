"""The link of a person in ``people.json`` to a person of OrgMe (ADR-2027-01-01-uph).

Rule 19 of rbe/orgme-contract: the archive keeps its own person and stores only
the id of the person of the shell, in the key ``orgme_person`` of the row. No
function here makes a link that the operator did not ask for.
"""

from __future__ import annotations

from urllib.parse import quote

from email_to_disk.index.people import LINK_KEY, normalise
from email_to_disk.index.people_draft import _as_list, _people_entries

#: The most characters of the id (rule 19 of rbe/orgme-contract).
MAX_PERSON_ID = 200
#: The most persons of one answer (rule 19 of rbe/orgme-contract).
MAX_LINKED_PERSONS = 200
NO_SUCH_PERSON = "That name is not a person in people.json."
INVALID_ID = f"orgme_person must be a text of 1 to {MAX_PERSON_ID} characters."
TWO_LINKS = (
    "Both persons are linked to different persons in OrgMe. Remove one link first."
)


def is_person_id(value: object) -> bool:
    """True for a text that rule 19 takes as the id of a person of the shell."""
    return (
        isinstance(value, str) and bool(value.strip()) and len(value) <= MAX_PERSON_ID
    )


def link_of(entry: dict) -> str:
    """The id that this row is linked to, or empty."""
    value = entry.get(LINK_KEY)
    return value if is_person_id(value) else ""


def link_person(document: dict, name: str, person_id: str) -> tuple[dict, str]:
    """Link the person ``name`` to ``person_id``; an empty id removes the link."""
    wanted = normalise(name)
    people: list[dict] = []
    found = False
    for entry in _people_entries(document):
        if not wanted or normalise(str(entry.get("name") or "")) != wanted:
            people.append(entry)
            continue
        found = True
        row = {key: value for key, value in entry.items() if key != LINK_KEY}
        if person_id:
            row[LINK_KEY] = person_id
        people.append(row)
    if not found:
        return document, NO_SUCH_PERSON
    return {**document, "people": people}, ""


def merged_link(source: dict, target: dict) -> tuple[dict, str]:
    """The link of a merged row, or the reason why the two links do not merge."""
    of_source, of_target = link_of(source), link_of(target)
    if of_source and of_target and of_source != of_target:
        return {}, TWO_LINKS
    link = of_target or of_source
    return ({LINK_KEY: link} if link else {}), ""


def linked_persons(document: dict, person_id: str) -> list[dict]:
    """The persons of the archive that are linked to ``person_id`` (rule 19).

    Two rows can have one name. They are one person with the names of both.
    """
    names: dict[str, list[str]] = {}
    for entry in _people_entries(document):
        name = str(entry.get("name") or "").strip()
        if not name or link_of(entry) != person_id:
            continue
        row = names.setdefault(normalise(name), [name])
        row.extend(str(item).strip() for item in _as_list(entry.get("aliases")))
    rows = [
        {
            "title": row[0],
            "text": ", ".join(_other_names(row)),
            "href": f"person?name={quote(row[0], safe='')}",
        }
        for _, row in sorted(names.items())
    ]
    return rows[:MAX_LINKED_PERSONS]


def _other_names(names: list[str]) -> list[str]:
    """The first three other names and addresses of the person of the first name."""
    other: dict[str, str] = {}
    for item in names[1:]:
        if item and normalise(item) != normalise(names[0]):
            other.setdefault(normalise(item), item)
    return list(other.values())[:3]
