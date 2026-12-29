"""``AiService`` against a small HTTPS server, and what it refuses to send to."""

from __future__ import annotations

from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
from threading import Thread
import time

import pytest

from email_to_disk.llm.ai_service import (
    AiService,
    AiServiceError,
    AiServiceRefusal,
    AiServiceTimeout,
    AiServiceUnreachable,
    ModelInUse,
)
from email_to_disk.serve.tls import certificate_files

READY = {
    "ready": True,
    "provider": "ollama",
    "model": "qwen3:8b",
    "host": "127.0.0.1:11434",
    "external": False,
}


class Server:
    """One HTTPS server of this machine, and the requests that it got."""

    def __init__(self, folder: Path):
        self.reply: tuple[int, object] = (200, READY)
        self.location = ""
        self.delay = 0.0
        self.requests: list[tuple[str, str, dict, bytes]] = []
        cert, key = certificate_files(folder)
        (folder / "token").write_text("the-token\n", encoding="utf-8")
        self._http = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self._http.socket = context.wrap_socket(self._http.socket, server_side=True)
        self.url = f"https://127.0.0.1:{self._http.server_address[1]}"
        Thread(target=self._http.serve_forever, daemon=True).start()

    def _handler(server) -> type[BaseHTTPRequestHandler]:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                server.requests.append(
                    (self.command, self.path, dict(self.headers), body)
                )
                time.sleep(server.delay)
                status, reply = server.reply
                raw = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
                self.send_response(status)
                if server.location:
                    self.send_header("Location", server.location)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_POST = do_GET

            def log_message(self, format, *args):
                return

        return Handler

    def close(self) -> None:
        self._http.shutdown()
        self._http.server_close()


@pytest.fixture
def server(tmp_path) -> Iterator[Server]:
    running = Server(tmp_path)
    yield running
    running.close()


@pytest.fixture
def service(server, tmp_path) -> AiService:
    return AiService(str(tmp_path), server.url)


def test_the_status_names_the_model_and_where_it_is(service, server):
    """id: ADR-0001"""
    assert service.model_in_use() == ModelInUse(
        "ollama", "qwen3:8b", "127.0.0.1:11434", external=False
    )
    method, path, headers, body = server.requests[0]
    assert (method, path, body) == ("GET", "/status", b"")
    assert headers["Authorization"] == "Bearer the-token"


@pytest.mark.parametrize(
    "status, problem",
    [
        ({"ready": False}, "no model for corpus"),
        ({**READY, "external": None}, "on this machine"),
        ({**READY, "external": "false"}, "on this machine"),
        ([], "wrong shape"),
        (b"<html>", "no usable answer"),
    ],
)
def test_a_status_that_is_not_clear_is_an_error(service, server, status, problem):
    """The gate stands on this answer, so nothing is guessed.

    id: ADR-0001
    """
    server.reply = (200, status)

    with pytest.raises(AiServiceError, match=problem):
        service.model_in_use()


@pytest.mark.parametrize("by_owner", [True, False])
def test_a_question_says_whether_a_person_asks(service, server, by_owner):
    """id: ADR-0001"""
    server.reply = (200, {"model": "m"})

    assert service.answer({"model": "m"}, by_owner=by_owner, timeout=5) == {
        "model": "m"
    }

    method, path, headers, body = server.requests[0]
    assert (method, path) == ("POST", "/v1/chat/completions")
    assert json.loads(body) == {"model": "m"}
    assert headers.get("X-Orgme-Owner-Action") == ("true" if by_owner else None)


def test_unload_answers_the_model(service, server):
    """id: ADR-0007"""
    server.reply = (200, {"model": "qwen3:8b"})

    assert service.unload() == "qwen3:8b"
    assert server.requests[0][1] == "/model/unload"


def test_a_refusal_keeps_what_the_service_said(service, server):
    """id: ADR-0011"""
    server.reply = (
        502,
        {"error": "It refused.", "code": "provider-error", "providerStatus": 400},
    )

    with pytest.raises(
        AiServiceRefusal, match="It refused. Its HTTP status is 400"
    ) as e:
        service.answer({}, by_owner=False, timeout=5)

    assert (e.value.status, e.value.code, e.value.provider_status) == (
        502,
        "provider-error",
        400,
    )


def test_a_refusal_without_a_body_is_a_refusal_too(service, server):
    """id: ADR-0011"""
    server.reply = (500, b"")

    with pytest.raises(AiServiceRefusal, match="HTTP 500") as e:
        service.model_in_use()

    assert e.value.is_transient


@pytest.mark.parametrize(
    "code, provider_status, transient",
    [
        ("unreachable", None, True),
        ("provider-error", 503, True),
        ("provider-error", None, True),
        ("provider-error", 400, False),
        ("rejected-key", 401, False),
        ("not-found", 404, False),
        ("rate-limited", 429, False),
        ("owner-action-missing", None, False),
    ],
)
def test_which_refusal_can_pass(code, provider_status, transient):
    """id: ADR-0011"""
    refused = AiServiceRefusal(
        "no", status=502, code=code, provider_status=provider_status
    )
    assert refused.is_transient is transient


def test_a_slow_answer_is_not_a_lost_connection(service, server):
    """Only a lost connection is asked again.

    id: ADR-0011
    """
    server.delay = 2

    with pytest.raises(AiServiceTimeout):
        service.answer({}, by_owner=False, timeout=1)


def test_a_service_that_does_not_run_says_how_to_start_it(tmp_path):
    """id: ADR-0001"""
    certificate_files(tmp_path)
    (tmp_path / "token").write_text("t", encoding="utf-8")

    with pytest.raises(AiServiceUnreachable, match="make run"):
        AiService(str(tmp_path), "https://127.0.0.1:1").model_in_use()


def test_a_redirect_is_not_followed(service, server):
    """id: ADR-0001"""
    server.reply = (307, {})
    server.location = f"{server.url}/elsewhere"

    with pytest.raises(AiServiceRefusal):
        service.answer({"messages": ["text"]}, by_owner=False, timeout=5)

    assert [path for _m, path, _h, _b in server.requests] == ["/v1/chat/completions"]


def test_a_proxy_of_the_environment_is_not_used(service, monkeypatch):
    """The standard opener would send the text to it.

    id: ADR-0001
    """
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)

    assert service.model_in_use().model == "qwen3:8b"


def test_another_certificate_is_not_trusted(server, tmp_path):
    """Another program on that port gets no token and no text.

    id: ADR-0001
    """
    other = tmp_path / "other"
    certificate_files(other)
    (other / "token").write_text("t", encoding="utf-8")

    with pytest.raises(AiServiceUnreachable, match="certificate"):
        AiService(str(other), server.url).model_in_use()

    assert server.requests == []


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:4175",
        "https://192.168.1.50:4175",
        "https://localhost.evil.example:4175",
        "https://127.0.0.1@evil.example",
    ],
)
def test_the_service_is_asked_only_on_this_machine(tmp_path, url):
    """id: ADR-0001"""
    with pytest.raises(AiServiceError, match="must be an https address"):
        AiService(str(tmp_path), url).model_in_use()


def test_the_environment_names_the_folder_and_the_address():
    """id: ADR-0001"""
    absent = AiService.from_environment({})
    named = AiService.from_environment(
        {"ORGME_AI_CLIENT_DIR": "/ai", "ORGME_AI_URL": "https://127.0.0.1:9/"}
    )

    assert (absent.client_dir, absent.url) == ("", "https://127.0.0.1:4175")
    assert (named.client_dir, named.url) == ("/ai", "https://127.0.0.1:9")
    with pytest.raises(AiServiceError, match="ORGME_AI_CLIENT_DIR is not set"):
        absent.model_in_use()


def test_a_folder_without_the_files_is_named(tmp_path):
    """id: ADR-0001"""
    with pytest.raises(AiServiceError, match="no readable token and cert.pem"):
        AiService(str(tmp_path)).model_in_use()


def test_a_token_that_no_header_takes_is_named_without_its_text(server, tmp_path):
    """id: ADR-0001"""
    (tmp_path / "token").write_text("first-part\nsecond-part\n", encoding="utf-8")

    with pytest.raises(AiServiceError, match="holds no token") as raised:
        AiService(str(tmp_path), server.url).model_in_use()

    assert "part" not in str(raised.value)


def test_an_answer_without_an_end_is_an_error(service, server, monkeypatch):
    """id: ADR-0011"""
    monkeypatch.setattr("email_to_disk.llm.ai_service._MAX_ANSWER_BYTES", 100)
    server.reply = (200, {**READY, "more": "x" * 200})

    with pytest.raises(AiServiceError, match="longer than 100 bytes"):
        service.model_in_use()
