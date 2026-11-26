"""Bug 125 (review RW7): the workshop says when people.json changed after the index.

Decided 16 November: shown, not rebuilt. The index records a digest of
people.json; every page asks ``/api/index/state`` and shows a banner with a
Rebuild button while the file differs.
"""

from __future__ import annotations

import json
import sqlite3

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.analysis.schema import Participant
from email_to_disk.index.build import build_index
from email_to_disk.index.freshness import PEOPLE_DIGEST_KEY
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.schema import index_path
from email_to_disk.serve import http as serve_http
from email_to_disk.serve.http import dispatch
from tests.test_index_query import event, unit
from tests.test_serve import _req

PEOPLE = {
    "people": [{"name": "Menu 1", "aliases": ["Menu 1"]}],
    "review": [{"name": "die Sachbearbeiterin"}],
    "ignore": [],
}


def _unit(root):
    unit(
        root,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event(actors=("Menu 1",)), event(actors=("die Sachbearbeiterin",))],
    )


def _write_people(root, document=PEOPLE):
    (root / MANUAL_PEOPLE_FILENAME).write_text(json.dumps(document), encoding="utf-8")


def _state(root):
    answered = dispatch(root, _req("GET", "/api/index/state"))
    assert answered.status == 200, answered.body
    return json.loads(answered.body)


def test_an_edit_after_the_build_is_reported_and_a_rebuild_clears_it(tmp_path):
    """id: ADR-0009"""
    _unit(tmp_path)
    _write_people(tmp_path)
    build_index(ArchiveStorage(tmp_path))
    assert _state(tmp_path)["people_changed"] is False

    # An edit made with `corpus people` on the command line: only the file changes.
    _write_people(
        tmp_path, {**PEOPLE, "ignore": ["die Sachbearbeiterin"], "review": []}
    )
    assert _state(tmp_path)["people_changed"] is True

    rebuilt = dispatch(tmp_path, _req("POST", "/api/index", {}))
    assert rebuilt.status == 200, rebuilt.body
    assert json.loads(rebuilt.body)["index"]["people_changed"] is False
    assert _state(tmp_path)["people_changed"] is False


def test_an_edit_in_the_workshop_is_reported(tmp_path):
    """id: ADR-0009"""
    _unit(tmp_path)
    _write_people(tmp_path)
    build_index(ArchiveStorage(tmp_path))

    edited = dispatch(tmp_path, _req("POST", "/api/people/ignore", {"name": "Menu 1"}))

    assert edited.status == 200, edited.body
    assert _state(tmp_path)["people_changed"] is True


def test_a_missing_file_then_and_now_is_not_a_change(tmp_path):
    """id: ADR-0009"""
    _unit(tmp_path)
    build_index(ArchiveStorage(tmp_path))
    assert _state(tmp_path) == {
        "has_index": True,
        "built_at": _state(tmp_path)["built_at"],
        "people_changed": False,
    }
    _write_people(tmp_path)
    assert _state(tmp_path)["people_changed"] is True


def test_a_file_deleted_after_the_build_is_a_change(tmp_path):
    """id: ADR-0009"""
    _unit(tmp_path)
    _write_people(tmp_path)
    build_index(ArchiveStorage(tmp_path))
    (tmp_path / MANUAL_PEOPLE_FILENAME).unlink()
    assert _state(tmp_path)["people_changed"] is True


def test_an_index_built_before_the_digest_reads_as_unknown(tmp_path):
    """id: ADR-0009"""
    _unit(tmp_path)
    _write_people(tmp_path)
    build_index(ArchiveStorage(tmp_path))
    with sqlite3.connect(index_path(tmp_path)) as conn:
        conn.execute("DELETE FROM meta WHERE key = ?", (PEOPLE_DIGEST_KEY,))
    _write_people(tmp_path, {**PEOPLE, "review": []})

    state = _state(tmp_path)

    assert state["has_index"] is True
    assert state["people_changed"] is None


def test_no_index_reads_as_unknown(tmp_path):
    """id: ADR-0009"""
    _write_people(tmp_path)
    assert _state(tmp_path) == {
        "has_index": False,
        "built_at": "",
        "people_changed": None,
    }


def test_the_rebuild_holds_the_write_lock(tmp_path, monkeypatch):
    """id: ADR-0009"""
    _unit(tmp_path)
    build_index(ArchiveStorage(tmp_path))
    held = []
    real = serve_http._rebuild_index

    def watched(root, settings):
        held.append(serve_http._WRITE_LOCK.locked())
        return real(root, settings)

    monkeypatch.setattr(serve_http, "_rebuild_index", watched)

    assert dispatch(tmp_path, _req("POST", "/api/index", {})).status == 200
    assert held == [True]


def test_the_shell_shows_the_banner_on_every_page(tmp_path):
    """id: ADR-0009"""
    page = dispatch(tmp_path, _req("GET", "/classic")).body.decode("utf-8")
    assert 'id="index-stale"' in page
    assert "people.json changed after this index was built" in page
    assert "answers may name people as they were" in page
    assert 'id="index-rebuild"' in page
    app = dispatch(tmp_path, _req("GET", "/static/app.js")).body.decode("utf-8")
    assert "/api/index/state" in app
    assert '"/api/index"' in app
    assert "people_changed === true" in app
    util = dispatch(tmp_path, _req("GET", "/static/util.js")).body.decode("utf-8")
    # Every write a page makes asks the shell to look again.
    assert "WROTE_EVENT" in util and "dispatchEvent" in util
