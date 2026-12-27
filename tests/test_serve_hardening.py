"""Bug 135 (review RW11): the workshop's HTTP layer.

Most of these call ``dispatch`` with no socket. The ones about what the
handler reads from the wire, and what a HEAD sends, run the real handler on a
loopback port the kernel picks (``make_server(..., 0)``); nothing else is
contacted.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import socket
import ssl
import threading
from types import SimpleNamespace

import pytest

from email_to_disk.analysis.schema import Participant
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    render_manifest,
)
from email_to_disk.serve import http as serve_http
from email_to_disk.serve.http import (
    ServeRequest,
    dispatch,
    make_server,
    response_headers,
    run_serve,
)
from email_to_disk.serve.tls import certificate_files, server_context
from tests.test_index_query import event, unit
from tests.test_serve import _archive, _req

UNIT = "2024-01-15_0930_a_1001"
ASSETS = ("index-abc.js", "index-abc.css")


@pytest.fixture
def built_page(tmp_path, monkeypatch):
    """A small React page as `make build` would write it."""
    app = tmp_path / "app"
    (app / "assets").mkdir(parents=True)
    (app / "index.html").write_text("<!doctype html><title>app</title>", "utf-8")
    for asset in ASSETS:
        (app / "assets" / asset).write_text("/* asset */", "utf-8")
    monkeypatch.setattr(serve_http, "APP_DIR", app)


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


def _client_context(root) -> ssl.SSLContext:
    """A client that trusts only the certificate that ``_live`` wrote."""
    return ssl.create_default_context(cafile=str(root / "tls" / "cert.pem"))


def _exchange(port: int, raw: bytes, *, root, wait: float = 3.0) -> bytes:
    """Send ``raw`` over TLS and read until the server closes or ``wait`` passes."""
    received = []
    plain = socket.create_connection(("127.0.0.1", port), timeout=wait)
    with _client_context(root).wrap_socket(plain, server_hostname="127.0.0.1") as conn:
        conn.sendall(raw)
        try:
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                received.append(chunk)
        except socket.timeout:
            pass
    return b"".join(received)


def _split(reply: bytes) -> tuple[str, dict[str, str], bytes]:
    head, _, body = reply.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    return lines[0], headers, body


# -- the body is read only after the gate and the size cap ---------------------


def test_a_foreign_origin_is_refused_before_its_body_is_read(tmp_path, settings_for):
    """The old handler read Content-Length bytes first, so a cross-origin page
    could make the server wait on (and buffer) a body it was about to refuse.

    id: ADR-0009
    """
    _archive(tmp_path)
    with _live(tmp_path, settings_for) as port:
        reply = _exchange(
            port,
            (
                f"POST /api/people/ignore HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                "Origin: http://elsewhere.example\r\nContent-Type: application/json\r\n"
                "Content-Length: 900000\r\n\r\n"
            ).encode("ascii"),
            root=tmp_path,
        )
    status, _headers, body = _split(reply)
    assert " 403 " in status, reply[:200]
    assert b"Cross-origin" in body


def test_an_oversized_body_is_refused_before_it_is_read(tmp_path, settings_for):
    """id: ADR-0009"""
    _archive(tmp_path)
    with _live(tmp_path, settings_for) as port:
        reply = _exchange(
            port,
            (
                f"POST /api/query HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                "Content-Type: application/json\r\nContent-Length: 2000000\r\n\r\n"
            ).encode("ascii"),
            root=tmp_path,
        )
    status, _headers, body = _split(reply)
    assert " 413 " in status, reply[:200]
    assert b"too large" in body


def test_a_body_within_the_cap_is_still_read(tmp_path, settings_for):
    """id: ADR-0009"""
    _archive(tmp_path)
    payload = json.dumps({"text": ""}).encode("utf-8")
    with _live(tmp_path, settings_for) as port:
        reply = _exchange(
            port,
            (
                f"POST /api/query HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\n\r\n"
            ).encode("ascii")
            + payload,
            root=tmp_path,
        )
    status, _headers, body = _split(reply)
    assert " 200 " in status, reply[:300]
    assert json.loads(body)["matched_units"] == 1


# -- charset ------------------------------------------------------------------


def test_every_page_and_asset_names_utf8(tmp_path, built_page):
    """id: ADR-0009"""
    for page in sorted(serve_http.APP_PAGES):
        served = dispatch(tmp_path, _req("GET", page))
        assert served.status == 200, page
        assert served.content_type == "text/html; charset=utf-8", page
    for asset in ASSETS:
        served = dispatch(tmp_path, _req("GET", f"/app/assets/{asset}"))
        assert served.status == 200, asset
        assert served.content_type.endswith("; charset=utf-8"), asset
    for api in ("/api/lookups", "/api/unit?path=missing", "/api/nowhere"):
        served = dispatch(tmp_path, _req("GET", api))
        assert served.content_type == "application/json; charset=utf-8", api


def test_files_the_pipeline_wrote_are_served_as_utf8(tmp_path):
    """Opened in a tab, a German summary read as Latin-1 is mojibake.

    id: ADR-0009
    """
    folder = unit(
        tmp_path, UNIT, [Participant("Anna", "anna@example.test", "sender")], [event()]
    )
    (folder / "unit_summary.md").write_text("# Größe\n", encoding="utf-8")
    (folder / "letter.pdf").write_bytes(b"%PDF-1.4 test")
    (folder / "letter.pdf.md").write_text("Grüße\n", encoding="utf-8")
    (folder / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"letter.pdf.md": SidecarRecord(source_file="letter.pdf")}),
        encoding="utf-8",
    )
    (folder / "notes.txt").write_bytes("Gr\xfc\xdfe".encode("latin-1"))

    def served(name):
        return dispatch(tmp_path, _req("GET", f"/api/file?path={UNIT}/{name}"))

    assert served("unit_summary.md").content_type == "text/markdown; charset=utf-8"
    assert served("analysis.json").content_type == "application/json; charset=utf-8"
    assert served("letter.pdf.md").content_type == "text/markdown; charset=utf-8"
    # An attachment's bytes are the sender's: no claim about their encoding.
    assert served("notes.txt").content_type == "text/plain"


# -- Content-Disposition --------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "a\r\nSet-Cookie: x=1.txt",
        "tab\there.txt",
        'quote"d.txt',
        "Rechnung für März.pdf",
    ],
)
def test_a_filename_cannot_split_or_break_the_disposition_header(tmp_path, name):
    """id: ADR-0009"""
    folder = unit(
        tmp_path, UNIT, [Participant("Anna", "anna@example.test", "sender")], [event()]
    )
    (folder / name).write_bytes(b"x")
    from urllib.parse import quote

    served = dispatch(
        tmp_path, _req("GET", f"/api/file?path={quote(UNIT + '/' + name)}")
    )

    assert served.status == 200, served.body
    for header, value in response_headers(served):
        assert not any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value), (
            header,
            value,
        )
        assert all(ord(ch) < 0x80 for ch in value), (header, value)
    disposition = served.extra_headers["Content-Disposition"]
    plain, _, extended = disposition.partition("; filename*=UTF-8''")
    assert plain.startswith('inline; filename="') and plain.endswith('"')
    inner = plain[len('inline; filename="') : -1]
    assert '"' not in inner and "\\" not in inner
    assert extended and all(ch.isalnum() or ch in "%!#$&+-.^_`|~" for ch in extended), (
        extended
    )


def test_a_non_ascii_filename_keeps_its_name_in_filename_star(tmp_path):
    """id: ADR-0009"""
    folder = unit(
        tmp_path, UNIT, [Participant("Anna", "anna@example.test", "sender")], [event()]
    )
    (folder / "März.pdf").write_bytes(b"x")
    from urllib.parse import quote, unquote

    served = dispatch(
        tmp_path, _req("GET", f"/api/file?path={quote(UNIT + '/März.pdf')}")
    )
    disposition = served.extra_headers["Content-Disposition"]
    assert unquote(disposition.split("filename*=UTF-8''", 1)[1]) == "März.pdf"


# -- malformed JSON values ----------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "body", "named"),
    [
        ("/api/query", {"person": 5}, "person"),
        ("/api/query", {"kinds": [{"a": 1}]}, "kinds"),
        ("/api/query", {"limit": "lots"}, "limit"),
        ("/api/query/save", {"name": "weekly", "limit": "lots"}, "limit"),
        ("/api/query/save", {"name": "weekly", "spec": {"person": 3}}, "person"),
        ("/api/query/save", {"name": "weekly", "spec": [1]}, "spec"),
        ("/api/people/keep", {"name": "Menu 1", "addresses": 7}, "addresses"),
        ("/api/people/save", {"name": "Menu 1", "aliases": {"a": 1}}, "aliases"),
        ("/api/annotate", {"path": UNIT, "with": 3}, "with"),
        ("/api/reanalyze", {"paths": 9}, "paths"),
    ],
)
def test_a_malformed_value_is_a_400_with_a_message(tmp_path, path, body, named):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    before = (root / "people.json").read_bytes()

    answered = dispatch(root, _req("POST", path, body))

    assert answered.status == 400, answered.body
    message = json.loads(answered.body)["error"]
    assert named in message
    assert (root / "people.json").read_bytes() == before


def test_an_unforeseen_failure_answers_instead_of_dropping_the_connection(
    tmp_path, monkeypatch
):
    """id: ADR-0009"""
    root = _archive(tmp_path)

    def broken(*_args, **_kwargs):
        raise RuntimeError("archive text that must not be echoed")

    monkeypatch.setattr(serve_http, "_handle_query_get", broken)

    answered = dispatch(root, _req("GET", "/api/queries"))

    assert answered.status == 500
    message = json.loads(answered.body)["error"]
    assert "RuntimeError" in message
    assert "must not be echoed" not in message


# -- HEAD -------------------------------------------------------------------------


def test_head_answers_like_get(tmp_path, built_page):
    """id: ADR-0009"""
    for page in ("/", "/query", f"/app/assets/{ASSETS[0]}", "/api/lookups"):
        got = dispatch(tmp_path, _req("GET", page))
        head = dispatch(tmp_path, _req("HEAD", page))
        assert head.status == got.status == 200, page
        assert head.content_type == got.content_type
        assert response_headers(head) == response_headers(got)


def test_head_on_the_wire_sends_no_body(tmp_path, settings_for):
    """id: ADR-0009"""
    with _live(tmp_path, settings_for) as port:
        got = _exchange(
            port,
            f"GET / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode(),
            root=tmp_path,
        )
        head = _exchange(
            port,
            f"HEAD / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode(),
            root=tmp_path,
        )
    got_status, got_headers, got_body = _split(got)
    head_status, head_headers, head_body = _split(head)
    assert " 200 " in head_status and " 200 " in got_status
    assert head_body == b""
    assert (
        head_headers["content-length"]
        == str(len(got_body))
        == got_headers["content-length"]
    )
    assert head_headers["content-type"] == "text/html; charset=utf-8"
    assert head_headers["x-frame-options"] == "DENY"


# -- a refused bind -----------------------------------------------------------------


def test_a_refused_address_exits_non_zero(tmp_path, settings_for, capsys, monkeypatch):
    """id: ADR-0009"""
    monkeypatch.delenv("CORPUS_SERVE_CONTAINER", raising=False)
    with pytest.raises(SystemExit) as stopped:
        run_serve(
            settings_for(tmp_path), SimpleNamespace(bind_host="0.0.0.0", bind_port=8765)
        )
    assert stopped.value.code not in (0, None)
    assert "loopback" in capsys.readouterr().out


def test_a_port_in_use_exits_non_zero_with_a_message(tmp_path, settings_for, capsys):
    """id: ADR-0009"""
    taken = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        with pytest.raises(SystemExit) as stopped:
            run_serve(
                settings_for(tmp_path),
                SimpleNamespace(
                    bind_host="127.0.0.1",
                    bind_port=port,
                    tls_dir=str(tmp_path / "tls"),
                ),
            )
    finally:
        taken.close()
    assert stopped.value.code not in (0, None)
    out = capsys.readouterr().out
    assert str(port) in out
    assert "in use" in out
    assert "--port" in out


# -- framing ------------------------------------------------------------------------


def test_every_workshop_page_refuses_to_be_framed(tmp_path):
    """id: ADR-0009"""
    for page in sorted(serve_http.APP_PAGES):
        sent = dict(response_headers(dispatch(tmp_path, _req("GET", page))))
        assert sent["Content-Security-Policy"] == "frame-ancestors 'none'", page
        assert sent["X-Frame-Options"] == "DENY", page


def test_a_previewed_mail_keeps_its_own_policy(tmp_path):
    """The Message tab frames /api/file; ``frame-ancestors 'none'`` there would blank it.

    id: ADR-0009
    """
    folder = unit(
        tmp_path, UNIT, [Participant("Anna", "anna@example.test", "sender")], [event()]
    )
    (folder / "message_body.html").write_bytes(b"<p>hello</p>")
    sent = dict(
        response_headers(
            dispatch(tmp_path, _req("GET", f"/api/file?path={UNIT}/message_body.html"))
        )
    )
    assert "frame-ancestors" not in sent["Content-Security-Policy"]
    assert "X-Frame-Options" not in sent


# -- the Origin/Referer gate: decided 16 November -------------------------------------


def test_a_write_with_neither_origin_nor_referer_is_accepted(tmp_path):
    """Module 6 of the old decision list: the owner calls the API from scripts.

    id: ADR-0009
    """
    root = _archive(tmp_path)
    request = ServeRequest(
        "POST",
        "/api/people/ignore",
        json.dumps({"name": "Menu 1"}).encode("utf-8"),
        {"Host": "127.0.0.1:8765"},
    )
    assert dispatch(root, request).status == 200


@pytest.mark.parametrize(
    "header",
    [
        {"Origin": "http://elsewhere.example"},
        {"Referer": "http://elsewhere.example/page"},
    ],
)
def test_a_write_from_a_foreign_page_is_refused(tmp_path, header):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    before = (root / "people.json").read_bytes()
    answered = dispatch(
        root, _req("POST", "/api/people/ignore", {"name": "Menu 1"}, header)
    )
    assert answered.status == 403
    assert (root / "people.json").read_bytes() == before


# -- the Origin of a write against the Host of the same request (ADR-0019) ------------


def _write_on_the_wire(root, port: int, head: list[str]) -> tuple[str, bytes]:
    """A POST that ignores "Menu 1", with exactly the headers ``head``."""
    body = json.dumps({"name": "Menu 1"}).encode("utf-8")
    lines = [
        "POST /api/people/ignore HTTP/1.1",
        *head,
        "Content-Type: application/json",
        f"Content-Length: {len(body)}",
        "Connection: close",
    ]
    raw = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body
    status, _headers, answered = _split(_exchange(port, raw, root=root))
    return status, answered


# The Host names port 8447 while the server listens on a port that the kernel
# picked, as the container does behind a published port.
ACCEPTED_WRITES = {
    "origin": ["Host: 127.0.0.1:8447", "Origin: https://127.0.0.1:8447"],
    "referer": ["Host: 127.0.0.1:8447", "Referer: https://127.0.0.1:8447/queue?a=1"],
    "localhost": ["Host: localhost:8447", "Origin: https://localhost:8447"],
    "ipv6": ["Host: [::1]:8447", "Origin: https://[::1]:8447"],
    "default port left out of origin": [
        "Host: 127.0.0.1:443",
        "Origin: https://127.0.0.1",
    ],
    "default port left out of host": [
        "Host: 127.0.0.1",
        "Referer: https://127.0.0.1:443/",
    ],
    "neither": ["Host: 127.0.0.1:8447"],
}


@pytest.mark.parametrize("head", ACCEPTED_WRITES.values(), ids=ACCEPTED_WRITES.keys())
def test_a_write_whose_origin_names_its_host_is_accepted(tmp_path, settings_for, head):
    """id: ADR-0019"""
    _archive(tmp_path)
    with _live(tmp_path, settings_for) as port:
        assert port != 8447
        status, body = _write_on_the_wire(tmp_path, port, head)
    assert " 200 " in status, body


HOST = "Host: 127.0.0.1:8447"
ORIGIN = "Origin: https://127.0.0.1:8447"
REFUSED_WRITES = {
    "null": [HOST, "Origin: null"],
    "empty origin": [HOST, "Origin:"],
    "http": [HOST, "Origin: http://127.0.0.1:8447"],
    "another port": [HOST, "Origin: https://127.0.0.1:8443"],
    "another loopback name": [HOST, "Origin: https://localhost:8447"],
    "foreign origin": [HOST, "Origin: https://evil.example:8447"],
    "user info": [HOST, "Origin: https://user@127.0.0.1:8447"],
    "http referer": [HOST, "Referer: http://127.0.0.1:8447/"],
    "referer port": [HOST, "Referer: https://127.0.0.1:8443/"],
    "referer user info": [HOST, "Referer: https://user:pw@127.0.0.1:8447/"],
    "referer malformed": [HOST, "Referer: https://[::1/"],
    "null beside a good referer": [HOST, "Origin: null", f"Referer: {ORIGIN[8:]}/"],
    "no host": [ORIGIN],
    "malformed host": ["Host: user@127.0.0.1:8447", ORIGIN],
    "path in host and no origin": ["Host: 127.0.0.1/evil.example"],
    "list in host and no origin": ["Host: 127.0.0.1:8447, evil.example"],
    "user info in host and no origin": ["Host: evil.example@127.0.0.1"],
    "malformed port of host": ["Host: 127.0.0.1:x", "Origin: https://127.0.0.1:x"],
    "foreign host": ["Host: evil.example:8447", "Origin: https://evil.example:8447"],
    "two hosts": [HOST, HOST, ORIGIN],
    "two hosts and no origin": [HOST, "Host: evil.example"],
    "two origins": [HOST, ORIGIN, ORIGIN],
    "two referers": [
        HOST,
        "Referer: https://127.0.0.1:8447/",
        "referer: https://evil.example/",
    ],
}


@pytest.mark.parametrize("head", REFUSED_WRITES.values(), ids=REFUSED_WRITES.keys())
def test_a_write_whose_origin_does_not_name_its_host_is_refused(
    tmp_path, settings_for, head
):
    """id: ADR-0019"""
    root = _archive(tmp_path)
    before = (root / "people.json").read_bytes()
    with _live(tmp_path, settings_for) as port:
        status, body = _write_on_the_wire(tmp_path, port, head)
    assert " 403 " in status, body
    assert (root / "people.json").read_bytes() == before


def test_serve_in_the_image_says_that_the_host_publishes_another_port(
    tmp_path, settings_for, capsys, monkeypatch
):
    """id: ADR-0019"""

    class Stopped:
        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    monkeypatch.setenv("CORPUS_SERVE_CONTAINER", "1")
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.setattr(serve_http, "make_server", lambda *args, **kw: Stopped())
    run_serve(
        settings_for(tmp_path),
        SimpleNamespace(bind_host=None, bind_port=None, tls_dir=str(tmp_path / "tls")),
    )
    out = capsys.readouterr().out
    assert "https://0.0.0.0:8443" in out
    assert "https://127.0.0.1:8447" in out


@pytest.mark.parametrize("length", ["²", "1²"])
def test_a_content_length_of_other_digits_is_a_400(tmp_path, length):
    """id: ADR-0009"""
    from email_to_disk.serve.http import preflight

    refused = preflight(_req("POST", "/api/query", headers={"Content-Length": length}))

    assert refused is not None and refused.status == 400


def test_a_number_of_other_digits_is_a_400(tmp_path):
    """id: ADR-0009"""
    answered = dispatch(tmp_path, _req("POST", "/api/query", {"limit": "²"}))

    assert answered.status == 400, answered.body


@pytest.mark.parametrize("failing", ["receive_upload", "preflight"])
def test_a_failure_outside_dispatch_answers_500_without_a_path(
    tmp_path, settings_for, monkeypatch, capsys, failing
):
    """id: ADR-0009"""

    def fail(*args, **kwargs):
        raise OSError(f"no space left: {tmp_path}/secret")

    monkeypatch.setattr(f"email_to_disk.serve.http.{failing}", fail)
    method = "PUT" if failing == "receive_upload" else "GET"
    with _live(tmp_path, settings_for) as port:
        reply = _exchange(
            port,
            f"{method} /import/a/files/b HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n"
            "Content-Length: 0\r\n\r\n".encode(),
            root=tmp_path,
        )

    status, _headers, body = _split(reply)
    assert " 500 " in status
    assert b"OSError" in body and b"secret" not in body
    printed = capsys.readouterr().out
    assert f"{method} failed with OSError" in printed and "secret" not in printed


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_a_large_file_arrives_whole_on_the_wire(tmp_path, settings_for, method):
    """id: ADR-0009"""
    data = bytes(range(256)) * 12_000
    folder = unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event()],
    )
    (folder / "v.mp4").write_bytes(data)
    with _live(tmp_path, settings_for) as port:
        reply = _exchange(
            port,
            f"{method} /api/file?path=2024-01-15_0930_a_1001/v.mp4 HTTP/1.0\r\n"
            f"Host: 127.0.0.1:{port}\r\n\r\n".encode(),
            root=tmp_path,
        )

    status, headers, body = _split(reply)
    assert " 200 " in status
    assert headers["content-length"] == str(len(data))
    assert body == (data if method == "GET" else b"")
