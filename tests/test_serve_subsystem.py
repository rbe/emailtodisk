"""``corpus serve`` as the OrgMe subsystem ``emailtodisk`` (ADR-2026-12-13-r22).

The health route, the token file, and the archive folder of the OrgMe
contract. Most tests call ``dispatch`` with no socket. One runs the real
handler on a loopback port that the kernel picks.
"""

from __future__ import annotations

from dataclasses import replace
from importlib.metadata import version
import json
import os
import socket
import ssl
import stat
import threading
from types import SimpleNamespace

import pytest

from email_to_disk.serve import http as serve_http
from email_to_disk.serve.http import dispatch, make_server, run_serve
from email_to_disk.serve.subsystem import (
    SUBSYSTEM_PORT,
    TokenFileRefused,
    bearer_accepted,
    read_or_create_token,
    subsystem_settings,
)
from email_to_disk.serve.tls import certificate_files, server_context
from tests.test_serve import _archive, _req

TOKEN = "a" * 64


def _with_token(request, token=TOKEN):
    return replace(request, required_token=token)


def _bearer(token=TOKEN):
    return {"Authorization": f"Bearer {token}"}


# -- GET /health --------------------------------------------------------------------


def test_health_names_the_subsystem_its_version_and_the_contract(tmp_path):
    """id: ADR-2026-12-13-r22"""
    response = dispatch(tmp_path / "no-archive", _req("GET", "/health"))
    assert response.status == 200
    assert json.loads(response.body) == {
        "name": "emailtodisk",
        "version": version("email-to-disk"),
        "contract": 4,
        "import": True,
        "tools": True,
        "persons": True,
    }


# -- the bearer token ---------------------------------------------------------------


@pytest.mark.parametrize("path", ["/health", "/api/people", "/", "/query"])
def test_a_request_without_the_token_is_refused_with_401(tmp_path, path):
    """id: ADR-2026-12-13-r22"""
    root = _archive(tmp_path)
    response = dispatch(root, _with_token(_req("GET", path)))
    assert response.status == 401
    assert response.extra_headers["WWW-Authenticate"] == "Bearer"
    assert json.loads(response.body)["error"]
    assert TOKEN.encode() not in response.body


def test_a_wrong_token_is_refused_with_401(tmp_path):
    """id: ADR-2026-12-13-r22"""
    request = _req("GET", "/health", headers=_bearer("b" * 64))
    response = dispatch(tmp_path, _with_token(request))
    assert response.status == 401


def test_the_right_token_opens_every_route(tmp_path):
    """id: ADR-2026-12-13-r22"""
    root = _archive(tmp_path)
    for path in ("/health", "/api/people"):
        response = dispatch(root, _with_token(_req("GET", path, headers=_bearer())))
        assert response.status == 200, path


def test_without_a_token_file_no_route_asks_for_a_token(tmp_path):
    """id: ADR-2026-12-13-r22"""
    assert dispatch(tmp_path, _req("GET", "/health")).status == 200


def test_the_host_check_comes_before_the_token_check(tmp_path):
    """id: ADR-2026-12-13-r22"""
    request = _req("GET", "/health", host="example.com")
    assert dispatch(tmp_path, _with_token(request)).status == 403


def test_the_scheme_must_be_bearer():
    """id: ADR-2026-12-13-r22"""
    assert bearer_accepted(f"Bearer {TOKEN}", TOKEN)
    assert bearer_accepted(f"bearer {TOKEN}", TOKEN)
    assert not bearer_accepted(f"Basic {TOKEN}", TOKEN)
    assert not bearer_accepted(TOKEN, TOKEN)
    assert not bearer_accepted("", TOKEN)


def test_the_live_server_refuses_a_request_without_the_token(tmp_path, settings_for):
    """id: ADR-2026-12-13-r22"""
    cert, key = certificate_files(tmp_path / "tls")
    server = make_server(
        settings_for(tmp_path), "127.0.0.1", 0, server_context(cert, key), token=TOKEN
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = int(server.server_address[1])
    client = ssl.create_default_context(cafile=str(cert))
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
            with client.wrap_socket(raw, server_hostname="127.0.0.1") as conn:
                conn.sendall(
                    f"GET /health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                    "Connection: close\r\n\r\n".encode()
                )
                answer = b""
                while chunk := conn.recv(65536):
                    answer += chunk
    finally:
        server.shutdown()
        server.server_close()
    assert answer.startswith(b"HTTP/1.0 401") or answer.startswith(b"HTTP/1.1 401")
    assert b"WWW-Authenticate: Bearer" in answer


# -- the token file -----------------------------------------------------------------


def test_a_missing_token_file_gets_a_new_token_with_mode_0600(tmp_path):
    """id: ADR-2026-12-13-r22"""
    path = tmp_path / "emailtodisk" / "token"
    token = read_or_create_token(path)
    assert len(token) == 64
    assert set(token) <= set("0123456789abcdef")
    assert path.read_text(encoding="utf-8") == f"{token}\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_an_existing_token_file_is_read_without_its_line_feed(tmp_path):
    """id: ADR-2026-12-13-r22"""
    path = tmp_path / "token"
    path.write_text(f"{TOKEN}\n", encoding="utf-8")
    os.chmod(path, 0o600)
    assert read_or_create_token(path) == TOKEN


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o602, 0o660])
def test_a_token_file_that_another_user_can_use_is_refused(tmp_path, mode):
    """id: ADR-2026-12-13-r22"""
    path = tmp_path / "token"
    path.write_text(f"{TOKEN}\n", encoding="utf-8")
    os.chmod(path, mode)
    with pytest.raises(TokenFileRefused) as refused:
        read_or_create_token(path)
    assert str(path) in str(refused.value)
    assert "0600" in str(refused.value)
    assert TOKEN not in str(refused.value)


def test_an_empty_token_file_is_refused(tmp_path):
    """id: ADR-2026-12-13-r22"""
    path = tmp_path / "token"
    path.write_text("\n", encoding="utf-8")
    os.chmod(path, 0o600)
    with pytest.raises(TokenFileRefused):
        read_or_create_token(path)


# -- the environment and the start --------------------------------------------------


def test_without_the_variables_serve_keeps_its_flags(tmp_path):
    """id: ADR-2026-12-13-r22"""
    settings = subsystem_settings({})
    assert settings.token == ""
    assert settings.archive_dir is None
    assert settings.listen_address is None


def test_the_subsystem_folder_fixes_the_listen_address(tmp_path):
    """id: ADR-2026-12-13-r22"""
    settings = subsystem_settings({"ORGME_SUBSYSTEM_DIR": str(tmp_path)})
    assert settings.archive_dir == tmp_path
    assert settings.listen_address == ("127.0.0.1", SUBSYSTEM_PORT)


def _started(monkeypatch):
    """Stub the socket: record what run_serve asks make_server for."""
    seen = {}

    class _Stopped:
        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            return None

    def _fake(settings, host, port, tls_context, token="", login=None):
        seen.update(archive=settings.output_dir, host=host, port=port, token=token)
        seen["https"] = tls_context is not None
        return _Stopped()

    monkeypatch.setattr(serve_http, "make_server", _fake)
    return seen


def test_the_subsystem_folder_wins_over_the_flags_of_the_image(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-2026-12-13-r22"""
    folder = tmp_path / "emailtodisk"
    folder.mkdir()
    monkeypatch.setenv("CORPUS_SERVE_CONTAINER", "1")
    monkeypatch.setenv("ORGME_SUBSYSTEM_DIR", str(folder))
    monkeypatch.setenv("ORGME_TOKEN_FILE", str(folder / "token"))
    seen = _started(monkeypatch)
    run_serve(
        settings_for(tmp_path / "other"),
        SimpleNamespace(bind_host="0.0.0.0", bind_port=9999),
    )
    token = (folder / "token").read_text(encoding="utf-8").strip()
    assert seen == {
        "archive": folder,
        "host": "127.0.0.1",
        "port": SUBSYSTEM_PORT,
        "token": token,
        "https": True,
    }
    assert (folder / "tls" / "cert.pem").is_file()
    assert token not in capsys.readouterr().out


def test_a_refused_token_file_stops_the_start(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-2026-12-13-r22"""
    path = tmp_path / "token"
    path.write_text(f"{TOKEN}\n", encoding="utf-8")
    os.chmod(path, 0o644)
    monkeypatch.delenv("ORGME_SUBSYSTEM_DIR", raising=False)
    monkeypatch.setenv("ORGME_TOKEN_FILE", str(path))
    _started(monkeypatch)
    with pytest.raises(SystemExit) as stopped:
        run_serve(
            settings_for(tmp_path), SimpleNamespace(bind_host=None, bind_port=None)
        )
    assert stopped.value.code == 1
    assert "0600" in capsys.readouterr().out


# -- HTTPS in the pod (contract rule 12) ---------------------------------------------


def test_the_pair_of_the_pod_is_in_tls_of_the_subsystem_folder(
    tmp_path, settings_for, monkeypatch
):
    """serve/tls.py writes the pair; the subsystem folder only names the place.

    id: ADR-2026-12-13-r22
    """
    folder = tmp_path / "emailtodisk"
    folder.mkdir()
    monkeypatch.setenv("ORGME_SUBSYSTEM_DIR", str(folder))
    monkeypatch.delenv("ORGME_TOKEN_FILE", raising=False)
    _started(monkeypatch)
    run_serve(
        settings_for(tmp_path),
        SimpleNamespace(bind_host=None, bind_port=None, tls_dir=str(tmp_path / "x")),
    )
    assert stat.S_IMODE((folder / "tls" / "key.pem").stat().st_mode) == 0o600
    assert (folder / "tls" / "cert.pem").is_file()
    assert not (tmp_path / "x").exists()


def test_the_live_server_speaks_https_with_the_certificate_of_the_folder(
    tmp_path, settings_for
):
    """id: ADR-2026-12-13-r22"""
    cert, key = certificate_files(tmp_path / "tls")
    server = make_server(
        settings_for(tmp_path),
        "127.0.0.1",
        0,
        server_context(cert, key),
        token=TOKEN,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = int(server.server_address[1])
    client = ssl.create_default_context(cafile=str(cert))
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
            with client.wrap_socket(raw, server_hostname="127.0.0.1") as conn:
                conn.sendall(
                    f"GET /health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                    f"Authorization: Bearer {TOKEN}\r\n"
                    "Connection: close\r\n\r\n".encode()
                )
                answer = b""
                while chunk := conn.recv(65536):
                    answer += chunk
    finally:
        server.shutdown()
        server.server_close()
    assert b" 200 " in answer.split(b"\r\n", 1)[0]
    assert b'"name": "emailtodisk"' in answer


def test_a_refused_certificate_stops_the_start(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-2026-12-13-r22"""
    folder = tmp_path / "emailtodisk"
    (folder / "tls").mkdir(parents=True)
    (folder / "tls" / "key.pem").write_text("x", encoding="utf-8")
    monkeypatch.setenv("ORGME_SUBSYSTEM_DIR", str(folder))
    monkeypatch.setenv("ORGME_TOKEN_FILE", str(folder / "token"))
    _started(monkeypatch)
    with pytest.raises(SystemExit) as stopped:
        run_serve(
            settings_for(tmp_path), SimpleNamespace(bind_host=None, bind_port=None)
        )
    assert stopped.value.code == 1
    assert "cert.pem" in capsys.readouterr().out
