"""Groups of people in `corpus serve`: the routes, the page Groups, and the counts of the Overview."""

from __future__ import annotations

import json

import pytest

from email_to_disk.analysis.schema import EventKind, Participant
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.people_groups import COLOURS
from email_to_disk.index.query import _units_for_role
from email_to_disk.index.query_command import open_index
from email_to_disk.serve import http
from email_to_disk.serve.http import dispatch
from tests.test_index_people import chat_unit
from tests.test_index_query import event, unit
from tests.test_serve import _req

ANNA = Participant("Anna Beispiel", "anna@example.test", "sender")
BOB = Participant("Bob Muster", "bob@example.test", "sender")
CARL = Participant("Carl Unbekannt", "carl@example.test", "sender")

PEOPLE = [
    {
        "name": "Anna Beispiel",
        "aliases": ["Anna Beispiel", "anna@example.test"],
        "kept": True,
    },
    {
        "name": "Bob Muster",
        "aliases": ["Bob Muster", "bob@example.test"],
        "kept": True,
    },
    {"name": "Clara", "aliases": ["Clara"]},
]

#: The dispute, the colour, and the description of a group that has none (ADR-0016).
NO_DETAILS = {"dispute": "", "colour": "", "description": ""}


def _write_people(root, **keys):
    document = {"people": PEOPLE, **keys}
    (root / "people.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def _read_people(root) -> dict:
    return json.loads((root / "people.json").read_text(encoding="utf-8"))


def _get(root, path="/api/groups") -> dict:
    response = dispatch(root, _req("GET", path))
    assert response.status == 200
    return json.loads(response.body)


def _post(root, path, body):
    response = dispatch(root, _req("POST", path, body))
    return response.status, json.loads(response.body)


def _archive(root):
    """Three units: Anna and Bob share one, each has one alone, and Carl has one."""
    unit(
        root,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(kind=EventKind.REQUEST), event(kind=EventKind.PAYMENT)],
    )
    unit(root, "2024-02-01_1000_b_1002", [BOB], [event(kind=EventKind.REQUEST)])
    unit(
        root,
        "2024-03-01_1100_c_1003",
        [ANNA, BOB],
        [event(kind=EventKind.REQUEST)],
    )
    unit(root, "2024-04-01_1200_d_1004", [CARL], [event(kind=EventKind.REQUEST)])
    return root


def _indexed(root, **keys):
    _write_people(_archive(root), **keys)
    build_index(ArchiveStorage(root))
    return root


def test_an_archive_with_no_people_json_has_no_group_and_no_person(tmp_path):
    """id: ADR-0016"""
    assert _get(tmp_path) == {
        "has_people_file": False,
        "people": [],
        "colours": list(COLOURS),
        "disputes": [],
        "disputes_problem": "",
        "groups": [],
    }


def test_the_groups_route_names_the_people_that_can_be_members(tmp_path):
    """id: ADR-0016"""
    root = _write_people(
        tmp_path, groups=[{"name": "Side A", "members": ["anna beispiel", "Dora"]}]
    )

    assert _get(root) == {
        "has_people_file": True,
        "people": ["Anna Beispiel", "Bob Muster"],
        "colours": list(COLOURS),
        "disputes": [],
        "disputes_problem": "",
        "groups": [
            {
                "name": "Side A",
                **NO_DETAILS,
                "members": [
                    {"name": "Anna Beispiel", "known": True},
                    {"name": "Dora", "known": False},
                ],
            }
        ],
    }


def test_the_groups_route_refuses_a_people_json_that_is_not_json(tmp_path):
    """id: ADR-0016"""
    (tmp_path / "people.json").write_text("{", encoding="utf-8")

    response = dispatch(tmp_path, _req("GET", "/api/groups"))

    assert response.status == 409
    assert "not readable JSON" in json.loads(response.body)["error"]


def test_the_browser_creates_renames_fills_and_deletes_a_group(tmp_path):
    """id: ADR-0016"""
    root = _write_people(tmp_path)

    status, body = _post(root, "/api/groups/create", {"name": "Side A"})
    assert status == 200
    assert body["groups"] == [{"name": "Side A", **NO_DETAILS, "members": []}]

    status, body = _post(
        root,
        "/api/groups/member",
        {"group": "Side A", "person": "Bob Muster", "member": True},
    )
    assert status == 200
    assert _read_people(root)["groups"] == [
        {"name": "Side A", "members": ["Bob Muster"]}
    ]

    status, body = _post(
        root, "/api/groups/rename", {"name": "Side A", "new_name": "Family"}
    )
    assert status == 200
    assert body["groups"][0]["name"] == "Family"

    status, body = _post(
        root,
        "/api/groups/member",
        {"group": "Family", "person": "Bob Muster", "member": False},
    )
    assert body["groups"] == [{"name": "Family", **NO_DETAILS, "members": []}]

    status, body = _post(root, "/api/groups/delete", {"name": "Family"})
    assert status == 200
    assert _read_people(root)["groups"] == []
    assert _read_people(root)["people"] == PEOPLE


def test_a_refused_group_write_answers_400_and_changes_no_file(tmp_path):
    """id: ADR-0016"""
    root = _write_people(tmp_path, groups=[{"name": "Side A", "members": []}])
    before = (root / "people.json").read_text(encoding="utf-8")

    refused = [
        ("/api/groups/create", {"name": " "}),
        ("/api/groups/create", {"name": "side a"}),
        ("/api/groups/rename", {"name": "Nobody", "new_name": "B"}),
        ("/api/groups/delete", {"name": "Nobody"}),
        ("/api/groups/member", {"group": "Side A", "person": "Dora", "member": True}),
        ("/api/groups/member", {"group": "Side A", "person": "Clara", "member": True}),
        ("/api/groups/member", {"group": "Side A", "person": "Bob Muster"}),
    ]
    for path, body in refused:
        status, answer = _post(root, path, body)
        assert status == 400, path
        assert answer["error"]

    assert (root / "people.json").read_text(encoding="utf-8") == before


def test_a_group_action_that_does_not_exist_answers_404(tmp_path):
    """id: ADR-0016"""
    status, body = _post(_write_people(tmp_path), "/api/groups/paint", {"name": "A"})

    assert status == 404
    assert body["error"] == "No such group action."


def test_a_group_write_needs_a_people_json(tmp_path):
    """id: ADR-0016"""
    status, body = _post(tmp_path, "/api/groups/create", {"name": "Side A"})

    assert status == 404
    assert "corpus people --draft" in body["error"]
    assert not (tmp_path / "people.json").exists()


def test_the_undo_of_a_group_write_puts_the_file_back(tmp_path):
    """id: ADR-0016"""
    root = _write_people(
        tmp_path, groups=[{"name": "Side A", "members": ["Bob Muster"]}]
    )
    before = _read_people(root)

    status, body = _post(root, "/api/groups/delete", {"name": "Side A"})
    assert status == 200
    assert _read_people(root)["groups"] == []

    status, undone = _post(root, "/api/groups/undo", {"undo": body["undo"]})

    assert status == 200
    assert _read_people(root) == before
    assert undone["groups"][0]["members"] == [{"name": "Bob Muster", "known": True}]


def test_an_undo_that_no_longer_fits_is_refused_and_writes_nothing(tmp_path):
    """id: ADR-0016"""
    root = _write_people(tmp_path)
    _, body = _post(root, "/api/groups/create", {"name": "Side A"})
    _post(root, "/api/groups/rename", {"name": "Side A", "new_name": "Family"})
    before = _read_people(root)

    status, answer = _post(root, "/api/groups/undo", {"undo": body["undo"]})

    assert status == 409
    assert answer["error"]
    assert _read_people(root) == before


def test_a_rename_of_a_person_in_the_queue_renames_the_member(tmp_path):
    """id: ADR-0016"""
    root = _write_people(
        tmp_path, groups=[{"name": "Side A", "members": ["Anna Beispiel"]}]
    )

    status, body = _post(
        root,
        "/api/people/save",
        {"name": "Anna Beispiel", "aliases": ["Anna Beispiel"], "display": "Anna B."},
    )

    assert status == 200
    assert _read_people(root)["groups"] == [{"name": "Side A", "members": ["Anna B."]}]

    status, _ = _post(root, "/api/people/restore", {"undo": body["undo"]})
    assert status == 200
    assert _read_people(root)["groups"] == [
        {"name": "Side A", "members": ["Anna Beispiel"]}
    ]


def test_ignoring_people_below_a_threshold_removes_them_from_each_group(tmp_path):
    """id: ADR-0016"""
    unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event(actors=("Clara",))])
    build_index(ArchiveStorage(tmp_path))
    root = _write_people(
        tmp_path, groups=[{"name": "Side A", "members": ["Clara", "Bob Muster"]}]
    )

    status, body = _post(root, "/api/people/ignore-below", {"threshold": 5})

    assert status == 200
    assert body["moved"] == 1
    assert _read_people(root)["groups"] == [
        {"name": "Side A", "members": ["Bob Muster"]}
    ]


def test_the_react_page_is_served_at_groups(tmp_path, monkeypatch):
    """id: ADR-0016"""
    app = tmp_path / "app"
    app.mkdir()
    (app / "index.html").write_text("<!doctype html><title>built</title>", "utf-8")
    monkeypatch.setattr(http, "APP_DIR", app)

    response = dispatch(tmp_path, _req("GET", "/groups"))

    assert response.status == 200
    assert b"built" in response.body


def test_the_overview_has_no_group_when_people_json_has_none(tmp_path):
    """id: ADR-0016"""
    body = _get(_indexed(tmp_path), "/api/overview")

    assert body["groups"] == []
    assert body["groups_problem"] == ""
    assert body["people_in_no_group"] == body["people"]


def test_a_group_counts_a_record_once_and_each_member_alone(tmp_path):
    """id: ADR-0016"""
    root = _indexed(
        tmp_path,
        groups=[
            {"name": "Side A", "members": ["Anna Beispiel", "Bob Muster"]},
            {"name": "Family", "members": ["Bob Muster"]},
            {"name": "Empty", "members": []},
        ],
    )

    body = _get(root, "/api/overview")

    assert body["groups"] == [
        {
            "name": "Side A",
            **NO_DETAILS,
            "records": 4,
            "members": [
                {"name": "Anna Beispiel", "records": 3, "state": "counted"},
                {"name": "Bob Muster", "records": 2, "state": "counted"},
            ],
        },
        {
            "name": "Family",
            **NO_DETAILS,
            "records": 2,
            "members": [{"name": "Bob Muster", "records": 2, "state": "counted"}],
        },
        {"name": "Empty", **NO_DETAILS, "records": 0, "members": []},
    ]


def test_the_people_in_no_group_leave_out_each_member(tmp_path):
    """id: ADR-0016"""
    root = _indexed(tmp_path, groups=[{"name": "Side A", "members": ["Anna Beispiel"]}])

    body = _get(root, "/api/overview")

    assert [person["name"] for person in body["people_in_no_group"]] == [
        "Bob Muster",
        "Carl Unbekannt",
    ]
    assert len(body["people"]) == 3


def test_a_member_states_why_it_has_no_count(tmp_path):
    """id: ADR-0016"""
    root = _indexed(tmp_path)
    people = [*PEOPLE, {"name": "Dora Neu", "aliases": ["Dora Neu"], "kept": True}]
    (root / "people.json").write_text(
        json.dumps(
            {
                "people": people,
                "groups": [{"name": "Side A", "members": ["Dora Neu", "Emil"]}],
            }
        ),
        encoding="utf-8",
    )

    body = _get(root, "/api/overview")

    assert body["groups"] == [
        {
            "name": "Side A",
            **NO_DETAILS,
            "records": 0,
            "members": [
                {"name": "Dora Neu", "records": 0, "state": "not_indexed"},
                {"name": "Emil", "records": 0, "state": "unknown"},
            ],
        }
    ]


def test_the_overview_names_a_people_json_that_is_not_json(tmp_path):
    """id: ADR-0016"""
    root = _indexed(tmp_path)
    (root / "people.json").write_text("{", encoding="utf-8")

    body = _get(root, "/api/overview")

    assert body["groups"] == []
    assert "not readable JSON" in body["groups_problem"]


def _people_changed(root):
    return _get(root, "/api/index/state")["people_changed"]


def test_a_change_of_a_group_does_not_say_that_the_index_is_behind(tmp_path):
    """id: ADR-0016"""
    root = _indexed(tmp_path)
    _post(root, "/api/people/status", {"name": "Clara", "status": "kept"})
    build_index(ArchiveStorage(root))
    assert _people_changed(root) is False

    _post(root, "/api/groups/create", {"name": "Side A"})
    _post(
        root,
        "/api/groups/member",
        {"group": "Side A", "person": "Bob Muster", "member": True},
    )

    assert _people_changed(root) is False
    build_index(ArchiveStorage(root))
    _post(root, "/api/groups/delete", {"name": "Side A"})
    assert _people_changed(root) is False


def test_a_change_of_a_person_still_says_that_the_index_is_behind(tmp_path):
    """id: ADR-0016"""
    root = _indexed(tmp_path, groups=[{"name": "Side A", "members": []}])
    assert _people_changed(root) is False

    _post(root, "/api/people/status", {"name": "Clara", "status": "kept"})

    assert _people_changed(root) is True


def test_a_people_json_that_is_not_json_is_compared_by_its_bytes(tmp_path):
    """id: ADR-0016"""
    root = _indexed(tmp_path)
    (root / "people.json").write_text("{", encoding="utf-8")

    assert _people_changed(root) is True


def test_a_group_write_with_a_body_that_is_no_object_answers_400(tmp_path):
    """id: ADR-0016"""
    root = _write_people(tmp_path)
    before = (root / "people.json").read_text(encoding="utf-8")

    status, body = _post(root, "/api/groups/create", ["Side A"])

    assert status == 400
    assert body["error"] == "Body must be a JSON object."
    assert (root / "people.json").read_text(encoding="utf-8") == before


def _chat_archive(root, settings, people, members):
    """Two conversations with one Nancy each: 2 records in the first, 1 in the second."""
    chat_unit(
        root,
        "WhatsApp mit N",
        ["Nancy"],
        [event(kind=EventKind.REQUEST), event(kind=EventKind.PAYMENT)],
        settings=settings,
    )
    chat_unit(
        root,
        "Telegram Gruppe",
        ["Nancy", "Otto"],
        [event(kind=EventKind.REQUEST)],
        settings=settings,
    )
    (root / "people.json").write_text(
        json.dumps(
            {"people": people, "groups": [{"name": "Side A", "members": members}]}
        ),
        encoding="utf-8",
    )
    build_index(ArchiveStorage(root))
    return root


def _member_counts(root) -> dict[str, int]:
    [group] = _get(root, "/api/overview")["groups"]
    return {member["name"]: member["records"] for member in group["members"]}


def test_a_member_counts_the_records_of_its_chat_name_in_each_conversation(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    people = [{"name": "Nancy", "aliases": ["Nancy"], "kept": True}]
    root = _chat_archive(tmp_path, settings_for(tmp_path), people, ["Nancy"])

    body = _get(root, "/api/overview")

    assert body["groups"][0]["records"] == 3
    assert _member_counts(root) == {"Nancy": 3}
    assert [person["name"] for person in body["people_in_no_group"]] == ["Otto"]


def test_a_member_counts_a_chat_name_that_is_one_of_its_aliases(tmp_path, settings_for):
    """id: ADR-0008"""
    people = [{"name": "Nancy Muster", "aliases": ["Nancy"], "kept": True}]
    root = _chat_archive(tmp_path, settings_for(tmp_path), people, ["Nancy Muster"])

    assert _member_counts(root) == {"Nancy Muster": 3}


def test_a_group_counts_a_record_of_two_chat_members_once(tmp_path, settings_for):
    """id: ADR-0016"""
    people = [
        {"name": "Nancy", "aliases": ["Nancy"], "kept": True},
        {"name": "Otto", "aliases": ["Otto"], "kept": True},
    ]
    root = _chat_archive(tmp_path, settings_for(tmp_path), people, ["Nancy", "Otto"])

    assert _member_counts(root) == {"Nancy": 3, "Otto": 1}
    assert _get(root, "/api/overview")["groups"][0]["records"] == 3


def test_a_chat_name_that_two_people_claim_counts_for_neither(tmp_path, settings_for):
    """id: ADR-0008"""
    people = [
        {"name": "Nancy Muster", "aliases": ["Nancy"], "kept": True},
        {"name": "Nancy Beispiel", "aliases": ["Nancy"], "kept": True},
    ]
    root = _chat_archive(
        tmp_path, settings_for(tmp_path), people, ["Nancy Muster", "Nancy Beispiel"]
    )

    assert _member_counts(root) == {"Nancy Muster": 0, "Nancy Beispiel": 0}


@pytest.mark.parametrize("wanted", [{"group": "Side A"}, {"person": "Nancy Muster"}])
def test_the_query_finds_the_records_of_a_chat_member(tmp_path, settings_for, wanted):
    """id: ADR-0008"""
    people = [{"name": "Nancy Muster", "aliases": ["Nancy"], "kept": True}]
    root = _chat_archive(tmp_path, settings_for(tmp_path), people, ["Nancy Muster"])

    status, body = _post(root, "/api/query", wanted)

    assert status == 200
    assert {unit["conversation"] for unit in body["units"]} == {
        "WhatsApp mit N",
        "Telegram Gruppe",
    }
    assert not [note for note in body["notes"] if "people in this archive" in note]


def test_a_query_for_a_chat_name_that_is_not_accepted_says_how_many_people_it_names(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root = _chat_archive(tmp_path, settings_for(tmp_path), [], [])

    _, body = _post(root, "/api/query", {"person": "Nancy"})

    assert [note for note in body["notes"] if "'Nancy' names 2 people" in note]


def test_the_sender_filter_finds_an_accepted_name_in_each_chat(tmp_path, settings_for):
    """id: ADR-0008"""
    people = [{"name": "Nancy Muster", "aliases": ["Nancy"], "kept": True}]
    root = _chat_archive(tmp_path, settings_for(tmp_path), people, [])

    conn = open_index(root, quiet=True)
    roles = {row[0] for row in conn.execute("SELECT DISTINCT role FROM participants")}
    found = {
        unit for role in roles for unit in _units_for_role(conn, "Nancy Muster", role)
    }
    conn.close()

    assert len(found) == 2


@pytest.mark.parametrize("wanted", [{"group": "Side A"}, {"people": ["Nancy Muster"]}])
def test_the_timeline_finds_what_a_chat_member_said(tmp_path, settings_for, wanted):
    """id: ADR-0008"""
    chat_unit(
        tmp_path,
        "WhatsApp mit N",
        ["Nancy"],
        [event(actors=("Nancy",))],
        settings=settings_for(tmp_path),
    )
    people = [{"name": "Nancy Muster", "aliases": ["Nancy"], "kept": True}]
    _write_people(
        tmp_path,
        people=people,
        groups=[{"name": "Side A", "members": ["Nancy Muster"]}],
    )
    build_index(ArchiveStorage(tmp_path))

    status, body = _post(tmp_path, "/api/timeline", wanted)

    assert status == 200
    assert "No record matches this filter." not in json.dumps(body)
