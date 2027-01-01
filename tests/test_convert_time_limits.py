"""A program that hangs on one file costs ``convert`` that file, and not the run.

The programs are real processes that hang (``tests/fixtures/hanging.py``), and
each test shortens the limit that it is about.
"""

from __future__ import annotations

from pathlib import Path
import time

from PIL import Image
import pytest

from email_to_disk.archive.provenance import read_manifest
from email_to_disk.convert import limits, orientation
from email_to_disk.convert import pdf as pdf_module
from email_to_disk.convert.driver import run_extraction
from email_to_disk.convert.limits import Deadline, ToolTimeout
from email_to_disk.convert.speech import state
from tests.fixtures import speech as fake
from tests.fixtures.documents import make_mixed_pdf
from tests.fixtures.hanging import HANGS_SECONDS, first_on_path, hanging

UNIT = "2026-03-01_0900_Unterlagen_1"


@pytest.fixture
def unit(tmp_path) -> Path:
    folder = tmp_path / "archive" / UNIT
    folder.mkdir(parents=True)
    (folder / "unit_metadata.json").write_text('{"kind": "mail"}', encoding="utf-8")
    # Comes last, so it is converted only when the file before it did not stop the run.
    (folder / "zuletzt.txt").write_text("Bitte zahlen.", encoding="utf-8")
    return folder


@pytest.fixture
def convert(tmp_path, settings_for):
    """Convert the archive, and fail the test when a limit did not hold."""

    def run(**overrides):
        started = time.monotonic()
        history = run_extraction(settings_for(tmp_path / "archive", **overrides))
        assert time.monotonic() - started < HANGS_SECONDS
        return history

    return run


def assert_only_this_file_failed(unit: Path, name: str, reason: str) -> None:
    rows = read_manifest(unit)
    assert rows[f"{name}.md"].status == "failed"
    assert reason in rows[f"{name}.md"].error_message
    assert rows["zuletzt.txt.md"].status == "converted"


@pytest.fixture
def tesseract_hangs(tmp_path, monkeypatch):
    monkeypatch.setattr(orientation, "OCR_PAGE_SECONDS", 0.3)
    monkeypatch.setattr(
        "pytesseract.pytesseract.tesseract_cmd",
        str(hanging(tmp_path / "bin", "tesseract") / "tesseract"),
    )


def test_an_image_that_tesseract_hangs_on_fails_alone(unit, convert, tesseract_hangs):
    """id: ADR-0006"""
    Image.new("RGB", (40, 20), "white").save(unit / "foto.png")

    history = convert()

    assert (history.converted, history.failed) == (1, 1)
    assert_only_this_file_failed(
        unit, "foto.png", "Tesseract did not finish within its time limit"
    )


def test_after_three_pages_that_hang_the_rest_of_a_pdf_is_not_tried(
    unit, convert, tesseract_hangs, monkeypatch, capsys
):
    """id: ADR-0006"""
    tried = []
    read_page = pdf_module.read_page
    monkeypatch.setattr(
        pdf_module, "read_page", lambda *a, **k: tried.append(1) or read_page(*a, **k)
    )
    (unit / "brief.pdf").write_bytes(
        make_mixed_pdf(["Sehr geehrte Frau Schmidt", None, None, None, None, None])
    )

    convert()

    assert len(tried) == limits.MAX_TIMED_OUT_PAGES
    text = (unit / "brief.pdf.md").read_text(encoding="utf-8")
    assert "Sehr geehrte Frau Schmidt" in text
    for page in range(2, 7):
        assert f"<!-- Page {page} not read" in text
    assert "Tesseract did not finish within its time limit" in capsys.readouterr().out


@pytest.mark.parametrize("program", ["pdfinfo", "pdftoppm"])
def test_a_scanned_pdf_that_poppler_hangs_on_fails_alone(
    unit, convert, tmp_path, monkeypatch, program
):
    """id: ADR-0006"""
    monkeypatch.setattr(pdf_module, "POPPLER_PAGE_SECONDS", 0.3)
    first_on_path(monkeypatch, hanging(tmp_path / "bin", program))
    (unit / "scan.pdf").write_bytes(make_mixed_pdf([None, None]))

    history = convert()

    assert (history.converted, history.failed) == (1, 1)
    assert_only_this_file_failed(
        unit, "scan.pdf", "Poppler did not finish within its time limit"
    )


def test_a_page_count_that_hangs_is_asked_for_once_and_marks_every_page(
    unit, convert, tmp_path, monkeypatch
):
    """id: ADR-0006"""
    monkeypatch.setattr(pdf_module, "POPPLER_PAGE_SECONDS", 0.3)
    first_on_path(monkeypatch, hanging(tmp_path / "bin", "pdfinfo"))
    rasterised = []
    monkeypatch.setattr(
        pdf_module, "convert_from_path", lambda *a, **k: rasterised.append(a)
    )
    (unit / "brief.pdf").write_bytes(
        make_mixed_pdf(["Sehr geehrte Frau Schmidt", None, None])
    )

    convert()

    text = (unit / "brief.pdf.md").read_text(encoding="utf-8")
    assert "<!-- Page 2 not read" in text and "<!-- Page 3 not read" in text
    # It asks for the page count itself, and that question has no limit there.
    assert rasterised == []


def test_a_look_for_the_rotation_that_takes_too_long_keeps_the_text(monkeypatch):
    """id: ADR-0006"""

    class SlowToJudge:
        def image_to_string(self, image, lang=None, timeout=0):
            return "Sehr geehrte Frau Schmidt"

        def image_to_osd(self, image, output_type=None, timeout=0):
            return {"rotate": 90}

        def image_to_data(self, image, lang=None, output_type=None, timeout=0):
            raise RuntimeError("Tesseract process timeout")

    monkeypatch.setattr(orientation, "pytesseract", SlowToJudge())

    read = orientation.read_page(Image.new("RGB", (40, 20)), "deu")

    assert read == ("Sehr geehrte Frau Schmidt", 0)


@pytest.mark.parametrize(
    ("program", "limit", "reason"),
    [
        ("ffmpeg", "decoding_seconds", "ffmpeg did not finish in time"),
        ("whisper-cli", "transcription_seconds", "whisper.cpp did not finish in time"),
    ],
)
def test_a_recording_that_a_program_hangs_on_fails_alone(
    unit, convert, tmp_path, monkeypatch, program, limit, reason
):
    """id: ADR-0006"""
    engine = fake.install(tmp_path / "engine")
    engine.will_say(("Guten Morgen.", 0, 1000))
    monkeypatch.setattr(state, "which", engine.which)
    monkeypatch.setattr(limits, limit, lambda _length: 0.3)
    hanging(engine.bin, program)
    (unit / "note.ogg").write_bytes(b"OggS placeholder, never decoded")

    convert(**engine.settings())

    assert_only_this_file_failed(unit, "note.ogg", reason)
    # The next recording can be heard.
    assert state.ENGINE_LOCK.acquire(blocking=False)
    state.ENGINE_LOCK.release()


def test_the_limits_of_a_recording_grow_with_its_length():
    """id: ADR-0006"""
    assert limits.transcription_seconds(3600) > 3600
    assert limits.decoding_seconds(240) > limits.decoding_seconds(10)


def test_a_deadline_that_has_passed_starts_no_further_call():
    """id: ADR-0006"""
    assert 0 < Deadline("Tesseract", 60).remaining() <= 60
    with pytest.raises(ToolTimeout, match="Tesseract did not finish"):
        Deadline("Tesseract", 0).remaining()
