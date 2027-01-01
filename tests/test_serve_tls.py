"""corpus serve speaks HTTPS only (ADR-0020).

The live tests run the real handler on a loopback port that the kernel picks;
nothing else is contacted. ``openssl`` writes the self-signed pair.
"""

from __future__ import annotations

from contextlib import contextmanager
import socket
import ssl
import stat
import threading
import time

import pytest

from email_to_disk.serve import tls
from email_to_disk.serve.http import make_server
from email_to_disk.serve.tls import (
    CertificateNotReady,
    certificate_files,
    default_tls_dir,
    server_context,
)

from tests.fixtures.hanging import HANGS_SECONDS, first_on_path, hanging


@contextmanager
def _live(root, settings_for):
    cert, key = certificate_files(root / "tls")
    server = make_server(settings_for(root), "127.0.0.1", 0, server_context(cert, key))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield int(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()


def test_serve_writes_a_self_signed_pair_with_a_private_key(tmp_path):
    """id: ADR-0020"""
    cert, key = certificate_files(tmp_path / "tls")
    assert cert.read_text(encoding="ascii").startswith("-----BEGIN CERTIFICATE-----")
    assert stat.S_IMODE(key.stat().st_mode) == 0o600


def test_serve_keeps_a_pair_that_exists(tmp_path):
    """id: ADR-0020"""
    cert, _key = certificate_files(tmp_path / "tls")
    first = cert.read_bytes()
    again, _ = certificate_files(tmp_path / "tls")
    assert again.read_bytes() == first


def test_one_file_of_the_pair_stops_serve(tmp_path):
    """id: ADR-0020"""
    folder = tmp_path / "tls"
    folder.mkdir()
    (folder / "cert.pem").write_text("not a certificate", encoding="ascii")
    with pytest.raises(CertificateNotReady, match="key.pem"):
        certificate_files(folder)


def test_the_folder_comes_from_the_variable_first(tmp_path, monkeypatch):
    """id: ADR-0020"""
    monkeypatch.setenv("CORPUS_SERVE_TLS_DIR", str(tmp_path / "mine"))
    assert default_tls_dir() == tmp_path / "mine"
    monkeypatch.delenv("CORPUS_SERVE_TLS_DIR")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert default_tls_dir() == tmp_path / "state" / "emailtodisk" / "tls"


def test_a_client_that_trusts_the_certificate_gets_the_page(tmp_path, settings_for):
    """id: ADR-0020"""
    with _live(tmp_path, settings_for) as port:
        context = ssl.create_default_context(cafile=str(tmp_path / "tls" / "cert.pem"))
        plain = socket.create_connection(("127.0.0.1", port), timeout=3)
        with context.wrap_socket(plain, server_hostname="localhost") as conn:
            conn.sendall(f"GET / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            reply = conn.recv(65536)
    assert reply.startswith(b"HTTP/1.0 200")


def test_a_plain_http_request_gets_no_page(tmp_path, settings_for):
    """id: ADR-0020"""
    with _live(tmp_path, settings_for) as port:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as conn:
            conn.sendall(f"GET / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            try:
                reply = conn.recv(65536)
            except ConnectionResetError:
                reply = b""
    assert b"HTTP/1.0 200" not in reply


def openssl_hangs(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(tls, "OPENSSL_SECONDS", 0.3)
    first_on_path(monkeypatch, hanging(tmp_path / "bin", "openssl"))


def test_serve_ends_when_openssl_hangs_and_leaves_no_half_pair(tmp_path, monkeypatch):
    """id: ADR-0020"""
    openssl_hangs(tmp_path, monkeypatch)
    started = time.monotonic()

    with pytest.raises(CertificateNotReady, match="openssl did not finish within"):
        certificate_files(tmp_path / "tls")

    assert time.monotonic() - started < HANGS_SECONDS
    assert list((tmp_path / "tls").iterdir()) == []


def test_a_date_that_openssl_does_not_tell_replaces_no_pair(tmp_path, monkeypatch):
    """id: ADR-0020"""
    cert, key = certificate_files(tmp_path / "tls")
    before = cert.read_bytes(), key.read_bytes()
    openssl_hangs(tmp_path, monkeypatch)

    with pytest.raises(CertificateNotReady, match="openssl did not finish within"):
        certificate_files(tmp_path / "tls")

    assert (cert.read_bytes(), key.read_bytes()) == before


def test_an_expired_pair_that_cannot_be_replaced_stays_whole(tmp_path, monkeypatch):
    """id: ADR-0020"""
    cert, key = certificate_files(tmp_path / "tls")
    before = cert.read_bytes(), key.read_bytes()
    monkeypatch.setattr(tls, "certificate_expired", lambda cert: True)
    monkeypatch.setattr(tls, "SUBJECT_ALT_NAMES", "subjectAltName=nonsense")

    with pytest.raises(CertificateNotReady, match="could not write the certificate"):
        certificate_files(tmp_path / "tls")

    assert (cert.read_bytes(), key.read_bytes()) == before
    assert {p.name for p in (tmp_path / "tls").iterdir()} == {"cert.pem", "key.pem"}


def test_a_key_that_a_killed_run_left_behind_is_not_kept(tmp_path, monkeypatch):
    """``openssl`` writes into a file that exists and keeps its permissions.

    id: ADR-0020
    """
    folder = tmp_path / "tls"
    folder.mkdir()
    seen = []
    write = tls._write_pair

    def write_seen(openssl, cert, key) -> None:
        seen.append((cert.exists(), key.exists()))
        write(openssl, cert, key)

    monkeypatch.setattr(tls, "_write_pair", write_seen)
    for name in ("cert", "key"):
        left_over = folder / f".new-{name}.pem"
        left_over.write_text("half", encoding="utf-8")

    cert, key = certificate_files(folder)

    assert seen == [(False, False)]
    assert sorted(p.name for p in folder.iterdir()) == sorted([cert.name, key.name])
