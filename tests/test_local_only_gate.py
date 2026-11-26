"""§7.4 re-attack of the local-only gate: the name, and the hop.

The factory refuses a non-loopback *host*. urllib's default opener can still
forward a loopback POST through ``HTTP_PROXY`` or follow a 302 off the
machine. These tests pin both sides: the host forms the audit listed, and
the hop the opener actually takes.
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
import urllib.error
import urllib.request

from email_to_disk.llm.factory import RemoteProviderNotAllowedError, create_provider
from email_to_disk.llm.ollama import OllamaProvider
from email_to_disk.llm.transport import (
    _OPENER,
    is_loopback_host,
    redirect_is_allowed,
    urlopen,
)
from email_to_disk.settings import LLMSettings, PipelineSettings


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
# openai is in the registry and selectable from config; the gate still holds
# ---------------------------------------------------------------------------


def test_openai_from_settings_is_refused_without_the_flag(tmp_path):
    """id: ADR-0001"""
    settings = PipelineSettings.resolve(
        config_file=None,
        env={},
        overrides={"output_dir": str(tmp_path), "llm.provider": "openai"},
    )
    assert settings.llm.provider == "openai"
    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(settings.llm)


def test_ollama_host_env_is_not_a_setting(tmp_path):
    """OLLAMA_HOST is the official client's variable. This pipeline does not read it.

    id: ADR-0001
    """
    settings = PipelineSettings.resolve(
        config_file=None,
        env={"OLLAMA_HOST": "http://evil.example:11434"},
        overrides={"output_dir": str(tmp_path)},
    )
    assert settings.llm.host == "http://localhost:11434"


def test_email_to_disk_llm_host_is_the_setting_that_moves_the_host(tmp_path):
    """id: ADR-0001"""
    settings = PipelineSettings.resolve(
        config_file=None,
        env={"EMAIL_TO_DISK_LLM_HOST": "http://192.168.1.50:11434"},
        overrides={"output_dir": str(tmp_path)},
    )
    assert settings.llm.host == "http://192.168.1.50:11434"
    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(settings.llm)


# ---------------------------------------------------------------------------
# The hop: proxy and redirect
# ---------------------------------------------------------------------------


def test_opener_has_no_env_proxy_route():
    """An empty ProxyHandler is not registered (no http_open to add), and
    that is the point: skipping the default ProxyHandler means no env
    proxy is installed either. Direct HTTPHandler is the only hop.

    id: ADR-0001
    """
    for handler in _OPENER.handlers:
        proxies = getattr(handler, "proxies", None)
        assert not proxies
    kinds = {type(handler).__name__ for handler in _OPENER.handlers}
    assert "HTTPHandler" in kinds
    assert "HTTPRedirectHandler" not in kinds
    assert "_SameHostOrLoopbackRedirectHandler" in kinds


def test_stdlib_opener_would_route_http_through_env_proxy(monkeypatch):
    """The leak this module exists to close: default urllib honours HTTP_PROXY.

    id: ADR-0001
    """
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    opener = urllib.request.build_opener()
    http_proxy = None
    for handler in opener.handlers:
        proxies = getattr(handler, "proxies", None) or {}
        if "http" in proxies:
            http_proxy = proxies["http"]
    assert http_proxy in ("http://127.0.0.1:1", "127.0.0.1:1")


def test_providers_call_transport_urlopen_not_stdlib():
    """id: ADR-0001"""
    root = Path(__file__).resolve().parent.parent / "src" / "email_to_disk" / "llm"
    for path in root.glob("*.py"):
        if path.name == "transport.py":
            continue
        text = path.read_text(encoding="utf-8")
        assert "urllib.request.urlopen" not in text, path.name


@pytest.mark.parametrize(
    "origin, target, allowed",
    [
        ("http://127.0.0.1:11434/api/generate", "http://127.0.0.1:11434/other", True),
        ("http://localhost:11434/api/generate", "http://127.0.0.1:11434/other", True),
        ("http://127.0.0.1:11434/api/generate", "http://example.invalid/stolen", False),
        (
            "http://192.168.1.50:11434/api/generate",
            "http://192.168.1.50:11434/v2",
            True,
        ),
        ("http://192.168.1.50:11434/api/generate", "http://evil.example/stolen", False),
    ],
)
def test_redirect_policy(origin, target, allowed):
    """id: ADR-0001"""
    assert redirect_is_allowed(origin, target) is allowed


class _OkHandler(BaseHTTPRequestHandler):
    bodies: list[bytes] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        _OkHandler.bodies.append(self.rfile.read(length))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"response":"ok","done_reason":"stop","eval_count":1}')

    def log_message(self, format, *args):
        return


class _RedirectOffHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        self.send_response(302)
        self.send_header("Location", "http://example.invalid/stolen")
        self.end_headers()

    def log_message(self, format, *args):
        return


def _serve(handler) -> tuple[ThreadingHTTPServer, Thread]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def test_http_proxy_env_does_not_carry_the_body(monkeypatch):
    """A loopback POST must not be forwarded to HTTP_PROXY with the prompt intact.

    Default urllib would send it to the proxy. Pointing the proxy at a closed
    port makes that path fail; this opener must still reach the local server.

    id: ADR-0001
    """
    _OkHandler.bodies = []
    server, _thread = _serve(_OkHandler)
    try:
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
        monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
        monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
        monkeypatch.setenv("https_proxy", "http://127.0.0.1:1")
        host = f"http://127.0.0.1:{server.server_address[1]}"
        provider = OllamaProvider(model="m", host=host, timeout=5, max_retries=0)
        assert provider.generate("secret prompt") == "ok"
        assert _OkHandler.bodies, "the local server never saw the POST"
        assert b"secret prompt" in _OkHandler.bodies[0]
    finally:
        server.shutdown()


def test_redirect_off_the_machine_is_refused():
    """id: ADR-0001"""
    server, _thread = _serve(_RedirectOffHandler)
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{server.server_address[1]}/api/generate",
            data=b'{"prompt":"secret"}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError, match="refusing redirect"):
            urlopen(req, timeout=5)
    finally:
        server.shutdown()


def test_create_provider_still_refuses_a_remote_ollama_host():
    """id: ADR-0001"""
    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(
            LLMSettings(provider="ollama", host="http://192.168.1.50:11434")
        )


def test_urlopen_is_the_provider_entry():
    """Call sites must go through transport.urlopen, not urllib.request.urlopen.

    id: ADR-0001
    """
    assert urlopen is not urllib.request.urlopen


def test_config_naming_openai_does_not_open_the_gate(tmp_path):
    """Feature 35: the gate opens only on --remote, never because config.json
    selected a hosted provider. Wave 36 already pinned this; keep it.

    id: ADR-0001
    """
    settings = PipelineSettings.resolve(
        config_file=None,
        env={},
        overrides={"output_dir": str(tmp_path), "llm.provider": "openai"},
    )
    assert settings.llm.provider == "openai"
    assert settings.llm.allow_remote_providers is False
    with pytest.raises(RemoteProviderNotAllowedError, match="--remote"):
        create_provider(settings.llm)


def test_the_gate_opens_only_on_the_explicit_override(tmp_path, capsys):
    """id: ADR-0001"""
    settings = PipelineSettings.resolve(
        config_file=None,
        env={},
        overrides={
            "output_dir": str(tmp_path),
            "llm.provider": "openai",
            "llm.allow_remote_providers": True,
        },
    )
    provider = create_provider(settings.llm)
    assert provider.inference_local is False
    assert "REMOTE INFERENCE" in capsys.readouterr().out


def test_a_remote_origin_still_cannot_redirect_off_the_named_host():
    """Feature 35: env proxies and off-machine redirects remain refused even
    when the named host is remote.

    id: ADR-0001
    """
    assert (
        redirect_is_allowed(
            "https://api.openai.com/v1/chat/completions",
            "https://evil.example/stolen",
        )
        is False
    )
    assert (
        redirect_is_allowed(
            "https://api.openai.com/v1/chat/completions",
            "https://api.openai.com/v1/other",
        )
        is True
    )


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
