"""``import-url --cookies/--user/--header``: a login for the typed origin, for one run.

Decided 13 and 17 November (``docs/DECISIONS.md`` → Next, module 7), reversing
feature 37's "leaves login alone". Three ways, any of them together:

- ``--cookies FILE``: a browser's cookie export (Netscape ``cookies.txt``).
  Only the cookies the file holds for the typed URL's origin are sent, each
  request asking the jar which of them apply to its own path.
- ``--user NAME``: HTTP Basic authorization. The password comes from
  ``IMPORT_URL_PASSWORD`` when it is set, otherwise from a prompt that does not
  echo.
- ``--header NAME``: one request header, its value from
  ``IMPORT_URL_HEADER_VALUE`` or the same kind of prompt.

**Where a credential goes.** Only to the typed origin (scheme, host, port), and
only on a request whose every hop stayed there: a link to another origin gets
nothing, a redirect to another origin drops it, and a redirect *back* to the
typed origin from somewhere else does not pick it up again. ``fetch_https``
attaches it as an unredirected header, so urllib's own redirect copy cannot
carry it either.

**Where it never goes.** Not into ``unit_metadata.json`` or any other file (the
cookie jar is read and never saved, so a ``Set-Cookie`` the site answers with is
not kept), not onto the screen (a refusal names the option, never the value),
and never read from ``config.json``, the URL or the command line.

**What is recorded instead.** Decided 18 November: the unit's
``unit_metadata.json["login"]`` lists the *kinds* the run sent (`Login.kinds`:
``cookies``, ``basic``, ``header``), so the archive can say which pages came
from behind a login. No value, user name, cookie or header name is written.
"""

from __future__ import annotations

import base64
import http.cookiejar
import re
import sys
import time
import urllib.request
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from getpass import getpass

PASSWORD_VARIABLE = "IMPORT_URL_PASSWORD"
HEADER_VALUE_VARIABLE = "IMPORT_URL_HEADER_VALUE"

#: RFC 9110 §5.6.2 ``token``: what a header name may hold. No space, no
#: colon, no CR or LF, so a name cannot smuggle a value or a second header.
_TOKEN = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
#: Headers this login may not set: urllib or the connection owns them, or
#: (``Proxy-*``) urllib would send them to a proxy instead of the origin.
_OWNED_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "te",
        "upgrade",
        "expect",
    }
)


class LoginRefused(Exception):
    """The login options cannot be used as given. Nothing was fetched."""


def _printable_latin1(text: str) -> bool:
    """Whether ``text`` can go into a header as it is: latin-1, no control character."""
    try:
        text.encode("latin-1")
    except UnicodeEncodeError:
        return False
    return not any(
        ord(char) < 0x20 or ord(char) == 0x7F for char in text if char != "\t"
    )


@dataclass(frozen=True, repr=False)
class Login:
    """What one run sends to the typed origin. Its ``repr`` names no value."""

    cookies: http.cookiejar.CookieJar | None = None
    #: The whole ``Authorization`` value for ``--user``: ``Basic <base64>``.
    authorization: str = ""
    #: ``(name, value)`` for ``--header``.
    header: tuple[str, str] | None = None

    def __bool__(self) -> bool:
        return (
            self.cookies is not None
            or bool(self.authorization)
            or self.header is not None
        )

    def __repr__(self) -> str:
        return f"Login({self.description()})"

    def description(self) -> str:
        """What is sent, never what it says: ``cookies, Basic authorization, header X-Token``."""
        parts = []
        if self.cookies is not None:
            parts.append("cookies")
        if self.authorization:
            parts.append("Basic authorization")
        if self.header is not None:
            parts.append(f"header {self.header[0]}")
        return ", ".join(parts) or "nothing"

    def kinds(self) -> list[str]:
        """Which ways this login sends anything, as ``unit_metadata.json["login"]`` records them.

        Kinds only: no value, no user name, no cookie and no header name, so
        the record says a page came from behind a login without saying whose.
        """
        found = []
        if self.cookies is not None:
            found.append("cookies")
        if self.authorization:
            found.append("basic")
        if self.header is not None:
            found.append("header")
        return found

    def headers_for(self, url: str) -> dict[str, str]:
        """The headers for a request to ``url``. The caller has checked it is the typed origin."""
        found: dict[str, str] = {}
        if self.cookies is not None:
            probe = urllib.request.Request(url)
            self.cookies.add_cookie_header(probe)
            cookie = probe.get_header("Cookie")
            if cookie:
                found["Cookie"] = cookie
        if self.authorization:
            found["Authorization"] = self.authorization
        if self.header is not None:
            found[self.header[0]] = self.header[1]
        return found


def stdin_is_a_terminal() -> bool:
    """Whether a prompt has someone to ask: false for a pipe, a job, or no stdin (RC23)."""
    stdin = sys.stdin
    if stdin is None:
        return False
    try:
        return stdin.isatty()
    except (AttributeError, ValueError, OSError):
        return False


def _secret(
    variable: str,
    question: str,
    option: str,
    *,
    env: Mapping[str, str],
    prompt: Callable[[str], str],
    is_terminal: Callable[[], bool],
) -> str:
    value = env.get(variable)
    if value:
        return value
    if not is_terminal():
        raise LoginRefused(
            f"{option} needs a secret: set {variable}, or run from a terminal to be asked "
            f"for it. It is never taken from the command line, the URL or config.json."
        )
    try:
        value = prompt(question)
    except (EOFError, KeyboardInterrupt):
        value = ""
    if not value:
        raise LoginRefused(f"{option}: nothing was entered, so nothing was fetched.")
    return value


def load_cookies(path: str) -> http.cookiejar.MozillaCookieJar:
    """A browser's ``cookies.txt``, read and never written back.

    Session cookies (expiry 0) are kept: a browser export marks the login
    cookie that way. Expired ones are not. A file that cannot be read is
    refused without quoting it, since a line of it is a credential.

    Expiry is decided here, not by the standard library's loader: whether it
    reads ``0`` as a session cookie differs between Python releases (3.13 and
    3.14.9 do, 3.14.6 reads it as long expired and drops it), and the login
    cookie would silently not be sent on one of them (bug 141).
    """
    jar = http.cookiejar.MozillaCookieJar()
    try:
        with warnings.catch_warnings():
            # The loader warns with a traceback before it raises LoadError.
            warnings.simplefilter("ignore")
            jar.load(path, ignore_discard=True, ignore_expires=True)
    except http.cookiejar.LoadError:
        raise LoginRefused(
            "--cookies: the file is not a Netscape cookies.txt (a browser's cookie "
            "export). Its contents are not shown."
        ) from None
    except OSError as exc:
        raise LoginRefused(
            f"--cookies: cannot read the file ({exc.strerror or 'unreadable'})."
        ) from None
    now = time.time()
    for cookie in list(jar):
        if (
            not cookie.expires
        ):  # 0 or none: a session cookie, as curl, Wget and browsers write it
            cookie.expires = None
            cookie.discard = True
        elif cookie.is_expired(now):
            jar.clear(cookie.domain, cookie.path, cookie.name)
    for cookie in jar:
        if not _printable_latin1(cookie.name) or not _printable_latin1(
            cookie.value or ""
        ):
            raise LoginRefused(
                "--cookies: a cookie in the file holds a character a header cannot carry. "
                "Its contents are not shown."
            )
    return jar


def header_name_refusal(name: str, *, cookies: bool, user: bool) -> str:
    """Why ``--header NAME`` cannot be sent, or ``""``. Never quotes a ``:`` and what follows."""
    if ":" in name:
        return (
            "--header takes a header's name only; its value comes from "
            f"{HEADER_VALUE_VARIABLE} or a prompt, never from the command line."
        )
    if not _TOKEN.match(name):
        return "--header: a header name holds letters, digits and -!#$%&'*+.^_`|~ only."
    lowered = name.lower()
    if lowered in _OWNED_HEADERS or lowered.startswith("proxy-"):
        return (
            f"--header {name}: that header belongs to the connection, not to a login."
        )
    if lowered == "cookie" and cookies:
        return "--header Cookie and --cookies both set the Cookie header; give one."
    if lowered == "authorization" and user:
        return "--header Authorization and --user both set the Authorization header; give one."
    return ""


def login_from_options(
    *,
    cookies: str | None = None,
    user: str | None = None,
    header: str | None = None,
    env: Mapping[str, str],
    prompt: Callable[[str], str] | None = None,
    is_terminal: Callable[[], bool] = stdin_is_a_terminal,
) -> Login | None:
    """The run's ``Login`` from ``--cookies``, ``--user`` and ``--header``; ``None`` for none.

    Every name is checked before any secret is asked for, so a mistyped option
    does not first cost a password. ``prompt`` defaults to ``getpass``, which
    does not echo.
    """
    prompt = prompt or getpass
    if cookies is None and user is None and header is None:
        return None
    if cookies is not None and not cookies:
        raise LoginRefused("--cookies needs a file: a browser's cookies.txt export.")
    if user is not None and (not user or ":" in user or not _printable_latin1(user)):
        raise LoginRefused(
            "--user takes the user name only (no ':'); the password comes from "
            f"{PASSWORD_VARIABLE} or a prompt, never from the command line."
        )
    if header is not None:
        refusal = header_name_refusal(header, cookies=bool(cookies), user=bool(user))
        if refusal:
            raise LoginRefused(refusal)

    jar = load_cookies(cookies) if cookies else None
    authorization = ""
    if user:
        password = _secret(
            PASSWORD_VARIABLE,
            f"Password for {user} (not shown): ",
            "--user",
            env=env,
            prompt=prompt,
            is_terminal=is_terminal,
        )
        if any(char in password for char in "\r\n"):
            raise LoginRefused("--user: the password holds a line break.")
        token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
        authorization = f"Basic {token}"
    sent_header = None
    if header:
        value = _secret(
            HEADER_VALUE_VARIABLE,
            f"Value for the {header} header (not shown): ",
            "--header",
            env=env,
            prompt=prompt,
            is_terminal=is_terminal,
        )
        if not _printable_latin1(value):
            raise LoginRefused(
                f"--header {header}: the value holds a line break, a control character "
                "or a character a header cannot carry. It is not shown."
            )
        sent_header = (header, value)
    return Login(cookies=jar, authorization=authorization, header=sent_header)
