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

[Feature 37](../../../docs/features/37-a-page-is-not-a-conversation.md).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import hashlib
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlparse, urlunparse
import urllib.request

from email_to_disk.acquire.importer import existing_identities
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.archive.identity import identity_for_documents
from email_to_disk.archive.nest_mail import refuse_until_nested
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
_FILENAME_HEADER = re.compile(
    r"filename\*?=(?:UTF-8''|utf-8'')?\"?([^\";]+)", re.IGNORECASE
)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


class UrlImportError(Exception):
    """The URL could not be copied in. Nothing was written."""


@dataclass(frozen=True)
class Fetched:
    """Bytes from one GET, after HTTPS redirects."""

    url: str
    body: bytes
    content_type: str = ""
    last_modified: str = ""
    filename: str = ""


Fetcher = Callable[[str], Fetched]


class HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects that stay on HTTPS; refuse anything else."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or not parsed.netloc:
            raise UrlImportError(f"redirect left HTTPS: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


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
    """Convert-known suffixes, minus HTML (linked HTML would be a crawl) and archives."""
    from email_to_disk.convert.registry import default_registry

    return default_registry().suffixes() - _HTML_SUFFIXES - _ARCHIVE_SUFFIXES


def fetch_https(url: str, *, timeout: float = TIMEOUT_SECONDS) -> Fetched:
    """GET one HTTPS URL. Follows HTTPS redirects; records the final URL."""
    target = https_url(url)
    request = urllib.request.Request(
        target,
        headers={"User-Agent": USER_AGENT},
        method="GET",
    )
    opener = urllib.request.build_opener(HttpsOnlyRedirectHandler)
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
        raise UrlImportError(f"{target} returned HTTP {exc.code}") from exc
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
    anything that is not ``https://`` are dropped. The page URL itself is
    dropped so the HTML is not fetched twice.
    """
    parser = _HrefParser()
    parser.feed(html)
    parser.close()
    page = _without_fragment(base_url)
    seen = {page}
    found: list[str] = []
    for raw in parser.refs:
        href = (raw or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "data:")):
            continue
        absolute = _without_fragment(urljoin(base_url, href))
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


def filename_for(fetched: Fetched, *, html: bool) -> str:
    raw = fetched.filename or Path(unquote(urlparse(fetched.url).path)).name
    if not raw or raw in {".", "/"}:
        raw = "page.html" if html else "download"
    elif "." not in Path(raw).name and html:
        raw = f"{raw}.html"
    name = EmailTools.sanitize_filename(raw)
    if name in PIPELINE_OUTPUT_NAMES:
        name = f"imported_{name}"
    return name or ("page.html" if html else "download")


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
        candidate = storage.create_unit_dir(when, title, f"i{token}-{suffix}", tree=tree)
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
) -> Path | None:
    """``corpus import-url URL``. Writes one unit, or nothing on dry-run / duplicate.

    The unit is filed under ``web/<host>/`` of the URL the operator asked for
    (``layout.web_tree``), not of the one a redirect ended on: a site that
    hands its files out from a CDN host would otherwise be split across two
    trees by a detail of how it serves them.

    Refused, a dry run included, while ``corpus nest`` has anything to move
    (``refuse_until_nested``): checked once the URL is known to be one this
    command would fetch, and before anything is fetched.
    """
    get = fetcher or fetch_https
    requested = https_url(url)
    refuse_until_nested(settings)
    tree = layout.web_tree(requested)
    register = REGISTER_KNOWLEDGE if knowledge else REGISTER_CORRESPONDENCE
    page = get(requested)
    html = is_html(page)
    files: list[tuple[str, Fetched]] = []
    title = ""
    if html:
        text = _decode_html(page)
        title = html_title(text)
        files.append((filename_for(page, html=True), page))
        suffixes = document_suffixes()
        extras = attachment_urls(text, page.url, suffixes=suffixes)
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
                print(f"⚠️  Skipping attachment {extra_url}: {exc}")
                continue
            files.append((filename_for(attached, html=False), attached))
    else:
        files.append((filename_for(page, html=False), page))

    if not title:
        title = Path(files[0][0]).stem or "page"

    digests = {name: _digest(item.body) for name, item in files}
    identity = identity_for_documents(digests)
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    print(f"Importing {requested} into '{storage.base_path}'.")
    if dry_run:
        for name, item in files:
            print(f"  would copy {name}  ({len(item.body)} byte(s)) from {item.url}")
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
    written: dict[str, str] = {}
    for name, item in files:
        destination = EmailTools.unique_path(unit_dir, name)
        destination.write_bytes(item.body)
        copied.append(destination.name)
        written[destination.name] = digests[name]

    metadata = {
        "kind": UnitKind.DOCUMENT.value,
        "title": title,
        "date": time_frame.stamp_in(when, storage.zone),
        "date_synthesised": True,
        "subject": title,
        "source_url": requested,
        "source_url_final": page.url,
        "imported_at": timestamps.now(),
        "register": unit_register({"register": register}),
        "documents": copied,
        "document_digests": written,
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
