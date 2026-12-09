"""A web page stored as one WARC file: the page, what it links to, one sidecar.

`corpus import-url` keeps a page as a single uncompressed WARC (ISO 28500) in
the unit folder. This reads it and returns its text as **one** sidecar,
`Seite.warc` -> `Seite.warc.md`, exactly as `ZipConverter` does for a ZIP, and
for the same reasons: the folder gains one file, nothing is unpacked into it,
and every part that is not read is listed with its reason.

**What is read, in file order.** The first `response` record is the page. When a
`resource` record names that response in `WARC-Concurrent-To` and is HTML, it is
the page as rendered after its scripts ran, and its text is read instead of the
response's. Each later `response` with an HTML content type is a linked page.
Each later `response` whose URL path ends in a suffix the registry reads is a
linked document, read by the converter for that suffix. Images stay in the WARC
and are counted, not read (no OCR). `.warc`, `.zip` and audio or video suffixes
are not followed, as `acquire/import_url.py` does not follow them. A response
with a status other than 200 is listed as not read. `request`, `warcinfo` and
`metadata` records are skipped without a word.

**Each part is written to a private temporary file**, converted and deleted.
The URL is display text: the user-info part (`user:password@`) is dropped from
every heading and every reason.

**Limits.** One record's body is read to at most `MAX_RECORD_BYTES`, all bodies
together to at most `MAX_TOTAL_BYTES`, and at most `MAX_PARTS` parts are read.
A part over a limit is listed as not read; it does not fail the file.

**It never raises and holds no state.** The driver calls one instance from
several threads. `warcio` is imported inside the call, because this module is
imported by the registry and the command line must not load converter libraries
at start.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path, PurePosixPath
import tempfile
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlsplit

from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.archive.provenance import HEARD_SUFFIXES
from email_to_disk.convert.base import (
    ConversionResult,
    Converter,
    display_path,
    emit,
    shown_as,
)
from email_to_disk.convert.zipped import _count, _shown, _size

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.convert.registry import ConverterRegistry
    from email_to_disk.settings import PipelineSettings

#: One record's body, as for a file `import-url` fetches.
MAX_RECORD_BYTES = 32 * 1024 * 1024
#: All bodies read from one WARC.
MAX_TOTAL_BYTES = 256 * 1024 * 1024
#: Parts read from one WARC; the rest are counted.
MAX_PARTS = 100

_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
#: Not followed from a page: an archive, a recording, another WARC.
_NOT_FOLLOWED = frozenset({".zip", ".warc"}) | frozenset(HEARD_SUFFIXES)
_REASON_CHARS = 500
_LISTED = 20

_PAGE = "page"
_LINKED = "linked page"
_DOCUMENT = "document"


@dataclass(frozen=True)
class _Part:
    kind: str
    url: str
    suffix: str
    body: bytes


@dataclass(frozen=True)
class _Read:
    kind: str
    url: str
    text: str
    used_ocr: bool


@dataclass(frozen=True)
class _NotRead:
    label: str
    reason: str


@dataclass
class _Walk:
    """Everything one call accumulates, kept in the call rather than the converter."""

    parts: list[_Part] = field(default_factory=list)
    not_read: list[_NotRead] = field(default_factory=list)
    #: Rendered HTML by the record id of the response it was made from.
    rendered: dict[str, bytes] = field(default_factory=dict)
    first_id: str = ""
    first_index: int = -1
    images: int = 0
    other: int = 0
    records: int = 0
    total_bytes: int = 0
    overflow: int = 0


class WarcConverter(Converter):
    """A `.warc` file, its parts read through ``registry``."""

    name = "warc"
    suffixes = (".warc",)

    def __init__(self, registry: "ConverterRegistry") -> None:
        self._registry = registry

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        path = Path(path)
        try:
            with tempfile.TemporaryDirectory(prefix="email-to-disk-warc-") as scratch:
                return self._convert(path, settings, Path(scratch))
        except Exception as e:
            return ConversionResult.failure(self.name, f"WARC reading failed: {e}")

    def _convert(
        self, path: Path, settings: "PipelineSettings", scratch: Path
    ) -> ConversionResult:
        walk = _Walk()
        try:
            self._collect(path, walk)
        except Exception as e:
            return ConversionResult.failure(self.name, f"Not a readable WARC file: {e}")
        if walk.records == 0:
            return ConversionResult.failure(
                self.name, "Not a readable WARC file: it holds no records"
            )

        shown = display_path(path, settings)
        read: list[_Read] = []
        attempted_ocr = False
        for index, part in enumerate(walk.parts):
            body = part.body
            if index == walk.first_index and part.suffix in (".html", ".htm"):
                body = walk.rendered.get(walk.first_id, body)
            outcome = self._read_part(part, body, scratch, shown, settings)
            if isinstance(outcome, _Read):
                read.append(outcome)
                attempted_ocr = attempted_ocr or outcome.used_ocr
            else:
                walk.not_read.append(outcome)
        if walk.other:
            walk.not_read.append(
                _NotRead(
                    f"({_count(walk.other, 'other response')})",
                    "not a page or a document",
                )
            )
        if walk.overflow:
            walk.not_read.append(
                _NotRead(
                    f"({_count(walk.overflow, 'more part')})",
                    f"not opened, over the limit of {MAX_PARTS:,} parts per WARC",
                )
            )

        if not read:
            listing = _listing(walk.not_read) or "it holds no response"
            return ConversionResult.failure(
                self.name,
                f"Nothing in the WARC file could be read: {listing}",
                used_ocr=attempted_ocr,
            )
        if walk.not_read:
            emit(
                f" ⚠️  {shown}: {_count(len(walk.not_read), 'part')} of the page"
                f" not read - {_listing(walk.not_read)}"
            )
        scanned = sum(1 for part in read if part.used_ocr)
        return ConversionResult.success(
            _render(path.name, read, walk),
            self.name,
            used_ocr=scanned > 0,
            detail=f"OCR in {scanned:,} of {len(read):,} parts" if scanned else "",
        )

    def _collect(self, path: Path, walk: _Walk) -> None:
        """Walk the records in file order. Bodies are read only for what is read."""
        from warcio.archiveiterator import ArchiveIterator

        with path.open("rb") as handle:
            for record in ArchiveIterator(handle):
                walk.records += 1
                if record.rec_type == "resource":
                    self._resource(record, walk)
                elif record.rec_type == "response":
                    self._response(record, walk)

    def _resource(self, record, walk: _Walk) -> None:
        """The rendered page, when it names the first response and is HTML."""
        target = record.rec_headers.get_header("WARC-Concurrent-To") or ""
        kind = (record.rec_headers.get_header("Content-Type") or "").split(";")[0]
        if not walk.first_id or target.strip("<> ") != walk.first_id.strip("<> "):
            return
        if kind.strip().lower() not in _HTML_TYPES:
            return
        body = _read_body(record, walk)
        if body is not None:
            walk.rendered[walk.first_id] = body

    def _response(self, record, walk: _Walk) -> None:
        url = _display_url(record.rec_headers.get_header("WARC-Target-URI") or "")
        first = walk.first_index < 0 and not walk.first_id
        if first:
            walk.first_id = record.rec_headers.get_header("WARC-Record-ID") or "-"
        status = record.http_headers.get_statuscode() if record.http_headers else ""
        content_type = (
            (
                (record.http_headers.get_header("Content-Type") or "")
                if record.http_headers
                else ""
            )
            .split(";")[0]
            .strip()
            .lower()
        )
        suffix = _url_suffix(url)

        if status != "200":
            walk.not_read.append(_NotRead(url, f"HTTP status {status or 'unknown'}"))
            return
        if content_type.startswith("image/"):
            walk.images += 1
            return
        is_html = content_type in _HTML_TYPES
        if is_html:
            kind = _PAGE if first else _LINKED
            suffix = ".html"
        elif suffix in _NOT_FOLLOWED or self._registry.for_suffix(suffix or "") is None:
            if first:
                walk.not_read.append(
                    _NotRead(url, f"no extractor for {content_type or 'this content'}")
                )
            else:
                walk.other += 1
            return
        else:
            kind = _PAGE if first else _DOCUMENT
        if len(walk.parts) >= MAX_PARTS:
            walk.overflow += 1
            return
        body = _read_body(record, walk)
        if body is None:
            walk.not_read.append(_NotRead(url, _over_limit(walk)))
            return
        if first:
            walk.first_index = len(walk.parts)
        walk.parts.append(_Part(kind, url, suffix or "", body))

    def _read_part(
        self,
        part: _Part,
        body: bytes,
        scratch: Path,
        shown: str,
        settings: "PipelineSettings",
    ) -> "_Read | _NotRead":
        converter = self._registry.for_suffix(part.suffix)
        if converter is None:
            return _NotRead(part.url, f"no extractor for {part.suffix}")
        folder = Path(tempfile.mkdtemp(dir=scratch))
        name = EmailTools.sanitize_filename(
            PurePosixPath(unquote(urlsplit(part.url).path)).name
        )
        target = folder / (
            name if name.lower().endswith(part.suffix) else f"part{part.suffix}"
        )
        try:
            target.write_bytes(body)
            with shown_as(target, f"{shown}/{part.url}"):
                result = converter.to_markdown(target, settings)
        except Exception as e:
            return _NotRead(part.url, _tidy(f"could not be read: {e}", scratch))
        finally:
            target.unlink(missing_ok=True)
        if result.ok:
            return _Read(part.kind, part.url, result.text, result.used_ocr)
        reason = result.error_message or "Extraction produced no text"
        return _NotRead(part.url, _tidy(reason, scratch))


def _read_body(record, walk: _Walk) -> bytes | None:
    """The record's decoded body, or None when a limit is hit."""
    room = min(MAX_RECORD_BYTES, MAX_TOTAL_BYTES - walk.total_bytes)
    try:
        body = record.content_stream().read(room + 1)
    except Exception:
        return None
    if len(body) > room:
        return None
    walk.total_bytes += len(body)
    return body


def _over_limit(walk: _Walk) -> str:
    if walk.total_bytes >= MAX_TOTAL_BYTES - MAX_RECORD_BYTES:
        return f"over the limit of {_size(MAX_TOTAL_BYTES)} per WARC, or unreadable"
    return f"over the limit of {_size(MAX_RECORD_BYTES)} per part, or unreadable"


def _display_url(uri: str) -> str:
    """``uri`` without its user-info part, fit for one heading line."""
    try:
        parts = urlsplit(uri.strip())
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        netloc = host + (f":{parts.port}" if parts.port else "")
        shown = parts._replace(netloc=netloc).geturl()
    except ValueError:
        shown = uri.strip().split("@")[-1]
    return _shown(shown)


def _url_suffix(url: str) -> str:
    return PurePosixPath(unquote(urlsplit(url).path)).suffix.lower()


def _tidy(reason: str, scratch: Path) -> str:
    for raw in (str(scratch), os.path.realpath(scratch)):
        reason = reason.replace(raw, "<temp>")
    reason = " ".join(reason.split())
    if len(reason) > _REASON_CHARS:
        reason = reason[: _REASON_CHARS - 1] + "…"
    return reason


def _listing(entries: list[_NotRead]) -> str:
    shown = "; ".join(f"{entry.label}: {entry.reason}" for entry in entries[:_LISTED])
    if len(entries) > _LISTED:
        shown += f"; and {len(entries) - _LISTED:,} more"
    return shown


def _render(name: str, read: list[_Read], walk: _Walk) -> str:
    blocks = [f"# Web page archive: {_shown(name)}"]
    for kind in (_PAGE, _LINKED, _DOCUMENT):
        for part in read:
            if part.kind == kind:
                text = part.text.strip("\r\n")
                blocks.append(f"## {kind.capitalize()}: {part.url}\n\n{text}")
    blocks.append(f"{_count(walk.images, 'image')} kept in the WARC file and not read.")
    if walk.not_read:
        lines = "\n".join(f"- {entry.label}: {entry.reason}" for entry in walk.not_read)
        blocks.append(f"## Not read\n\n{lines}")
    return "\n\n".join(blocks) + "\n"
