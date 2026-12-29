"""Tests for ``llm.enable_thinking``, against the answers that Ollama and oMLX give.

The AI service hands both on in one shape. What still differs is how each of them
fails to reason and answer under the schema.
"""

from __future__ import annotations

import pytest

from email_to_disk.llm.capabilities import can_think, ignored_settings
from email_to_disk.llm.completion import ResponseTruncated
from email_to_disk.llm.thinking import PROBE_SCHEMA, PROBE_TOKENS
from email_to_disk.settings import LLMSettings
from tests.fixtures.ai_service import CLOUD_OPENAI, answer, provider_with

SCHEMA = {"type": "object"}
CAP = 2000


def _provider(*replies, thinking: bool = True, **more):
    return provider_with(
        *replies, num_predict=CAP, max_retries=0, enable_thinking=thinking, **more
    )


def _thinks(provider) -> list[bool]:
    return [question["think"] for question in provider.service.questions]


@pytest.mark.parametrize("thinking", [True, False])
def test_the_switch_reaches_the_request_with_the_schema(thinking):
    """id: ADR-0011"""
    provider = _provider(answer('{"a": 1}', "The dates."), thinking=thinking)

    assert provider.generate_structured("p", schema=SCHEMA) == {"a": 1}

    assert _thinks(provider) == [thinking]
    sent = provider.service.questions[0]["response_format"]
    assert sent["json_schema"]["schema"] == SCHEMA


def test_free_text_uses_the_switch_too():
    """id: ADR-0011"""
    provider = _provider(answer("Hallo", "Greeting."))

    assert provider.generate("p") == "Hallo"
    assert _thinks(provider) == [True]


@pytest.mark.parametrize("partial", ["", '{"a": '])
def test_reasoning_that_leaves_no_room_is_asked_once_more_without(partial, capsys):
    """id: ADR-0011"""
    provider = _provider(
        answer(partial, "On and on.", tokens=CAP), answer('{"a": 1}', tokens=40)
    )

    assert provider.generate_structured("p", schema=SCHEMA) == {"a": 1}
    assert _thinks(provider) == [True, False]
    assert "asking once more with thinking off" in capsys.readouterr().out


def test_an_answer_that_is_complete_at_the_limit_is_kept():
    """id: ADR-0011"""
    provider = _provider(answer('{"a": 1}', "Long.", tokens=CAP))

    assert provider.generate_structured("p", schema=SCHEMA) == {"a": 1}
    assert _thinks(provider) == [True]


def test_the_second_question_is_not_repeated_either():
    """id: ADR-0011"""
    provider = _provider(
        answer("", "On and on.", tokens=CAP), answer('{"a": ', tokens=CAP)
    )

    with pytest.raises(ResponseTruncated):
        provider.generate_structured("p", schema=SCHEMA)

    assert _thinks(provider) == [True, False]


def test_the_check_before_a_run_asks_a_small_question():
    """id: ADR-0011"""
    provider = _provider(answer('{"letters": 13}', "3 + 6 + 4.", tokens=60))

    provider.check_health()

    (sent,) = provider.service.questions
    assert sent["think"] is True
    assert sent["response_format"]["json_schema"]["schema"] == PROBE_SCHEMA
    assert sent["max_tokens"] == PROBE_TOKENS
    assert provider.num_predict == CAP


def test_a_model_that_reasons_past_the_end_of_the_check_is_accepted():
    """id: ADR-0011"""
    _provider(answer("", "Monday, then", tokens=PROBE_TOKENS)).check_health()


@pytest.mark.parametrize(
    "text, reasoning, problem",
    [
        # oMLX without a reasoning parser: the schema applies, the reasoning is gone.
        ('{"letters": 13}', "", "no reasoning"),
        # Ollama before 0.34.4: the schema applied to the reasoning.
        ("", '{"letters": 13}', "no JSON answer"),
    ],
)
def test_a_server_that_does_not_do_both_stops_the_run(text, reasoning, problem):
    """id: ADR-0011"""
    provider = _provider(answer(text, reasoning, tokens=60))

    with pytest.raises(RuntimeError, match=problem) as refused:
        provider.check_health()

    assert "set llm.enable_thinking to false" in str(refused.value)
    assert provider.num_predict == CAP


def test_the_check_without_the_switch_does_not_think():
    """id: ADR-0011"""
    provider = _provider(answer("OK"), thinking=False)

    provider.check_health()

    assert _thinks(provider) == [False]


def test_a_cloud_ai_without_a_switch_for_reasoning_is_not_asked_to_reason():
    """id: ADR-0011"""
    provider = _provider(answer("ok", model="gpt"), in_use=CLOUD_OPENAI)

    provider.generate("p")

    assert _thinks(provider) == [False]
    assert not can_think(provider.settings)


@pytest.mark.parametrize(
    "llm, named",
    [
        ({"provider": "ollama", "enable_thinking": True, "top_k": 40}, []),
        ({"provider": "openai-compat", "enable_thinking": True}, []),
        ({"provider": "openai-compat", "top_k": 40}, ["llm.top_k is 40"]),
        (
            {
                "provider": "openai-compat",
                "enable_thinking": True,
                "allow_remote_providers": True,
            },
            ["enable_thinking"],
        ),
        (
            {"provider": "anthropic", "allow_remote_providers": True},
            ["llm.temperature"],
        ),
        ({}, []),
    ],
)
def test_a_setting_that_does_not_reach_the_model_is_named(llm, named):
    """id: ADR-0011"""
    ignored = ignored_settings(LLMSettings(**llm))

    assert len(ignored) == len(named)
    assert all(name in line for name, line in zip(named, ignored))
