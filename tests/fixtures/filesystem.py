"""What the file system a test runs on does with a name's case.

Most of the suite runs on Linux, where names are case-sensitive. The owner runs
it on macOS, where APFS and HFS+ as macOS formats them fold case: ``anna`` and
``Anna`` are one directory. A test whose expectation depends on that asks here
instead of assuming the first.
"""

from __future__ import annotations

from pathlib import Path


def folds_case(directory: Path) -> bool:
    """Whether the file system holding ``directory`` treats two names differing only in case as one.

    Probes with a file of its own and removes it, so ``directory`` is left as
    it was. Ask it of a test's ``tmp_path``, not of an archive whose listing the
    test then compares.
    """
    directory.mkdir(parents=True, exist_ok=True)
    probe = directory / ".case-probe-Aa"
    probe.write_bytes(b"")
    try:
        return (directory / ".CASE-PROBE-aA").exists()
    finally:
        probe.unlink()
