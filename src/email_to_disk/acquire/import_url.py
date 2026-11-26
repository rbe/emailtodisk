"""``import-url``: one ``https://`` page becomes one document unit.

``import-url`` is to a web page what ``import-files`` is to a directory: it
reads a place this pipeline does not own and writes only inside one it does.
The fetch is the operator's request for this run, never a crawl and never a
config default. Correspondence still does not leave the machine; the bytes
come in.

**What one unit is.** The named URL, plus document-like links on that one
HTML page (suffixes the convert registry already knows, except further HTML).
A PDF or office file at the URL is a one-file unit. Linked HTML is not
fetched: that would be a site, not a page.

**Where it lands.** ``web/<the requested URL's host>/<day>/<unit>/``
(``archive.layout``), beside mail and the other imports rather than among them.

**Which hosts.** The URL the operator typed is fetched as asked, a LAN or
loopback host included: that is the request. A link on the page, and every
redirect hop, is fetched only on that same origin (scheme, host, port) or when
every address its name resolves to is public (``HostPolicy``), so a page
cannot steer the fetch at a router, a metadata endpoint or a service on this
machine. ``user:password@`` in a URL is dropped before anything is fetched,
written or printed: a password typed into the URL must not end up in the
archive or the output.

**Login.** Opt-in per run (``url_login``): a browser's cookie file, Basic
authorization, or one header, sent to the typed origin only and only on a
request whose every hop stayed on it. Never stored, never printed.

**Names.** A file is stored under ``attachments.clear_of_pipeline_names``'s
rule, the one mail and ``import-files`` follow. It is identified by the name
identity always used for it (``_identity_name``); ``document_digests`` is keyed
by that name, as ``import-files`` keys its own.

[Feature 37](../../../docs/features/37-a-page-is-not-a-conversation.md).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import partial
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import hashlib
import http.client
import ipaddress
import json
import re
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import (
    SplitResult,
    unquote,
    urljoin,
    urlparse,
    urlsplit,
    urlunparse,
    urlunsplit,
)
import urllib.request

from email_to_disk.acquire.attachments import clear_of_pipeline_names
from email_to_disk.acquire.importer import existing_identities
from email_to_disk.acquire.url_login import Login
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.archive.identity import identity_for_documents
from email_to_disk.archive.nest_mail import refuse_until_nested
from email_to_disk.archive.provenance import AUDIO_SUFFIXES
from email_to_disk.archive.storage import (
    PIPELINE_OUTPUT_NAMES,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)
from email_to_disk.archive.units import (
    REGISTER_CORRESPONDENCE,
    REGISTER_KNOWLEDGE,
    unit_register,
)
from email_to_disk.archive import layout, time_frame, timestamps

#: Per file. A page of knowledge is not an unbounded download.
MAX_BYTES = 32 * 1024 * 1024
#: Extra files besides the page itself. The page is one HTML document, not a site.
MAX_ATTACHMENTS = 20
TIMEOUT_SECONDS = 30.0
USER_AGENT = "corpus-import-url"

_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_HTML_SUFFIXES = frozenset({".html", ".htm"})
#: Convert reads a ZIP, but a ZIP linked from a page is as often a software
#: download, or a "download all" bundle of the documents linked beside it, as a
#: document. So a link to one is not followed.
_ARCHIVE_SUFFIXES = frozenset({".zip"})
#: Convert transcribes audio, but a recording linked from a page is a download
#: nobody sent, and minutes of transcription nobody asked for. A link to one is
#: not followed; a URL the operator names directly still is, whatever it holds.
_AUDIO_SUFFIXES = frozenset(AUDIO_SUFFIXES)
_FILENAME_HEADER = re.compile(
    r"filename\*?=(?:UTF-8''|utf-8'')?\"?([^\";]+)", re.IGNORECASE
)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
#: NAT64's well-known prefix: it delivers to the IPv4 address in its last 32 bits.
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class UrlImportError(Exception):
    """The URL could not be copied in. Nothing was written."""


class RefusedHost(UrlImportError):
    """A link or redirect led off the typed origin to an address that is not public."""


@dataclass(frozen=True)
class Fetched:
    """Bytes from one GET, after HTTPS redirects."""

    url: str
    body: bytes
    content_type: str = ""
    last_modified: str = ""
    filename: str = ""


#: Given a URL without credentials. Redirect hops are the fetcher's to check.
Fetcher = Callable[[str], Fetched]


def without_userinfo(url: str) -> str:
    """``url`` without ``user:password@``: the form that may be stored, printed or sent on."""
    parts = urlsplit(url)
    if "@" not in parts.netloc:
        return url
    return urlunsplit(parts._replace(netloc=parts.netloc.rpartition("@")[2]))


def _port_of(parts: SplitResult) -> int | None:
    try:
        port = parts.port
    except ValueError:
        return None
    return 443 if port is None else port


def _close(response) -> None:
    if response is not None:
        response.close()


def _embedded_ipv4(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return address.ipv4_mapped
        if address in _NAT64:
            return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if address.sixtofour:
            return address.sixtofour
    return address


def non_public_kind(literal: str) -> str:
    """What keeps this IP address from being public, or ``""`` when it is public."""
    try:
        address = _embedded_ipv4(ipaddress.ip_address(literal.split("%", 1)[0]))
    except ValueError:
        return "not an IP address"
    if address.is_loopback:
        return "a loopback address"
    if address.is_unspecified:
        return "an unspecified address"
    if address.is_link_local:
        return "a link-local address"
    if address.is_multicast:
        return "a multicast address"
    if address.is_reserved:
        return "a reserved address"
    if address.is_private:
        return "a private address"
    if not address.is_global:
        return "not a globally routable address"
    return ""


def public_addresses(host: str, port: int) -> list[tuple]:
    """``getaddrinfo`` for ``host``, when every address in it is public.

    One non-public answer is enough to refuse: the connection could land on it.
    A name that does not resolve is refused too; it cannot be shown public.
    """
    if not host:
        raise RefusedHost("the URL names no host")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise RefusedHost(f"{host} does not resolve") from exc
    if not infos:
        raise RefusedHost(f"{host} does not resolve")
    for info in infos:
        literal = str(info[4][0])
        kind = non_public_kind(literal)
        if kind:
            if literal == host:
                raise RefusedHost(f"{literal} is {kind}")
            raise RefusedHost(f"{host} resolves to {literal}, {kind}")
    return infos


@dataclass(frozen=True)
class HostPolicy:
    """Where one ``import-url`` run may fetch from.

    The origin is the scheme, host and port the operator typed; it is fetched
    as asked. Anything else must resolve only to public addresses.
    ``HostPolicy(host="", port=0)`` has no origin: every host must be public.
    """

    host: str
    port: int | None

    @classmethod
    def for_url(cls, url: str) -> HostPolicy:
        parts = urlsplit(url)
        return cls(host=(parts.hostname or "").lower(), port=_port_of(parts))

    @property
    def origin(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"https://{host}" if self.port == 443 else f"https://{host}:{self.port}"

    def is_origin_host(self, host: str, port: int | None) -> bool:
        return (
            bool(self.host)
            and port is not None
            and host.lower() == self.host
            and port == self.port
        )

    def is_origin(self, url: str) -> bool:
        parts = urlsplit(url)
        return parts.scheme == "https" and self.is_origin_host(
            parts.hostname or "", _port_of(parts)
        )

    def addresses(self, host: str, port: int) -> list[tuple] | None:
        """The vetted addresses to connect to; ``None`` for the origin, taken as asked."""
        if self.is_origin_host(host, port):
            return None
        return public_addresses(host, port)

    def refusal(self, url: str) -> str:
        """Why ``url`` may not be fetched, or ``""`` when it may."""
        parts = urlsplit(url)
        port = _port_of(parts)
        if port is None:
            return f"{without_userinfo(url)} has no usable port"
        try:
            self.addresses(parts.hostname or "", port)
        except RefusedHost as exc:
            return str(exc)
        return ""


def _attach_login(
    request: urllib.request.Request, login: Login | None, policy: HostPolicy
) -> None:
    """Put ``login`` on ``request`` when it goes to the typed origin, as headers no redirect copies.

    ``carries_login`` marks the request so that the redirect handler can tell a
    hop of a logged-in chain from one that arrived from another origin.
    """
    if not login or not policy.is_origin(request.full_url):
        return
    for name, value in login.headers_for(request.full_url).items():
        request.add_unredirected_header(name, value)
    request.carries_login = True  # type: ignore[attr-defined]


class HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects that stay on HTTPS and that ``policy`` allows; refuse the rest.

    A hop keeps ``login`` only while the chain stays on the typed origin: the
    hop before it carried it and this one goes there too.
    """

    def __init__(
        self, policy: HostPolicy | None = None, login: Login | None = None
    ) -> None:
        super().__init__()
        self.policy = policy or HostPolicy(host="", port=0)
        self.login = login

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = without_userinfo(newurl)
        parsed = urlparse(target)
        if parsed.scheme != "https" or not parsed.netloc:
            _close(fp)
            raise UrlImportError(f"redirect left HTTPS: {target}")
        refusal = self.policy.refusal(target)
        if refusal:
            _close(fp)
            raise RefusedHost(f"redirect to {target} not followed: {refusal}")
        hop = super().redirect_request(req, fp, code, msg, headers, target)
        if hop is not None and getattr(req, "carries_login", False):
            _attach_login(hop, self.login, self.policy)
        return hop


class VettedHTTPSConnection(http.client.HTTPSConnection):
    """An HTTPS connection to an address ``policy`` vetted, the one it resolved.

    Resolving to check and then letting the socket resolve again would leave
    room for a second, different answer (DNS rebinding); this connects to the
    checked address, and TLS still verifies the name. Through a proxy the proxy
    resolves the target, so there the target is checked by name only.
    """

    def __init__(
        self, host: str, port: int | None = None, *, policy: HostPolicy, **kwargs
    ) -> None:
        super().__init__(host, port, **kwargs)
        self._policy = policy
        self._create_connection = self._connect_vetted

    def _connect_vetted(self, address, timeout, source_address=None):
        if self._tunnel_host:
            self._policy.addresses(self._tunnel_host, self._tunnel_port)
            return socket.create_connection(address, timeout, source_address)
        host, port = address
        vetted = self._policy.addresses(host, port)
        if vetted is None:
            return socket.create_connection(address, timeout, source_address)
        failure: OSError | None = None
        for *_, sockaddr in vetted:
            try:
                return socket.create_connection(
                    (sockaddr[0], sockaddr[1]), timeout, source_address
                )
            except OSError as exc:
                failure = exc
        raise failure or OSError(f"no address for {host}")


class VettedHTTPSHandler(urllib.request.HTTPSHandler):
    """``https://`` through :class:`VettedHTTPSConnection`."""

    def __init__(self, policy: HostPolicy) -> None:
        super().__init__()
        self.policy = policy

    def https_open(self, req):
        connection = partial(VettedHTTPSConnection, policy=self.policy)
        return self.do_open(connection, req, context=self._context)


class _HrefParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if tag == "a" and found.get("href"):
            self.refs.append(found["href"] or "")
        elif tag == "img" and found.get("src"):
            self.refs.append(found["src"] or "")


def https_url(url: str) -> str:
    """The operator's URL, or a refusal. Only ``https://`` is fetched."""
    text = (url or "").strip()
    parsed = urlparse(text)
    if parsed.scheme != "https" or not parsed.netloc:
        raise UrlImportError("import-url only fetches https://")
    return text


def document_suffixes() -> frozenset[str]:
    """Convert-known suffixes, minus HTML (linked HTML would be a crawl), archives and audio."""
    from email_to_disk.convert.registry import default_registry

    return (
        default_registry().suffixes()
        - _HTML_SUFFIXES
        - _ARCHIVE_SUFFIXES
        - _AUDIO_SUFFIXES
    )


def fetch_https(
    url: str,
    *,
    timeout: float = TIMEOUT_SECONDS,
    policy: HostPolicy | None = None,
    login: Login | None = None,
) -> Fetched:
    """GET one HTTPS URL. Follows the HTTPS redirects ``policy`` allows; records the final URL.

    Without a policy, ``url`` is the operator's own request: its origin is
    the one taken as asked. ``user:password@`` is dropped, never sent.
    ``login`` goes only to ``policy``'s origin (``_attach_login``).
    """
    checked = https_url(url)
    policy = policy or HostPolicy.for_url(checked)
    target = without_userinfo(checked)
    request = urllib.request.Request(
        target,
        headers={"User-Agent": USER_AGENT},
        method="GET",
    )
    _attach_login(request, login, policy)
    opener = urllib.request.build_opener(
        HttpsOnlyRedirectHandler(policy, login), VettedHTTPSHandler(policy)
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            headers = response.headers
            content_type = headers.get("Content-Type") or ""
            length = headers.get("Content-Length")
            if length and length.isdigit() and int(length) > MAX_BYTES:
                raise UrlImportError(
                    f"{target} is {length} bytes, above the {MAX_BYTES}-byte cap"
                )
            body = _read_capped(response, target)
            filename = _filename_from_header(headers.get("Content-Disposition") or "")
            return Fetched(
                url=response.geturl() or target,
                body=body,
                content_type=content_type,
                last_modified=headers.get("Last-Modified") or "",
                filename=filename,
            )
    except UrlImportError:
        raise
    except HTTPError as exc:
        refused_login = (
            " (the login given was not accepted)"
            if exc.code in (401, 403)
            and getattr(request, "carries_login", False)
            and policy.is_origin(exc.geturl() or target)
            else ""
        )
        raise UrlImportError(
            f"{target} returned HTTP {exc.code}{refused_login}"
        ) from exc
    except URLError as exc:
        raise UrlImportError(f"could not fetch {target}: {exc.reason}") from exc


def _read_capped(response, url: str) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        block = response.read(64 * 1024)
        if not block:
            break
        total += len(block)
        if total > MAX_BYTES:
            raise UrlImportError(f"{url} exceeded the {MAX_BYTES}-byte cap")
        chunks.append(block)
    return b"".join(chunks)


def _filename_from_header(disposition: str) -> str:
    match = _FILENAME_HEADER.search(disposition or "")
    if not match:
        return ""
    return unquote(match.group(1).strip().strip('"'))


def is_html(fetched: Fetched) -> bool:
    ctype = (fetched.content_type or "").split(";", 1)[0].strip().lower()
    if ctype in _HTML_TYPES:
        return True
    path = urlparse(fetched.url).path.lower()
    if path.endswith(tuple(_HTML_SUFFIXES)):
        return True
    if ctype in {"", "application/octet-stream", "text/plain"}:
        start = fetched.body.lstrip()[:64].lower()
        return start.startswith(b"<!doctype html") or start.startswith(b"<html")
    return False


def html_title(html: str) -> str:
    match = _TITLE.search(html)
    if not match:
        return ""
    return unescape(re.sub(r"\s+", " ", match.group(1))).strip()


def attachment_urls(html: str, base_url: str, *, suffixes: frozenset[str]) -> list[str]:
    """Document-like ``href``/``src`` on this page, in document order, unique.

    Same-page fragments, ``javascript:``, ``mailto:``, further HTML, and
    anything that is not ``https://`` are dropped, as is a link no URL parser
    can read. The page URL itself is dropped so the HTML is not fetched twice.
    ``user:password@`` is dropped from every link: a page's credentials are
    not the operator's. Whether a link's host may be fetched is
    ``HostPolicy.refusal``'s question, not this one's.
    """
    parser = _HrefParser()
    parser.feed(html)
    parser.close()
    base_url = without_userinfo(base_url)
    page = _without_fragment(base_url)
    seen = {page}
    found: list[str] = []
    for raw in parser.refs:
        href = (raw or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "data:")):
            continue
        try:
            absolute = without_userinfo(_without_fragment(urljoin(base_url, href)))
        except ValueError:
            continue
        parsed = urlparse(absolute)
        if parsed.scheme != "https" or not parsed.netloc:
            continue
        suffix = Path(unquote(parsed.path)).suffix.lower()
        if suffix not in suffixes:
            continue
        if absolute in seen:
            continue
        seen.add(absolute)
        found.append(absolute)
    return found


def _without_fragment(url: str) -> str:
    parsed = urlparse(url)
    return urlunparse(parsed._replace(fragment=""))


def _identity_name(fetched: Fetched, *, html: bool) -> str:
    """The name a fetched file is identified by: the rule every earlier import used.

    Only an exact reserved name is prefixed here. The stored name follows the
    wider rule (``filename_for``), but identity keeps this one, so that a
    page imported before that rule is still "Already imported" and no unit
    of an existing archive is identified anew.
    """
    raw = fetched.filename or Path(unquote(urlparse(fetched.url).path)).name
    if not raw or raw in {".", "/"}:
        raw = "page.html" if html else "download"
    elif "." not in Path(raw).name and html:
        raw = f"{raw}.html"
    name = EmailTools.sanitize_filename(raw)
    if name in PIPELINE_OUTPUT_NAMES:
        name = f"imported_{name}"
    return name or ("page.html" if html else "download")


def filename_for(fetched: Fetched, *, html: bool) -> str:
    """The name a fetched file is stored under, by the rule mail and ``import-files`` follow."""
    return clear_of_pipeline_names(_identity_name(fetched, html=html))


def _identity_keys(names: list[str], urls: list[str]) -> list[str]:
    """The key each file is identified by: its name, or its URL where another file shares the name.

    Keyed by name alone, two files of one name (``/2023/bescheid.pdf`` and
    ``/2024/bescheid.pdf``) collapsed into one entry, so one file's bytes were
    missing from the identity and replacing it read as "Already imported" -
    ``import-files``' RC12, which it settled the same way. A file whose name is
    its own keeps the key, and the identity, it always had. A sanitized name
    holds no ``/``, so the two kinds of key cannot meet; ``urls`` are the
    addresses asked for, unique within a run.
    """
    counts = Counter(names)
    return [url if counts[name] > 1 else name for name, url in zip(names, urls)]


def _when(fetched: Fetched) -> datetime:
    """The page's ``Last-Modified`` as an aware instant, else this instant (UTC).

    HTTP dates are always GMT (RFC 9110 §5.6.7); one that arrives without a zone
    is read as GMT too. The unit is filed in the archive's declared zone by its
    caller, never in the clock of the machine that fetched it.
    """
    if fetched.last_modified:
        try:
            moment = parsedate_to_datetime(fetched.last_modified)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            return moment
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    return datetime.now(tz=timezone.utc).replace(microsecond=0)


def _digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _decode_html(fetched: Fetched) -> str:
    charset = "utf-8"
    header = fetched.content_type or ""
    match = re.search(r"charset=([^;]+)", header, re.IGNORECASE)
    if match:
        charset = match.group(1).strip().strip("\"'")
    return fetched.body.decode(charset, errors="replace")


def _fresh_unit_dir(
    storage: ArchiveStorage, when: datetime, title: str, identity: str, tree: Path
) -> Path:
    token = identity[7:15] if identity.startswith("sha256:") else "url"
    candidate = storage.create_unit_dir(when, title, f"i{token}", tree=tree)
    suffix = 2
    while any(candidate.iterdir()):
        candidate = storage.create_unit_dir(
            when, title, f"i{token}-{suffix}", tree=tree
        )
        suffix += 1
    return candidate


def run_url_import(
    settings,
    url: str,
    *,
    dry_run: bool = False,
    knowledge: bool = False,
    max_attachments: int = MAX_ATTACHMENTS,
    fetcher: Fetcher | None = None,
    login: Login | None = None,
) -> Path | None:
    """``corpus import-url URL``. Writes one unit, or nothing on dry-run / duplicate.

    ``login`` (``url_login.login_from_options``) goes to the typed origin
    only; the run says what it sends and to where, never its value.

    The unit is filed under ``web/<host>/`` of the URL the operator asked for
    (``layout.web_tree``), not of the one a redirect ended on: a site that
    hands its files out from a CDN host would otherwise be split across two
    trees by a detail of how it serves them.

    Refused, a dry run included, while ``corpus nest`` has anything to move
    (``refuse_until_nested``): checked once the URL is known to be one this
    command would fetch, and before anything is fetched.

    A document link is fetched only if ``HostPolicy`` allows its host; one
    that is refused, or whose redirect is, is counted and named, and the unit
    is written without it. Refused links do not use up ``max_attachments``.
    """
    typed = https_url(url)
    refuse_until_nested(settings)
    policy = HostPolicy.for_url(typed)
    requested = without_userinfo(typed)
    get = fetcher or partial(fetch_https, policy=policy, login=login)
    tree = layout.web_tree(requested)
    register = REGISTER_KNOWLEDGE if knowledge else REGISTER_CORRESPONDENCE
    if login:
        print(f"Logging in with {login.description()}, sent to {policy.origin} only.")
        if login.cookies is not None and "Cookie" not in login.headers_for(requested):
            print(
                f"⚠️  The cookie file holds no cookie for {requested}; none is sent there."
            )
    page = get(requested)
    html = is_html(page)
    #: (identity name, stored name, the URL asked for, what came back)
    files: list[tuple[str, str, str, Fetched]] = []
    title = ""
    if html:
        text = _decode_html(page)
        title = html_title(text)
        files.append(
            (
                _identity_name(page, html=True),
                filename_for(page, html=True),
                requested,
                page,
            )
        )
        suffixes = document_suffixes()
        extras: list[str] = []
        refused = 0
        for link in attachment_urls(text, page.url, suffixes=suffixes):
            reason = policy.refusal(link)
            if reason:
                refused += 1
                print(f"⚠️  Skipping attachment {link}: {reason}")
            else:
                extras.append(link)
        if len(extras) > max_attachments:
            print(
                f"⚠️  {len(extras) - max_attachments} further document link(s) not fetched "
                f"(cap {max_attachments})."
            )
            extras = extras[:max_attachments]
        for extra_url in extras:
            try:
                attached = get(extra_url)
            except UrlImportError as exc:
                if isinstance(exc, RefusedHost):
                    refused += 1
                print(f"⚠️  Skipping attachment {extra_url}: {exc}")
                continue
            files.append(
                (
                    _identity_name(attached, html=False),
                    filename_for(attached, html=False),
                    extra_url,
                    attached,
                )
            )
        if refused:
            print(
                f"⚠️  {refused} document link(s) refused: a link may leave "
                f"{policy.origin} only for a public address."
            )
    else:
        files.append(
            (
                _identity_name(page, html=False),
                filename_for(page, html=False),
                requested,
                page,
            )
        )

    if not title:
        title = Path(files[0][0]).stem or "page"

    keys = _identity_keys([entry[0] for entry in files], [entry[2] for entry in files])
    # In the order of `files`, which is the order of `documents`: the n-th key
    # is the n-th copied file's, as in `import-files`.
    digests = {key: _digest(entry[3].body) for key, entry in zip(keys, files)}
    identity = identity_for_documents(digests)
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    print(f"Importing {requested} into '{storage.base_path}'.")
    if dry_run:
        for _key, name, _asked, item in files:
            print(
                f"  would copy {name}  ({len(item.body)} byte(s)) "
                f"from {without_userinfo(item.url)}"
            )
        kind = "knowledge" if knowledge else "correspondence"
        filed_under = shown_path(storage.base_path / tree, storage.archive_root)
        print(
            f"\nDry run: 1 {kind} unit would be created under {filed_under}/. "
            f"Nothing was written."
        )
        return None

    known = existing_identities(storage)
    if identity and identity in known:
        held = shown_path(storage.base_path / known[identity], storage.archive_root)
        print(f"  Already imported: {title} ({held})")
        return None

    when = _when(page)
    unit_dir = _fresh_unit_dir(storage, when, title, identity, tree)
    copied: list[str] = []
    for _key, name, _asked, item in files:
        destination = EmailTools.unique_path(unit_dir, name)
        destination.write_bytes(item.body)
        copied.append(destination.name)

    metadata = {
        "kind": UnitKind.DOCUMENT.value,
        "title": title,
        "date": time_frame.stamp_in(when, storage.zone),
        "date_synthesised": True,
        "subject": title,
        "source_url": requested,
        "source_url_final": without_userinfo(page.url),
        # The kinds of login this run sent, never a value ([] when none). A
        # unit imported before 18 November has no such key.
        "login": login.kinds() if login else [],
        "imported_at": timestamps.now(),
        "register": unit_register({"register": register}),
        "documents": copied,
        "document_digests": digests,
        "message_identity": identity,
        "content_digest": identity[7:] if identity.startswith("sha256:") else "",
    }
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    print(
        f"  Imported {title} -> {shown_path(unit_dir, storage.archive_root)}  "
        f"({len(copied)} file(s), {register})"
    )
    print(
        "Next: 'convert' then 'summarize' (walks the archive), "
        "or pass --process on this import for only these new units."
    )
    return unit_dir
