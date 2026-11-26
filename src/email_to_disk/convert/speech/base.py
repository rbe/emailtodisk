"""The transcriber contract: 16 kHz mono WAV in, segments and a language out.

An engine is one class. It says whether it can run on this machine (``check``),
turns one WAV into a ``Transcript`` (``transcribe``), and names what ran
(``provenance``). Everything around it - decoding, the phrase lists, the
sidecar's text, the manifest row - is the same for every engine and lives
outside this class.

Nothing in this package imports ``convert.base``: that module imports this one
for ``TranscriptRecord``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
import subprocess
from typing import TYPE_CHECKING
import unicodedata

from email_to_disk.archive.provenance import TranscriptRecord
from email_to_disk.convert.speech import hub_cache

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

__all__ = [
    "NO_MODEL",
    "NOT_A_URL",
    "NO_VAD_MODEL",
    "PARAGRAPH_GAP_MS",
    "Runner",
    "Segment",
    "SpeechError",
    "Transcriber",
    "Transcript",
    "TranscriptRecord",
    "Which",
    "model_path",
    "model_reasons",
    "transcript_text",
]

#: One subprocess: the argv in, the finished process out. Never raises for a
#: non-zero exit; the caller reads the code.
Runner = Callable[[list[str]], "subprocess.CompletedProcess[bytes]"]
#: ``shutil.which``'s shape: a program's name in, its path or None out.
Which = Callable[[str], "str | None"]

# One fixed string per condition. A ZIP writes a member's reason into its own
# sidecar, so a reason that varied between runs would move that file's mtime.
NO_MODEL = "no speech model set (extraction.asr_model; see README)"
NOT_A_URL = "a speech model is a local file, never a URL"
NO_VAD_MODEL = "the VAD model is not a file (extraction.asr_vad_model)"

#: A new paragraph starts where two segments are at least this far apart.
PARAGRAPH_GAP_MS = 2000


class SpeechError(Exception):
    """One audio file could not be transcribed. ``str()`` is the fixed reason."""


@dataclass(frozen=True)
class Segment:
    text: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class Transcript:
    """What an engine heard. ``language`` is empty when nothing was heard."""

    segments: tuple[Segment, ...] = ()
    language: str = ""
    #: How many U+FFFD the decoding put in for invalid UTF-8 in the engine's
    #: output. One stands for a whole invalid sequence, so for 1 to 3 bytes.
    replaced_bytes: int = 0


class Transcriber(ABC):
    """One local speech-to-text engine.

    ``local`` is what the engine registry reads: an engine that sends audio
    anywhere is refused there, whatever a setting says.
    """

    name: str = ""
    local: bool = True

    @abstractmethod
    def check(self, settings: "PipelineSettings", which: Which) -> list[str]:
        """Every reason this engine cannot run here, or [] when it can.

        Starts no subprocess and reads no audio.
        """

    @abstractmethod
    def transcribe(
        self,
        wav: Path,
        *,
        language: str,
        settings: "PipelineSettings",
        run: Runner,
    ) -> Transcript:
        """Transcribe one 16 kHz mono WAV. Raises ``SpeechError`` with a fixed reason.

        ``language`` is ``auto`` or a language code. Intermediate files go
        beside ``wav``, in a directory the caller removes.
        """

    @abstractmethod
    def provenance(self, settings: "PipelineSettings", run: Runner) -> TranscriptRecord:
        """The engine's own half of a transcript's record: what ran, with which model."""

    def facts(
        self, settings: "PipelineSettings", which: Which, run: Runner
    ) -> list[tuple[str, str]]:
        """What ``diag`` shows about this engine, as (label, value) pairs; none by default.

        Local reads only: ``which`` finds a program, ``run`` runs one short
        command (the caller sets its time-out). A value never holds a path or
        a program's own text, only what cannot identify the machine.
        """
        return []


def model_path(value: str, env: Mapping[str, str] | None = None) -> Path | None:
    """The configured path, or None when nothing is configured.

    ``hf:ORG/NAME/FILE`` is read from the local hub cache (``hub_cache``; ``env``
    is the environment that names it, ``os.environ`` by default). One that does
    not resolve comes back as the unresolved text, which ``model_reasons`` has
    already refused; ``model_reasons`` asks the cache itself, not this.

    Never raises: ``~nobody/model.bin`` names a user this machine does not
    have, and is then simply a path that is no file.
    """
    if not value.strip():
        return None
    if hub_cache.is_reference(value):
        located = hub_cache.locate(value, env)
        return located.path if located.path is not None else Path(value)
    try:
        return Path(value).expanduser()
    except RuntimeError:
        return Path(value)


def _is_file(path: Path) -> bool:
    """``path.is_file()``, False where the question itself cannot be asked.

    A directory this user may not read raises ``PermissionError`` and a NUL in
    the name raises ``ValueError``; both mean "not a model we can use".
    """
    try:
        return path.is_file()
    except (OSError, ValueError):
        return False


def _problem(
    value: str, setting: str, plain: str, env: Mapping[str, str] | None
) -> str:
    """The reason this one setting is not a usable model file, or "" when it is."""
    if hub_cache.is_reference(value):
        located = hub_cache.locate(value, env)
        return "" if located.path is not None else hub_cache.reason(located, setting)
    path = model_path(value, env)
    return "" if path is not None and _is_file(path) else plain


def model_reasons(
    settings: "PipelineSettings", env: Mapping[str, str] | None = None
) -> list[str]:
    """What is wrong with the two model settings, as fixed reasons."""
    extraction = settings.extraction
    if "://" in extraction.asr_model or "://" in extraction.asr_vad_model:
        return [NOT_A_URL]
    reasons = [_problem(extraction.asr_model, "extraction.asr_model", NO_MODEL, env)]
    if extraction.asr_vad_model.strip():
        reasons.append(
            _problem(
                extraction.asr_vad_model, "extraction.asr_vad_model", NO_VAD_MODEL, env
            )
        )
    return [reason for reason in reasons if reason]


def transcript_text(segments: tuple[Segment, ...] | list[Segment]) -> str:
    """The sidecar's text: the words, in paragraphs, and nothing else.

    No timestamp, header or speaker tag: a quote is verified against these
    bytes, and anything between two segments would break every quote that
    spans them. The bytes depend only on the words and on where the pauses of
    ``PARAGRAPH_GAP_MS`` fall, so an unchanged transcript is an unchanged file.
    """
    paragraphs: list[list[str]] = []
    previous_end: int | None = None
    for segment in segments:
        words = " ".join(segment.text.split())
        if not words:
            continue
        if previous_end is None or segment.start_ms - previous_end >= PARAGRAPH_GAP_MS:
            paragraphs.append([])
        paragraphs[-1].append(words)
        previous_end = segment.end_ms
    if not paragraphs:
        return ""
    text = "\n\n".join(" ".join(paragraph) for paragraph in paragraphs)
    return unicodedata.normalize("NFC", text) + "\n"
