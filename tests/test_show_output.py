"""``--show-output``: the model's own text on the terminal, for one run only.

What it prints is derived from the correspondence, so the flag lives on the
commands that call the model and nowhere else, an import refuses it when that
import will call no model, and config.json or the environment cannot turn it
on. Nothing it prints is written to a file.

Every provider here is a fake; nothing opens a socket.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.analysis.explain import explain_mailbox
from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.analysis.progress import SHOW_OUTPUT_NOTICE
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.cli import (
    COMMANDS,
    build_parser,
    run_export,
    run_import,
    run_import_chat,
    run_import_url,
    run_summarize,
)
from email_to_disk.llm.ollama import Completion
from email_to_disk.settings import PipelineSettings, build_overrides
from tests.test_analyzers import PROSE_OUTPUT, patch_provider, small_mailbox
from tests.test_call_progress import (
    BODY_SENTINEL,
    CountingProvider,
    quoting_the_body,
    sentinel_unit,
)
from tests.test_explain import ThinkingProvider

THINKING_SENTINEL = "SENTINEL-THINK-7731"

#: The commands that call the model and therefore carry the flag.
SHOWN_ON = {
    "summarize": [],
    "all": [],
    "import-imap": ["--process"],
    "import-files": ["--from", "/tmp/docs", "--process"],
    "import-chat": ["--from", "/tmp/chat", "--process"],
    "import-url": ["https://example.com/page", "--process"],
}


def _dests(command: str) -> set[str]:
    import argparse

    parser = build_parser()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            sub = action.choices[command]
            return {a.dest for a in sub._actions}
    raise AssertionError(command)


# ---------------------------------------------------------------------------
# Where the flag lives, and what may set it
# ---------------------------------------------------------------------------


def test_the_flag_parses_on_every_command_that_calls_the_model():
    """id: ADR-0010"""
    parser = build_parser()
    for command, extra in SHOWN_ON.items():
        assert (
            parser.parse_args([command, *extra, "--show-output"]).show_output is True
        ), command
        assert parser.parse_args([command, *extra]).show_output is None, command


def test_the_flag_is_nowhere_else():
    """On any other command it would parse and do nothing - the --only defect.

    id: ADR-0010
    """
    for command in (c.name for c in COMMANDS if c.name not in SHOWN_ON):
        assert "show_output" not in _dests(command), command


def test_the_command_line_sets_it_for_the_run():
    """id: ADR-0010"""
    args = build_parser().parse_args(["summarize", "--show-output"])
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides=build_overrides(args)
    )
    assert settings.show_output is True

    quiet = build_parser().parse_args(["summarize"])
    assert "show_output" not in build_overrides(quiet)


@pytest.mark.parametrize(
    "document",
    [
        pytest.param({"show_output": True}, id="top-level"),
        pytest.param({"analysis": {"show_output": True}}, id="analysis"),
        pytest.param({"llm": {"show_output": True}}, id="llm"),
    ],
)
def test_config_json_cannot_turn_it_on(tmp_path: Path, monkeypatch, capsys, document):
    """id: ADR-0010"""
    root = tmp_path / "mailbox"
    sentinel_unit(root)
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"output_dir": str(root), **document}), encoding="utf-8"
    )
    args = build_parser().parse_args(["summarize"])

    settings = PipelineSettings.resolve(
        config_file=config, env={}, overrides=build_overrides(args)
    )

    assert settings.show_output is False
    assert "unknown keys (ignored)" in capsys.readouterr().out
    patch_provider(monkeypatch, CountingProvider(structured=quoting_the_body))
    run_summarize(settings, args)
    out = capsys.readouterr().out
    assert BODY_SENTINEL not in out
    assert SHOW_OUTPUT_NOTICE not in out


def test_the_environment_cannot_turn_it_on(tmp_path: Path, capsys):
    """id: ADR-0010"""
    settings = PipelineSettings.resolve(
        config_file=None,
        env={"EMAIL_TO_DISK_SHOW_OUTPUT": "1"},
        overrides={"output_dir": str(tmp_path)},
    )
    assert settings.show_output is False
    assert "EMAIL_TO_DISK_SHOW_OUTPUT" in capsys.readouterr().out


def test_it_combines_with_remote():
    """Printing is local either way, and --remote means what it meant without it.

    id: ADR-0010
    """
    args = build_parser().parse_args(
        ["summarize", "--remote", "openai", "--show-output"]
    )
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides=build_overrides(args)
    )
    assert settings.show_output is True
    assert settings.llm.provider == "openai"
    assert settings.llm.allow_remote_providers is True


def test_the_hosted_provider_prints_the_same_way(tmp_path: Path, settings_for, capsys):
    """api.openai.com reports completion_tokens and no generation seconds: the
    line shows tokens without a rate, and the response is printed as received.

    id: ADR-0010
    """
    from unittest.mock import MagicMock, patch

    from email_to_disk.analysis.analyzers import StructuredAnalyzer
    from email_to_disk.llm.openai_provider import OpenAIProvider

    root = tmp_path / "mailbox"
    unit_dir = sentinel_unit(root)
    ctx = ArchiveStorage(root).load_unit(unit_dir)
    answer = json.dumps(quoting_the_body(""), ensure_ascii=False)
    response = MagicMock()
    response.read.return_value = json.dumps(
        {
            "choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
            "usage": {"completion_tokens": 77},
        }
    ).encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    provider = OpenAIProvider(model="gpt", api_key="k", timeout=5)

    with patch("email_to_disk.llm.omlx.urlopen", return_value=response):
        StructuredAnalyzer().analyze(
            ctx, provider, settings_for(root, show_output=True)
        )

    out = capsys.readouterr().out
    assert "   chunk 1/1 · 77 tokens · " in out and "tok/s" not in out
    assert f"\n{answer}\n" in out


# ---------------------------------------------------------------------------
# What it prints on summarize
# ---------------------------------------------------------------------------


def test_reasoning_then_response_are_printed_only_with_the_flag(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    root = tmp_path / "mailbox"
    sentinel_unit(root)
    provider = CountingProvider(
        structured=quoting_the_body, thinking=f"Weighing {THINKING_SENTINEL}"
    )

    patch_provider(monkeypatch, provider)
    process_mailbox_timeline(settings_for(root))
    quiet = capsys.readouterr().out

    patch_provider(monkeypatch, provider)
    process_mailbox_timeline(settings_for(root, force=True, show_output=True))
    shown = capsys.readouterr().out

    for text in (
        BODY_SENTINEL,
        THINKING_SENTINEL,
        SHOW_OUTPUT_NOTICE,
        "model response",
    ):
        assert text not in quiet, text
    assert shown.count(SHOW_OUTPUT_NOTICE) == 1
    assert shown.index(SHOW_OUTPUT_NOTICE) < shown.index("Analyzing:")
    reasoning = shown.index("--- model reasoning, chunk 1/1")
    response = shown.index("--- model response, chunk 1/1")
    assert reasoning < shown.index(THINKING_SENTINEL) < response
    assert shown.index("   chunk 1/1 · 812 tokens") < reasoning, (
        "after the progress line"
    )
    # Exactly the text the provider recorded, unclipped - not a re-serialised dict.
    assert f"\n{provider.last_response_text}\n" in shown
    assert BODY_SENTINEL in provider.last_response_text


def test_no_reasoning_label_when_the_backend_sent_none(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    root = tmp_path / "mailbox"
    sentinel_unit(root)
    patch_provider(monkeypatch, CountingProvider(structured=quoting_the_body))

    process_mailbox_timeline(settings_for(root, show_output=True))

    out = capsys.readouterr().out
    assert "model reasoning" not in out
    assert "--- model response, chunk 1/1" in out
    assert "--- end of model output, chunk 1/1 ---" in out


def test_the_raw_text_is_printed_as_received_and_unclipped(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """Formatting the parse discards (key order, spacing) survives, and a long
    answer is not cut the way the truncation error cuts one.

    id: ADR-0010
    """
    root = tmp_path / "mailbox"
    sentinel_unit(root)
    raw = '{"gist":   "' + ("lang " * 1200) + '",\n "language": "German", "events": [],'
    raw += ' "participants": [], "action_items": []}'

    class RawProvider(CountingProvider):
        def generate_structured(self, prompt, system_prompt="", schema=None):
            self.structured_prompts.append(prompt)
            self._record(raw)
            return json.loads(raw)

    patch_provider(monkeypatch, RawProvider())
    process_mailbox_timeline(settings_for(root, show_output=True))

    out = capsys.readouterr().out
    assert len(raw) > 6000
    assert f"\n{raw}\n" in out
    assert f"({len(raw)} characters)" in out


def test_the_prose_strategy_prints_its_answer(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    root = small_mailbox(tmp_path)
    patch_provider(monkeypatch, CountingProvider(text=PROSE_OUTPUT))

    process_mailbox_timeline(
        settings_for(root, show_output=True, **{"analysis.strategy": "prose"})
    )

    out = capsys.readouterr().out
    assert "--- model response, chunk 1/1" in out
    assert PROSE_OUTPUT in out


def test_nothing_it_prints_is_written(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    root = tmp_path / "mailbox"
    sentinel_unit(root)
    patch_provider(
        monkeypatch,
        CountingProvider(structured=quoting_the_body, thinking=THINKING_SENTINEL),
    )

    process_mailbox_timeline(settings_for(root, show_output=True))

    assert THINKING_SENTINEL in capsys.readouterr().out
    for path in root.rglob("*"):
        if path.is_file():
            assert THINKING_SENTINEL not in path.read_text(
                encoding="utf-8", errors="ignore"
            ), path
            assert "model response" not in path.read_text(
                encoding="utf-8", errors="ignore"
            ), path


# ---------------------------------------------------------------------------
# Import commands: only with --process, and the --process path prints too
# ---------------------------------------------------------------------------


def test_import_imap_refuses_it_without_process_before_any_imap(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""

    def boom(_settings):
        raise AssertionError("the refusal must come before IMAP")

    monkeypatch.setattr("email_to_disk.cli.export_emails", boom)
    run_export(
        settings_for(tmp_path),
        build_parser().parse_args(["import-imap", "--show-output"]),
    )
    assert "--show-output needs --process" in capsys.readouterr().out


def test_import_files_refuses_it_without_process_before_any_write(
    tmp_path: Path, settings_for, capsys
):
    """id: ADR-0010"""
    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.txt").write_text("hours", encoding="utf-8")
    archive = tmp_path / "archive"

    run_import(
        settings_for(archive),
        build_parser().parse_args(
            ["import-files", "--from", str(source), "--show-output"]
        ),
    )

    assert "--show-output needs --process" in capsys.readouterr().out
    assert not archive.exists() or not ArchiveStorage(archive).list_unit_dirs()


def test_import_chat_refuses_it_without_process_before_any_write(
    tmp_path: Path, settings_for, capsys
):
    """id: ADR-0010"""
    source = tmp_path / "chat"
    source.mkdir()
    (source / "_chat.txt").write_text(
        "[12.03.2024, 09:00:00] Anna: hallo", encoding="utf-8"
    )
    archive = tmp_path / "archive"

    run_import_chat(
        settings_for(archive),
        build_parser().parse_args(
            ["import-chat", "--from", str(source), "--show-output"]
        ),
    )

    assert "--show-output needs --process" in capsys.readouterr().out
    assert not archive.exists() or not ArchiveStorage(archive).list_unit_dirs()


def test_import_url_refuses_it_without_process_before_any_fetch(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""

    def boom(*_a, **_k):
        raise AssertionError("the refusal must come before the GET")

    monkeypatch.setattr("email_to_disk.acquire.import_url.run_url_import", boom)
    run_import_url(
        settings_for(tmp_path),
        build_parser().parse_args(
            ["import-url", "https://example.com/page", "--show-output"]
        ),
    )
    assert "--show-output needs --process" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["import-files", "--from", "SOURCE"], id="import-files"),
        pytest.param(["import-url", "https://example.com/page"], id="import-url"),
    ],
)
def test_a_knowledge_import_refuses_it_because_no_model_is_called(
    tmp_path: Path, settings_for, monkeypatch, capsys, argv
):
    """id: ADR-0010"""
    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.txt").write_text("hours", encoding="utf-8")

    def boom(*_a, **_k):
        raise AssertionError("the refusal must come before the GET")

    monkeypatch.setattr("email_to_disk.acquire.import_url.run_url_import", boom)
    argv = [str(source) if part == "SOURCE" else part for part in argv]
    args = build_parser().parse_args(
        [*argv, "--knowledge", "--process", "--show-output"]
    )
    archive = tmp_path / "archive"
    (run_import if argv[0] == "import-files" else run_import_url)(
        settings_for(archive), args
    )

    assert "--show-output and --knowledge cannot be combined" in capsys.readouterr().out
    assert not archive.exists() or not ArchiveStorage(archive).list_unit_dirs()


def test_import_process_prints_the_model_output_too(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """import-* --process reaches the analyzers through acquire/process.py.

    id: ADR-0010
    """
    source = tmp_path / "docs"
    source.mkdir()
    (source / "letter.txt").write_text(
        f"Bitte zahle bis Freitag. Referenz {BODY_SENTINEL}.", encoding="utf-8"
    )
    provider = CountingProvider(structured=quoting_the_body, thinking=THINKING_SENTINEL)
    patch_provider(monkeypatch, provider)
    args = build_parser().parse_args(
        ["import-files", "--from", str(source), "--process", "--show-output"]
    )

    run_import(settings_for(tmp_path / "archive", **build_overrides(args)), args)

    out = capsys.readouterr().out
    assert provider.structured_prompts, "the model was never called"
    assert out.count(SHOW_OUTPUT_NOTICE) == 1
    assert "   chunk 1/" in out
    assert THINKING_SENTINEL in out
    assert provider.last_response_text in out


# ---------------------------------------------------------------------------
# With --explain: the reasoning each trace captures
# ---------------------------------------------------------------------------


def _install_explain(monkeypatch, provider) -> None:
    monkeypatch.setattr(
        "email_to_disk.analysis.explain.create_provider", lambda *a, **k: provider
    )


def test_explain_prints_what_each_trace_captured_only_with_the_flag(
    synthetic_mailbox: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    provider = ThinkingProvider(thinking=f"Is this an appointment? {THINKING_SENTINEL}")

    _install_explain(monkeypatch, provider)
    explain_mailbox(settings_for(synthetic_mailbox), 1)
    quiet = capsys.readouterr().out

    _install_explain(monkeypatch, provider)
    explain_mailbox(settings_for(synthetic_mailbox, show_output=True), 1)
    shown = capsys.readouterr().out

    assert THINKING_SENTINEL not in quiet and SHOW_OUTPUT_NOTICE not in quiet
    assert shown.count(SHOW_OUTPUT_NOTICE) == 1
    assert shown.index("--- model reasoning, chunk 1/") < shown.index(THINKING_SENTINEL)
    assert shown.index(THINKING_SENTINEL) < shown.index("--- model response, chunk 1/")
    assert '{"events": []}' in shown


def test_explain_shows_an_answer_that_was_filed_as_reasoning(
    synthetic_mailbox: Path, settings_for, monkeypatch, capsys
):
    """oMLX has no separate field, so explain files the content as reasoning;
    the flag prints the trace as captured rather than second-guessing it.

    id: ADR-0010
    """

    class InContent(ThinkingProvider):
        def generate_explained(self, prompt, system_prompt=""):
            super().generate_explained(prompt, system_prompt)
            return Completion(text="", thinking=THINKING_SENTINEL, done_reason="stop")

    _install_explain(monkeypatch, InContent())
    explain_mailbox(settings_for(synthetic_mailbox, show_output=True), 1)

    out = capsys.readouterr().out
    reasoning = out.index("--- model reasoning, chunk 1/")
    response = out.index("--- model response, chunk 1/")
    assert reasoning < out.index(THINKING_SENTINEL) < response
    assert out[response:].split("\n", 1)[0].endswith("(0 characters) ---")


def test_summarize_explain_show_output_reaches_explain_through_the_cli(
    synthetic_mailbox: Path, monkeypatch, capsys
):
    """id: ADR-0010"""
    provider = ThinkingProvider(thinking=THINKING_SENTINEL)
    _install_explain(monkeypatch, provider)
    args = build_parser().parse_args(
        [
            "summarize",
            "--archive-dir",
            str(synthetic_mailbox),
            "--explain",
            "1",
            "--show-output",
        ]
    )
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides=build_overrides(args)
    )

    run_summarize(settings, args)

    assert THINKING_SENTINEL in capsys.readouterr().out
