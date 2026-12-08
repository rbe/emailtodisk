"""A note saved in the workshop rewrites its unit's note rows, not the whole index (W-60).

The workshop rebuilt the whole index inside the request that saved a note:
7.9 s on an archive of 2,250 units. A note is a table of its own and nothing
the build derives reads it, so `refresh_unit_notes` rewrites that unit's rows
of ``annotations``, and the rows equal those a full build writes.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive.annotations import add
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index, refresh_unit_notes
from email_to_disk.index.schema import index_path
from email_to_disk.serve import http as serve_http
from email_to_disk.serve.http import ServeRequest, dispatch
from tests.test_index_query import ANNA, BODY, event, unit

UNIT = "2024-01-15_0930_a_1001"
OTHER = "2024-01-16_1000_b_1002"
QUOTE = "the quoted span"


def _unit(root, name: str = UNIT):
    return unit(
        root,
        name,
        [ANNA],
        [event(kind=EventKind.REQUEST, description="bitte um Frist")],
    )


def _annotate(root, payload):
    return dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/annotate",
            json.dumps(payload).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
        ),
    )


def _note_rows(root) -> list[tuple]:
    conn = sqlite3.connect(index_path(root))
    try:
        return conn.execute(
            "SELECT u.path, a.source_file, a.quote, a.on_date, a.medium, "
            "a.participants, a.note, a.created_at, a.dangling, a.outcome "
            "FROM annotations a JOIN units u ON u.id = a.unit_id "
            "ORDER BY u.path, a.created_at, a.note"
        ).fetchall()
    finally:
        conn.close()


@pytest.fixture
def rebuilds(monkeypatch):
    calls: list[object] = []
    real = serve_http._rebuild_index

    def counted(root, settings):
        calls.append(root)
        return real(root, settings)

    monkeypatch.setattr(serve_http, "_rebuild_index", counted)
    return calls


def test_a_saved_note_rewrites_its_rows_as_a_full_build_would(tmp_path, rebuilds):
    """id: ADR-0009"""
    _unit(tmp_path)
    other = _unit(tmp_path, OTHER)
    add(other, source_file=BODY, quote=QUOTE, note="Kept.", on="2024-01-20")
    build_index(ArchiveStorage(tmp_path))

    response = _annotate(
        tmp_path,
        {
            "path": UNIT,
            "source_file": BODY,
            "quote": QUOTE,
            "note": "Abgelehnt.",
            "on": "2024-02-01",
            "outcome": "refused",
        },
    )
    assert response.status == 200, response.body
    assert rebuilds == []
    refreshed = _note_rows(tmp_path)

    build_index(ArchiveStorage(tmp_path))
    assert refreshed == _note_rows(tmp_path)
    assert [(row[0], row[6], row[9]) for row in refreshed] == [
        (UNIT, "Abgelehnt.", "refused"),
        (OTHER, "Kept.", ""),
    ]


def test_without_an_index_a_saved_note_builds_one(tmp_path, rebuilds):
    """id: ADR-0009"""
    _unit(tmp_path)
    response = _annotate(
        tmp_path,
        {"path": UNIT, "source_file": BODY, "quote": QUOTE, "note": "Called."},
    )
    assert response.status == 200, response.body
    assert len(rebuilds) == 1
    assert [row[6] for row in _note_rows(tmp_path)] == ["Called."]


def test_a_unit_the_index_does_not_hold_rebuilds_the_index(tmp_path, rebuilds):
    """id: ADR-0009"""
    _unit(tmp_path)
    build_index(ArchiveStorage(tmp_path))
    _unit(tmp_path, OTHER)

    response = _annotate(
        tmp_path,
        {"path": OTHER, "source_file": BODY, "quote": QUOTE, "note": "Called."},
    )
    assert response.status == 200, response.body
    assert len(rebuilds) == 1
    assert [(row[0], row[6]) for row in _note_rows(tmp_path)] == [(OTHER, "Called.")]


def test_an_index_of_another_version_is_not_written(tmp_path):
    """id: ADR-0009"""
    d = _unit(tmp_path)
    build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    conn.execute("UPDATE meta SET value = '0' WHERE key = 'index_version'")
    conn.commit()
    conn.close()
    add(d, source_file=BODY, quote=QUOTE, note="Called.", on="2024-01-20")

    assert refresh_unit_notes(ArchiveStorage(tmp_path), d) is False
    assert _note_rows(tmp_path) == []
