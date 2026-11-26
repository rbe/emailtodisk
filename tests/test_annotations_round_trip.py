"""Every write to ``annotations.json`` keeps what it does not understand (bug 123, RC16).

``add`` and ``set_outcome`` used to rewrite the file from the notes they
parsed, so a field added by hand, a mistyped key, a note missing its quote and
a top-level comment all vanished on the next write from the CLI or the
workshop. A write now changes only what it means to change: the note it adds,
or the outcome (and ``outcome_at``) of the note it sets. Wave 114's rule stays:
a file holding an outcome outside the vocabulary is not written at all.
"""

from __future__ import annotations

import json

import pytest

from email_to_disk.archive.annotations import (
    Annotation,
    AnnotationError,
    add,
    annotations_path,
    load,
    save,
    set_outcome,
)

BODY = "message_body.txt"
QUOTE = "the quoted span"


def _unit(tmp_path):
    d = tmp_path / "2024-01-15_0930_a_1001"
    d.mkdir()
    return d


def _write(d, document: dict) -> None:
    annotations_path(d).write_text(
        json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _read(d) -> dict:
    return json.loads(annotations_path(d).read_text(encoding="utf-8"))


def _hand_edited(d) -> None:
    _write(
        d,
        {
            "comment": "Notes from the March calls, typed by hand.",
            "schema_version": 2,
            "annotations": [
                {
                    "source_file": BODY,
                    "quote": QUOTE,
                    "note": "Called them.",
                    "on": "2024-03-05",
                    "medium": "phone",
                    "participants": ["Anna"],
                    "created_at": "2024-03-05T10:00:00",
                    "tag": "x",
                    "medum": "letter",
                    "nested": {"by": "hand", "n": [1, 2]},
                },
            ],
        },
    )


def test_add_keeps_a_hand_added_field_a_mistyped_key_and_a_top_level_comment(tmp_path):
    """id: ADR-0012"""
    d = _unit(tmp_path)
    _hand_edited(d)
    before = _read(d)["annotations"][0]

    add(d, source_file=BODY, quote=QUOTE, note="Wrote back.", on="2024-03-09")

    stored = _read(d)
    assert stored["comment"] == "Notes from the March calls, typed by hand."
    assert stored["annotations"][0] == before
    assert [n.note for n in load(d)] == ["Called them.", "Wrote back."]
    assert "tag" not in stored["annotations"][1]


def test_set_outcome_keeps_them_and_changes_only_the_outcome(tmp_path):
    """id: ADR-0012"""
    d = _unit(tmp_path)
    _hand_edited(d)
    before = _read(d)["annotations"][0]

    set_outcome(d, source_file=BODY, quote=QUOTE, outcome="refused")

    stored = _read(d)
    assert stored["comment"] == "Notes from the March calls, typed by hand."
    (written,) = stored["annotations"]
    assert written["outcome"] == "refused" and written["outcome_at"]
    assert {
        k: v for k, v in written.items() if k not in ("outcome", "outcome_at")
    } == before
    assert (written["tag"], written["medum"], written["nested"]) == (
        "x",
        "letter",
        {"by": "hand", "n": [1, 2]},
    )

    # And back to "not stated": the hand-added fields are still there.
    set_outcome(d, source_file=BODY, quote=QUOTE, outcome="")
    (again,) = _read(d)["annotations"]
    assert again["tag"] == "x" and again["outcome"] == ""


def test_an_entry_the_reader_cannot_use_is_kept_where_it_was(tmp_path, capsys):
    """A mistyped ``quote`` key makes the note unreadable; it is reported, and kept.

    id: ADR-0012
    """
    d = _unit(tmp_path)
    unreadable = {"source_file": BODY, "qoute": QUOTE, "note": "Typed in a hurry."}
    _write(
        d,
        {
            "schema_version": 2,
            "annotations": [
                unreadable,
                {"source_file": BODY, "quote": QUOTE, "note": "Called them."},
                "a stray string",
            ],
        },
    )

    assert [n.note for n in load(d)] == ["Called them."]
    warned = capsys.readouterr().out
    assert "2 entries" in warned and "kept in the file" in warned

    set_outcome(d, source_file=BODY, quote=QUOTE, outcome="responded")
    add(d, source_file=BODY, quote=QUOTE, note="Wrote back.")

    rows = _read(d)["annotations"]
    assert rows[0] == unreadable
    assert rows[1]["outcome"] == "responded"
    assert rows[2] == "a stray string"
    assert rows[3]["note"] == "Wrote back."


def test_a_note_nobody_changed_is_written_back_exactly_as_it_was_read(tmp_path):
    """Untouched notes keep even the fields the reader normalises: spacing,
    a participant list written as a string, a version-1 note with no outcome.

    id: ADR-0012
    """
    d = _unit(tmp_path)
    odd = {
        "source_file": BODY,
        "quote": f"  {QUOTE} ",
        "note": "Old.",
        "participants": "Anna",
        "on": "Anfang März",
    }
    _write(d, {"schema_version": 1, "annotations": [odd]})

    add(d, source_file=BODY, quote=QUOTE, note="New.", on="2024-03-05")

    stored = _read(d)
    assert stored["annotations"][0] == odd
    assert stored["schema_version"] == 2


def test_the_unknown_outcome_rule_still_refuses_every_write(tmp_path):
    """Wave 114: an outcome outside the vocabulary blocks a write; nothing is touched.

    id: ADR-0012
    """
    d = _unit(tmp_path)
    _write(
        d,
        {
            "comment": "kept",
            "annotations": [
                {
                    "source_file": BODY,
                    "quote": QUOTE,
                    "note": "Typed.",
                    "outcome": "done",
                    "tag": "x",
                }
            ],
        },
    )
    before = annotations_path(d).read_bytes()

    with pytest.raises(AnnotationError, match="nothing was written"):
        add(d, source_file=BODY, quote=QUOTE, note="New.")
    with pytest.raises(AnnotationError, match="nothing was written"):
        set_outcome(d, source_file=BODY, quote=QUOTE, outcome="refused")
    with pytest.raises(AnnotationError, match="nothing was written"):
        save(d, [])
    assert annotations_path(d).read_bytes() == before


def test_save_keeps_the_top_level_keys_and_the_unreadable_entries(tmp_path):
    """id: ADR-0012"""
    d = _unit(tmp_path)
    _write(d, {"comment": "kept", "annotations": [{"note": "no quote"}]})

    save(d, [Annotation(source_file=BODY, quote=QUOTE, note="Saved.")])

    stored = _read(d)
    assert stored["comment"] == "kept"
    assert [row.get("note") for row in stored["annotations"]] == ["Saved.", "no quote"]
