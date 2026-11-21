"""Speech to text, on this machine: the engine boundary of the audio converter.

Layout
------
``base``         the ``Transcriber`` contract, ``Transcript``, the sidecar's text
``decode``       any audio file to 16 kHz mono WAV through ffmpeg
``whisper_cpp``  the first engine, whisper.cpp's ``whisper-cli``
``phantoms``     phrases Whisper produces on silence
``state``        what one run knows, and the ``which``/``runner`` seams tests replace

Engines are chosen by name: ``extraction.asr_engine`` per archive,
``--asr-engine`` per run. The registry refuses an engine that is not local.
Everything here runs on this machine; a hosted engine would need the project's
"no cloud OCR, ever" rule changed first, and code here, not a setting.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from email_to_disk.convert.speech.base import (
    Segment,
    SpeechError,
    Transcriber,
    Transcript,
    TranscriptRecord,
    transcript_text,
)
from email_to_disk.convert.speech.state import ENGINE_LOCK, reset_checks
from email_to_disk.convert.speech.whisper_cpp import WhisperCpp

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

__all__ = [
    "ENGINE_LOCK",
    "Segment",
    "SpeechError",
    "Transcriber",
    "Transcript",
    "TranscriptRecord",
    "UnknownEngine",
    "engine_for",
    "engine_names",
    "register",
    "reset_checks",
    "transcript_text",
]

_ENGINES: dict[str, type[Transcriber]] = {}


class UnknownEngine(ValueError):
    """``extraction.asr_engine`` names no registered engine."""


def register(engine: type[Transcriber]) -> type[Transcriber]:
    """Add an engine. One whose ``local`` is not True is refused.

    Everything is processed on this machine unless the operator allows
    otherwise for one run, and no setting may name an engine that sends audio
    away. This refusal is where that would have to change, in code.
    """
    if not engine.name:
        raise ValueError("Transcriber.name must be a non-empty string")
    if engine.local is not True:
        raise ValueError(
            f"The speech engine {engine.name!r} is not local, and is refused:"
            " audio is transcribed on this machine only"
        )
    _ENGINES[engine.name] = engine
    return engine


def engine_names() -> tuple[str, ...]:
    return tuple(sorted(_ENGINES))


def engine_for(settings: "PipelineSettings") -> Transcriber:
    """The configured engine, or ``UnknownEngine`` naming the ones there are."""
    name = settings.extraction.asr_engine
    engine = _ENGINES.get(name)
    if engine is None:
        raise UnknownEngine(
            f"Unknown speech engine {name!r} (extraction.asr_engine, --asr-engine)."
            f" Known: {', '.join(engine_names())}"
        )
    return engine()


register(WhisperCpp)
