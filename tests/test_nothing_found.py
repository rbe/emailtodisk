"""An attachment that holds no text is counted apart, and is read once.

The owner's archive held 653 photos and 4 scanned PDF files in which OCR read
no text, and 13 recordings with no speech. `convert` counted each as "Failed /
Empty Output", and every plain run ran OCR and the transcriber on them again,
with the same answer. Such a file is now "No Text Found": the folder's
manifest keeps the failed row and its reason, a plain run passes over it, and
only `--force` reads it again. A file that cannot be read stays a failure.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.archive.provenance import (
    NO_SPEECH,
    NO_TEXT_DETECTED,
    STATUS_NOTHING_FOUND,
    read_manifest,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.convert.base import ConversionResult, Converter
from email_to_disk.convert.driver import print_stats_summary, run_extraction
from email_to_disk.convert.registry import ConverterRegistry

UNIT = Path("2024-07") / "2024-07-01_0900_Fotos_6"


class Photo(Converter):
    """Reads a ``.jpg`` as the image converter does, and counts its calls."""

    name = "image"
    suffixes = (".jpg",)

    def __init__(self, reason: str) -> None:
        self.reason = reason
        self.calls = 0

    def to_markdown(self, path: Path, settings) -> ConversionResult:
        self.calls += 1
        return ConversionResult.failure(self.name, self.reason, used_ocr=True)


def registry(converter: Converter) -> ConverterRegistry:
    found = ConverterRegistry()
    found.register(converter)
    return found


@pytest.fixture
def photo(tmp_path: Path) -> Path:
    unit_dir = tmp_path / UNIT
    unit_dir.mkdir(parents=True)
    path = unit_dir / "foto.jpg"
    path.write_bytes(b"\xff\xd8\xff\xe0 not read here")
    return path


def test_a_file_with_no_text_is_counted_apart_from_the_failures(
    tmp_path, photo, settings_for
):
    """id: ADR-0006"""
    history = run_extraction(settings_for(tmp_path), registry(Photo(NO_TEXT_DETECTED)))

    assert (history.failed, history.nothing_found) == (0, 1)
    assert history.records[0].status == STATUS_NOTHING_FOUND
    row = read_manifest(photo.parent)["foto.jpg.md"]
    assert (row.status, row.error_message, row.used_ocr) == (
        "failed",
        NO_TEXT_DETECTED,
        True,
    )
    assert not (photo.parent / "foto.jpg.md").exists()


def test_a_plain_run_does_not_read_a_file_with_no_text_again(
    tmp_path, photo, settings_for
):
    """id: ADR-0006"""
    converter = Photo(NO_TEXT_DETECTED)
    run_extraction(settings_for(tmp_path), registry(converter))

    history = run_extraction(settings_for(tmp_path), registry(converter))

    assert converter.calls == 1
    assert (history.failed, history.nothing_found) == (0, 1)
    assert history.counts_by_extractor()["image"]["ocr"] == 1


def test_retry_failed_does_not_read_a_file_with_no_text_again(
    tmp_path, photo, settings_for
):
    """id: ADR-0006"""
    converter = Photo(NO_SPEECH)
    run_extraction(settings_for(tmp_path), registry(converter))

    run_extraction(settings_for(tmp_path, retry_failed=True), registry(converter))

    assert converter.calls == 1


def test_force_reads_a_file_with_no_text_again(tmp_path, photo, settings_for):
    """id: ADR-0006"""
    converter = Photo(NO_TEXT_DETECTED)
    run_extraction(settings_for(tmp_path), registry(converter))

    run_extraction(settings_for(tmp_path, force=True), registry(converter))

    assert converter.calls == 2


def test_a_file_that_cannot_be_read_stays_failed_and_is_read_again(
    tmp_path, photo, settings_for
):
    """id: ADR-0006"""
    converter = Photo("OCR Error: cannot identify image file")
    run_extraction(settings_for(tmp_path), registry(converter))

    history = run_extraction(settings_for(tmp_path), registry(converter))

    assert converter.calls == 2
    assert (history.failed, history.nothing_found) == (1, 0)


def test_stats_reads_no_text_found_from_the_archive(tmp_path, photo, settings_for):
    """id: ADR-0006"""
    run_extraction(settings_for(tmp_path), registry(Photo(NO_TEXT_DETECTED)))

    history = ArchiveStorage(tmp_path).load_history({".jpg"})

    assert (history.total_found, history.failed, history.nothing_found) == (1, 0, 1)
    assert history.records[0].error_message == NO_TEXT_DETECTED


def test_the_summary_prints_no_text_found_by_suffix(
    tmp_path, photo, settings_for, capsys
):
    """id: ADR-0006"""
    run_extraction(settings_for(tmp_path), registry(Photo(NO_TEXT_DETECTED)))
    storage = ArchiveStorage(tmp_path)
    capsys.readouterr()

    print_stats_summary(storage.load_history({".jpg"}), storage=storage, verbose=True)

    out = capsys.readouterr().out
    assert " Failed / Empty Output    : 0\n" in out
    assert " No Text Found            : 1 (.jpg 1)\n" in out
    assert "   image      0 converted, 0 skipped, 0 failed, 1 no text, 1 via OCR" in out
    assert f"  ∅ {UNIT.as_posix()}/foto.jpg\n     Reason: {NO_TEXT_DETECTED}" in out
