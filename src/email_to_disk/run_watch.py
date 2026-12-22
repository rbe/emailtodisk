"""What a long run tells its caller while it works, and how the caller ends it.

An import, ``convert`` and ``summarize`` print for a person. A caller that shows
the progress elsewhere, as the import job of ``corpus serve`` does, passes a
``RunWatch``; every other caller passes none and gets ``UNWATCHED``.
"""

from __future__ import annotations

from typing import Protocol

from email_to_disk.archive.control import ControlState

#: The steps of an import that converts and summarizes its new units, in order.
STEP_ACQUIRE = "acquire"
STEP_CONVERT = "convert"
STEP_SUMMARIZE = "summarize"


class RunWatch(Protocol):
    def report(
        self, step: str, done: int, total: int, part: int = 0, parts: int = 1
    ) -> None:
        """``done`` of ``total`` items of ``step`` are finished.

        A step that counts its items in several rounds, as mail does for each
        folder, says which round this is: ``part`` of ``parts``, from 0.
        Called from any thread.
        """

    def stopped(self) -> bool:
        """Whether the run must end before its next item."""

    def note_stop(self) -> None:
        """The run obeys a stop from ``corpus control``; the steps after it must not start."""


class _Unwatched:
    def report(
        self, step: str, done: int, total: int, part: int = 0, parts: int = 1
    ) -> None:
        return None

    def stopped(self) -> bool:
        return False

    def note_stop(self) -> None:
        return None


UNWATCHED: RunWatch = _Unwatched()


def must_stop(state: ControlState, watch: RunWatch) -> bool:
    """Whether a run ends here: the archive's control file says so, or its caller does.

    Both are asked, because the first run that obeys the control file deletes
    it: another command on the same archive can take the stop of this one.
    """
    if state.is_stopping:
        watch.note_stop()
    return state.is_stopping or watch.stopped()
