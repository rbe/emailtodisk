"""The owner changes the AI settings while ``corpus`` runs: the run ends there.

Each unit records which model answered. So no second model may answer in the
same run, and no unit after the change may count as failed.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.analysis.translator import translate_files
from email_to_disk.index.adjudicate import adjudicate, format_stats
from email_to_disk.llm.service_provider import AiServiceProvider
from email_to_disk.settings import LLMSettings, PipelineSettings

from .fixtures.ai_service import CLOUD_OPENAI, LOCAL_OLLAMA, FakeAiService, answer
from .test_index_adjudicate import corpus, opened


class _ChangedAfter(FakeAiService):
    """The switch of the cloud AI goes on after ``answers`` answers."""

    def __init__(self, reply: str, answers: int):
        super().__init__([answer(reply)])
        self._answers = answers

    def answer(self, question: dict, *, by_owner: bool, timeout: int) -> dict:
        reply = super().answer(question, by_owner=by_owner, timeout=timeout)
        if len(self.questions) == self._answers:
            self.in_use = CLOUD_OPENAI
        return reply


def _provider(service: FakeAiService) -> Callable[..., AiServiceProvider]:
    provider = AiServiceProvider(service, LOCAL_OLLAMA, LLMSettings())
    return lambda *a, **k: provider


def test_summarize_ends_and_says_why(tmp_path: Path, monkeypatch, capsys):
    """id: ADR-0001"""
    archive = corpus(tmp_path)
    # One question is the check before the run.
    service = _ChangedAfter('{"gist": "g", "events": []}', answers=1)
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider", _provider(service)
    )

    outcome = process_mailbox_timeline(
        PipelineSettings(output_dir=str(archive), force=True)
    )

    shown = capsys.readouterr().out
    assert "The AI settings changed during this run" in outcome.ended_because
    assert (outcome.failed, outcome.unrendered) == (0, 0)
    assert len(service.questions) == 1
    assert shown.count("Analyzing:") == 1, "the second unit was tried"
    assert "0 failed" in shown


def test_relate_ends_and_leaves_the_pair_undecided(tmp_path: Path):
    """id: ADR-0001"""
    service = FakeAiService([answer("{}")], in_use=CLOUD_OPENAI)
    provider = AiServiceProvider(service, LOCAL_OLLAMA, LLMSettings())
    conn = opened(corpus(tmp_path))
    try:
        stats = adjudicate(conn, provider, tmp_path)
    finally:
        conn.close()

    assert service.questions == []
    assert (stats.asked, stats.failed, stats.candidates_remaining) == (0, 0, 1)
    assert "The AI settings changed during this run" in format_stats(stats, None)


def test_translate_ends_and_counts_no_failure(tmp_path: Path, monkeypatch, capsys):
    """id: ADR-0001"""
    archive = corpus(tmp_path)
    for unit in archive.glob("*_100?"):
        (unit / "unit_summary.md").write_text("Ein Satz.\n", encoding="utf-8")
    service = _ChangedAfter("A sentence.", answers=1)
    monkeypatch.setattr(
        "email_to_disk.analysis.translator.create_provider", _provider(service)
    )

    results = translate_files(PipelineSettings(output_dir=str(archive)))

    assert results == []
    assert len(service.questions) == 1
    assert "The AI settings changed during this run" in capsys.readouterr().out
