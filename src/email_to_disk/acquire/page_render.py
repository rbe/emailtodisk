"""Render one fetched page in headless Chromium, when Playwright is installed.

``import-url`` stores the page as the server sent it. A page that builds its
text with scripts is empty that way, so with the optional ``browser`` extra
the page is also run in a headless browser and the HTML after its scripts ran
is stored beside it (``acquire/import_url.py``, ``convert/warc.py``).

**The browser reaches nothing by itself** (ADR-0001). Chromium is started
with ``--host-resolver-rules=MAP * ~NOTFOUND``, so it resolves no host name,
with WebRTC limited to proxied UDP, and with a closed port as its proxy. Every
request goes through one route handler. The handler serves the page from the
bytes already fetched and refuses a scheme that is not ``https``, a host
``HostPolicy`` refuses, and anything past the run's limits. The rest goes
through the run's own vetted fetch, which resolves, checks and connects. A
private or local address stays refused. Web sockets are closed, service
workers are blocked, and the context keeps no state.

``playwright`` is imported inside functions only: the command line must load
no extra library at start.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
import os
import signal
import threading
from typing import Any

from email_to_disk.acquire.import_url import (
    USER_AGENT,
    WIRE_HEADERS,
    Fetched,
    HostPolicy,
    RefusedHost,
    UrlImportError,
    without_userinfo,
)

#: The browser resolves no name and sends nothing but through the handler.
BROWSER_ARGS = (
    "--host-resolver-rules=MAP * ~NOTFOUND",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--webrtc-ip-handling-policy=disable_non_proxied_udp",
)
#: A closed port: a second net, in case a request ever bypassed the handler.
DEAD_PROXY = {"server": "http://127.0.0.1:9", "bypass": "<-loopback>"}
#: How long the page may stay busy after ``load`` before its HTML is taken.
IDLE_SECONDS = 5.0


@dataclass(frozen=True)
class Fulfil:
    """Answer the browser's request with these bytes."""

    status: int
    headers: dict[str, str]
    body: bytes


@dataclass(frozen=True)
class Abort:
    """Refuse the browser's request. ``why`` is ``blocked``, ``refused``, ``failed`` or ``limit``."""

    why: str


@dataclass(frozen=True)
class Rendered:
    """The page after its scripts ran, and the extra responses the browser loaded."""

    html: str
    loaded: list[Fetched] = field(default_factory=list)
    refused: int = 0
    failed: int = 0


def browser_available() -> str:
    """``""`` when Playwright can be imported, else why not."""
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError as exc:
        return f"playwright is not installed ({exc})"
    return ""


def _fulfil_headers(item: Fetched) -> dict[str, str]:
    headers: dict[str, str] = {}
    for name, value in item.headers:
        if name.lower() in WIRE_HEADERS:
            continue
        headers[name] = f"{headers[name]}, {value}" if name in headers else value
    if item.content_type and not any(n.lower() == "content-type" for n in headers):
        headers["Content-Type"] = item.content_type
    return headers


def _fulfil(item: Fetched) -> Fulfil:
    return Fulfil(item.status, _fulfil_headers(item), item.body)


def _plain(url: str) -> str:
    return url.split("#", 1)[0]


class RequestAnswerer:
    """Decides, for each request the browser makes, what it gets. Holds no browser.

    ``stored`` is every part the run already fetched, by URL: the browser gets
    those bytes again with no new fetch and no new count. A URL the browser
    loads twice is fetched once.
    """

    def __init__(
        self,
        page_url: str,
        page: Fetched,
        fetch: Callable[[str], Fetched],
        policy: HostPolicy,
        admit: Callable[[Fetched], bool],
        stored: Mapping[str, Fetched] | None = None,
    ) -> None:
        self.page_urls = {_plain(page_url), _plain(page.url)}
        self.page = page
        self.fetch = fetch
        self.policy = policy
        self.admit = admit
        self.stored = dict(stored or {})
        self.loaded: list[Fetched] = []
        self._cache: dict[str, Fetched] = {}
        self.refused = 0
        self.failed = 0

    def answer(self, url: str) -> Fulfil | Abort:
        plain = _plain(url)
        if plain in self.page_urls:
            return _fulfil(self.page)
        if not url.startswith("https://"):
            return Abort("blocked")
        if plain in self.stored:
            return _fulfil(self.stored[plain])
        if plain in self._cache:
            return _fulfil(self._cache[plain])
        return self._fetched(plain)

    def _fetched(self, url: str) -> Fulfil | Abort:
        if self.policy.refusal(url):
            self.refused += 1
            return Abort("refused")
        try:
            item = self.fetch(without_userinfo(url))
        except RefusedHost:
            self.refused += 1
            return Abort("refused")
        except UrlImportError:
            self.failed += 1
            return Abort("failed")
        if not self.admit(item):
            return Abort("limit")
        self._cache[url] = item
        self.loaded.append(item)
        return _fulfil(item)


def render_page(
    page_url: str,
    page: Fetched,
    fetch: Callable[[str], Fetched],
    policy: HostPolicy,
    *,
    admit: Callable[[Fetched], bool],
    stored: Mapping[str, Fetched] | None = None,
    timeout_seconds: float = 30.0,
    on_failure: Callable[[str], None] | None = None,
) -> Rendered | None:
    """Run ``page`` in headless Chromium and return its HTML after the scripts ran.

    ``None`` when Playwright or Chromium is missing or the browser fails;
    ``on_failure`` gets the reason. The browser is always closed.
    """
    answerer = RequestAnswerer(page_url, page, fetch, policy, admit, stored)
    try:
        html = _run_browser(page.url or page_url, answerer, timeout_seconds)
    except Exception as exc:  # Playwright's own errors, a missing Chromium included
        if on_failure is not None:
            on_failure(
                str(exc).strip().splitlines()[0] if str(exc).strip() else repr(exc)
            )
        return None
    return Rendered(
        html=html,
        loaded=answerer.loaded,
        refused=answerer.refused,
        failed=answerer.failed,
    )


def _route_handler(answerer: RequestAnswerer) -> Callable[[Any], None]:
    def handle(route: Any) -> None:
        decision = answerer.answer(route.request.url)
        if isinstance(decision, Fulfil):
            route.fulfill(
                status=decision.status, headers=decision.headers, body=decision.body
            )
        else:
            route.abort()

    return handle


def _browser_pid(browser: Any) -> int:
    """The process id of the browser that Playwright started, as the browser says it."""
    answer = browser.new_browser_cdp_session().send("SystemInfo.getProcessInfo")
    return next(
        int(process["id"])
        for process in answer["processInfo"]
        if process["type"] == "browser"
    )


@contextmanager
def _browser_ends_after(pid: int, seconds: float) -> Iterator[None]:
    """End the browser process when the block takes longer than ``seconds``.

    Playwright waits without a limit for the HTML of a page, and a page whose
    script never ends never hands it over. The waiting call raises as soon as
    the browser is gone.
    """
    ended = threading.Event()

    def end_browser() -> None:
        ended.set()
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass  # it ended by itself in the meantime

    timer = threading.Timer(seconds, end_browser)
    timer.daemon = True
    timer.start()
    try:
        yield
    except Exception as exc:
        if ended.is_set():
            raise TimeoutError(
                f"the page kept the browser busy for more than {seconds:g} seconds"
            ) from exc
        raise
    finally:
        timer.cancel()


def _run_browser(url: str, answerer: RequestAnswerer, timeout_seconds: float) -> str:
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    milliseconds = int(timeout_seconds * 1000)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, args=list(BROWSER_ARGS), proxy=DEAD_PROXY
        )
        try:
            pid = _browser_pid(browser)
            context = browser.new_context(
                service_workers="block",
                accept_downloads=False,
                java_script_enabled=True,
                bypass_csp=False,
                user_agent=USER_AGENT,
            )
            context.route("**/*", _route_handler(answerer))
            if hasattr(context, "route_web_socket"):
                context.route_web_socket("**/*", lambda socket: socket.close())
            browser_page = context.new_page()
            browser_page.goto(url, wait_until="load", timeout=milliseconds)
            try:
                browser_page.wait_for_load_state(
                    "networkidle", timeout=min(milliseconds, int(IDLE_SECONDS * 1000))
                )
            except PlaywrightTimeout:
                # A page that never idles (a poll, a ticker) is taken as it is now.
                pass
            with _browser_ends_after(pid, timeout_seconds):
                return browser_page.content()
        finally:
            browser.close()
