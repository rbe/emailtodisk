"""An error of one unit costs ``summarize``, ``render`` and ``reverify`` that unit only."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest

from email_to_disk.analysis import pipeline, store
from email_to_disk.analysis.pipeline import (
    SummarizeOutcome,
    process_mailbox_timeline,
    render_mailbox,
    reverify_mailbox,
)
from email_to_disk.archive.refile import refile_unit
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import REGISTER_KNOWLEDGE
from email_to_disk.llm.service_provider import AiServiceProvider
from email_to_disk.settings import LLMSettings
from tests.fixtures.ai_service import LOCAL_OLLAMA, FakeAiService, answer
from tests.import_job import call, ended_job, started_import
from tests.test_index_query import event, unit

NAMES = [f"2024-01-1{n}_0930_{name}_100{n}" for n, name in enumerate("abcd", start=1)]
A, B, C, D = NAMES
NO_SPACE = OSError(28, "No space left on device")


def said(name: str) -> str:
    """The description of the unit's one record, before any run."""
    return f"stored record {name.split('_')[2]}"


@pytest.fixture
def archive(tmp_path) -> Path:
    for name in NAMES:
        unit(tmp_path, name, events=[event(description=said(name))])
    return tmp_path


@pytest.fixture
def service(monkeypatch) -> FakeAiService:
    fake = FakeAiService([answer('{"gist": "a new gist", "events": []}')])
    provider = AiServiceProvider(fake, LOCAL_OLLAMA, LLMSettings())
    monkeypatch.setattr(pipeline, "create_provider", lambda *a, **k: provider)
    return fake


@pytest.fixture
def summarize(archive, settings_for, service):
    def run(**options) -> SummarizeOutcome:
        return process_mailbox_timeline(settings_for(archive, force=True), **options)

    return run


def fails_for(monkeypatch, owner, name: str, folders, error: Exception, at: int = 0):
    """``owner.name`` raises ``error`` when its argument ``at`` names one of the folders."""
    real = getattr(owner, name)

    def call_or_fail(*args, **kwargs):
        if Path(args[at]).name in folders:
            raise error
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, name, call_or_fail)


def gists(root: Path) -> dict[str, str]:
    return {name: store.load(root / name).gist for name in NAMES}


def timeline_text(root: Path) -> str:
    return "".join(
        path.read_text(encoding="utf-8") for path in sorted(root.glob("*IMELINE*.md"))
    ) + "".join(
        path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*.md"))
        if "timeline" in str(path.relative_to(root)).lower()
    )


def assert_only_b_kept_its_old_analysis(root: Path, outcome, out: str) -> None:
    assert (outcome.ended_because, outcome.failed) == ("", 1)
    found = gists(root)
    assert found.pop(B) != "a new gist"
    assert set(found.values()) == {"a new gist"}
    assert "3 analyzed, 0 reused from analysis.json, 1 failed" in out
    assert "Timeline written with 4 message(s)" in out
    assert str(root) not in out


def test_a_unit_that_cannot_be_loaded_fails_alone(
    archive, summarize, monkeypatch, capsys
):
    """id: ADR-0007"""
    fails_for(
        monkeypatch,
        ArchiveStorage,
        "load_unit",
        {B},
        OSError(5, "Input/output error"),
        at=1,
    )

    outcome = summarize()

    out = capsys.readouterr().out
    assert f"❌ Error processing {B}: Input/output error\n" in out
    assert_only_b_kept_its_old_analysis(archive, outcome, out)


def test_a_unit_whose_records_cannot_be_checked_fails_alone(
    archive, summarize, monkeypatch, capsys
):
    """The message of the error can quote a mail, so only its type and place are shown.

    id: ADR-0007
    """
    real, asked = pipeline.verify_analysis, []

    def fails_the_second_time(*args, **kwargs):
        asked.append(1)
        if len(asked) == 2:
            raise ValueError("Words of a private letter")
        return real(*args, **kwargs)

    monkeypatch.setattr(pipeline, "verify_analysis", fails_the_second_time)

    outcome = summarize()

    out = capsys.readouterr().out
    assert f"❌ Error processing {B}: ValueError at " in out
    assert "private letter" not in out
    assert_only_b_kept_its_old_analysis(archive, outcome, out)


def test_an_analysis_that_cannot_be_stored_fails_alone(
    archive, summarize, monkeypatch, capsys
):
    """id: ADR-0007"""
    fails_for(monkeypatch, store, "save", {B}, NO_SPACE)

    outcome = summarize()

    out = capsys.readouterr().out
    assert f"{B}: analysis.json not stored: No space left on device" in out
    assert_only_b_kept_its_old_analysis(archive, outcome, out)


def test_the_run_ends_when_the_archive_stores_nothing_any_more(
    archive, summarize, service, monkeypatch, capsys
):
    """Each further answer would be lost, and the model is what costs time.

    id: ADR-0007
    """
    fails_for(monkeypatch, store, "save", set(NAMES), NO_SPACE)

    outcome = summarize()

    assert outcome.failed == 3
    assert "did not store the analysis of 3 units in a row" in outcome.ended_because
    assert "No space left on device" in outcome.ended_because
    out = capsys.readouterr().out
    assert out.count("Analyzing:") == 3
    assert "Timeline written with 4 message(s)" in out


def test_a_summary_that_cannot_be_written_keeps_the_new_analysis(
    archive, summarize, settings_for, capsys
):
    """id: ADR-0007"""
    (archive / B / "unit_summary.md").mkdir()

    outcome = summarize()

    assert outcome == SummarizeOutcome(unrendered=1)
    assert set(gists(archive).values()) == {"a new gist"}
    out = capsys.readouterr().out
    assert f"{B}: the analysis is stored, but unit_summary.md was not written" in out
    assert "Run 'render' to write it." in out
    assert "Timeline written with 4 message(s)" in out


def test_a_unit_whose_corrections_break_still_reaches_the_timeline(
    archive, settings_for, service, monkeypatch, capsys
):
    """id: ADR-0007"""
    fails_for(monkeypatch, pipeline.review, "review_unit", {B}, ValueError("private"))

    outcome = process_mailbox_timeline(settings_for(archive))

    assert outcome == SummarizeOutcome()
    assert service.questions == []
    out = capsys.readouterr().out
    assert f"{B}: shown without its corrections: ValueError at " in out
    assert said(B) in timeline_text(archive)


def test_render_goes_on_after_a_unit_that_fails(
    archive, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    (archive / B / "unit_summary.md").mkdir()

    render_mailbox(settings_for(archive))

    assert all((archive / name / "unit_summary.md").is_file() for name in (A, C, D))
    out = capsys.readouterr().out
    assert f"❌ Error processing {B}: Is a directory\n" in out
    assert "Rendered 3 email summary file(s)" in out
    assert "1 unit(s) failed" in out
    assert said(B) in timeline_text(archive)


def test_reverify_goes_on_after_a_unit_that_fails(
    archive, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    for name in NAMES:
        stale = store.load(archive / name)
        events = tuple(replace(item, verified=False) for item in stale.events)
        store.save(archive / name, replace(stale, events=events))
    fails_for(monkeypatch, store, "save", {B}, NO_SPACE)

    rewritten = reverify_mailbox(settings_for(archive))

    assert rewritten == 3
    assert [store.load(archive / n).events[0].verified for n in NAMES] == [
        True,
        False,
        True,
        True,
    ]
    assert "3 file(s) rewritten, 0 already current, 0 skipped, 1 failed." in (
        capsys.readouterr().out
    )


def test_an_old_analysis_is_read_when_its_new_form_cannot_be_written(
    archive, monkeypatch, capsys
):
    """id: ADR-0007"""
    target = archive / B / "analysis.json"
    stored = json.loads(target.read_text(encoding="utf-8"))
    stored["schema_version"] -= 1
    target.write_text(json.dumps(stored), encoding="utf-8")
    fails_for(monkeypatch, store, "save", {B}, NO_SPACE)

    analysis = store.load(archive / B, archive_root=archive)

    assert analysis.events[0].description == said(B)
    assert "in its current form: No space left on device" in capsys.readouterr().out


def redo(root: Path, settings) -> tuple[int, dict]:
    return call(
        root, "POST", "/api/reanalyze/summarize", {"path": B}, settings=settings
    )


def test_redo_says_that_the_unit_kept_its_earlier_analysis(
    archive, settings_for, service, monkeypatch
):
    """id: ADR-0009"""
    fails_for(monkeypatch, store, "save", {B}, NO_SPACE)

    status, body = redo(archive, settings_for(archive))

    assert status == 500
    assert "An earlier analysis is unchanged" in body["error"]


def test_redo_says_that_the_summary_is_not_written(archive, settings_for, service):
    """id: ADR-0009"""
    (archive / B / "unit_summary.md").mkdir()

    status, body = redo(archive, settings_for(archive))

    assert status == 500
    assert "Run corpus render to write it." in body["error"]


def test_refile_says_that_the_knowledge_analysis_is_not_written(
    archive, settings_for, monkeypatch
):
    """id: ADR-0012"""
    fails_for(monkeypatch, store, "save", {B}, NO_SPACE)

    result = refile_unit(settings_for(archive), B, REGISTER_KNOWLEDGE)

    assert (result.register, result.summarized) == (REGISTER_KNOWLEDGE, False)
    assert "the knowledge analysis could not be written" in result.note


def test_redo_and_refile_say_that_the_stored_analysis_cannot_be_read(
    archive, settings_for, service
):
    """id: ADR-0009"""
    (archive / B / "analysis.json").write_text("{", encoding="utf-8")

    status, body = redo(archive, settings_for(archive))
    result = refile_unit(settings_for(archive), B, REGISTER_KNOWLEDGE)

    assert status == 500 and set(body) == {"error"}
    assert "Nothing was summarized." in body["error"]
    assert result.summarized is False
    assert "analysis.json of this unit could not be read" in result.note


def test_an_answer_that_is_no_json_is_not_printed(archive, summarize, service, capsys):
    """id: ADR-0007"""
    service.replies = [answer("Words of a private letter")]

    outcome = summarize()

    assert outcome.failed == 4
    out = capsys.readouterr().out
    assert "--show-output" in out
    assert "private letter" not in out


def test_an_archive_whose_conversations_cannot_be_read_ends_the_run_once(
    archive, summarize, service, monkeypatch, capsys
):
    """id: ADR-0007"""
    asked = []

    def broken(_storage):
        asked.append(1)
        raise ValueError("private")

    monkeypatch.setattr(pipeline, "conversation_members", broken)

    outcome = summarize()

    out = capsys.readouterr().out
    assert len(asked) == 1 and "Analyzing:" not in out
    assert "conversations of the archive could not be read" in outcome.ended_because
    assert "Timeline written with 4 message(s)" in out


@pytest.mark.parametrize(
    ("outcome", "words"),
    [
        (SummarizeOutcome(failed=2), "2 could not be summarized."),
        (SummarizeOutcome(unreadable=1), "1 could not be summarized."),
        (SummarizeOutcome(unrendered=1), "1 have an analysis and no unit_summary.md"),
    ],
)
def test_an_import_job_names_the_units_that_are_not_summarized(
    tmp_path, settings_for, import_folder, monkeypatch, outcome, words
):
    """id: ADR-2026-12-22-yzx"""
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline",
        lambda *a, **k: outcome,
    )
    root, source = tmp_path / "archive", tmp_path / "Scans"
    root.mkdir()
    source.mkdir()
    (source / "a.txt").write_text("Example text", encoding="utf-8")
    payload = {"kind": "files", "source": str(source), "process": True}

    job = ended_job(root, started_import(root, payload, settings_for(root)))

    assert job["state"] == "failed"
    assert f"1 unit was imported. {words}" in job["error"]


def test_an_error_of_the_analysis_shows_no_text_of_the_mail(
    archive, summarize, monkeypatch, capsys
):
    """id: ADR-0007"""

    def broken(*_args):
        raise ValueError("Words of a private letter")

    monkeypatch.setattr(pipeline.StructuredAnalyzer, "analyze", broken)

    assert summarize().failed == 4

    out = capsys.readouterr().out
    assert "ValueError" in out
    assert "private letter" not in out
