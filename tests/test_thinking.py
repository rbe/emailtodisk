"""Tests for ``llm.enable_thinking``: the same switch on Ollama and on oMLX.

Each test runs against both providers, with only the HTTP call replaced, so the two
cannot drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from collections.abc import Callable
from unittest.mock import MagicMock, patch

import pytest

from email_to_disk.llm.base import BaseLLMProvider
from email_to_disk.llm.ollama import OllamaProvider, ResponseTruncated
from email_to_disk.llm.omlx import OMLXProvider
from email_to_disk.llm.thinking import PROBE_SCHEMA, PROBE_TOKENS
from email_to_disk.settings import LLMSettings

SCHEMA = {"type": "object"}
CAP = 2000


def _ollama_reply(answer: str, reasoning: str, tokens: int) -> dict:
    return {
        "response": answer,
        "thinking": reasoning,
        "done_reason": "stop",
        "eval_count": tokens,
    }


def _omlx_reply(answer: str, reasoning: str, tokens: int) -> dict:
    return {
        "choices": [
            {
                "message": {"content": answer, "reasoning_content": reasoning},
                "finish_reason": "stop",
            }
        ],
        "usage": {"completion_tokens": tokens},
    }


@dataclass(frozen=True)
class Backend:
    """One provider, the shape of its replies, and where a request says "think"."""

    provider: type[BaseLLMProvider]
    urlopen: str
    models: dict
    reply: Callable[[str, str, int], dict]
    thinks: Callable[[dict], bool]
    schema: Callable[[dict], dict]
    cap: Callable[[dict], int]


BACKENDS = {
    "ollama": Backend(
        OllamaProvider,
        "email_to_disk.llm.ollama.urlopen",
        {"models": [{"name": "m"}]},
        _ollama_reply,
        lambda sent: sent["think"],
        lambda sent: sent["format"],
        lambda sent: sent["options"]["num_predict"],
    ),
    "omlx": Backend(
        OMLXProvider,
        "email_to_disk.llm.omlx.urlopen",
        {"data": [{"id": "m"}]},
        _omlx_reply,
        lambda sent: sent["chat_template_kwargs"]["enable_thinking"],
        lambda sent: sent["response_format"]["json_schema"]["schema"],
        lambda sent: sent["max_tokens"],
    ),
}


@pytest.fixture(params=sorted(BACKENDS))
def backend(request) -> Backend:
    return BACKENDS[request.param]


def _provider(backend: Backend, thinking: bool) -> BaseLLMProvider:
    return backend.provider.from_settings(
        LLMSettings(
            model="m",
            host="http://localhost:1/v1",
            num_predict=CAP,
            max_retries=0,
            enable_thinking=thinking,
        )
    )


def _http(payload: dict) -> MagicMock:
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def _run(backend: Backend, replies: list[dict], call: Callable[[], object]):
    """The result of ``call`` against ``replies``, and the bodies it sent."""
    with patch(backend.urlopen) as urlopen:
        urlopen.side_effect = [_http(reply) for reply in replies]
        result = call()
    sent = [made[0][0].data for made in urlopen.call_args_list]
    return result, [json.loads(body.decode("utf-8")) for body in sent if body]


@pytest.mark.parametrize("thinking", [True, False])
def test_the_switch_reaches_the_request_with_the_schema(backend, thinking):
    """id: ADR-0011"""
    provider = _provider(backend, thinking)

    answer, sent = _run(
        backend,
        [backend.reply('{"a": 1}', "First the dates." if thinking else "", 40)],
        lambda: provider.generate_structured("p", schema=SCHEMA),
    )

    assert answer == {"a": 1}
    assert [backend.thinks(body) for body in sent] == [thinking]
    assert backend.schema(sent[0]) == SCHEMA


def test_free_text_uses_the_switch_too(backend):
    """id: ADR-0011"""
    provider = _provider(backend, True)

    text, sent = _run(
        backend,
        [backend.reply("Hallo", "Greeting.", 9)],
        lambda: provider.generate("p"),
    )

    assert text == "Hallo"
    assert backend.thinks(sent[0])


@pytest.mark.parametrize("partial", ["", '{"a": '])
def test_reasoning_that_leaves_no_room_is_asked_once_more_without(
    backend, partial, capsys
):
    """id: ADR-0011"""
    provider = _provider(backend, True)

    answer, sent = _run(
        backend,
        [
            backend.reply(partial, "On and on.", CAP),
            backend.reply('{"a": 1}', "", 40),
        ],
        lambda: provider.generate_structured("p", schema=SCHEMA),
    )

    assert answer == {"a": 1}
    assert [backend.thinks(body) for body in sent] == [True, False]
    assert "asking once more with thinking off" in capsys.readouterr().out


def test_an_answer_that_is_complete_at_the_limit_is_kept(backend):
    """id: ADR-0011"""
    provider = _provider(backend, True)

    answer, sent = _run(
        backend,
        [backend.reply('{"a": 1}', "Long.", CAP)],
        lambda: provider.generate_structured("p", schema=SCHEMA),
    )

    assert answer == {"a": 1}
    assert len(sent) == 1


def test_the_second_question_is_not_repeated_either(backend):
    """id: ADR-0011"""
    provider = _provider(backend, True)

    with pytest.raises(ResponseTruncated):
        _run(
            backend,
            [
                backend.reply("", "On and on.", CAP),
                backend.reply('{"a": ', "", CAP),
            ],
            lambda: provider.generate_structured("p", schema=SCHEMA),
        )


def test_the_check_before_a_run_asks_a_small_question(backend):
    """id: ADR-0011"""
    provider = _provider(backend, True)

    _none, sent = _run(
        backend,
        [backend.models, backend.reply('{"letters": 13}', "3 + 6 + 4.", 60)],
        provider.check_health,
    )

    assert backend.thinks(sent[0])
    assert backend.schema(sent[0]) == PROBE_SCHEMA
    assert backend.cap(sent[0]) == PROBE_TOKENS
    assert provider.num_predict == CAP


def test_a_model_that_reasons_past_the_end_of_the_check_is_accepted(backend):
    """id: ADR-0011"""
    provider = _provider(backend, True)

    _run(
        backend,
        [backend.models, backend.reply("", "Monday, then", PROBE_TOKENS)],
        provider.check_health,
    )


@pytest.mark.parametrize(
    "answer, reasoning, problem",
    [
        # oMLX without a reasoning parser: the schema applies, the reasoning is gone.
        ('{"letters": 13}', "", "no reasoning"),
        # Ollama before 0.34.4: the schema applied to the reasoning.
        ("", '{"letters": 13}', "no JSON answer"),
    ],
)
def test_a_server_that_does_not_do_both_stops_the_run(
    backend, answer, reasoning, problem
):
    """id: ADR-0011"""
    provider = _provider(backend, True)

    with pytest.raises(RuntimeError, match=problem) as refused:
        _run(
            backend,
            [backend.models, backend.reply(answer, reasoning, 60)],
            provider.check_health,
        )

    assert "set llm.enable_thinking to false" in str(refused.value)
    assert provider.num_predict == CAP


def test_nothing_is_asked_before_a_run_without_thinking(backend):
    """id: ADR-0011"""
    provider = _provider(backend, False)

    _none, sent = _run(backend, [backend.models], provider.check_health)

    assert sent == []
