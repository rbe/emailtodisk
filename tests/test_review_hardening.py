"""Small faults that a review of 27 December 2026 found, each with its rule.

No network, no model, and no external tool runs.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from email_to_disk.acquire import import_url
from email_to_disk.acquire.import_url import Fetched, UrlImportError
from email_to_disk.analysis import store
from email_to_disk.analysis.knowledge import STRATEGY_KNOWLEDGE
from email_to_disk.analysis.pipeline import (
    _model_changed_since_analysis,
    _prompt_changed_since_analysis,
)
from email_to_disk.analysis.schema import EmailAnalysis
from email_to_disk.analysis.store import AnalysisReadError
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.convert import opendocument
from email_to_disk.convert.base import STATUS_FAILED
from email_to_disk.index import build, query_command, refresh
from email_to_disk.index.build import build_index
from email_to_disk.index.schema import index_path
from tests.test_index_query import event, unit
from tests.test_opendocument import extract, odt
from tests.test_saved_queries import args
from tests.test_serve_webpage import _archive, _html, _page

UNIT = "2024-01-15_0930_a_1001"


def test_a_page_with_a_charset_python_does_not_know_is_read_as_utf8():
    """id: ADR-0005"""
    page = Fetched(
        url="https://example.test/",
        body="Grüße".encode("utf-8"),
        content_type="text/html; charset=utf8mb4",
    )

    assert import_url._decode_html(page) == "Grüße"


@pytest.mark.parametrize(
    "fault",
    [TimeoutError("timed out"), ConnectionResetError(104, "reset by peer")],
)
def test_a_body_that_stalls_or_is_cut_is_a_failed_fetch_not_a_crash(monkeypatch, fault):
    """A failed fetch of a linked file is skipped; a crash ended the import.

    id: ADR-0005
    """

    class Opener:
        def open(self, request, timeout=None):
            raise fault

    monkeypatch.setattr(
        import_url.urllib.request, "build_opener", lambda *handlers: Opener()
    )

    with pytest.raises(UrlImportError, match="could not fetch"):
        import_url.fetch_https("https://example.test/picture.png")


def test_a_member_larger_than_the_limit_is_not_unpacked(tmp_path, monkeypatch):
    """id: ADR-0006"""
    path = odt(tmp_path, "<text:p>" + "x" * 5000 + "</text:p>")
    monkeypatch.setattr(opendocument, "MAX_MEMBER_BYTES", 1000)

    result = extract(path)

    assert result.status == STATUS_FAILED
    assert "content.xml" in result.error_message


def test_a_new_index_does_not_inherit_the_journal_of_the_old_one(tmp_path):
    """SQLite plays a journal beside the file back into it at the next open.

    id: ADR-0008
    """
    destination = tmp_path / ".index.sqlite3"
    destination.write_bytes(b"old")
    leftovers = [tmp_path / f".index.sqlite3{s}" for s in ("-journal", "-wal", "-shm")]
    for leftover in leftovers:
        leftover.write_bytes(b"left by a stopped serve")
    built = tmp_path / "built"
    built.write_bytes(b"new")

    build._move_into_place(built, tmp_path / ".index.building", destination)

    assert destination.read_bytes() == b"new"
    assert not any(leftover.exists() for leftover in leftovers)


def _indexed(root: Path) -> ArchiveStorage:
    unit(root, UNIT, events=[event()])
    storage = ArchiveStorage(root)
    build_index(storage)
    return storage


def test_a_refresh_that_sqlite_refuses_asks_for_a_rebuild(tmp_path, monkeypatch):
    """A locked file or an I/O error on a mount: the caller rebuilds in TMPDIR.

    id: ADR-0009
    """
    storage = _indexed(tmp_path)

    def refused(*_args, **_kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(refresh, "_derive", refused)

    assert refresh.refresh_people(storage) is False
    assert refresh.refresh_unit_records(storage, tmp_path / UNIT) is False


def test_an_index_file_that_is_no_database_is_reported_not_raised(tmp_path, capsys):
    """id: ADR-0008"""
    index_path(tmp_path).write_bytes(b"this is not a database" * 100)

    assert query_command.open_index(tmp_path) is None
    assert "corpus index" in capsys.readouterr().out
    assert query_command.open_index(tmp_path, quiet=True) is None


def test_a_loaded_question_takes_include_hidden_of_this_run(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0008"""
    _indexed(tmp_path)
    settings = settings_for(tmp_path)
    query_command.run_query(settings, args(kinds=("payment",), save_as="payments"))
    seen = []

    def keep(spec):
        seen.append(spec)
        return ""

    monkeypatch.setattr(query_command, "combination_refusal", keep)

    query_command.run_query(
        settings, args(load_name="payments", include_hidden=True, json=True)
    )

    capsys.readouterr()
    assert seen[-1].include_hidden is True


def test_an_analysis_file_that_is_not_utf8_is_reported_not_raised(tmp_path):
    """id: ADR-0007"""
    (tmp_path / "analysis.json").write_bytes(b'{"gist": "\xff\xfe"}')

    with pytest.raises(AnalysisReadError):
        store.load(tmp_path)
    assert store.load_quietly(tmp_path) is None


def test_a_knowledge_unit_is_not_redone_for_a_new_prompt_or_model(
    tmp_path, settings_for
):
    """It is filed with no model call, so it records no prompt and no model.

    id: ADR-0007
    """
    settings = settings_for(tmp_path, **{"llm.model": "some-model"})
    filed = EmailAnalysis(
        schema_version=5,
        message_uid="1",
        sent_at="",
        subject="",
        language="",
        participants=(),
        gist="",
        events=(),
        action_items=(),
        model="",
        generated_at="",
        prompt_hash="",
        strategy=STRATEGY_KNOWLEDGE,
    )

    assert not _prompt_changed_since_analysis(settings, filed)
    assert not _model_changed_since_analysis(settings, filed)
    by_model = replace(filed, strategy="structured")
    assert _prompt_changed_since_analysis(settings, by_model)
    assert _model_changed_since_analysis(settings, by_model)


def test_markup_in_a_style_sheet_of_a_stored_page_stays_text(tmp_path):
    """In SVG a browser reads the text of a style element as markup.

    id: ADR-0009
    """
    page = (
        "<html><head><style><!--\np { color: red }\n--></style></head><body>"
        "<svg><style><p><link rel=preconnect href=//tracker.example></style></svg>"
        "</body></html>"
    )
    root = _archive(tmp_path, _page(page))

    shown = _html(root)

    assert "<link" not in shown
    assert "\\3c link" in shown
    assert "<!--\np { color: red }\n-->" in shown
