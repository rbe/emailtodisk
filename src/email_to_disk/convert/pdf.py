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

from email_to_disk.convert.orientation import page_marker, read_page
from email_to_disk.convert.base import Converter, ConversionResult, display_path, emit
from email_to_disk.convert.engine import markitdown_engine
from pdf2image import convert_from_path, pdfinfo_from_path

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings


# Review comments live in PDF *annotation objects*, not in the content stream,
# so neither the text layer nor OCR can ever see them - OCR rasterises the page,
# and a comment is not drawn on it. Measured on real correspondence: one
# three-page document carried 878 characters across 15 annotations, none of
# which reached the model. Comments routinely carry commitments and deadlines,
# which is exactly what this pipeline exists to extract.
COMMENTS_HEADING = "<!-- PDF comments (annotations, not page text) -->"


def _decode_pdf_text(value: object) -> str:
    """Decode one PDF text string, never raising.

    PDF text strings are either UTF-16 with a byte-order mark or
    PDFDocEncoding, and real files get this wrong: a truncated UTF-16 payload
    (an odd trailing byte) is common enough to have cost a whole document's
    comments in practice. ``errors="replace"`` keeps the readable part rather
    than discarding a comment because its last character is damaged - the same
    trade the body-text decoding already makes.
    """
    if isinstance(value, str):
        return value
    if not isinstance(value, (bytes, bytearray)):
        return "" if value is None else str(value)
    raw = bytes(value)
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="replace")
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16-le", errors="replace")
    # PDFDocEncoding agrees with latin-1 over the range that matters here.
    return raw.decode("latin-1", errors="replace")


# Text-markup annotations declare the marked region as QuadPoints. A sticky
# note (/Text) is a point; a Popup or FreeText is a rectangle the author drew
# — neither is a span of page text, so neither gets a quoted anchor.
_MARKUP_SUBTYPES = frozenset({"Highlight", "Underline", "StrikeOut", "Squiggly"})


def _pdf_name(value: object) -> str:
    name = getattr(value, "name", None)
    if isinstance(name, str):
        return name
    if isinstance(value, str):
        return value.lstrip("/")
    return str(value).lstrip("/") if value is not None else ""


def _floats(value: object) -> list[float]:
    if value is None:
        return []
    try:
        return [float(v) for v in value]
    except (TypeError, ValueError):
        return []


def _quad_boxes(annot, resolve1) -> list[tuple[float, float, float, float]]:
    """Axis-aligned boxes of each QuadPoints quadrilateral, in PDF user space."""
    nums = _floats(resolve1(annot.get("QuadPoints")))
    if len(nums) < 8 or len(nums) % 8 != 0:
        return []
    boxes: list[tuple[float, float, float, float]] = []
    for i in range(0, len(nums), 8):
        xs, ys = nums[i:i + 8:2], nums[i + 1:i + 8:2]
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    return boxes


def _word_pdf_box(word: dict, page_height: float) -> tuple[float, float, float, float]:
    """Word box in PDF user space (origin bottom-left).

    pdfplumber's ``top``/``bottom`` are measured from the top of the page.
    Treating them as PDF y puts a highlight at the top onto words at the
    bottom, which is a confidently wrong anchor — worse than none.
    """
    x0, x1 = float(word["x0"]), float(word["x1"])
    y_high = page_height - float(word["top"])
    y_low = page_height - float(word["bottom"])
    return x0, min(y_low, y_high), x1, max(y_low, y_high)


def _anchor_from_words(
    words: list[dict],
    boxes: list[tuple[float, float, float, float]],
    page_height: float,
) -> str:
    """Words whose centre falls inside a markup quad, in reading order."""
    hit: list[str] = []
    for word in words:
        x0, y0, x1, y1 = _word_pdf_box(word, page_height)
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if any(x0b <= cx <= x1b and y0b <= cy <= y1b for x0b, y0b, x1b, y1b in boxes):
            hit.append(str(word["text"]))
    return " ".join(hit)


def _page_words(page) -> list[dict]:
    """Per-word boxes, or empty when there is no text layer (a scan)."""
    try:
        return list(page.extract_words() or [])
    except Exception:
        return []


def _format_comment(who: str, index: int, body: str, anchor: str) -> str:
    labelled = f"[{who}page {index}] {body}"
    if not anchor:
        return labelled
    return f'> "{anchor}"\n{labelled}'


def _annotation_texts(pdf_path: Path) -> list[str]:
    """Text of every annotation carrying content, in page order.

    Uses pdfplumber, already present transitively via markitdown[pdf], but
    reads the *raw* annotation dictionaries rather than ``page.annots``.
    pdfplumber's property decodes every value as UTF-8 and then UTF-16 and
    raises when both fail, so one malformed string loses every annotation on
    that page - and the enclosing try lost the whole document's. Decoding here
    keeps a damaged comment readable and confines any remaining failure to the
    single annotation that caused it.

    A text-markup annotation also names the marked words, by intersecting its
    QuadPoints with the page's word boxes. A sticky note does not: it marks a
    point, and the nearest paragraph would be a guess presented as the author's
    intent. A scan has no word boxes, so the comment is recovered with its
    page and nothing more.

    Failure is never fatal at any level: a document whose annotations cannot be
    read is still worth extracting for its page text.
    """
    try:
        import pdfplumber
        from pdfminer.pdftypes import resolve1
    except ImportError:  # pragma: no cover - dependency is transitive but not declared
        return []

    texts: list[str] = []
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for index, page in enumerate(pdf.pages, 1):
                texts.extend(_page_annotations(page, index, resolve1, pdf_path))
    except Exception as e:
        emit(f"⚠️ Could not read annotations from {pdf_path.name}: {e}")
        return []
    return texts


def _page_annotations(page, index: int, resolve1, pdf_path: Path) -> list[str]:
    """Annotations on one page. A bad page costs its own annotations, no more."""
    found: list[str] = []
    try:
        raw = resolve1(page.page_obj.annots) or []
    except Exception as e:
        emit(f"⚠️ Could not read annotations on page {index} of {pdf_path.name}: {e}")
        return found

    words = _page_words(page)
    height = float(page.height)

    for entry in raw:
        try:
            annot = resolve1(entry)
            if not hasattr(annot, "get"):
                continue
            body = _decode_pdf_text(resolve1(annot.get("Contents"))).strip()
            if not body:
                continue
            author = _decode_pdf_text(resolve1(annot.get("T"))).strip()
            who = f"{author}, " if author else ""
            anchor = ""
            if _pdf_name(resolve1(annot.get("Subtype"))) in _MARKUP_SUBTYPES:
                boxes = _quad_boxes(annot, resolve1)
                if boxes:
                    anchor = _anchor_from_words(words, boxes, height)
            found.append(_format_comment(who, index, body, anchor))
        except Exception as e:
            emit(f"⚠️ Skipping one annotation on page {index} of {pdf_path.name}: {e}")
    return found


def _with_comments(text: str, pdf_path: Path) -> str:
    """Append annotation text under a heading, so its provenance stays legible."""
    comments = _annotation_texts(pdf_path)
    if not comments:
        return text
    emit(f"    + {len(comments)} PDF comment(s) recovered from {pdf_path.name}")
    return f"{text.rstrip()}\n\n{COMMENTS_HEADING}\n" + "\n".join(comments)


def _page_count(pdf_path: Path) -> int:
    """Pages in the document, without rasterising any of them."""
    return int(pdfinfo_from_path(str(pdf_path))["Pages"])


def _ocr_pdf_pages(
    pdf_path: Path, lang: str = "deu+eng", auto_rotate: bool = True
) -> tuple[list[str], int]:
    """OCR every page, returning the non-empty page texts and the total page count.

    One page is rasterised at a time. The previous form asked
    ``convert_from_path`` for the whole document, which holds every page as a
    decoded bitmap simultaneously - tens of MB per page at the default DPI, so
    a long scan could exhaust memory on its own, and running several documents
    concurrently multiplied that by the worker count. Peak usage is now one
    page regardless of document length or how many workers are running.
    """
    try:
        total = _page_count(pdf_path)
    except Exception:
        # No page count means no bounded loop; fall back to the whole-document
        # form rather than losing the OCR entirely.
        images = convert_from_path(str(pdf_path))
        pages = []
        for idx, img in enumerate(images, 1):
            text, rotation = read_page(img, lang, auto_rotate=auto_rotate)
            if text.strip():
                pages.append(f"{page_marker(idx, rotation)}\n{text.strip()}")
        return pages, len(images)

    extracted_pages: list[str] = []
    for idx in range(1, total + 1):
        images = convert_from_path(str(pdf_path), first_page=idx, last_page=idx)
        if not images:
            continue
        text, rotation = read_page(images[0], lang, auto_rotate=auto_rotate)
        images[0].close()
        if text.strip():
            extracted_pages.append(f"{page_marker(idx, rotation)}\n{text.strip()}")

    return extracted_pages, total


def ocr_pdf_to_text(pdf_path: Path, lang: str = "deu+eng", auto_rotate: bool = True) -> str:
    """Fallback OCR engine: converts PDF pages to images and extracts text via Tesseract."""
    pages, _ = _ocr_pdf_pages(pdf_path, lang=lang, auto_rotate=auto_rotate)
    return "\n\n".join(pages)


class PdfConverter(Converter):
    name = "pdf"
    suffixes = (".pdf",)

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        ocr_lang = settings.extraction.ocr_lang

        # Attempt 1: Fast direct text extraction via MarkItDown
        try:
            result = markitdown_engine().convert(str(path))
            if result and result.text_content.strip():
                return ConversionResult.success(
                    _with_comments(result.text_content, path), self.name
                )
        except Exception as e:
            emit(
                f"⚠️ Direct extraction failed for {path.name} ({e}). Triggering"
                " OCR fallback..."
            )

        # Attempt 2: OCR Fallback for scanned/image PDFs
        try:
            emit(f" 🔍 Running OCR on scanned PDF: {display_path(path)}...")
            pages, page_count = _ocr_pdf_pages(
                path, lang=ocr_lang, auto_rotate=settings.extraction.ocr_auto_rotate
            )
            ocr_text = "\n\n".join(pages)

            if ocr_text.strip():
                return ConversionResult.success(
                    _with_comments(ocr_text, path), self.name,
                    used_ocr=True, page_count=page_count,
                )
            return ConversionResult.failure(
                self.name,
                "OCR executed but no readable text was detected",
                used_ocr=True,
            )
        except Exception as ocr_err:
            return ConversionResult.failure(self.name, f"OCR Error: {ocr_err}", used_ocr=True)
