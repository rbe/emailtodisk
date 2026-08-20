"""Image attachments: direct Tesseract OCR, no text layer to try first.

Multi-frame images (multi-page TIFFs from a scanner are the common case) are
OCR'd frame by frame and joined with the same ``<!-- Page N (OCR) -->``
markers the PDF extractor emits, so a scanned document reads the same way
downstream whether it arrived as a PDF or as a TIFF.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.extractors.base import Extractor, ExtractionResult, display_path
from email_to_disk.extractors.orientation import page_marker, read_page
from PIL import Image

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings


class ImageExtractor(Extractor):
    name = "image"
    suffixes = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp")

    def extract(self, path: Path, settings: "PipelineSettings") -> ExtractionResult:
        lang = settings.extraction.ocr_lang

        try:
            print(f" 🔍 Running OCR on image: {display_path(path)}...")
            pages, frame_count = self._ocr_frames(
                path, lang, settings.extraction.ocr_auto_rotate
            )
        except Exception as e:
            return ExtractionResult.failure(self.name, f"OCR Error: {e}", used_ocr=True)

        text = "\n\n".join(pages)
        if not text.strip():
            return ExtractionResult.failure(
                self.name,
                "OCR executed but no readable text was detected",
                used_ocr=True,
            )
        return ExtractionResult.success(
            text, self.name, used_ocr=True, page_count=frame_count
        )

    def _ocr_frames(
        self, path: Path, lang: str, auto_rotate: bool = True
    ) -> tuple[list[str], int]:
        pages: list[str] = []
        with Image.open(path) as img:
            frame_count = getattr(img, "n_frames", 1)
            for idx in range(frame_count):
                if frame_count > 1:
                    img.seek(idx)
                text, rotation = read_page(img, lang, auto_rotate=auto_rotate)
                if text.strip():
                    pages.append(f"{page_marker(idx + 1, rotation)}\n{text.strip()}")
        return pages, frame_count
