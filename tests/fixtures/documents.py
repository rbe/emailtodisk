"""Deterministic, network-free generators for attachment payloads.

Everything here produces real, openable files (PDF/DOCX/XLSX/TXT/HTML) purely
in memory. Nothing touches the network, Ollama, or IMAP, and nothing is
written to disk by this module - callers (``tests.fixtures.mailbox``) decide
where bytes end up.

Determinism notes
------------------
- All PDFs are hand-assembled byte-for-byte (no timestamps, no random
  boundary/object IDs), so they are byte-identical across runs.
- DOCX/XLSX are produced with python-docx/openpyxl, which both stamp the
  underlying zip container (and, for xlsx, ``docProps/core.xml``) with the
  real wall-clock time on every save. ``_normalize_zip_bytes`` strips that
  out after the fact so two calls with the same content are byte-identical.
- The "scanned" PDF renders text into a Pillow image with a fixed built-in
  bitmap font (no system font lookup), so it does not depend on fonts
  installed on the host machine.
"""

from __future__ import annotations

import io
import random
import re
import zipfile
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

# Text over this many characters is a reasonable proxy for "this should be
# chunked before being handed to an LLM with a small context window". The
# pipeline itself does not chunk anything today - this constant just gives
# tests a concrete threshold to assert the large fixture document clears.
LARGE_DOC_CHUNK_THRESHOLD_CHARS = 100_000

_FIXED_ZIP_DATE_TIME = (2024, 1, 1, 0, 0, 0)
_FIXED_OOXML_TIMESTAMP = "2024-01-01T00:00:00Z"


def _normalize_zip_bytes(data: bytes) -> bytes:
    """Rewrite a zip (docx/xlsx) so its bytes only depend on content, not wall-clock time."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out_buf = io.BytesIO()
    with zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as out:
        for info in sorted(src.infolist(), key=lambda i: i.filename):
            content = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                content = re.sub(
                    rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)",
                    lambda m: m.group(1) + _FIXED_OOXML_TIMESTAMP.encode() + m.group(2),
                    content,
                )
            new_info = zipfile.ZipInfo(info.filename, date_time=_FIXED_ZIP_DATE_TIME)
            new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            out.writestr(new_info, content)
    return out_buf.getvalue()


# --------------------------------------------------------------------------
# PDF generation - a tiny hand-rolled writer, no external PDF library needed.
# --------------------------------------------------------------------------


def _pdf_escape(text: str) -> bytes:
    escaped = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    return escaped.encode("latin-1", errors="replace")


def make_pdf(pages: Iterable[str]) -> bytes:
    """Build a minimal, valid, multi-page PDF with a genuine extractable text layer.

    Each element of ``pages`` is the full text of one page; ``\\n`` starts a
    new line within that page.
    """
    streams = []
    for text in pages:
        stream_parts = [b"BT /F1 10 Tf 50 750 Td 12 TL"]
        for i, line in enumerate(text.split("\n")):
            if i > 0:
                stream_parts.append(b"T*")
            stream_parts.append(b"(" + _pdf_escape(line) + b") Tj")
        stream_parts.append(b"ET")
        streams.append(b"\n".join(stream_parts))
    return _pdf_of_streams(streams)


def make_placed_pdf(pages: Iterable[Iterable[tuple[float, float, str]]]) -> bytes:
    """A PDF with each ``(x, y, text)`` of a page at its place, so texts can overlap."""
    return _pdf_of_streams(
        [
            b"\n".join(
                f"BT /F1 10 Tf {x} {y} Td (".encode() + _pdf_escape(text) + b") Tj ET"
                for x, y, text in page
            )
            for page in pages
        ]
    )


def _pdf_of_streams(streams: list[bytes]) -> bytes:
    """One page for each content stream.

    Uses the base-14 Helvetica font (no font embedding), so no external font
    files or libraries are required.
    """
    n_pages = len(streams)
    pages_num = 2
    font_num = 3
    page_obj_nums = [4 + i for i in range(n_pages)]
    content_obj_nums = [4 + n_pages + i for i in range(n_pages)]

    objects: list[bytes | None] = [None]  # 1-indexed; objects[0] is unused
    objects.append(f"<< /Type /Catalog /Pages {pages_num} 0 R >>".encode())
    kids = " ".join(f"{p} 0 R" for p in page_obj_nums)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for page_num in page_obj_nums:
        idx = page_num - 4
        objects.append(
            (
                f"<< /Type /Page /Parent {pages_num} 0 R "
                f"/Resources << /Font << /F1 {font_num} 0 R >> >> "
                f"/MediaBox [0 0 612 792] /Contents {content_obj_nums[idx]} 0 R >>"
            ).encode()
        )

    for stream in streams:
        objects.append(
            b"<< /Length "
            + str(len(stream)).encode()
            + b" >>\nstream\n"
            + stream
            + b"\nendstream"
        )

    out = bytearray()
    out += b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    offsets = [0] * len(objects)
    for num in range(1, len(objects)):
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + objects[num] + b"\nendobj\n"

    xref_offset = len(out)
    total = len(objects)
    out += f"xref\n0 {total}\n".encode()
    out += b"0000000000 65535 f \n"
    for num in range(1, total):
        out += f"{offsets[num]:010d} 00000 n \n".encode()
    out += b"trailer\n"
    out += f"<< /Size {total} /Root 1 0 R >>\n".encode()
    out += b"startxref\n"
    out += f"{xref_offset}\n".encode()
    out += b"%%EOF"
    return bytes(out)


def make_text_pdf(
    text: str = "Hello from a genuine PDF text layer.\nMARKER-0001",
) -> bytes:
    """A short, single-page PDF with real (non-scanned) extractable text."""
    return make_pdf([text])


_FILLER_WORDS = (
    "Vertrag Rechnung Zahlung Frist Anlage Bestaetigung Sitzung Protokoll "
    "Lieferung Angebot Vereinbarung Kunde Projekt Abteilung Budget Termin "
    "contract invoice payment deadline attachment confirmation meeting minutes "
    "delivery proposal agreement client project department budget schedule"
).split()


def _filler_sentence(rng: random.Random, n_words: int = 12) -> str:
    return " ".join(rng.choice(_FILLER_WORDS) for _ in range(n_words)) + "."


def make_large_document_text(
    seed: int, num_markers: int = 120, words_per_marker_block: int = 90
) -> str:
    """Deterministic, procedurally generated text well over the chunk threshold.

    Emits ``MARKER-0001`` .. ``MARKER-{num_markers:04d}`` interleaved with
    filler sentences, so tests can assert content from the middle and end of
    a document survived any chunking, not just the first few KB.
    """
    rng = random.Random(seed)
    blocks = []
    for i in range(1, num_markers + 1):
        marker = f"MARKER-{i:04d}"
        sentence_words = max(words_per_marker_block // 8, 4)
        sentences = " ".join(_filler_sentence(rng, sentence_words) for _ in range(8))
        blocks.append(f"{marker} {sentences}")
    return "\n\n".join(blocks)


def make_large_text_pdf(
    seed: int, num_markers: int = 120, chars_per_page: int = 1400
) -> bytes:
    """A many-page PDF whose extracted text exceeds LARGE_DOC_CHUNK_THRESHOLD_CHARS."""
    full_text = make_large_document_text(seed, num_markers=num_markers)
    pages = []
    start = 0
    while start < len(full_text):
        pages.append(full_text[start : start + chars_per_page])
        start += chars_per_page
    return make_pdf(pages)


def make_corrupt_pdf() -> bytes:
    """A file with a valid PDF magic header but truncated/invalid structure (no xref, no EOF)."""
    return b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R\n"


def make_scanned_pdf(
    text: str, size: tuple[int, int] = (1240, 1754), font_size: int | None = None
) -> bytes:
    """An image-only "scanned" PDF: text is rendered into a raster image, not a text layer.

    MarkItDown/pdfminer find no extractable text in this file, which is what
    triggers the convert stage's Tesseract OCR fallback path. ``font_size``
    writes the text as large as a real letter at this resolution.
    """
    font = ImageFont.load_default(font_size) if font_size else None
    step = font_size * 3 // 2 if font_size else 24
    image = Image.new("RGB", size, color="white")
    draw = ImageDraw.Draw(image)
    y = 60
    for line in text.split("\n"):
        draw.text((60, y), line, fill="black", font=font)
        y += step
    buf = io.BytesIO()
    image.save(buf, format="PDF")
    return buf.getvalue()


def make_mixed_pdf(pages: Iterable[str | None]) -> bytes:
    """A PDF where some pages carry a text layer and others only an image.

    Each element is one page: a string becomes a genuine text layer, exactly as
    in ``make_pdf``; ``None`` becomes a page that paints an image and carries no
    characters - the shape of a scanned enclosure or a faxed page bound into an
    otherwise born-digital letter. MarkItDown returns the text pages and says
    nothing about the others, which is the case the convert stage has to notice.

    The image is a tiny blank raster shared by every such page. Nothing reads
    it - the tests patch OCR - so all it has to do is make the page one with
    something drawn on it and no text layer.
    """
    pages = list(pages)
    font_num, image_num = 3, 4
    # Each page takes two objects: the page itself, then its content stream.
    page_obj_nums = [5 + 2 * i for i in range(len(pages))]
    kids = " ".join(f"{n} 0 R" for n in page_obj_nums)

    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
        font_num: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        image_num: (
            b"<< /Type /XObject /Subtype /Image /Width 8 /Height 8"
            b" /ColorSpace /DeviceGray /BitsPerComponent 8 /Length 64 >>\nstream\n"
            + bytes([255] * 64)
            + b"\nendstream"
        ),
    }
    for page_num, text in zip(page_obj_nums, pages):
        content_num = page_num + 1
        if text is None:
            resources = f"/XObject << /Im1 {image_num} 0 R >>"
            stream = b"q 500 0 0 700 50 50 cm /Im1 Do Q"
        else:
            resources = f"/Font << /F1 {font_num} 0 R >>"
            parts = [b"BT /F1 10 Tf 50 750 Td 12 TL"]
            for i, line in enumerate(text.split("\n")):
                if i > 0:
                    parts.append(b"T*")
                parts.append(b"(" + _pdf_escape(line) + b") Tj")
            parts.append(b"ET")
            stream = b"\n".join(parts)
        objects[page_num] = (
            f"<< /Type /Page /Parent 2 0 R /Resources << {resources} >> "
            f"/MediaBox [0 0 612 792] /Contents {content_num} 0 R >>"
        ).encode()
        objects[content_num] = (
            b"<< /Length "
            + str(len(stream)).encode()
            + b" >>\nstream\n"
            + stream
            + b"\nendstream"
        )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: dict[int, int] = {}
    for num in sorted(objects):
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + objects[num] + b"\nendobj\n"
    xref_offset = len(out)
    total = len(objects) + 1
    out += f"xref\n0 {total}\n".encode()
    out += b"0000000000 65535 f \n"
    for num in sorted(objects):
        out += f"{offsets[num]:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {total} /Root 1 0 R >>\nstartxref\n{xref_offset}\n".encode()
    )
    out += b"%%EOF"
    return bytes(out)


# --------------------------------------------------------------------------
# Office documents
# --------------------------------------------------------------------------


def make_docx(paragraphs: list[str], heading: str | None = None) -> bytes:
    from docx import Document

    doc = Document()
    if heading:
        doc.add_heading(heading, level=1)
    for para in paragraphs:
        doc.add_paragraph(para)
    buf = io.BytesIO()
    doc.save(buf)
    return _normalize_zip_bytes(buf.getvalue())


def make_xlsx(rows: list[list[object]], sheet_name: str = "Sheet1") -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return _normalize_zip_bytes(buf.getvalue())


# --------------------------------------------------------------------------
# Plain files
# --------------------------------------------------------------------------


def make_txt(text: str) -> bytes:
    return text.encode("utf-8")


def make_html(body: str, title: str = "Document") -> bytes:
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{title}</title></head>"
        f"<body>{body}</body></html>"
    ).encode("utf-8")


def make_zero_byte_file() -> bytes:
    return b""
