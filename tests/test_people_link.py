"""The link of a person in ``people.json`` to a person of OrgMe. All names are invented."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.index.freshness import people_digest
from email_to_disk.index.people_draft import build_draft, is_unedited_stub
from email_to_disk.index.people_link import linked_persons
from email_to_disk.index.people_queue import merge_names
from email_to_disk.index.unresolved_people import UnresolvedPeople
from email_to_disk.serve.http import dispatch
from tests.test_serve import _req

ID = "0f6c2f5e-1111-4222-8333-444455556666"
OTHER_ID = "0f6c2f5e-9999-4222-8333-444455556666"
ANNA = {"name": "Anna Beispiel", "aliases": ["Anna Beispiel", "anna@example.test"]}
BERND = {"name": "Bernd Muster", "aliases": ["Bernd Muster"]}


def _archive(root, *people):
    (root / "people.json").write_text(json.dumps({"people": list(people)}), "utf-8")
    return root


def _people(root):
    return json.loads((root / "people.json").read_text("utf-8"))["people"]


def _post(root, action, body):
    response = dispatch(root, _req("POST", f"/api/people/{action}", body))
    return response.status, json.loads(response.body)


def _get(root, path):
    response = dispatch(root, _req("GET", path))
    return response.status, json.loads(response.body)


def test_a_link_is_stored_shown_and_removed(tmp_path):
    """id: ADR-2027-01-01-uph"""
    root = _archive(tmp_path, ANNA, BERND)

    status, answer = _post(root, "link", {"name": "Anna Beispiel", "orgme_person": ID})

    assert status == 200
    assert _people(root) == [{**ANNA, "orgme_person": ID}, BERND]
    links = {row["name"]: row["orgme_person"] for row in answer["state"]["directory"]}
    assert links == {"Anna Beispiel": ID, "Bernd Muster": ""}

    status, _ = _post(root, "unlink", {"name": "Anna Beispiel"})
    assert status == 200
    assert _people(root) == [ANNA, BERND]


def test_the_undo_of_an_unlink_brings_the_link_back(tmp_path):
    """id: ADR-2027-01-01-uph"""
    root = _archive(tmp_path, {**ANNA, "orgme_person": ID})
    _, answer = _post(root, "unlink", {"name": "Anna Beispiel"})
    status, _ = _post(root, "restore", {"undo": answer["undo"]})
    assert status == 200
    assert _people(root) == [{**ANNA, "orgme_person": ID}]


@pytest.mark.parametrize("value", [None, "", "  ", 7, "x" * 201])
def test_a_link_to_a_wrong_id_writes_nothing(tmp_path, value):
    """id: ADR-2027-01-01-uph"""
    root = _archive(tmp_path, ANNA)
    status, _ = _post(root, "link", {"name": "Anna Beispiel", "orgme_person": value})
    assert status == 400
    assert _people(root) == [ANNA]


@pytest.mark.parametrize("action", ["link", "unlink"])
def test_an_unknown_person_answers_404(tmp_path, action):
    """id: ADR-2027-01-01-uph"""
    root = _archive(tmp_path, ANNA)
    status, _ = _post(root, action, {"name": "Nobody", "orgme_person": ID})
    assert status == 404


def test_persons_lists_the_linked_persons_by_name(tmp_path):
    """id: ADR-2027-01-01-uph"""
    root = _archive(
        tmp_path,
        {**BERND, "orgme_person": ID},
        {**ANNA, "orgme_person": ID},
        {"name": "Carla Muster", "aliases": [], "orgme_person": OTHER_ID},
    )
    assert _get(root, f"/persons?id={ID}") == (
        200,
        {
            "persons": [
                {
                    "title": "Anna Beispiel",
                    "text": "anna@example.test",
                    "href": "person?name=Anna%20Beispiel",
                },
                {
                    "title": "Bernd Muster",
                    "text": "",
                    "href": "person?name=Bernd%20Muster",
                },
            ]
        },
    )
    assert _get(root, "/persons?id=unknown") == (200, {"persons": []})


@pytest.mark.parametrize("query", ["", "?id=", "?id=" + "x" * 201])
def test_persons_refuses_a_missing_or_too_long_id(tmp_path, query):
    """id: ADR-2027-01-01-uph"""
    assert _get(_archive(tmp_path, ANNA), f"/persons{query}")[0] == 400


def test_persons_of_an_archive_without_people_json_is_empty(tmp_path):
    """id: ADR-2027-01-01-uph"""
    assert _get(tmp_path, f"/persons?id={ID}") == (200, {"persons": []})


def test_persons_names_a_person_with_two_rows_once(tmp_path):
    """id: ADR-2027-01-01-uph"""
    stub = {"name": "Bernd", "aliases": ["Bernd"]}
    root = _archive(tmp_path, stub, {**stub, "aliases": ["b@example.test"]})
    _post(root, "link", {"name": "Bernd", "orgme_person": ID})
    (person,) = _get(root, f"/persons?id={ID}")[1]["persons"]
    assert (person["title"], person["text"]) == ("Bernd", "b@example.test")


def test_persons_holds_at_most_200_persons_and_three_other_names():
    """id: ADR-2027-01-01-uph"""
    people = [
        {"name": f"P{number}", "aliases": list("abcd"), "orgme_person": ID}
        for number in range(201)
    ]
    rows = linked_persons({"people": people}, ID)
    assert len(rows) == 200
    assert rows[0]["text"] == "a, b, c"


def test_persons_answers_as_the_contract_file_says(tmp_path):
    """id: ADR-2026-12-13-r22"""
    spec = json.loads(Path("shared/openapi.json").read_text("utf-8"))
    row = spec["components"]["schemas"]["LinkedPersons"]["properties"]["persons"]
    root = _archive(tmp_path, {**ANNA, "orgme_person": ID})
    (person,) = _get(root, f"/persons?id={ID}")[1]["persons"]
    assert set(person) == set(row["items"]["required"])
    assert all(isinstance(value, str) for value in person.values())

    (root / "people.json").write_text("{", "utf-8")
    status, answer = _get(root, f"/persons?id={ID}")
    assert status == 409
    assert str(status) in spec["paths"]["/persons"]["get"]["responses"]
    assert set(answer) == {"error"}


def test_a_person_that_leaves_people_loses_the_link_until_the_undo(tmp_path):
    """id: ADR-2027-01-01-uph"""
    row = {**ANNA, "orgme_person": ID}
    root = _archive(tmp_path, row)
    status, answer = _post(root, "ignore", {"name": "Anna Beispiel"})
    assert status == 200
    assert _get(root, f"/persons?id={ID}") == (200, {"persons": []})
    _post(root, "restore", {"undo": answer["undo"]})
    assert _people(root) == [row]


def test_a_new_draft_keeps_the_linked_persons():
    """id: ADR-2027-01-01-uph"""
    linked = {**ANNA, "orgme_person": ID}
    document, _, _ = build_draft(
        UnresolvedPeople(), {"people": [linked, BERND]}, replace=True, min_mentions=1
    )
    assert document["people"] == [linked]


def test_a_rename_keeps_the_link(tmp_path):
    """id: ADR-2027-01-01-uph"""
    root = _archive(tmp_path, {**ANNA, "orgme_person": ID})
    _post(
        root,
        "save",
        {"name": "Anna Beispiel", "display": "Anna B.", "aliases": ["Anna Beispiel"]},
    )
    assert [(row["name"], row["orgme_person"]) for row in _people(root)] == [
        ("Anna B.", ID)
    ]


@pytest.mark.parametrize("linked", [("Anna Beispiel",), ("Bernd Muster",), ()])
def test_a_merge_keeps_the_one_link(linked):
    """id: ADR-2027-01-01-uph"""
    people = [
        {**row, "orgme_person": ID} if row["name"] in linked else row
        for row in (ANNA, BERND)
    ]
    document, problem = merge_names({"people": people}, "Bernd Muster", "Anna Beispiel")
    assert problem == ""
    assert document["people"][0].get("orgme_person") == (ID if linked else None)


def test_a_merge_of_two_equal_links_keeps_the_link():
    """id: ADR-2027-01-01-uph"""
    people = [{**row, "orgme_person": ID} for row in (ANNA, BERND)]
    document, problem = merge_names({"people": people}, "Bernd Muster", "Anna Beispiel")
    assert problem == ""
    assert [row["orgme_person"] for row in document["people"]] == [ID]


def test_a_merge_of_two_different_links_is_refused(tmp_path):
    """id: ADR-2027-01-01-uph"""
    people = [{**ANNA, "orgme_person": ID}, {**BERND, "orgme_person": OTHER_ID}]
    root = _archive(tmp_path, *people)
    status, answer = _post(
        root, "merge", {"source": "Bernd Muster", "target": "Anna Beispiel"}
    )
    assert status == 400
    assert "Remove one link first" in answer["error"]
    assert _people(root) == people


def test_a_linked_person_is_not_a_stub():
    """id: ADR-2027-01-01-uph"""
    assert is_unedited_stub(BERND) is True
    assert is_unedited_stub({**BERND, "orgme_person": ID}) is False


def test_a_link_does_not_make_the_index_old(tmp_path):
    """id: ADR-2027-01-01-uph"""
    root = _archive(tmp_path, ANNA)
    _post(root, "unlink", {"name": "Anna Beispiel"})  # writes the program's layout
    unlinked = people_digest(root)
    _post(root, "link", {"name": "Anna Beispiel", "orgme_person": ID})
    linked = people_digest(root)
    assert linked == unlinked
    _post(root, "keep", {"name": "Anna Beispiel"})
    assert people_digest(root) != linked
