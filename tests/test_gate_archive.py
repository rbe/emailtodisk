"""The build-time gate's archive generator, at a size a test can afford.

Feature 42 §4 measures the gate on this archive; these check it is the archive
the page names (mail, chat, knowledge, sidecars, analyses that cite their
sources) and that the index builds from it.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.verify import quote_occurs
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.schema import index_path
from tests.fixtures.gate_archive import build_gate_archive


def _relative_units(root):
    return sorted(
        str(d.relative_to(root)) for d in ArchiveStorage(root).list_unit_dirs()
    )


def test_small_gate_archive_is_mixed_analysed_and_indexable(tmp_path):
    """id: ADR-0002"""
    built = build_gate_archive(tmp_path / "gate", chat_units=18, knowledge_units=3)
    storage = ArchiveStorage(built.root)

    assert built.mail_units > 0
    assert built.chat_units >= 18
    assert built.knowledge_units == 3
    assert built.analysed["mail"] == built.mail_units
    assert built.analysed["knowledge"] == 3
    assert built.analysed["chat"] == built.chat_units // 2
    assert built.sidecars > 0 and built.events > 0

    cited = 0
    for unit_dir in storage.list_unit_dirs():
        if not store.analysis_path(unit_dir).exists():
            continue
        analysis = store.load(unit_dir)
        for record in (*analysis.events, *analysis.action_items):
            text = (unit_dir / record.source.file).read_text(encoding="utf-8")
            assert quote_occurs(record.source.quote, text), (
                unit_dir.name,
                record.source,
            )
            cited += 1
    assert cited == built.events + built.action_items

    stats = build_index(storage)
    assert stats is not None
    conn = sqlite3.connect(index_path(built.root))
    try:
        assert conn.execute("select count(*) from units").fetchone()[0] == built.units
        assert conn.execute("select count(*) from passages").fetchone()[0] > built.units
        assert (
            conn.execute("select count(*) from all_events").fetchone()[0]
            == built.events
        )
    finally:
        conn.close()


def test_gate_archive_repeats_and_refuses_a_used_directory(tmp_path):
    """id: ADR-0002"""
    first = build_gate_archive(tmp_path / "a", chat_units=9, knowledge_units=2)
    second = build_gate_archive(tmp_path / "b", chat_units=9, knowledge_units=2)

    units = _relative_units(first.root)
    assert units == _relative_units(second.root)
    for relative in units:
        one = first.root / relative / "analysis.json"
        if one.exists():
            two = json.loads(
                (second.root / relative / "analysis.json").read_text(encoding="utf-8")
            )
            assert json.loads(one.read_text(encoding="utf-8")) == two

    with pytest.raises(FileExistsError):
        build_gate_archive(tmp_path / "a", chat_units=9)
