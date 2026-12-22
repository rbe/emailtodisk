"""What a long run tells its caller while it works, and how the caller ends it.

An import, ``convert`` and ``summarize`` print for a person. A caller that shows
the progress elsewhere, as the import job of ``corpus serve`` does, passes a
``RunWatch``; every other caller passes none and gets ``UNWATCHED``.
"""

from __future__ import annotations

from typing import Protocol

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
        """Whether the caller asked the run to end before its next item."""


class _Unwatched:
    def report(
        self, step: str, done: int, total: int, part: int = 0, parts: int = 1
    ) -> None:
        return None

    def stopped(self) -> bool:
        return False


UNWATCHED: RunWatch = _Unwatched()
