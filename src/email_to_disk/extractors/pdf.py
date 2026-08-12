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


# Review comments live in PDF *annotation objects*, not in the content stream,
# so neither the text layer nor OCR can ever see them - OCR rasterises the page,
# and a comment is not drawn on it. Measured on real correspondence: one
# three-page document carried 878 characters across 15 annotations, none of
# which reached the model. Comments routinely carry commitments and deadlines,
# which is exactly what this pipeline exists to extract.
COMMENTS_HEADING = "<!-- PDF comments (annotations, not page text) -->"


def _annotation_texts(pdf_path: Path) -> list[str]:
    """Text of every annotation carrying content, in page order.

    Uses pdfplumber, already present transitively via markitdown[pdf]. Failure
    is never fatal: a document whose annotations cannot be read is still worth
    extracting for its page text.
    """
    try:
        import pdfplumber
    except ImportError:  # pragma: no cover - dependency is transitive but not declared
        return []

    texts: list[str] = []
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for index, page in enumerate(pdf.pages, 1):
                for annot in page.annots or []:
                    body = (annot.get("contents") or "").strip()
                    if not body:
                        continue
                    author = (annot.get("title") or "").strip()
                    who = f"{author}, " if author else ""
                    texts.append(f"[{who}page {index}] {body}")
    except Exception as e:
        print(f"⚠️ Could not read annotations from {pdf_path.name}: {e}")
        return []
    return texts


def _with_comments(text: str, pdf_path: Path) -> str:
    """Append annotation text under a heading, so its provenance stays legible."""
    comments = _annotation_texts(pdf_path)
    if not comments:
        return text
    print(f"    + {len(comments)} PDF comment(s) recovered from {pdf_path.name}")
    return f"{text.rstrip()}\n\n{COMMENTS_HEADING}\n" + "\n".join(comments)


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
                return ExtractionResult.success(
                    _with_comments(result.text_content, path), self.name
                )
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
                    _with_comments(ocr_text, path), self.name,
                    used_ocr=True, page_count=page_count,
                )
            return ExtractionResult.failure(
                self.name,
                "OCR executed but no readable text was detected",
                used_ocr=True,
            )
        except Exception as ocr_err:
            return ExtractionResult.failure(self.name, f"OCR Error: {ocr_err}", used_ocr=True)
