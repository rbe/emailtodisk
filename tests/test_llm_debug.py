"""Tests for `llm.debug_payloads`.

Written because a captured payload could not say which of three callers sent
it, and answering that took a mock harness and a table. The first test is the
one that matters most, though: a debug flag whose output lands in a terminal
scrollback or a redirected log must not carry message bodies.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from email_to_disk.llm.debug import describe_payload
from email_to_disk.llm.ollama import OllamaProvider
from email_to_disk.llm.omlx import OMLXProvider


def _ok(payload: dict) -> MagicMock:
    r = MagicMock()
    r.read.return_value = json.dumps(payload).encode("utf-8")
    r.__enter__.return_value = r
    r.__exit__.return_value = False
    return r


_OMLX_OK = {
    "choices": [{"message": {"content": '{"a": 1}'}, "finish_reason": "stop"}],
    "usage": {"completion_tokens": 5},
}


def test_message_content_is_never_printed():
    """This pipeline processes sensitive correspondence. A body reaching a log
    because someone wanted to know which code path ran is not a trade to make.

    id: ADR-0011
    """
    secret = "Betreff: Kündigung. Sehr geehrte Frau Petersen, hiermit..."
    line = describe_payload(
        "generate",
        {
            "model": "m",
            "messages": [{"role": "user", "content": secret}],
            "max_tokens": 10,
        },
    )
    assert secret not in line
    assert "Petersen" not in line
    assert f"user:{len(secret)}" in line, "the size should still be reported"


def test_a_bare_prompt_field_is_also_reduced():
    """id: ADR-0011"""
    line = describe_payload("generate", {"prompt": "x" * 900, "system": "y" * 40})
    assert "x" * 20 not in line
    assert "900 chars" in line and "40 chars" in line


def test_the_schema_body_is_not_dumped():
    """It is large, it never changes, and its presence is the fact of interest.

    id: ADR-0011
    """
    line = describe_payload(
        "g",
        {
            "response_format": {
                "type": "json_schema",
                "json_schema": {"schema": {"k": "v"}},
            }
        },
    )
    assert "response_format=json_schema" in line
    assert '"k"' not in line and "'k'" not in line


def test_the_caller_is_named():
    """id: ADR-0011"""
    line = describe_payload("generate_structured[2/3 json_object]", {"model": "m"})
    assert "generate_structured[2/3 json_object]" in line


@pytest.mark.parametrize(
    "call,expected",
    [
        (lambda p: p.generate("u"), "generate"),
        (
            lambda p: p.generate_structured("u", schema={"type": "object"}),
            "1/3 json_schema",
        ),
        (lambda p: p.generate_explained("u"), "generate_explained"),
    ],
)
def test_omlx_names_the_path_that_sent_the_request(call, expected, capsys):
    """id: ADR-0011"""
    provider = OMLXProvider(
        model="m", host="http://h/v1", api_key="k", debug_payloads=True
    )
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_OMLX_OK)
        call(provider)

    assert expected in capsys.readouterr().out


def test_ollama_names_the_path_too(capsys):
    """The same question is askable of the other provider, so it answers too.

    id: ADR-0011
    """
    provider = OllamaProvider(
        model="m", host="http://localhost:11434", debug_payloads=True
    )
    with patch("email_to_disk.llm.ollama.urlopen") as urlopen:
        urlopen.return_value = _ok({"response": '{"a": 1}', "done_reason": "stop"})
        provider.generate_structured("u", schema={"type": "object"})

    assert "generate_structured[1/3 schema]" in capsys.readouterr().out


def test_nothing_is_printed_when_the_flag_is_off(capsys):
    """id: ADR-0011"""
    provider = OMLXProvider(model="m", host="http://h/v1", api_key="k")
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_OMLX_OK)
        provider.generate("u")

    assert capsys.readouterr().out == ""


def test_the_absent_fields_that_started_this_are_visible_by_their_absence(capsys):
    """The original payload had neither response_format nor chat_template_kwargs,
    and only generate_explained produces that combination.

    id: ADR-0011
    """
    provider = OMLXProvider(
        model="m", host="http://h/v1", api_key="k", debug_payloads=True
    )
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_OMLX_OK)
        provider.generate_explained("u")

    line = capsys.readouterr().out
    assert "generate_explained" in line
    assert "response_format" not in line
    assert "chat_template_kwargs" not in line


# ---------------------------------------------------------------------------
# Provider capabilities
# ---------------------------------------------------------------------------


def test_a_setting_a_provider_ignores_is_reported_not_swallowed():
    """llm.enable_thinking tripled recall on one backend and is actively
    harmful on another, and nothing said which you had.

    id: ADR-0011
    """
    from email_to_disk.llm.ollama import OllamaProvider
    from email_to_disk.llm.omlx import OMLXProvider
    from email_to_disk.settings import LLMSettings

    wants_thinking = LLMSettings(enable_thinking=True)

    ignored = OllamaProvider.unsupported_settings(wants_thinking)
    assert len(ignored) == 1
    assert "enable_thinking" in ignored[0]
    assert "separate_channel" in ignored[0]

    assert OMLXProvider.unsupported_settings(wants_thinking) == []


def test_omlx_reports_a_top_k_it_cannot_send():
    """id: ADR-0011"""
    from email_to_disk.llm.ollama import OllamaProvider
    from email_to_disk.llm.omlx import OMLXProvider
    from email_to_disk.settings import LLMSettings

    knobs = LLMSettings(top_k=40)
    assert OllamaProvider.unsupported_settings(knobs) == []
    notes = OMLXProvider.unsupported_settings(knobs)
    assert any("top_k" in note for note in notes)


def test_nothing_is_reported_when_the_setting_is_off():
    """id: ADR-0011"""
    from email_to_disk.llm.ollama import OllamaProvider
    from email_to_disk.llm.omlx import OMLXProvider
    from email_to_disk.settings import LLMSettings

    assert OllamaProvider.unsupported_settings(LLMSettings()) == []
    assert OMLXProvider.unsupported_settings(LLMSettings()) == []


def test_each_provider_declares_where_deliberation_goes():
    """The distinction that cost a run: Ollama returns an empty answer with
    thinking on (bug 40), oMLX returns a better one.

    id: ADR-0011
    """
    from email_to_disk.llm.factory import PROVIDER_REGISTRY

    channels = {n: c.thinking_channel for n, c in PROVIDER_REGISTRY.items()}
    assert channels["ollama"] == "separate_channel"
    assert channels["omlx"] == "in_content"
    for name, cls in PROVIDER_REGISTRY.items():
        assert cls.thinking_channel in {"in_content", "separate_channel", "none"}, name
        assert cls.constrained_decoding in {"grammar", "best_effort", "none"}, name
