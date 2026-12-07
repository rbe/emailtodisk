"""Knowledge units skip the model and remain searchable.

A handbook is not a conversation: ``summarize`` writes ``analysis.json``
without calling a provider, and ``query --text`` still finds the converted
page because FTS indexes it.
"""

from __future__ import annotations

import json

from email_to_disk.acquire.importer import run_import
from email_to_disk.analysis import store
from email_to_disk.analysis.knowledge import STRATEGY_KNOWLEDGE
from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.archive.units import REGISTER_KNOWLEDGE
from email_to_disk.index.build import build_index
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec
from tests.test_index_query import event, unit as mail_unit


def test_import_files_records_knowledge(tmp_path, settings_for):
    """id: ADR-0008"""
    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.md").write_text(
        "Opening hours eight to sixteen.", encoding="utf-8"
    )
    run_import(settings_for(tmp_path / "archive"), source, register=REGISTER_KNOWLEDGE)

    storage = ArchiveStorage(tmp_path / "archive")
    metadata = json.loads(
        (storage.list_unit_dirs()[0] / UNIT_METADATA_FILENAME).read_text(
            encoding="utf-8"
        )
    )
    assert metadata["register"] == REGISTER_KNOWLEDGE


def test_knowledge_summarize_does_not_open_a_provider(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0008"""
    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.md").write_text(
        "The kindergarten opening hours are eight to sixteen.", encoding="utf-8"
    )
    archive = tmp_path / "archive"
    run_import(settings_for(archive), source, register=REGISTER_KNOWLEDGE)

    def boom(*_args, **_kwargs):
        raise AssertionError("knowledge must not create a provider")

    monkeypatch.setattr("email_to_disk.analysis.pipeline.create_provider", boom)
    process_mailbox_timeline(settings_for(archive))

    analysis = store.load(ArchiveStorage(archive).list_unit_dirs()[0])
    assert analysis.strategy == STRATEGY_KNOWLEDGE
    assert analysis.events == ()
    assert analysis.action_items == ()
    assert analysis.inference_local is True
    assert "eight to sixteen" in analysis.gist


def test_knowledge_text_is_queryable_without_events(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0008"""
    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.md").write_text("UNIQUEPHRASE opening hours.", encoding="utf-8")
    archive = tmp_path / "archive"
    run_import(settings_for(archive), source, register=REGISTER_KNOWLEDGE)
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no provider")),
    )
    process_mailbox_timeline(settings_for(archive))
    mail_unit(
        archive,
        "2024-01-15_0930_letter_1001",
        events=[event(description="a payment", quote="the quoted span")],
        subject="a letter",
    )
    build_index(ArchiveStorage(archive))
    conn = open_index(archive)
    knowledge = search(conn, QuerySpec(registers=("knowledge",), text="UNIQUEPHRASE"))
    both = search(conn, QuerySpec(text="UNIQUEPHRASE"))
    letters = search(conn, QuerySpec(registers=("correspondence",)))
    conn.close()
    assert knowledge.matched_units == 1
    assert both.matched_units == 1
    assert letters.matched_units >= 1
    assert all(hit.path != knowledge.units[0].path for hit in letters.units)
