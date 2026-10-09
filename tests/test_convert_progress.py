"""What `convert` prints while it works.

A line is printed when a file is *done*. A long OCR therefore left the
previous file's line on screen, and a ZIP holding one scan printed
"Converted (OCR)" as if the archive itself had been scanned. The owner read
both as a hang on the ZIP.
"""

from __future__ import annotations

import time
import zipfile
from pathlib import Path

import pytest

from email_to_disk.convert import sidecar
from email_to_disk.convert.base import ConversionResult, Converter
from email_to_disk.convert.plain import PlainTextConverter
from email_to_disk.convert.registry import ConverterRegistry
from email_to_disk.convert.sidecar import _duration, convert_file
from email_to_disk.convert.zipped import ZipConverter


class Slow(Converter):
    name = "slow"
    suffixes = (".slow",)

    def __init__(self, seconds: float, *, used_ocr: bool = False, ok: bool = True) -> None:
        self.seconds = seconds
        self.used_ocr = used_ocr
        self.ok = ok

    def to_markdown(self, path, settings):
        time.sleep(self.seconds)
        if not self.ok:
            return ConversionResult.failure(self.name, "nothing readable")
        return ConversionResult.success("read slowly", self.name, used_ocr=self.used_ocr)


class Scan(Converter):
    """Answers as the PDF converter's OCR fallback does."""

    name = "scan"
    suffixes = (".pdf",)

    def to_markdown(self, path, settings):
        text = path.read_text(encoding="utf-8")
        return ConversionResult.success(f"<!-- Page 1 (OCR) -->\n{text}", self.name, used_ocr=True)


def registry(*extra: Converter) -> ConverterRegistry:
    found = ConverterRegistry()
    found.register(PlainTextConverter())
    for converter in extra:
        found.register(converter)
    found.register(ZipConverter(found))
    return found


@pytest.fixture
def unit(tmp_path: Path) -> Path:
    folder = tmp_path / "2024-01-05_0900_Unterlagen"
    folder.mkdir()
    return folder


def test_a_quick_file_prints_its_one_line_as_before(unit, settings_for, capsys):
    note = unit / "notiz.txt"
    note.write_text("Bitte zahlen.", encoding="utf-8")

    convert_file(note, settings_for(unit), registry())

    assert capsys.readouterr().out == " Converted (Direct): notiz.txt -> notiz.txt.md\n"


def test_a_slow_file_says_it_is_still_being_read_and_how_long_it_took(
    unit, settings_for, capsys, monkeypatch
):
    monkeypatch.setattr(sidecar, "SLOW_NOTICE_SECONDS", 0.05)
    scan = unit / "scan.slow"
    scan.write_text("x", encoding="utf-8")

    convert_file(scan, settings_for(unit), registry(Slow(0.18, used_ocr=True)))

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == " Still reading: scan.slow (0 s so far)"
    assert lines[-1] == " Converted (OCR): scan.slow -> scan.slow.md in 0 s"
    assert all(line.startswith(" Still reading: scan.slow") for line in lines[:-1])


def test_a_slow_failure_says_how_long_it_took_too(unit, settings_for, capsys, monkeypatch):
    monkeypatch.setattr(sidecar, "SLOW_NOTICE_SECONDS", 0.05)
    scan = unit / "scan.slow"
    scan.write_text("x", encoding="utf-8")

    convert_file(scan, settings_for(unit), registry(Slow(0.12, ok=False)))

    assert capsys.readouterr().out.splitlines()[-1].endswith(": nothing readable in 0 s")


def test_the_notice_stops_when_the_file_is_done(unit, settings_for, capsys, monkeypatch):
    monkeypatch.setattr(sidecar, "SLOW_NOTICE_SECONDS", 0.05)
    scan = unit / "scan.slow"
    scan.write_text("x", encoding="utf-8")

    convert_file(scan, settings_for(unit), registry(Slow(0.12)))
    printed = capsys.readouterr().out
    time.sleep(0.2)

    assert capsys.readouterr().out == ""
    assert printed.endswith("scan.slow.md in 0 s\n")


def test_a_zip_says_how_many_of_its_files_needed_ocr(unit, settings_for, capsys):
    archive = unit / "Tiete.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("brief.txt", "Sehr geehrte Frau Schmidt")
        handle.writestr("scan1.pdf", "Seite eins")
        handle.writestr("scan2.pdf", "Seite zwei")

    convert_file(archive, settings_for(unit), registry(Scan()))

    assert capsys.readouterr().out == (
        " Converted (OCR in 2 of 3 files): Tiete.zip -> Tiete.zip.md\n"
    )


def test_a_zip_with_no_scan_is_direct(unit, settings_for, capsys):
    archive = unit / "Texte.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("brief.txt", "Sehr geehrte Frau Schmidt")

    convert_file(archive, settings_for(unit), registry(Scan()))

    assert capsys.readouterr().out == " Converted (Direct): Texte.zip -> Texte.zip.md\n"


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [(0.4, "0 s"), (45.9, "45 s"), (60, "1 min 0 s"), (130, "2 min 10 s"), (3780, "1 h 3 min")],
)
def test_a_duration_reads_at_a_glance(seconds, shown):
    assert _duration(seconds) == shown
