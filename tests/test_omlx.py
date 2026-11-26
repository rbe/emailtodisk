"""Tests for the local OpenAI-compatible (oMLX) provider.

The load-bearing test is the first one. This provider exists so that reaching a
local MLX server does NOT require switching off the guard that keeps
correspondence on this machine, and the way it earns that is by deciding
locality from the host - exactly as the Ollama provider does.
"""

from __future__ import annotations

import io
import json
import urllib.error
from unittest.mock import MagicMock, patch

import pytest

from email_to_disk.llm.factory import RemoteProviderNotAllowedError, create_provider
from email_to_disk.llm.ollama import ResponseTruncated
from email_to_disk.llm.omlx import API_KEY_ENV, OMLXProvider
from email_to_disk.settings import LLMSettings


def _ok(payload: dict) -> MagicMock:
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def _completion(
    content: str, finish_reason: str = "stop", completion_tokens: int = 10
) -> dict:
    return {
        "choices": [{"message": {"content": content}, "finish_reason": finish_reason}],
        "usage": {"completion_tokens": completion_tokens},
    }


def _http_error(code: int, message: str = "nope") -> urllib.error.HTTPError:
    body = json.dumps({"error": {"message": message}}).encode("utf-8")
    return urllib.error.HTTPError(
        url="http://localhost:8000/v1/chat/completions",
        code=code,
        msg="error",
        hdrs=None,
        fp=io.BytesIO(body),
    )


def _provider(**kwargs) -> OMLXProvider:
    defaults = dict(
        model="Qwen3.5-9B-8bit",
        host="http://localhost:8000/v1",
        timeout=5,
        max_retries=3,
        api_key="k",
    )
    defaults.update(kwargs)
    return OMLXProvider(**defaults)


@pytest.mark.parametrize(
    "host,allowed",
    [
        ("http://localhost:8000/v1", True),
        ("http://127.0.0.1:8000/v1", True),
        ("http://[::1]:8000/v1", True),
        ("http://192.168.1.50:8000/v1", False),
        ("https://api.openai.com/v1", False),
    ],
)
def test_locality_is_decided_by_host_not_by_opting_out(host, allowed, monkeypatch):
    """A local MLX server must be reachable WITHOUT allow_remote_providers,
    because that flag also permits a hosted API. And a host that is not
    loopback must still be refused, or this class becomes the leak.

    id: ADR-0011
    """
    monkeypatch.setenv(API_KEY_ENV, "k")
    settings = LLMSettings(provider="omlx", model="m", host=host)
    if allowed:
        assert isinstance(create_provider(settings), OMLXProvider)
    else:
        with pytest.raises(RemoteProviderNotAllowedError):
            create_provider(settings)


def test_sends_the_schema_as_json_schema_response_format():
    """id: ADR-0011"""
    provider = _provider()
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_completion('{"a": "b"}'))
        assert provider.generate_structured("p", schema=schema) == {"a": "b"}

    sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["response_format"]["json_schema"]["schema"] == schema
    assert sent["response_format"]["json_schema"]["strict"] is True


def test_the_api_key_travels_as_a_bearer_header():
    """id: ADR-0011"""
    provider = _provider(api_key="secret-value")
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_completion("hi"))
        provider.generate("p")

    request = urlopen.call_args[0][0]
    assert request.get_header("Authorization") == "Bearer secret-value"


def test_a_rejected_schema_is_remembered_for_the_session():
    """Re-learning that the server has no json_schema support costs one wasted
    request per chunk, and a mailbox has thousands of chunks.

    id: ADR-0011
    """
    provider = _provider()
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.side_effect = [
            _http_error(400, "response_format not supported"),
            _ok(_completion('{"a": 1}')),
            _ok(_completion('{"a": 2}')),
        ]
        assert provider.generate_structured("p", schema={"type": "object"}) == {"a": 1}
        assert provider.generate_structured("p", schema={"type": "object"}) == {"a": 2}

    second = json.loads(urlopen.call_args_list[2][0][0].data.decode("utf-8"))
    assert second["response_format"] == {"type": "json_object"}, "schema was retried"
    assert urlopen.call_count == 3, "the second call must not re-probe json_schema"


def test_finish_reason_length_stops_the_ladder():
    """id: ADR-0011"""
    provider = _provider(num_predict=4096)
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_completion('{"a": ', finish_reason="length"))
        with pytest.raises(ResponseTruncated):
            provider.generate_structured("p", schema={"type": "object"})

    assert urlopen.call_count == 1


def test_hitting_max_tokens_is_caught_without_finish_reason():
    """Same two-signal guard as the Ollama provider, for the same measured
    reason: one capped generation slipped through on done_reason alone and the
    run paid for the next chunk too.

    id: ADR-0011
    """
    provider = _provider(num_predict=4096)
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(
            _completion('{"a": ', finish_reason="stop", completion_tokens=4096)
        )
        with pytest.raises(ResponseTruncated):
            provider.generate_structured("p", schema={"type": "object"})

    assert urlopen.call_count == 1


def test_a_read_timeout_is_not_retried():
    """A timeout means the generation exceeded its budget; retrying spends the
    same budget on the same work. Guards the clause order in _call.

    id: ADR-0011
    """
    provider = _provider(max_retries=3)
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.side_effect = TimeoutError("read timed out")
        with pytest.raises(RuntimeError, match="did not respond within"):
            provider.generate("p")

    assert urlopen.call_count == 1


def test_health_check_names_the_available_models():
    """id: ADR-0011"""
    provider = _provider(model="absent")
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok({"data": [{"id": "Qwen3.5-9B-8bit"}]})
        with pytest.raises(RuntimeError, match="Qwen3.5-9B-8bit"):
            provider.check_health()


def test_a_401_says_how_to_supply_the_key():
    """id: ADR-0011"""
    provider = _provider()
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.side_effect = _http_error(401, "API key required")
        with pytest.raises(RuntimeError) as excinfo:
            provider.check_health()

    assert API_KEY_ENV in str(excinfo.value)


def test_the_key_is_read_from_the_environment_not_from_settings(monkeypatch):
    """config.json gets copied, diffed and pasted into bug reports.

    id: ADR-0011
    """
    monkeypatch.setenv(API_KEY_ENV, "from-env")
    settings = LLMSettings(provider="omlx", model="m", host="http://localhost:8000/v1")
    provider = OMLXProvider.from_settings(settings)
    assert provider.api_key == "from-env"


def test_thinking_is_switched_off_on_the_production_path():
    """Measured against a live oMLX: thinking on does not merely add a preamble,
    it DEFEATS xgrammar - response_format is accepted and silently not applied,
    so the model runs to max_tokens in prose. Same prompt with thinking off
    returned valid JSON carrying every schema-required key.

    id: ADR-0011
    """
    provider = _provider()
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_completion('{"a": 1}'))
        provider.generate_structured("p", schema={"type": "object"})

    sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}


def test_explain_leaves_thinking_on_and_files_it_as_reasoning():
    """oMLX has no reasoning field, so deliberation arrives in content. Filing
    it under 'Answer' would tell the reader the opposite of the truth.

    id: ADR-0011
    """
    provider = _provider()
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_completion("Thinking Process:\n1. Consider..."))
        done = provider.generate_explained("p")

    sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
    assert "chat_template_kwargs" not in sent, "explain must not suppress thinking"
    assert done.thinking.startswith("Thinking Process:")
    assert done.text == ""


def test_a_rejected_template_kwarg_does_not_read_as_a_rejected_schema():
    """Same ordering trap the Ollama provider hit with `think`: the kwarg 400
    must be recognised before the schema 400, or the ladder chases a problem
    that does not exist.

    id: ADR-0011
    """
    provider = _provider()
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.side_effect = [
            _http_error(400, "unknown field chat_template_kwargs"),
            _ok(_completion('{"a": 1}')),
        ]
        assert provider.generate_structured("p", schema={"type": "object"}) == {"a": 1}

    assert urlopen.call_count == 2, "it must retry in place, not climb the ladder"
    retried = json.loads(urlopen.call_args_list[1][0][0].data.decode("utf-8"))
    assert "chat_template_kwargs" not in retried
    assert retried["response_format"]["type"] == "json_schema", "the schema was kept"
    assert provider._send_template_kwargs is False, "the session must stop asking"


def test_complete_json_at_the_cap_is_kept():
    """Same as the Ollama provider: a truncation that did not corrupt the
    answer is not a failure. 8192 tokens, 1277 characters, 37 minutes.

    id: ADR-0011
    """
    provider = _provider(num_predict=8192)
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(
            {
                "choices": [
                    {
                        "message": {"content": '{"gist": "ok"}'},
                        "finish_reason": "length",
                    }
                ],
                "usage": {"completion_tokens": 8192},
            }
        )
        assert provider.generate_structured("p", schema={"type": "object"}) == {
            "gist": "ok"
        }
    assert urlopen.call_count == 1


def test_incomplete_json_at_the_cap_still_refuses_on_omlx():
    """id: ADR-0011"""
    provider = _provider(num_predict=8192)
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(
            {
                "choices": [
                    {"message": {"content": '{"gist": "o'}, "finish_reason": "length"}
                ],
                "usage": {"completion_tokens": 8192},
            }
        )
        with pytest.raises(ResponseTruncated) as excinfo:
            provider.generate_structured("p", schema={"type": "object"})
    message = str(excinfo.value)
    assert '{"gist": "o' in message
    assert "0 characters of reasoning" in message
    assert "tokens/char" in message


def test_truncation_counts_unread_message_keys_without_printing_them():
    """A third message key holding 7000 characters would otherwise look like
    8192 tokens and a short JSON: we copy only content and reasoning_content.

    id: ADR-0011
    """
    provider = _provider(num_predict=8192)
    partial = '{"gist": "'
    hidden = "x" * 7000
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(
            {
                "choices": [
                    {
                        "message": {
                            "content": partial,
                            "hidden_channel": hidden,
                        },
                        "finish_reason": "length",
                    }
                ],
                "usage": {
                    "completion_tokens": 8192,
                    "prompt_tokens": 21,
                    "reasoning_tokens": 0,
                },
            }
        )
        with pytest.raises(ResponseTruncated) as excinfo:
            provider.generate_structured("p", schema={"type": "object"})
    message = str(excinfo.value)
    assert "hidden_channel=7000" in message
    assert f"content={len(partial)}" in message
    assert "prompt_tokens=21" in message
    assert "reasoning_tokens=0" in message
    assert hidden not in message


def test_truncation_names_reasoning_content_when_the_json_is_short():
    """8192 tokens and 988 characters of JSON is undiagnosable without the
    side channel: thinking may have gone to reasoning_content, which the
    parse never reads.

    id: ADR-0011
    """
    provider = _provider(num_predict=8192)
    partial = '{"gist": "Buchung bestätigt"'
    thinking = "Wait, check whether file is a forbidden extra field."
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(
            {
                "choices": [
                    {
                        "message": {
                            "content": partial,
                            "reasoning_content": thinking,
                        },
                        "finish_reason": "length",
                    }
                ],
                "usage": {"completion_tokens": 8192},
            }
        )
        with pytest.raises(ResponseTruncated) as excinfo:
            provider.generate_structured("p", schema={"type": "object"})
    message = str(excinfo.value)
    assert partial in message
    assert f"{len(thinking)} characters of reasoning" in message
    assert "Wait, check whether file" in message
    assert "tokens/char" in message


def test_a_long_truncated_payload_is_clipped():
    """id: ADR-0011"""
    from email_to_disk.llm.ollama import TRUNCATION_SNIPPET_LIMIT

    provider = _provider(num_predict=8192)
    partial = '{"quote": "' + ("x" * (TRUNCATION_SNIPPET_LIMIT + 4000))
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(
            {
                "choices": [
                    {"message": {"content": partial}, "finish_reason": "length"}
                ],
                "usage": {"completion_tokens": 8192},
            }
        )
        with pytest.raises(ResponseTruncated) as excinfo:
            provider.generate_structured("p", schema={"type": "object"})
    message = str(excinfo.value)
    assert "characters omitted" in message
    assert partial not in message
    assert partial[:40] in message
    assert partial[-40:] in message


def test_enable_thinking_turns_the_suppression_off():
    """Measured: same message, same grammar, 1 event with thinking off and 3
    with it on - the two it dropped were real facts. Only safe where a grammar
    is genuinely enforced, which is why it defaults to off.

    id: ADR-0011
    """
    provider = _provider(enable_thinking=True)
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_completion('{"a": 1}'))
        provider.generate_structured("p", schema={"type": "object"})

    sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
    assert "chat_template_kwargs" not in sent, "thinking must not be suppressed"


def test_thinking_is_still_suppressed_by_default():
    """id: ADR-0011"""
    provider = _provider()
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_completion('{"a": 1}'))
        provider.generate_structured("p", schema={"type": "object"})

    sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}


def test_top_k_is_reported_as_ignored_when_set():
    """OpenAI chat-completions has no top_k. A non-zero value is a knob only
    Ollama turns; staying quiet about that is a second, silent configuration.

    id: ADR-0011
    """
    silent = LLMSettings(provider="omlx", top_k=0)
    loud = LLMSettings(provider="omlx", top_k=40)
    assert OMLXProvider.unsupported_settings(silent) == []
    notes = OMLXProvider.unsupported_settings(loud)
    assert len(notes) == 1
    assert "top_k" in notes[0]
    assert "40" in notes[0]


def test_free_form_wrong_shape_names_this_backend_not_ollama():
    """The shared fence-stripper used to hard-code backend='Ollama', so an
    oMLX free-form TypeError blamed the other provider.

    id: ADR-0011
    """
    provider = _provider()
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.side_effect = [
            _http_error(400, "json_schema not supported"),
            _http_error(400, "json_object not supported"),
            _ok(_completion("[1, 2, 3]")),
        ]
        with pytest.raises(TypeError, match="localhost:8000") as raised:
            provider.generate_structured("p", schema={"type": "object"})
    assert "Ollama" not in str(raised.value)


def test_payload_has_no_top_k_field():
    """id: ADR-0011"""
    provider = _provider()
    with patch("email_to_disk.llm.omlx.urlopen") as urlopen:
        urlopen.return_value = _ok(_completion("ok"))
        provider.generate("p")
    sent = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
    assert "top_k" not in sent
    assert "options" not in sent
