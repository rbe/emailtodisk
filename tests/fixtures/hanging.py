"""Programs that never answer, for the tests of the time limits of ``convert``.

Each one answers ``-v``. For a file it replaces itself with ``sleep``, so ending
the program ends all of it.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

#: Far above every limit that a test sets, and short enough not to outlive a run.
HANGS_SECONDS = 20


def hanging(folder: Path, *names: str) -> Path:
    """Write programs of these names that hang, and answer the folder."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        program = folder / name
        program.write_text(
            f'#!/bin/sh\n[ "$1" = -v ] && exit 0\nexec sleep {HANGS_SECONDS}\n',
            encoding="utf-8",
        )
        program.chmod(0o755)
    return folder


def first_on_path(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """Programs are looked up in ``folder`` before the folders of this machine."""
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
