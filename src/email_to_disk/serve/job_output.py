"""What an import job prints, kept for its page and not on the server's terminal.

The importers print for a person. ``redirect_stdout`` replaces the output of the
whole process, and a job runs beside other requests for hours, so a line of the
server itself must still reach the terminal: only what the job and the threads
it starts print goes into the log.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager, redirect_stdout
import io
import sys
import threading

#: A mailbox prints one line for each message; the page shows the end of it.
KEPT_LINES = 2_000

_server_thread = threading.local()


def mark_server_thread() -> None:
    """This thread answers requests: what it prints stays on the terminal."""
    _server_thread.marked = True


def _is_server_thread() -> bool:
    return threading.current_thread() is threading.main_thread() or getattr(
        _server_thread, "marked", False
    )


class JobOutput(io.TextIOBase):
    """The last ``KEPT_LINES`` lines that a job printed."""

    def __init__(self, terminal) -> None:
        self._terminal = terminal
        self._lines: deque[str] = deque(maxlen=KEPT_LINES)
        self._open_line = ""
        self._lock = threading.Lock()

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        if _is_server_thread():
            return self._terminal.write(text)
        with self._lock:
            *finished, self._open_line = (self._open_line + text).split("\n")
            self._lines.extend(finished)
        return len(text)

    def flush(self) -> None:
        if _is_server_thread():
            self._terminal.flush()

    def text(self) -> str:
        with self._lock:
            return "\n".join([*self._lines, self._open_line])


@contextmanager
def job_output() -> Iterator[JobOutput]:
    """Keep what this thread and the threads it starts print, until the end of the block."""
    output = JobOutput(sys.stdout)
    with redirect_stdout(output):
        yield output
