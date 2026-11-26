"""A path inside the archive is printed relative to it, whatever the command."""

from __future__ import annotations

import os
from pathlib import Path

from email_to_disk.archive.display import shown_path


def test_a_file_in_the_archive_is_shown_from_its_root(tmp_path):
    """id: ADR-0004"""
    archive = tmp_path / "Archive"
    image = (
        archive
        / "work"
        / "INBOX"
        / "2018-12-12"
        / "2018-12-12_0110_Welcome_38"
        / "video.jpg"
    )
    image.parent.mkdir(parents=True)
    image.write_bytes(b"")

    assert (
        shown_path(image, archive)
        == "work/INBOX/2018-12-12/2018-12-12_0110_Welcome_38/video.jpg"
    )


def test_a_relative_archive_root_matches_an_absolute_path(tmp_path, monkeypatch):
    """id: ADR-0004"""
    monkeypatch.chdir(tmp_path)
    unit = tmp_path / "Archive" / "2024-01-02" / "2024-01-02_0900_Note_i1"
    unit.mkdir(parents=True)

    assert shown_path(unit, "./Archive") == "2024-01-02/2024-01-02_0900_Note_i1"
    assert shown_path("Archive/2024-01-02", Path("Archive").absolute()) == "2024-01-02"


def test_the_root_itself_is_a_dot(tmp_path):
    """id: ADR-0004"""
    assert shown_path(tmp_path, tmp_path) == "."


def test_an_archive_reached_through_a_symlink(tmp_path):
    """id: ADR-0004"""
    real = tmp_path / "real"
    (real / "2024-01-02").mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)

    assert shown_path(real / "2024-01-02", link) == "2024-01-02"
    assert shown_path(link / "2024-01-02", real) == "2024-01-02"


def test_a_broken_symlink_is_named_as_the_entry_not_its_target(tmp_path):
    """id: ADR-0004"""
    unit = tmp_path / "2024-01-02" / "2024-01-02_0900_Note_i1"
    unit.mkdir(parents=True)
    dangling = unit / "scan.pdf"
    os.symlink(tmp_path / "elsewhere" / "gone.pdf", dangling)

    assert (
        shown_path(dangling, tmp_path) == "2024-01-02/2024-01-02_0900_Note_i1/scan.pdf"
    )


def test_a_path_outside_the_archive_is_returned_as_given(tmp_path):
    """id: ADR-0004"""
    archive = tmp_path / "Archive"
    archive.mkdir()

    assert shown_path("~/Downloads/export", archive) == "~/Downloads/export"
    assert shown_path(tmp_path / "other" / "x.pdf", archive) == str(
        tmp_path / "other" / "x.pdf"
    )
