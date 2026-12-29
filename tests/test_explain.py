"""Tests for ``summarize --explain``.

The load-bearing property is negative: an explain run must not write, move or
destroy anything an ordinary run produced. It is meant to be pointed at a real
archive mid-project, so "it only adds explain artifacts" has to be a test
rather than an intention.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.analysis.explain import MAX_EXPLAIN, explain_mailbox
from email_to_disk.llm.completion import Completion
from email_to_disk.archive.storage import (
    ANALYSIS_FILENAME,
    ArchiveStorage,
    EXPLAIN_FILENAME,
    EXPLAIN_RECORD_FILENAME,
)
from tests.fixtures import MailboxSpec, build_mailbox


class ThinkingProvider:
    """Records what it was asked, answers with a fixed trace."""

    def __init__(
        self,
        thinking: str = "Step 1. Is this an appointment?",
        done_reason: str = "stop",
    ):
        self.thinking = thinking
        self.done_reason = done_reason
        self.prompts: list[str] = []
        self.systems: list[str] = []
        self.structured_calls = 0

    def check_health(self) -> None:
        return None

    def generate_explained(self, prompt: str, system_prompt: str = "") -> Completion:
        self.prompts.append(prompt)
        self.systems.append(system_prompt)
        return Completion(
            text='{"events": []}', thinking=self.thinking, done_reason=self.done_reason
        )

    def generate_structured(self, *a, **k):
        self.structured_calls += 1
        raise AssertionError("explain must never run the production extraction path")

    def generate(self, *a, **k):
        raise AssertionError("explain must never run the production extraction path")


class NoThinkingProvider(ThinkingProvider):
    def generate_explained(self, prompt: str, system_prompt: str = "") -> Completion:
        raise NotImplementedError("StubProvider does not expose a thinking channel")


@pytest.fixture
def mailbox(tmp_path: Path) -> Path:
    return build_mailbox(tmp_path / "mailbox", MailboxSpec())


def _install(monkeypatch, provider) -> None:
    monkeypatch.setattr(
        "email_to_disk.analysis.explain.create_provider", lambda *a, **k: provider
    )


def _first_unit(mailbox: Path) -> Path:
    return ArchiveStorage(mailbox).list_unit_dirs()[0]


def _expected_explain_files(mailbox: Path, limit: int) -> set[Path]:
    files = {mailbox / EXPLAIN_FILENAME}
    for unit_dir in ArchiveStorage(mailbox).list_unit_dirs()[:limit]:
        files.add(unit_dir / EXPLAIN_FILENAME)
        files.add(unit_dir / EXPLAIN_RECORD_FILENAME)
    return files


def test_writes_a_report_and_records_the_reasoning(
    mailbox, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    provider = ThinkingProvider(
        thinking="I considered 'appointment' and chose 'other'."
    )
    _install(monkeypatch, provider)

    assert explain_mailbox(settings_for(mailbox), 2) == 0

    report = (mailbox / EXPLAIN_FILENAME).read_text(encoding="utf-8")
    assert "I considered 'appointment' and chose 'other'." in report
    assert provider.prompts, "the model was never asked anything"


def test_writes_nothing_else_at_all(mailbox, settings_for, monkeypatch):
    """The property that makes this safe to point at a real archive.

    id: ADR-0007
    """
    before = {
        path: path.read_bytes() for path in sorted(mailbox.rglob("*")) if path.is_file()
    }
    _install(monkeypatch, ThinkingProvider())

    explain_mailbox(settings_for(mailbox), 3)

    after = {
        path: path.read_bytes() for path in sorted(mailbox.rglob("*")) if path.is_file()
    }
    new_files = set(after) - set(before)
    assert new_files == _expected_explain_files(mailbox, 3)
    for path, content in before.items():
        assert after[path] == content, f"{path} was modified by an explain run"
    assert not list(mailbox.rglob("analysis.json"))
    assert not list(mailbox.rglob("unit_summary.md"))
    assert not (mailbox / "MASTER_TIMELINE.md").exists()


def test_a_trace_lands_beside_the_unit_and_at_the_root(
    mailbox, settings_for, monkeypatch
):
    """The JSON is the record; both Markdown files are renderings of it.

    id: ADR-0007
    """
    thinking = "I considered 'appointment' and chose 'other'."
    _install(monkeypatch, ThinkingProvider(thinking=thinking))

    explain_mailbox(settings_for(mailbox), 1)

    unit = _first_unit(mailbox)
    record = json.loads((unit / EXPLAIN_RECORD_FILENAME).read_text(encoding="utf-8"))
    beside = (unit / EXPLAIN_FILENAME).read_text(encoding="utf-8")
    root = (mailbox / EXPLAIN_FILENAME).read_text(encoding="utf-8")

    assert record["schema_version"] == 1
    assert record["prompt_text"]
    assert record["prompt_id"]
    assert record["chunks"][0]["thinking"] == thinking
    assert thinking in beside
    assert record["prompt_text"] in beside
    assert thinking in root
    assert record["prompt_id"] in root
    assert "grammar" in beside and "OFF" in beside


def test_explain_artifacts_are_excluded_from_analysis_inputs():
    """id: ADR-0007"""
    from email_to_disk.archive.storage import (
        ANALYSIS_OUTPUT_NAMES,
        is_generated_markdown,
    )

    assert EXPLAIN_FILENAME in ANALYSIS_OUTPUT_NAMES
    assert EXPLAIN_RECORD_FILENAME in ANALYSIS_OUTPUT_NAMES
    assert is_generated_markdown(EXPLAIN_FILENAME) is True


def test_sends_the_same_system_prompt_the_analyzer_sends(
    mailbox, settings_for, monkeypatch
):
    """id: ADR-0007"""
    from email_to_disk.analysis.analyzers.structured import SYSTEM_PROMPT

    provider = ThinkingProvider()
    _install(monkeypatch, provider)

    explain_mailbox(settings_for(mailbox), 1)

    assert provider.systems
    assert set(provider.systems) == {SYSTEM_PROMPT}


def test_limit_is_capped(mailbox, settings_for, monkeypatch, capsys):
    """id: ADR-0007"""
    provider = ThinkingProvider()
    _install(monkeypatch, provider)

    assert explain_mailbox(settings_for(mailbox), MAX_EXPLAIN + 1) == 2

    assert not provider.prompts, (
        "the cap must be checked before any inference is paid for"
    )
    assert not list(mailbox.rglob(EXPLAIN_FILENAME))
    assert not list(mailbox.rglob(EXPLAIN_RECORD_FILENAME))
    assert str(MAX_EXPLAIN) in capsys.readouterr().out


@pytest.mark.parametrize("limit", [0, -1])
def test_limit_must_be_positive(mailbox, settings_for, monkeypatch, limit):
    """id: ADR-0007"""
    provider = ThinkingProvider()
    _install(monkeypatch, provider)

    assert explain_mailbox(settings_for(mailbox), limit) == 2
    assert not provider.prompts


def test_traces_at_most_the_requested_number_of_messages(
    mailbox, settings_for, monkeypatch
):
    """id: ADR-0007"""
    provider = ThinkingProvider()
    _install(monkeypatch, provider)

    explain_mailbox(settings_for(mailbox), 1)

    report = (mailbox / EXPLAIN_FILENAME).read_text(encoding="utf-8")
    assert report.count("\n## ") == 1


def test_a_truncated_trace_is_marked_as_incomplete(mailbox, settings_for, monkeypatch):
    """Reasoning cut mid-sentence invites a conclusion the model had not reached.

    id: ADR-0007
    """
    _install(monkeypatch, ThinkingProvider(done_reason="length"))

    explain_mailbox(settings_for(mailbox), 1)

    assert "Truncated" in (mailbox / EXPLAIN_FILENAME).read_text(encoding="utf-8")


def test_a_provider_without_a_thinking_channel_stops_immediately(
    mailbox, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    _install(monkeypatch, NoThinkingProvider())

    assert explain_mailbox(settings_for(mailbox), 5) == 1

    assert "thinking channel" in capsys.readouterr().out
    assert not list(mailbox.rglob(EXPLAIN_FILENAME))
    assert not list(mailbox.rglob(EXPLAIN_RECORD_FILENAME))


def test_warns_when_the_token_budget_cannot_finish_inside_the_timeout(
    mailbox, settings_for, monkeypatch, capsys
):
    """Raising num_predict without the timeout moves the failure from truncation
    to timeout, and charges the full wall clock before it happens.

    id: ADR-0007
    """
    _install(monkeypatch, ThinkingProvider())
    settings = settings_for(mailbox, **{"llm.num_predict": 12288, "llm.timeout": 600})

    explain_mailbox(settings, 1)

    out = capsys.readouterr().out
    assert "12288" in out and "600s" in out
    assert "--timeout" in out


def test_no_warning_when_the_budget_fits(mailbox, settings_for, monkeypatch, capsys):
    """id: ADR-0007"""
    _install(monkeypatch, ThinkingProvider())
    settings = settings_for(mailbox, **{"llm.num_predict": 4096, "llm.timeout": 600})

    explain_mailbox(settings, 1)

    assert "⚠️" not in capsys.readouterr().out


def test_progress_is_printed_before_each_chunk_not_after(
    mailbox, settings_for, monkeypatch, capsys
):
    """A chunk can hold the terminal for ten minutes; silence reads as a hang.

    id: ADR-0007
    """
    announced: list[str] = []

    class Announcing(ThinkingProvider):
        def generate_explained(self, prompt, system_prompt=""):
            announced.append(capsys.readouterr().out)
            return super().generate_explained(prompt, system_prompt)

    _install(monkeypatch, Announcing())
    explain_mailbox(settings_for(mailbox), 1)

    assert announced, "the provider was never called"
    assert any("asking about" in seen for seen in announced), (
        "nothing was printed before the call that blocks"
    )


def test_the_report_states_what_it_does_not_observe(mailbox, settings_for, monkeypatch):
    """The grammar-off caveat must reach whoever reads the file, not just the source.

    id: ADR-0007
    """
    _install(monkeypatch, ThinkingProvider())

    explain_mailbox(settings_for(mailbox), 1)

    report = (mailbox / EXPLAIN_FILENAME).read_text(encoding="utf-8")
    assert "grammar" in report and "OFF" in report


def test_a_trace_beside_a_different_prompt_is_marked_stale(
    mailbox, settings_for, monkeypatch
):
    """The comparison is already on disk; the caption has to read it.

    id: ADR-0007
    """
    unit = _first_unit(mailbox)
    analysis = unit / ANALYSIS_FILENAME
    analysis.write_text(
        json.dumps({"prompt_hash": "not-the-explain-prompt"}), encoding="utf-8"
    )
    before = analysis.read_bytes()
    _install(monkeypatch, ThinkingProvider())

    explain_mailbox(settings_for(mailbox), 1)

    assert analysis.read_bytes() == before, "explain must not rewrite analysis.json"
    record = json.loads((unit / EXPLAIN_RECORD_FILENAME).read_text(encoding="utf-8"))
    beside = (unit / EXPLAIN_FILENAME).read_text(encoding="utf-8")
    root = (mailbox / EXPLAIN_FILENAME).read_text(encoding="utf-8")
    assert record["analysis_prompt_hash"] == "not-the-explain-prompt"
    assert record["prompt_id"] != "not-the-explain-prompt"
    assert "different prompts" in beside
    assert "not-the-explain-prompt" in beside
    assert "different prompts" in root


def test_a_matching_analysis_is_not_marked_stale(mailbox, settings_for, monkeypatch):
    """id: ADR-0007"""
    from email_to_disk.analysis.analyzers.structured import system_prompt_for
    from email_to_disk.analysis.prompts import prompt_id

    settings = settings_for(mailbox)
    prompt = system_prompt_for(settings)
    matching = prompt_id(
        prompt, settings.analysis.prompt_dir or None, settings=settings
    )
    unit = _first_unit(mailbox)
    (unit / ANALYSIS_FILENAME).write_text(
        json.dumps({"prompt_hash": matching}), encoding="utf-8"
    )
    _install(monkeypatch, ThinkingProvider())

    explain_mailbox(settings, 1)

    beside = (unit / EXPLAIN_FILENAME).read_text(encoding="utf-8")
    assert "different prompts" not in beside
