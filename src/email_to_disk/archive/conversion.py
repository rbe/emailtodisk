"""Conversion records, history, and symlink helpers for attachment discovery."""

from dataclasses import dataclass, field
from pathlib import Path


CONVERSION_HISTORY_SCHEMA_VERSION = 1

HISTORY_FILENAME = "conversion_history.json"
LEGACY_HISTORY_FILENAME = "pdf_conversion_history.json"


@dataclass
class ConversionRecord:
    """One attachment's conversion outcome.

    ``extractor`` names the extractor that ran (see
    ``email_to_disk.convert.registry``) and ``used_ocr`` says whether the
    text came from OCR rather than a real text layer - later stages care,
    because OCR output is much less trustworthy.

    The field order matches the old PDF-only record so positional
    construction still works; ``pdf_path``/``md_path`` remain readable as
    properties for that shape.
    """

    source_path: str
    sidecar_path: str
    status: str  # 'converted', 'skipped', 'failed'
    timestamp: str
    error_message: str | None = None
    extractor: str | None = None
    used_ocr: bool = False
    page_count: int | None = None

    @property
    def pdf_path(self) -> str:
        """Deprecated alias for ``source_path``."""
        return self.source_path

    @property
    def md_path(self) -> str:
        """Deprecated alias for ``sidecar_path``."""
        return self.sidecar_path

    @classmethod
    def from_dict(cls, data: dict) -> "ConversionRecord":
        """Build a record from either the current or the legacy JSON shape."""
        return cls(
            source_path=str(data.get("source_path") or data.get("pdf_path") or ""),
            sidecar_path=str(data.get("sidecar_path") or data.get("md_path") or ""),
            status=str(data.get("status", "failed")),
            timestamp=str(data.get("timestamp", "")),
            error_message=data.get("error_message"),
            extractor=data.get("extractor"),
            used_ocr=bool(data.get("used_ocr", False)),
            page_count=data.get("page_count"),
        )


@dataclass
class ConversionHistory:
    schema_version: int = CONVERSION_HISTORY_SCHEMA_VERSION
    last_run: str | None = None
    total_found: int = 0
    converted: int = 0
    skipped: int = 0
    failed: int = 0
    records: list[ConversionRecord] = field(default_factory=list)

    def counts_by_extractor(self) -> dict[str, dict[str, int]]:
        """Per-extractor tallies: ``{name: {converted, skipped, failed, ocr}}``."""
        totals: dict[str, dict[str, int]] = {}
        for rec in self.records:
            name = rec.extractor or "unknown"
            bucket = totals.setdefault(
                name, {"converted": 0, "skipped": 0, "failed": 0, "ocr": 0}
            )
            if rec.status in bucket:
                bucket[rec.status] += 1
            if rec.used_ocr:
                bucket["ocr"] += 1
        return totals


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
