"""Disputes and the details of a group: the changes of `disputes.json` and of the key `groups`."""

from __future__ import annotations

from email_to_disk.index.disputes import (
    DESCRIPTION_LIMIT,
    DESCRIPTION_TOO_LONG,
    NAME_LIMIT,
    NAME_TAKEN,
    NAME_TOO_LONG,
    NO_DISPUTE,
    NO_NAME,
    create_dispute,
    delete_dispute,
    describe_dispute,
    dispute_entries,
    dispute_ids,
    load_disputes_document,
    rename_dispute,
    write_disputes_document,
)
from email_to_disk.index.people_groups import (
    NO_COLOUR,
    NO_DIRECTION,
    NO_GROUP,
    NO_PLACE,
    describe_group,
    group_details,
    group_entries,
    move_group,
    set_group_colour,
    set_group_dispute,
    sides_of,
)


def _disputes() -> dict:
    return {
        "disputes": [
            {"id": "d-1", "name": "Residence", "description": ""},
            {"id": "d-3", "name": "Contact", "description": "Weekends"},
        ]
    }


def _people() -> dict:
    return {
        "people": [],
        "groups": [
            {"name": "Side A", "members": [], "dispute": "d-1"},
            {"name": "Side B", "members": [], "dispute": "d-1", "colour": "red"},
            {"name": "Family", "members": []},
        ],
    }


def test_a_new_dispute_gets_the_next_id_and_goes_to_the_end():
    """id: ADR-0018"""
    document, message = create_dispute(_disputes(), " School ")

    assert message == ""
    assert dispute_entries(document)[-1] == {
        "id": "d-4",
        "name": "School",
        "description": "",
    }


def test_the_first_dispute_of_an_empty_file_is_d_1():
    """id: ADR-0018"""
    document, message = create_dispute({}, "Residence")

    assert message == ""
    assert document == {
        "disputes": [{"id": "d-1", "name": "Residence", "description": ""}]
    }


def test_a_dispute_with_an_empty_long_or_taken_name_is_refused():
    """id: ADR-0018"""
    for name, refused in [
        (" ", NO_NAME),
        ("residence", NAME_TAKEN),
        ("x" * (NAME_LIMIT + 1), NAME_TOO_LONG),
    ]:
        document, message = create_dispute(_disputes(), name)
        assert message == refused
        assert document == _disputes()


def test_a_renamed_dispute_keeps_its_id():
    """id: ADR-0018"""
    document, message = rename_dispute(_disputes(), "d-1", "Where the children live")

    assert message == ""
    assert dispute_entries(document)[0]["id"] == "d-1"
    assert dispute_entries(document)[0]["name"] == "Where the children live"


def test_a_dispute_can_change_the_spelling_of_its_own_name():
    """id: ADR-0018"""
    _, message = rename_dispute(_disputes(), "d-1", "RESIDENCE")

    assert message == ""


def test_a_rename_to_another_dispute_name_or_of_no_dispute_is_refused():
    """id: ADR-0018"""
    assert rename_dispute(_disputes(), "d-1", "contact")[1] == NAME_TAKEN
    assert rename_dispute(_disputes(), "d-9", "Other")[1] == NO_DISPUTE


def test_a_description_is_set_removed_and_bounded():
    """id: ADR-0018"""
    document, message = describe_dispute(_disputes(), "d-1", " Who decides ")
    assert message == ""
    assert dispute_entries(document)[0]["description"] == "Who decides"

    document, _ = describe_dispute(document, "d-1", "")
    assert dispute_entries(document)[0]["description"] == ""

    too_long = "x" * (DESCRIPTION_LIMIT + 1)
    assert describe_dispute(_disputes(), "d-1", too_long)[1] == DESCRIPTION_TOO_LONG
    assert describe_dispute(_disputes(), "d-9", "text")[1] == NO_DISPUTE


def test_a_dispute_that_a_group_names_is_not_deleted():
    """id: ADR-0018"""
    document, message = delete_dispute(_disputes(), "d-1", sides_of(_people(), "d-1"))

    assert document == _disputes()
    assert "Side A, Side B" in message


def test_a_dispute_that_no_group_names_is_deleted():
    """id: ADR-0018"""
    document, message = delete_dispute(_disputes(), "d-3", sides_of(_people(), "d-3"))

    assert message == ""
    assert dispute_ids(document) == {"d-1"}
    assert delete_dispute(_disputes(), "d-9", [])[1] == NO_DISPUTE


def test_an_entry_with_no_id_or_no_name_is_not_read():
    """id: ADR-0018"""
    document = {
        "disputes": [
            {"id": "d-1"},
            {"name": "No id"},
            "text",
            {"id": "d-2", "name": "Ok"},
        ]
    }

    assert dispute_entries(document) == [{"id": "d-2", "name": "Ok", "description": ""}]
    assert dispute_entries({"disputes": "text"}) == []


def test_the_file_is_missing_readable_or_not_json(tmp_path):
    """id: ADR-0018"""
    path = tmp_path / "disputes.json"
    assert load_disputes_document(path) == {}

    write_disputes_document(path, _disputes())
    assert load_disputes_document(path) == _disputes()

    path.write_text("{", encoding="utf-8")
    assert load_disputes_document(path) is None
    path.write_text("[]", encoding="utf-8")
    assert load_disputes_document(path) is None


def test_a_group_moves_one_place_up_or_down():
    """id: ADR-0016"""
    document, message = move_group(_people(), "Family", "up")
    assert message == ""
    assert [group["name"] for group in group_entries(document)] == [
        "Side A",
        "Family",
        "Side B",
    ]

    document, message = move_group(document, "side a", "down")
    assert message == ""
    assert [group["name"] for group in group_entries(document)] == [
        "Family",
        "Side A",
        "Side B",
    ]


def test_a_move_past_an_end_in_no_direction_or_of_no_group_is_refused():
    """id: ADR-0016"""
    assert move_group(_people(), "Side A", "up") == (_people(), NO_PLACE)
    assert move_group(_people(), "Family", "down") == (_people(), NO_PLACE)
    assert move_group(_people(), "Family", "left") == (_people(), NO_DIRECTION)
    assert move_group(_people(), "Nobody", "up") == (_people(), NO_GROUP)


def test_a_group_names_a_known_dispute_or_none():
    """id: ADR-0016"""
    known = {"d-1", "d-3"}
    document, message = set_group_dispute(_people(), "Family", "d-3", known)
    assert message == ""
    assert group_details(group_entries(document)[2])["dispute"] == "d-3"

    document, message = set_group_dispute(document, "Family", "", known)
    assert message == ""
    assert "dispute" not in group_entries(document)[2]

    assert set_group_dispute(_people(), "Family", "d-9", known)[1] == NO_DISPUTE
    assert set_group_dispute(_people(), "Nobody", "d-1", known)[1] == NO_GROUP


def test_a_group_gets_one_of_the_colours_or_none():
    """id: ADR-0016"""
    document, message = set_group_colour(_people(), "Family", "green")
    assert message == ""
    assert group_details(group_entries(document)[2])["colour"] == "green"

    document, _ = set_group_colour(document, "Family", "")
    assert "colour" not in group_entries(document)[2]

    assert set_group_colour(_people(), "Family", "#ff0000")[1] == NO_COLOUR


def test_a_group_gets_a_bounded_description():
    """id: ADR-0016"""
    document, message = describe_group(_people(), "Family", " Close family ")
    assert message == ""
    assert group_details(group_entries(document)[2])["description"] == "Close family"

    too_long = "x" * (DESCRIPTION_LIMIT + 1)
    assert describe_group(_people(), "Family", too_long)[1] == DESCRIPTION_TOO_LONG


def test_a_colour_that_is_not_in_the_set_reads_as_no_colour():
    """id: ADR-0016"""
    assert group_details({"name": "A", "colour": "teal"}) == {
        "dispute": "",
        "colour": "",
        "description": "",
    }
