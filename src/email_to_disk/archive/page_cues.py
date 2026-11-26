"""Who a web page says wrote it, and when: its own metadata, else the site it came from.

[Feature 40](../../../docs/features/40-who-said-it-and-when.md), the "web page"
row. A page ``import-url`` copied in is addressed to the public, which is not
the same as unknown, and states its author and date - when it does - in
metadata written for search engines and link previews rather than in its text:

- **author:** ``<meta name="author">``; else the ``author`` of a JSON-LD node
  (``<script type="application/ld+json">``: an object, an array, or a
  ``@graph``, with ``@id`` references followed within the page); else
  ``<meta property="article:author">`` when it is a name and not a profile
  URL. Without any of them, the **publisher**: ``<meta name="publisher">``,
  JSON-LD ``publisher``, ``<meta property="og:site_name">``. Without that,
  **the site**: the host the page was fetched from. Every one carries
  ``evidence="page"`` and the value it was read from as its ``cue``;
- **said at:** ``article:published_time``, JSON-LD ``datePublished``,
  ``<meta name="date">``, Dublin Core's date, else the first
  ``<time datetime>``. A stated offset is kept and the precision is what was
  stated. ISO 8601 is read here, any other wording by
  ``quoted_history.stated_moment``, the archive's one reader of written
  dates. A value that does not read stays as text with an empty stamp
  (decision 7); a page that states none has no ``said_at``.

Read with the standard library's ``html.parser`` and ``json``; nothing here
fetches anything. Lenient by design: malformed markup and broken JSON-LD are
read as far as they go, and the site is always there to fall back on. Never
raises: ``index`` runs it over every imported page.
"""

from __future__ import annotations

import json
import re
from collections import deque
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit

from email_to_disk.archive.envelope import Envelope, Evidence, Moment, Party
from email_to_disk.archive.quoted_history import stated_moment

_PAGE = Evidence.PAGE.value

#: Metadata sits in the head and near the top of the body. A page is read this
#: far and no further, so one huge page cannot stall an index run.
MAX_HTML_CHARS = 2_000_000
_MAX_META = 2_000
_MAX_JSON_LD = 32
_MAX_JSON_LD_CHARS = 1_000_000
_MAX_NODES = 1_000
_MAX_VALUE_CHARS = 500

_AUTHOR_META = ("author",)
_ARTICLE_AUTHOR_META = ("article:author",)
_PUBLISHER_META = ("publisher",)
_SITE_NAME_META = ("og:site_name",)
_PUBLISHED_META = ("article:published_time",)
_DATE_META = ("date",)
_DUBLIN_CORE_DATE_META = ("dcterms.date", "dc.date", "dcterms.issued", "dc.date.issued")


class _Metadata(HTMLParser):
    """The ``<meta>`` values, JSON-LD blocks and first ``<time datetime>`` of a page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: list[tuple[str, str]] = []
        self.json_ld: list[str] = []
        self.time = ""
        self._script: list[str] | None = None
        self._script_chars = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = {key: value for key, value in attrs if value is not None}
        if tag == "meta":
            content = found.get("content")
            if content is None or len(self.meta) >= _MAX_META:
                return
            for key in ("name", "property", "itemprop"):
                label = found.get(key)
                if label:
                    self.meta.append((label.strip().casefold(), content))
        elif tag == "time" and not self.time:
            self.time = _value(found.get("datetime") or "")
        elif tag == "script":
            kind = (found.get("type") or "").split(";", 1)[0].strip().casefold()
            if kind == "application/ld+json" and len(self.json_ld) < _MAX_JSON_LD:
                self._script = []
                self._script_chars = 0

    def handle_data(self, data: str) -> None:
        if self._script is not None and self._script_chars < _MAX_JSON_LD_CHARS:
            self._script.append(data)
            self._script_chars += len(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._finish_script()

    def _finish_script(self) -> None:
        if self._script is not None:
            if self._script_chars <= _MAX_JSON_LD_CHARS:
                self.json_ld.append("".join(self._script))
            self._script = None

    def finish(self) -> None:
        """End what the document left open: an unclosed JSON-LD script still counts."""
        self._finish_script()


def _value(text: str) -> str:
    """An attribute or JSON value as a cue: whitespace collapsed, bounded."""
    return " ".join(str(text).split())[:_MAX_VALUE_CHARS]


def _is_url(value: str) -> bool:
    folded = value.casefold()
    return "://" in folded or folded.startswith(("//", "www."))


def _read(html: str) -> _Metadata:
    parser = _Metadata()
    try:
        parser.feed(html[:MAX_HTML_CHARS])
        parser.close()
    except Exception:
        # HTMLParser is lenient, but a page is untrusted input and whatever was
        # read before a failure is still the page's own metadata.
        pass
    parser.finish()
    return parser


# --------------------------------------------------------------------------
# JSON-LD
# --------------------------------------------------------------------------


def _json(block: str) -> object:
    """A JSON-LD block, or None. Tolerates the comment and CDATA wrappers old pages put round it."""
    text = block.strip()
    for opening, closing in (
        ("<!--", "-->"),
        ("//<![CDATA[", "//]]>"),
        ("<![CDATA[", "]]>"),
    ):
        if text.startswith(opening) and text.endswith(closing):
            text = text[len(opening) : -len(closing)].strip()
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def _nodes(blocks: list[str]) -> list[dict]:
    """The top-level nodes of every block: an object, the items of an array, and its ``@graph``.

    Nested nodes are not authors of the page: a product page's reviews carry
    an ``author`` each, and none of them wrote the page.
    """
    nodes: list[dict] = []
    for block in blocks:
        pending: deque[tuple[object, int]] = deque([(_json(block), 0)])
        while pending and len(nodes) < _MAX_NODES:
            item, depth = pending.popleft()
            if isinstance(item, list) and depth < 3:
                pending.extend((entry, depth + 1) for entry in item[:_MAX_NODES])
            elif isinstance(item, dict):
                nodes.append(item)
                graph = item.get("@graph")
                if isinstance(graph, (list, dict)) and depth < 3:
                    pending.append((graph, depth + 1))
    return nodes


def _identified(nodes: list[dict]) -> dict[str, dict]:
    """Nodes by their ``@id``, so that ``{"@id": ...}`` can be followed."""
    found: dict[str, dict] = {}
    for node in nodes:
        identifier = node.get("@id")
        if isinstance(identifier, str) and identifier not in found:
            found[identifier] = node
    return found


def _names(value: object, identified: dict[str, dict]) -> list[str]:
    """The names a JSON-LD ``author`` or ``publisher`` value states."""
    items = value if isinstance(value, list) else [value]
    names: list[str] = []
    for item in items[:20]:
        if isinstance(item, dict):
            name = item.get("name")
            if name is None and isinstance(item.get("@id"), str):
                name = identified.get(item["@id"], {}).get("name")
            if isinstance(name, dict):
                name = name.get("@value")
            if isinstance(name, list):
                name = next((entry for entry in name if isinstance(entry, str)), None)
            item = name
        if isinstance(item, str):
            text = _value(item)
            if text and not _is_url(text):
                names.append(text)
    return names


def _json_ld_names(nodes: list[dict], key: str) -> list[str]:
    identified = _identified(nodes)
    for node in nodes:
        if key in node:
            names = _names(node[key], identified)
            if names:
                return names
    return []


def _json_ld_values(nodes: list[dict], key: str) -> list[str]:
    values: list[str] = []
    for node in nodes:
        value = node.get(key)
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, str) and _value(item):
                values.append(_value(item))
    return values


# --------------------------------------------------------------------------
# Who
# --------------------------------------------------------------------------


def _meta_values(
    found: _Metadata, keys: tuple[str, ...], *, names: bool = False
) -> list[str]:
    values: list[str] = []
    for key, content in found.meta:
        if key in keys:
            text = _value(content)
            if text and not (names and _is_url(text)) and text not in values:
                values.append(text)
    return values


def _parties(values: list[str]) -> tuple[Party, ...]:
    unique = list(dict.fromkeys(values))
    return tuple(Party(name=value, evidence=_PAGE, cue=value) for value in unique)


def _site(url: str) -> tuple[Party, ...]:
    """The host the page came from: who published it, when the page says nothing else."""
    text = str(url or "").strip()
    try:
        host = urlsplit(text).hostname or ""
    except ValueError:
        host = ""
    return (Party(name=host, evidence=_PAGE, cue=text),) if host else ()


def _authors(found: _Metadata, nodes: list[dict], url: str) -> tuple[Party, ...]:
    for values in (
        lambda: _meta_values(found, _AUTHOR_META, names=True),
        lambda: _json_ld_names(nodes, "author"),
        lambda: _meta_values(found, _ARTICLE_AUTHOR_META, names=True),
        lambda: _meta_values(found, _PUBLISHER_META, names=True),
        lambda: _json_ld_names(nodes, "publisher"),
        lambda: _meta_values(found, _SITE_NAME_META, names=True),
    ):
        parties = _parties(values())
        if parties:
            return parties
    return _site(url)


# --------------------------------------------------------------------------
# When
# --------------------------------------------------------------------------

#: ISO 8601 as page metadata writes it, fractional seconds and ``Z`` included
#: (``2018-06-07T08:00:00.000Z``). Read here first, strictly; anything else goes
#: to the archive's reader of written dates (``stated_moment``).
_ISO = re.compile(
    r"(?P<date>\d{4}-\d{2}-\d{2})"
    r"(?:[T ](?P<hour>\d{2}):(?P<minute>\d{2})(?::(?P<second>\d{2})(?:[.,]\d+)?)?)?"
    r"\s*(?P<offset>Z|[+-]\d{2}(?::?\d{2})?)?",
    re.IGNORECASE,
)


def _offset(text: str) -> timezone | None:
    if text.upper() == "Z":
        return timezone.utc
    sign = -1 if text[0] == "-" else 1
    digits = text[1:].replace(":", "")
    hours, minutes = int(digits[:2]), int(digits[2:4] or 0)
    if hours > 23 or minutes > 59:
        return None
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def _iso(value: str) -> Moment | None:
    match = _ISO.fullmatch(value)
    if match is None:
        return None
    try:
        day = datetime.strptime(match["date"], "%Y-%m-%d")
        if match["hour"] is None:
            return Moment(
                stamp=day.date().isoformat(),
                precision="day",
                evidence=_PAGE,
                text=value,
            )
        precision = "second" if match["second"] is not None else "minute"
        moment = day.replace(
            hour=int(match["hour"]),
            minute=int(match["minute"]),
            second=int(match["second"] or 0),
        )
        if match["offset"]:
            zone = _offset(match["offset"])
            if zone is None:
                return Moment(evidence=_PAGE, text=value)
            moment = moment.replace(tzinfo=zone)
    except ValueError:
        return Moment(evidence=_PAGE, text=value)
    spec = "seconds" if precision == "second" else "minutes"
    return Moment(
        stamp=moment.isoformat(timespec=spec),
        precision=precision,
        evidence=_PAGE,
        text=value,
    )


def _moment(value: str) -> Moment:
    """When ``value`` says, as precisely as it says it; an empty stamp when it does not read.

    ISO 8601 first; anything else - "Thu, 07 Jun 2018 10:00:00 GMT",
    "7. Juni 2018" - as the archive reads every written date.
    """
    moment = _iso(value)
    if moment is None:
        moment = stated_moment(value, _PAGE)
    return moment if moment is not None else Moment(evidence=_PAGE, text=value)


def _said_at(found: _Metadata, nodes: list[dict]) -> Moment | None:
    stated = [
        *_meta_values(found, _PUBLISHED_META),
        *_json_ld_values(nodes, "datePublished"),
        *_meta_values(found, _DATE_META),
        *_meta_values(found, _DUBLIN_CORE_DATE_META),
        *([found.time] if found.time else []),
    ]
    moments = [_moment(value) for value in stated[:50]]
    return next(
        (moment for moment in moments if moment.stamp), moments[0] if moments else None
    )


def page_envelope(html: str, *, url: str) -> Envelope:
    """The envelope of an imported web page, read from its own HTML. Never raises.

    ``url`` is where the page was fetched from (``source_url_final`` in its
    ``unit_metadata.json``, else ``source_url``); its host is the author of
    last resort.
    """
    found = _read(html if isinstance(html, str) else "")
    nodes = _nodes(found.json_ld)
    return Envelope(
        authors=_authors(found, nodes, url),
        addressees=(),
        said_at=_said_at(found, nodes),
        public=True,
    )
