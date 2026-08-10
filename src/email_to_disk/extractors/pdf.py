"""PDF extraction: MarkItDown text layer first, Tesseract OCR as fallback.

This two-attempt behaviour is the load-bearing part of the whole stage and is
preserved exactly as it was in the original ``pdf_converter``:

1. Ask MarkItDown for the embedded text layer. If it yields anything
   non-blank, that is the answer - it is fast and far more accurate than OCR.
2. Otherwise (empty text layer, or MarkItDown raised), rasterise the pages and
   run Tesseract over each one. Pages that produce no text are dropped; the
   surviving ones are joined with ``<!-- Page N (OCR) -->`` markers, where
   ``N`` is the 1-based *source* page number.

Note the asymmetry, which is intentional and unchanged: a MarkItDown
*exception* prints a warning before falling through to OCR, whereas a
successful-but-empty extraction falls through silently, because an empty text
layer is the normal, expected shape of a scanned document.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.extractors.base import Extractor, ExtractionResult
from email_to_disk.extractors.engine import markitdown_engine
from pdf2image import convert_from_path
import pytesseract

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings


def _ocr_pdf_pages(pdf_path: Path, lang: str = "deu+eng") -> tuple[list[str], int]:
    """OCR every page, returning the non-empty page texts and the total page count."""
    images = convert_from_path(str(pdf_path))
    extracted_pages: list[str] = []

    for idx, img in enumerate(images, 1):
        text = pytesseract.image_to_string(img, lang=lang)
        if text.strip():
            extracted_pages.append(f"<!-- Page {idx} (OCR) -->\n{text.strip()}")

    return extracted_pages, len(images)


def ocr_pdf_to_text(pdf_path: Path, lang: str = "deu+eng") -> str:
    """Fallback OCR engine: converts PDF pages to images and extracts text via Tesseract."""
    pages, _ = _ocr_pdf_pages(pdf_path, lang=lang)
    return "\n\n".join(pages)


class PdfExtractor(Extractor):
    name = "pdf"
    suffixes = (".pdf",)

    def extract(self, path: Path, settings: "PipelineSettings") -> ExtractionResult:
        ocr_lang = settings.extraction.ocr_lang

        # Attempt 1: Fast direct text extraction via MarkItDown
        try:
            result = markitdown_engine().convert(str(path))
            if result and result.text_content.strip():
                return ExtractionResult.success(result.text_content, self.name)
        except Exception as e:
            print(
                f"⚠️ Direct extraction failed for {path.name} ({e}). Triggering"
                " OCR fallback..."
            )

        # Attempt 2: OCR Fallback for scanned/image PDFs
        try:
            print(f" 🔍 Running OCR on scanned PDF: {path.name}...")
            pages, page_count = _ocr_pdf_pages(path, lang=ocr_lang)
            ocr_text = "\n\n".join(pages)

            if ocr_text.strip():
                return ExtractionResult.success(
                    ocr_text, self.name, used_ocr=True, page_count=page_count
                )
            return ExtractionResult.failure(
                self.name,
                "OCR executed but no readable text was detected",
                used_ocr=True,
            )
        except Exception as ocr_err:
            return ExtractionResult.failure(self.name, f"OCR Error: {ocr_err}", used_ocr=True)
