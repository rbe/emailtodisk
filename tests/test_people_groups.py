"""Groups of people: the changes of the key ``groups`` of ``people.json``."""

from __future__ import annotations

from email_to_disk.index.people_draft import build_draft
from email_to_disk.index.people_groups import (
    NAME_TAKEN,
    NO_GROUP,
    NO_NAME,
    NO_PERSON,
    STUB_PERSON,
    create_group,
    delete_group,
    eligible_people,
    follow_people,
    group_entries,
    rename_group,
    set_member,
)
from email_to_disk.index.people_queue import ignore_name, merge_names, save_person
from email_to_disk.index.unresolved_people import UnresolvedPeople


def _document() -> dict:
    return {
        "people": [
            {"name": "Anna Beispiel", "aliases": ["Anna Beispiel"], "kept": True},
            {"name": "Bob Muster", "aliases": ["Bob Muster", "bob@example.test"]},
            {"name": "Clara", "aliases": ["Clara"]},
        ],
        "groups": [{"name": "Side A", "members": ["Anna Beispiel"]}],
    }


def test_a_new_group_goes_to_the_end_with_no_member():
    """id: ADR-0016"""
    document, message = create_group(_document(), " Side B ")

    assert message == ""
    assert group_entries(document) == [
        {"name": "Side A", "members": ["Anna Beispiel"]},
        {"name": "Side B", "members": []},
    ]


def test_a_group_with_an_empty_name_is_refused():
    """id: ADR-0016"""
    before = _document()

    assert create_group(before, "   ") == (before, NO_NAME)


def test_a_second_group_of_the_same_name_is_refused():
    """id: ADR-0016"""
    before = _document()

    assert create_group(before, "side a") == (before, NAME_TAKEN)


def test_a_renamed_group_keeps_its_place_and_its_members():
    """id: ADR-0016"""
    document, _ = create_group(_document(), "Side B")

    document, message = rename_group(document, "Side A", "Family")

    assert message == ""
    assert [group["name"] for group in group_entries(document)] == ["Family", "Side B"]
    assert group_entries(document)[0]["members"] == ["Anna Beispiel"]


def test_a_rename_to_the_name_of_another_group_is_refused():
    """id: ADR-0016"""
    before, _ = create_group(_document(), "Side B")

    assert rename_group(before, "Side A", "side b") == (before, NAME_TAKEN)
    assert rename_group(before, "Side A", "") == (before, NO_NAME)
    assert rename_group(before, "Nobody", "Side C") == (before, NO_GROUP)


def test_a_group_can_change_the_spelling_of_its_own_name():
    """id: ADR-0016"""
    document, message = rename_group(_document(), "Side A", "SIDE A")

    assert message == ""
    assert group_entries(document)[0]["name"] == "SIDE A"


def test_a_deleted_group_leaves_the_people():
    """id: ADR-0016"""
    before = _document()

    document, message = delete_group(before, "side a")

    assert message == ""
    assert group_entries(document) == []
    assert document["people"] == before["people"]
    assert delete_group(before, "Nobody") == (before, NO_GROUP)


def test_a_person_can_be_in_several_groups():
    """id: ADR-0016"""
    document, _ = create_group(_document(), "Family")

    document, message = set_member(document, "Family", "anna beispiel", True)

    assert message == ""
    assert [group["members"] for group in group_entries(document)] == [
        ["Anna Beispiel"],
        ["Anna Beispiel"],
    ]


def test_a_person_is_a_member_of_one_group_only_once():
    """id: ADR-0016"""
    document, _ = set_member(_document(), "Side A", "Anna Beispiel", True)

    assert group_entries(document)[0]["members"] == ["Anna Beispiel"]


def test_a_person_leaves_a_group():
    """id: ADR-0016"""
    document, message = set_member(_document(), "Side A", "Anna Beispiel", False)

    assert message == ""
    assert group_entries(document)[0]["members"] == []


def test_only_a_person_of_people_json_that_is_no_unedited_stub_joins_a_group():
    """id: ADR-0016"""
    before = _document()

    assert eligible_people(before) == ["Anna Beispiel", "Bob Muster"]
    assert set_member(before, "Side A", "Dora", True) == (before, NO_PERSON)
    assert set_member(before, "Side A", "Clara", True) == (before, STUB_PERSON)
    assert set_member(before, "Nobody", "Bob Muster", True) == (before, NO_GROUP)


def test_a_group_that_is_not_an_object_or_has_no_name_is_not_read():
    """id: ADR-0016"""
    document = {"groups": ["Side A", {"members": ["Anna"]}, {"name": "B"}]}

    assert group_entries(document) == [{"name": "B", "members": []}]
    assert group_entries({"groups": "Side A"}) == []


def test_a_renamed_person_is_renamed_in_each_group():
    """id: ADR-0016"""
    before = _document()
    after, message = save_person(
        before, "Anna Beispiel", aliases=["Anna Beispiel"], display="Anna B."
    )
    assert message == ""

    followed = follow_people(before, after)

    assert group_entries(followed)[0]["members"] == ["Anna B."]


def test_a_merged_person_is_one_member_under_the_name_that_stays():
    """id: ADR-0016"""
    before, _ = set_member(_document(), "Side A", "Bob Muster", True)
    after, message = merge_names(before, "Anna Beispiel", "Bob Muster")
    assert message == ""

    followed = follow_people(before, after)

    assert group_entries(followed)[0]["members"] == ["Bob Muster"]


def test_a_person_removed_from_people_json_leaves_each_group():
    """id: ADR-0016"""
    before = _document()
    after, message = ignore_name(before, "Anna Beispiel")
    assert message == ""

    followed = follow_people(before, after)

    assert group_entries(followed)[0]["members"] == []


def test_a_member_that_names_no_person_stays_as_the_operator_wrote_it():
    """id: ADR-0016"""
    before = {**_document(), "groups": [{"name": "Side A", "members": ["Dora"]}]}
    after, _ = ignore_name(before, "Bob Muster")

    assert follow_people(before, after) is after


def test_a_write_that_touches_no_member_leaves_the_document_as_it_is():
    """id: ADR-0016"""
    before = _document()
    after, _ = ignore_name(before, "Clara")

    assert follow_people(before, after) is after
    assert follow_people({"people": []}, {"people": []}) == {"people": []}


def test_a_draft_of_people_json_keeps_the_groups():
    """id: ADR-0016"""
    existing = _document()

    document, _, _ = build_draft(
        UnresolvedPeople(), existing, replace=False, min_mentions=1
    )

    assert document["groups"] == existing["groups"]
    assert (
        "groups"
        not in build_draft(
            UnresolvedPeople(), {"people": []}, replace=False, min_mentions=1
        )[0]
    )


def test_an_entry_with_no_name_gives_no_member_its_name():
    """id: ADR-0016"""
    before = _document()
    after = {
        "people": [{"name": "", "aliases": ["Anna Beispiel"]}],
        "groups": before["groups"],
    }

    followed = follow_people(before, after)

    assert group_entries(followed)[0]["members"] == []
