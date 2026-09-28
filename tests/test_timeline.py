"""The timeline spine is event-dated, windowed, and reads notes and edges."""

from __future__ import annotations

import json
import sqlite3

import pytest

from email_to_disk.archive.annotations import add, annotations_path, find_unit_dir
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.query import open_index
from email_to_disk.index.timeline import timeline_window
from email_to_disk.serve.http import ServeRequest, dispatch
from tests.test_index_query import BODY, event, unit


def _spine(root):
    unit(
        root,
        "2024-01-15_0930_a_1001",
        events=[event(date="2024-01-20", description="January letter", quote="january quote")],
        subject="January",
        date="2024-01-15T09:30:00",
    )
    later = unit(
        root,
        "2024-06-02_0930_b_1002",
        events=[
            event(date="2024-06-02", description="June decision", quote="june quote"),
            event(date="2024-08-01", description="August deadline", quote="august quote"),
        ],
        subject="June",
        date="2024-06-02T09:30:00",
    )
    add(
        later,
        source_file=BODY,
        quote="june quote",
        note="Settled by phone.",
        on="2024-06-03",
        medium="phone",
    )
    build_index(ArchiveStorage(root))
    conn = open_index(root)
    conn.row_factory = sqlite3.Row
    ids = {
        row["description"]: int(row["id"])
        for row in conn.execute("SELECT id, description FROM events")
    }
    conn.execute(
        """
        INSERT INTO relations (from_event, to_event, type, derivation, detail)
        VALUES (?, ?, 'response', 'reply-edge', '')
        """,
        (ids["June decision"], ids["August deadline"]),
    )
    conn.commit()
    conn.close()
    return root


def test_latest_month_opens_and_the_rest_are_counts(tmp_path):
    body = timeline_window(_spine(tmp_path))
    opened = [month for month in body["months"] if month["open"]]
    closed = [month for month in body["months"] if not month["open"]]
    assert [month["key"] for month in opened] == ["2024-08"]
    assert opened[0]["records"][0]["description"] == "August deadline"
    assert closed
    assert all(month["records"] == [] for month in closed)
    assert body["focus"] is None


def test_centering_a_record_puts_earlier_and_later_ones_beside_it(tmp_path):
    body = timeline_window(
        _spine(tmp_path), path="2024-06-02_0930_b_1002", ordinal=0, before=8, after=8
    )
    shown = [
        record["description"]
        for month in body["months"]
        for record in month["records"]
    ]
    assert shown == ["January letter", "June decision", "August deadline"]
    center = next(
        record
        for month in body["months"]
        for record in month["records"]
        if record["center"]
    )
    assert center["description"] == "June decision"
    assert center["notes"][0]["note"] == "Settled by phone."
    assert center["notes"][0]["medium"] == "phone"
    assert center["edges"][0]["direction"] == "out"
    assert center["edges"][0]["derivation"] == "reply-edge"
    assert center["edges"][0]["description"] == "August deadline"
    january = next(month for month in body["months"] if month["key"] == "2024-01")
    assert january["open"] is True


def test_a_collapsed_month_opens_on_its_own(tmp_path):
    body = timeline_window(_spine(tmp_path), month="2024-01")
    january = next(month for month in body["months"] if month["key"] == "2024-01")
    august = next(month for month in body["months"] if month["key"] == "2024-08")
    assert january["open"] is True
    assert january["records"][0]["description"] == "January letter"
    assert august["open"] is False
    assert august["count"] == 1


def test_workshop_timeline_returns_the_same_window(tmp_path):
    root = _spine(tmp_path)
    response = dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/timeline",
            json.dumps(
                {"path": "2024-06-02_0930_b_1002", "ordinal": 0}
            ).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
    )
    assert response.status == 200, response.body
    body = json.loads(response.body)
    assert body["focus"]["ordinal"] == 0
    assert any(month["open"] for month in body["months"])


def test_workshop_note_attaches_to_the_records_quote(tmp_path):
    root = _spine(tmp_path)
    response = dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/annotate",
            json.dumps(
                {
                    "path": "2024-01-15_0930_a_1001",
                    "source_file": BODY,
                    "quote": "january quote",
                    "note": "Agreed on the phone.",
                    "on": "2024-01-21",
                    "medium": "phone",
                }
            ).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
    )
    assert response.status == 200, response.body
    body = timeline_window(root, path="2024-01-15_0930_a_1001", ordinal=0)
    center = next(
        record
        for month in body["months"]
        for record in month["records"]
        if record["center"]
    )
    assert center["notes"][0]["note"] == "Agreed on the phone."
    assert center["quote"] == "january quote"


def test_workshop_note_refuses_an_empty_note(tmp_path):
    root = _spine(tmp_path)
    response = dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/annotate",
            json.dumps(
                {
                    "path": "2024-01-15_0930_a_1001",
                    "source_file": BODY,
                    "quote": "january quote",
                    "note": "  ",
                }
            ).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
    )
    assert response.status == 400


JANUARY = "2024-01-15_0930_a_1001"


def _annotate(root, payload):
    return dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/annotate",
            json.dumps(payload).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
    )


def _center(root, path):
    body = timeline_window(root, path=path, ordinal=0)
    return next(
        record for month in body["months"] for record in month["records"] if record["center"]
    )


def _annotation_files(root):
    return sorted(str(p) for p in root.rglob("annotations.json"))


def test_workshop_note_round_trips_what_the_timeline_hands_the_form(tmp_path):
    """The form posts back the path, file and quote the timeline gave it. A
    note keys on all three, so a payload that dropped ``source_file`` would
    store the note and never show it on the card it was written from."""
    root = _spine(tmp_path)
    center = _center(root, JANUARY)
    response = _annotate(
        root,
        {
            "path": center["path"],
            "source_file": center["source_file"],
            "quote": center["quote"],
            "note": "Confirmed by phone.",
        },
    )
    assert response.status == 200, response.body
    assert [n["note"] for n in _center(root, JANUARY)["notes"]] == ["Confirmed by phone."]


@pytest.mark.parametrize("quote", ["", "   "])
def test_workshop_note_refuses_an_empty_quote_and_writes_nothing(tmp_path, quote):
    """A record that cites nothing cannot take a note. The form hides itself
    for one; this is the refusal behind it, and it must happen before a file
    exists to be written."""
    root = _spine(tmp_path)
    before = _annotation_files(root)
    response = _annotate(
        root,
        {"path": JANUARY, "source_file": BODY, "quote": quote, "note": "Agreed on the phone."},
    )
    assert response.status == 400
    assert b"quote" in response.body
    assert _annotation_files(root) == before


def test_workshop_note_splits_with_on_commas_and_semicolons(tmp_path):
    """The form sends "With" as one string. The handler splits it; a blank
    between separators is not a person."""
    root = _spine(tmp_path)
    response = _annotate(
        root,
        {
            "path": JANUARY,
            "source_file": BODY,
            "quote": "january quote",
            "note": "Call with both.",
            "with": "Anna; Ben, , ",
        },
    )
    assert response.status == 200, response.body
    assert _center(root, JANUARY)["notes"][0]["participants"] == ["Anna", "Ben"]


@pytest.mark.parametrize(
    ("token", "status"),
    [
        ("", 400),
        ("no-such-unit", 404),
        ("2024-01/../../outside", 404),
    ],
)
def test_workshop_note_status_for_a_path_that_names_no_unit(tmp_path, token, status):
    """The handler tells 404 from 400 by the wording of the lookup's message,
    so rewording ``find_unit_dir`` would quietly turn a missing unit into a
    bad request. The third case climbs out of the archive: the lookup only
    matches units it enumerated, so it is a miss, and nothing is written."""
    root = _spine(tmp_path)
    before = _annotation_files(root)
    response = _annotate(
        root,
        {"path": token, "source_file": BODY, "quote": "january quote", "note": "n"},
    )
    assert response.status == status, response.body
    assert _annotation_files(root) == before
    assert not (tmp_path.parent / "outside").exists()


def test_workshop_note_leaves_a_corrupt_annotations_file_untouched(tmp_path):
    """One click must not cost a hand-edited file. A corrupt annotations.json
    is refused with its reason, byte for byte as it was."""
    root = _spine(tmp_path)
    path = annotations_path(find_unit_dir(ArchiveStorage(root), JANUARY))
    corrupt = '{"annotations": [ {"quote": "january quote", "note": "typed by hand" }'
    path.write_text(corrupt, encoding="utf-8")
    response = _annotate(
        root,
        {"path": JANUARY, "source_file": BODY, "quote": "january quote", "note": "New."},
    )
    assert response.status == 400
    assert b"not JSON" in response.body
    assert path.read_text(encoding="utf-8") == corrupt
