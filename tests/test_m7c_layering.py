"""Model-free, network-free commands do not load the IMAP module (audit L9, bug 112).

``threads`` and ``duplicates`` read ``email.eml`` files already on disk. They
used to import through ``acquire/mail_exporter.py``, a facade that loads
``acquire/imap.py`` and with it ``imaplib``. What they need lives in
``acquire/mime.py``, which opens no connection. A fresh interpreter is the only
place this shows: pytest itself may have imported ``imaplib`` already.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

_PROBE = (
    "import importlib, sys\n"
    "importlib.import_module({module!r})\n"
    "loaded = sorted(m for m in ('imaplib', 'playwright', 'email_to_disk.acquire.imap') if m in sys.modules)\n"
    "print(','.join(loaded))\n"
)


@pytest.mark.parametrize(
    "module",
    [
        "email_to_disk.analysis.threads",
        "email_to_disk.acquire.duplicates",
        "email_to_disk.acquire.mime",
        # The command line itself: `import-imap` imports its exporter when it runs.
        "email_to_disk.cli",
    ],
)
def test_reading_mail_on_disk_does_not_load_imaplib(module, tmp_path):
    """id: ADR-0003"""
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(module=module)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "", f"{module} loaded {result.stdout.strip()}"


def test_the_moved_names_are_still_importable_from_the_facade_and_imap():
    """Other callers import these through ``mail_exporter`` or ``imap``; both keep working.

    id: ADR-0003
    """
    from email_to_disk.acquire import imap, mail_exporter, mime

    for name in (
        "MESSAGE_POLICY",
        "extract_threading_headers",
        "collect_body",
        "html_to_text",
    ):
        assert getattr(mail_exporter, name) is getattr(mime, name)
    for name in ("attachments_digest", "folder_attachments_digest"):
        assert getattr(imap, name) is getattr(mime, name)
        assert getattr(mail_exporter, name) is getattr(mime, name)


def test_folder_attachments_digest_reads_the_eml_when_nothing_is_recorded(tmp_path):
    """id: ADR-0003"""
    import email

    from email_to_disk.acquire.mime import (
        MESSAGE_POLICY,
        attachments_digest,
        folder_attachments_digest,
    )

    eml = (
        b"From: a@example.invalid\r\nTo: b@example.invalid\r\nSubject: x\r\n"
        b"MIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=B\r\n\r\n"
        b"--B\r\nContent-Type: text/plain\r\n\r\nbody\r\n"
        b"--B\r\nContent-Type: application/octet-stream\r\n"
        b"Content-Disposition: attachment; filename=a.bin\r\n\r\npayload\r\n--B--\r\n"
    )
    folder = Path(tmp_path)
    (folder / "email.eml").write_bytes(eml)
    expected = attachments_digest(email.message_from_bytes(eml, policy=MESSAGE_POLICY))

    assert expected
    assert folder_attachments_digest(folder, {}) == expected
    assert (
        folder_attachments_digest(folder, {"attachments_digest": "recorded"})
        == "recorded"
    )
    assert folder_attachments_digest(tmp_path / "missing", {}) == ""


def test_archive_storage_imports_no_package_above_archive():
    """``archive/storage.py`` names no module of ``analysis``, ``convert`` or another layer above it.

    It used to import ``convert.registry`` inside a function for the default
    suffix set (audit L9, bug 112). A caller now passes the suffixes.

    id: ADR-0003
    """
    import ast

    from email_to_disk.archive import storage

    tree = ast.parse(Path(storage.__file__).read_text(encoding="utf-8"))
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }

    assert (
        sorted(
            name
            for name in imported
            if name.startswith("email_to_disk.")
            and not name.startswith("email_to_disk.archive")
        )
        == []
    )


_CONVERTER_PROBE = (
    "import sys\n"
    "import email_to_disk.cli\n"
    "heavy = ('markitdown', 'pytesseract', 'pdf2image', 'pandas', 'email_to_disk.convert.driver')\n"
    "print(','.join(sorted(m for m in heavy if m in sys.modules)))\n"
)


def test_the_command_line_loads_no_converter_library_at_start(tmp_path):
    """``corpus query`` or ``corpus serve`` do not pay for MarkItDown and Tesseract.

    Importing them took about 0.46 s of the 0.74 s that ``email_to_disk.cli``
    took to import. ``convert``, ``stats`` and the imports load them when they run.

    id: ADR-0003
    """
    result = subprocess.run(
        [sys.executable, "-c", _CONVERTER_PROBE],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "", (
        f"email_to_disk.cli loaded {result.stdout.strip()}"
    )


def test_the_convert_package_still_offers_its_public_names():
    """``from email_to_disk.convert import X`` works for each name in ``__all__``.

    id: ADR-0003
    """
    import email_to_disk.convert as convert
    from email_to_disk.convert import driver, registry

    for name in convert.__all__:
        assert getattr(convert, name) is not None
    assert convert.run_extraction is driver.run_extraction
    assert convert.default_registry is registry.default_registry
    with pytest.raises(AttributeError):
        convert.not_a_name  # noqa: B018
