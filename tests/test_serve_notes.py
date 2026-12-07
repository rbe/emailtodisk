"""Notes in `corpus serve`: the routes under `/api/notes` and the page Notes.

A note is the owner's text about a matter that ended outside the archive. The
page lists the notes and sets the outcome of each one. The write goes to
`annotations.json`, and the index is built again only when the owner asks.
"""

from __future__ import annotations

import json

from email_to_disk.analysis.schema import EventKind, Participant
from email_to_disk.archive import annotations
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.notes_view import archive_notes
from email_to_disk.index.query_command import open_index
from email_to_disk.serve import http
from email_to_disk.serve.http import dispatch
from tests.test_index_query import BODY, event, unit
from tests.test_serve import _req

ANNA = Participant("Anna Beispiel", "anna@example.test", "sender")
FIRST = "2024-01-15_0930_a_1001"
SECOND = "2024-02-01_1000_b_1002"


def _archive(root):
    """Two units. The first has a note without an outcome, the second a note that says fulfilled."""
    first = unit(
        root,
        FIRST,
        [ANNA],
        [
            event(
                kind=EventKind.REQUEST,
                date="2024-01-15",
                description="Anna asks for the key",
                quote="please send the key",
            )
        ],
    )
    second = unit(
        root,
        SECOND,
        [ANNA],
        [
            event(
                kind=EventKind.PAYMENT,
                date="2024-02-01",
                description="Anna asks for 40 euros",
                quote="please pay 40 euros",
            )
        ],
    )
    annotations.add(
        first,
        source_file=BODY,
        quote="please send the key",
        note="Handed over at the door",
        on="2024-01-20",
        medium="meeting",
        participants=["Anna Beispiel"],
    )
    annotations.add(
        second,
        source_file=BODY,
        quote="please pay 40 euros",
        note="Paid in cash",
        on="2024-02-03",
        medium="meeting",
        outcome="fulfilled",
    )
    build_index(ArchiveStorage(root))
    return root


def _get(root) -> dict:
    response = dispatch(root, _req("GET", "/api/notes"))
    assert response.status == 200
    return json.loads(response.body)


def _post(root, body):
    response = dispatch(root, _req("POST", "/api/notes/outcome", body))
    return response.status, json.loads(response.body)


def _key_note(**changes) -> dict:
    return {
        "path": FIRST,
        "source_file": BODY,
        "quote": "please send the key",
        "on": "2024-01-20",
        "note": "Handed over at the door",
        **changes,
    }


def _note_of(payload: dict, path: str) -> dict:
    return next(note for note in payload["notes"] if note["path"] == path)


def test_the_route_lists_each_note_with_its_record_and_the_counts(tmp_path):
    """id: ADR-0009"""
    payload = _get(_archive(tmp_path))

    assert payload["has_index"] is True
    assert payload["without_outcome"] == 1
    assert payload["with_outcome"] == 1
    assert payload["outcomes"] == ["responded", "fulfilled", "refused"]
    assert payload["index_older"] is False
    open_note = _note_of(payload, FIRST)
    assert open_note["outcome"] == ""
    assert open_note["note"] == "Handed over at the door"
    assert open_note["on"] == "2024-01-20"
    assert open_note["medium"] == "meeting"
    assert open_note["participants"] == ["Anna Beispiel"]
    assert open_note["cited"] is True
    assert open_note["records"] == [
        {
            "kind": "request",
            "date": "2024-01-15",
            "description": "Anna asks for the key",
        }
    ]
    assert _note_of(payload, SECOND)["outcome"] == "fulfilled"


def test_a_note_keeps_its_place_when_its_outcome_changes(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    assert [note["path"] for note in _get(root)["notes"]] == [FIRST, SECOND]

    _post(
        root,
        {
            "path": SECOND,
            "source_file": BODY,
            "quote": "please pay 40 euros",
            "on": "2024-02-03",
            "note": "Paid in cash",
            "outcome": "",
        },
    )
    _, payload = _post(root, _key_note(outcome="fulfilled"))

    assert [note["path"] for note in payload["notes"]] == [FIRST, SECOND]
    assert [note["outcome"] for note in payload["notes"]] == ["fulfilled", ""]


def test_an_archive_with_no_index_answers_200_and_no_note(tmp_path):
    """id: ADR-0009"""
    payload = _get(tmp_path)

    assert payload["has_index"] is False
    assert payload["notes"] == []
    assert payload["without_outcome"] == 0


def test_a_set_outcome_is_in_the_file_and_in_the_answer_without_a_new_index(
    tmp_path, monkeypatch
):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    built: list = []
    monkeypatch.setattr(http, "_rebuild_index", lambda *a, **k: built.append(a))

    status, payload = _post(root, _key_note(outcome="fulfilled"))

    assert status == 200
    assert built == []
    stored = annotations.load(root / FIRST)
    assert [note.outcome for note in stored] == ["fulfilled"]
    assert _note_of(payload, FIRST)["outcome"] == "fulfilled"
    assert payload["without_outcome"] == 0
    assert payload["with_outcome"] == 2
    assert payload["index_older"] is True


def test_the_index_is_not_older_after_it_is_built_again(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    _post(root, _key_note(outcome="refused"))
    assert _get(root)["index_older"] is True

    build_index(ArchiveStorage(root))

    payload = _get(root)
    assert payload["index_older"] is False
    assert _note_of(payload, FIRST)["outcome"] == "refused"


def test_an_empty_outcome_clears_a_set_outcome(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)

    status, payload = _post(
        root,
        {
            "path": SECOND,
            "source_file": BODY,
            "quote": "please pay 40 euros",
            "on": "2024-02-03",
            "note": "Paid in cash",
            "outcome": "",
        },
    )

    assert status == 200
    assert _note_of(payload, SECOND)["outcome"] == ""
    assert payload["without_outcome"] == 2


def test_an_outcome_that_is_no_outcome_is_refused_and_writes_nothing(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)

    status, payload = _post(root, _key_note(outcome="settled"))

    assert status == 400
    assert "is not an outcome" in payload["error"]
    assert [note.outcome for note in annotations.load(root / FIRST)] == [""]


def test_a_note_that_does_not_exist_answers_404(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)

    status, payload = _post(root, _key_note(quote="no such quote", outcome="refused"))

    assert status == 404
    assert "No note against that quote" in payload["error"]


def test_a_unit_that_does_not_exist_answers_404(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)

    status, payload = _post(root, _key_note(path="2030-01-01_none", outcome="refused"))

    assert status == 404
    assert "No unit" in payload["error"]


def test_a_note_whose_quote_no_record_cites_is_listed_as_not_cited(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    annotations.add(
        root / FIRST,
        source_file=BODY,
        quote="a quote of no record",
        note="Settled by phone",
    )
    build_index(ArchiveStorage(root))

    payload = _get(root)

    loose = next(
        note for note in payload["notes"] if note["quote"] == "a quote of no record"
    )
    assert loose["cited"] is False
    assert loose["records"] == []
    assert payload["without_outcome"] == 2


def test_a_hidden_record_is_not_shown_at_its_note(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    conn = open_index(root, quiet=True)
    conn.execute("UPDATE all_events SET review = 'hidden' WHERE kind = 'request'")

    payload = archive_notes(conn, root)
    conn.close()

    assert _note_of(payload, FIRST)["records"] == []


def test_the_read_of_the_notes_prints_no_path(tmp_path, capsys):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    (root / FIRST / "annotations.json").write_text("not json", encoding="utf-8")
    capsys.readouterr()

    payload = _get(root)

    assert capsys.readouterr().out == ""
    assert _note_of(payload, FIRST)["outcome"] == ""


def test_the_file_route_serves_the_file_that_a_note_names(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    (root / FIRST / BODY).write_text("please send the key", encoding="utf-8")
    note = _note_of(_get(root), FIRST)

    response = dispatch(
        root, _req("GET", f"/api/file?path={note['path']}/{note['source_file']}")
    )

    assert response.status == 200
    assert response.body == b"please send the key"


def test_notes_is_a_page_of_the_react_app(tmp_path, monkeypatch):
    """id: ADR-0014"""
    app = tmp_path / "app"
    app.mkdir()
    (app / "index.html").write_text("<!doctype html><title>app</title>", "utf-8")
    monkeypatch.setattr(http, "APP_DIR", app)

    response = dispatch(tmp_path, _req("GET", "/notes"))

    assert response.status == 200
    assert b"<title>app</title>" in response.body
