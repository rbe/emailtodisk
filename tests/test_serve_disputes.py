"""Disputes and sides in `corpus serve`: the routes under `/api/disputes`, the new group routes, and the Overview."""

from __future__ import annotations

import json

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from tests.test_serve_groups import (
    NO_DETAILS,
    _archive,
    _get,
    _post,
    _read_people,
    _write_people,
)


def _read_disputes(root) -> dict:
    return json.loads((root / "disputes.json").read_text(encoding="utf-8"))


def _write_disputes(root, disputes):
    (root / "disputes.json").write_text(
        json.dumps({"disputes": disputes}), encoding="utf-8"
    )
    return root


RESIDENCE = {"id": "d-1", "name": "Residence", "description": ""}


def test_the_browser_creates_renames_describes_and_deletes_a_dispute(tmp_path):
    """id: ADR-0018"""
    root = _write_people(tmp_path)

    status, body = _post(root, "/api/disputes/create", {"name": "Residence"})
    assert status == 200
    assert body["disputes"] == [RESIDENCE]
    assert _read_disputes(root) == {"disputes": [RESIDENCE]}

    status, body = _post(
        root, "/api/disputes/rename", {"id": "d-1", "new_name": "Where they live"}
    )
    assert status == 200
    assert body["disputes"][0]["name"] == "Where they live"

    status, body = _post(
        root, "/api/disputes/describe", {"id": "d-1", "description": "Since 2024"}
    )
    assert body["disputes"][0]["description"] == "Since 2024"

    status, body = _post(root, "/api/disputes/delete", {"id": "d-1"})
    assert status == 200
    assert body["disputes"] == []
    assert _read_disputes(root) == {"disputes": []}


def test_a_dispute_write_changes_only_disputes_json(tmp_path):
    """id: ADR-0018"""
    root = _write_people(tmp_path, groups=[{"name": "Side A", "members": []}])
    people = (root / "people.json").read_bytes()

    _post(root, "/api/disputes/create", {"name": "Residence"})
    _post(root, "/api/groups/dispute", {"name": "Side A", "dispute": "d-1"})
    people = (root / "people.json").read_bytes()
    _post(root, "/api/disputes/rename", {"id": "d-1", "new_name": "Home"})

    assert (root / "people.json").read_bytes() == people
    assert _get(root)["groups"][0]["dispute"] == "d-1"


def test_a_dispute_that_a_group_names_is_refused_with_the_group_names(tmp_path):
    """id: ADR-0018"""
    root = _write_disputes(
        _write_people(
            tmp_path, groups=[{"name": "Side A", "members": [], "dispute": "d-1"}]
        ),
        [RESIDENCE],
    )
    before = (root / "disputes.json").read_bytes()

    status, body = _post(root, "/api/disputes/delete", {"id": "d-1"})

    assert status == 400
    assert "Side A" in body["error"]
    assert (root / "disputes.json").read_bytes() == before


def test_a_refused_dispute_write_answers_400_and_changes_no_file(tmp_path):
    """id: ADR-0018"""
    root = _write_disputes(_write_people(tmp_path), [RESIDENCE])
    before = (root / "disputes.json").read_bytes()

    for path, body in [
        ("/api/disputes/create", {"name": " "}),
        ("/api/disputes/create", {"name": "residence"}),
        ("/api/disputes/rename", {"id": "d-9", "new_name": "B"}),
        ("/api/disputes/describe", {"id": "d-9", "description": "B"}),
        ("/api/disputes/delete", {"id": "d-9"}),
    ]:
        status, answer = _post(root, path, body)
        assert status == 400, path
        assert answer["error"]

    assert (root / "disputes.json").read_bytes() == before


def test_a_dispute_action_that_does_not_exist_answers_404(tmp_path):
    """id: ADR-0018"""
    status, body = _post(_write_people(tmp_path), "/api/disputes/paint", {"id": "d-1"})

    assert status == 404
    assert body["error"] == "No such dispute action."


def test_a_disputes_json_that_is_not_json_is_named_and_not_written(tmp_path):
    """id: ADR-0018"""
    root = _write_people(tmp_path, groups=[{"name": "Side A", "members": []}])
    (root / "disputes.json").write_text("{", encoding="utf-8")

    assert "not readable JSON" in _get(root)["disputes_problem"]
    for path, body in [
        ("/api/disputes/create", {"name": "Residence"}),
        ("/api/groups/dispute", {"name": "Side A", "dispute": "d-1"}),
    ]:
        status, answer = _post(root, path, body)
        assert status == 409, path
        assert "disputes.json" in answer["error"]
    assert (root / "disputes.json").read_text(encoding="utf-8") == "{"


def test_the_undo_of_a_dispute_write_puts_the_file_back(tmp_path):
    """id: ADR-0018"""
    root = _write_disputes(_write_people(tmp_path), [RESIDENCE])
    before = _read_disputes(root)

    _, body = _post(root, "/api/disputes/delete", {"id": "d-1"})
    status, undone = _post(root, "/api/disputes/undo", {"undo": body["undo"]})

    assert status == 200
    assert _read_disputes(root) == before
    assert undone["disputes"] == [RESIDENCE]


def test_an_undo_of_a_dispute_that_no_longer_fits_is_refused(tmp_path):
    """id: ADR-0018"""
    root = _write_people(tmp_path)
    _, body = _post(root, "/api/disputes/create", {"name": "Residence"})
    _post(root, "/api/disputes/rename", {"id": "d-1", "new_name": "Home"})
    before = _read_disputes(root)

    status, answer = _post(root, "/api/disputes/undo", {"undo": body["undo"]})

    assert status == 409
    assert "disputes.json changed" in answer["error"]
    assert _read_disputes(root) == before


def test_the_browser_sets_the_dispute_colour_description_and_place(tmp_path):
    """id: ADR-0016"""
    root = _write_disputes(
        _write_people(
            tmp_path,
            groups=[
                {"name": "Side A", "members": []},
                {"name": "Side B", "members": []},
            ],
        ),
        [RESIDENCE],
    )

    assert (
        _post(root, "/api/groups/dispute", {"name": "Side B", "dispute": "d-1"})[0]
        == 200
    )
    assert (
        _post(root, "/api/groups/colour", {"name": "Side B", "colour": "red"})[0] == 200
    )
    assert (
        _post(
            root, "/api/groups/describe", {"name": "Side B", "description": "Mother"}
        )[0]
        == 200
    )
    status, body = _post(
        root, "/api/groups/move", {"name": "Side B", "direction": "up"}
    )

    assert status == 200
    assert body["groups"] == [
        {
            "name": "Side B",
            "dispute": "d-1",
            "colour": "red",
            "description": "Mother",
            "members": [],
        },
        {"name": "Side A", **NO_DETAILS, "members": []},
    ]
    assert _read_people(root)["groups"][0] == {
        "name": "Side B",
        "members": [],
        "dispute": "d-1",
        "colour": "red",
        "description": "Mother",
    }


def test_a_refused_group_detail_answers_400_and_changes_no_file(tmp_path):
    """id: ADR-0016"""
    root = _write_disputes(
        _write_people(tmp_path, groups=[{"name": "Side A", "members": []}]),
        [RESIDENCE],
    )
    before = (root / "people.json").read_bytes()

    for path, body in [
        ("/api/groups/dispute", {"name": "Side A", "dispute": "d-9"}),
        ("/api/groups/colour", {"name": "Side A", "colour": "teal"}),
        ("/api/groups/describe", {"name": "Side A", "description": "x" * 1001}),
        ("/api/groups/move", {"name": "Side A", "direction": "up"}),
        ("/api/groups/move", {"name": "Side A", "direction": "sideways"}),
        ("/api/groups/colour", {"name": "Nobody", "colour": "red"}),
    ]:
        status, answer = _post(root, path, body)
        assert status == 400, (path, body)
        assert answer["error"]

    assert (root / "people.json").read_bytes() == before


def test_a_dispute_write_needs_a_people_json(tmp_path):
    """id: ADR-0018"""
    status, body = _post(tmp_path, "/api/disputes/create", {"name": "Residence"})

    assert status == 404
    assert not (tmp_path / "disputes.json").exists()


def _indexed(root, groups, disputes):
    _write_people(_archive(root), groups=groups)
    _write_disputes(root, disputes)
    build_index(ArchiveStorage(root))
    return root


def test_the_overview_names_each_dispute_and_the_dispute_of_each_group(tmp_path):
    """id: ADR-0018"""
    root = _indexed(
        tmp_path,
        groups=[
            {
                "name": "Side A",
                "members": ["Anna Beispiel"],
                "dispute": "d-1",
                "colour": "blue",
            },
            {"name": "Side B", "members": ["Bob Muster"], "dispute": "d-1"},
            {"name": "Family", "members": [], "description": "Close family"},
        ],
        disputes=[RESIDENCE, {"id": "d-2", "name": "Contact"}],
    )

    body = _get(root, "/api/overview")

    assert body["disputes"] == [
        RESIDENCE,
        {"id": "d-2", "name": "Contact", "description": ""},
    ]
    assert body["disputes_problem"] == ""
    assert [
        (group["name"], group["dispute"], group["colour"], group["description"])
        for group in body["groups"]
    ] == [
        ("Side A", "d-1", "blue", ""),
        ("Side B", "d-1", "", ""),
        ("Family", "", "", "Close family"),
    ]
    assert body["groups"][0]["records"] == 3


def test_the_overview_has_no_dispute_without_disputes_json(tmp_path):
    """id: ADR-0018"""
    root = _write_people(_archive(tmp_path))
    build_index(ArchiveStorage(root))

    body = _get(root, "/api/overview")

    assert body["disputes"] == []
    assert body["disputes_problem"] == ""


def test_the_overview_names_a_disputes_json_that_is_not_json(tmp_path):
    """id: ADR-0018"""
    root = _write_people(_archive(tmp_path))
    build_index(ArchiveStorage(root))
    (root / "disputes.json").write_text("{", encoding="utf-8")

    body = _get(root, "/api/overview")

    assert body["disputes"] == []
    assert "not readable JSON" in body["disputes_problem"]


def test_a_change_of_a_dispute_or_a_group_detail_keeps_the_index_current(tmp_path):
    """id: ADR-0018"""
    root = _indexed(
        tmp_path,
        groups=[{"name": "Side A", "members": []}, {"name": "B", "members": []}],
        disputes=[],
    )

    _post(root, "/api/disputes/create", {"name": "Residence"})
    _post(root, "/api/groups/dispute", {"name": "Side A", "dispute": "d-1"})
    _post(root, "/api/groups/colour", {"name": "Side A", "colour": "green"})
    _post(root, "/api/groups/move", {"name": "B", "direction": "up"})

    assert _get(root, "/api/index/state")["people_changed"] is False
