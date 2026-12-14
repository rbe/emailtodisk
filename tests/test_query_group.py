"""The query filters by one group of people.json, with the roles the reader ticks (ADR-0016)."""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec, spec_from_args
from email_to_disk.index.schema import index_path
from email_to_disk.index.saved_queries import (
    SAVED_QUERIES_FILENAME,
    spec_from_payload,
    spec_to_payload,
)
from email_to_disk.serve.http import dispatch
from tests.test_serve import _req
from tests.test_timeline_person_filter import _archive


def _groups(root):
    """Team is Anna and Cara. Others is Anna and a name that is no entry of people."""
    (root / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [{"name": "Anna"}, {"name": "Bert"}, {"name": "Cara"}],
                "groups": [
                    {"name": "Team", "members": ["Anna", "Cara"]},
                    {"name": "Others", "members": ["Anna", "Ghost"]},
                    {"name": "Empty", "members": []},
                ],
            }
        ),
        encoding="utf-8",
    )


def _query(root, payload):
    response = dispatch(root, _req("POST", "/api/query", payload))
    assert response.status == 200, response.body
    return json.loads(response.body)


def _records(body):
    return sorted(
        record["description"] for unit in body["units"] for record in unit["records"]
    )


def _archive_with_groups(tmp_path):
    root = _archive(tmp_path)
    _groups(root)
    return root


def test_without_a_group_the_answer_is_unchanged(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    plain = _query(root, {})
    assert _records(plain) == ["february", "january", "march", "undated"]
    assert _query(root, {"group": ""}) == plain
    assert _query(root, {"group_roles": ["about"]}) == plain
    assert "group" not in spec_to_payload(QuerySpec())


def test_a_group_matches_a_member_that_said_it(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    body = _query(root, {"group": "Team", "group_roles": ["said_by"]})
    assert _records(body) == ["january", "march", "undated"]


def test_a_group_matches_a_member_that_was_addressed(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    body = _query(root, {"group": "Team", "group_roles": ["said_to"]})
    assert _records(body) == ["february"]


def test_a_group_matches_a_member_that_the_record_is_about(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    body = _query(root, {"group": "Team", "group_roles": ["about"]})
    assert _records(body) == ["february"]


def test_without_ticked_roles_a_group_reads_all_three(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    every = _query(root, {"group": "Team"})
    assert _records(every) == ["february", "january", "march", "undated"]
    assert _query(root, {"group": "Team", "group_roles": []}) == every
    assert (
        _query(root, {"group": "Team", "group_roles": ["said_by", "said_to", "about"]})
        == every
    )
    two = _query(root, {"group": "Team", "group_roles": ["said_to", "about"]})
    assert _records(two) == ["february"]


def test_a_group_name_is_compared_as_the_page_compares_it(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    body = _query(root, {"group": "  team ", "group_roles": ["said_by"]})
    assert _records(body) == ["january", "march", "undated"]


def test_a_member_that_names_nobody_matches_nothing_and_the_others_still_match(
    tmp_path,
):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    body = _query(root, {"group": "Others", "group_roles": ["said_by"]})
    assert _records(body) == ["january", "undated"]
    assert body["notes"] == []


def test_a_group_without_members_matches_nothing(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    body = _query(root, {"group": "Empty"})
    assert body["units"] == []
    assert body["matched_units"] == 0


def test_an_unknown_group_adds_a_note_and_matches_nothing(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    body = _query(root, {"group": "Nobody"})
    assert body["units"] == []
    assert body["matched_units"] == 0
    assert "No group named 'Nobody' in people.json." in body["notes"]


def test_a_group_narrows_with_the_other_filters_like_a_person_filter(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    with_person = _query(
        root, {"group": "Team", "group_roles": ["said_by"], "said_by": ["Cara"]}
    )
    assert _records(with_person) == ["march"]
    with_date = _query(root, {"group": "Team", "since": "2024-02"})
    assert _records(with_date) == ["february", "march"]
    with_kind = _query(root, {"group": "Team", "kinds": ["payment"]})
    assert with_kind["units"] == []


def _searchable(root):
    """Give each record's description a row of the text index, as `index` does."""
    conn = sqlite3.connect(index_path(root))
    for event_id, unit_id, description in conn.execute(
        "SELECT id, unit_id, description FROM events"
    ).fetchall():
        conn.execute(
            "INSERT INTO fts (text, field, unit_id, ref_id) VALUES (?, 'description', ?, ?)",
            (description, unit_id, event_id),
        )
    conn.commit()
    conn.close()


def test_a_group_with_text_asks_each_record_row_by_row(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    _searchable(root)
    assert _query(root, {"text": "february"})["matched_units"] == 1
    body = _query(
        root, {"group": "Team", "group_roles": ["said_by"], "text": "february"}
    )
    assert _records(body) == []
    body = _query(root, {"group": "Team", "group_roles": ["said_by"], "text": "march"})
    assert _records(body) == ["march"]


def test_the_search_reads_the_group_from_the_archive_of_the_index(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    conn = open_index(root, quiet=True)
    try:
        result = search(conn, QuerySpec(group="Team", group_roles=("said_to",)))
        assert result.matched_events == 1
        assert result.notes == []
    finally:
        conn.close()


def test_a_saved_query_keeps_the_group_and_its_roles(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    saved = dispatch(
        root,
        _req(
            "POST",
            "/api/query/save",
            {"name": "team-said", "group": "Team", "group_roles": ["said_by"]},
        ),
    )
    assert saved.status == 200, saved.body
    stored = json.loads((root / SAVED_QUERIES_FILENAME).read_text(encoding="utf-8"))
    assert stored["queries"]["team-said"] == {
        "group": "Team",
        "group_roles": ["said_by"],
    }
    loaded = _query(root, {"load": "team-said"})
    assert loaded == _query(root, {"group": "Team", "group_roles": ["said_by"]})
    assert _records(loaded) == ["january", "march", "undated"]


def test_a_saved_query_without_the_group_still_loads(tmp_path):
    """id: ADR-0016"""
    root = _archive_with_groups(tmp_path)
    (root / SAVED_QUERIES_FILENAME).write_text(
        json.dumps({"queries": {"old": {"said_by": ["Cara"]}}}), encoding="utf-8"
    )
    spec = spec_from_payload({"said_by": ["Cara"]}, near_miss_threshold=0.8, limit=25)
    assert spec.group == ""
    assert spec.group_roles == ()
    assert _records(_query(root, {"load": "old"})) == ["march"]


def test_the_payload_round_trips_the_group(tmp_path):
    """id: ADR-0016"""
    spec = QuerySpec(group="Team", group_roles=("said_to", "about"))
    payload = spec_to_payload(spec)
    assert payload == {"group": "Team", "group_roles": ["said_to", "about"]}
    again = spec_from_payload(payload, near_miss_threshold=0.8, limit=25)
    assert (again.group, again.group_roles) == ("Team", ("said_to", "about"))


def test_the_command_line_names_the_group_and_its_roles():
    """id: ADR-0016"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(
        ["query", "--group", "Team", "--group-role", "said-by", "--group-role", "about"]
    )
    spec = spec_from_args(parsed)
    assert (spec.group, spec.group_roles) == ("Team", ("said_by", "about"))
    assert spec_from_args(SimpleNamespace()) == QuerySpec()
