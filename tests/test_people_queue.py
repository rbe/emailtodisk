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
    save_person,
    set_status,
    detach_alias,
)
from email_to_disk.index.query_command import open_index
from email_to_disk.analysis.schema import Participant
from tests.test_index_query import event, unit


def test_keep_removes_a_stub_from_the_queue_without_ignoring_it():
    """id: ADR-0008"""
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
    """id: ADR-0008"""
    document = {
        "people": [],
        "review": [{"value": "Anna", "resolution": "ambiguous", "mentions": 4}],
        "ignore": [],
    }
    updated, err = keep_name(document, "Anna")
    assert "Ambiguous" in err
    assert updated["review"][0]["value"] == "Anna"


def test_ignore_moves_a_stub_and_a_review_row():
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
    document = {
        "people": [
            {"name": "Kept", "aliases": ["Kept", "kept@example.test"], "kept": True},
            {"name": "Stub", "aliases": ["Stub"]},
        ],
        "review": [{"value": "Anna", "mentions": 3}],
        "ignore": ["family"],
        "distinct": ["Alex"],
        "topics": [
            {"name": "Kindergarten", "aliases": ["Kindergarten"], "kind": "place"}
        ],
    }
    rows = list_entries(
        document,
        {"kept": 9, "stub": 2, "anna": 3, "family": 1, "alex": 4, "kindergarten": 6},
    )
    by_status = {row["status"]: row["name"] for row in rows}
    assert by_status["kept"] == "Kept"
    assert by_status["stub"] == "Stub"
    assert by_status["review"] == "Anna"
    assert by_status["ignore"] == "family"
    assert by_status["distinct"] == "Alex"
    assert by_status["place"] == "Kindergarten"
    topic = next(row for row in rows if row["kind"] == "topic")
    assert topic["status"] == "place"
    kept = next(row for row in rows if row["status"] == "kept")
    assert kept["address"] == "kept@example.test"


def test_card_evidence_skips_addresses_without_at(tmp_path):
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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


def test_save_person_notes_round_trip():
    """id: ADR-0008"""
    document = {
        "people": [
            {
                "name": "Anna B",
                "aliases": ["Anna B"],
                "kept": True,
                "role": "hand-written",
            }
        ],
        "review": [],
        "ignore": [],
    }
    document, err = save_person(
        document, "Anna B", aliases=["Anna B"], notes="merged by mistake once"
    )
    assert err == ""
    person = document["people"][0]
    assert person["notes"] == "merged by mistake once"
    assert person["kept"] is True
    assert person["role"] == "hand-written"
    listed = next(row for row in list_entries(document, {}) if row["name"] == "Anna B")
    assert listed["notes"] == "merged by mistake once"
    document, err = save_person(document, "Anna B", aliases=["Anna B"], notes="")
    assert err == ""
    assert document["people"][0]["notes"] == ""


def test_merge_names_preserves_notes_on_the_target():
    """id: ADR-0008"""
    document = {
        "people": [
            {
                "name": "Anna B",
                "aliases": ["Anna B"],
                "notes": "keep this",
                "role": "target-only",
            },
            {
                "name": "A. Beispiel",
                "aliases": ["A. Beispiel"],
                "notes": "source",
                "via": "ocr",
            },
        ],
        "review": [],
        "ignore": [],
    }
    document, err = merge_names(document, "A. Beispiel", "Anna B")
    assert err == ""
    person = document["people"][0]
    assert person["name"] == "Anna B"
    assert person["notes"] == "keep this"
    assert person["role"] == "target-only"
    assert person["via"] == "ocr"
    assert "A. Beispiel" in person["aliases"]


def test_detach_alias_restores_a_name_as_a_stub():
    """id: ADR-0008"""
    document = {
        "people": [
            {
                "name": "Anna B",
                "aliases": ["Anna B", "A. Beispiel", "anna@example.test"],
                "kept": True,
            }
        ],
        "review": [],
        "ignore": [],
    }
    document, err = detach_alias(document, "Anna B", "A. Beispiel")
    assert err == ""
    person = next(row for row in document["people"] if row["name"] == "Anna B")
    assert "A. Beispiel" not in person["aliases"]
    assert "anna@example.test" in person["aliases"]
    stub = next(row for row in document["people"] if row["name"] == "A. Beispiel")
    assert stub.get("kept") is not True
    queued = {row["name"] for row in queue_items(document, {"a. beispiel": 3})}
    assert "A. Beispiel" in queued


def test_detach_alias_drops_an_address_without_inventing_a_person():
    """id: ADR-0008"""
    document = {
        "people": [
            {
                "name": "Anna B",
                "aliases": ["Anna B", "anna@example.test"],
                "kept": True,
            }
        ],
        "review": [],
        "ignore": [],
    }
    document, err = detach_alias(document, "Anna B", "anna@example.test")
    assert err == ""
    names = {row["name"] for row in document["people"]}
    assert names == {"Anna B"}
    assert "anna@example.test" not in document["people"][0]["aliases"]


def test_detach_alias_refuses_the_display_name():
    """id: ADR-0008"""
    document = {
        "people": [{"name": "Anna B", "aliases": ["Anna B"], "kept": True}],
        "review": [],
        "ignore": [],
    }
    document, err = detach_alias(document, "Anna B", "Anna B")
    assert err
    assert document["people"][0]["aliases"] == ["Anna B"]


def test_set_status_ignore_then_kept():
    """id: ADR-0008"""
    document = {
        "people": [{"name": "Menu 1", "aliases": ["Menu 1"], "kept": True}],
        "review": [],
        "ignore": [],
    }
    document, err = set_status(document, "Menu 1", "ignore")
    assert err == ""
    assert document["people"] == []
    assert document["ignore"] == ["Menu 1"]
    document, err = set_status(document, "Menu 1", "kept")
    assert err == ""
    assert document["ignore"] == []
    assert document["people"][0]["name"] == "Menu 1"
    assert document["people"][0]["kept"] is True
    assert queue_items(document, {"menu 1": 2}) == []


def test_set_status_kept_then_ignore():
    """id: ADR-0008"""
    document = {
        "people": [{"name": "Menu 1", "aliases": ["Menu 1"]}],
        "review": [],
        "ignore": [],
    }
    document, err = set_status(document, "Menu 1", "kept")
    assert err == ""
    assert document["people"][0]["kept"] is True
    document, err = set_status(document, "Menu 1", "ignore")
    assert err == ""
    assert document["people"] == []
    assert document["ignore"] == ["Menu 1"]


def test_set_status_review_from_a_stub_removes_it_from_people():
    """id: ADR-0008"""
    document = {
        "people": [{"name": "OCR junk", "aliases": ["OCR junk"]}],
        "review": [],
        "ignore": [],
        "distinct": [],
    }
    document, err = set_status(document, "OCR junk", "review")
    assert err == ""
    assert document["people"] == []
    assert document["review"][0]["value"] == "OCR junk"
    assert queue_items(document, {"ocr junk": 4})[0]["kind"] == "review"


def test_set_status_ignore_then_review():
    """id: ADR-0008"""
    document = {
        "people": [],
        "review": [],
        "ignore": ["maybe-a-person"],
        "distinct": [],
    }
    document, err = set_status(document, "maybe-a-person", "review")
    assert err == ""
    assert document["ignore"] == []
    assert document["people"] == []
    assert document["review"][0]["value"] == "maybe-a-person"


def test_set_status_review_to_stub_puts_the_spelling_in_people():
    """id: ADR-0008"""
    document = {
        "people": [{"name": "Anna B", "aliases": ["Anna B"], "kept": True}],
        "review": [{"value": "Anna", "mentions": 4}],
        "ignore": [],
        "distinct": [],
    }
    document, err = set_status(document, "Anna", "stub")
    assert err == ""
    assert document["review"] == []
    stub = next(row for row in document["people"] if row["name"] == "Anna")
    assert stub.get("kept") is not True
    assert is_unedited_stub(stub)
    kept = next(row for row in document["people"] if row["name"] == "Anna B")
    assert kept["kept"] is True


def test_set_status_stub_clears_kept_and_keeps_aliases():
    """id: ADR-0008"""
    document = {
        "people": [
            {
                "name": "Anna B",
                "aliases": ["Anna B", "anna@example.test"],
                "kept": True,
                "notes": "still here",
            }
        ],
        "review": [],
        "ignore": [],
    }
    document, err = set_status(document, "Anna B", "stub")
    assert err == ""
    person = document["people"][0]
    assert person["kept"] is False
    assert person["aliases"] == ["Anna B", "anna@example.test"]
    assert person["notes"] == "still here"
    assert is_unedited_stub(person) is False


def test_save_person_rename_via_display_keeps_the_old_name_as_alias():
    """id: ADR-0008"""
    document = {
        "people": [
            {"name": "Anna", "aliases": ["Anna", "anna@example.test"], "kept": True}
        ],
        "review": [],
        "ignore": [],
    }
    document, err = save_person(
        document,
        "Anna",
        aliases=["Anna", "anna@example.test"],
        display="Anna Beispiel",
    )
    assert err == ""
    person = document["people"][0]
    assert person["name"] == "Anna Beispiel"
    assert "Anna" in person["aliases"]
    assert "Anna Beispiel" in person["aliases"]
    assert "anna@example.test" in person["aliases"]
    assert person["kept"] is True


def test_save_person_refuses_a_colliding_display_name():
    """id: ADR-0008"""
    document = {
        "people": [
            {"name": "Anna B", "aliases": ["Anna B"]},
            {"name": "Alex", "aliases": ["Alex"]},
        ],
        "review": [],
        "ignore": [],
    }
    updated, err = save_person(document, "Alex", aliases=["Alex"], display="Anna B")
    assert "another person" in err
    assert [row["name"] for row in updated["people"]] == ["Anna B", "Alex"]
