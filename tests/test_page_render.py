"""The browser render of ``import-url``: what the page's scripts may reach.

No browser is started. ``RequestAnswerer`` decides every request and is tested
directly; the Playwright calls are tested through a fake ``playwright.sync_api``
that records how Chromium was launched and what the route handler did.
"""

from __future__ import annotations

from collections.abc import Callable
import signal
import subprocess
import sys
import time
import types

from email_to_disk.acquire import page_render
from email_to_disk.acquire.import_url import (
    Fetched,
    HostPolicy,
    RefusedHost,
    UrlImportError,
)
from email_to_disk.acquire.page_render import (
    Abort,
    Fulfil,
    RequestAnswerer,
    render_page,
)

PAGE_URL = "https://example.com/info/rules"
SCRIPT = "https://example.com/app.js"
CDN = "https://cdn.example.net/lib.js"
RENDERED = "<html><body>rendered text</body></html>"
PAGE = Fetched(
    url=PAGE_URL,
    body=b"<html><body>server text</body></html>",
    content_type="text/html",
    headers=(("Content-Type", "text/html"), ("Content-Encoding", "gzip")),
)


class Fetches:
    """A fetcher that remembers what it was asked and answers from a mapping."""

    def __init__(self, mapping: dict[str, Fetched | Exception]) -> None:
        self.mapping = mapping
        self.asked: list[str] = []

    def __call__(self, url: str) -> Fetched:
        self.asked.append(url)
        answer = self.mapping[url]
        if isinstance(answer, Exception):
            raise answer
        return answer


class FakePolicy(HostPolicy):
    """Refuses the hosts named, without any name lookup."""

    def refusal(self, url: str) -> str:
        return "is a private address" if "private" in url else ""


def answerer(fetch, *, admit=lambda item: True, stored=None) -> RequestAnswerer:
    policy = FakePolicy(host="example.com", port=443)
    return RequestAnswerer(PAGE_URL, PAGE, fetch, policy, admit, stored)


def test_the_page_url_is_served_from_the_fetched_page_without_a_fetch():
    """id: ADR-0001"""
    fetch = Fetches({})
    decision = answerer(fetch).answer(PAGE_URL + "#top")

    assert isinstance(decision, Fulfil)
    assert decision.body == PAGE.body
    assert decision.status == 200
    assert "Content-Encoding" not in decision.headers
    assert decision.headers["Content-Type"] == "text/html"
    assert fetch.asked == []


def test_a_request_that_is_not_https_is_aborted_and_never_fetched():
    """id: ADR-0001"""
    fetch = Fetches({})
    for url in (
        "http://example.com/a.js",
        "ws://example.com/socket",
        "file:///etc/passwd",
        "ftp://example.com/x",
    ):
        assert answerer(fetch).answer(url) == Abort("blocked")
    assert fetch.asked == []


def test_a_private_address_is_refused_and_counted_and_never_fetched():
    """id: ADR-0001"""
    fetch = Fetches({})
    one = answerer(fetch)

    assert one.answer("https://private.example/a.js") == Abort("refused")
    assert one.refused == 1
    assert one.failed == 0
    assert fetch.asked == []


def test_a_host_the_fetch_refuses_counts_as_refused_and_another_error_as_failed():
    """id: ADR-0001"""
    fetch = Fetches(
        {
            SCRIPT: RefusedHost("redirect to a private address"),
            CDN: UrlImportError("HTTP 500"),
        }
    )
    one = answerer(fetch)

    assert one.answer(SCRIPT) == Abort("refused")
    assert one.answer(CDN) == Abort("failed")
    assert (one.refused, one.failed) == (1, 1)
    assert one.loaded == []


def test_a_fetched_response_is_given_to_the_browser_and_recorded_once():
    """id: ADR-0001"""
    script = Fetched(
        url=SCRIPT,
        body=b"document.title = 1",
        content_type="text/javascript",
        status=200,
        headers=(("Content-Type", "text/javascript"), ("Content-Length", "99")),
    )
    fetch = Fetches({SCRIPT: script})
    one = answerer(fetch)

    first = one.answer(SCRIPT)
    again = one.answer(SCRIPT)

    assert isinstance(first, Fulfil)
    assert first.body == script.body
    assert "Content-Length" not in first.headers
    assert again == first
    assert fetch.asked == [SCRIPT]
    assert one.loaded == [script]


def test_the_limits_of_the_run_are_obeyed_through_admit():
    """id: ADR-0001"""
    script = Fetched(url=SCRIPT, body=b"x", content_type="text/javascript")
    fetch = Fetches({SCRIPT: script})
    one = answerer(fetch, admit=lambda item: False)

    assert one.answer(SCRIPT) == Abort("limit")
    assert one.loaded == []


def test_a_part_the_run_already_stored_is_served_without_a_fetch_or_a_count():
    """id: ADR-0001"""
    image = Fetched(url=CDN, body=b"GIF89a", content_type="image/gif")
    admitted: list[Fetched] = []
    fetch = Fetches({})
    one = answerer(fetch, admit=admitted.append, stored={CDN: image})

    decision = one.answer(CDN + "#frag")

    assert isinstance(decision, Fulfil)
    assert decision.body == b"GIF89a"
    assert fetch.asked == []
    assert admitted == []
    assert one.loaded == []


def test_the_user_info_of_a_request_is_not_sent_on():
    """id: ADR-0001"""
    script = Fetched(url=SCRIPT, body=b"x")
    fetch = Fetches({SCRIPT: script})

    answerer(fetch).answer("https://user:secret@example.com/app.js")

    assert fetch.asked == [SCRIPT]


# --- the Playwright calls, through a fake module ---------------------------------


class FakeRoute:
    def __init__(self, url: str) -> None:
        self.request = types.SimpleNamespace(url=url)
        self.done: tuple | None = None

    def fulfill(self, **kwargs) -> None:
        self.done = ("fulfill", kwargs)

    def abort(self) -> None:
        self.done = ("abort",)


class FakePage:
    def __init__(self, context: "FakeContext") -> None:
        self.context = context
        self.gone: list = []

    def goto(self, url, **kwargs) -> None:
        self.context.log.append(("goto", url, kwargs))
        for url_asked in self.context.requests:
            route = FakeRoute(url_asked)
            self.context.handler(route)
            self.context.routed.append(route)

    def wait_for_load_state(self, state, **kwargs) -> None:
        self.context.log.append(("wait", state))
        if self.context.never_idle:
            raise TimeoutError("never idle")

    def content(self) -> str:
        return self.context.content()


class FakeContext:
    def __init__(self, options: dict, log: list, requests: list[str], idle: bool):
        self.options = options
        self.log = log
        self.requests = requests
        self.never_idle = not idle
        self.handler = None
        self.routed: list[FakeRoute] = []
        self.web_socket_pattern = None
        self.content: Callable[[], str] = lambda: RENDERED

    def route(self, pattern, handler) -> None:
        self.log.append(("route", pattern))
        self.handler = handler

    def route_web_socket(self, pattern, handler) -> None:
        self.web_socket_pattern = pattern
        socket = types.SimpleNamespace(closed=False)
        socket.close = lambda: setattr(socket, "closed", True)
        handler(socket)
        self.log.append(("web_socket_closed", socket.closed))

    def new_page(self) -> FakePage:
        return FakePage(self)


class FakeDevTools:
    """Answers as Chromium does when it is asked for its processes."""

    def __init__(self, pid: int) -> None:
        self.pid = pid

    def send(self, method: str) -> dict:
        assert method == "SystemInfo.getProcessInfo"
        return {
            "processInfo": [
                {"type": "renderer", "id": 1},
                {"type": "browser", "id": self.pid},
            ]
        }


class FakeBrowser:
    def __init__(self, world: "FakeWorld") -> None:
        self.world = world

    def new_context(self, **options) -> FakeContext:
        context = FakeContext(
            options, self.world.log, self.world.requests, self.world.idle
        )
        context.content = self.world.content
        self.world.context = context
        return context

    def new_browser_cdp_session(self):
        return FakeDevTools(self.world.pid)

    def close(self) -> None:
        self.world.log.append(("browser_closed",))


class FakeWorld:
    def __init__(self, requests: list[str], idle: bool = True, launch_error=None):
        self.requests = requests
        self.idle = idle
        self.launch_error = launch_error
        self.log: list = []
        self.launch: dict = {}
        #: The process that the browser names as its own.
        self.pid = 0
        self.content: Callable[[], str] = lambda: RENDERED
        self.context: FakeContext | None = None

    def install(self, monkeypatch) -> None:
        world = self

        class Chromium:
            def launch(self, **kwargs):
                if world.launch_error:
                    raise world.launch_error
                world.launch = kwargs
                return FakeBrowser(world)

        class Playwright:
            chromium = Chromium()

        class Manager:
            def __enter__(self):
                return Playwright()

            def __exit__(self, *exc) -> bool:
                return False

        module = types.ModuleType("playwright.sync_api")
        module.sync_playwright = Manager
        # Playwright's own TimeoutError is a subclass of Exception; the builtin serves.
        module.TimeoutError = TimeoutError
        package = types.ModuleType("playwright")
        package.sync_api = module
        monkeypatch.setitem(sys.modules, "playwright", package)
        monkeypatch.setitem(sys.modules, "playwright.sync_api", module)


def render(world: FakeWorld, monkeypatch, fetch=None, **kwargs):
    world.install(monkeypatch)
    reasons: list[str] = []
    result = render_page(
        PAGE_URL,
        PAGE,
        fetch or Fetches({}),
        FakePolicy(host="example.com", port=443),
        admit=lambda item: True,
        on_failure=reasons.append,
        **kwargs,
    )
    return result, reasons


def test_chromium_resolves_no_host_and_is_locked_to_the_route_handler(monkeypatch):
    """id: ADR-0001"""
    world = FakeWorld([PAGE_URL])

    result, _ = render(world, monkeypatch)

    assert result is not None
    assert "--host-resolver-rules=MAP * ~NOTFOUND" in world.launch["args"]
    assert (
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"
        in world.launch["args"]
    )
    assert "--webrtc-ip-handling-policy=disable_non_proxied_udp" in world.launch["args"]
    assert world.launch["headless"] is True
    assert world.launch["proxy"]["server"] == "http://127.0.0.1:9"
    options = world.context.options
    assert options["service_workers"] == "block"
    assert options["accept_downloads"] is False
    assert options["java_script_enabled"] is True
    assert options["bypass_csp"] is False
    assert options["user_agent"] == page_render.USER_AGENT
    assert "storage_state" not in options
    assert ("route", "**/*") in world.log
    assert world.context.web_socket_pattern == "**/*"
    assert ("web_socket_closed", True) in world.log


def test_the_route_handler_serves_aborts_and_fetches_per_request(monkeypatch):
    """id: ADR-0001"""
    script = Fetched(url=SCRIPT, body=b"1", content_type="text/javascript")
    fetch = Fetches({SCRIPT: script})
    world = FakeWorld(
        [PAGE_URL, "http://example.com/x", "https://private.example/y", SCRIPT]
    )

    result, _ = render(world, monkeypatch, fetch=fetch)

    kinds = [route.done[0] for route in world.context.routed]
    assert kinds == ["fulfill", "abort", "abort", "fulfill"]
    assert fetch.asked == [SCRIPT]
    assert result.loaded == [script]
    assert result.refused == 1
    assert result.html == "<html><body>rendered text</body></html>"


def test_the_browser_is_closed_and_a_page_that_never_idles_is_still_taken(
    monkeypatch,
):
    """id: ADR-0001"""
    world = FakeWorld([PAGE_URL], idle=False)

    result, reasons = render(world, monkeypatch)

    assert result is not None and reasons == []
    assert ("browser_closed",) in world.log
    assert ("wait", "networkidle") in world.log


def test_a_missing_chromium_gives_none_and_the_reason(monkeypatch):
    """id: ADR-0001"""
    world = FakeWorld([], launch_error=RuntimeError("Executable doesn't exist\nmore"))

    result, reasons = render(world, monkeypatch)

    assert result is None
    assert reasons == ["Executable doesn't exist"]


def test_browser_available_names_the_reason_when_playwright_is_missing(monkeypatch):
    """id: ADR-0001"""
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)

    assert "not installed" in page_render.browser_available()


def test_browser_available_is_empty_when_playwright_imports(monkeypatch):
    """id: ADR-0001"""
    FakeWorld([]).install(monkeypatch)

    assert page_render.browser_available() == ""


def test_a_page_whose_script_never_ends_costs_its_browser_and_not_the_run(monkeypatch):
    """Playwright waits for the HTML without a limit, and raises when the browser is gone.

    id: ADR-0001
    """
    with subprocess.Popen(["sleep", "20"]) as browser:
        world = FakeWorld([PAGE_URL])
        world.pid = browser.pid

        def html_of_a_busy_page() -> str:
            browser.wait()
            raise RuntimeError("Target page, context or browser has been closed")

        world.content = html_of_a_busy_page

        result, reasons = render(world, monkeypatch, timeout_seconds=0.3)

        assert browser.returncode == -signal.SIGKILL

    assert result is None
    assert reasons == ["the page kept the browser busy for more than 0.3 seconds"]
    assert ("browser_closed",) in world.log


def test_a_browser_that_answers_in_time_is_not_ended(monkeypatch):
    """id: ADR-0001"""
    with subprocess.Popen(["sleep", "20"]) as browser:
        world = FakeWorld([PAGE_URL])
        world.pid = browser.pid

        result, _ = render(world, monkeypatch, timeout_seconds=0.3)
        time.sleep(0.5)
        still_running = browser.poll() is None
        browser.kill()

    assert result is not None and still_running
