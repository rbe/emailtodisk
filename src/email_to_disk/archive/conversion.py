"""Conversion records, the in-memory history, and symlink helpers for discovery.

Nothing here is serialised. ``conversion_history.json`` was retired in favour of
the per-folder ``.sidecars.json`` (bug 52,
old decision 4); the two filenames below are kept because an archive converted by
an older version still has the file sitting in it, and ``PIPELINE_OUTPUT_NAMES``
is what stops a leftover from being offered to an extractor as an attachment.
"""

from dataclasses import dataclass, field
from pathlib import Path

from .provenance import STATUS_NOTHING_FOUND


#: Read by ``is_pipeline_output`` only. Never written, never read as a record.
HISTORY_FILENAME = "conversion_history.json"
LEGACY_HISTORY_FILENAME = "pdf_conversion_history.json"


@dataclass
class ConversionRecord:
    """One attachment's conversion outcome.

    ``extractor`` names the extractor that ran (see
    ``email_to_disk.convert.registry``) and ``used_ocr`` says whether the
    text came from OCR rather than a real text layer - later stages care,
    because OCR output is much less trustworthy.

    ``source_path`` and ``sidecar_path`` are names **inside the archive**, not
    locations on this machine: see ``ArchiveStorage.relative_to_root``, and
    ``resolve_full_path`` for the way back to a path a human can open.

    The field order matches the old PDF-only record so positional
    construction still works; ``pdf_path``/``md_path`` remain readable as
    properties for that shape.
    """

    source_path: str
    sidecar_path: str
    status: str  # 'converted', 'skipped', 'failed', 'nothing_found'
    timestamp: str
    error_message: str | None = None
    extractor: str | None = None
    used_ocr: bool = False
    page_count: int | None = None
    #: The text is a transcript of audio, or a ZIP holding one: a machine's
    #: hearing, as ``used_ocr`` is a machine's reading.
    transcribed: bool = False
    #: How many recordings this run heard for it: 1 for an audio file, the
    #: number of transcribed members for a ZIP, 0 for a record read back.
    heard_files: int = 0

    @property
    def pdf_path(self) -> str:
        """Deprecated alias for ``source_path``."""
        return self.source_path

    @property
    def md_path(self) -> str:
        """Deprecated alias for ``sidecar_path``."""
        return self.sidecar_path


@dataclass
class ConversionHistory:
    """The summary of one ``convert`` run, or of one reading of the archive.

    An in-memory object with two producers and one consumer:
    ``run_extraction`` builds it as it goes and ``ArchiveStorage.load_history``
    reconstructs it from the tree, and ``print_stats_summary`` prints whichever
    it is given. It is not a file - there is no ``schema_version`` here because
    there is nothing to version.
    """

    last_run: str | None = None
    total_found: int = 0
    converted: int = 0
    skipped: int = 0
    failed: int = 0
    #: Attachments read whose recorded failure says they hold no text or no
    #: speech (``provenance.found_nothing``). Part of ``total_found``, not of
    #: ``failed``.
    nothing_found: int = 0
    records: list[ConversionRecord] = field(default_factory=list)
    #: Attachments no extractor reads, named inside the archive (review RC8).
    #: Not in ``total_found``, which counts what conversion was offered.
    unreadable: list[str] = field(default_factory=list)
    #: Attachments that are no document - an S/MIME signature, an icon - named
    #: the same way. Counted apart from ``unreadable``: nothing is missing for them.
    not_documents: list[str] = field(default_factory=list)

    def unreadable_by_suffix(self) -> dict[str, int]:
        """``{".xls": 3, ".heic": 2, "(no suffix)": 1}`` for the summary line."""
        return _by_suffix(self.unreadable)

    def not_documents_by_suffix(self) -> dict[str, int]:
        """``{".p7s": 10, ".ico": 6}`` for the summary line."""
        return _by_suffix(self.not_documents)

    def nothing_found_by_suffix(self) -> dict[str, int]:
        """``{".jpg": 600, ".ogg": 13}`` for the "No Text Found" line."""
        return _by_suffix(
            [r.source_path for r in self.records if r.status == STATUS_NOTHING_FOUND]
        )

    def counts_by_extractor(self) -> dict[str, dict[str, int]]:
        """Per-extractor tallies: ``{name: {converted, skipped, failed, nothing_found, ocr, transcribed}}``."""
        totals: dict[str, dict[str, int]] = {}
        for rec in self.records:
            name = rec.extractor or "unknown"
            bucket = totals.setdefault(
                name,
                {
                    "converted": 0,
                    "skipped": 0,
                    "failed": 0,
                    STATUS_NOTHING_FOUND: 0,
                    "ocr": 0,
                    "transcribed": 0,
                },
            )
            if rec.status in ("converted", "skipped", "failed", STATUS_NOTHING_FOUND):
                bucket[rec.status] += 1
            if rec.used_ocr:
                bucket["ocr"] += 1
            if rec.transcribed:
                bucket["transcribed"] += 1
        return totals


def _by_suffix(names: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in names:
        suffix = Path(name).suffix.lower() or "(no suffix)"
        counts[suffix] = counts.get(suffix, 0) + 1
    return counts


def is_broken_symlink(path: Path) -> bool:
    """A symlink whose target does not exist."""
    return path.is_symlink() and not path.exists()


def _is_convertible_entry(path: Path) -> bool:
    """A regular file, or a dangling symlink that is shaped like one.

    ``Path.is_file()`` follows a symlink and answers False for a broken one, so
    a bare ``is_file()`` filter drops it before any extractor sees it: not
    converted, not counted in ``total_found``, and - unlike every other failure
    in this pipeline, which produces a failed ``ConversionRecord`` - not
    reported either. It is the one way an attachment can go missing in silence.
    Admitting it here lets it travel the normal path and be recorded as the
    failure it is.
    """
    return path.is_file() or is_broken_symlink(path)


def _stable_path(path: Path) -> Path:
    """``resolve()`` for a real file; the link's own path for a broken symlink.

    Resolving a dangling link would report the *target* it points at, which is
    a name that exists nowhere - the useful thing to name in an error is the
    entry actually sitting in the mailbox.
    """
    return path.absolute() if is_broken_symlink(path) else path.resolve()
