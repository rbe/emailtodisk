"""A chat's attachment reference copies only a file inside its own export (RC14).

The reference is whatever a stranger's chat line wrote: ``<attached: ../../x>``,
an absolute path, or an ordinary name that is a symlink to somewhere else. Each
was joined to the export's folder and copied into the unit, where `convert`
reads it and `summarize` hands it to the model - a file from anywhere on the
machine, filed as if the chat had carried it. A reference is now copied only
when it resolves, `..` and symlinks followed, to a regular file inside the
export's folder; anything else is refused, counted and reported, and the line
that made it stays in the body as written, since the body is what the
conversation fingerprint digests.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)

SECRET = b"not part of any chat"

REFUSED_LINE = (
    "referenced file(s) point outside the export (an absolute path, a '..' or a "
    "symlink) and were not copied."
)


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "box")


@pytest.fixture
def secret(tmp_path) -> Path:
    """A file beside the exports folder, two levels above any export in it."""
    path = tmp_path / "secret.txt"
    path.write_bytes(SECRET)
    return path


def whatsapp(directory: Path, *references: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    lines = [
        f"[12.03.2024, 09:{minute:02d}:00] Anna: <attached: {reference}>"
        for minute, reference in enumerate(references)
    ]
    (directory / "_chat.txt").write_text("\n".join(lines), encoding="utf-8")
    return directory


def telegram(directory: Path, *hrefs: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    messages = "".join(
        f'<div class="message default clearfix" id="message{100 + minute}"><div class="body">'
        f'<div class="pull_right date details" title="12.03.2024 09:{minute:02d}:00 UTC+01:00">x</div>'
        f'<div class="from_name">Anna</div>'
        f'<a class="photo_wrap" href="{href}">Photo</a>'
        f"</div></div>"
        for minute, href in enumerate(hrefs)
    )
    (directory / "messages.html").write_text(
        f"<html><body>{messages}</body></html>", encoding="utf-8"
    )
    return directory


def the_unit(tmp_path) -> Path:
    [unit_dir] = ArchiveStorage(tmp_path / "box").list_unit_dirs()
    return unit_dir


def files_in(unit_dir: Path) -> set[str]:
    return {p.name for p in unit_dir.iterdir()} - {
        BODY_FILENAME,
        UNIT_METADATA_FILENAME,
    }


def documents(unit_dir: Path) -> list[str]:
    return json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))[
        "documents"
    ]


def holds_the_secret(unit_dir: Path) -> bool:
    return any(p.is_file() and p.read_bytes() == SECRET for p in unit_dir.iterdir())


# ---------------------------------------------------------------------------
# WhatsApp: what a chat line names
# ---------------------------------------------------------------------------


class TestAWhatsAppReferenceOutsideTheExport:
    def test_a_dotdot_escape_is_refused_and_reported(
        self, tmp_path, settings, secret, capsys
    ):
        """id: ADR-0005"""
        source = whatsapp(tmp_path / "exports" / "chat", "../../secret.txt")
        assert (source / "../../secret.txt").resolve() == secret.resolve()

        report = run_chat_import(settings, source)

        unit_dir = the_unit(tmp_path)
        assert not holds_the_secret(unit_dir)
        assert files_in(unit_dir) == set()
        assert documents(unit_dir) == [BODY_FILENAME]
        assert report.media_copied == 0
        assert report.media_refused == ["../../secret.txt"]
        assert report.media_missing == []
        assert f"  1 {REFUSED_LINE}" in capsys.readouterr().out

    def test_the_line_stays_in_the_body_as_written(self, tmp_path, settings, secret):
        """id: ADR-0005"""
        source = whatsapp(tmp_path / "exports" / "chat", "../../secret.txt")

        run_chat_import(settings, source)

        body = (the_unit(tmp_path) / BODY_FILENAME).read_text(encoding="utf-8")
        assert "<attached: ../../secret.txt>" in body

    def test_an_absolute_path_is_refused(self, tmp_path, settings, secret, capsys):
        """id: ADR-0005"""
        source = whatsapp(tmp_path / "exports" / "chat", str(secret))

        report = run_chat_import(settings, source)

        unit_dir = the_unit(tmp_path)
        assert not holds_the_secret(unit_dir)
        assert files_in(unit_dir) == set()
        assert report.media_refused == [str(secret)]
        assert report.media_copied == 0
        assert f"  1 {REFUSED_LINE}" in capsys.readouterr().out

    def test_a_symlink_in_the_export_pointing_outside_is_refused(
        self, tmp_path, settings, secret
    ):
        """id: ADR-0005"""
        source = whatsapp(tmp_path / "exports" / "chat", "IMG-0001.jpg")
        (source / "IMG-0001.jpg").symlink_to(secret)

        report = run_chat_import(settings, source)

        unit_dir = the_unit(tmp_path)
        assert not holds_the_secret(unit_dir)
        assert files_in(unit_dir) == set()
        assert report.media_refused == ["IMG-0001.jpg"]
        assert report.media_copied == 0

    def test_a_dotdot_escape_from_a_chat_file_given_directly_is_refused(
        self, tmp_path, settings, secret
    ):
        """``--from .../_chat.txt``: the export's folder is the file's parent.

        id: ADR-0005
        """
        source = whatsapp(
            tmp_path / "exports" / "chat", "../../secret.txt", "IMG-0001.jpg"
        )
        (source / "IMG-0001.jpg").write_bytes(b"\xff\xd8\xff")

        report = run_chat_import(settings, source / "_chat.txt")

        unit_dir = the_unit(tmp_path)
        assert not holds_the_secret(unit_dir)
        assert files_in(unit_dir) == {"IMG-0001.jpg"}
        assert report.media_refused == ["../../secret.txt"]
        assert report.media_copied == 1

    def test_refused_and_missing_are_counted_apart(
        self, tmp_path, settings, secret, capsys
    ):
        """id: ADR-0005"""
        source = whatsapp(
            tmp_path / "exports" / "chat", "../../secret.txt", "fehlt.jpg"
        )

        report = run_chat_import(settings, source)

        assert report.media_refused == ["../../secret.txt"]
        assert report.media_missing == ["fehlt.jpg"]
        out = capsys.readouterr().out
        assert (
            "  1 referenced file(s) were not in the export and could not be copied."
            in out
        )
        assert f"  1 {REFUSED_LINE}" in out


class TestAReferenceNothingCanOpen:
    def test_a_nul_byte_or_an_overlong_name_is_missing_not_a_crash(
        self, tmp_path, settings
    ):
        """``resolve`` raises on a NUL byte and ``is_file`` on a name past the
        file system's limit; either would have ended the whole import.

        id: ADR-0005
        """
        nul, overlong = "IMG\x00.jpg", "x" * 300 + ".jpg"
        source = whatsapp(tmp_path / "exports" / "chat", nul, overlong)

        report = run_chat_import(settings, source)

        assert report.imported == 1
        assert report.media_missing == [nul, overlong]
        assert report.media_refused == []


class TestAWhatsAppReferenceInsideTheExport:
    def test_an_ordinary_attachment_is_still_copied(self, tmp_path, settings, capsys):
        """id: ADR-0005"""
        source = whatsapp(tmp_path / "exports" / "chat", "IMG-0001.jpg")
        (source / "IMG-0001.jpg").write_bytes(b"\xff\xd8\xff")

        report = run_chat_import(settings, source)

        unit_dir = the_unit(tmp_path)
        assert files_in(unit_dir) == {"IMG-0001.jpg"}
        assert documents(unit_dir) == [BODY_FILENAME, "IMG-0001.jpg"]
        assert report.media_copied == 1
        assert report.media_refused == []
        assert REFUSED_LINE not in capsys.readouterr().out

    def test_one_in_a_subfolder_is_copied(self, tmp_path, settings):
        """id: ADR-0005"""
        source = whatsapp(tmp_path / "exports" / "chat", "Media/IMG-0002.jpg")
        (source / "Media").mkdir()
        (source / "Media" / "IMG-0002.jpg").write_bytes(b"\xff\xd8\xff")

        report = run_chat_import(settings, source)

        assert files_in(the_unit(tmp_path)) == {"IMG-0002.jpg"}
        assert report.media_copied == 1
        assert report.media_refused == []

    def test_a_dotdot_that_stays_inside_is_copied(self, tmp_path, settings):
        """id: ADR-0005"""
        source = whatsapp(tmp_path / "exports" / "chat", "Media/../IMG-0003.jpg")
        (source / "Media").mkdir()
        (source / "IMG-0003.jpg").write_bytes(b"\xff\xd8\xff")

        report = run_chat_import(settings, source)

        assert files_in(the_unit(tmp_path)) == {"IMG-0003.jpg"}
        assert report.media_refused == []

    def test_a_symlink_to_a_file_inside_the_export_is_copied(self, tmp_path, settings):
        """id: ADR-0005"""
        source = whatsapp(tmp_path / "exports" / "chat", "IMG-0004.jpg")
        (source / "Media").mkdir()
        (source / "Media" / "real.jpg").write_bytes(b"\xff\xd8\xff")
        (source / "IMG-0004.jpg").symlink_to(source / "Media" / "real.jpg")

        report = run_chat_import(settings, source)

        unit_dir = the_unit(tmp_path)
        assert files_in(unit_dir) == {"IMG-0004.jpg"}
        assert not (unit_dir / "IMG-0004.jpg").is_symlink()
        assert report.media_refused == []

    def test_an_export_reached_through_a_symlinked_folder_still_copies(
        self, tmp_path, settings
    ):
        """The export's own folder is resolved too, or every reference in an
        export opened through a link would look like it lies outside.

        id: ADR-0005
        """
        real = whatsapp(tmp_path / "exports" / "chat", "IMG-0001.jpg")
        (real / "IMG-0001.jpg").write_bytes(b"\xff\xd8\xff")
        linked = tmp_path / "linked-chat"
        linked.symlink_to(real, target_is_directory=True)

        report = run_chat_import(settings, linked)

        assert report.media_copied == 1
        assert report.media_refused == []


# ---------------------------------------------------------------------------
# Telegram: what an exported page links to
# ---------------------------------------------------------------------------


class TestATelegramLink:
    def test_a_dotdot_escape_behind_a_media_prefix_is_refused(
        self, tmp_path, settings, secret, capsys
    ):
        """The parser keeps a link that starts ``files/``; that says nothing
        about where the rest of it goes.

        id: ADR-0005
        """
        source = telegram(tmp_path / "exports" / "Anna", "files/../../../secret.txt")
        # A real export has the folder; without it the kernel stops at "files".
        (source / "files").mkdir()
        assert (source / "files/../../../secret.txt").resolve() == secret.resolve()

        report = run_chat_import(settings, source)

        unit_dir = the_unit(tmp_path)
        assert not holds_the_secret(unit_dir)
        assert files_in(unit_dir) == set()
        assert report.media_refused == ["files/../../../secret.txt"]
        assert report.media_copied == 0
        assert f"  1 {REFUSED_LINE}" in capsys.readouterr().out

    def test_a_symlinked_media_file_pointing_outside_is_refused(
        self, tmp_path, settings, secret
    ):
        """id: ADR-0005"""
        source = telegram(tmp_path / "exports" / "Anna", "files/report.pdf")
        (source / "files").mkdir()
        (source / "files" / "report.pdf").symlink_to(secret)

        report = run_chat_import(settings, source)

        unit_dir = the_unit(tmp_path)
        assert not holds_the_secret(unit_dir)
        assert report.media_refused == ["files/report.pdf"]

    def test_an_exported_photo_is_still_copied(self, tmp_path, settings):
        """id: ADR-0005"""
        source = telegram(
            tmp_path / "exports" / "Anna", "photos/photo_1@12-03-2024_09-00-00.jpg"
        )
        (source / "photos").mkdir()
        (source / "photos" / "photo_1@12-03-2024_09-00-00.jpg").write_bytes(
            b"\xff\xd8\xff"
        )

        report = run_chat_import(settings, source)

        assert files_in(the_unit(tmp_path)) == {"photo_1@12-03-2024_09-00-00.jpg"}
        assert report.media_copied == 1
        assert report.media_refused == []
