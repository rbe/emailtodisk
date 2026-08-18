"""Shared, lazily built MarkItDown instance.

Building a ``MarkItDown`` registers every bundled converter, which is cheap
but not free, so the PDF/office/plain extractors share one instance instead
of constructing their own per file. Construction is deferred to first use so
importing the package stays fast and so tests can patch it.
"""

from __future__ import annotations

from markitdown import MarkItDown

_ENGINE: MarkItDown | None = None


def markitdown_engine() -> MarkItDown:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = MarkItDown()
    return _ENGINE


def reset_markitdown_engine() -> None:
    """Drop the cached engine. Only useful in tests."""
    global _ENGINE
    _ENGINE = None
