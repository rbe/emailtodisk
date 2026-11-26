"""``import-url --cookies/--user/--header``: a login sent to the typed origin and nowhere else.

Decided 13 and 17 November (``docs/DECISIONS.md`` → Next, module 7). Over the
wire against loopback HTTPS sites on the hermetic test network of
``test_import_url_hosts`` (a resolver table, a connection guard that lets only
127.0.0.1 through, a certificate made for the module). Nothing here can reach
a network, and every site records every header it is sent.
"""

from __future__ import annotations

import base64
import io
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

from email_to_disk.acquire import url_login
from email_to_disk.acquire.import_url import UrlImportError, run_url_import
from email_to_disk.acquire.url_login import (
    Login,
    LoginRefused,
    load_cookies,
    login_from_options,
)
from email_to_disk.cli import build_parser, run_import_url
from tests import test_import_url_hosts as hosts
from tests.test_import_url_hosts import (
    Tls,
    _Server,
    assert_nowhere_on_disk,
    html_page,
    metadata_of,
)

# The hermetic network and the module's certificate, found by pytest under these names.
network = hosts.network
tls = hosts.tls

PASSWORD = "pw-4711-geheim"
HEADER_VALUE = "Bearer tok-0815-geheim"
COOKIE_VALUE = "cookie-1234-geheim"
FOREIGN_COOKIE = "foreign-5678-geheim"
PRIVATE_COOKIE = "private-9999-geheim"
SECRETS = (
    PASSWORD,
    HEADER_VALUE.split()[1],
    COOKIE_VALUE,
    FOREIGN_COOKIE,
    PRIVATE_COOKIE,
)
BASIC = "Basic " + base64.b64encode(f"anna:{PASSWORD}".encode()).decode("ascii")


# ---------------------------------------------------------------------------
# Sites that record every header
# ---------------------------------------------------------------------------


class _Recorder(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        site: Site = self.server.site  # type: ignore[attr-defined]
        site.requests.append((self.path, dict(self.headers.items())))
        status, headers, body = site.routes.get(self.path, (404, {}, b"not here"))
        if site.wants and not all(
            self.headers.get(k) == v for k, v in site.wants.items()
        ):
            status, headers, body = 401, {"WWW-Authenticate": 'Basic realm="t"'}, b""
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        pass


class Site:
    def __init__(self, tls: Tls) -> None:
        import ssl

        self.routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.requests: list[tuple[str, dict[str, str]]] = []
        #: Headers this site insists on; without them it answers 401.
        self.wants: dict[str, str] = {}
        server = _Server(("127.0.0.1", 0), _Recorder)
        server.site = self  # type: ignore[attr-defined]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(tls.cert, tls.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        self.port = server.server_address[1]
        self.url = f"https://127.0.0.1:{self.port}"
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()

    def header(self, path: str, name: str) -> str | None:
        return next((h.get(name) for p, h in self.requests if p == path), "not asked")

    def sent(self, name: str) -> list[str | None]:
        return [headers.get(name) for _path, headers in self.requests]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


@pytest.fixture
def sites(tls, network, monkeypatch):
    import ssl

    monkeypatch.setattr(
        ssl,
        "_create_default_https_context",
        lambda: ssl.create_default_context(cafile=str(tls.ca)),
    )
    opened: list[Site] = []

    def make() -> Site:
        site = Site(tls)
        opened.append(site)
        return site

    yield make
    for site in opened:
        site.close()


def page(*links: str):
    return (
        200,
        {"Content-Type": "text/html; charset=utf-8"},
        html_page("Mitglieder", *links),
    )


def pdf(tag: str):
    return (200, {"Content-Type": "application/pdf"}, f"%PDF-1.4 {tag}".encode())


def redirect(location: str):
    return (302, {"Location": location}, b"")


def members_area(start: Site, other: Site) -> str:
    """A page on the typed origin, its own links, a public site's, and redirects both ways.

    ``/files/away.pdf`` redirects off the origin; the public site's
    ``/back.pdf`` redirects onto it. Returns the public site's base URL.
    """
    public = f"https://files.example:{other.port}"
    start.routes["/"] = page(
        "/files/own.pdf",
        "/files/moved.pdf",
        "/files/away.pdf",
        f"{public}/public.pdf",
        f"{public}/back.pdf",
    )
    start.routes["/files/own.pdf"] = pdf("own")
    start.routes["/files/moved.pdf"] = redirect("/files/here.pdf")
    start.routes["/files/here.pdf"] = pdf("here")
    start.routes["/files/came-back.pdf"] = pdf("came back")
    start.routes["/files/away.pdf"] = redirect(f"{public}/away.pdf")
    other.routes["/public.pdf"] = pdf("public")
    other.routes["/away.pdf"] = pdf("away")
    other.routes["/back.pdf"] = redirect(f"{start.url}/files/came-back.pdf")
    return public


def assert_only_the_typed_origin_got(
    start: Site, other: Site, name: str, value: str
) -> None:
    assert start.header("/", name) == value
    assert start.header("/files/own.pdf", name) == value
    # A redirect that stays on the origin keeps it.
    assert start.header("/files/moved.pdf", name) == value
    assert start.header("/files/here.pdf", name) == value
    # One that arrives from another origin does not pick it up again.
    assert start.header("/files/came-back.pdf", name) is None
    # Another origin gets none of it: a link, a redirect off the origin, a redirect's start.
    assert other.sent(name) == [None, None, None]
    assert sorted(path for path, _ in other.requests) == [
        "/away.pdf",
        "/back.pdf",
        "/public.pdf",
    ]


def cookie_file(path: Path) -> Path:
    """A browser export: the origin's session cookie, a path-bound one, another host's, an expired one."""
    lines = [
        "# Netscape HTTP Cookie File",
        f"127.0.0.1\tFALSE\t/\tTRUE\t0\tsession\t{COOKIE_VALUE}",
        f"127.0.0.1\tFALSE\t/private\tTRUE\t0\tprivate\t{PRIVATE_COOKIE}",
        f"files.example\tFALSE\t/\tTRUE\t0\tforeign\t{FOREIGN_COOKIE}",
        "127.0.0.1\tFALSE\t/\tTRUE\t1\texpired\tlong-gone",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Over the wire
# ---------------------------------------------------------------------------


def test_basic_authorization_goes_to_the_typed_origin_only(
    tmp_path, settings_for, sites, capsys
):
    """id: ADR-0005"""
    start, other = sites(), sites()
    members_area(start, other)
    start.wants = {"Authorization": BASIC}
    login = login_from_options(user="anna", env={"IMPORT_URL_PASSWORD": PASSWORD})

    unit_dir = run_url_import(
        settings_for(tmp_path / "archive"), f"{start.url}/", login=login
    )

    assert_only_the_typed_origin_got(start, other, "Authorization", BASIC)
    assert set(metadata_of(unit_dir)["documents"]) == {
        "page.html",
        "own.pdf",
        "here.pdf",
        "away.pdf",
        "public.pdf",
    }
    out = capsys.readouterr().out
    assert f"Logging in with Basic authorization, sent to {start.url} only." in out
    # The way back onto the origin came without a login, so the site refused it,
    # and the run does not blame a login it did not send there.
    assert "/back.pdf returned HTTP 401\n" in out
    for secret in SECRETS:
        assert secret not in out
    assert_nowhere_on_disk(tmp_path, PASSWORD, BASIC.split()[1])


def test_a_header_goes_to_the_typed_origin_only(tmp_path, settings_for, sites, capsys):
    """id: ADR-0005"""
    start, other = sites(), sites()
    members_area(start, other)
    login = login_from_options(
        header="X-Api-Key", env={"IMPORT_URL_HEADER_VALUE": HEADER_VALUE}
    )

    run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/", login=login)

    assert_only_the_typed_origin_got(start, other, "X-Api-Key", HEADER_VALUE)
    out = capsys.readouterr().out
    assert "Logging in with header X-Api-Key" in out
    assert HEADER_VALUE.split()[1] not in out
    assert_nowhere_on_disk(tmp_path, HEADER_VALUE.split()[1])


def test_only_the_cookies_for_the_typed_origin_are_sent_and_only_there(
    tmp_path, settings_for, sites, capsys
):
    """``HTTPCookieProcessor`` would have sent the jar's `files.example`
    cookie to the public site: the jar is asked per request, on the origin only.

    id: ADR-0005
    """
    start, other = sites(), sites()
    members_area(start, other)
    start.routes["/private/report.pdf"] = pdf("private")
    start.routes["/"] = page(
        "/files/own.pdf",
        "/files/moved.pdf",
        "/files/away.pdf",
        f"https://files.example:{other.port}/public.pdf",
        f"https://files.example:{other.port}/back.pdf",
        "/private/report.pdf",
    )
    jar = cookie_file(tmp_path / "cookies.txt")
    login = login_from_options(cookies=str(jar), env={})

    run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/", login=login)

    session = f"session={COOKIE_VALUE}"
    assert_only_the_typed_origin_got(start, other, "Cookie", session)
    # The jar's own path rule: the /private cookie goes to /private only.
    assert set(start.header("/private/report.pdf", "Cookie").split("; ")) == {
        session,
        f"private={PRIVATE_COOKIE}",
    }
    out = capsys.readouterr().out
    for secret in SECRETS:
        assert secret not in out
    assert_nowhere_on_disk(tmp_path / "archive", *SECRETS)
    # Read, never written back.
    assert jar.read_text(encoding="utf-8").count("geheim") == 3


def test_the_three_combine(tmp_path, settings_for, sites):
    """id: ADR-0005"""
    start, other = sites(), sites()
    members_area(start, other)
    login = login_from_options(
        cookies=str(cookie_file(tmp_path / "cookies.txt")),
        user="anna",
        header="X-Api-Key",
        env={"IMPORT_URL_PASSWORD": PASSWORD, "IMPORT_URL_HEADER_VALUE": HEADER_VALUE},
    )

    run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/", login=login)

    assert_only_the_typed_origin_got(start, other, "Authorization", BASIC)
    assert_only_the_typed_origin_got(start, other, "X-Api-Key", HEADER_VALUE)
    assert_only_the_typed_origin_got(start, other, "Cookie", f"session={COOKIE_VALUE}")


def test_a_login_the_site_turns_down_is_named_and_not_shown(
    tmp_path, settings_for, sites
):
    """id: ADR-0005"""
    start = sites()
    start.routes["/"] = page()
    start.wants = {"Authorization": "Basic something-else"}
    login = login_from_options(user="anna", env={"IMPORT_URL_PASSWORD": PASSWORD})

    with pytest.raises(UrlImportError) as raised:
        run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/", login=login)

    assert (
        str(raised.value)
        == f"{start.url}/ returned HTTP 401 (the login given was not accepted)"
    )
    assert not any(tmp_path.rglob("unit_metadata.json"))


def test_a_redirect_off_the_typed_url_drops_the_login(tmp_path, settings_for, sites):
    """id: ADR-0005"""
    start, other = sites(), sites()
    start.routes["/"] = redirect(f"https://files.example:{other.port}/landing")
    other.routes["/landing"] = page()
    login = login_from_options(
        cookies=str(cookie_file(tmp_path / "cookies.txt")),
        user="anna",
        header="X-Api-Key",
        env={"IMPORT_URL_PASSWORD": PASSWORD, "IMPORT_URL_HEADER_VALUE": HEADER_VALUE},
    )

    run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/", login=login)

    assert start.header("/", "Authorization") == BASIC
    [(path, headers)] = other.requests
    assert path == "/landing"
    assert not {"Authorization", "X-Api-Key", "Cookie"} & set(headers)


def test_without_a_login_nothing_is_sent(tmp_path, settings_for, sites):
    """id: ADR-0005"""
    start, other = sites(), sites()
    members_area(start, other)

    run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/")

    for site in (start, other):
        assert (
            site.sent("Authorization")
            == site.sent("Cookie")
            == [None] * len(site.requests)
        )


# ---------------------------------------------------------------------------
# Where a secret may come from
# ---------------------------------------------------------------------------


def no_terminal() -> bool:
    return False


def never_asked(question: str) -> str:
    raise AssertionError("prompted")


def test_the_environment_comes_before_a_prompt():
    """id: ADR-0005"""
    login = login_from_options(
        user="anna",
        env={"IMPORT_URL_PASSWORD": PASSWORD},
        prompt=never_asked,
        is_terminal=no_terminal,
    )
    assert login.authorization == BASIC


def test_without_the_variable_a_terminal_is_asked_without_echo():
    """id: ADR-0005"""
    asked: list[str] = []

    def prompt(question: str) -> str:
        asked.append(question)
        return HEADER_VALUE

    login = login_from_options(
        header="Authorization", env={}, prompt=prompt, is_terminal=lambda: True
    )

    assert login.header == ("Authorization", HEADER_VALUE)
    assert asked == ["Value for the Authorization header (not shown): "]


def test_the_default_prompt_is_getpass(monkeypatch):
    """``getpass`` does not echo; asserted by what is called, not by reading the source.

    id: ADR-0005
    """
    asked: list[str] = []
    monkeypatch.setattr(
        url_login, "getpass", lambda question: asked.append(question) or PASSWORD
    )

    login = login_from_options(user="anna", env={}, is_terminal=lambda: True)

    assert login.authorization == BASIC
    assert asked == ["Password for anna (not shown): "]


@pytest.mark.parametrize(
    "options, variable",
    [
        ({"user": "anna"}, "IMPORT_URL_PASSWORD"),
        ({"header": "X-Token"}, "IMPORT_URL_HEADER_VALUE"),
    ],
)
def test_no_terminal_and_no_variable_is_refused_not_a_crash(options, variable):
    """id: ADR-0005"""
    with pytest.raises(LoginRefused, match=f"set {variable}, or run from a terminal"):
        login_from_options(
            **options, env={}, prompt=never_asked, is_terminal=no_terminal
        )


def test_an_empty_answer_fetches_nothing():
    """id: ADR-0005"""
    with pytest.raises(LoginRefused, match="nothing was entered"):
        login_from_options(
            user="anna", env={}, prompt=lambda q: "", is_terminal=lambda: True
        )


@pytest.mark.parametrize(
    "header, others, reason",
    [
        ("Authorization: Bearer tok-0815-geheim", {}, "name only"),
        ("X-Token\r\nX-Evil", {}, "letters, digits"),
        ("X Token", {}, "letters, digits"),
        ("Host", {}, "belongs to the connection"),
        ("content-length", {}, "belongs to the connection"),
        ("Proxy-Authorization", {}, "belongs to the connection"),
        ("Cookie", {"cookies": "cookies.txt"}, "give one"),
        ("authorization", {"user": "anna"}, "give one"),
    ],
)
def test_a_header_that_would_break_the_request_is_refused_before_anything_is_asked(
    header, others, reason
):
    """id: ADR-0005"""
    with pytest.raises(LoginRefused) as raised:
        login_from_options(
            header=header, **others, env={}, prompt=never_asked, is_terminal=no_terminal
        )
    assert reason in str(raised.value)
    assert "tok-0815" not in str(raised.value)


def test_a_header_value_with_a_line_break_is_refused_and_not_shown():
    """id: ADR-0005"""
    with pytest.raises(LoginRefused) as raised:
        login_from_options(
            header="X-Token", env={"IMPORT_URL_HEADER_VALUE": "abc\r\nX-Evil: 1"}
        )
    assert "abc" not in str(raised.value)


def test_a_password_on_the_command_line_is_refused_and_not_shown():
    """id: ADR-0005"""
    with pytest.raises(LoginRefused) as raised:
        login_from_options(
            user=f"anna:{PASSWORD}", env={}, prompt=never_asked, is_terminal=no_terminal
        )
    assert PASSWORD not in str(raised.value)


def test_a_cookie_file_that_is_not_one_is_refused_without_quoting_it(tmp_path):
    """id: ADR-0005"""
    bad = tmp_path / "cookies.txt"
    bad.write_text(
        f"# Netscape HTTP Cookie File\nnot\tenough\t{COOKIE_VALUE}\n", encoding="utf-8"
    )
    headerless = tmp_path / "plain.txt"
    headerless.write_text(f"session={COOKIE_VALUE}\n", encoding="utf-8")

    for path in (bad, headerless, tmp_path / "missing.txt"):
        with pytest.raises(LoginRefused) as raised:
            load_cookies(str(path))
        assert COOKIE_VALUE not in str(raised.value)


def test_a_login_names_what_it_sends_never_the_value(tmp_path):
    """id: ADR-0005"""
    login = login_from_options(
        cookies=str(cookie_file(tmp_path / "cookies.txt")),
        user="anna",
        header="X-Api-Key",
        env={"IMPORT_URL_PASSWORD": PASSWORD, "IMPORT_URL_HEADER_VALUE": HEADER_VALUE},
    )
    shown = f"{login!r} {login!s} {login.description()}"
    assert shown.count("cookies, Basic authorization, header X-Api-Key") == 3
    for secret in SECRETS:
        assert secret not in shown
    assert not Login()


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def test_the_command_parses_the_three_options():
    """id: ADR-0005"""
    args = build_parser().parse_args(
        [
            "import-url",
            "https://example.org/",
            "--cookies",
            "c.txt",
            "--user",
            "anna",
            "--header",
            "X-Api-Key",
        ]
    )
    assert (args.cookies, args.user, args.header) == ("c.txt", "anna", "X-Api-Key")


def test_the_help_says_where_a_secret_comes_from(capsys):
    """id: ADR-0005"""
    with pytest.raises(SystemExit):
        build_parser().parse_args(["import-url", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "IMPORT_URL_PASSWORD" in text and "IMPORT_URL_HEADER_VALUE" in text
    assert "typed origin" in text


def test_the_command_refuses_without_a_terminal_and_fetches_nothing(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0005"""
    monkeypatch.delenv("IMPORT_URL_PASSWORD", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    monkeypatch.setattr(
        "email_to_disk.acquire.import_url.run_url_import",
        lambda *a, **k: pytest.fail("fetched without a login"),
    )
    args = build_parser().parse_args(
        ["import-url", "https://example.org/", "--user", "anna"]
    )

    run_import_url(settings_for(tmp_path / "archive"), args)

    out = capsys.readouterr().out
    assert "import-url refused: --user needs a secret: set IMPORT_URL_PASSWORD" in out


def test_the_command_hands_the_login_to_the_import(tmp_path, settings_for, monkeypatch):
    """id: ADR-0005"""
    monkeypatch.setenv("IMPORT_URL_HEADER_VALUE", HEADER_VALUE)
    seen: dict = {}

    def fake(settings, url, **kwargs):
        seen.update(kwargs, url=url)

    monkeypatch.setattr("email_to_disk.acquire.import_url.run_url_import", fake)
    args = build_parser().parse_args(
        ["import-url", "https://example.org/", "--header", "X-Api-Key"]
    )

    run_import_url(settings_for(tmp_path / "archive"), args)

    assert seen["login"].header == ("X-Api-Key", HEADER_VALUE)


def test_a_bad_url_is_refused_before_a_password_is_asked(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0005"""
    monkeypatch.setattr(url_login, "getpass", never_asked)
    monkeypatch.setattr(
        sys, "stdin", type("Tty", (io.StringIO,), {"isatty": lambda self: True})()
    )
    args = build_parser().parse_args(
        ["import-url", "http://example.org/", "--user", "anna"]
    )

    run_import_url(settings_for(tmp_path / "archive"), args)

    assert (
        "import-url refused: import-url only fetches https://"
        in capsys.readouterr().out
    )


def test_no_credential_reaches_unit_metadata(tmp_path, settings_for, sites):
    """id: ADR-0005"""
    start = sites()
    start.routes["/"] = page()
    login = login_from_options(
        cookies=str(cookie_file(tmp_path / "cookies.txt")),
        user="anna",
        header="X-Api-Key",
        env={"IMPORT_URL_PASSWORD": PASSWORD, "IMPORT_URL_HEADER_VALUE": HEADER_VALUE},
    )

    unit_dir = run_url_import(
        settings_for(tmp_path / "archive"), f"{start.url}/", login=login
    )

    recorded = json.dumps(metadata_of(unit_dir))
    for secret in (*SECRETS, BASIC.split()[1], "anna"):
        assert secret not in recorded
    # Decided 18 November: the kinds are recorded, and nothing that names whose
    # login it was - not even the header's name.
    assert metadata_of(unit_dir)["login"] == ["cookies", "basic", "header"]
    assert "X-Api-Key" not in recorded


def test_a_page_fetched_without_a_login_records_an_empty_login(
    tmp_path, settings_for, sites
):
    """id: ADR-0005"""
    start = sites()
    start.routes["/"] = page()

    unit_dir = run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/")

    assert metadata_of(unit_dir)["login"] == []


def test_each_login_records_only_its_own_kind(tmp_path, settings_for, sites):
    """id: ADR-0005"""
    start = sites()
    start.routes["/"] = page()
    login = login_from_options(
        header="X-Token", env={"IMPORT_URL_HEADER_VALUE": HEADER_VALUE}
    )

    unit_dir = run_url_import(
        settings_for(tmp_path / "archive"), f"{start.url}/", login=login
    )

    assert metadata_of(unit_dir)["login"] == ["header"]


def test_a_session_cookie_is_kept_whatever_the_python_release_reads_expiry_0_as(
    tmp_path, monkeypatch
):
    """Bug 141: Python 3.14.6's loader reads expiry ``0`` as long expired; 3.13 and 3.14.9 as a session.

    The loader is made to behave as 3.14.6 does here, so the check does not
    depend on the interpreter the suite happens to run on.

    id: ADR-0005
    """
    import http.cookiejar

    real_load = http.cookiejar.MozillaCookieJar.load

    def as_3_14_6(self, filename=None, ignore_discard=False, ignore_expires=False):
        real_load(self, filename, ignore_discard=True, ignore_expires=True)
        for cookie in list(self):
            if cookie.expires == "0" or cookie.expires is None or cookie.discard:
                cookie.expires, cookie.discard = 0, False  # what 3.14.6 makes of "0"
            if not ignore_expires and cookie.is_expired():
                self.clear(cookie.domain, cookie.path, cookie.name)

    monkeypatch.setattr(http.cookiejar.MozillaCookieJar, "load", as_3_14_6)

    jar = load_cookies(str(cookie_file(tmp_path / "cookies.txt")))

    names = sorted(cookie.name for cookie in jar)
    assert names == [
        "foreign",
        "private",
        "session",
    ]  # the expired one is still dropped
    assert (
        Login(cookies=jar).headers_for("https://127.0.0.1:8443/")["Cookie"]
        == f"session={COOKIE_VALUE}"
    )
