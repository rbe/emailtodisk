"""What `convert` prints while it works.

A line is printed when a file is *done*. A long OCR therefore left the
previous file's line on screen, and a ZIP holding one scan printed
"Converted (OCR)" as if the archive itself had been scanned. The owner read
both as a hang on the ZIP.

Every line names a file inside the archive by its path relative to
--archive-dir, whole: the owner saw the same attachment named absolutely, as
`<unit>/<file>`, and bare, from one line to the next. An OCR is announced by a
header naming the file once; its result follows as an indented continuation
rather than repeating the long path.

No Tesseract here: the converters below announce their OCR as the image and
PDF converters do, and the real ones read through a fake `pytesseract`.
"""

from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from email_to_disk.convert import driver, orientation, sidecar
from email_to_disk.convert import pdf as pdf_module
from email_to_disk.convert.base import ConversionResult, Converter, announce_ocr
from email_to_disk.convert.driver import run_extraction
from email_to_disk.convert.image import ImageConverter
from email_to_disk.convert.pdf import PdfConverter
from email_to_disk.convert.plain import PlainTextConverter
from email_to_disk.convert.registry import ConverterRegistry
from email_to_disk.convert.sidecar import _duration, convert_file
from email_to_disk.convert.zipped import ZipConverter
from tests.fixtures.documents import make_mixed_pdf, make_text_pdf

#: The owner's own example: a unit three folders below the archive root.
UNIT = "account/folder/2018-12-12/2018-12-12_0110_Ihr_persönliches_Willkommensvideo_von_Baby_Smile_38"
NOTHING_READ = "OCR executed but no readable text was detected"


class Slow(Converter):
    name = "slow"
    suffixes = (".slow",)

    def __init__(
        self, seconds: float, *, used_ocr: bool = False, ok: bool = True
    ) -> None:
        self.seconds = seconds
        self.used_ocr = used_ocr
        self.ok = ok

    def to_markdown(self, path, settings):
        time.sleep(self.seconds)
        if not self.ok:
            return ConversionResult.failure(self.name, "nothing readable")
        return ConversionResult.success(
            "read slowly", self.name, used_ocr=self.used_ocr
        )


class Scan(Converter):
    """Answers as the PDF converter's OCR fallback does, without announcing it."""

    name = "scan"
    suffixes = (".pdf",)

    def to_markdown(self, path, settings):
        text = path.read_text(encoding="utf-8")
        return ConversionResult.success(
            f"<!-- Page 1 (OCR) -->\n{text}", self.name, used_ocr=True
        )


class Ocr(Converter):
    """Announces its OCR as the image and PDF converters do, then answers as told."""

    name = "ocr"
    suffixes = (".jpg", ".pdf")

    def __init__(
        self, text: str = "", *, what: str = "image", seconds: float = 0.0
    ) -> None:
        self.text = text
        self.what = what
        self.seconds = seconds

    def to_markdown(self, path, settings):
        announce_ocr(path, settings, self.what)
        time.sleep(self.seconds)
        if not self.text:
            return ConversionResult.failure(self.name, NOTHING_READ, used_ocr=True)
        return ConversionResult.success(self.text, self.name, used_ocr=True)


class Tesseract:
    """Stands in for `pytesseract`: every image reads as ``text``. Never shells out."""

    def __init__(self, text: str) -> None:
        self.text = text

    def image_to_string(self, image, lang=None, timeout=0):
        return self.text


def registry(*extra: Converter) -> ConverterRegistry:
    found = ConverterRegistry()
    found.register(PlainTextConverter())
    for converter in extra:
        found.register(converter)
    found.register(ZipConverter(found))
    return found


@pytest.fixture
def unit(tmp_path: Path) -> Path:
    folder = tmp_path / UNIT
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def settings(tmp_path: Path, settings_for):
    """The archive is ``tmp_path``; ``unit`` lies three folders below it."""
    return settings_for(tmp_path)


def test_a_quick_file_prints_its_one_line_as_before(unit, settings, capsys):
    """id: ADR-0006"""
    note = unit / "notiz.txt"
    note.write_text("Bitte zahlen.", encoding="utf-8")

    convert_file(note, settings, registry())

    assert (
        capsys.readouterr().out
        == f" Converted (Direct): {UNIT}/notiz.txt -> notiz.txt.md\n"
    )


def test_a_slow_file_says_it_is_still_being_read_and_how_long_it_took(
    unit, settings, capsys, monkeypatch
):
    """id: ADR-0006"""
    monkeypatch.setattr(sidecar, "SLOW_NOTICE_SECONDS", 0.05)
    scan = unit / "scan.slow"
    scan.write_text("x", encoding="utf-8")

    convert_file(scan, settings, registry(Slow(0.18, used_ocr=True)))

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f" Still reading: {UNIT}/scan.slow (0 s so far)"
    assert lines[-1] == f" Converted (OCR): {UNIT}/scan.slow -> scan.slow.md in 0 s"
    assert all(
        line.startswith(f" Still reading: {UNIT}/scan.slow") for line in lines[:-1]
    )


def test_a_slow_failure_says_how_long_it_took_too(unit, settings, capsys, monkeypatch):
    """id: ADR-0006"""
    monkeypatch.setattr(sidecar, "SLOW_NOTICE_SECONDS", 0.05)
    scan = unit / "scan.slow"
    scan.write_text("x", encoding="utf-8")

    convert_file(scan, settings, registry(Slow(0.12, ok=False)))

    assert capsys.readouterr().out.splitlines()[-1] == (
        f"❌ Error converting [{UNIT}/scan.slow]: nothing readable in 0 s"
    )


def test_the_notice_stops_when_the_file_is_done(unit, settings, capsys, monkeypatch):
    """id: ADR-0006"""
    monkeypatch.setattr(sidecar, "SLOW_NOTICE_SECONDS", 0.05)
    scan = unit / "scan.slow"
    scan.write_text("x", encoding="utf-8")

    convert_file(scan, settings, registry(Slow(0.12)))
    printed = capsys.readouterr().out
    time.sleep(0.2)

    assert capsys.readouterr().out == ""
    assert printed.endswith("scan.slow.md in 0 s\n")


def test_a_zip_says_how_many_of_its_files_needed_ocr(unit, settings, capsys):
    """id: ADR-0006"""
    archive = unit / "Tiete.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("brief.txt", "Sehr geehrte Frau Schmidt")
        handle.writestr("scan1.pdf", "Seite eins")
        handle.writestr("scan2.pdf", "Seite zwei")

    convert_file(archive, settings, registry(Scan()))

    assert capsys.readouterr().out == (
        f" Converted (OCR in 2 of 3 files): {UNIT}/Tiete.zip -> Tiete.zip.md\n"
    )


def test_a_zip_with_no_scan_is_direct(unit, settings, capsys):
    """id: ADR-0006"""
    archive = unit / "Texte.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("brief.txt", "Sehr geehrte Frau Schmidt")

    convert_file(archive, settings, registry(Scan()))

    assert (
        capsys.readouterr().out
        == f" Converted (Direct): {UNIT}/Texte.zip -> Texte.zip.md\n"
    )


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [
        (0.4, "0 s"),
        (45.9, "45 s"),
        (60, "1 min 0 s"),
        (130, "2 min 10 s"),
        (3780, "1 h 3 min"),
    ],
)
def test_a_duration_reads_at_a_glance(seconds, shown):
    """id: ADR-0006"""
    assert _duration(seconds) == shown


# ---------------------------------------------------------------------------
# OCR: one header naming the file, the result under it
# ---------------------------------------------------------------------------


def test_ocr_names_its_file_once_and_its_result_continues_under_it(
    unit, settings, capsys
):
    """id: ADR-0006"""
    video = unit / "video.jpg"
    video.write_bytes(b"jpeg")

    convert_file(video, settings, registry(Ocr("Willkommen")))

    assert capsys.readouterr().out == (
        f"🔍 Running OCR on image: {UNIT}/video.jpg...\n"
        "   👍 Converted (OCR) to video.jpg.md\n"
    )


def test_ocr_that_reads_nothing_says_so_under_its_header(unit, settings, capsys):
    """id: ADR-0006"""
    video = unit / "video.jpg"
    video.write_bytes(b"jpeg")

    convert_file(video, settings, registry(Ocr("")))

    assert capsys.readouterr().out == (
        f"🔍 Running OCR on image: {UNIT}/video.jpg...\n   ❌ {NOTHING_READ}\n"
    )


def test_with_several_workers_a_failure_under_a_header_names_its_file(
    unit, tmp_path, settings_for, capsys
):
    """Another file's lines can come between a header and its result, and a
    failure is the one continuation that names no file of its own.

    id: ADR-0006
    """
    settings = settings_for(tmp_path, **{"extraction.workers": 2})
    video = unit / "video.jpg"
    video.write_bytes(b"jpeg")
    photo = unit / "foto.jpg"
    photo.write_bytes(b"jpeg")

    convert_file(video, settings, registry(Ocr("")))
    convert_file(photo, settings, registry(Ocr("Willkommen")))

    assert capsys.readouterr().out.splitlines() == [
        f"🔍 Running OCR on image: {UNIT}/video.jpg...",
        f"   ❌ video.jpg: {NOTHING_READ}",
        f"🔍 Running OCR on image: {UNIT}/foto.jpg...",
        "   👍 Converted (OCR) to foto.jpg.md",
    ]


@pytest.mark.parametrize(
    ("read", "result"),
    [
        ("Willkommen bei Baby Smile", "   👍 Converted (OCR) to video.jpg.md"),
        ("  ", f"   ❌ {NOTHING_READ}"),
    ],
)
def test_the_image_converter_prints_the_owners_two_lines(
    unit, tmp_path, settings_for, capsys, monkeypatch, read, result
):
    """id: ADR-0006"""
    monkeypatch.setattr(orientation, "pytesseract", Tesseract(read))
    video = unit / "video.jpg"
    Image.new("RGB", (40, 20), color="white").save(video, format="JPEG")
    settings = settings_for(tmp_path, **{"extraction.ocr_auto_rotate": False})

    convert_file(video, settings, registry(ImageConverter()))

    assert capsys.readouterr().out.splitlines() == [
        f"🔍 Running OCR on image: {UNIT}/video.jpg...",
        result,
    ]


def test_a_header_printed_for_the_file_decides_the_continuation_not_used_ocr(
    unit, tmp_path, settings_for, capsys, monkeypatch
):
    """A text layer with one scanned page OCR then reads nothing on: the
    header was printed, and `used_ocr` is False. The result belongs under it.

    id: ADR-0006
    """
    monkeypatch.setattr(orientation, "pytesseract", Tesseract(""))
    monkeypatch.setattr(
        pdf_module,
        "convert_from_path",
        lambda _path, first_page=None, last_page=None, timeout=None: [
            Image.new("RGB", (40, 20), "white")
        ],
    )
    letter = unit / "brief.pdf"
    letter.write_bytes(make_mixed_pdf(["Sehr geehrte Frau Schmidt", None]))
    settings = settings_for(tmp_path, **{"extraction.ocr_auto_rotate": False})

    status, _, result = convert_file(letter, settings, registry(PdfConverter()))

    assert status == "converted" and result.used_ocr is False
    assert capsys.readouterr().out == (
        f"🔍 Running OCR on 1 page(s) with no text layer: {UNIT}/brief.pdf...\n"
        "   👍 Converted (Direct) to brief.pdf.md\n"
    )


def test_a_slow_ocr_says_how_long_it_took_under_its_header(
    unit, settings, capsys, monkeypatch
):
    """id: ADR-0006"""
    monkeypatch.setattr(sidecar, "SLOW_NOTICE_SECONDS", 0.05)
    video = unit / "video.jpg"
    video.write_bytes(b"jpeg")

    convert_file(video, settings, registry(Ocr("Willkommen", seconds=0.12)))

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"🔍 Running OCR on image: {UNIT}/video.jpg..."
    assert lines[1] == f" Still reading: {UNIT}/video.jpg (0 s so far)"
    assert lines[-1] == "   👍 Converted (OCR) to video.jpg.md in 0 s"


def test_an_unchanged_result_continues_under_its_header(unit, settings, capsys):
    """id: ADR-0006"""
    video = unit / "video.jpg"
    video.write_bytes(b"jpeg")
    convert_file(video, settings, registry(Ocr("Willkommen")))
    capsys.readouterr()

    convert_file(video, settings, registry(Ocr("Willkommen")), overwrite=True)

    assert capsys.readouterr().out.splitlines()[-1] == (
        "   👍 Unchanged: video.jpg.md (re-extracted, same text)"
    )


def test_a_sidecar_that_cannot_be_written_says_so_under_its_header(
    unit, settings, capsys, monkeypatch
):
    """id: ADR-0006"""

    def full(_path, _text):
        raise OSError("No space left on device")

    monkeypatch.setattr(sidecar, "atomic_write_text", full)
    video = unit / "video.jpg"
    video.write_bytes(b"jpeg")

    convert_file(video, settings, registry(Ocr("Willkommen")))

    assert capsys.readouterr().out.splitlines()[-1] == (
        "   ❌ Could not write video.jpg.md: No space left on device"
    )


# ---------------------------------------------------------------------------
# ZIP members: named through the ZIP's own place in the archive
# ---------------------------------------------------------------------------


def test_a_zip_whose_member_was_scanned_prints_its_own_line_top_level(
    unit, settings, capsys
):
    """The member's header names the member; no header named the ZIP, so the
    ZIP's line is not a continuation, though `used_ocr` is set.

    id: ADR-0006
    """
    archive = unit / "Unterlagen.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("Brief.txt", "Sehr geehrte Frau Schmidt")
        handle.writestr("Scan.pdf", "gescannt")

    scanned = Ocr("gescannt", what="scanned PDF")

    status, _, result = convert_file(archive, settings, registry(scanned))

    assert status == "converted" and result.used_ocr is True
    assert capsys.readouterr().out == (
        f"🔍 Running OCR on scanned PDF: {UNIT}/Unterlagen.zip/Scan.pdf...\n"
        f" Converted (OCR in 1 of 2 files): {UNIT}/Unterlagen.zip -> Unterlagen.zip.md\n"
    )


def test_a_member_of_a_nested_zip_is_named_through_every_zip(unit, settings, capsys):
    """id: ADR-0006"""
    inner = unit / "inner.zip"
    with zipfile.ZipFile(inner, "w") as handle:
        handle.writestr("Scan.pdf", "gescannt")
    archive = unit / "Unterlagen.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.write(inner, "inner.zip")
    inner.unlink()

    convert_file(archive, settings, registry(Ocr("gescannt", what="scanned PDF")))

    assert capsys.readouterr().out.splitlines()[0] == (
        f"🔍 Running OCR on scanned PDF: {UNIT}/Unterlagen.zip/inner.zip/Scan.pdf..."
    )


def test_what_a_zip_could_not_read_is_named_under_its_path_in_the_archive(
    unit, settings, capsys
):
    """id: ADR-0006"""
    archive = unit / "Unterlagen.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("Brief.txt", "Sehr geehrte Frau Schmidt")
        handle.writestr("daten.bin", b"\x00")

    convert_file(archive, settings, registry())

    assert capsys.readouterr().out.splitlines()[0] == (
        f" ⚠️  {UNIT}/Unterlagen.zip: 1 of 2 files inside not read"
        " - daten.bin: no extractor for .bin"
    )


# ---------------------------------------------------------------------------
# The rest of a run: converter warnings, manifests, the verbose summary
# ---------------------------------------------------------------------------


def test_a_pdf_warning_names_the_file_by_its_path_in_the_archive(
    unit, settings, capsys, monkeypatch
):
    """id: ADR-0006"""

    def unreadable(_path):
        raise ValueError("damaged page tree")

    monkeypatch.setattr(pdf_module, "_pages_without_text_layer", unreadable)
    letter = unit / "text.pdf"
    letter.write_bytes(make_text_pdf())

    convert_file(letter, settings, registry(PdfConverter()))

    assert capsys.readouterr().out.splitlines()[0] == (
        f"⚠️ Could not check {UNIT}/text.pdf for pages without a text layer"
        " (damaged page tree); keeping the text layer as it is."
    )


def unit_with_metadata(unit: Path) -> Path:
    (unit / "unit_metadata.json").write_text(
        json.dumps({"kind": "mail"}), encoding="utf-8"
    )
    return unit


def test_a_run_never_prints_where_the_archive_is_on_this_machine(
    unit, tmp_path, settings_for, capsys
):
    """Verbose, with a failure among the files: the one list that used to
    print absolute paths.

    id: ADR-0006
    """
    unit_with_metadata(unit)
    (unit / "notiz.txt").write_text("Bitte zahlen.", encoding="utf-8")
    (unit / "kaputt.slow").write_text("x", encoding="utf-8")

    run_extraction(
        settings_for(tmp_path, verbose=True), registry=registry(Slow(0, ok=False))
    )

    out = capsys.readouterr().out
    assert f"❌ Error converting [{UNIT}/kaputt.slow]: nothing readable\n" in out
    assert f" Converted (Direct): {UNIT}/notiz.txt -> notiz.txt.md\n" in out
    assert f"  ❌ {UNIT}/kaputt.slow\n     Reason: nothing readable\n" in out
    assert str(tmp_path) not in out


def test_a_manifest_that_cannot_be_written_names_its_folder_in_the_archive(
    unit, tmp_path, settings_for, capsys, monkeypatch
):
    """id: ADR-0006"""

    def read_only(path, _text):
        raise OSError("Read-only file system")

    unit_with_metadata(unit)
    (unit / "notiz.txt").write_text("Bitte zahlen.", encoding="utf-8")
    monkeypatch.setattr(driver, "atomic_write_text", read_only)

    run_extraction(settings_for(tmp_path), registry=registry())

    assert (
        f"⚠️  Could not record sidecar provenance in {UNIT}: Read-only file system\n"
    ) in capsys.readouterr().out
