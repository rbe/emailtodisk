"""The timeline filters by person and by group, with the rule of the query's role filters."""

from __future__ import annotations

import json

from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.timeline import timeline_window
from email_to_disk.serve.http import ServeRequest, dispatch
from tests.test_query_roles import Index

ANNA = "anna@example.test"
BERT = "bert@example.test"
CARA = "cara@example.test"


def _records(body: dict) -> list[str]:
    shown = [r for m in body["months"] for r in m["records"]]
    return [r["description"] for r in [*shown, *body["undated"]["records"]]]


def _counts(body: dict) -> dict[str, int]:
    return {m["key"]: m["count"] for m in body["months"]}


def _archive(root):
    """Anna speaks in January and undated, Bert in February to Anna about Cara, Cara in March."""
    index = Index(root)
    anna = index.person("Anna", address=ANNA)
    bert = index.person("Bert", address=BERT)
    cara = index.person("Cara", address=CARA)
    for person in (anna, cara):
        index.conn.execute(
            "UPDATE aliases SET evidence = 'manual' WHERE person_id = ? AND kind = 'name'",
            (person,),
        )
    unit = index.unit("2024-01-10_0800_a_1000")
    january = index.event(unit, date="2024-01-10", description="january")
    february = index.event(unit, date="2024-02-10", description="february")
    march = index.event(unit, date="2024-03-10", description="march")
    undated = index.event(unit, date=None, description="undated")
    index.role(january, "speaker", name="Anna", address=ANNA, person=anna)
    index.role(january, "addressee", name="Bert", address=BERT, person=bert)
    index.role(february, "speaker", name="Bert", address=BERT, person=bert)
    index.role(february, "addressee", name="Anna", address=ANNA, person=anna)
    index.role(february, "about", name="Cara", address=CARA, person=cara)
    index.role(march, "signer", name="Cara", address=CARA, person=cara)
    index.role(undated, "speaker", name="Anna", address=ANNA, person=anna)
    index.done()
    (root / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [{"name": "Anna"}, {"name": "Bert"}, {"name": "Cara"}],
                "groups": [{"name": "Team", "members": ["Anna", "Cara"]}],
            }
        ),
        encoding="utf-8",
    )
    return root


def test_without_a_filter_the_timeline_is_unchanged(tmp_path):
    """id: ADR-0014"""
    root = _archive(tmp_path)
    plain = timeline_window(root)
    assert timeline_window(root, people=[], group="", roles=[]) == plain
    assert timeline_window(root, roles=["about"]) == plain
    assert _counts(plain) == {"2024-01": 1, "2024-02": 1, "2024-03": 1}
    assert plain["undated"]["count"] == 1


def test_a_person_filter_reads_each_role_of_the_query(tmp_path):
    """id: ADR-0008"""
    root = _archive(tmp_path)
    by = timeline_window(root, month="2024-01", people=["Anna"], roles=["said_by"])
    assert _records(by) == ["january"]
    to = timeline_window(root, month="2024-02", people=["Anna"], roles=["said_to"])
    assert _records(to) == ["february"]
    about = timeline_window(root, month="2024-02", people=["Cara"], roles=["about"])
    assert _records(about) == ["february"]
    assert _counts(about) == {"2024-02": 1}


def test_a_signer_counts_as_saying_it(tmp_path):
    """id: ADR-0008"""
    body = timeline_window(_archive(tmp_path), people=["Cara"], roles=["said_by"])
    assert _counts(body) == {"2024-03": 1}


def test_a_role_that_is_not_ticked_does_not_match(tmp_path):
    """id: ADR-0008"""
    body = timeline_window(_archive(tmp_path), people=["Cara"], roles=["said_to"])
    assert _counts(body) == {}
    assert "No record matches this filter." in body["note"]


def test_every_role_is_read_by_default_and_counts_cover_matches_only(tmp_path):
    """id: ADR-0014"""
    body = timeline_window(_archive(tmp_path), people=["Anna"])
    assert _counts(body) == {"2024-01": 1, "2024-02": 1}
    assert body["undated"]["count"] == 1
    assert body["note"] == ""


def test_an_address_names_the_person(tmp_path):
    """id: ADR-0008"""
    body = timeline_window(_archive(tmp_path), people=[BERT], roles=["said_by"])
    assert _counts(body) == {"2024-02": 1}


def test_several_people_match_when_one_of_them_does(tmp_path):
    """id: ADR-0014"""
    body = timeline_window(_archive(tmp_path), people=["Bert", "Cara"])
    assert _counts(body) == {"2024-01": 1, "2024-02": 1, "2024-03": 1}
    assert body["undated"]["count"] == 0


def test_a_group_matches_a_record_of_any_member(tmp_path):
    """id: ADR-0016"""
    body = timeline_window(_archive(tmp_path), group="Team", roles=["said_by"])
    assert _counts(body) == {"2024-01": 1, "2024-03": 1}
    assert body["undated"]["count"] == 1
    assert _records(body) == ["march"]


def test_a_group_name_is_compared_as_the_page_compares_it(tmp_path):
    """id: ADR-0016"""
    body = timeline_window(_archive(tmp_path), group="  team ")
    assert _counts(body) == {"2024-01": 1, "2024-02": 1, "2024-03": 1}


def test_an_unknown_group_answers_empty_with_a_note(tmp_path):
    """id: ADR-0016"""
    body = timeline_window(_archive(tmp_path), group="Nobody")
    assert body["months"] == []
    assert body["undated"]["count"] == 0
    assert "No group named 'Nobody' in people.json." in body["note"]


def test_a_name_that_resolves_to_nobody_answers_empty_with_a_note(tmp_path):
    """id: ADR-0008"""
    body = timeline_window(_archive(tmp_path), people=["Zed"])
    assert body["months"] == []
    assert "No record matches this filter." in body["note"]


def test_a_filter_with_a_month_opens_only_matching_records(tmp_path):
    """id: ADR-0014"""
    body = timeline_window(_archive(tmp_path), month="2024-02", people=["Anna"])
    assert _records(body) == ["february"]


def _post(root, payload):
    response = dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/timeline",
            json.dumps(payload).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
    )
    assert response.status == 200, response.body
    return json.loads(response.body)


def test_the_route_takes_people_group_and_roles(tmp_path):
    """id: ADR-0014"""
    root = _archive(tmp_path)
    body = _post(root, {"people": ["Anna"], "roles": ["said_by"]})
    assert _counts(body) == {"2024-01": 1}
    assert _counts(_post(root, {"group": "Team", "roles": ["said_by"]})) == {
        "2024-01": 1,
        "2024-03": 1,
    }
    assert _post(root, {}) == timeline_window(root)


def test_the_route_ignores_fields_of_the_wrong_type(tmp_path):
    """id: ADR-0014"""
    root = _archive(tmp_path)
    assert _post(root, {"people": "Anna", "roles": 3}) == timeline_window(root)
