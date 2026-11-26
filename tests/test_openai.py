"""Hosted OpenAI-compatible provider: works, and only on the explicit path.

Tests mock HTTP. Nothing here opens a socket.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from email_to_disk.llm.factory import RemoteProviderNotAllowedError, create_provider
from email_to_disk.llm.openai_provider import (
    DEFAULT_OPENAI_HOST,
    OpenAIProvider,
    hosted_openai_host,
    resolve_openai_api_key,
)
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
        "model": "gpt-4o-2024-08-06",
    }


def test_hosted_openai_host_rewrites_only_the_ollama_default():
    """id: ADR-0011"""
    assert hosted_openai_host("http://localhost:11434") == DEFAULT_OPENAI_HOST
    assert (
        hosted_openai_host("https://api.together.xyz/v1")
        == "https://api.together.xyz/v1"
    )
    assert hosted_openai_host("http://127.0.0.1:8080/v1") == "http://127.0.0.1:8080/v1"
    assert hosted_openai_host("") == DEFAULT_OPENAI_HOST


def test_openai_is_never_local_even_on_loopback():
    """A loopback proxy forwarding to a hosted API would satisfy is_loopback_host.
    This class does not consult the host.

    id: ADR-0011
    """
    settings = LLMSettings(
        provider="openai",
        host="http://127.0.0.1:8080/v1",
        allow_remote_providers=True,
    )
    provider = create_provider(settings)
    assert provider.inference_local is False
    assert provider.host == "http://127.0.0.1:8080/v1"


def test_openai_without_the_flag_is_refused_even_when_host_is_loopback():
    """id: ADR-0011"""
    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(LLMSettings(provider="openai", host="http://127.0.0.1:8080/v1"))


def test_generate_posts_chat_completions_through_transport(monkeypatch):
    """id: ADR-0011"""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    provider = OpenAIProvider.from_settings(
        LLMSettings(provider="openai", model="gpt-4o", allow_remote_providers=True)
    )
    with patch("email_to_disk.llm.omlx.urlopen") as mock_urlopen:
        mock_urlopen.return_value = _ok(_completion("hello"))
        assert provider.generate("prompt") == "hello"
    request = mock_urlopen.call_args[0][0]
    assert request.full_url == "https://api.openai.com/v1/chat/completions"
    sent = json.loads(request.data.decode("utf-8"))
    assert sent["model"] == "gpt-4o"
    assert "chat_template_kwargs" not in sent
    assert request.get_header("Authorization") == "Bearer sk-test"


def test_structured_sends_json_schema_response_format(monkeypatch):
    """id: ADR-0011"""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    provider = OpenAIProvider.from_settings(
        LLMSettings(provider="openai", model="gpt-4o", allow_remote_providers=True)
    )
    schema = {"type": "object", "properties": {"gist": {"type": "string"}}}
    with patch("email_to_disk.llm.omlx.urlopen") as mock_urlopen:
        mock_urlopen.return_value = _ok(_completion('{"gist": "ok"}'))
        assert provider.generate_structured("prompt", schema=schema) == {"gist": "ok"}
    sent = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
    assert sent["response_format"]["type"] == "json_schema"


def test_check_health_refuses_before_any_request_when_there_is_no_key(monkeypatch):
    """id: ADR-0011"""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("EMAIL_TO_DISK_LLM_API_KEY", raising=False)
    monkeypatch.setattr("email_to_disk.llm.omlx.resolve_api_key", lambda: "")
    provider = OpenAIProvider(model="gpt-4o", host=DEFAULT_OPENAI_HOST, api_key="")
    with patch("email_to_disk.llm.omlx.urlopen") as mock_urlopen:
        with pytest.raises(RuntimeError, match="No API key"):
            provider.check_health()
        mock_urlopen.assert_not_called()


def test_unload_is_not_a_hosted_operation():
    """id: ADR-0011"""
    provider = OpenAIProvider(model="gpt-4o", api_key="k")
    with pytest.raises(NotImplementedError, match="hosted"):
        provider.unload()


def test_openai_api_key_wins_over_the_project_slot(monkeypatch):
    """id: ADR-0011"""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    monkeypatch.setenv("EMAIL_TO_DISK_LLM_API_KEY", "sk-project")
    assert resolve_openai_api_key() == "sk-openai"


def test_is_local_for_is_false_on_every_host():
    """id: ADR-0011"""
    assert (
        OpenAIProvider.is_local_for(LLMSettings(host="http://localhost:11434")) is False
    )
    assert (
        OpenAIProvider.is_local_for(LLMSettings(host="https://api.openai.com/v1"))
        is False
    )
