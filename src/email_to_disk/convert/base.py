"""The converter contract: one attachment file in, Markdown plus provenance out.

Every concrete converter lives in a sibling module (``pdf``, ``office``,
``plain``, ``image``, ``opendocument``, ``doc``, ``ics``, ``zipped``, ``audio``) and is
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
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sys
import threading
from typing import TYPE_CHECKING

from email_to_disk.archive.display import shown_path
from email_to_disk.archive.provenance import TranscriptRecord
from email_to_disk.archive.text_decoding import DecodedText, decode_text  # noqa: F401 - re-exported

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

# Extraction-level outcomes. These are deliberately distinct from the
# history record statuses ("converted"/"skipped"/"failed") that the driver
# writes: the driver decides "converted" only after the sidecar is on disk.
STATUS_EXTRACTED = "extracted"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"

_OUTPUT_LOCK = threading.Lock()

# Per worker thread, so no lock: a worker converts one attachment at a time,
# and a ZIP converts its members inside its own call, on the same thread.
_this_thread = threading.local()


def display_path(path: str | Path, settings: "PipelineSettings") -> str:
    """``path`` as every line ``convert`` prints names it: relative to the archive.

    ``shown_path`` against ``settings.output_dir``, with one exception: a ZIP
    member is read from a temporary copy, which ``shown_path`` cannot place in
    the archive, so the ZIP names that copy with ``shown_as`` for as long as it
    is being read.
    """
    shown = getattr(_this_thread, "shown_as", {}).get(Path(path))
    return shown if shown is not None else shown_path(path, settings.output_dir)


@contextmanager
def shown_as(path: Path, name: str) -> Iterator[None]:
    """Within the block, ``display_path`` on this thread names ``path`` as ``name``."""
    names = getattr(_this_thread, "shown_as", None)
    if names is None:
        names = _this_thread.shown_as = {}
    names[Path(path)] = name
    try:
        yield
    finally:
        names.pop(Path(path), None)


def announce_ocr(path: Path, settings: "PipelineSettings", what: str) -> None:
    """Print ``🔍 Running OCR on {what}: <path>...`` before an OCR starts, and note it.

    OCR is the slow step, so it is announced before it begins, and the file's
    result is then printed as a continuation under the header rather than as a
    second line naming the same long path (``sidecar.convert_file``). That
    needs to know a header was printed *for this file*, which ``used_ocr``
    cannot say: a ZIP sets it when one member was scanned under the member's
    own header, and a PDF whose text-less pages OCR then reads nothing has
    printed one with ``used_ocr`` False.
    """
    emit(f"🔍 Running OCR on {what}: {display_path(path, settings)}...")
    announced = getattr(_this_thread, "announced", None)
    if announced is not None:
        announced.add(Path(path))


@contextmanager
def recording_ocr_headers() -> Iterator[set[Path]]:
    """Collect the paths ``announce_ocr`` prints a header for within the block.

    Outside such a block nothing is kept, so a converter called on its own
    (a test, a ZIP's member) leaves nothing behind on the thread.
    """
    outer = getattr(_this_thread, "announced", None)
    announced: set[Path] = set()
    _this_thread.announced = announced
    try:
        yield announced
    finally:
        _this_thread.announced = outer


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
    needed OCR, and a text file read as anything but plain UTF-8 says which
    encoding was used and why. It is never written to a sidecar.
    """

    text: str = ""
    extractor: str = ""
    status: str = STATUS_EXTRACTED
    used_ocr: bool = False
    page_count: int | None = None
    error_message: str | None = None
    detail: str = ""
    #: Which engine and model heard an audio file. Set for a transcript only,
    #: and copied by the driver into the folder's manifest row.
    transcript: TranscriptRecord | None = None
    #: The same for each audio member a ZIP transcribed.
    transcribed_members: tuple[TranscriptRecord, ...] = ()
    #: What the console shows for a failure in place of ``error_message``,
    #: when a run says a reason in full once and refers back to it afterwards.
    #: Never stored: ``error_message`` is, and it must not vary between runs.
    console_message: str = ""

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
    def failure(
        cls, extractor: str, message: str, *, used_ocr: bool = False
    ) -> "ConversionResult":
        return cls(
            text="",
            extractor=extractor,
            status=STATUS_FAILED,
            used_ocr=used_ocr,
            error_message=message,
        )

    @classmethod
    def skipped(cls, extractor: str, message: str) -> "ConversionResult":
        return cls(
            text="", extractor=extractor, status=STATUS_SKIPPED, error_message=message
        )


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
    """Decode a text file without ever raising on encoding - see ``decode_text``.

    ``decode_text`` and ``DecodedText`` are ``archive.text_decoding``'s,
    imported here so a converter finds them beside the rest of its contract;
    that module is the one decoder, shared with the chat importer.
    """
    return decode_text(path.read_bytes()).text
