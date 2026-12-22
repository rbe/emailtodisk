"""The port and archive settings of ``make run``, the launcher, and the image."""

from __future__ import annotations

from pathlib import Path
import re

from email_to_disk.serve.bind import DEFAULT_PORT, IMAGE_PORT

PROJECT = Path(__file__).resolve().parents[1]


def _makefile_value(name: str) -> list[str]:
    text = (PROJECT / "Makefile").read_text(encoding="utf-8")
    return re.findall(rf"^{name}[ \t]*\??=[ \t]*(.*)$", text, re.MULTILINE)


def test_the_host_port_is_8447_and_the_port_in_the_image_is_the_default():
    """The Makefile sets no PORT, so container.mk publishes 8447 to 8443.

    id: ADR-0019
    """
    assert _makefile_value("PORT") == []
    assert _makefile_value("HOST_PORT") == [str(DEFAULT_PORT)]
    containerfile = (PROJECT / "Containerfile").read_text(encoding="utf-8")
    assert f"\nEXPOSE {IMAGE_PORT}\n" in containerfile


def test_make_run_mounts_an_archive_that_no_environment_variable_names():
    """``=`` and not ``?=``, so only the command line of make names a real archive.

    id: ADR-0019
    """
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    assert "\nARCHIVE_DIR = build/run-archive\n" in makefile
    assert "IMAP_OUTPUT_DIR" not in _makefile_value("RUN_ARGS")[0]
    assert ':/archive:Z"' in _makefile_value("RUN_ARGS")[0]


def test_make_run_publishes_on_loopback_whatever_the_environment_says():
    """``=`` and not ``?=``: an exported RUN_BIND does not open the archive.

    id: ADR-0019
    """
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    assert "\nRUN_BIND = 127.0.0.1\n" in makefile
