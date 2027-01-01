"""How long ``convert`` waits for a program that it starts.

A program that hangs on one file must not hold the whole run. Each limit is far
above what a readable file needs on a slow machine, so it ends only a program
that no longer makes progress.
"""

from __future__ import annotations

from collections.abc import Callable
import subprocess
import threading
import time

from email_to_disk.convert.speech.base import Runner

#: Tesseract on one page, all its calls together.
OCR_PAGE_SECONDS = 300
#: Poppler on one page, or for the page count.
POPPLER_PAGE_SECONDS = 300
#: Poppler on a whole PDF whose page count cannot be read.
POPPLER_DOCUMENT_SECONDS = 1800
#: After this many pages of one PDF ran into a limit, the rest is not tried.
MAX_TIMED_OUT_PAGES = 3
#: The same for the files of one ZIP.
MAX_TIMED_OUT_MEMBERS = 3
#: A question such as ``--version``.
SHORT_CALL_SECONDS = 30
#: In every reason that names a program that ran into its limit.
DID_NOT_FINISH = "did not finish"

#: Set when Ctrl-C ends ``convert``. The workers that still run then start no
#: further program, so the run does not wait for a whole recording or a long PDF.
interrupted = threading.Event()


class Interrupted(RuntimeError):
    """The run was ended by Ctrl-C, so no further program is started."""

    def __init__(self) -> None:
        super().__init__("interrupted")


def refuse_when_interrupted() -> None:
    if interrupted.is_set():
        raise Interrupted()


class ToolTimeout(RuntimeError):
    """A program did not end within its limit, and it was ended."""

    def __init__(self, tool: str) -> None:
        super().__init__(f"{tool} did not finish within its time limit")


class Deadline:
    """The time that several calls of one piece of work share."""

    def __init__(self, tool: str, seconds: float) -> None:
        self._tool = tool
        self._end = time.monotonic() + seconds

    def remaining(self) -> float:
        """Seconds left for the next call. Raises ``ToolTimeout`` when there are none."""
        refuse_when_interrupted()
        left = self._end - time.monotonic()
        if left <= 0:
            raise ToolTimeout(self._tool)
        return left


def decoding_seconds(max_minutes: int) -> int:
    """ffmpeg reads at most ``max_minutes`` of sound, and far faster than it plays."""
    return 300 + 6 * max_minutes


def transcription_seconds(recording_seconds: float) -> float:
    """Five times the length of the recording, and time to load the model."""
    return 600 + 5 * recording_seconds


def limited(
    run: Callable[..., "subprocess.CompletedProcess[bytes]"], seconds: float
) -> Runner:
    """``run`` with a limit for each call. It raises ``subprocess.TimeoutExpired``."""

    def call(argv: list[str]) -> "subprocess.CompletedProcess[bytes]":
        refuse_when_interrupted()
        return run(argv, timeout=seconds)

    return call
