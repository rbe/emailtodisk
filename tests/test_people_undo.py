"""Bug 127 (review RW9): every people write can be undone exactly.

The undo is a snapshot of the ``people.json`` entries the action touched,
taken before the write, never a best-guess inverse. Writing it back yields the
document byte for byte as it was, or refuses and changes nothing.
"""

from __future__ import annotations

import copy
import json

import pytest

from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.people_draft import ignore_below
from email_to_disk.index.people_edit import (
    detach_alias,
    mark_topic,
    save_person,
    set_status,
)
from email_to_disk.index.people_queue import (
    attach_to_address,
    ignore_name,
    keep_name,
    mark_distinct,
    merge_names,
    restore_name,
)
from email_to_disk.index.people_undo import apply_undo, undo_snapshot
from email_to_disk.serve.http import ServeRequest, dispatch


def _document() -> dict:
    """A file with every bucket filled, extra keys and an order that matters."""
    return {
        "version": 1,
        "people": [
            {"name": "Zora Stub", "aliases": ["Zora Stub"]},
            {
                "name": "Anna Berg",
                "aliases": ["Anna Berg", "anna@example.test", "A. Berg"],
                "notes": "met at the fair",
                "kept": True,
                "colour": "teal",
            },
            {"name": "Menu 1", "aliases": ["Menu 1"]},
            {
                "name": "Bernd Kahl",
                "kept": True,
                "aliases": ["Bernd Kahl"],
                "notes": "",
            },
        ],
        "review": [{"value": "Chris", "mentions": 4}, {"value": "Kim", "mentions": 2}],
        "ignore": ["Spam Sender"],
        "distinct": ["Alex"],
        "topics": [
            {"name": "Rathaus", "aliases": ["Rathaus"], "kind": "building", "notes": ""}
        ],
    }


def _bytes(document: dict) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False)


ACTIONS = {
    "ignore a stub": lambda d: ignore_name(d, "Menu 1"),
    "ignore a review row": lambda d: ignore_name(d, "Chris"),
    "keep with addresses": lambda d: keep_name(
        d, "Zora Stub", address="z@example.test"
    ),
    "merge a stub into a person": lambda d: merge_names(d, "Menu 1", "Anna Berg"),
    "merge a review row into a person": lambda d: merge_names(d, "Kim", "Bernd Kahl"),
    "attach a review row": lambda d: attach_to_address(d, "Chris", "anna@example.test"),
    "distinct": lambda d: mark_distinct(d, "Chris"),
    "restore from ignore": lambda d: restore_name(d, "Spam Sender"),
    "detach a name": lambda d: detach_alias(d, "Anna Berg", "A. Berg"),
    "detach an address": lambda d: detach_alias(d, "Anna Berg", "anna@example.test"),
    "save with a new display name": lambda d: save_person(
        d, "Anna Berg", aliases=["Anna Berg"], notes="", display="Anna B."
    ),
    "status ignore on a kept person": lambda d: set_status(d, "Anna Berg", "ignore"),
    "status stub on a kept person": lambda d: set_status(d, "Anna Berg", "stub"),
    "status review on a kept person": lambda d: set_status(d, "Anna Berg", "review"),
    "status kept from ignore": lambda d: set_status(d, "Spam Sender", "kept"),
    "status distinct": lambda d: set_status(d, "Kim", "distinct"),
    "status topic on a kept person": lambda d: set_status(d, "Anna Berg", "org"),
    "topic back to a stub": lambda d: set_status(d, "Rathaus", "stub"),
    "mark topic": lambda d: mark_topic(d, "Zora Stub", "place"),
    "ignore below": lambda d: (
        ignore_below(d, {"zora stub": 1, "menu 1": 1, "kim": 1}, threshold=3)[0],
        "",
    ),
}


@pytest.mark.parametrize("label", sorted(ACTIONS))
def test_every_people_action_is_undone_exactly(label):
    """id: ADR-0008"""
    before = _document()
    pristine = copy.deepcopy(before)
    after, err = ACTIONS[label](copy.deepcopy(before))
    assert err == "", err
    assert after != before, (
        "the action must change something for this test to mean anything"
    )

    snapshot = json.loads(json.dumps(undo_snapshot(before, after)))
    restored, err = apply_undo(after, snapshot)

    assert err == ""
    assert _bytes(restored) == _bytes(pristine)


def test_ignore_then_keep_again_brings_back_the_record_not_a_bare_stub():
    """The sequence the review named: a kept person set to ignore, then back.

    id: ADR-0008
    """
    before = _document()
    anna = copy.deepcopy(before["people"][1])
    ignored, err = set_status(copy.deepcopy(before), "Anna Berg", "ignore")
    assert err == ""
    assert all(row["name"] != "Anna Berg" for row in ignored["people"])

    restored, err = apply_undo(ignored, undo_snapshot(before, ignored))

    assert err == ""
    back = next(row for row in restored["people"] if row["name"] == "Anna Berg")
    assert back == anna
    assert list(back) == list(anna)
    assert restored["people"].index(back) == 1
    assert "Anna Berg" not in restored["ignore"]
    assert _bytes(restored) == _bytes(before)


def test_an_unrelated_edit_made_since_survives_the_undo():
    """id: ADR-0008"""
    before = _document()
    ignored, _ = ignore_name(copy.deepcopy(before), "Menu 1")
    snapshot = undo_snapshot(before, ignored)
    elsewhere, _ = save_person(
        ignored, "Bernd Kahl", aliases=["Bernd Kahl"], notes="edited in a terminal"
    )

    restored, err = apply_undo(elsewhere, snapshot)

    assert err == ""
    assert any(row["name"] == "Menu 1" for row in restored["people"])
    assert "Menu 1" not in restored["ignore"]
    bernd = next(row for row in restored["people"] if row["name"] == "Bernd Kahl")
    assert bernd["notes"] == "edited in a terminal"


def test_an_undo_whose_entries_changed_since_is_refused_and_changes_nothing():
    """id: ADR-0008"""
    before = _document()
    merged, _ = merge_names(copy.deepcopy(before), "Menu 1", "Anna Berg")
    snapshot = undo_snapshot(before, merged)
    edited, _ = save_person(
        merged, "Anna Berg", aliases=["Anna Berg", "Menu 1"], notes="changed since"
    )
    frozen = copy.deepcopy(edited)

    result, err = apply_undo(edited, snapshot)

    assert err
    assert result == frozen


@pytest.mark.parametrize(
    "snapshot",
    [
        None,
        [],
        "x",
        {},
        {"keys": []},
        {"keys": {"people": {"kind": "list", "removed": "x"}}},
    ],
)
def test_a_malformed_undo_is_refused(snapshot):
    """id: ADR-0008"""
    document = _document()
    result, err = apply_undo(document, snapshot)
    assert err
    assert result == _document()


def test_a_key_the_action_created_is_gone_again_after_the_undo():
    """id: ADR-0008"""
    before = {"people": [{"name": "Kim", "aliases": ["Kim"]}]}
    ignored, _ = ignore_name(copy.deepcopy(before), "Kim")
    assert "ignore" in ignored and "review" in ignored

    restored, err = apply_undo(ignored, undo_snapshot(before, ignored))

    assert err == ""
    assert restored == before
    assert list(restored) == ["people"]


# --- through the server ---------------------------------------------------


def _req(method: str, path: str, body: dict | None = None) -> ServeRequest:
    raw = b"" if body is None else json.dumps(body).encode("utf-8")
    return ServeRequest(
        method, path, raw, {"Host": "127.0.0.1:8765"}, "127.0.0.1", 8765
    )


def _write(root, document: dict) -> str:
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    (root / MANUAL_PEOPLE_FILENAME).write_text(text, encoding="utf-8")
    return text


@pytest.mark.parametrize(
    "path, payload",
    [
        ("/api/people/ignore", {"name": "Anna Berg"}),
        ("/api/people/merge", {"source": "Menu 1", "target": "Anna Berg"}),
        ("/api/people/detach", {"name": "Anna Berg", "alias": "anna@example.test"}),
        ("/api/people/status", {"name": "Anna Berg", "status": "ignore"}),
        ("/api/people/status", {"name": "Zora Stub", "status": "role"}),
        ("/api/people/distinct", {"name": "Chris"}),
        (
            "/api/people/save",
            {"name": "Anna Berg", "aliases": ["Anna Berg"], "display": "Anna B."},
        ),
    ],
)
def test_the_server_answers_each_write_with_its_undo_and_takes_it_back(
    tmp_path, path, payload
):
    """id: ADR-0008"""
    original = _write(tmp_path, _document())

    done = dispatch(tmp_path, _req("POST", path, payload))
    assert done.status == 200, done.body
    body = json.loads(done.body)
    assert "undo" in body
    assert (tmp_path / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8") != original

    undone = dispatch(
        tmp_path, _req("POST", "/api/people/restore", {"undo": body["undo"]})
    )

    assert undone.status == 200, undone.body
    assert (tmp_path / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8") == original
    assert "state" in json.loads(undone.body)


def test_the_server_refuses_a_stale_undo_and_leaves_the_file(tmp_path):
    """id: ADR-0008"""
    _write(tmp_path, _document())
    done = json.loads(
        dispatch(tmp_path, _req("POST", "/api/people/ignore", {"name": "Menu 1"})).body
    )
    dispatch(tmp_path, _req("POST", "/api/people/restore", {"name": "Menu 1"}))
    dispatch(tmp_path, _req("POST", "/api/people/keep", {"name": "Menu 1"}))
    current = (tmp_path / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8")

    stale = dispatch(
        tmp_path, _req("POST", "/api/people/restore", {"undo": done["undo"]})
    )

    assert stale.status == 409
    assert "nothing" in json.loads(stale.body)["error"].lower()
    assert (tmp_path / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8") == current


def test_restore_by_name_still_works(tmp_path):
    """id: ADR-0008"""
    _write(tmp_path, _document())
    done = dispatch(
        tmp_path, _req("POST", "/api/people/restore", {"name": "Spam Sender"})
    )
    assert done.status == 200, done.body
    saved = json.loads((tmp_path / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    assert "Spam Sender" not in saved["ignore"]


def test_a_refused_write_carries_no_undo(tmp_path):
    """id: ADR-0008"""
    _write(tmp_path, _document())
    refused = dispatch(tmp_path, _req("POST", "/api/people/ignore", {"name": "Nobody"}))
    assert refused.status == 400
    assert "undo" not in json.loads(refused.body)
