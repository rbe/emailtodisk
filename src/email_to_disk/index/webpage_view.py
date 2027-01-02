"""A web page stored in a WARC file, shown as it looked, without the network.

`corpus import-url` keeps a page as one WARC file in the unit folder: the page,
its linked pages one level deep, its images and documents, and, when a browser
rendered it, the page after its scripts ran as a ``resource`` record whose
``WARC-Concurrent-To`` names the page's ``response``. ``webpage_file`` turns
one stored page into one self-contained HTML document for ``/api/webpage``.

**Which HTML.** Without ``url`` the page is the first ``response``; with it,
the first ``response`` whose target URI is ``url`` (fragment and user-info
dropped). The rendered form is shown when the WARC holds one for that response
and ``form`` is not ``"sent"``; else the HTML as the server sent it. A stored
response that is not HTML is served as its own bytes and type.

**Nothing loads from the network.** The document is served under the policy of
every archive file (``FILE_CSP``, widened only for links, below): no script, no
fetch, no frame, images only as ``data:``. So a stored image or stylesheet is put into the document: an
image as a ``data:`` URI, a stylesheet as a ``<style>`` element. What the WARC
does not hold stays out: a ``<script>``, a ``<link>``, a ``<base>`` and a
``<meta http-equiv>`` are removed, an image the WARC lacks loses its ``src``,
and every ``on...`` attribute is removed. In the rendered form a
``<noscript>`` element is removed too, because its scripts did run.

**Links** (decision of the owner, 10 December 2026). A link to a response the
WARC holds opens that stored copy through ``/api/webpage``. A link that only
names a place on the same page stays. A link to any other ``https``, ``http``
or ``mailto`` address opens the live web in a new tab, without a referrer, and
carries a visible mark "live web" after its text and an explaining ``title``,
so the reader always knows which click leaves the archive. That is why an HTML
page gets ``WEBPAGE_CSP``, which admits that one new tab, and not
``FILE_CSP``. A link of any other scheme loses its ``href``.

The bytes on disk are never touched; this is a rendering, not the evidence.
`warcio` is imported inside the call: the command line must not load it at
start.
"""

from __future__ import annotations

import base64
import codecs
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
import re
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.unit_view import (
    FILE_CSP,
    content_disposition,
    unit_file_target,
)

#: One record's body read for a page, a stylesheet or an image.
MAX_RECORD_BYTES = 32 * 1024 * 1024
#: Image bytes put into one served page as ``data:`` URIs; the rest lose their ``src``.
MAX_INLINE_BYTES = 64 * 1024 * 1024

_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
#: Elements removed with their content.
_DROPPED_WITH_CONTENT = frozenset({"script"})
#: Elements removed, empty or void.
_DROPPED_TAGS = frozenset({"base", "link"})
#: Attributes that name an image to show.
_IMAGE_ATTRIBUTES = {
    "img": "src",
    "input": "src",
    "video": "poster",
    "body": "background",
    "table": "background",
    "td": "background",
    "th": "background",
}
#: Attributes that would load a document or send a request.
_FETCH_ATTRIBUTES = frozenset(
    {"srcset", "sizes", "ping", "action", "formaction", "data", "srcdoc", "target"}
)
#: Their ``src`` would load a frame or a recording; the WARC is not consulted for them.
_FRAME_AND_MEDIA_TAGS = frozenset(
    {"iframe", "frame", "embed", "audio", "video", "source", "track"}
)
_LINK_TAGS = frozenset({"a", "area"})
#: A link to one of these opens outside serve; any other scheme loses its ``href``.
_LIVE_SCHEMES = frozenset({"https", "http", "mailto"})
#: Marks a link to the live web, for the page's reader and for a test.
LIVE_LINK_ATTRIBUTE = "data-live-web"
#: Shown inside each ``<a>`` to the live web, after its text. Styled inline, the
#: only style ``WEBPAGE_CSP`` admits besides the page's own.
LIVE_LINK_MARK = (
    '<span data-live-web-mark="" style="all:initial;display:inline-block;'
    "margin-left:.25em;padding:0 .3em;border:1px solid #b45309;border-radius:.3em;"
    'color:#b45309;background:#fff7ed;font:600 11px/1.4 sans-serif;white-space:nowrap">'
    "&#8599; live web</span>"
)

#: ``FILE_CSP`` with one difference: a click on a link to the live web may open
#: a new tab that is not sandboxed, so the site there works. Script, fetches,
#: frames and remote images stay refused in the page itself.
WEBPAGE_CSP = FILE_CSP + " allow-popups allow-popups-to-escape-sandbox"
_CSS_URL = re.compile(r"""url\(\s*(['"]?)([^'")]*)\1\s*\)""", re.IGNORECASE)
_META_CHARSET = re.compile(
    rb"""<meta[^>]+charset\s*=\s*["']?([A-Za-z0-9_.:-]+)""", re.I
)
_STYLE_END = re.compile(r"</(style)", re.IGNORECASE)

ROUTE = "/api/webpage"


@dataclass(frozen=True)
class _Entry:
    offset: int
    record_id: str
    url: str
    status: str
    content_type: str
    charset: str


@dataclass
class _Warc:
    """Where each record starts, read once per request; bodies are read on demand."""

    path: Path
    responses: dict[str, _Entry]
    first: _Entry | None
    #: Rendered HTML by the record id of the response it was made from.
    rendered: dict[str, _Entry]

    def body(self, entry: _Entry) -> bytes | None:
        """The decoded body of the record at ``entry.offset``, or None over the limit."""
        from warcio.archiveiterator import ArchiveIterator

        with self.path.open("rb") as handle:
            handle.seek(entry.offset)
            for record in ArchiveIterator(handle):
                body = record.content_stream().read(MAX_RECORD_BYTES + 1)
                return body if len(body) <= MAX_RECORD_BYTES else None
        return None


def webpage_file(
    storage_or_root: ArchiveStorage | Path | str,
    path: str,
    url: str = "",
    form: str = "",
    link_pass: str = "",
) -> dict:
    """One stored response of the WARC at ``path`` as ``unit_file`` returns a file, or ``error``.

    ``url`` picks a response (default: the page); ``form`` ``"sent"`` skips the
    rendered form. A link to a stored page carries ``link_pass``, if one is
    given (``serve/login_gate.py``). The keys are those of ``unit_file``: ``body``,
    ``content_type``, ``disposition``, ``csp``, ``filename``, ``path``.
    """
    root, target, refusal = unit_file_target(storage_or_root, path)
    if refusal:
        return refusal
    if target.suffix.lower() != ".warc":
        return {"error": "Not a WARC file.", "status": 400}
    try:
        warc = _index(target)
    except Exception as e:
        return {"error": f"Not a readable WARC file: {e}", "status": 400}
    entry = warc.responses.get(_key(url)) if url.strip() else warc.first
    if entry is None:
        shown = _key(url) if url.strip() else "a page"
        return {"error": f"The WARC file holds no response for {shown}.", "status": 404}

    relative = str(target.relative_to(root))
    shown_entry = entry
    if form != "sent" and entry.record_id in warc.rendered:
        shown_entry = warc.rendered[entry.record_id]
    try:
        body = warc.body(shown_entry)
    except Exception as e:
        return {"error": f"Not a readable WARC file: {e}", "status": 400}
    if body is None:
        return {
            "error": "The stored response is over the limit of 32 MB.",
            "status": 413,
        }
    name = PurePosixPath(unquote(urlsplit(entry.url).path)).name or "index.html"
    result = {
        "csp": FILE_CSP,
        "path": relative,
        "filename": name,
        "disposition": content_disposition(name),
    }
    if shown_entry.content_type not in _HTML_TYPES:
        return {
            **result,
            "body": body,
            "content_type": shown_entry.content_type or "application/octet-stream",
        }
    html = _decode(body, shown_entry.charset)
    rewriter = _Rewriter(
        warc,
        relative,
        entry.url,
        drop_noscript=shown_entry is not entry,
        link_pass=link_pass,
    )
    return {
        **result,
        "csp": WEBPAGE_CSP,
        "body": rewriter.rewrite(html).encode("utf-8"),
        "content_type": "text/html; charset=utf-8",
    }


def webpage_href(warc_path: str, url: str, link_pass: str = "") -> str:
    """The ``/api/webpage`` address of one stored response."""
    address = f"{ROUTE}?path={quote(warc_path, safe='')}&url={quote(url, safe='')}"
    return f"{address}&pass={quote(link_pass, safe='')}" if link_pass else address


def _index(path: Path) -> _Warc:
    from warcio.archiveiterator import ArchiveIterator

    responses: dict[str, _Entry] = {}
    resources: list[tuple[str, _Entry]] = []
    first: _Entry | None = None
    with path.open("rb") as handle:
        records = ArchiveIterator(handle)
        for record in records:
            if record.rec_type not in ("response", "resource"):
                continue
            headers = record.rec_headers
            if record.rec_type == "response":
                http = record.http_headers
                raw_type = (http.get_header("Content-Type") or "") if http else ""
                status = http.get_statuscode() if http else ""
            else:
                raw_type = headers.get_header("Content-Type") or ""
                status = "200"
            content_type, charset = _media_type(raw_type)
            entry = _Entry(
                offset=records.get_record_offset(),
                record_id=_record_id(headers.get_header("WARC-Record-ID")),
                url=headers.get_header("WARC-Target-URI") or "",
                status=status,
                content_type=content_type,
                charset=charset,
            )
            if record.rec_type == "resource":
                concurrent = _record_id(headers.get_header("WARC-Concurrent-To"))
                if concurrent and content_type in _HTML_TYPES:
                    resources.append((concurrent, entry))
                continue
            if first is None:
                first = entry
            responses.setdefault(_key(entry.url), entry)
    rendered: dict[str, _Entry] = {}
    for concurrent, entry in resources:
        rendered.setdefault(concurrent, entry)
    if first is None:
        raise ValueError("it holds no response")
    return _Warc(path, responses, first, rendered)


def _record_id(value: str | None) -> str:
    return (value or "").strip().strip("<>")


def _media_type(raw: str) -> tuple[str, str]:
    kind, _sep, rest = raw.partition(";")
    match = re.search(r"charset\s*=\s*[\"']?([A-Za-z0-9_.:-]+)", rest, re.IGNORECASE)
    return kind.strip().lower(), (match.group(1) if match else "")


def _key(url: str) -> str:
    """``url`` without its fragment and user-info, scheme and host in lower case."""
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower()
        if ":" in host:
            host = f"[{host}]"
        netloc = host + (f":{parts.port}" if parts.port else "")
    except ValueError:
        return url.strip()
    return urlunsplit((parts.scheme.lower(), netloc, parts.path, parts.query, ""))


def _decode(body: bytes, charset: str) -> str:
    candidates = [charset]
    found = _META_CHARSET.search(body[:4096])
    if found:
        candidates.append(found.group(1).decode("ascii", "replace"))
    for name in candidates:
        if not name:
            continue
        try:
            codecs.lookup(name)
        except LookupError:
            continue
        return body.decode(name, errors="replace")
    return body.decode("utf-8", errors="replace")


#: "<" in the text of a style element, but not the "<!--" of an old page.
_MARKUP_IN_CSS = re.compile(r"<(?!!--)")


class _Rewriter(HTMLParser):
    """Re-emits the document token by token, with the rewrites of the module docstring."""

    def __init__(
        self,
        warc: _Warc,
        warc_path: str,
        page_url: str,
        *,
        drop_noscript: bool,
        link_pass: str = "",
    ) -> None:
        super().__init__(convert_charrefs=False)
        self._warc = warc
        self._warc_path = warc_path
        self._link_pass = link_pass
        self._base = page_url
        self._base_set = False
        self._dropped = set(_DROPPED_WITH_CONTENT)
        if drop_noscript:
            self._dropped.add("noscript")
        self._skip_tag = ""
        self._skip_depth = 0
        self._in_style = False
        self._out: list[str] = []
        self._inlined = 0
        self._images: dict[str, str] = {}
        #: For each open ``<a>``: whether it leads to the live web.
        self._anchors: list[bool] = []

    def rewrite(self, html: str) -> str:
        self.feed(html)
        self.close()
        return "".join(self._out)

    # Tokens.

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, self.get_starttag_text() or "", closed=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, self.get_starttag_text() or "", closed=True)

    def handle_endtag(self, tag: str) -> None:
        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth -= 1
                if self._skip_depth == 0:
                    self._skip_tag = ""
            return
        if tag == "style":
            self._in_style = False
        if tag in _DROPPED_TAGS:
            return
        if tag == "a" and self._anchors and self._anchors.pop():
            self._out.append(LIVE_LINK_MARK)
        self._out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self._skip_tag:
            return
        if self._in_style:
            # In SVG a browser reads the text of <style> as markup, so a tag
            # in it would come alive. "\3c " is "<" for CSS and text for HTML.
            # "<!--" stays: old pages wrap a style sheet in it, and it starts
            # no element.
            data = _MARKUP_IN_CSS.sub(r"\\3c ", self._css(data, self._base))
        self._out.append(data)

    def handle_entityref(self, name: str) -> None:
        if not self._skip_tag:
            self._out.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if not self._skip_tag:
            self._out.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        """Dropped, like ``<?...>`` and ``<![...]>``: a browser can end it earlier.

        Then it reads the rest as markup that this class did not rewrite.
        """

    def handle_decl(self, decl: str) -> None:
        if not self._skip_tag and decl.lower().startswith("doctype"):
            self._out.append(f"<!{decl}>")

    def handle_pi(self, data: str) -> None:
        """Dropped, see ``handle_comment``."""

    def unknown_decl(self, data: str) -> None:
        """Dropped, see ``handle_comment``."""

    # Rewrites.

    def _start(
        self, tag: str, attrs: list[tuple[str, str | None]], raw: str, *, closed: bool
    ) -> None:
        if self._skip_tag:
            if tag == self._skip_tag and not closed:
                self._skip_depth += 1
            return
        if tag in self._dropped:
            if not closed:
                self._skip_tag, self._skip_depth = tag, 1
            return
        if tag == "base":
            href = _attr(attrs, "href")
            if href and not self._base_set:
                self._base = urljoin(self._base, href)
                self._base_set = True
            return
        if tag == "link":
            self._stylesheet(attrs)
            return
        if tag == "meta" and _attr(attrs, "http-equiv") is not None:
            return
        if tag == "style" and not closed:
            self._in_style = True
        kept = self._attributes(tag, attrs, closed=closed)
        if kept == attrs:
            self._out.append(raw)
            return
        shown = "".join(
            f" {name}" if value is None else f' {name}="{escape(value, quote=True)}"'
            for name, value in kept
        )
        self._out.append(f"<{tag}{shown}{' /' if closed else ''}>")

    def _attributes(
        self, tag: str, attrs: list[tuple[str, str | None]], *, closed: bool
    ) -> list[tuple[str, str | None]]:
        image_attribute = _IMAGE_ATTRIBUTES.get(tag)
        kept: list[tuple[str, str | None]] = []
        live = False
        if tag in _LINK_TAGS:
            href = _attr(attrs, "href")
            if href is None:
                href = _attr(attrs, "xlink:href")  # A link in an SVG image.
            if href is not None:
                link, live = self._link(href)
                kept.extend(link)
            if tag == "a" and not closed:
                self._anchors.append(live)
        for name, value in attrs:
            if name.startswith("on") or name in _FETCH_ATTRIBUTES:
                continue
            if tag in _LINK_TAGS and (
                name in ("href", "xlink:href", LIVE_LINK_ATTRIBUTE)
                or (live and name in ("rel", "title"))
            ):
                continue
            if name == "src" and tag in _FRAME_AND_MEDIA_TAGS:
                continue
            if name == image_attribute:
                image = self._image(value or "", self._base)
                if image:
                    kept.append((name, image))
                continue
            if name == "style" and value:
                kept.append((name, self._css(value, self._base)))
                continue
            kept.append((name, value))
        if tag == "img" and not any(name == "src" for name, _value in kept):
            image = self._first_srcset_image(_attr(attrs, "srcset") or "")
            if image:
                kept.append(("src", image))
        return kept

    def _link(self, href: str) -> tuple[list[tuple[str, str | None]], bool]:
        """The attributes that replace ``href``, and whether the link leads to the live web."""
        raw = href.strip()
        if not raw or raw.startswith("#"):
            return [("href", href)], False
        absolute = urljoin(self._base, raw)
        if _key(absolute) in self._warc.responses:
            return [
                ("href", webpage_href(self._warc_path, absolute, self._link_pass))
            ], False
        shown = _shown(absolute)
        if urlsplit(absolute).scheme.lower() not in _LIVE_SCHEMES:
            return [("title", f"Not archived: {shown}")], False
        return [
            ("href", shown),
            ("target", "_blank"),
            ("rel", "noopener noreferrer"),
            ("title", f"Opens the live web, not archived: {shown}"),
            (LIVE_LINK_ATTRIBUTE, ""),
        ], True

    def _stylesheet(self, attrs: list[tuple[str, str | None]]) -> None:
        rel = (_attr(attrs, "rel") or "").lower().split()
        href = _attr(attrs, "href")
        if "stylesheet" not in rel or not href:
            return
        absolute = urljoin(self._base, href)
        entry = self._warc.responses.get(_key(absolute))
        if entry is None or entry.content_type != "text/css" or entry.status != "200":
            return
        body = self._warc.body(entry)
        if body is None:
            return
        css = self._css(_decode(body, entry.charset), absolute)
        media = _attr(attrs, "media")
        opening = f'<style media="{escape(media, quote=True)}">' if media else "<style>"
        # The sheet must not end the element early; "\/" is "/" in CSS.
        safe = _STYLE_END.sub(r"<\\/\1", css)
        self._out.append(f"{opening}{safe}</style>")

    def _css(self, css: str, base: str) -> str:
        def replace(match: re.Match) -> str:
            image = self._image(match.group(2), base)
            return f'url("{image}")' if image else "none"

        return _CSS_URL.sub(replace, css)

    def _first_srcset_image(self, srcset: str) -> str:
        for candidate in srcset.split(","):
            words = candidate.split()
            if words:
                image = self._image(words[0], self._base)
                if image:
                    return image
        return ""

    def _image(self, src: str, base: str) -> str:
        """A ``data:`` URI of the stored image at ``src``, or "" when the WARC lacks it."""
        raw = src.strip()
        if raw.startswith("data:"):
            return raw
        if not raw:
            return ""
        key = _key(urljoin(base, raw))
        if key in self._images:
            return self._images[key]
        entry = self._warc.responses.get(key)
        image = ""
        if (
            entry is not None
            and entry.status == "200"
            and entry.content_type.startswith("image/")
        ):
            body = self._warc.body(entry)
            if body is not None and self._inlined + len(body) <= MAX_INLINE_BYTES:
                self._inlined += len(body)
                encoded = base64.b64encode(body).decode("ascii")
                image = f"data:{entry.content_type};base64,{encoded}"
        self._images[key] = image
        return image


def _attr(attrs: list[tuple[str, str | None]], name: str) -> str | None:
    for key, value in attrs:
        if key == name:
            return value if value is not None else ""
    return None


def _shown(url: str) -> str:
    """``url`` without user-info, for a ``title``."""
    return _key(url) or url
