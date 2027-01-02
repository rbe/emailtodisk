"""The sign-in at the login service rbe/orgme-login, with a stand-in for that service."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import http.server
import json
import re
import ssl
import threading
import urllib.parse
from types import SimpleNamespace

import pytest

from email_to_disk.serve import http as serve_http
from email_to_disk.serve.http import make_server, run_serve
from email_to_disk.serve.login_gate import LoginGate, step_cookie
from email_to_disk.serve.login_service import LoginService, login_service_from
from email_to_disk.serve.tls import certificate_files, server_context
from tests.test_serve import _archive
from tests.test_serve_webpage import WARC, _archive as _warc_archive, _page

SECRET = "5" * 64
TOKEN = "f" * 64
DATA = "/api/people"
HTML = {"Accept": "text/html"}


def _webpage_archive(folder):
    """One stored page that links to a second one, which links back."""
    second = b'<a href="https://example.org/start">back</a>'
    extra = [("https://example.org/about", second, "text/html")]
    return _warc_archive(folder, _page('<a href="/about">about</a>', extra=extra))


class FakeLogin(http.server.BaseHTTPRequestHandler):
    """The login service as serve sees it. It takes one code and gives one token."""

    def do_GET(self):  # noqa: N802
        self.send(200, {"name": "login"})

    def do_POST(self):  # noqa: N802
        text = self.rfile.read(int(self.headers["Content-Length"])).decode()
        form = dict(urllib.parse.parse_qsl(text))
        name = base64.b64encode(f"emailtodisk:{SECRET}".encode()).decode()
        if self.headers["Authorization"] != f"Basic {name}":
            self.send(401, {"error": "invalid_client"})
        elif self.path == "/introspection":
            self.server.questions += 1
            known = form["token"] == "the-token"
            self.send(200, {"active": known and self.server.active})
        else:
            self.server.exchanges.append(form)
            if form["code"] == "the-code":
                self.send(200, {"access_token": self.server.token})
            else:
                self.send(400, {"error": "invalid_grant"})

    def send(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


class Answer:
    def __init__(self, answer):
        self.status = answer.status
        self.headers = answer.headers
        self.text = answer.read().decode("utf-8", "replace")
        self.location = answer.headers.get("Location", "")
        self.set_cookies = answer.headers.get_all("Set-Cookie", [])

    def cookie(self):
        """What the browser sends next."""
        return {"Cookie": "; ".join(line.split(";")[0] for line in self.set_cookies)}

    def query(self):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.location).query))


class Serve:
    """A running ``corpus serve`` with a sign-in, and a browser for it."""

    def __init__(self, folder, settings, stop, token=""):
        self._stop = stop
        tls = server_context(*certificate_files(folder))
        (folder / "secret").write_text(f"{SECRET}\n", encoding="utf-8")
        self.login = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeLogin)
        self.login.socket = tls.wrap_socket(self.login.socket, server_side=True)
        self.login.active, self.login.questions, self.login.exchanges = True, 0, []
        self.login.token = "the-token"
        self.now, self.log = 0.0, []
        address = f"https://127.0.0.1:{self.login.server_address[1]}"
        self.service = LoginService(folder, address, clock=lambda: self.now)
        gate = LoginGate(self.service, self.log.append)
        httpd = make_server(settings, "127.0.0.1", 0, tls, token=token, login=gate)
        for server in (self.login, httpd):
            self._run(server)
        self.port = httpd.server_address[1]
        self.base = f"https://127.0.0.1:{self.port}"
        self._trusted = ssl.create_default_context(cafile=str(folder / "cert.pem"))

    def _run(self, server):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self._stop(server.server_close)
        self._stop(server.shutdown)

    def ask(self, path, headers=None, method="GET", body=None):
        connection = http.client.HTTPSConnection(
            "127.0.0.1", self.port, timeout=20, context=self._trusted
        )
        raw = None if body is None else json.dumps(body)
        try:
            connection.request(method, path, raw, dict(headers or {}))
            return Answer(connection.getresponse())
        finally:
            connection.close()

    def sign_in(self, to="/"):
        start = self.ask("/login?" + urllib.parse.urlencode({"to": to}))
        back = self.come_back(start)
        return start, back, back.cookie()

    def come_back(self, start, code="the-code", cookies=None):
        query = urllib.parse.urlencode({"code": code, "state": start.query()["state"]})
        own = start.cookie() if cookies is None else cookies
        return self.ask(f"/login/callback?{query}", own)


@pytest.fixture
def started(tmp_path, settings_for, request):
    """Starts serve over an invented archive."""

    def start(archive=_archive, token=""):
        root = archive(tmp_path / "archive")
        folder = tmp_path / "client"
        folder.mkdir()
        return Serve(folder, settings_for(root), request.addfinalizer, token)

    (tmp_path / "archive").mkdir()
    return start


def test_a_sign_in_opens_the_wanted_page_with_a_token_as_a_cookie(started):
    """id: ADR-0019"""
    serve = started()
    start, back, signed_in = serve.sign_in("/unit?path=a%20b&tab=files")
    assert start.location.startswith("https://localhost:8453/auth?")
    query = start.query()
    assert query["client_id"] == "emailtodisk"
    assert query["redirect_uri"] == f"{serve.base}/login/callback"
    assert (back.status, back.location) == (303, "/unit?path=a%20b&tab=files")
    sent = serve.login.exchanges
    # The gate runs once for each request, because a code works only once.
    assert len(sent) == 1
    digest = hashlib.sha256(sent[0]["code_verifier"].encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    assert challenge == query["code_challenge"]
    cookie = next(line for line in back.set_cookies if "the-token" in line)
    assert cookie.startswith("__Host-emailtodisk-login-token=the-token; ")
    for part in ("HttpOnly", "Secure", "SameSite=Lax", "Path=/"):
        assert part in cookie
    assert serve.ask(DATA, signed_in).status == 200


@pytest.mark.parametrize(
    "to",
    [
        "https://example.org",
        "//example.org",
        "/\\example.org",
        "/.//example.org",
        "/a/..//example.org",
        "/a\r\nX-Header: b",
        "/login?to=/login",
        "/" + "a" * 500,
    ],
)
def test_it_goes_back_only_to_a_page_of_serve(started, to):
    """id: ADR-0019"""
    assert started().sign_in(to)[1].location == "/"


def test_localhost_leads_to_the_address_that_the_service_knows(started):
    """id: ADR-0019"""
    serve = started()
    answer = serve.ask("/login?to=/notes", {"Host": f"localhost:{serve.port}"})
    assert answer.location == f"{serve.base}/login?to=%2Fnotes"


def test_an_answer_that_this_browser_did_not_ask_for_is_refused(started):
    """id: ADR-0019"""
    serve = started()
    start = serve.ask("/login")
    state = start.query()["state"]
    refused = [
        serve.come_back(start, cookies={}),
        serve.ask("/login/callback?code=the-code&state=other", start.cookie()),
        serve.ask(f"/login/callback?error=denied&state={state}", start.cookie()),
        serve.come_back(start, code="old"),
    ]
    for answer in refused:
        assert answer.status == 400
        assert "the-token" not in str(answer.set_cookies)
    unknown = "login: 400 no sign-in of this browser"
    old = "login: 400 the login service refused the code"
    assert serve.log == [unknown, unknown, unknown, old]


@pytest.mark.parametrize(
    "step", ["[" * 2500, '{"state": "\\ud800", "verifier": "v", "page": "/"}']
)
def test_a_damaged_cookie_starts_the_sign_in_again(started, step):
    """id: ADR-0019"""
    cookie = base64.urlsafe_b64encode(step.encode()).decode().rstrip("=")
    back = "/login/callback?code=the-code&state=the-state"
    sent = {"Cookie": f"{step_cookie('the-state')}={cookie}"}
    assert started().ask(back, sent).status == 400


def test_a_token_that_is_no_token_goes_into_no_header(started):
    """id: ADR-0019"""
    serve = started()
    serve.login.token = "a\r\nX-Evil: 1"
    answer = serve.come_back(serve.ask("/login"))
    assert (answer.status, answer.headers["X-Evil"]) == (503, None)


def test_two_tabs_sign_in_and_only_three_open_sign_ins_stay(started):
    """id: ADR-0019"""
    serve = started()
    tabs = [serve.ask("/login?to=/notes"), serve.ask("/login?to=/query")]
    both = {"Cookie": "; ".join(tab.cookie()["Cookie"] for tab in tabs)}
    pages = [serve.come_back(tab, cookies=both).location for tab in tabs]
    assert pages == ["/notes", "/query"]
    steps = "; ".join(f"__Host-emailtodisk-login-step-{n}=x" for n in range(4))
    cookies = serve.ask("/login", {"Cookie": steps}).set_cookies
    dropped = [line.split("=")[0][-1] for line in cookies if "Max-Age=0" in line]
    assert dropped == ["0", "1"]


def test_each_request_needs_a_sign_in_except_for_the_health(started):
    """id: ADR-0019"""
    serve = started()
    refused = serve.ask(DATA)
    assert (refused.status, refused.headers["WWW-Authenticate"]) == (401, "Bearer")
    assert list(json.loads(refused.text)) == ["error"]
    wrong = {"Cookie": "__Host-emailtodisk-login-token=other"}
    assert serve.ask(DATA, wrong).status == 401
    for path in ("/api/file?path=a", "/app/assets/index.js", "/tools", "/nowhere"):
        assert serve.ask(path).status == 401
    assert serve.ask(DATA, method="HEAD").status == 401
    for method, path in (("POST", "/health"), ("PUT", "/import/a/files/b")):
        assert serve.ask(path, method=method, body={}).status == 401
    assert serve.ask("/health").status == 200
    assert serve.ask("/login", method="POST").status == 405


def test_a_page_leads_to_the_sign_in_and_a_frame_does_not(started):
    """id: ADR-0019"""
    serve = started()
    page = serve.ask("/query?q=a", HTML)
    assert page.location == "/login?to=%2Fquery%3Fq%3Da"
    navigation = {"Sec-Fetch-Mode": "navigate"}
    top = serve.ask("/query", {**navigation, "Sec-Fetch-Dest": "document"})
    assert top.status == 303
    frame = serve.ask("/query", {**navigation, "Sec-Fetch-Dest": "iframe"})
    assert frame.status == 401


def test_the_page_learns_the_address_of_the_sign_out(started, tmp_path, monkeypatch):
    """id: ADR-0019"""
    serve = started()
    (tmp_path / "index.html").write_text("<head><title>a</title></head>", "utf-8")
    monkeypatch.setattr(serve_http, "APP_DIR", tmp_path)
    page = serve.ask("/query", serve.sign_in()[2])
    named = '<meta name="login-service" content="https://localhost:8453"></head>'
    assert page.text == f"<head><title>a</title>{named}"


def test_another_site_cannot_send_a_request(started):
    """id: ADR-0019"""
    serve = started()
    signed_in = serve.sign_in()[2]
    for origin in ("https://127.0.0.1:1", "https://example.org", "null"):
        headers = {**signed_in, "Origin": origin}
        assert serve.ask("/api/timeline", headers, "POST", {}).status == 403
    own = {**signed_in, "Origin": serve.base}
    assert serve.ask("/api/timeline", own, "POST", {}).status == 200
    for host in ("example.org", "[::1]:8447"):
        for path in (DATA, "/login"):
            assert serve.ask(path, {**signed_in, "Host": host}).status == 403


def test_a_sign_out_counts_within_a_minute_and_one_question_serves_a_minute(started):
    """id: ADR-0019"""
    serve = started()
    signed_in = serve.sign_in()[2]
    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(lambda _: serve.ask(DATA, signed_in), range(3)))
    assert [answer.status for answer in answers] == [200, 200, 200]
    assert serve.login.questions == 1
    serve.login.active = False
    serve.now = 59.0
    assert serve.ask(DATA, signed_in).status == 200
    serve.now = 60.0
    assert serve.ask(DATA, signed_in).status == 401


def test_made_up_cookies_do_not_fill_the_memory(tmp_path, monkeypatch):
    """id: ADR-0019"""
    service = LoginService(tmp_path, "https://127.0.0.1:1")
    monkeypatch.setattr(service, "_ask_is_active", lambda token: False)
    for number in range(250):
        service.is_active(str(number))
    assert len(service._kept) == 200


def test_a_silent_service_lets_nobody_in_and_says_so(started):
    """id: ADR-0019"""
    serve = started()
    signed_in = serve.sign_in()[2]
    serve.login.shutdown()
    serve.login.server_close()
    assert serve.ask(DATA, signed_in).status == 503
    assert serve.ask("/login", HTML).status == 503
    page = serve.ask("/", {**signed_in, **HTML})
    assert (page.status, "make run" in page.text) == (503, True)
    assert serve.log == ["login service: no answer (ConnectionRefusedError)"] * 3


def test_a_program_uses_the_token_and_a_browser_the_sign_in(started):
    """id: ADR-0019"""
    serve = started(token=TOKEN)
    assert serve.ask(DATA, {"Authorization": f"Bearer {TOKEN}"}).status == 200
    assert serve.ask(DATA, {"Authorization": "Bearer x"}).status == 401
    assert serve.ask(DATA, serve.sign_in()[2]).status == 200


def test_a_link_in_the_frame_of_a_stored_page_needs_no_cookie(started):
    """A browser sends no cookie from a sandboxed frame, so the link carries a pass.

    id: ADR-0019
    """
    serve = started(archive=_webpage_archive)
    page = serve.ask(f"/api/webpage?path={WARC}", serve.sign_in()[2])
    link = re.search(r'href="(/api/webpage\?[^"]*)"', page.text)[1]
    link = link.replace("&amp;", "&")
    linked = serve.ask(link)
    assert linked.status == 200
    link_pass = urllib.parse.parse_qs(link.partition("?")[2])["pass"][0]
    assert f"pass={link_pass}" in linked.text

    refused = (
        f"{DATA}?pass={link_pass}",
        f"/api/webpage?path={WARC}&pass=x",
        # Another stored page: a hostile page may send its own pass away.
        f"/api/webpage?path=2024-01-16_0930_other/start.warc&pass={link_pass}",
    )
    for path in refused:
        assert serve.ask(path).status == 401
    assert serve.ask(link, method="POST").status == 401
    serve.login.active = False
    serve.now = 60.0
    assert serve.ask(link).status == 401


def test_only_a_serve_that_runs_alone_has_a_sign_in(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0019"""
    gates = []

    def stopped(*args, login=None, **named):
        gates.append(login)
        raise OSError

    monkeypatch.setattr(serve_http, "make_server", stopped)
    monkeypatch.setenv("CORPUS_SERVE_TLS_DIR", str(tmp_path / "tls"))
    monkeypatch.delenv("ORGME_TOKEN_FILE", raising=False)
    monkeypatch.delenv("ORGME_SUBSYSTEM_DIR", raising=False)
    monkeypatch.setenv("ORGME_LOGIN_CLIENT_DIR", str(tmp_path))
    arguments = SimpleNamespace(bind_host=None, bind_port=None)
    with pytest.raises(SystemExit):
        run_serve(settings_for(tmp_path), arguments)
    monkeypatch.setenv("ORGME_SUBSYSTEM_DIR", str(tmp_path))
    with pytest.raises(SystemExit):
        run_serve(settings_for(tmp_path), arguments)
    assert [gate is not None for gate in gates] == [True, False]


def test_the_service_has_an_https_address(tmp_path, settings_for, monkeypatch, capsys):
    """id: ADR-0019"""
    env = {"ORGME_LOGIN_CLIENT_DIR": "/x", "ORGME_LOGIN_URL": "http://127.0.0.1:1"}
    with pytest.raises(ValueError, match="not an https address"):
        login_service_from(env)
    monkeypatch.delenv("ORGME_SUBSYSTEM_DIR", raising=False)
    monkeypatch.setenv("CORPUS_SERVE_TLS_DIR", str(tmp_path / "tls"))
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit):
        run_serve(settings_for(tmp_path), None)
    assert "ORGME_LOGIN_URL is not an https address" in capsys.readouterr().out
