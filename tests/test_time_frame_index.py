"""The index and the workshop on one declared zone (ADR-0012 (a)).

``units.date`` keeps its shape - a naive ISO wall time whose first ten
characters are the filing day - but the wall clock is now the declared zone's;
``date_original`` keeps the stamp as the unit recorded it, and ``instant``
orders by the moment itself.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.schema import index_path, index_zone
from email_to_disk.index.unit_view import unit_detail

# In instant order. As text the recorded stamps sort UTC_LATE, LEGACY, CHAT, KATHMANDU.
STAMPS = {
    "legacy": "2024-03-13T23:40:00",  # pre-#32, naive: Berlin wall time, 22:40 UTC
    "chat": "2024-03-14T00:10:00+01:00",  # already in the zone: 23:10 UTC
    "kathmandu": "2024-03-14T05:00:00+05:45",  # 23:15 UTC
    "utc": "2024-03-13T23:30:00+00:00",  # a UTC server: 23:30 UTC
}


def folder(name: str) -> str:
    return f"2024-03-13_0000_{name}_1"


def archive(root: Path) -> Path:
    for name, stamp in STAMPS.items():
        unit = root / folder(name)
        unit.mkdir(parents=True)
        (unit / "message_body.txt").write_text(f"body of {name}", encoding="utf-8")
        (unit / UNIT_METADATA_FILENAME).write_text(
            json.dumps({"kind": "mail", "subject": f"about {name}", "date": stamp}),
            encoding="utf-8",
        )
    return root


def rows(root: Path) -> dict[str, tuple]:
    conn = sqlite3.connect(index_path(root))
    try:
        return {
            path: (date, original, instant)
            for path, date, original, instant in conn.execute(
                "SELECT path, date, date_original, instant FROM units"
            )
        }
    finally:
        conn.close()


def listing(root: Path):
    conn = open_index(root)
    conn.row_factory = sqlite3.Row
    try:
        spec = QuerySpec(source_kinds=("mail",))
        result = search(conn, spec)
        return result, render_text(result, spec), render_json(result, spec)
    finally:
        conn.close()


def test_the_index_files_by_the_declared_zone_and_keeps_the_recorded_stamp(tmp_path):
    """id: ADR-0008"""
    build_index(ArchiveStorage(archive(tmp_path)))

    assert rows(tmp_path) == {
        folder("legacy"): (
            "2024-03-13T23:40:00",
            STAMPS["legacy"],
            "2024-03-13T22:40:00+00:00",
        ),
        folder("chat"): (
            "2024-03-14T00:10:00",
            STAMPS["chat"],
            "2024-03-13T23:10:00+00:00",
        ),
        folder("kathmandu"): (
            "2024-03-14T00:15:00",
            STAMPS["kathmandu"],
            "2024-03-13T23:15:00+00:00",
        ),
        folder("utc"): (
            "2024-03-14T00:30:00",
            STAMPS["utc"],
            "2024-03-13T23:30:00+00:00",
        ),
    }


def test_query_lists_newest_first_by_the_instant_and_names_the_senders_clock(tmp_path):
    """id: ADR-0008"""
    build_index(ArchiveStorage(archive(tmp_path)))

    result, text, payload = listing(tmp_path)

    assert [unit.path for unit in result.units] == [
        folder("utc"),
        folder("kathmandu"),
        folder("chat"),
        folder("legacy"),
    ]
    assert text.count("by the sender's clock") == 2
    assert "sent 2024-03-13 23:30 +00:00 by the sender's clock" in text
    assert "sent 2024-03-14 05:00 +05:45 by the sender's clock" in text
    shown = {unit["path"]: unit["date_shown"] for unit in payload["units"]}
    assert (
        shown[folder("utc")] == "2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)"
    )
    assert shown[folder("legacy")] == "2024-03-13 23:40:00"
    originals = {unit["path"]: unit["date_original"] for unit in payload["units"]}
    assert originals == {folder(name): stamp for name, stamp in STAMPS.items()}


def test_another_declared_zone_files_the_same_mail_on_another_day(tmp_path):
    """id: ADR-0008"""
    build_index(ArchiveStorage(archive(tmp_path), zone="America/New_York"))

    assert rows(tmp_path)[folder("utc")][0] == "2024-03-13T19:30:00"
    conn = sqlite3.connect(index_path(tmp_path))
    try:
        assert index_zone(conn) == "America/New_York"
    finally:
        conn.close()
    _, text, _ = listing(tmp_path)
    assert "2024-03-13   mail" in text


def test_the_workshop_unit_view_says_when_in_the_declared_zone(tmp_path):
    """id: ADR-0008"""
    storage = ArchiveStorage(archive(tmp_path))
    before_index = unit_detail(storage, folder("utc"))
    assert (
        before_index["date_shown"]
        == "2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)"
    )

    build_index(storage)
    detail = unit_detail(storage, folder("utc"))
    assert detail["date"] == "2024-03-14T00:30:00"
    assert (
        detail["date_shown"] == "2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)"
    )
    assert unit_detail(storage, folder("chat"))["date_shown"] == "2024-03-14 00:10:00"


def test_the_machines_own_zone_changes_nothing(tmp_path, monkeypatch):
    """id: ADR-0008"""
    build_index(ArchiveStorage(archive(tmp_path)))
    berlin_machine = rows(tmp_path)

    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        build_index(ArchiveStorage(tmp_path))
        new_york_machine = rows(tmp_path)
    finally:
        monkeypatch.undo()
        time.tzset()

    assert new_york_machine == berlin_machine
