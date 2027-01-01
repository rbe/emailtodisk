"""PDF extraction: MarkItDown text layer first, Tesseract OCR as fallback.

This two-attempt behaviour is the load-bearing part of the whole stage:

1. Ask MarkItDown for the embedded text layer. If it yields anything
   non-blank, that is the answer *for every page that has one* - it is fast
   and far more accurate than OCR. The pages that have none are then OCR'd one
   by one and appended after the text layer; see "Mixed documents" below.
2. Otherwise (empty text layer, or MarkItDown raised), rasterise the pages and
   run Tesseract over each one. Pages that produce no text are dropped; the
   surviving ones are joined with ``<!-- Page N (OCR) -->`` markers, where
   ``N`` is the 1-based *source* page number.

Note the asymmetry, which is intentional and unchanged: a MarkItDown
*exception* prints a warning before falling through to OCR, whereas a
successful-but-empty extraction falls through silently, because an empty text
layer is the normal, expected shape of a scanned document.

Mixed documents
---------------
A born-digital letter with a scanned enclosure or a faxed page bound in has a
text layer on some pages and only an image on others. MarkItDown returns the
text pages and says nothing about the rest, so step 1 used to end there: those
pages never reached the model, ``used_ocr`` was False, and nothing recorded
that anything was missing (audit RC7). So after a non-empty text layer, each
page is checked for characters - cheaply, without extracting its text - and
a page with none but *something drawn on it* is OCR'd on its own, under the
same ``<!-- Page N (OCR) -->`` marker step 2 writes. A page with nothing drawn
is blank, has nothing for OCR to find, and is left alone.

When OCR cannot read such a page (no Tesseract, no Poppler, a damaged image),
the text layer is still the answer, as it always was, but the page is not
allowed to vanish: ``<!-- Page N not read: ... -->`` stands where its text
would have been, and the console says why. That marker is deliberately *not*
of the OCR form, because ``provenance.OCR_MARKER`` counts those as evidence
that the sidecar's text came from OCR, and none of it did. A document whose
every page has a text layer comes out byte for byte as it did before, with
``page_count`` still unset.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.archive.provenance import NO_TEXT_DETECTED
from email_to_disk.convert.orientation import page_marker, read_page
from email_to_disk.convert.base import (
    Converter,
    ConversionResult,
    announce_ocr,
    display_path,
    emit,
)
from email_to_disk.convert.engine import markitdown_engine
from email_to_disk.convert.limits import (
    Interrupted,
    MAX_TIMED_OUT_PAGES,
    POPPLER_DOCUMENT_SECONDS,
    POPPLER_PAGE_SECONDS,
    ToolTimeout,
    refuse_when_interrupted,
)
from email_to_disk.convert.underline import remove_underlines, without_underline
from pdf2image import convert_from_path, pdfinfo_from_path
from pdf2image.exceptions import PDFPopplerTimeoutError, PopplerNotInstalledError
from pytesseract import TesseractNotFoundError

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings


# Review comments live in PDF *annotation objects*, not in the content stream,
# so neither the text layer nor OCR can ever see them - OCR rasterises the page,
# and a comment is not drawn on it. Measured on real correspondence: one
# three-page document carried 878 characters across 15 annotations, none of
# which reached the model. Comments routinely carry commitments and deadlines,
# which is exactly what this pipeline exists to extract.
COMMENTS_HEADING = "<!-- PDF comments (annotations, not page text) -->"


#: Where PDFDocEncoding differs from latin-1 (ISO 32000-1, Annex D, table D.2):
#: the accents at 0x18-0x1F, the typographic block at 0x80-0x9E, and the euro
#: sign at 0xA0. Read as latin-1, `„` `“` `–` and `€` would arrive as control
#: characters. 0x7F, 0x9F and 0xAD are undefined there and are left as latin-1
#: reads them, as is every other byte.
_PDFDOC_OVER_LATIN1 = {
    0x18: "˘",
    0x19: "ˇ",
    0x1A: "ˆ",
    0x1B: "˙",
    0x1C: "˝",
    0x1D: "˛",
    0x1E: "˚",
    0x1F: "˜",
    0x80: "•",
    0x81: "†",
    0x82: "‡",
    0x83: "…",
    0x84: "—",
    0x85: "–",
    0x86: "ƒ",
    0x87: "⁄",
    0x88: "‹",
    0x89: "›",
    0x8A: "−",
    0x8B: "‰",
    0x8C: "„",
    0x8D: "“",
    0x8E: "”",
    0x8F: "‘",
    0x90: "’",
    0x91: "‚",
    0x92: "™",
    0x93: "ﬁ",
    0x94: "ﬂ",
    0x95: "Ł",
    0x96: "Œ",
    0x97: "Š",
    0x98: "Ÿ",
    0x99: "Ž",
    0x9A: "ı",
    0x9B: "ł",
    0x9C: "œ",
    0x9D: "š",
    0x9E: "ž",
    0xA0: "€",
}


def _decode_pdf_text(value: object) -> str:
    """Decode one PDF text string, never raising.

    PDF text strings are UTF-16 with a byte-order mark, UTF-8 with one (PDF
    2.0), or PDFDocEncoding, and real files get this wrong: a truncated UTF-16
    payload (an odd trailing byte) is common enough to have cost a whole
    document's comments in practice. ``errors="replace"`` keeps the readable
    part rather than discarding a comment because its last character is
    damaged - the same trade the body-text decoding already makes.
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
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    return raw.decode("latin-1").translate(_PDFDOC_OVER_LATIN1)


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
        xs, ys = nums[i : i + 8 : 2], nums[i + 1 : i + 8 : 2]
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
        words = page.extract_words(return_chars=True) or []
        return [{**word, "text": without_underline(word)} for word in words]
    except Exception:
        return []


def _without_underlines(text_layer: str, pdf_path: Path, shown: str) -> str:
    """The text layer without underlines mixed in, or as it is when that fails."""
    try:
        return remove_underlines(text_layer, pdf_path)
    except Exception as e:
        emit(
            f"⚠️ Could not check {shown} for underlined text ({e}); keeping the"
            " text layer as it is."
        )
        return text_layer


def _format_comment(who: str, index: int, body: str, anchor: str) -> str:
    labelled = f"[{who}page {index}] {body}"
    if not anchor:
        return labelled
    return f'> "{anchor}"\n{labelled}'


def _annotation_texts(pdf_path: Path, shown: str) -> list[str]:
    """Text of every annotation carrying content, in page order.

    ``shown`` is how a warning names the file (``base.display_path``).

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
                texts.extend(_page_annotations(page, index, resolve1, shown))
    except Exception as e:
        emit(f"⚠️ Could not read annotations from {shown}: {e}")
        return []
    return texts


def _page_annotations(page, index: int, resolve1, shown: str) -> list[str]:
    """Annotations on one page. A bad page costs its own annotations, no more."""
    found: list[str] = []
    try:
        raw = resolve1(page.page_obj.annots) or []
    except Exception as e:
        emit(f"⚠️ Could not read annotations on page {index} of {shown}: {e}")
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
            emit(f"⚠️ Skipping one annotation on page {index} of {shown}: {e}")
    return found


def _with_comments(text: str, pdf_path: Path, shown: str) -> str:
    """Append annotation text under a heading, so its provenance stays legible."""
    comments = _annotation_texts(pdf_path, shown)
    if not comments:
        return text
    emit(f"    + {len(comments)} PDF comment(s) recovered from {shown}")
    return f"{text.rstrip()}\n\n{COMMENTS_HEADING}\n" + "\n".join(comments)


def _page_count(pdf_path: Path) -> int:
    """Pages in the document, without rasterising any of them."""
    refuse_when_interrupted()
    try:
        info = pdfinfo_from_path(str(pdf_path), timeout=POPPLER_PAGE_SECONDS)
    except PDFPopplerTimeoutError:
        raise ToolTimeout("Poppler") from None
    return int(info["Pages"])


def _page_images(pdf_path: Path, seconds: int, **pages: int) -> list:
    """The pages as bitmaps. Raises ``ToolTimeout`` after ``seconds``.

    ``convert_from_path`` first asks for the page count itself, without a limit.
    So ``_page_count``, which has one, must have answered for this file before.
    """
    refuse_when_interrupted()
    try:
        return convert_from_path(str(pdf_path), timeout=seconds, **pages)
    except PDFPopplerTimeoutError:
        raise ToolTimeout("Poppler") from None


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
    except ToolTimeout:
        # The whole-document form starts with the same question.
        raise
    except Exception:
        # No page count means no bounded loop; fall back to the whole-document
        # form rather than losing the OCR entirely.
        images = _page_images(pdf_path, POPPLER_DOCUMENT_SECONDS)
        pages = []
        for idx, img in enumerate(images, 1):
            text, rotation = read_page(img, lang, auto_rotate=auto_rotate)
            if text.strip():
                pages.append(f"{page_marker(idx, rotation)}\n{text.strip()}")
        return pages, len(images)

    extracted_pages: list[str] = []
    for idx in range(1, total + 1):
        section = _ocr_page(pdf_path, idx, lang, auto_rotate)
        if section:
            extracted_pages.append(section)

    return extracted_pages, total


def _ocr_page(pdf_path: Path, index: int, lang: str, auto_rotate: bool) -> str:
    """Rasterise and read one 1-based page: its marked section, or "" for none.

    Shared by the whole-document fallback and the mixed-document path, so a
    page reads the same, under the same marker, whichever route reached it.
    """
    images = _page_images(
        pdf_path, POPPLER_PAGE_SECONDS, first_page=index, last_page=index
    )
    if not images:
        return ""
    try:
        text, rotation = read_page(images[0], lang, auto_rotate=auto_rotate)
    finally:
        # The mixed path carries on past a page that fails, so a failure must
        # not keep its bitmap alive until the collector gets round to it.
        images[0].close()
    if not text.strip():
        return ""
    return f"{page_marker(index, rotation)}\n{text.strip()}"


def ocr_pdf_to_text(
    pdf_path: Path, lang: str = "deu+eng", auto_rotate: bool = True
) -> str:
    """Fallback OCR engine: converts PDF pages to images and extracts text via Tesseract."""
    pages, _ = _ocr_pdf_pages(pdf_path, lang=lang, auto_rotate=auto_rotate)
    return "\n\n".join(pages)


class _PageHasText(Exception):
    """Raised at a page's first visible glyph: nothing after it can change the answer."""


def _pages_without_text_layer(pdf_path: Path) -> tuple[list[int], int]:
    """1-based numbers of the pages OCR should read, and the document's page count.

    A page qualifies when it has no visible character but something drawn -
    an image, a path, a rule. That is a scan, a fax, or text converted to
    outlines, all of which OCR can read. A page with nothing drawn at all is
    blank (the empty last page a word processor leaves is common), and OCR
    would rasterise it to find nothing, so it does not qualify. A glyph with
    no Unicode mapping still counts as text: MarkItDown already wrote it out
    as ``(cid:N)``, and OCR over the same page would not improve on that.

    This runs on *every* PDF with a text layer, so it must cost next to
    nothing there. pdfplumber's ``page.chars`` answers the same question, but
    it parses every page to the end and builds a dict per glyph: measured on a
    69-page text-only document, 2.0 s on top of the 5.3 s MarkItDown and the
    comment pass already take. This reads each page with pdfminer - the
    parser both of those use - through a device that keeps nothing and stops
    at the first visible glyph, which on a text page comes almost at once:
    18 ms for the same document, with identical answers on every fixture.
    """
    # Imported here, as in ``_annotation_texts``: pdfminer arrives with
    # markitdown[pdf] but is not a declared dependency of this package. A
    # failure to import is reported by the caller like any other failure here.
    from pdfminer.pdfdevice import PDFDevice
    from pdfminer.pdffont import PDFUnicodeNotDefined
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdfpage import PDFPage

    class Probe(PDFDevice):
        drawn = False

        def render_string(self, textstate, seq, ncs, graphicstate) -> None:
            font = textstate.font
            for item in seq:
                if not isinstance(item, bytes):
                    continue  # a kerning offset, not a glyph
                for cid in font.decode(item):
                    try:
                        glyph = font.to_unichr(cid)
                    except PDFUnicodeNotDefined:
                        raise _PageHasText from None
                    if glyph.strip():
                        raise _PageHasText

        def render_image(self, name, stream) -> None:
            self.drawn = True

        def paint_path(self, graphicstate, stroke, fill, evenodd, path) -> None:
            self.drawn = True

    found: list[int] = []
    total = 0
    resources = PDFResourceManager()
    with open(pdf_path, "rb") as fp:
        for index, page in enumerate(PDFPage.get_pages(fp), 1):
            total = index
            probe = Probe(resources)
            try:
                PDFPageInterpreter(resources, probe).process_page(page)
            except _PageHasText:
                continue
            if probe.drawn:
                found.append(index)
    return found, total


def _unread_page_marker(index: int) -> str:
    """Stands where an image-only page's text would be, when OCR could not read it.

    Not of the ``<!-- Page N (OCR) -->`` form on purpose: ``provenance.OCR_MARKER``
    counts that form as evidence the sidecar's text came from OCR, and a page
    that was never read contributed none. Carries no error text either - the
    sidecar's bytes decide whether its source is re-analysed, and a message
    that varies between machines would make identical output look changed.
    """
    return f"<!-- Page {index} not read: no text layer, and OCR failed -->"


class _NoPageCount(ToolTimeout):
    """Poppler did not say in time how many pages the document has."""


def _require_page_count(pdf_path: Path) -> None:
    """Ask for the page count once, so that ``_page_images`` cannot hang on it."""
    try:
        _page_count(pdf_path)
    except ToolTimeout:
        raise _NoPageCount("Poppler") from None
    except Exception:
        # The page itself is still tried, and it names the better reason.
        return


def _ocr_listed_pages(
    pdf_path: Path, pages: list[int], lang: str, auto_rotate: bool, shown: str
) -> tuple[list[str], bool]:
    """OCR only ``pages``, in order: ``(sections, whether any holds OCR text)``.

    A page OCR finds nothing on is dropped, as in the whole-document fallback.
    A page OCR *fails* on gets ``_unread_page_marker`` instead, and the next
    page is still tried - a bad page costs its own text, no more. The
    exception is a missing Tesseract or Poppler: no later page can succeed
    either, and each attempt would still rasterise its page first, so the
    remaining pages are marked without trying them. The same holds when Poppler
    cannot say how many pages there are within its time limit, and after
    ``MAX_TIMED_OUT_PAGES`` pages that ran into theirs.
    """
    sections: list[str] = []
    unread: list[int] = []
    first_error: Exception | None = None
    read_any = False
    timed_out = 0
    for position, index in enumerate(pages):
        try:
            if position == 0:
                _require_page_count(pdf_path)
            section = _ocr_page(pdf_path, index, lang, auto_rotate)
        except (TesseractNotFoundError, PopplerNotInstalledError, Interrupted) as e:
            first_error = first_error or e
            unread.extend(pages[position:])
            sections.extend(_unread_page_marker(i) for i in pages[position:])
            break
        except _NoPageCount as e:
            first_error = e
            unread.extend(pages)
            sections.extend(_unread_page_marker(i) for i in pages)
            break
        except ToolTimeout as e:
            first_error = first_error or e
            timed_out += 1
            given_up = timed_out == MAX_TIMED_OUT_PAGES
            lost = pages[position:] if given_up else [index]
            unread.extend(lost)
            sections.extend(_unread_page_marker(i) for i in lost)
            if given_up:
                break
            continue
        except Exception as e:
            first_error = first_error or e
            unread.append(index)
            sections.append(_unread_page_marker(index))
            continue
        if section:
            sections.append(section)
            read_any = True

    if unread:
        which = (
            f"page {unread[0]}"
            if len(unread) == 1
            else f"pages {', '.join(map(str, unread))}"
        )
        emit(
            f"⚠️ Could not OCR {which} of {shown} ({first_error}). No text"
            " layer there either: marked as not read in the sidecar."
        )
    return sections, read_any


class PdfConverter(Converter):
    name = "pdf"
    suffixes = (".pdf",)

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        ocr_lang = settings.extraction.ocr_lang
        shown = display_path(path, settings)

        # Attempt 1: Fast direct text extraction via MarkItDown
        text_layer = ""
        try:
            result = markitdown_engine().convert(str(path))
            text_layer = (result.text_content or "") if result else ""
        except Exception as e:
            emit(
                f"⚠️ Direct extraction failed for {shown} ({e}). Triggering"
                " OCR fallback..."
            )
        # Outside the try: a failure while completing a text layer must not be
        # reported as MarkItDown failing, nor throw the text layer away for a
        # whole-document OCR.
        if text_layer.strip():
            text_layer = _without_underlines(text_layer, path, shown)
            return self._text_layer_result(text_layer, path, settings, shown)

        # Attempt 2: OCR Fallback for scanned/image PDFs
        try:
            announce_ocr(path, settings, "scanned PDF")
            pages, page_count = _ocr_pdf_pages(
                path, lang=ocr_lang, auto_rotate=settings.extraction.ocr_auto_rotate
            )
            ocr_text = "\n\n".join(pages)

            if ocr_text.strip():
                return ConversionResult.success(
                    _with_comments(ocr_text, path, shown),
                    self.name,
                    used_ocr=True,
                    page_count=page_count,
                )
            return ConversionResult.failure(
                self.name,
                NO_TEXT_DETECTED,
                used_ocr=True,
            )
        except Exception as ocr_err:
            return ConversionResult.failure(
                self.name, f"OCR Error: {ocr_err}", used_ocr=True
            )

    def _text_layer_result(
        self, text_layer: str, path: Path, settings: "PipelineSettings", shown: str
    ) -> ConversionResult:
        """The text layer, plus OCR of the pages that have none.

        A document whose every page has a text layer returns exactly what it
        always did - same bytes, ``page_count`` unset - so re-converting a
        text-only archive changes no sidecar and re-analyses nothing.
        """
        try:
            missing, total = _pages_without_text_layer(path)
        except Exception as e:
            # MarkItDown read the file, so the text layer is still worth
            # returning. What cannot be known is whether pages are missing
            # from it, and that is said rather than assumed.
            emit(
                f"⚠️ Could not check {shown} for pages without a text layer"
                f" ({e}); keeping the text layer as it is."
            )
            return ConversionResult.success(
                _with_comments(text_layer, path, shown), self.name
            )
        if not missing:
            return ConversionResult.success(
                _with_comments(text_layer, path, shown), self.name
            )

        announce_ocr(path, settings, f"{len(missing)} page(s) with no text layer")
        sections, read_any = _ocr_listed_pages(
            path,
            missing,
            settings.extraction.ocr_lang,
            settings.extraction.ocr_auto_rotate,
            shown,
        )
        # Appended after the text layer, in page order, rather than
        # interleaved where each page sits. Two reasons:
        #
        # - The per-page split is not there to find (measured). pdfminer ends
        #   each page with "\x0c", but MarkItDown then right-strips every
        #   line, which eats the separators of trailing text-less pages: a
        #   two-page file with text on page 1 and a scan on page 2 comes back
        #   as "text\n\n" with no separator at all. When any page looks like
        #   a form, MarkItDown takes a pdfplumber path instead that joins
        #   pages with "\n\n" and drops empty ones, so there is none either.
        # - The marker opens a section and nothing closes it. Interleaved,
        #   page 3's text layer would sit under page 2's OCR marker, and a
        #   reader of the markers could not tell where the OCR text ends.
        #   Appended, everything before the first marker is text layer and
        #   everything after it is OCR or a page marked as not read, up to
        #   the comments heading - the shape a fully scanned document has.
        combined = text_layer
        if sections:
            combined = f"{text_layer.rstrip()}\n\n" + "\n\n".join(sections)
        return ConversionResult.success(
            _with_comments(combined, path, shown),
            self.name,
            used_ocr=read_any,
            page_count=total,
        )
