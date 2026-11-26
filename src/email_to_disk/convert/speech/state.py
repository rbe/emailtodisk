"""What one ``convert`` run knows about its transcriber, and the two seams tests replace.

Converters are process-wide singletons with no run of their own, and the
workshop calls ``run_extraction`` again and again in one process. A plain
module cache would therefore go on saying "whisper-cli not found" after the
owner installed it. So everything remembered here belongs to one run, and
``run_extraction`` calls ``reset_checks()`` before it dispatches.

``which`` and ``runner`` are read at call time, so a test replaces them with
``monkeypatch.setattr(state, "which", ...)``.
"""

from __future__ import annotations

from collections.abc import Callable
import hashlib
from pathlib import Path
import shutil
import subprocess
import threading

#: Finds a program on PATH. Never a setting: a configurable binary would let
#: ``config.json`` name any executable as the transcriber.
which: Callable[[str], str | None] = shutil.which


def run_command(
    argv: list[str], timeout: float | None = None
) -> "subprocess.CompletedProcess[bytes]":
    """Run one command to its end, with no terminal and its output captured."""
    return subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        timeout=timeout,
    )


runner: Callable[..., "subprocess.CompletedProcess[bytes]"] = run_command

#: One transcription at a time: an engine brings its own threads and the GPU.
#: Other converters still run in parallel beside it.
ENGINE_LOCK = threading.Lock()


class _Run:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.checks: dict[tuple[str, ...], tuple[str, ...]] = {}
        self.digests: dict[tuple[str, int, int], str] = {}
        self.versions: dict[str, str] = {}
        self.said: set[str] = set()
        self.not_transcribed: dict[str, int] = {}


_RUN = _Run()


def reset_checks() -> None:
    """Forget everything the last run found out. Called at the start of each run."""
    global _RUN
    _RUN = _Run()


def checked(key: tuple[str, ...], compute: Callable[[], list[str]]) -> tuple[str, ...]:
    """``compute()``'s reasons, evaluated once per run for ``key``."""
    run = _RUN
    with run.lock:
        if key not in run.checks:
            run.checks[key] = tuple(compute())
        return run.checks[key]


def first_time(key: str) -> bool:
    """True for exactly one caller per run, whichever thread asks first."""
    run = _RUN
    with run.lock:
        if key in run.said:
            return False
        run.said.add(key)
        return True


def count_not_transcribed(reason: str) -> bool:
    """Count one file the checks refused. True when it is the run's first for ``reason``."""
    run = _RUN
    with run.lock:
        run.not_transcribed[reason] = run.not_transcribed.get(reason, 0) + 1
        return run.not_transcribed[reason] == 1


def not_transcribed() -> dict[str, int]:
    """Reason -> how many files this run did not transcribe for it."""
    run = _RUN
    with run.lock:
        return dict(run.not_transcribed)


def file_digest(path: Path) -> str:
    """SHA-256 of a file, computed once per run for its path, size and mtime.

    A model is 1.5 GiB, so this is asked only when a transcription is about to
    use it. "" when the file cannot be read.
    """
    try:
        stat = path.stat()
    except (OSError, ValueError):
        return ""
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    run = _RUN
    with run.lock:
        if key in run.digests:
            return run.digests[key]
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
    except OSError:
        return ""
    with run.lock:
        run.digests[key] = digest.hexdigest()
        return run.digests[key]


def computed_digest(path: Path) -> str:
    """A digest this run already computed for ``path``, or "" - never computes one."""
    try:
        stat = path.stat()
    except (OSError, ValueError):
        return ""
    run = _RUN
    with run.lock:
        return run.digests.get((str(path), stat.st_size, stat.st_mtime_ns), "")


def version(name: str, compute: Callable[[], str]) -> str:
    """An engine's version string, asked of it once per run."""
    run = _RUN
    with run.lock:
        if name in run.versions:
            return run.versions[name]
    found = compute()
    with run.lock:
        return run.versions.setdefault(name, found)
