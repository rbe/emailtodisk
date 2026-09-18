"""People workshop verbs: keep, ignore, merge. No guessing."""

from __future__ import annotations

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.people_draft import ignore_below, is_unedited_stub
from email_to_disk.index.people_queue import (
    attach_to_address,
    card_evidence,
    ignore_name,
    keep_name,
    list_entries,
    mark_distinct,
    merge_names,
    queue_items,
    restore_name,
)
from email_to_disk.index.query import open_index
from email_to_disk.analysis.schema import Participant
from tests.test_index_query import event, unit


def test_keep_removes_a_stub_from_the_queue_without_ignoring_it():
    document = {
        "people": [{"name": "Menu 1", "aliases": ["Menu 1"]}],
        "review": [],
        "ignore": [],
    }
    document, err = keep_name(document, "Menu 1")
    assert err == ""
    assert document["people"][0]["kept"] is True
    assert is_unedited_stub(document["people"][0]) is False
    assert queue_items(document, {"menu 1": 12}) == []
    assert "Menu 1" not in document["ignore"]


def test_keep_refuses_an_ambiguous_review_row():
    document = {
        "people": [],
        "review": [{"value": "Anna", "resolution": "ambiguous", "mentions": 4}],
        "ignore": [],
    }
    updated, err = keep_name(document, "Anna")
    assert "Ambiguous" in err
    assert updated["review"][0]["value"] == "Anna"


def test_ignore_moves_a_stub_and_a_review_row():
    document = {
        "people": [{"name": "family", "aliases": ["family"]}],
        "review": [{"value": "Anna", "resolution": "ambiguous"}],
        "ignore": [],
    }
    document, err = ignore_name(document, "family")
    assert err == ""
    document, err = ignore_name(document, "Anna")
    assert err == ""
    assert document["people"] == []
    assert document["review"] == []
    assert document["ignore"] == ["family", "Anna"]


def test_merge_joins_aliases_and_drops_the_source():
    document = {
        "people": [
            {"name": "Anna B", "aliases": ["Anna B"]},
            {"name": "A. Beispiel", "aliases": ["A. Beispiel"]},
        ],
        "review": [],
        "ignore": [],
    }
    document, err = merge_names(document, "A. Beispiel", "Anna B")
    assert err == ""
    names = {row["name"] for row in document["people"]}
    assert names == {"Anna B"}
    assert "A. Beispiel" in document["people"][0]["aliases"]
    assert document["people"][0]["kept"] is True


def test_merge_from_review_names_the_person():
    document = {
        "people": [{"name": "Anna B", "aliases": ["Anna B"]}],
        "review": [{"value": "Anna", "resolution": "ambiguous"}],
        "ignore": [],
    }
    document, err = merge_names(document, "Anna", "Anna B")
    assert err == ""
    assert document["review"] == []
    assert "Anna" in document["people"][0]["aliases"]


def test_kept_stubs_are_left_alone_by_ignore_below():
    document = {
        "people": [
            {"name": "Menu 1", "aliases": ["Menu 1"], "kept": True},
            {"name": "family", "aliases": ["family"]},
        ],
        "review": [],
        "ignore": [],
    }
    updated, moved = ignore_below(document, {"menu 1": 2, "family": 2}, threshold=5)
    names = {row["name"] for row in updated["people"]}
    assert moved == 1
    assert "Menu 1" in names
    assert "family" not in names


def test_card_evidence_quotes_and_addresses(tmp_path):
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("die Sachbearbeiterin",), quote="the quoted span"),
            event(actors=("die Sachbearbeiterin",), quote="the quoted span"),
        ],
    )
    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    try:
        evidence = card_evidence(conn, "die Sachbearbeiterin")
    finally:
        conn.close()
    assert evidence["units"] >= 1
    assert evidence["quotes"]
    assert evidence["quotes"][0]["quote"] == "the quoted span"
    assert any(row["address"] == "anna@example.test" for row in evidence["addresses"])
    assert all("@" in row["address"] for row in evidence["addresses"])


def test_attach_makes_a_review_spelling_one_person():
    document = {
        "people": [],
        "review": [{"value": "Anna", "resolution": "ambiguous", "mentions": 4}],
        "ignore": [],
    }
    document, err = attach_to_address(document, "Anna", "one@example.test")
    assert err == ""
    assert document["review"] == []
    person = document["people"][0]
    assert person["kept"] is True
    assert "Anna" in person["aliases"]
    assert "one@example.test" in person["aliases"]


def test_keep_takes_every_named_mailbox():
    document = {
        "people": [{"name": "Anna B", "aliases": ["Anna B"]}],
        "review": [],
        "ignore": [],
    }
    document, err = keep_name(
        document,
        "Anna B",
        address="anna@work.test",
        addresses=["anna@home.test"],
    )
    assert err == ""
    aliases = document["people"][0]["aliases"]
    assert "anna@work.test" in aliases
    assert "anna@home.test" in aliases


def test_attach_takes_every_named_mailbox():
    document = {
        "people": [],
        "review": [{"value": "Anna", "resolution": "ambiguous"}],
        "ignore": [],
    }
    document, err = attach_to_address(
        document,
        "Anna",
        "one@example.test",
        addresses=["two@example.test"],
    )
    assert err == ""
    aliases = document["people"][0]["aliases"]
    assert "one@example.test" in aliases
    assert "two@example.test" in aliases
    assert "Anna" in aliases


def test_attach_refuses_mailboxes_that_already_name_two_people():
    document = {
        "people": [
            {"name": "One", "aliases": ["One", "one@example.test"]},
            {"name": "Two", "aliases": ["Two", "two@example.test"]},
        ],
        "review": [{"value": "Anna", "resolution": "ambiguous"}],
        "ignore": [],
    }
    _, err = attach_to_address(
        document,
        "Anna",
        "one@example.test",
        addresses=["two@example.test"],
    )
    assert "different people" in err


def test_distinct_leaves_review_and_is_not_a_person():
    document = {
        "people": [],
        "review": [{"value": "Anna", "resolution": "ambiguous"}],
        "ignore": [],
    }
    document, err = mark_distinct(document, "Anna")
    assert err == ""
    assert document["review"] == []
    assert document["people"] == []
    assert document["distinct"] == ["Anna"]
    assert queue_items(document, {"anna": 4}) == []


def test_restore_puts_an_ignored_name_back_on_the_queue():
    document = {
        "people": [],
        "review": [],
        "ignore": ["Menu 1"],
    }
    document, err = restore_name(document, "Menu 1")
    assert err == ""
    assert document["ignore"] == []
    assert document["people"][0]["name"] == "Menu 1"
    assert queue_items(document, {"menu 1": 2})[0]["name"] == "Menu 1"


def test_list_entries_covers_every_bucket():
    document = {
        "people": [
            {"name": "Kept", "aliases": ["Kept", "kept@example.test"], "kept": True},
            {"name": "Stub", "aliases": ["Stub"]},
        ],
        "review": [{"value": "Anna", "mentions": 3}],
        "ignore": ["family"],
        "distinct": ["Alex"],
    }
    rows = list_entries(document, {"kept": 9, "stub": 2, "anna": 3, "family": 1, "alex": 4})
    by_status = {row["status"]: row["name"] for row in rows}
    assert by_status["kept"] == "Kept"
    assert by_status["stub"] == "Stub"
    assert by_status["review"] == "Anna"
    assert by_status["ignore"] == "family"
    assert by_status["distinct"] == "Alex"
    kept = next(row for row in rows if row["status"] == "kept")
    assert kept["address"] == "kept@example.test"


def test_card_evidence_skips_addresses_without_at(tmp_path):
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [
            Participant("die Sachbearbeiterin", "Kanzlei Berlin", "sender"),
            Participant("Anna Beispiel", "anna@example.test", "to"),
        ],
        [event(actors=("die Sachbearbeiterin",), quote="the quoted span")],
    )
    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    try:
        evidence = card_evidence(conn, "die Sachbearbeiterin")
    finally:
        conn.close()
    addresses = {row["address"] for row in evidence["addresses"]}
    assert "anna@example.test" in addresses
    assert "Kanzlei Berlin" not in addresses


def test_card_evidence_lists_mailboxes_that_share_a_spelling(tmp_path):
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "one@example.test", "sender")],
        [event(actors=("Anna",))],
    )
    unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        [Participant("Anna", "two@example.test", "sender")],
        [event(actors=("Anna",))],
    )
    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    try:
        evidence = card_evidence(conn, "Anna")
    finally:
        conn.close()
    addresses = {row["address"] for row in evidence["identities"]}
    assert addresses == {"one@example.test", "two@example.test"}


def test_card_evidence_groups_mailboxes_from_the_same_message(tmp_path):
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [
            Participant("Anna Beispiel", "anna@work.test", "sender"),
            Participant("Anna Beispiel", "anna@home.test", "to"),
            Participant("Other", "other@example.test", "to"),
        ],
        [event(actors=("die Sachbearbeiterin",), quote="the quoted span")],
    )
    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    try:
        evidence = card_evidence(conn, "die Sachbearbeiterin")
    finally:
        conn.close()
    assert evidence["clusters"]
    cluster = evidence["clusters"][0]
    addresses = {row["address"] for row in cluster["addresses"]}
    assert {"anna@work.test", "anna@home.test", "other@example.test"} <= addresses
    assert len(cluster["addresses"]) >= 2
