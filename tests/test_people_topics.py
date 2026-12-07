"""A spelling that names a place, role or building is not a person stub."""

from __future__ import annotations

import json

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.people_draft import build_draft
from email_to_disk.index.people_edit import (
    mark_topic,
    save_person,
    set_status,
    topic_kind,
)
from email_to_disk.index.people_queue import list_entries, queue_items
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec
from tests.test_index_query import ANNA, event, unit
from tests.test_people_draft import indexed


def test_mark_topic_lifts_a_stub_out_of_people():
    """id: ADR-0008"""
    document = {
        "people": [{"name": "Kindergarten", "aliases": ["Kindergarten"]}],
        "review": [],
        "ignore": [],
    }
    document, err = mark_topic(document, "Kindergarten", "place")
    assert err == ""
    assert document["people"] == []
    assert document["topics"][0]["name"] == "Kindergarten"
    assert document["topics"][0]["kind"] == "place"
    assert queue_items(document, {"kindergarten": 8}) == []
    rows = list_entries(document, {"kindergarten": 8})
    assert rows[0]["kind"] == "topic"
    assert rows[0]["status"] == "place"
    assert topic_kind(document, "Kindergarten") == "place"


def test_set_status_place_then_kept_restores_a_person():
    """id: ADR-0008"""
    document = {
        "people": [{"name": "Kindergarten", "aliases": ["Kindergarten"]}],
        "review": [],
        "ignore": [],
    }
    document, err = set_status(document, "Kindergarten", "place")
    assert err == ""
    document, err = set_status(document, "Kindergarten", "kept")
    assert err == ""
    assert document["topics"] == []
    assert document["people"][0]["name"] == "Kindergarten"
    assert document["people"][0]["kept"] is True


def test_set_status_place_then_stub_returns_a_queue_row():
    """id: ADR-0008"""
    document = {
        "people": [{"name": "Kindergarten", "aliases": ["Kindergarten"]}],
        "review": [],
        "ignore": [],
    }
    document, err = set_status(document, "Kindergarten", "place")
    assert err == ""
    document, err = set_status(document, "Kindergarten", "stub")
    assert err == ""
    assert document["topics"] == []
    assert document["people"][0]["name"] == "Kindergarten"
    assert document["people"][0].get("kept") is not True


def test_save_person_edits_a_topic_in_place():
    """id: ADR-0008"""
    document = {
        "people": [],
        "topics": [
            {
                "name": "Kindergarten",
                "aliases": ["Kindergarten"],
                "kind": "place",
                "notes": "",
            }
        ],
    }
    document, err = save_person(
        document,
        "Kindergarten",
        aliases=["Kindergarten", "Kita"],
        notes="the building on Bergstrasse",
    )
    assert err == ""
    assert document["people"] == []
    topic = document["topics"][0]
    assert "Kita" in topic["aliases"]
    assert topic["notes"] == "the building on Bergstrasse"
    assert topic["kind"] == "place"


def test_a_draft_does_not_reoffer_a_topic(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(actors=("Kindergarten",)), event(actors=("Kindergarten",))],
    )
    listing = indexed(tmp_path)
    existing = {
        "people": [],
        "review": [],
        "ignore": [],
        "topics": [
            {"name": "Kindergarten", "aliases": ["Kindergarten"], "kind": "place"}
        ],
    }
    document, added, _review = build_draft(
        listing, existing, replace=False, min_mentions=2
    )
    assert added == 0
    assert document["people"] == []
    assert document["topics"][0]["name"] == "Kindergarten"


def test_query_person_on_a_place_lists_people_on_those_units(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(actors=("Kindergarten",), description="Anna went to Kindergarten")],
    )
    (tmp_path / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [],
                "topics": [
                    {
                        "name": "Kindergarten",
                        "aliases": ["Kindergarten"],
                        "kind": "place",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    assert conn is not None
    try:
        result = search(conn, QuerySpec(person=("Kindergarten",)))
    finally:
        conn.close()
    assert result.matched_units == 1
    joined = " ".join(result.notes)
    assert "place" in joined
    assert "not a person" in joined
    assert "merge it" not in joined
    people = result.units[0].participants
    assert any(row.address == "anna@example.test" for row in people)
