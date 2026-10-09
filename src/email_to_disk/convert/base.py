"""The converter contract: one attachment file in, Markdown plus provenance out.

Every concrete converter lives in a sibling module (``pdf``, ``office``,
``plain``, ``image``, ``opendocument``, ``doc``, ``ics``, ``zipped``) and is
registered in ``registry.py``.

Fail-soft rule
--------------
``Converter.to_markdown`` must never raise. A corrupt, truncated, empty, or
otherwise unreadable file has to come back as a failure ``ConversionResult``
with a human-readable ``error_message`` so the batch keeps going. The driver
wraps every call in a ``try``/``except`` as a second line of defence, but an
extractor that relies on that is buggy.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
import sys
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

# Extraction-level outcomes. These are deliberately distinct from the
# history record statuses ("converted"/"skipped"/"failed") that the driver
# writes: the driver decides "converted" only after the sidecar is on disk.
STATUS_EXTRACTED = "extracted"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"

_OUTPUT_LOCK = threading.Lock()


def display_path(path) -> str:
    """A file named with the folder holding it: ``<unit>/<file>``.

    OCR on a scanned page is the slowest thing this pipeline does, and the
    progress line named the file alone - which does not say *which message* the
    scan belongs to when three attachments across the archive are called
    `Scan.pdf`. The parent folder is the unit, and it identifies the message
    without needing the archive root here or putting an absolute path (and the
    user's home directory) into output that gets pasted into a terminal log.
    """
    from pathlib import Path as _Path

    path = _Path(path)
    parent = path.parent.name
    return f"{parent}/{path.name}" if parent else path.name


def emit(message: str) -> None:
    """Print one whole line, atomically.

    ``print`` writes the text and the newline as two separate calls, so with
    several conversion workers running two messages interleave *within* a line
    and the progress output becomes unreadable - observed as
    ``Converted: a.txt -> a.txt.md Converted: b.txt -> b.txt.md`` on one line
    with the newlines following. One write under a lock keeps each line whole
    and costs nothing at one worker.
    """
    with _OUTPUT_LOCK:
        sys.stdout.write(message + "\n")


@dataclass(frozen=True)
class ConversionResult:
    """Markdown text plus enough provenance for later stages to judge it.

    ``used_ocr`` matters downstream: OCR output is far less trustworthy than a
    real text layer, so the analysis stage may want to weight it differently or
    surface it to the user. ``page_count`` is only set when the extractor
    genuinely knows it (OCR counts rendered pages; MarkItDown does not report
    one, so it stays ``None``).

    ``detail`` is what the progress line shows in place of a bare "OCR" or
    "Direct" when the converter knows more: a ZIP says how many of its files
    needed OCR. It is never written to a sidecar.
    """

    text: str = ""
    extractor: str = ""
    status: str = STATUS_EXTRACTED
    used_ocr: bool = False
    page_count: int | None = None
    error_message: str | None = None
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == STATUS_EXTRACTED and bool(self.text.strip())

    @classmethod
    def success(
        cls,
        text: str,
        extractor: str,
        *,
        used_ocr: bool = False,
        page_count: int | None = None,
        detail: str = "",
    ) -> "ConversionResult":
        return cls(
            text=text,
            extractor=extractor,
            status=STATUS_EXTRACTED,
            used_ocr=used_ocr,
            page_count=page_count,
            detail=detail,
        )

    @classmethod
    def failure(cls, extractor: str, message: str, *, used_ocr: bool = False) -> "ConversionResult":
        return cls(
            text="",
            extractor=extractor,
            status=STATUS_FAILED,
            used_ocr=used_ocr,
            error_message=message,
        )

    @classmethod
    def skipped(cls, extractor: str, message: str) -> "ConversionResult":
        return cls(text="", extractor=extractor, status=STATUS_SKIPPED, error_message=message)


class Converter(ABC):
    """Converts one attachment file to Markdown.

    Subclasses set ``name`` (unique, used as the registry key and written into
    the conversion history) and ``suffixes`` (lowercase, dot-prefixed).
    """

    name: str = ""
    suffixes: tuple[str, ...] = ()

    def handles(self, path: Path) -> bool:
        """True when this extractor claims ``path``, by file suffix."""
        return path.suffix.lower() in self.suffixes

    @abstractmethod
    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        """Read ``path`` and return Markdown. Must not raise - see module docstring."""

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<{type(self).__name__} name={self.name!r} suffixes={self.suffixes!r}>"


def read_text_file(path: Path) -> str:
    """Decode a text file without ever raising on encoding.

    UTF-8 first (the overwhelming majority of attachments), then latin-1,
    which cannot fail and at least keeps the ASCII backbone readable.
    """
    data = path.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1", errors="replace")
