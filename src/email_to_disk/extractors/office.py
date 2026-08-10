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


class OfficeExtractor(Extractor):
    name = "office"
    suffixes = (".docx", ".xlsx", ".pptx")

    def extract(self, path: Path, settings: "PipelineSettings") -> ExtractionResult:
        # Every OOXML file is a zip. MarkItDown's converter chain is lenient: a
        # truncated or non-OOXML .docx falls through to its plain-text
        # converter, which happily "succeeds" and hands back the raw bytes.
        # That would put binary garbage in a sidecar and record it as a
        # conversion, so the container is validated before conversion.
        if not zipfile.is_zipfile(path):
            return ExtractionResult.failure(
                self.name,
                "Not a readable Office document (invalid or truncated container)",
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
