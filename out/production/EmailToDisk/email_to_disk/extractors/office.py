"""Office document extraction (.docx / .xlsx / .pptx) via MarkItDown.

MarkItDown needs its per-format extras to be installed; they are pinned in
``pyproject.toml`` as ``markitdown[docx,pdf,pptx,xlsx]``. A missing extra
surfaces as a normal conversion failure with MarkItDown's own (very explicit)
message rather than an import-time crash.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
import zipfile

from email_to_disk.extractors.base import Extractor, ExtractionResult
from email_to_disk.extractors.engine import markitdown_engine

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings


# The one part each OOXML format is guaranteed to contain, beyond the
# generic [Content_Types].xml every part-based zip needs. Any well-formed
# non-Office zip (a plain archive, a renamed .zip) passes `is_zipfile` but
# will not have this part, so it is the cheapest reliable signal that the
# container is genuinely what its extension claims rather than just "a zip".
_MAIN_PART_BY_SUFFIX = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
    ".pptx": "ppt/presentation.xml",
}


def _looks_like_ooxml(path: Path) -> bool:
    """True only for a zip that actually has the OOXML parts, not just any zip.

    ``zipfile.is_zipfile()`` alone accepts any well-formed archive - a plain
    zip full of unrelated files, renamed to ``.docx``, passes it. MarkItDown's
    converter chain is lenient about that: a container which fails as Office
    falls through to its plain-text/zip-listing converter, which happily
    "succeeds" and hands back a listing of the archive's raw contents. That
    would be recorded as a normal conversion with no error, so the container's
    actual parts are checked before handing it to MarkItDown at all.
    """
    if not zipfile.is_zipfile(path):
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        return False
    if "[Content_Types].xml" not in names:
        return False
    expected_part = _MAIN_PART_BY_SUFFIX.get(path.suffix.lower())
    return expected_part is None or expected_part in names


class OfficeExtractor(Extractor):
    name = "office"
    suffixes = (".docx", ".xlsx", ".pptx")

    def extract(self, path: Path, settings: "PipelineSettings") -> ExtractionResult:
        if not _looks_like_ooxml(path):
            return ExtractionResult.failure(
                self.name,
                "Not a readable Office document (invalid, truncated, or not a "
                "genuine OOXML container for this file type)",
            )

        try:
            result = markitdown_engine().convert(str(path))
        except Exception as e:
            return ExtractionResult.failure(self.name, f"Office extraction failed: {e}")

        if not result or not result.text_content.strip():
            return ExtractionResult.failure(
                self.name, "Document contained no extractable text"
            )
        return ExtractionResult.success(result.text_content, self.name)
