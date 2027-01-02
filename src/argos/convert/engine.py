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
        _ENGINE = _without_audio(MarkItDown())
    return _ENGINE


def _without_audio(engine: MarkItDown) -> MarkItDown:
    """Drop MarkItDown's own audio converter, which sends audio to a web service.

    Its transcription path calls ``speech_recognition.recognize_google`` once
    that extra is installed. Dispatch here is by suffix, but MarkItDown also
    dispatches by content, so WAV bytes named ``note.pdf`` reach its audio
    converter through ``PdfConverter``. The engine is shared, so the guard is
    here. Audio is transcribed by ``convert.audio``, on this machine.

    ``_converters`` is private; ``tests/test_audio_converter.py`` fails if it
    is gone, so an upgrade cannot turn this off silently.
    """
    registrations = getattr(engine, "_converters", None)
    if registrations is None:
        raise RuntimeError(
            "MarkItDown no longer exposes its converter list, so its audio"
            " converter cannot be removed; refusing to convert with it"
        )
    registrations[:] = [
        entry
        for entry in registrations
        if type(getattr(entry, "converter", entry)).__name__ != "AudioConverter"
    ]
    return engine


def reset_markitdown_engine() -> None:
    """Drop the cached engine. Only useful in tests."""
    global _ENGINE
    _ENGINE = None
