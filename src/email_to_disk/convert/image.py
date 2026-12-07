"""Image attachments: direct Tesseract OCR, no text layer to try first.

Multi-frame images (multi-page TIFFs from a scanner are the common case) are
OCR'd frame by frame and joined with the same ``<!-- Page N (OCR) -->``
markers the PDF extractor emits, so a scanned document reads the same way
downstream whether it arrived as a PDF or as a TIFF.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.archive.provenance import NO_TEXT_DETECTED
from email_to_disk.convert.base import Converter, ConversionResult, announce_ocr
from email_to_disk.convert.orientation import page_marker, read_page
from PIL import Image

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings


class ImageConverter(Converter):
    name = "image"
    suffixes = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp")

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        lang = settings.extraction.ocr_lang

        try:
            announce_ocr(path, settings, "image")
            pages, frame_count = self._ocr_frames(
                path, lang, settings.extraction.ocr_auto_rotate
            )
        except Exception as e:
            return ConversionResult.failure(self.name, f"OCR Error: {e}", used_ocr=True)

        text = "\n\n".join(pages)
        if not text.strip():
            return ConversionResult.failure(
                self.name,
                NO_TEXT_DETECTED,
                used_ocr=True,
            )
        return ConversionResult.success(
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
