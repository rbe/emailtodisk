"""The local-only gate: whose answer decides, and what opens it.

The AI service is on this machine whoever answers behind it, so the gate stands on
``external`` of its status and not on an address. Which address is this machine
still matters twice: for the service itself, and for the page server.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.llm import factory
from email_to_disk.llm.factory import (
    RemoteProviderNotAllowedError,
    RemoteProviderNotSetUpError,
    create_provider,
    resolve_model,
)
from email_to_disk.llm.transport import is_loopback_host
from email_to_disk.settings import LLMSettings, PipelineSettings
from tests.fixtures.ai_service import (
    CLOUD_ANTHROPIC,
    CLOUD_OPENAI,
    LOCAL_OLLAMA,
    LOCAL_OMLX,
    FakeAiService,
)


@pytest.fixture
def model_of_the_service(monkeypatch):
    """Sets who answers behind the AI service."""

    def _set(in_use) -> FakeAiService:
        service = FakeAiService(in_use=in_use)
        monkeypatch.setattr(factory.AiService, "from_environment", lambda: service)
        return service

    return _set


# ---------------------------------------------------------------------------
# Host forms the audit named. Fail closed: unknown / unparseable is not local.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    [
        "http://localhost:11434",
        "http://127.0.0.1:11434",
        "http://[::1]:11434",
        "http://[0:0:0:0:0:0:0:1]:11434",
        "[::1]",
        "::1",
        "localhost",
        "127.0.0.1",
        "http://127.0.0.2:11434",  # 127.0.0.0/8 is loopback
        "http://[::ffff:127.0.0.1]:11434",
        "http://user:pass@127.0.0.1:11434",
        "http://evil.example@127.0.0.1:11434",
        "http://[::1%lo0]:11434",
    ],
)
def test_literal_loopback_is_local(host):
    """id: ADR-0001"""
    assert is_loopback_host(host) is True


@pytest.mark.parametrize(
    "host",
    [
        # decimal / octal / hex / short IPv4 — urllib may treat some as 127.0.0.1,
        # ipaddress does not, so the gate refuses. Fail closed; write 127.0.0.1.
        "http://2130706433:11434",
        "http://0177.0.0.1:11434",
        "http://0x7f.0.0.1:11434",
        "http://0x7f000001:11434",
        "http://127.1:11434",
        "http://127.0.1:11434",
        "2130706433",
        # unspecified — binds this machine on some stacks, still not loopback
        "http://0.0.0.0:11434",
        "http://[::]:11434",
        "0.0.0.0",
        # trailing dot, punycode, lookalikes, DNS names (never resolved)
        "http://localhost.:11434",
        "http://127.0.0.1.:11434",
        "localhost.",
        "http://xn--localhost:11434",
        "http://localhoст:11434",
        "http://127.0.0.1.evil.example",
        "http://localtest.me:11434",
        "http://example.com:11434",
        "http://ollama.internal",
        # userinfo that names the remote host
        "http://127.0.0.1@evil.example:11434",
        "http://localhost:11434@evil.example",
        "localhost:11434@evil.example",
        # junk
        "",
        " ",
        "http://",
        "file:///etc/passwd",
        "http://[::1",
        "http://[",
        "[[[[",
    ],
)
def test_non_literal_loopback_is_refused(host):
    """id: ADR-0001"""
    assert is_loopback_host(host) is False


def test_dns_is_never_consulted():
    """A name that *would* resolve to 127.0.0.1 is still remote.

    The check is a string test. Looking the name up would make /etc/hosts
    and split-DNS a way to launder a remote host into the local set.

    id: ADR-0001
    """
    assert is_loopback_host("localhost") is True
    assert is_loopback_host("localtest.me") is False


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("in_use", [LOCAL_OLLAMA, LOCAL_OMLX])
def test_a_model_of_this_machine_is_asked_without_a_flag(
    model_of_the_service, capsys, in_use
):
    """id: ADR-0001"""
    model_of_the_service(in_use)

    provider = create_provider(LLMSettings())

    assert (provider.inference_provider, provider.inference_host) == (
        in_use.provider,
        in_use.host,
    )
    assert provider.inference_local is True
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("ask", [create_provider, resolve_model])
@pytest.mark.parametrize("in_use", [CLOUD_OPENAI, CLOUD_ANTHROPIC])
def test_a_cloud_ai_is_refused_without_the_flag(model_of_the_service, in_use, ask):
    """The switch of the owner in the AI settings is not enough for a run.

    id: ADR-0001
    """
    service = model_of_the_service(in_use)

    with pytest.raises(RemoteProviderNotAllowedError, match="--remote"):
        ask(LLMSettings())

    assert service.questions == []


def test_an_address_that_looks_local_does_not_open_the_gate(model_of_the_service):
    """A program of this machine can hand the text on.

    id: ADR-0001
    """
    model_of_the_service(
        type(CLOUD_OPENAI)("openai-compat", "gpt", "127.0.0.1:8000", external=True)
    )

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(LLMSettings())


def test_the_flag_opens_the_gate_and_says_so(model_of_the_service, capsys):
    """id: ADR-0001"""
    model_of_the_service(CLOUD_OPENAI)

    provider = create_provider(LLMSettings(allow_remote_providers=True))

    assert provider.inference_local is False
    assert provider.inference_host == "api.openai.com"
    out = capsys.readouterr().out
    assert "REMOTE INFERENCE" in out
    assert "api.openai.com" in out


def test_the_flag_without_a_cloud_ai_is_refused(model_of_the_service):
    """A run that asked for a cloud AI and got the local one would mislead.

    id: ADR-0001
    """
    model_of_the_service(LOCAL_OLLAMA)

    with pytest.raises(RemoteProviderNotSetUpError, match="Turn on the cloud AI"):
        create_provider(LLMSettings(allow_remote_providers=True))


@pytest.mark.parametrize(
    "env",
    [
        {"EMAIL_TO_DISK_LLM_ALLOW_REMOTE": "true"},
        {"EMAIL_TO_DISK_LLM_PROVIDER": "openai"},
        {"OPENAI_API_KEY": "k"},
    ],
)
def test_no_environment_value_opens_the_gate(model_of_the_service, tmp_path, env):
    """id: ADR-0001"""
    model_of_the_service(CLOUD_OPENAI)
    settings = PipelineSettings.resolve(
        config_file=None, env=env, overrides={"output_dir": str(tmp_path)}
    )

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(settings.llm)


def test_no_config_value_opens_the_gate(model_of_the_service, tmp_path):
    """id: ADR-0001"""
    model_of_the_service(CLOUD_OPENAI)
    config = tmp_path / "config.json"
    config.write_text(
        '{"llm": {"provider": "openai", "allow_remote_providers": true}}',
        encoding="utf-8",
    )
    settings = PipelineSettings.resolve(
        config_file=config, env={}, overrides={"output_dir": str(tmp_path)}
    )

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(settings.llm)


def test_the_settings_of_a_run_name_the_model_of_the_service(model_of_the_service):
    """id: ADR-0001"""
    model_of_the_service(LOCAL_OMLX)

    resolved = resolve_model(LLMSettings(num_ctx=4096))

    assert (resolved.provider, resolved.model, resolved.host, resolved.num_ctx) == (
        "openai-compat",
        "qwen",
        "127.0.0.1:8000",
        4096,
    )


def test_only_the_ai_service_is_asked_over_http():
    """One module opens a connection for a model, so one module holds the rules.

    id: ADR-0001
    """
    root = Path(__file__).resolve().parent.parent / "src" / "email_to_disk" / "llm"
    opening = [
        path.name
        for path in sorted(root.glob("*.py"))
        if "urllib.request" in path.read_text(encoding="utf-8")
    ]
    assert opening == ["ai_service.py"]


def test_the_pipeline_does_not_catch_the_gate_and_retry_hosted():
    """Never a fallback: a local failure must not construct a hosted provider.

    id: ADR-0001
    """
    root = Path(__file__).resolve().parent.parent / "src" / "email_to_disk"
    for path in (
        root / "analysis" / "pipeline.py",
        root / "analysis" / "translator.py",
        root / "analysis" / "explain.py",
        root / "index" / "adjudicate.py",
        root / "llm" / "budget.py",
    ):
        text = path.read_text(encoding="utf-8")
        assert "RemoteProviderNotAllowedError" not in text, path.name
        assert text.count("create_provider(") <= 2, path.name
