"""Extractor registry, per-format extraction, and the extraction driver.

No network, no real mailbox, no Ollama. Tesseract is always mocked - CI must
not need a working ``tesseract``/poppler install - but MarkItDown runs for
real against genuinely generated PDFs, DOCX, XLSX, CSV and HTML, since that is
local and offline.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import time

from email_to_disk.convert.audio import AudioConverter
from email_to_disk.convert.opendocument import OpenDocumentConverter
from email_to_disk.convert import (
    CalendarConverter,
    ConversionResult,
    ConverterRegistry,
    DocConverter,
    ImageConverter,
    OfficeConverter,
    PdfConverter,
    PlainTextConverter,
    WarcConverter,
    ZipConverter,
    build_default_registry,
    convert_file,
    default_registry,
    is_pipeline_output,
    run_extraction,
)
from email_to_disk.archive import provenance
from email_to_disk.archive.provenance import read_manifest
from email_to_disk.archive.storage import (
    UNIT_METADATA_FILENAME,
    is_generated_markdown,
)
from email_to_disk.convert import driver as driver_mod
from email_to_disk.convert import orientation as orientation_mod
from email_to_disk.convert import pdf as pdf_mod
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive.storage import ArchiveStorage
import pytest

from tests.fixtures.documents import (
    make_corrupt_pdf,
    make_docx,
    make_html,
    make_large_document_text,
    make_large_text_pdf,
    make_scanned_pdf,
    make_text_pdf,
    make_txt,
    make_xlsx,
    make_zero_byte_file,
)


def make_settings(tmp_path: Path, **overrides) -> PipelineSettings:
    """Settings pinned to tmp_path, isolated from config.json and the environment."""
    layer = {"output_dir": tmp_path}
    layer.update(overrides)
    return PipelineSettings.resolve(config_file=None, env={}, overrides=layer)


@pytest.fixture
def box(tmp_path: Path) -> Path:
    """One day-sharded analysis unit inside the archive at ``tmp_path``.

    Attachment discovery walks the units rather than the whole tree (feature
    14b), so a file dropped at the archive root belongs to no unit and is
    correctly never offered to an extractor - no later stage could read its
    sidecar either. These tests are about conversion, so they put their
    attachments where an attachment lives.
    """
    unit_dir = tmp_path / "2024-01-05" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    return unit_dir


class _FakePage:
    """Stand-in for a rasterised page. Real PIL images are closeable, and the
    extractor closes each one to keep peak memory at a single page."""

    def __init__(self, index: int):
        self.index = index
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeTesseract:
    """Stand-in for the ``pytesseract`` module. Never shells out to anything.

    Reports every page as upright and legible by default, which is what keeps
    the existing extractor tests about extraction rather than about orientation
    - see ``rotate_by`` to make it claim otherwise.
    """

    def __init__(self, page_texts: list[str] | str):
        self.page_texts = (
            [page_texts] if isinstance(page_texts, str) else list(page_texts)
        )
        self.languages: list[str | None] = []
        self.call_count = 0
        #: Angle image_to_osd proposes; 0 means "upright", which is the default.
        self.rotate_by = 0
        #: Mean word confidence image_to_data reports. Above
        #: orientation.UPRIGHT_CONFIDENCE by default, so nothing is turned.
        self.word_confidence = 95

    def image_to_string(self, image, lang=None, timeout=0):
        self.languages.append(lang)
        index = image.index if isinstance(image, _FakePage) else self.call_count
        self.call_count += 1
        if index >= len(self.page_texts):
            return ""
        return self.page_texts[index]

    def image_to_osd(self, image, output_type=None, timeout=0):
        return {"rotate": self.rotate_by, "orientation_conf": 10.0}

    def image_to_data(self, image, lang=None, output_type=None, timeout=0):
        return {"text": ["wort"], "conf": [self.word_confidence]}


@pytest.fixture
def mock_pdf_ocr(monkeypatch):
    """Install a fake Tesseract + page rasteriser for the PDF extractor."""

    def install(
        page_texts: list[str] | str, *, raises: Exception | None = None
    ) -> FakeTesseract:
        fake = FakeTesseract(page_texts)
        n = len(fake.page_texts)

        if raises is not None:

            def boom(_path, **kwargs):
                raise raises

            # A document too damaged to rasterise is also too damaged to
            # report a page count - "Unable to get page count" is pdfinfo's own
            # error. Both must fail, or the extractor sees zero pages and
            # reports "no readable text" instead of the real failure.
            monkeypatch.setattr(pdf_mod, "convert_from_path", boom)
            monkeypatch.setattr(pdf_mod, "pdfinfo_from_path", boom)
        else:
            # Mirrors the real pdf2image signature: the extractor asks for one
            # page at a time so peak memory is one rasterised page rather than
            # the whole document (which several concurrent workers would
            # multiply). A mock that ignored the range would hide a regression
            # back to whole-document rasterising.
            def rasterise(_path, first_page=None, last_page=None, timeout=None):
                if first_page is None:
                    return [_FakePage(i) for i in range(n)]
                return [
                    _FakePage(i - 1)
                    for i in range(first_page, (last_page or first_page) + 1)
                ]

            monkeypatch.setattr(pdf_mod, "convert_from_path", rasterise)
            monkeypatch.setattr(
                pdf_mod, "pdfinfo_from_path", lambda _path, timeout=None: {"Pages": n}
            )

        # Both extractors reach Tesseract through orientation.read_page now,
        # so that is the one place a fake has to stand in.
        monkeypatch.setattr(orientation_mod, "pytesseract", fake)
        return fake

    return install


@pytest.fixture
def mock_image_ocr(monkeypatch):
    def install(text: str) -> FakeTesseract:
        fake = FakeTesseract(text)
        monkeypatch.setattr(orientation_mod, "pytesseract", fake)
        return fake

    return install


def write_png(path: Path, text: str = "scan") -> Path:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (240, 80), color="white")
    ImageDraw.Draw(image).text((10, 30), text, fill="black")
    image.save(path, format="PNG")
    return path


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("report.pdf", "pdf"),
        ("REPORT.PDF", "pdf"),
        ("report.docx", "office"),
        ("sheet.xlsx", "office"),
        ("deck.pptx", "office"),
        ("notes.txt", "plain"),
        ("table.csv", "plain"),
        ("page.html", "plain"),
        ("page.htm", "plain"),
        ("scan.png", "image"),
        ("scan.JPG", "image"),
        ("scan.tiff", "image"),
        ("Brief.doc", "doc"),
        ("BRIEF.DOC", "doc"),
        ("invite.ics", "calendar"),
        ("Unterlagen.zip", "zip"),
    ],
)
def test_registry_dispatches_by_suffix(filename, expected):
    """id: ADR-0006"""
    extractor = default_registry().for_path(Path("/mailbox/2024-01/mail") / filename)
    assert extractor is not None
    assert extractor.name == expected


def test_registry_returns_none_for_unknown_suffix():
    """id: ADR-0006"""
    assert default_registry().for_path(Path("/mailbox/archive.7z")) is None


def test_for_suffix_ignores_the_pipeline_output_rule():
    """Inside a ZIP, ``notes.md`` is the sender's document, not our sidecar.

    id: ADR-0006
    """
    registry = default_registry()
    assert registry.for_path(Path("/mailbox/notes.md")) is registry.skip_converter
    assert registry.for_suffix(".md").name == "plain"
    assert registry.for_suffix("PDF").name == "pdf"
    assert registry.for_suffix(".7z") is None


@pytest.mark.parametrize(
    "filename",
    [
        "report.pdf.md",
        "report.md",
        "MASTER_TIMELINE.md",
        "summary.md",
        "email.eml",
        "message_body.txt",
        "message_body.html",
        UNIT_METADATA_FILENAME,
        # Still excluded: nothing writes it any more, and a leftover in an
        # existing archive must not be offered to an extractor.
        "export_state.json",
        ".acquisition.sqlite3",
        "conversion_history.json",
        "pdf_conversion_history.json",
        ".DS_Store",
    ],
)
def test_registry_refuses_pipeline_outputs(filename):
    """id: ADR-0006"""
    registry = default_registry()
    path = Path("/mailbox/2024-01/mail") / filename
    assert is_pipeline_output(path)
    assert registry.for_path(path) is registry.skip_converter


def test_skip_extractor_returns_a_skipped_result(tmp_path):
    """id: ADR-0006"""
    registry = default_registry()
    path = tmp_path / "report.pdf.md"
    result = registry.for_path(path).to_markdown(path, make_settings(tmp_path))
    assert result.status == "skipped"
    assert not result.ok
    assert "pipeline output" in result.error_message


def test_registry_rejects_duplicate_name_and_suffix():
    """id: ADR-0006"""
    registry = ConverterRegistry()
    registry.register(PdfConverter())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(PdfConverter())

    class OtherPdf(PdfConverter):
        name = "pdf2"

    with pytest.raises(ValueError, match="already claimed"):
        registry.register(OtherPdf())
    registry.register(OtherPdf(), override=True)
    assert registry.for_path(Path("a.pdf")).name == "pdf2"


def test_registry_suffixes_cover_every_registered_extractor():
    """id: ADR-0006"""
    registry = build_default_registry()
    assert registry.names() == (
        "audio",
        "calendar",
        "doc",
        "image",
        "office",
        "opendocument",
        "pdf",
        "plain",
        "warc",
        "zip",
    )
    for extractor in (
        PdfConverter(),
        OfficeConverter(),
        OpenDocumentConverter(),
        PlainTextConverter(),
        ImageConverter(),
        DocConverter(),
        CalendarConverter(),
        AudioConverter(),
        ZipConverter(registry),
        WarcConverter(registry),
    ):
        assert set(extractor.suffixes) <= registry.suffixes()


def test_registering_a_new_format_is_one_line():
    """id: ADR-0006"""

    class RtfConverter(PdfConverter):
        name = "rtf"
        suffixes = (".rtf",)

    registry = build_default_registry()
    registry.register(RtfConverter())
    assert ".rtf" in registry.suffixes()
    assert registry.for_path(Path("memo.rtf")).name == "rtf"


# ---------------------------------------------------------------------------
# PDF extractor - the two-attempt behaviour
# ---------------------------------------------------------------------------


def test_pdf_uses_text_layer_without_ocr(tmp_path, monkeypatch):
    """The rule is per page, not per document: a text layer on *some* page no
    longer excuses the others (see the mixed-PDF tests below). Every page here
    has one, so nothing may be rasterised.

    id: ADR-0006
    """

    def fail(*_args, **_kwargs):
        raise AssertionError("OCR must not run when every page has a text layer")

    monkeypatch.setattr(pdf_mod, "convert_from_path", fail)
    monkeypatch.setattr(pdf_mod, "pdfinfo_from_path", fail)

    path = tmp_path / "text.pdf"
    path.write_bytes(make_text_pdf())
    result = PdfConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert result.used_ocr is False
    assert result.page_count is None
    assert result.extractor == "pdf"
    assert "MARKER-0001" in result.text


def test_pdf_falls_back_to_ocr_when_text_layer_is_empty(tmp_path, mock_pdf_ocr):
    """id: ADR-0006"""
    fake = mock_pdf_ocr(["Scanned page one MARKER-0001", "", "Scanned page three"])

    path = tmp_path / "scan.pdf"
    path.write_bytes(make_scanned_pdf("Scanned MARKER-0001"))
    result = PdfConverter().to_markdown(
        path, make_settings(tmp_path, **{"extraction.ocr_lang": "fra"})
    )

    assert result.ok
    assert result.used_ocr is True
    assert result.page_count == 3
    assert fake.languages == ["fra", "fra", "fra"]
    # Blank pages are dropped, and the marker numbering follows the SOURCE page.
    assert "<!-- Page 1 (OCR) -->" in result.text
    assert "<!-- Page 2 (OCR) -->" not in result.text
    assert "<!-- Page 3 (OCR) -->" in result.text
    assert "MARKER-0001" in result.text


def test_pdf_reports_failure_when_ocr_finds_nothing(tmp_path, mock_pdf_ocr):
    """id: ADR-0006"""
    mock_pdf_ocr(["   ", ""])
    path = tmp_path / "blank.pdf"
    path.write_bytes(make_scanned_pdf(" "))
    result = PdfConverter().to_markdown(path, make_settings(tmp_path))

    assert not result.ok
    assert result.used_ocr is True
    assert result.error_message == "OCR executed but no readable text was detected"


def test_corrupt_pdf_returns_failure_not_exception(tmp_path, mock_pdf_ocr):
    """id: ADR-0006"""
    mock_pdf_ocr([], raises=RuntimeError("Unable to get page count"))
    path = tmp_path / "corrupt.pdf"
    path.write_bytes(make_corrupt_pdf())

    result = PdfConverter().to_markdown(path, make_settings(tmp_path))
    assert not result.ok
    assert "OCR Error" in result.error_message


def test_zero_byte_pdf_returns_failure_not_exception(tmp_path, mock_pdf_ocr):
    """id: ADR-0006"""
    mock_pdf_ocr([], raises=RuntimeError("empty file"))
    path = tmp_path / "empty.pdf"
    path.write_bytes(make_zero_byte_file())

    result = PdfConverter().to_markdown(path, make_settings(tmp_path))
    assert not result.ok
    assert result.error_message


def test_ocr_pdf_to_text_helper_keeps_its_signature(tmp_path, mock_pdf_ocr):
    """id: ADR-0006"""
    mock_pdf_ocr(["one", "two"])
    text = pdf_mod.ocr_pdf_to_text(tmp_path / "any.pdf", lang="deu")
    assert text == "<!-- Page 1 (OCR) -->\none\n\n<!-- Page 2 (OCR) -->\ntwo"


# ---------------------------------------------------------------------------
# PDF extractor - a text layer on some pages, scans on others
# ---------------------------------------------------------------------------
#
# A born-digital letter with a scanned enclosure or a faxed page bound in.
# MarkItDown returns the text pages and is silent about the rest, so the
# first-attempt answer used to be the whole answer and those pages never
# reached the model - with `used_ocr` False and nothing saying so.


def _spy_on_rasterising(monkeypatch) -> list[tuple[int | None, int | None]]:
    """Record the page range of every rasterise call the extractor makes.

    Installed *after* ``mock_pdf_ocr``, so it wraps the fake rather than the
    real pdf2image.
    """
    calls: list[tuple[int | None, int | None]] = []
    inner = pdf_mod.convert_from_path

    def spy(path, first_page=None, last_page=None, timeout=None):
        calls.append((first_page, last_page))
        return inner(path, first_page=first_page, last_page=last_page)

    monkeypatch.setattr(pdf_mod, "convert_from_path", spy)
    return calls


def test_pdf_ocrs_the_pages_that_have_no_text_layer(
    tmp_path, mock_pdf_ocr, monkeypatch
):
    """id: ADR-0006"""
    from tests.fixtures.documents import make_mixed_pdf

    # Page 1's fake OCR text must never appear: that page has a text layer.
    fake = mock_pdf_ocr(["NEVER-OCR-PAGE-ONE", "Scanned enclosure MARKER-0002"])
    rasterised = _spy_on_rasterising(monkeypatch)

    path = tmp_path / "letter.pdf"
    path.write_bytes(make_mixed_pdf(["Letter body MARKER-0001", None]))
    result = PdfConverter().to_markdown(
        path, make_settings(tmp_path, **{"extraction.ocr_lang": "fra"})
    )

    assert result.ok
    assert rasterised == [(2, 2)]
    assert fake.languages == ["fra"]
    assert result.used_ocr is True
    assert result.page_count == 2
    assert "<!-- Page 2 (OCR) -->\nScanned enclosure MARKER-0002" in result.text
    assert "NEVER-OCR-PAGE-ONE" not in result.text
    # The text layer is kept as MarkItDown gave it, and comes first.
    assert result.text.startswith("Letter body MARKER-0001")
    # The report's OCR provenance reads this marker from the sidecar's bytes.
    assert provenance.OCR_MARKER.search(result.text)


def test_ocrd_pages_follow_the_text_layer_in_page_order(
    tmp_path, mock_pdf_ocr, monkeypatch
):
    """Appended after the text layer, not interleaved: MarkItDown's page
    separators are not reliable enough to find page 3's position, and the OCR
    marker opens a section without closing it (see pdf.py).

    id: ADR-0006
    """
    from tests.fixtures.documents import make_mixed_pdf

    mock_pdf_ocr(["", "Scanned MARKER-0002", "", "Scanned MARKER-0004"])
    rasterised = _spy_on_rasterising(monkeypatch)
    monkeypatch.setattr(
        pdf_mod, "_annotation_texts", lambda _path, _shown: ["[page 3] a comment"]
    )

    path = tmp_path / "bundle.pdf"
    path.write_bytes(
        make_mixed_pdf(["Text MARKER-0001", None, "Text MARKER-0003", None])
    )
    result = PdfConverter().to_markdown(path, make_settings(tmp_path))

    assert rasterised == [(2, 2), (4, 4)]
    assert result.page_count == 4
    text = result.text
    order = [
        text.index("MARKER-0001"),
        text.index("MARKER-0003"),
        text.index("<!-- Page 2 (OCR) -->\nScanned MARKER-0002"),
        text.index("<!-- Page 4 (OCR) -->\nScanned MARKER-0004"),
        # Comments stay last, as they are for a fully scanned document.
        text.index(pdf_mod.COMMENTS_HEADING),
    ]
    assert order == sorted(order)


def test_pages_ocr_could_not_read_are_marked_not_dropped(
    tmp_path, mock_pdf_ocr, capsys
):
    """No Tesseract or Poppler. A fully scanned PDF fails with "OCR Error"; this
    one still has a text layer worth keeping, so it converts - but the pages it
    could not read are named in the sidecar and on the console, not lost.

    id: ADR-0006
    """
    from pdf2image.exceptions import PDFInfoNotInstalledError
    from tests.fixtures.documents import make_mixed_pdf

    mock_pdf_ocr([], raises=PDFInfoNotInstalledError("poppler is not installed"))

    path = tmp_path / "letter.pdf"
    path.write_bytes(make_mixed_pdf(["Letter body MARKER-0001", None]))
    result = PdfConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert result.text.startswith("Letter body MARKER-0001")
    assert "<!-- Page 2 not read: no text layer, and OCR failed -->" in result.text
    # Nothing was OCR'd, so neither the flag nor the sidecar may say so.
    assert result.used_ocr is False
    assert not provenance.OCR_MARKER.search(result.text)
    assert result.page_count == 2
    out = capsys.readouterr().out
    assert "page 2" in out and "poppler is not installed" in out


def test_one_unreadable_page_costs_only_itself(tmp_path, mock_pdf_ocr):
    """id: ADR-0006"""
    from tests.fixtures.documents import make_mixed_pdf

    fake = mock_pdf_ocr(["", "", "Scanned MARKER-0003"])
    read = fake.image_to_string

    def damaged_page_two(image, lang=None, timeout=0):
        if image.index == 1:
            raise RuntimeError("image data is damaged")
        return read(image, lang=lang)

    fake.image_to_string = damaged_page_two

    path = tmp_path / "bundle.pdf"
    path.write_bytes(make_mixed_pdf(["Text MARKER-0001", None, None]))
    result = PdfConverter().to_markdown(path, make_settings(tmp_path))

    assert result.used_ocr is True
    assert "<!-- Page 2 not read: no text layer, and OCR failed -->" in result.text
    assert "<!-- Page 3 (OCR) -->\nScanned MARKER-0003" in result.text
    assert result.text.index("Page 2 not read") < result.text.index(
        "<!-- Page 3 (OCR) -->"
    )


def test_a_missing_tesseract_stops_the_attempt_and_marks_every_page(
    tmp_path, mock_pdf_ocr, monkeypatch
):
    """No later page can succeed, and each try would still rasterise its page
    first - so the first "not installed" ends the attempt, and the pages not
    tried are marked just like the one that failed.

    id: ADR-0006
    """
    from pytesseract import TesseractNotFoundError
    from tests.fixtures.documents import make_mixed_pdf

    fake = mock_pdf_ocr(["", "", "", ""])

    def not_installed(image, lang=None, timeout=0):
        raise TesseractNotFoundError()

    fake.image_to_string = not_installed
    rasterised = _spy_on_rasterising(monkeypatch)

    path = tmp_path / "bundle.pdf"
    path.write_bytes(make_mixed_pdf(["Text MARKER-0001", None, None, None]))
    result = PdfConverter().to_markdown(path, make_settings(tmp_path))

    assert rasterised == [(2, 2)]
    assert result.used_ocr is False
    assert result.page_count == 4
    for page in (2, 3, 4):
        assert (
            f"<!-- Page {page} not read: no text layer, and OCR failed -->"
            in result.text
        )


def test_a_text_only_pdf_is_unchanged_and_its_blank_page_not_ocrd(
    tmp_path, monkeypatch
):
    """The per-page check must not change a document whose every page it
    passes: same bytes as the text layer plus comments gave before, and no
    rasterising. A trailing blank page (common after a word processor) has
    nothing drawn on it, so there is nothing for OCR to find there either.

    id: ADR-0006
    """
    from email_to_disk.convert.engine import markitdown_engine
    from tests.fixtures.documents import make_pdf

    path = tmp_path / "report.pdf"
    path.write_bytes(make_pdf(["First MARKER-0001", "Second MARKER-0002", ""]))
    before = pdf_mod._with_comments(
        markitdown_engine().convert(str(path)).text_content, path, path.name
    )

    def fail(*_args, **_kwargs):
        raise AssertionError("OCR must not run on a page with nothing drawn on it")

    monkeypatch.setattr(pdf_mod, "convert_from_path", fail)
    monkeypatch.setattr(pdf_mod, "pdfinfo_from_path", fail)
    result = PdfConverter().to_markdown(path, make_settings(tmp_path))

    assert result.text == before
    assert result.used_ocr is False
    assert result.page_count is None


def test_a_page_check_that_fails_keeps_the_text_layer_and_says_so(
    tmp_path, monkeypatch, capsys
):
    """id: ADR-0006"""

    def unreadable(_path):
        raise ValueError("damaged page tree")

    monkeypatch.setattr(pdf_mod, "_pages_without_text_layer", unreadable)

    path = tmp_path / "text.pdf"
    path.write_bytes(make_text_pdf())
    result = PdfConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok and "MARKER-0001" in result.text
    assert result.used_ocr is False
    assert "damaged page tree" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Office / plain / image extractors
# ---------------------------------------------------------------------------


def test_docx_extraction_is_real(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "letter.docx"
    path.write_bytes(
        make_docx(["First paragraph MARKER-0001", "Second"], heading="Heading")
    )
    result = OfficeConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert result.extractor == "office"
    assert result.used_ocr is False
    assert "MARKER-0001" in result.text
    assert "Heading" in result.text


def test_xlsx_extraction_is_real(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "sheet.xlsx"
    path.write_bytes(make_xlsx([["Item", "Code"], ["Widget", "MARKER-0002"]]))
    result = OfficeConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert "MARKER-0002" in result.text


def test_corrupt_office_file_returns_failure(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "broken.docx"
    path.write_bytes(b"PK\x03\x04 this is not really a docx")
    result = OfficeConverter().to_markdown(path, make_settings(tmp_path))

    assert not result.ok
    assert result.error_message


def _make_plain_zip(entries: dict[str, str]) -> bytes:
    import io
    import zipfile as zf_mod

    buf = io.BytesIO()
    with zf_mod.ZipFile(buf, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buf.getvalue()


@pytest.mark.parametrize("suffix", [".docx", ".xlsx", ".pptx"])
def test_non_office_zip_is_rejected_not_converted_as_a_file_listing(tmp_path, suffix):
    """Bug: any valid ZIP passed `zipfile.is_zipfile()`, so a plain archive
    (not an OOXML document at all) fell through to MarkItDown's lenient
    fallback and was recorded as a clean success containing a listing of the
    zip's raw filenames instead of a real document.

    id: ADR-0006
    """
    path = tmp_path / f"not_really_office{suffix}"
    path.write_bytes(
        _make_plain_zip({"readme.txt": "just some notes, not an office doc"})
    )

    result = OfficeConverter().to_markdown(path, make_settings(tmp_path))

    assert not result.ok
    assert result.error_message
    assert "readme.txt" not in (result.text or "")


def test_zip_with_content_types_but_wrong_main_part_is_rejected(tmp_path):
    """A zip that fakes the generic [Content_Types].xml marker but lacks the
    format-specific main part (word/document.xml for .docx) is still not a
    genuine Office document - the class of bug, not just the one instance.

    id: ADR-0006
    """
    path = tmp_path / "faked.docx"
    path.write_bytes(
        _make_plain_zip(
            {
                "[Content_Types].xml": "<Types/>",
                "some/other/part.xml": "<x/>",
            }
        )
    )

    result = OfficeConverter().to_markdown(path, make_settings(tmp_path))

    assert not result.ok
    assert result.error_message


def test_genuine_docx_with_real_content_types_and_main_part_still_succeeds(tmp_path):
    """The fix must not be so strict it rejects real Office documents.

    id: ADR-0006
    """
    path = tmp_path / "letter.docx"
    path.write_bytes(make_docx(["Real content MARKER-9999"]))

    result = OfficeConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert "MARKER-9999" in result.text


def test_plain_text_extraction(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "notes.txt"
    path.write_bytes(make_txt("Plain notes MARKER-0003"))
    result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert result.text == "Plain notes MARKER-0003"


def test_html_extraction_uses_the_project_converter(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "page.html"
    path.write_bytes(
        make_html("<p>Visible MARKER-0004</p><script>var hidden='NOPE';</script>")
    )
    result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert "MARKER-0004" in result.text
    # html_text drops <script>/<title>; a generic HTML-to-text would not.
    assert "NOPE" not in result.text
    assert "<p>" not in result.text


def test_csv_extraction_becomes_a_markdown_table(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "table.csv"
    path.write_bytes(b"name,code\nWidget,MARKER-0005\n")
    result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert "MARKER-0005" in result.text
    assert "|" in result.text


def test_zero_byte_text_file_returns_failure_not_exception(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "empty.txt"
    path.write_bytes(make_zero_byte_file())
    result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))

    assert not result.ok
    assert result.error_message == "File contained no readable text"


def test_non_utf8_text_file_still_decodes(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "latin.txt"
    path.write_bytes("Beschlüsse und Prüfung".encode("latin-1"))
    result = PlainTextConverter().to_markdown(path, make_settings(tmp_path))

    assert result.ok
    assert "Beschl" in result.text


def test_image_extraction_uses_ocr(tmp_path, mock_image_ocr):
    """id: ADR-0006"""
    fake = mock_image_ocr("Photographed text MARKER-0006")
    path = write_png(tmp_path / "scan.png")
    result = ImageConverter().to_markdown(
        path, make_settings(tmp_path, **{"extraction.ocr_lang": "eng"})
    )

    assert result.ok
    assert result.used_ocr is True
    assert result.extractor == "image"
    assert result.page_count == 1
    assert fake.languages == ["eng"]
    assert "<!-- Page 1 (OCR) -->" in result.text
    assert "MARKER-0006" in result.text


def test_image_with_no_readable_text_fails_softly(tmp_path, mock_image_ocr):
    """id: ADR-0006"""
    mock_image_ocr("   ")
    path = write_png(tmp_path / "blank.png")
    result = ImageConverter().to_markdown(path, make_settings(tmp_path))

    assert not result.ok
    assert result.error_message == "OCR executed but no readable text was detected"


def test_corrupt_image_returns_failure_not_exception(tmp_path, mock_image_ocr):
    """id: ADR-0006"""
    mock_image_ocr("never used")
    path = tmp_path / "broken.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n truncated garbage")
    result = ImageConverter().to_markdown(path, make_settings(tmp_path))

    assert not result.ok
    assert "OCR Error" in result.error_message


# ---------------------------------------------------------------------------
# convert_file / driver
# ---------------------------------------------------------------------------


def test_convert_file_writes_an_appended_sidecar(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "report.pdf"
    path.write_bytes(make_text_pdf())

    status, sidecar, result = convert_file(path, make_settings(tmp_path))

    assert status == "converted"
    assert sidecar.name == "report.pdf.md"
    assert sidecar.read_text(encoding="utf-8").strip()
    assert result.ok


def test_convert_file_honours_a_legacy_sidecar(tmp_path, monkeypatch):
    """id: ADR-0006"""

    def fail(*_args, **_kwargs):
        raise AssertionError("must not reconvert when a legacy sidecar exists")

    monkeypatch.setattr(pdf_mod, "convert_from_path", fail)

    path = tmp_path / "report.pdf"
    path.write_bytes(make_text_pdf())
    legacy = tmp_path / "report.md"
    legacy.write_text("legacy extraction output", encoding="utf-8")

    status, sidecar, _ = convert_file(path, make_settings(tmp_path))

    assert status == "skipped"
    assert sidecar == legacy
    assert not (tmp_path / "report.pdf.md").exists()
    assert legacy.read_text(encoding="utf-8") == "legacy extraction output"


def test_convert_file_ignores_an_empty_sidecar(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "report.pdf"
    path.write_bytes(make_text_pdf())
    (tmp_path / "report.pdf.md").write_text("", encoding="utf-8")

    status, _, _ = convert_file(path, make_settings(tmp_path))
    assert status == "converted"


def test_convert_file_refuses_a_pipeline_output(tmp_path):
    """id: ADR-0006"""
    sidecar = tmp_path / "report.pdf.md"
    sidecar.write_text("already extracted", encoding="utf-8")

    status, _, result = convert_file(sidecar, make_settings(tmp_path))

    assert status == "skipped"
    assert result.extractor == "skip"
    assert not (tmp_path / "report.pdf.md.md").exists()


def test_convert_file_reports_unknown_suffix(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "archive.7z"
    path.write_bytes(b"7z\xbc\xaf\x27\x1c")

    status, _, result = convert_file(path, make_settings(tmp_path))
    assert status == "failed"
    assert "No extractor registered" in result.error_message


def test_convert_file_survives_a_misbehaving_extractor(tmp_path):
    """id: ADR-0006"""

    class ExplodingConverter(PdfConverter):
        name = "boom"

        def to_markdown(self, path, settings):
            raise RuntimeError("contract violation")

    registry = ConverterRegistry()
    registry.register(ExplodingConverter())

    path = tmp_path / "report.pdf"
    path.write_bytes(make_text_pdf())

    status, _, result = convert_file(path, make_settings(tmp_path), registry=registry)
    assert status == "failed"
    assert "Unhandled extractor error" in result.error_message


def test_run_extraction_converts_a_mixed_batch_and_continues_past_failures(
    tmp_path, mock_pdf_ocr
):
    """id: ADR-0006"""
    mock_pdf_ocr([], raises=RuntimeError("cannot rasterise"))

    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "report.pdf").write_bytes(make_text_pdf())
    (unit_dir / "letter.docx").write_bytes(make_docx(["Body MARKER-0001"]))
    (unit_dir / "sheet.xlsx").write_bytes(make_xlsx([["a"], ["MARKER-0002"]]))
    (unit_dir / "notes.txt").write_bytes(make_txt("Notes MARKER-0003"))
    (unit_dir / "page.html").write_bytes(make_html("<p>Web MARKER-0004</p>"))
    (unit_dir / "corrupt.pdf").write_bytes(make_corrupt_pdf())
    (unit_dir / "empty.txt").write_bytes(make_zero_byte_file())

    history = run_extraction(make_settings(tmp_path))

    assert history.total_found == 7
    assert history.converted == 5
    assert (history.failed, history.nothing_found) == (1, 1)
    statuses = {Path(r.source_path).name: r.status for r in history.records}
    assert statuses["corrupt.pdf"] == "failed"
    assert statuses["empty.txt"] == "nothing_found"
    assert statuses["report.pdf"] == "converted"
    for name in ("report.pdf", "letter.docx", "sheet.xlsx", "notes.txt", "page.html"):
        sidecar = unit_dir / f"{name}.md"
        assert sidecar.exists() and sidecar.stat().st_size > 0


def test_run_extraction_records_the_extractor_per_file(tmp_path, box):
    """id: ADR-0006"""
    (box / "report.pdf").write_bytes(make_text_pdf())
    (box / "letter.docx").write_bytes(make_docx(["Body"]))
    (box / "notes.txt").write_bytes(make_txt("Notes"))

    history = run_extraction(make_settings(tmp_path))
    by_name = {Path(r.source_path).name: r for r in history.records}

    assert by_name["report.pdf"].extractor == "pdf"
    assert by_name["letter.docx"].extractor == "office"
    assert by_name["notes.txt"].extractor == "plain"
    assert all(not r.used_ocr for r in history.records)

    counts = history.counts_by_extractor()
    assert counts["pdf"]["converted"] == 1
    assert counts["office"]["converted"] == 1
    assert counts["plain"]["converted"] == 1


def test_run_extraction_never_converts_its_own_sidecars(tmp_path, box):
    """id: ADR-0006"""
    (box / "report.pdf").write_bytes(make_text_pdf())

    first = run_extraction(make_settings(tmp_path))
    second = run_extraction(make_settings(tmp_path))

    assert first.converted == 1
    assert second.total_found == 1
    assert second.skipped == 1
    assert not (box / "report.pdf.md.md").exists()
    assert sorted(p.name for p in box.glob("*.md")) == ["report.pdf.md"]


def test_run_extraction_force_reconverts(tmp_path, box):
    """id: ADR-0006"""
    path = box / "report.pdf"
    path.write_bytes(make_text_pdf())
    run_extraction(make_settings(tmp_path))
    # Stale as an older extractor would have left it: its digest is on record.
    # A file that does not match its digest is a human's correction, which
    # --force keeps (feature 41; tests/test_sidecar_edits.py).
    (box / "report.pdf.md").write_text("stale", encoding="utf-8")
    from dataclasses import replace

    records = read_manifest(box)
    records["report.pdf.md"] = replace(
        records["report.pdf.md"],
        sha256=provenance.sidecar_digest(box / "report.pdf.md"),
    )
    (box / provenance.SIDECAR_MANIFEST_NAME).write_text(
        provenance.render_manifest(records), encoding="utf-8"
    )

    history = run_extraction(make_settings(tmp_path, force=True))
    assert history.converted == 1
    assert "MARKER-0001" in (box / "report.pdf.md").read_text(encoding="utf-8")


def test_run_extraction_retry_failed_only_touches_unconverted(
    tmp_path, box, mock_pdf_ocr
):
    """id: ADR-0006"""
    mock_pdf_ocr(["Recovered MARKER-0009"])

    good = box / "good.txt"
    good.write_bytes(make_txt("Already fine"))
    scan = box / "scan.pdf"
    scan.write_bytes(make_scanned_pdf("Scanned"))
    (box / "good.txt.md").write_text("previous output", encoding="utf-8")

    history = run_extraction(make_settings(tmp_path, retry_failed=True))

    assert history.converted == 1
    assert (box / "good.txt.md").read_text(encoding="utf-8") == "previous output"
    assert "MARKER-0009" in (box / "scan.pdf.md").read_text(encoding="utf-8")


def test_run_extraction_only_filter(tmp_path, box, mock_image_ocr):
    """id: ADR-0006"""
    mock_image_ocr("Image text MARKER-0007")
    (box / "report.pdf").write_bytes(make_text_pdf())
    write_png(box / "scan.png")

    history = run_extraction(make_settings(tmp_path), only=["png"])

    assert history.total_found == 1
    assert (box / "scan.png.md").exists()
    assert not (box / "report.pdf.md").exists()
    assert history.records[0].used_ocr is True


def test_run_extraction_only_filter_accepts_dots_and_commas(tmp_path, box):
    """id: ADR-0006"""
    (box / "report.pdf").write_bytes(make_text_pdf())
    (box / "notes.txt").write_bytes(make_txt("Notes"))
    (box / "letter.docx").write_bytes(make_docx(["Body"]))

    history = run_extraction(make_settings(tmp_path), only=[".PDF,txt"])
    assert history.total_found == 2
    assert not (box / "letter.docx.md").exists()


def test_run_extraction_on_an_empty_mailbox(tmp_path, capsys):
    """id: ADR-0006"""
    history = run_extraction(make_settings(tmp_path))
    assert history.total_found == 0
    assert "No attachments to process." in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Large documents
# ---------------------------------------------------------------------------


def test_large_document_is_written_in_full(tmp_path, box, capsys):
    """id: ADR-0006"""
    num_markers = 200
    path = box / "huge.pdf"
    path.write_bytes(make_large_text_pdf(7, num_markers=num_markers))

    run_extraction(make_settings(tmp_path))
    sidecar = (box / "huge.pdf.md").read_text(encoding="utf-8")

    source_len = len(make_large_document_text(7, num_markers=num_markers))
    assert source_len > driver_mod.LARGE_DOCUMENT_NOTICE_CHARS
    # Nothing is truncated here - chunking belongs to the analysis stage.
    assert len(sidecar) >= source_len

    assert "MARKER-0001" in sidecar  # first
    assert f"MARKER-{num_markers // 2:04d}" in sidecar  # middle
    assert f"MARKER-{num_markers:04d}" in sidecar  # last

    # Essentially every marker survives; a marker can only go missing when the
    # fixture's fixed-width page split lands inside the marker string itself.
    found = set(re.findall(r"MARKER-\d{4}", sidecar))
    assert len(found) >= num_markers - 2

    assert "Large document" in capsys.readouterr().out


def test_small_document_gets_no_large_notice(tmp_path, box, capsys):
    """id: ADR-0006"""
    (box / "small.pdf").write_bytes(make_text_pdf())
    history = run_extraction(make_settings(tmp_path))
    assert history.converted == 1, "the notice is about a document that was converted"
    assert "Large document" not in capsys.readouterr().out


def test_extraction_result_provenance_defaults():
    """id: ADR-0006"""
    result = ConversionResult.success("text", "pdf")
    assert result.ok and not result.used_ocr and result.page_count is None
    assert not ConversionResult.success("   ", "pdf").ok
    assert not ConversionResult.failure("pdf", "nope").ok


# ---------------------------------------------------------------------------
# PDF comment annotations
# ---------------------------------------------------------------------------
#
# Comments live in annotation objects, not the content stream, so neither the
# text layer nor OCR can see them. Measured on real correspondence: one
# document carried 878 characters of comments that never reached the model.


def _pdf_with_annotation(body: str, comment: str, author: str = "Reviewer") -> bytes:
    """A one-page PDF whose single page carries a text annotation."""
    from tests.fixtures.documents import make_pdf

    base = make_pdf([body])
    # Splice a /Annots array with one /Text annotation into the page object.
    annot = (
        f"<< /Type /Annot /Subtype /Text /Rect [10 10 30 30] "
        f"/T ({author}) /Contents ({comment}) >>"
    ).encode("latin-1")
    marker = b"/Type /Page "
    assert marker in base
    # Append the annotation as a new object and reference it from the page.
    obj_num = base.count(b" obj\n") + 1
    with_ref = base.replace(marker, f"/Type /Page /Annots [{obj_num} 0 R] ".encode(), 1)
    tail = f"\n{obj_num} 0 obj\n".encode() + annot + b"\nendobj\n"
    return with_ref.replace(b"xref\n", tail + b"xref\n", 1)


def test_pdf_comments_are_recovered_and_labelled(tmp_path):
    """id: ADR-0006"""
    from email_to_disk.convert.pdf import COMMENTS_HEADING, _annotation_texts

    pdf = tmp_path / "reviewed.pdf"
    pdf.write_bytes(_pdf_with_annotation("Body text of the letter.", "Frist beachten!"))

    found = _annotation_texts(pdf, pdf.name)

    assert any("Frist beachten!" in t for t in found), found
    assert any("Reviewer" in t for t in found)
    assert COMMENTS_HEADING.startswith("<!--")


def _pdf_with_two_annotations(first: bytes, second: bytes) -> bytes:
    """A one-page PDF with two annotations, given as raw /Contents byte strings."""
    from tests.fixtures.documents import make_pdf

    def esc(b: bytes) -> bytes:
        return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    base = make_pdf(["Seitentext."])
    marker = b"/Type /Page "
    assert marker in base
    n = base.count(b" obj\n") + 1
    with_ref = base.replace(
        marker, f"/Type /Page /Annots [{n} 0 R {n + 1} 0 R] ".encode(), 1
    )
    tail = b""
    for offset, contents in ((0, first), (1, second)):
        tail += (
            f"\n{n + offset} 0 obj\n".encode()
            + b"<< /Type /Annot /Subtype /Text /Rect [10 10 30 30] /T (Pruefer) /Contents ("
            + esc(contents)
            + b") >>\nendobj\n"
        )
    return with_ref.replace(b"xref\n", tail + b"xref\n", 1)


def test_a_truncated_utf16_annotation_does_not_cost_the_others(tmp_path):
    """Observed on real correspondence: 'utf-16-le codec can't decode byte 0xa0
    ... truncated data'. pdfplumber's page.annots decodes every value as UTF-8
    then UTF-16 and raises when both fail, so one malformed string lost every
    annotation on the page - and the enclosing try lost the whole document's.

    id: ADR-0006
    """
    from email_to_disk.convert.pdf import _annotation_texts

    truncated = b"\xfe\xff" + "Ein Hinweis".encode("utf-16-be") + b"\xa0"
    intact = b"\xfe\xff" + "Zweiter Hinweis".encode("utf-16-be")

    pdf = tmp_path / "reviewed.pdf"
    pdf.write_bytes(_pdf_with_two_annotations(truncated, intact))

    found = _annotation_texts(pdf, pdf.name)

    assert any("Zweiter Hinweis" in t for t in found), found
    # The damaged one keeps its readable part rather than being discarded.
    assert any("Ein Hinweis" in t for t in found), found


def test_pdf_text_strings_decode_by_their_byte_order_mark():
    """id: ADR-0006"""
    from email_to_disk.convert.pdf import _decode_pdf_text

    assert _decode_pdf_text(b"\xfe\xff" + "Ein".encode("utf-16-be")) == "Ein"
    assert _decode_pdf_text(b"\xff\xfe" + "Ein".encode("utf-16-le")) == "Ein"
    assert _decode_pdf_text(b"plain ascii") == "plain ascii"
    assert _decode_pdf_text(b"caf\xe9") == "café"  # PDFDocEncoding ~ latin-1
    assert _decode_pdf_text("already a str") == "already a str"
    assert _decode_pdf_text(None) == ""


def test_decoding_a_damaged_string_never_raises():
    """id: ADR-0006"""
    from email_to_disk.convert.pdf import _decode_pdf_text

    assert _decode_pdf_text(b"\xfe\xff\x00E\xa0")  # odd trailing byte
    assert _decode_pdf_text(b"\xff\xfe\x00")


def test_a_pdf_without_annotations_is_unchanged(tmp_path):
    """id: ADR-0006"""
    from tests.fixtures.documents import make_text_pdf
    from email_to_disk.convert.pdf import _with_comments

    pdf = tmp_path / "plain.pdf"
    pdf.write_bytes(make_text_pdf("Just body text."))

    assert _with_comments("Just body text.", pdf, pdf.name) == "Just body text."


def test_unreadable_annotations_never_break_extraction(tmp_path):
    """id: ADR-0006"""
    from email_to_disk.convert.pdf import _with_comments

    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4\ntruncated")

    # The page text still matters even when the annotations cannot be read.
    assert (
        _with_comments("recovered page text", broken, broken.name)
        == "recovered page text"
    )


def _attach_annots(base: bytes, annots: list[bytes]) -> bytes:
    """Reference extra annotation objects from the first page. xref is left
    stale on purpose: pdfminer still walks the objects, and the existing
    comment fixtures already splice this way."""
    import re

    nums = [int(n) for n in re.findall(rb"(\d+) 0 obj", base)]
    start = max(nums) + 1
    refs = " ".join(f"{start + i} 0 R" for i in range(len(annots)))
    # `/Type /Page` is a prefix of `/Type /Pages`; only the page object gets Annots.
    if b"/Type /Page " in base:
        with_ref = base.replace(
            b"/Type /Page ", f"/Type /Page /Annots [{refs}] ".encode(), 1
        )
    elif b"/Type /Page\n" in base:
        with_ref = base.replace(
            b"/Type /Page\n", f"/Type /Page /Annots [{refs}]\n".encode(), 1
        )
    else:
        raise AssertionError("no page object to attach annotations to")
    tail = b"".join(
        f"\n{start + i} 0 obj\n".encode() + body + b"\nendobj\n"
        for i, body in enumerate(annots)
    )
    return with_ref.replace(b"xref\n", tail + b"xref\n", 1)


def _highlight(
    quads: str, comment: str, author: str = "Reviewer", subtype: str = "Highlight"
) -> bytes:
    xs = [float(v) for v in quads.split()][0::2]
    ys = [float(v) for v in quads.split()][1::2]
    rect = f"{min(xs)} {min(ys)} {max(xs)} {max(ys)}"
    return (
        f"<< /Type /Annot /Subtype /{subtype} /Rect [{rect}] "
        f"/QuadPoints [{quads}] /T ({author}) /Contents ({comment}) >>"
    ).encode("latin-1")


def _top_and_bottom_page() -> bytes:
    """HEADLINE at the top of a letter page, FOOTNOTE near the bottom.

    The two tokens are the fixture that catches a flipped axis: PDF y grows
    up, pdfplumber's top grows down, and swapping them quotes the wrong word.
    """
    from tests.fixtures.documents import make_pdf

    return make_pdf(["HEADLINE\n" + ("\n" * 56) + "FOOTNOTE"])


def test_a_highlight_quotes_the_marked_text_not_the_other_end_of_the_page(tmp_path):
    """A comment without its sentence is a verdict with the subject removed.
    The first fixture is a highlight near the top and another near the bottom,
    because a flipped coordinate system is confidently wrong.

    id: ADR-0006
    """
    from email_to_disk.convert.pdf import _annotation_texts

    # Measured against this fixture: HEADLINE at PDF y ~748–758, FOOTNOTE ~64–74.
    top = _highlight("50 747 101 747 101 759 50 759", "top comment")
    bottom = _highlight("50 63 106 63 106 75 50 75", "bottom comment")
    pdf = tmp_path / "reviewed.pdf"
    pdf.write_bytes(_attach_annots(_top_and_bottom_page(), [top, bottom]))

    found = _annotation_texts(pdf, pdf.name)
    top_line = next(t for t in found if "top comment" in t)
    bottom_line = next(t for t in found if "bottom comment" in t)

    assert "HEADLINE" in top_line and "FOOTNOTE" not in top_line, found
    assert "FOOTNOTE" in bottom_line and "HEADLINE" not in bottom_line, found
    assert top_line.startswith('> "HEADLINE"')
    assert bottom_line.startswith('> "FOOTNOTE"')

    from email_to_disk.convert.pdf import COMMENTS_HEADING, _with_comments

    sidecar = _with_comments("Body of the letter.", pdf, pdf.name)
    assert COMMENTS_HEADING in sidecar
    assert '> "HEADLINE"' in sidecar
    assert '> "FOOTNOTE"' in sidecar


def test_a_sticky_note_is_not_given_the_nearest_paragraph(tmp_path):
    """A /Text annotation marks a point. Quoting nearby words would present a
    guess as the author's intent.

    id: ADR-0006
    """
    from email_to_disk.convert.pdf import _annotation_texts

    pdf = tmp_path / "reviewed.pdf"
    pdf.write_bytes(_pdf_with_annotation("HEADLINE payment due", "Frist beachten!"))

    found = _annotation_texts(pdf, pdf.name)
    assert found and "Frist beachten!" in found[0]
    assert "HEADLINE" not in found[0]
    assert not found[0].startswith(">")


def test_an_underline_quotes_the_marked_text_too(tmp_path):
    """id: ADR-0006"""
    from email_to_disk.convert.pdf import _annotation_texts

    annot = _highlight(
        "50 747 101 747 101 759 50 759", "unterstrichen", subtype="Underline"
    )
    pdf = tmp_path / "reviewed.pdf"
    pdf.write_bytes(_attach_annots(_top_and_bottom_page(), [annot]))

    found = _annotation_texts(pdf, pdf.name)
    assert found and "unterstrichen" in found[0]
    assert "HEADLINE" in found[0]
    assert "FOOTNOTE" not in found[0]


def test_a_highlight_on_a_scan_has_a_page_and_no_quoted_anchor(tmp_path):
    """OCR text has no geometry here. The comment is still recovered.

    id: ADR-0006
    """
    from tests.fixtures.documents import make_scanned_pdf
    from email_to_disk.convert.pdf import _annotation_texts

    annot = _highlight("50 1700 200 1700 200 1740 50 1740", "scan comment")
    pdf = tmp_path / "scanned.pdf"
    pdf.write_bytes(_attach_annots(make_scanned_pdf("SECRET scanned words"), [annot]))

    found = _annotation_texts(pdf, pdf.name)
    assert found and "scan comment" in found[0]
    assert "SECRET" not in found[0]
    assert not found[0].startswith(">")


def test_only_narrows_conversion_to_the_named_suffixes(tmp_path):
    """--force with --only is the cheap path for a format-specific improvement:
    redoing every attachment to pick up a PDF-only change re-runs OCR over the
    whole archive for nothing.

    id: ADR-0006
    """
    unit_dir = tmp_path / "2024-01-05" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "a.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "b.txt").write_text("plain text", encoding="utf-8")

    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(tmp_path)}
    )
    history = run_extraction(settings, only=["pdf"])

    assert history.total_found == 1
    assert [Path(r.source_path).name for r in history.records] == ["a.pdf"]


def test_only_accepts_a_suffix_with_or_without_its_dot(tmp_path):
    """id: ADR-0006"""
    unit_dir = tmp_path / "2024-01-05" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "a.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "b.txt").write_text("plain text", encoding="utf-8")

    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(tmp_path)}
    )
    assert run_extraction(settings, only=[".pdf"]).total_found == 1
    assert run_extraction(settings, only=["PDF"]).total_found == 1


def test_convert_command_passes_only_through_from_the_cli(tmp_path):
    """Regression guard: --only existed on run_extraction and on the standalone
    convert-pdfs entry point, but was never wired to `corpus convert`,
    so the documented flag failed with 'unrecognized arguments'.

    id: ADR-0006
    """
    from email_to_disk.cli import build_parser, run_convert

    parser = build_parser()
    args = parser.parse_args(["convert", "--only", "pdf", "--dir", str(tmp_path)])
    assert args.only == ["pdf"]

    unit_dir = tmp_path / "2024-01-05" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "a.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "b.txt").write_text("plain text", encoding="utf-8")

    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(tmp_path)}
    )
    run_convert(settings, args)

    # Observed on the archive, not through `stats`: since bug 52, `stats` reads
    # every attachment on disk rather than the last run, so it is no longer the
    # place a restriction on one run shows up.
    assert (unit_dir / "a.pdf.md").exists()
    assert not (unit_dir / "b.txt.md").exists()
    assert set(read_manifest(unit_dir)) == {"a.pdf.md"}


def test_threads_command_is_registered_with_its_json_flag():
    """Both --json commands are registered from one loop; a regression there
    would silently drop the flag from one of them.

    id: ADR-0006
    """
    from email_to_disk.cli import COMMANDS_BY_NAME, build_parser

    assert "threads" in COMMANDS_BY_NAME
    parser = build_parser()
    assert parser.parse_args(["threads", "--json"]).json is True
    assert parser.parse_args(["report", "--json"]).json is True
    assert parser.parse_args(["threads"]).json is False


def test_reextracting_identical_text_leaves_the_sidecar_untouched(tmp_path):
    """A rewrite would refresh the sidecar's mtime and destroy the only cheap
    signal for "this message's inputs actually changed", which is what
    summarize --redo-changed-sources keys on.

    id: ADR-0006
    """
    unit_dir = tmp_path / "2024-01-05" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "note.txt").write_text("unchanging content", encoding="utf-8")

    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(tmp_path)}
    )
    run_extraction(settings)
    sidecar = unit_dir / "note.txt.md"
    assert sidecar.exists()
    before = sidecar.stat().st_mtime_ns

    time.sleep(0.02)
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(tmp_path), "force": True}
    )
    run_extraction(settings)

    assert sidecar.stat().st_mtime_ns == before, "identical text must not be rewritten"


def test_changed_extraction_does_rewrite_the_sidecar(tmp_path):
    """id: ADR-0006"""
    unit_dir = tmp_path / "2024-01-05" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    source = unit_dir / "note.txt"
    source.write_text("first content", encoding="utf-8")

    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(tmp_path), "force": True}
    )
    run_extraction(settings)
    sidecar = unit_dir / "note.txt.md"
    before = sidecar.stat().st_mtime_ns

    time.sleep(0.02)
    source.write_text("second content, genuinely different", encoding="utf-8")
    run_extraction(settings)

    assert sidecar.stat().st_mtime_ns != before
    assert "second content" in sidecar.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Parallel conversion
# ---------------------------------------------------------------------------
#
# Every attachment is independent and the expensive part (Tesseract, Poppler)
# runs in a subprocess, so worker threads wait on those rather than contending
# for the GIL. The property that must survive is determinism: two runs over the
# same mailbox produce the same records, in the same order, whatever order
# workers finish in - and each `.sidecars.json` is keyed and sorted by filename,
# so nor can a manifest row land against the wrong file.


def _mailbox_with_attachments(root: Path, count: int) -> Path:
    for index in range(count):
        unit_dir = root / "2024-01" / f"msg_{index:03d}"
        unit_dir.mkdir(parents=True)
        (unit_dir / f"note_{index:03d}.txt").write_text(
            f"content number {index}", encoding="utf-8"
        )
    return root


def _history_fingerprint(history) -> list[tuple]:
    return [
        (Path(r.source_path).name, r.status, r.extractor, r.error_message)
        for r in history.records
    ]


def _mailbox_with_mixed_outcomes(root: Path, count: int) -> Path:
    """Half convertible, half broken - so a record attached to the wrong file
    is visible. With uniform outcomes a misalignment is undetectable, because
    every record says the same thing."""
    for index in range(count):
        unit_dir = root / "2024-01" / f"msg_{index:03d}"
        unit_dir.mkdir(parents=True)
        if index % 2:
            (unit_dir / f"note_{index:03d}.txt").symlink_to(
                unit_dir / "never_existed.txt"
            )
        else:
            (unit_dir / f"note_{index:03d}.txt").write_text(
                f"content number {index}", encoding="utf-8"
            )
    return root


def test_each_record_describes_its_own_file_under_concurrency(tmp_path):
    """The real hazard of a worker pool: results collected in completion order
    and zipped back against the input list, so every record after the first
    reordering describes a different attachment than it names. Uniform test
    data hides it; alternating outcomes do not.

    id: ADR-0006
    """
    root = _mailbox_with_mixed_outcomes(tmp_path, 12)

    history = run_extraction(
        PipelineSettings.resolve(
            config_file=None,
            env={},
            overrides={"output_dir": str(root), "extraction.workers": 4},
        )
    )

    assert len(history.records) == 12
    for record in history.records:
        index = int(Path(record.source_path).stem.split("_")[1])
        expected = "failed" if index % 2 else "converted"
        assert record.status == expected, (
            f"{Path(record.source_path).name} recorded as {record.status}, expected {expected}"
        )


def test_parallel_conversion_produces_the_same_records_as_sequential(tmp_path):
    """Records are collected into a dict and read back in discovery order, never
    in completion order.

    The invariant survived retiring `conversion_history.json` (bug 52) - what
    moved is where it is observed. It is now the order of the in-memory records
    this run returns; there is no file to diff, and `stats` reads the archive
    rather than the last run.

    id: ADR-0006
    """
    sequential_root = _mailbox_with_attachments(tmp_path / "seq", 12)
    parallel_root = _mailbox_with_attachments(tmp_path / "par", 12)

    sequential = run_extraction(
        PipelineSettings.resolve(
            config_file=None, env={}, overrides={"output_dir": str(sequential_root)}
        )
    )
    parallel = run_extraction(
        PipelineSettings.resolve(
            config_file=None,
            env={},
            overrides={"output_dir": str(parallel_root), "extraction.workers": 4},
        )
    )

    assert _history_fingerprint(parallel) == _history_fingerprint(sequential)
    assert (parallel.converted, parallel.failed, parallel.skipped) == (
        sequential.converted,
        sequential.failed,
        sequential.skipped,
    )


def test_parallel_conversion_is_deterministic_across_runs(tmp_path):
    """id: ADR-0006"""
    first_root = _mailbox_with_attachments(tmp_path / "one", 12)
    second_root = _mailbox_with_attachments(tmp_path / "two", 12)

    def convert(root: Path):
        return run_extraction(
            PipelineSettings.resolve(
                config_file=None,
                env={},
                overrides={"output_dir": str(root), "extraction.workers": 4},
            )
        )

    assert _history_fingerprint(convert(first_root)) == _history_fingerprint(
        convert(second_root)
    )


def test_parallel_conversion_writes_every_sidecar(tmp_path):
    """id: ADR-0006"""
    root = _mailbox_with_attachments(tmp_path, 12)

    run_extraction(
        PipelineSettings.resolve(
            config_file=None,
            env={},
            overrides={"output_dir": str(root), "extraction.workers": 4},
        )
    )

    sidecars = sorted(p.name for p in root.rglob("*.txt.md"))
    assert len(sidecars) == 12
    for index in range(12):
        sidecar = root / "2024-01" / f"msg_{index:03d}" / f"note_{index:03d}.txt.md"
        assert f"content number {index}" in sidecar.read_text(encoding="utf-8")


def test_one_failing_attachment_does_not_take_down_the_pool(tmp_path):
    """id: ADR-0006"""
    root = _mailbox_with_attachments(tmp_path, 6)
    broken = root / "2024-01" / "msg_broken"
    broken.mkdir(parents=True)
    (broken / "gone.txt").symlink_to(broken / "never_existed.txt")

    history = run_extraction(
        PipelineSettings.resolve(
            config_file=None,
            env={},
            overrides={"output_dir": str(root), "extraction.workers": 4},
        )
    )

    assert history.converted == 6
    assert history.failed == 1
    assert any("Broken symlink" in (r.error_message or "") for r in history.records)


def test_workers_below_one_is_refused_rather_than_silently_serialised():
    """id: ADR-0006"""
    from email_to_disk.settings import parse_worker_count

    with pytest.raises(ValueError, match="must be >= 1"):
        parse_worker_count(0, name="extraction.workers")
    with pytest.raises(ValueError, match="must be >= 1"):
        parse_worker_count(-4, name="extraction.workers")


def test_workers_auto_resolves_to_a_capped_positive_count():
    """id: ADR-0006"""
    from email_to_disk.settings import parse_worker_count

    resolved = parse_worker_count("auto")
    assert 1 <= resolved <= 4, (
        "auto must stay modest: memory and external processes bind first"
    )


# ---------------------------------------------------------------------------
# Sidecar provenance (feature 2)
# ---------------------------------------------------------------------------


def test_extraction_records_which_files_it_wrote(tmp_path, box):
    """id: ADR-0006"""
    (box / "report.pdf").write_bytes(make_text_pdf())
    (box / "notes.txt").write_bytes(make_txt("Notes"))

    run_extraction(make_settings(tmp_path))
    recorded = read_manifest(box)

    assert set(recorded) == {"report.pdf.md", "notes.txt.md"}
    assert recorded["report.pdf.md"].source_file == "report.pdf"
    assert recorded["report.pdf.md"].extractor == "pdf"
    assert recorded["notes.txt.md"].generated_at


def test_a_second_run_records_the_sidecars_it_skipped(tmp_path, box):
    """The migration path, and the reason skips are recorded at all: one
    `convert` over an archive written before this feature ends up with a
    complete record without re-extracting a single document.

    id: ADR-0006
    """
    (box / "report.pdf").write_bytes(make_text_pdf())
    run_extraction(make_settings(tmp_path))
    (box / provenance.SIDECAR_MANIFEST_NAME).unlink()

    run_extraction(make_settings(tmp_path))

    assert set(read_manifest(box)) == {"report.pdf.md"}


def test_a_failed_conversion_records_the_attempt_and_why(tmp_path, box):
    """It has no sidecar to carry provenance, and the archive-wide file that
    used to carry the reason is retired (bug 52) - so the row is keyed by the
    name the attempt meant to write, in the folder it happened in.

    A row is not a claim that the name is ours: nothing was written under it,
    which is what `written_sidecars` enforces for every classifier.

    id: ADR-0006
    """
    (box / "corrupt.pdf").write_bytes(make_corrupt_pdf())

    run_extraction(make_settings(tmp_path))
    recorded = read_manifest(box)["corrupt.pdf.md"]

    assert recorded.status == "failed"
    assert recorded.source_file == "corrupt.pdf"
    assert recorded.error_message
    assert provenance.written_sidecars(box) == {}


def test_a_fixed_conversion_overwrites_the_failure_it_recorded(tmp_path, box):
    """The reason must not outlive the failure: `merged_manifest` already
    replaces a row for the same name, which is why a failed row is safe to
    write in the first place.

    id: ADR-0006
    """
    (box / "corrupt.pdf").write_bytes(make_corrupt_pdf())
    run_extraction(make_settings(tmp_path))
    assert read_manifest(box)["corrupt.pdf.md"].status == "failed"

    (box / "corrupt.pdf").write_bytes(make_text_pdf("Now readable MARKER-0001"))
    run_extraction(make_settings(tmp_path))

    recorded = read_manifest(box)["corrupt.pdf.md"]
    assert recorded.status == "converted"
    assert recorded.error_message == ""
    assert set(provenance.written_sidecars(box)) == {"corrupt.pdf.md"}


def test_the_page_count_is_recorded_when_the_extractor_measured_one(
    tmp_path, box, mock_pdf_ocr
):
    """The third thing only `conversion_history.json` held. OCR counts the pages
    it rendered; the text-layer path measures none and leaves it unrecorded
    rather than estimating one.

    id: ADR-0006
    """
    mock_pdf_ocr(["Scanned page one MARKER-0001", "Scanned page two MARKER-0002"])
    (box / "scan.pdf").write_bytes(make_scanned_pdf("Scanned MARKER-0001"))
    (box / "report.pdf").write_bytes(make_text_pdf())

    run_extraction(make_settings(tmp_path))
    recorded = read_manifest(box)

    assert recorded["scan.pdf.md"].page_count == 2
    assert recorded["report.pdf.md"].page_count is None


def test_the_manifest_is_not_itself_an_attachment(tmp_path, box):
    """It sits in the folder extraction walks, so if it were discoverable the
    stage would try to convert its own bookkeeping.

    id: ADR-0006
    """
    (box / "notes.txt").write_bytes(make_txt("Notes"))
    run_extraction(make_settings(tmp_path))

    history = run_extraction(make_settings(tmp_path))

    assert history.total_found == 1
    assert all(
        Path(r.source_path).name != provenance.SIDECAR_MANIFEST_NAME
        for r in history.records
    )


def test_ocr_provenance_is_recorded_rather_than_re_derived(tmp_path, box, mock_pdf_ocr):
    """`report` scanned each sidecar's text for <!-- Page N (OCR) --> markers to
    answer this. The extractor knew outright; now it says so.

    id: ADR-0006
    """
    mock_pdf_ocr(["Scanned MARKER-0001"])
    (box / "scan.pdf").write_bytes(make_scanned_pdf("Scanned MARKER-0001"))

    run_extraction(make_settings(tmp_path))

    assert read_manifest(box)["scan.pdf.md"].used_ocr is True


def test_a_backfill_run_does_not_stamp_an_ocr_sidecar_as_text_layer(
    tmp_path, box, mock_pdf_ocr
):
    """Bug 53. Recording skips is what lets one `convert` backfill an existing
    archive - but a skip runs no extractor, so `result.used_ocr` is the
    dataclass default and means "not measured". Writing it as False asserted a
    negative nothing had checked, and because a recorded value suppresses the
    marker scan downstream, it *hid* the evidence that said otherwise. Measured
    on the owner's archive: 7 of 11 sidecars carried OCR markers and all 11 were
    recorded as text-layer.

    id: ADR-0006
    """
    mock_pdf_ocr(["Scanned MARKER-0001"])
    (box / "scan.pdf").write_bytes(make_scanned_pdf("Scanned MARKER-0001"))
    run_extraction(make_settings(tmp_path))
    # As if the sidecar had been converted before manifests existed: the file is
    # there, nothing records why, and the next run can only skip it.
    (box / provenance.SIDECAR_MANIFEST_NAME).unlink()

    run_extraction(make_settings(tmp_path))

    assert read_manifest(box)["scan.pdf.md"].used_ocr is True


def test_a_skipped_text_layer_sidecar_is_still_recorded_as_text_layer(tmp_path, box):
    """The other half: deriving from the sidecar must not invent OCR either.

    id: ADR-0006
    """
    (box / "report.pdf").write_bytes(make_text_pdf())
    run_extraction(make_settings(tmp_path))
    (box / provenance.SIDECAR_MANIFEST_NAME).unlink()

    run_extraction(make_settings(tmp_path))

    assert read_manifest(box)["report.pdf.md"].used_ocr is False


def test_a_sidecar_whose_attachment_is_gone_is_still_known_to_be_ours(tmp_path):
    """The case no name rule can reach: with the attachment deleted, nothing in
    the folder shows that `report.pdf.md` holds extracted text. It stays an
    input either way here - what the record changes is that we *know* it is one
    rather than concluding it from the absence of a matching name.

    id: ADR-0006
    """
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    (unit_dir / "report.pdf").write_bytes(make_text_pdf())
    run_extraction(make_settings(tmp_path))
    (unit_dir / "report.pdf").unlink()

    siblings = {p.name for p in unit_dir.iterdir()}
    assert read_manifest(unit_dir).get("report.pdf.md") is not None
    assert (
        is_generated_markdown("report.pdf.md", siblings, (), read_manifest(unit_dir))
        is False
    )


def test_an_archive_with_no_manifest_is_classified_exactly_as_before(tmp_path):
    """An empty record must not become evidence. Everything converted before
    this feature has none, and those folders have to keep working.

    id: ADR-0006
    """
    siblings = {"report.pdf", "report.pdf.md"}

    assert is_generated_markdown("report.pdf.md", siblings, (), {}) is False
    assert is_generated_markdown("unit_summary.md", siblings, (), {}) is True
    # The name render wrote before feature 29. Both are ours by construction.
    assert is_generated_markdown("email_summary.md", siblings, (), {}) is True


# ---------------------------------------------------------------------------
# Conversion must not write over a document the unit brought in
# ---------------------------------------------------------------------------
#
# `sidecar_path_for(report.pdf)` is `report.pdf.md`, and a user can perfectly
# well have attached or imported a file of that name. Neither the skip path nor
# the write path used to consult the acquisition record before claiming it, so
# `convert --force` - the documented remedy for two other bugs - ran
# `atomic_write_text` over the user's own bytes. It is the only path in this
# codebase that could destroy them.


def _unit_recording(root: Path, documents: list[str]) -> Path:
    """A unit folder whose ``unit_metadata.json`` lists ``documents``."""
    unit_dir = root / "2024-01" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"uid": 42, "kind": "document", "documents": documents}),
        encoding="utf-8",
    )
    return unit_dir


def test_convert_file_refuses_a_sidecar_name_the_unit_recorded_as_a_document(tmp_path):
    """id: ADR-0006"""
    unit_dir = _unit_recording(tmp_path, ["report.pdf", "report.pdf.md"])
    (unit_dir / "report.pdf").write_bytes(make_text_pdf())
    users_file = unit_dir / "report.pdf.md"
    users_file.write_text("Notes the user wrote themselves.", encoding="utf-8")
    before = users_file.read_bytes()

    status, sidecar, result = convert_file(
        unit_dir / "report.pdf", make_settings(tmp_path), overwrite=True
    )

    assert status == "failed"
    assert users_file.read_bytes() == before
    assert "report.pdf.md" in result.error_message
    # A failure records no provenance, so nothing claims the user's file as ours.
    assert read_manifest(unit_dir) == {}


def test_force_conversion_leaves_a_recorded_document_of_that_name_alone(tmp_path):
    """id: ADR-0006"""
    unit_dir = _unit_recording(tmp_path, ["report.pdf", "report.pdf.md"])
    (unit_dir / "report.pdf").write_bytes(make_text_pdf())
    users_file = unit_dir / "report.pdf.md"
    users_file.write_text("Notes the user wrote themselves.", encoding="utf-8")
    before = users_file.read_bytes()

    history = run_extraction(make_settings(tmp_path, force=True))

    assert users_file.read_bytes() == before
    assert history.failed == 1
    assert history.converted == 0
    assert "report.pdf.md" not in read_manifest(unit_dir)


def test_a_recorded_document_is_not_read_as_the_legacy_sidecar_of_an_attachment(
    tmp_path,
):
    """The false manifest row that made the data loss reachable: `report.md` is
    the user's document, but it also *looks* like the pre-fix sidecar name for
    `report.pdf`, so convert skipped the PDF and recorded the user's file as its
    output - after which `--force` was entitled to drop it as superseded.

    id: ADR-0006
    """
    unit_dir = _unit_recording(tmp_path, ["report.pdf", "report.md"])
    (unit_dir / "report.pdf").write_bytes(make_text_pdf())
    users_file = unit_dir / "report.md"
    users_file.write_text("Notes the user wrote themselves.", encoding="utf-8")

    assert ArchiveStorage.existing_sidecar_for(unit_dir / "report.pdf") is None

    history = run_extraction(make_settings(tmp_path))

    assert history.converted == 1
    assert history.skipped == 0
    assert (unit_dir / "report.pdf.md").read_text(encoding="utf-8").strip()
    assert users_file.read_text(encoding="utf-8") == "Notes the user wrote themselves."
    recorded = read_manifest(unit_dir)
    assert "report.md" not in recorded
    assert recorded["report.pdf.md"].source_file == "report.pdf"


def test_a_progress_line_names_a_file_by_its_path_in_the_archive(tmp_path):
    """The owner's rule: a file inside the archive is named relative to
    --archive-dir, whole. `Scan.pdf` does not say which of three messages is
    being scanned, `<unit>/Scan.pdf` does not say which account or day, and an
    absolute path puts the home directory into every pasted log.

    id: ADR-0006
    """
    from email_to_disk.convert.base import display_path, shown_as

    settings = make_settings(tmp_path)
    scan = (
        tmp_path
        / "work"
        / "INBOX"
        / "2021-08-11"
        / "2021-08-11_1258_Auftrag_11"
        / "Scan.pdf"
    )
    outside = Path("/elsewhere/Scan.pdf")

    assert display_path(scan, settings) == (
        "work/INBOX/2021-08-11/2021-08-11_1258_Auftrag_11/Scan.pdf"
    )
    assert display_path(outside, settings) == "/elsewhere/Scan.pdf"
    # A temporary copy is named as its container says, and only while it says so.
    with shown_as(outside, "work/INBOX/x/Unterlagen.zip/Scan.pdf"):
        assert display_path(outside, settings) == "work/INBOX/x/Unterlagen.zip/Scan.pdf"
    assert display_path(outside, settings) == "/elsewhere/Scan.pdf"
