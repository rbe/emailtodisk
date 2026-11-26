"""One content-free progress line per model call (``analysis/progress.py``).

The line exists so a long unit is visibly alive between its start and end
lines. What it must never do is carry text: model output is derived from the
correspondence, and the line is printed by default. And it must not change a
result - not what is sent, not what is stored, not ``prompt_id``.

Every provider here is a fake or a real one with ``urlopen`` patched; nothing
opens a socket.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

from email_to_disk.analysis.analyzers import ProseAnalyzer, StructuredAnalyzer
from email_to_disk.analysis.analyzers.structured import chunk_prompts, system_prompt_for
from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.analysis.progress import CallProgress, output_block, progress_line
from email_to_disk.analysis.prompts import prompt_id
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.llm.base import BaseLLMProvider
from email_to_disk.llm.ollama import OllamaProvider
from email_to_disk.llm.omlx import OMLXProvider
from email_to_disk.llm.openai_provider import OpenAIProvider
from tests.test_analyzers import (
    PROSE_OUTPUT,
    FakeProvider,
    large_document_context,
    marker_echo,
    patch_provider,
    small_mailbox,
)

LINE = re.compile(
    r"^   chunk (\d+)/(\d+)(?: · (\d+) tokens)?(?: · ([\d.]+) tok/s)? · ([\d.]+)s$",
    re.MULTILINE,
)

BODY_SENTINEL = "SENTINEL-BODY-5521"

EMPTY_EXTRACTION = {
    "language": "German",
    "gist": "",
    "participants": [],
    "events": [],
    "action_items": [],
}


class CountingProvider(FakeProvider):
    """A fake that keeps the counters a real provider keeps after each response.

    ``raw`` is the text the fake "received"; the payload it returns is parsed
    from it, as a real provider parses its response field.
    """

    def __init__(
        self, *, tokens: int = 812, seconds: float = 41.0, thinking: str = "", **kwargs
    ):
        super().__init__(**kwargs)
        self.tokens = tokens
        self.seconds = seconds
        self.thinking = thinking
        self.last_completion_tokens = 0
        self.last_generation_seconds = 0.0
        self.last_response_text = ""
        self.last_thinking_text = ""

    def generate_structured(
        self, prompt: str, system_prompt: str = "", schema=None
    ) -> dict:
        payload = super().generate_structured(prompt, system_prompt, schema)
        self._record(json.dumps(payload, ensure_ascii=False))
        return payload

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        text = super().generate(prompt, system_prompt)
        self._record(text)
        return text

    def _record(self, raw: str) -> None:
        self.last_completion_tokens = self.tokens
        self.last_generation_seconds = self.seconds
        self.last_response_text = raw
        self.last_thinking_text = self.thinking


def quoting_the_body(prompt: str) -> dict:
    """A well-behaved model that quotes the sentinel the body holds."""
    return {
        **EMPTY_EXTRACTION,
        "gist": f"Erwaehnt {BODY_SENTINEL}.",
        "events": [
            {
                "date": "2024-02-01",
                "precision": "day",
                "kind": "payment",
                "subtype": "",
                "description": f"Zahlung {BODY_SENTINEL}",
                "actors": ["Anna"],
                "source": {"file": "message_body.txt", "quote": BODY_SENTINEL},
                "confidence": 0.9,
            }
        ],
    }


def sentinel_unit(root: Path) -> Path:
    """One unit whose BODY holds the sentinel; the folder name and subject do not."""
    unit_dir = root / "2024-02" / "2024-02-01_0930_Rueckfrage_1001"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text(
        f"Hallo Ralf,\n\nbitte zahle bis Freitag. Referenz {BODY_SENTINEL}.\n\nAnna",
        encoding="utf-8",
    )
    return unit_dir


def lines(out: str) -> list[tuple[int, int, str | None, str | None, str]]:
    """``(i, n, tokens, rate, wall)`` per progress line; None for an absent part."""
    return [
        (int(i), int(n), tokens or None, rate or None, wall)
        for i, n, tokens, rate, wall in LINE.findall(out)
    ]


# ---------------------------------------------------------------------------
# The line itself
# ---------------------------------------------------------------------------


def test_the_line_names_counts_rate_and_wall_seconds():
    """id: ADR-0007"""
    line = progress_line(2, 5, tokens=812, generation_seconds=41.0, wall_seconds=41.23)
    assert line == "   chunk 2/5 · 812 tokens · 19.8 tok/s · 41.2s"


def test_no_rate_without_generation_seconds_from_the_backend():
    """A rate off the wall clock charges a cold load to decoding, so none at all.

    id: ADR-0007
    """
    line = progress_line(1, 1, tokens=812, generation_seconds=0.0, wall_seconds=46.0)
    assert line == "   chunk 1/1 · 812 tokens · 46.0s"
    assert "tok/s" not in line


def test_no_tokens_and_no_rate_when_the_backend_reported_no_tokens():
    """id: ADR-0007"""
    line = progress_line(3, 4, tokens=0, generation_seconds=12.0, wall_seconds=1.5)
    assert line == "   chunk 3/4 · 1.5s"


def test_a_provider_without_counters_still_gets_the_wall_seconds(capsys):
    """id: ADR-0007"""
    progress = CallProgress(1)
    with progress.call(object()):
        pass
    out = capsys.readouterr().out
    assert lines(out) and lines(out)[0][:4] == (1, 1, None, None)


def test_a_call_that_raises_prints_no_line(capsys):
    """The unit's error line reports it; counters would describe an earlier call.

    id: ADR-0007
    """
    progress = CallProgress(2)
    try:
        with progress.call(CountingProvider()):
            raise RuntimeError("model fell over")
    except RuntimeError:
        pass
    assert lines(capsys.readouterr().out) == []
    assert progress.done == 0


def test_the_output_block_says_when_a_provider_keeps_no_copy():
    """id: ADR-0007"""
    block = output_block(1, 1, response=None)
    assert "keeps no copy" in block
    assert "model response" not in block


# ---------------------------------------------------------------------------
# Through the analyzers and the pipeline
# ---------------------------------------------------------------------------


def test_one_line_per_call_numbered_across_every_source_file(
    synthetic_mailbox: Path, settings_for, capsys
):
    """id: ADR-0007"""
    ctx, _ = large_document_context(synthetic_mailbox)
    settings = settings_for(synthetic_mailbox)
    provider = CountingProvider(structured=marker_echo)
    planned = sum(len(prompts) for _, prompts in chunk_prompts(ctx, settings))
    sources = [name for name, prompts in chunk_prompts(ctx, settings) if prompts]

    StructuredAnalyzer().analyze(ctx, provider, settings)

    found = lines(capsys.readouterr().out)
    calls = len(provider.structured_prompts)
    assert len(sources) > 1, (
        "the fixture must spread its chunks over more than one file"
    )
    assert calls > 1 and calls == planned
    assert [i for i, *_ in found] == list(range(1, calls + 1)), (
        "one line per call, in order"
    )
    assert {n for _, n, *_ in found} == {planned}
    assert all(tokens == "812" and rate == "19.8" for _, _, tokens, rate, _ in found)


def test_the_prose_strategy_reports_its_one_call(tmp_path: Path, settings_for, capsys):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)
    unit_dir = ArchiveStorage(root).list_unit_dirs()[0]
    ctx = ArchiveStorage(root).load_unit(unit_dir)

    ProseAnalyzer().analyze(
        ctx, CountingProvider(text=PROSE_OUTPUT), settings_for(root)
    )

    assert [(i, n) for i, n, *_ in lines(capsys.readouterr().out)] == [(1, 1)]


def test_the_rate_is_omitted_when_the_provider_reported_no_generation_seconds(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)
    patch_provider(monkeypatch, CountingProvider(tokens=812, seconds=0.0))

    process_mailbox_timeline(settings_for(root))

    found = lines(capsys.readouterr().out)
    assert found and all(
        tokens == "812" and rate is None for _, _, tokens, rate, _ in found
    )


def test_no_text_from_the_message_or_the_model_without_show_output(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = tmp_path / "mailbox"
    sentinel_unit(root)
    provider = CountingProvider(
        structured=quoting_the_body, thinking=f"I saw {BODY_SENTINEL}"
    )
    patch_provider(monkeypatch, provider)

    process_mailbox_timeline(settings_for(root))

    out = capsys.readouterr().out
    assert (
        provider.structured_prompts and BODY_SENTINEL in provider.structured_prompts[0]
    )
    assert provider.last_response_text and BODY_SENTINEL in provider.last_response_text
    assert lines(out), "the progress line was not printed"
    assert BODY_SENTINEL not in out
    assert "model response" not in out and "model reasoning" not in out


def test_the_lines_change_nothing_sent_stored_or_hashed(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """Same unit, same fake model, once quiet and once with --show-output: the
    prompts, every file written and the prompt id must be byte-identical.

    id: ADR-0007
    """
    monkeypatch.setattr(
        "email_to_disk.archive.timestamps.now", lambda: "2026-10-04T12:00:00"
    )
    root = tmp_path / "mailbox"
    sentinel_unit(root)

    def run(show_output: bool) -> tuple[list[str], dict[str, bytes], str]:
        provider = CountingProvider(structured=quoting_the_body, thinking="weighing")
        patch_provider(monkeypatch, provider)
        settings = settings_for(root, force=True, show_output=show_output)
        process_mailbox_timeline(settings)
        written = {
            str(path.relative_to(root)): path.read_bytes()
            for path in sorted(root.rglob("*"))
            if path.is_file()
        }
        return (
            provider.structured_prompts,
            written,
            prompt_id(system_prompt_for(settings), None, settings=settings),
        )

    quiet = run(False)
    capsys.readouterr()
    shown = run(True)

    assert BODY_SENTINEL in capsys.readouterr().out, (
        "the second run did not show output"
    )
    assert quiet[0] == shown[0], "what is sent to the model changed"
    assert quiet[1] == shown[1], "what is written changed"
    assert quiet[2] == shown[2], "prompt_id changed"
    stored = json.loads(
        quiet[1]["2024-02/2024-02-01_0930_Rueckfrage_1001/analysis.json"]
    )
    assert stored["prompt_hash"] == quiet[2]


def test_a_knowledge_unit_prints_no_progress_line(tmp_path: Path, settings_for, capsys):
    """id: ADR-0007"""
    from email_to_disk.cli import build_parser, run_import

    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.txt").write_text(
        "Opening hours eight to sixteen.", encoding="utf-8"
    )
    args = build_parser().parse_args(
        ["import-files", "--from", str(source), "--knowledge", "--process"]
    )

    run_import(settings_for(tmp_path / "archive"), args)

    out = capsys.readouterr().out
    assert "Filing knowledge" in out
    assert lines(out) == []


# ---------------------------------------------------------------------------
# Where the counters and the text come from: each provider's _post
# ---------------------------------------------------------------------------


def _ok(payload: dict) -> MagicMock:
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def test_the_base_class_defaults_to_no_text():
    """id: ADR-0007"""
    assert BaseLLMProvider.last_response_text == ""
    assert BaseLLMProvider.last_thinking_text == ""


def test_ollama_records_the_response_it_parsed_and_its_thinking_field():
    """id: ADR-0007"""
    provider = OllamaProvider(model="m", host="http://localhost:11434", timeout=5)
    raw = '{"language": "de",   "events": []}'
    with patch("email_to_disk.llm.ollama.urlopen") as urlopen:
        urlopen.return_value = _ok(
            {
                "response": f"  {raw}\n",
                "thinking": "first the dates",
                "done_reason": "stop",
                "eval_count": 400,
                "eval_duration": 20_000_000_000,
            }
        )
        assert provider.generate_structured(
            "u", schema={"type": "object"}
        ) == json.loads(raw)

    assert provider.last_response_text == raw
    assert provider.last_thinking_text == "first the dates"
    assert provider.last_completion_tokens == 400
    assert provider.last_generation_seconds == 20.0


def test_omlx_records_content_and_reasoning_content():
    """id: ADR-0007"""
    provider = OMLXProvider(
        model="m", host="http://localhost:8000/v1", timeout=5, api_key="k"
    )
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(
            {
                "choices": [
                    {
                        "message": {"content": '{"a": 1}', "reasoning_content": "hm"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"completion_tokens": 9, "total_time": 0.5},
            }
        )
        provider.generate_structured("u", schema={"type": "object"})

    assert provider.last_response_text == '{"a": 1}'
    assert provider.last_thinking_text == "hm"
    assert provider.last_completion_tokens == 9
    assert provider.last_generation_seconds == 0.5


def test_the_hosted_provider_inherits_the_recording_but_reports_no_seconds():
    """api.openai.com sends completion_tokens but no total_time, so no rate.

    id: ADR-0007
    """
    provider = OpenAIProvider(model="gpt", api_key="k", timeout=5)
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(
            {
                "choices": [
                    {"message": {"content": "Ein Text."}, "finish_reason": "stop"}
                ],
                "usage": {"completion_tokens": 3},
            }
        )
        provider.generate("u")

    assert provider.last_response_text == "Ein Text."
    assert provider.last_thinking_text == ""
    assert provider.last_completion_tokens == 3
    assert provider.last_generation_seconds == 0.0


def test_after_the_ladder_climbed_one_line_describes_the_last_attempt(
    tmp_path: Path, settings_for, capsys
):
    """Tier 1 answered unparseable text, tier 2 answered: one analyzer call, one
    line, the second attempt's counters - and the ladder's own retry line.

    id: ADR-0007
    """
    root = small_mailbox(tmp_path)
    ctx = ArchiveStorage(root).load_unit(ArchiveStorage(root).list_unit_dirs()[0])
    settings = settings_for(root, show_output=True)
    provider = OllamaProvider(model="m", host="http://localhost:11434", timeout=5)
    answer = json.dumps(EMPTY_EXTRACTION)
    with patch("email_to_disk.llm.ollama.urlopen") as urlopen:
        urlopen.side_effect = [
            _ok(
                {
                    "response": "{not json",
                    "done_reason": "stop",
                    "eval_count": 50,
                    "eval_duration": 5_000_000_000,
                }
            ),
            _ok(
                {
                    "response": answer,
                    "done_reason": "stop",
                    "eval_count": 400,
                    "eval_duration": 20_000_000_000,
                }
            ),
        ]
        StructuredAnalyzer().analyze(ctx, provider, settings)

    out = capsys.readouterr().out
    assert "retrying in loose JSON mode" in out
    assert [(i, n, tokens, rate) for i, n, tokens, rate, _ in lines(out)] == [
        (1, 1, "400", "20.0")
    ]
    assert answer in out and "{not json" not in out
