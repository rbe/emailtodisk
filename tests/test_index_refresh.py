"""A correction or a people change brings the index up to date in place (W-62).

The rule each test turns on: after a refresh the index holds what a full
build of the same archive holds. Row ids may differ, so tables are compared
without them, and the rows that point at a person or an event are compared by
what they point at.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import Path

from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.refresh import refresh_people, refresh_unit_records
from email_to_disk.index.schema import index_path
from email_to_disk.serve.corrections import correct
from email_to_disk.serve.http import dispatch
from tests.test_index_query import ANNA, BOB, BODY, event, unit

FIRST = "2024-01-15_0930_a_1001"
REPLY = "2024-01-16_0930_b_1002"
OTHER = "2024-01-17_0930_c_1003"

#: Columns that hold a row id of this index, left out of the comparison.
_ROW_IDS = {"id", "from_event", "to_event", "duplicate_of", "record_id", "ref_id"}
_UNIT_IDS = {"unit_id", "parent_unit_id", "quoted_from_unit", "copy_of_unit"}


def _archive(root: Path) -> ArchiveStorage:
    unit(
        root,
        FIRST,
        participants=[ANNA, BOB],
        events=[
            event(kind=EventKind.REQUEST, description="send the invoice"),
            event(description="something else was stated"),
        ],
        message_id="<a@example.test>",
    )
    unit(
        root,
        REPLY,
        participants=[BOB, ANNA],
        events=[event(kind=EventKind.COMMITMENT, description="the invoice is sent")],
        message_id="<b@example.test>",
        in_reply_to=["<a@example.test>"],
        date="2024-01-16T09:30:00",
    )
    unit(root, OTHER, participants=[ANNA], events=[event()], date="2024-01-17T09:30:00")
    storage = ArchiveStorage(root)
    build_index(storage)
    return storage


def _rows(path: Path) -> dict[str, Counter]:
    conn = sqlite3.connect(path)
    found: dict[str, Counter] = {}
    tables = [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND sql NOT LIKE '%VIRTUAL%' AND name NOT LIKE '%fts%' "
            "AND name NOT LIKE 'sqlite_%'"
        )
    ]
    for table in tables:
        columns = [
            row[1]
            for row in conn.execute(f"PRAGMA table_info({table})")
            if row[1] not in _ROW_IDS
            and (not row[1].endswith("_id") or row[1] in _UNIT_IDS)
        ]
        query = f"SELECT {', '.join(columns)} FROM {table}"
        if table == "meta":
            query += " WHERE key <> 'built_at'"
        found[table] = Counter(conn.execute(query))
    found["roles by person"] = Counter(
        conn.execute(
            "SELECT r.unit_id, r.role, r.value, p.key FROM record_roles r "
            "LEFT JOIN people p ON p.id = r.person_id"
        )
    )
    found["relations by record"] = Counter(
        conn.execute(
            "SELECT a.unit_id, a.ordinal, b.unit_id, b.ordinal, r.type, r.derivation "
            "FROM relations r JOIN all_events a ON a.id = r.from_event "
            "JOIN all_events b ON b.id = r.to_event"
        )
    )
    found["fts"] = Counter(conn.execute("SELECT text, field, unit_id FROM fts"))
    conn.close()
    return found


def _as_full_build(root: Path, storage: ArchiveStorage) -> None:
    full = root / "full.sqlite3"
    build_index(storage, destination=full)
    assert _rows(index_path(root)) == _rows(full)


def test_a_correction_rewrites_its_unit_as_a_full_build_would(tmp_path):
    """id: ADR-0008"""
    storage = _archive(tmp_path)
    for payload in (
        {"path": FIRST, "record": "event", "action": "hide", "position": 1},
        {
            "path": REPLY,
            "record": "event",
            "action": "amend",
            "position": 0,
            "set": {"description": "the invoice went out"},
        },
        {"path": FIRST, "record": "gist", "action": "amend", "set": {"gist": "new"}},
        {"path": FIRST, "withdraw": 1},
    ):
        status, body = correct(storage, payload)
        assert status == 200, body
        assert refresh_unit_records(storage, tmp_path / body["path"])
        _as_full_build(tmp_path, storage)


def test_a_people_change_derives_the_people_again_as_a_full_build_would(tmp_path):
    """id: ADR-0008"""
    storage = _archive(tmp_path)
    people_count = "SELECT count(*) FROM people"
    before = sqlite3.connect(index_path(tmp_path)).execute(people_count).fetchone()[0]
    (tmp_path / "people.json").write_text(
        json.dumps(
            {"people": [{"name": "Both", "aliases": [ANNA.address, BOB.address]}]}
        ),
        encoding="utf-8",
    )

    assert refresh_people(storage)

    after = sqlite3.connect(index_path(tmp_path)).execute(people_count).fetchone()[0]
    assert after == before - 1
    _as_full_build(tmp_path, storage)


def test_a_refresh_writes_nothing_without_an_index_or_a_row_for_the_unit(tmp_path):
    """id: ADR-0008"""
    storage = ArchiveStorage(tmp_path)
    unit(tmp_path, FIRST, participants=[ANNA], events=[event()])
    assert not refresh_unit_records(storage, tmp_path / FIRST)
    assert not refresh_people(storage)
    assert not index_path(tmp_path).exists()

    build_index(storage)
    later = unit(tmp_path, OTHER, participants=[ANNA], events=[event()])
    assert not refresh_unit_records(storage, later)


def test_a_unit_whose_text_changed_is_left_to_a_full_build(tmp_path):
    """id: ADR-0008"""
    storage = _archive(tmp_path)
    before = _rows(index_path(tmp_path))
    (tmp_path / FIRST / BODY).write_text("other words entirely", encoding="utf-8")

    assert not refresh_unit_records(storage, tmp_path / FIRST)
    assert _rows(index_path(tmp_path)) == before


def test_the_workshop_corrects_without_rebuilding_the_index(tmp_path):
    """id: ADR-0008"""
    from tests.test_serve import _req

    _archive(tmp_path)
    built = index_path(tmp_path).stat().st_ino
    response = dispatch(
        tmp_path,
        _req(
            "POST",
            "/api/correct",
            {"path": FIRST, "record": "event", "action": "hide", "position": 1},
        ),
    )

    assert response.status == 200
    # A full build writes a new file and moves it into place; a refresh does not.
    assert index_path(tmp_path).stat().st_ino == built
    hidden = sqlite3.connect(index_path(tmp_path)).execute(
        "SELECT count(*) FROM all_events WHERE review = 'hidden'"
    )
    assert hidden.fetchone()[0] == 1


def test_a_participant_correction_resolves_the_people_as_a_full_build_would(tmp_path):
    """id: ADR-0008"""
    from email_to_disk.analysis.schema import Participant, ParticipantSource, SourceRef

    found = Participant(
        "Carla Beispiel",
        "carla@example.test",
        "mentioned",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file=BODY, quote="the quoted span"),
    )
    storage = _archive(tmp_path)
    unit(tmp_path, OTHER, participants=[ANNA, found], events=[event()])
    build_index(storage)
    people = "SELECT count(*) FROM people WHERE key LIKE '%carla%'"
    assert sqlite3.connect(index_path(tmp_path)).execute(people).fetchone()[0] == 1
    hide = {"path": OTHER, "record": "participant", "action": "hide", "position": 1}
    status, body = correct(storage, hide)
    assert status == 200, body

    assert refresh_unit_records(storage, tmp_path / OTHER)
    assert sqlite3.connect(index_path(tmp_path)).execute(people).fetchone()[0] == 0
    _as_full_build(tmp_path, storage)
