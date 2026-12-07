"""Filing an already-imported unit as knowledge or correspondence."""

from __future__ import annotations

import json
from argparse import Namespace

from email_to_disk.analysis import store
from email_to_disk.analysis.knowledge import STRATEGY_KNOWLEDGE
from email_to_disk.archive.refile import RefileError, refile_unit, run_refile
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.archive.units import REGISTER_CORRESPONDENCE, REGISTER_KNOWLEDGE
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.reanalyze import REANALYZE_FILENAME, list_units, load_document
from tests.test_index_query import event, unit


def test_refile_to_knowledge_clears_events_without_a_model(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0012"""
    root = tmp_path / "archive"
    unit(
        root,
        "2024-01-15_0930_a_1001",
        events=[event(description="Rechnung 4711")],
        subject="Rueckfrage zur Rechnung",
    )
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no provider")),
    )
    result = refile_unit(
        settings_for(root), "2024-01-15_0930_a_1001", REGISTER_KNOWLEDGE
    )
    folder = root / "2024-01-15_0930_a_1001"
    metadata = json.loads((folder / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))
    analysis = store.load(folder)
    conn = open_index(root)
    knowledge = search(conn, QuerySpec(registers=("knowledge",)))
    letters = search(conn, QuerySpec(registers=("correspondence",)))
    conn.close()
    assert result.register == REGISTER_KNOWLEDGE
    assert result.previous == REGISTER_CORRESPONDENCE
    assert result.summarized is True
    assert metadata["register"] == REGISTER_KNOWLEDGE
    assert analysis.strategy == STRATEGY_KNOWLEDGE
    assert analysis.events == ()
    assert knowledge.matched_units == 1
    assert knowledge.units[0].subject == "Rueckfrage zur Rechnung"
    assert letters.matched_units == 0


def test_refile_to_correspondence_queues_redo(tmp_path, settings_for, monkeypatch):
    """id: ADR-0012"""
    root = tmp_path / "archive"
    unit(root, "2024-02-01_handbook_k1", events=(), subject="Opening hours")
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no provider")),
    )
    refile_unit(settings_for(root), "2024-02-01_handbook_k1", REGISTER_KNOWLEDGE)
    result = refile_unit(
        settings_for(root), "2024-02-01_handbook_k1", REGISTER_CORRESPONDENCE
    )
    metadata = json.loads(
        (root / "2024-02-01_handbook_k1" / UNIT_METADATA_FILENAME).read_text(
            encoding="utf-8"
        )
    )
    queued = load_document(root / REANALYZE_FILENAME)
    conn = open_index(root)
    letters = search(conn, QuerySpec(registers=("correspondence",)))
    books = search(conn, QuerySpec(registers=("knowledge",)))
    conn.close()
    assert result.register == REGISTER_CORRESPONDENCE
    assert result.previous == REGISTER_KNOWLEDGE
    assert result.summarized is False
    assert result.queued_redo is True
    assert metadata["register"] == REGISTER_CORRESPONDENCE
    assert list_units(queued) == [
        {"path": "2024-02-01_handbook_k1", "reason": "filed as correspondence"}
    ]
    assert letters.matched_units == 1
    assert books.matched_units == 0


def test_refile_refuses_a_missing_unit(tmp_path, settings_for):
    """id: ADR-0012"""
    try:
        refile_unit(settings_for(tmp_path / "archive"), "nope", REGISTER_KNOWLEDGE)
    except RefileError as exc:
        assert exc.status == 404
        assert "No unit" in str(exc)
    else:
        raise AssertionError("missing unit must refuse")


def test_refile_refuses_an_unknown_register(tmp_path, settings_for):
    """id: ADR-0012"""
    unit(tmp_path / "archive", "2024-01-15_0930_a_1001")
    try:
        refile_unit(
            settings_for(tmp_path / "archive"), "2024-01-15_0930_a_1001", "mail"
        )
    except RefileError as exc:
        assert exc.status == 400
    else:
        raise AssertionError("unknown register must refuse")


def test_run_refile_prints_the_filing(tmp_path, settings_for, monkeypatch, capsys):
    """id: ADR-0012"""
    root = tmp_path / "archive"
    unit(root, "2024-01-15_0930_a_1001", events=[event()])
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no provider")),
    )
    run_refile(
        settings_for(root),
        Namespace(unit="2024-01-15_0930_a_1001", register="knowledge"),
    )
    out = capsys.readouterr().out
    assert "Filed 2024-01-15_0930_a_1001 as knowledge" in out
    assert (
        ArchiveStorage.load_unit_metadata(root / "2024-01-15_0930_a_1001")["register"]
        == REGISTER_KNOWLEDGE
    )
