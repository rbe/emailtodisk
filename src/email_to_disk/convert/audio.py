"""Audio attachments: a voice message becomes text, on this machine.

A video (``VIDEO_SUFFIXES``) goes the same way: ffmpeg takes its first sound
track, and nothing reads the picture. A video with no sound track is a counted
failure with its own reason (``decode.NO_SOUND_TRACK``).

```
note.ogg --ffmpeg--> 16 kHz mono WAV (system temp, removed after)
         --engine--> segments + language
         --writer--> note.ogg.md (plain paragraphs) + a .sidecars.json row
```

The sidecar holds the words and nothing else; which engine and model heard
them goes into the folder's manifest row (``ConversionResult.transcript``). A
transcript is a machine's reading, like OCR: "verified" against it means "the
transcript says this", not "this was said".

A recording that arrived with its transcript from another OrgMe subsystem is
not transcribed again: the sidecar holds the words of that transcript
(``read_given_transcript``).

The converter is always registered. On a machine with no engine or no model an
audio file is a counted failure whose one reason names every missing piece, so
the same archive counts the same way everywhere. With the default empty
``extraction.asr_model`` no subprocess starts at all.

The engine boundary is ``convert.speech``. Never MarkItDown: its audio path
calls a web service (see ``convert.engine``).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import subprocess
import tempfile
import unicodedata
from typing import TYPE_CHECKING

from email_to_disk.archive.provenance import (
    HEARD_SUFFIXES,
    ONLY_SILENCE_PHRASES,
    TranscriptRecord,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.text_decoding import decode_text
from email_to_disk.convert import limits, speech
from email_to_disk.convert.base import ConversionResult, Converter, display_path, emit
from email_to_disk.convert.speech import decode, phantoms, state
from email_to_disk.convert.speech.base import SpeechError, Transcriber, transcript_text

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

ONLY_PHANTOMS = ONLY_SILENCE_PHRASES
#: The extractor of a sidecar whose words came with the recording.
GIVEN_TRANSCRIPT = "given transcript"

_NO_VAD_NOTICE = (
    "ℹ️ No VAD model is set (extraction.asr_vad_model), so silence can be"
    " transcribed as words. Such segments are flagged where they are recognised."
)


class AudioConverter(Converter):
    name = "audio"
    suffixes = HEARD_SUFFIXES

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        given = ArchiveStorage.given_transcript(path)
        if given is not None:
            return read_given_transcript(given)
        try:
            engine = speech.engine_for(settings)
        except speech.UnknownEngine as e:
            return ConversionResult.failure(self.name, str(e))

        try:
            reasons = _checks(engine, settings)
            if reasons:
                return self._not_transcribed(path, settings, "; ".join(reasons))
            return self._transcribe(engine, path, settings)
        except SpeechError as e:
            return ConversionResult.failure(self.name, str(e))
        except Exception as e:  # the contract: never raise
            # The exception's type and not its text: the text can hold this
            # run's temporary directory, and a ZIP writes a member's reason
            # into its own sidecar, which must not differ between runs.
            return ConversionResult.failure(
                self.name, f"transcription failed ({type(e).__name__})"
            )

    def _not_transcribed(
        self, path: Path, settings: "PipelineSettings", reason: str
    ) -> ConversionResult:
        """A failure the machine's setup causes, said in full once per run."""
        first = state.count_not_transcribed(reason)
        result = ConversionResult.failure(self.name, reason)
        if first:
            return result
        return replace(
            result, console_message="not transcribed, for the reason given above"
        )

    def _transcribe(
        self, engine: Transcriber, path: Path, settings: "PipelineSettings"
    ) -> ConversionResult:
        extraction = settings.extraction
        if not state.ENGINE_LOCK.acquire(blocking=False):
            # The wait is not reading, and without this line the slow-file
            # notice would be the only thing said about it.
            emit(f"⏳ Waiting for the transcriber: {display_path(path, settings)}")
            state.ENGINE_LOCK.acquire()
        try:
            with tempfile.TemporaryDirectory(prefix="email-to-disk-asr-") as tmp:
                wav = Path(tmp) / "in.wav"
                with _time_limit_as(decode.TOOK_TOO_LONG):
                    seconds = decode.decode(
                        path,
                        wav,
                        ffmpeg=state.which(decode.FFMPEG) or decode.FFMPEG,
                        max_minutes=extraction.asr_max_minutes,
                        run=limits.limited(
                            state.runner,
                            limits.decoding_seconds(extraction.asr_max_minutes),
                        ),
                    )
                with _time_limit_as(f"{engine.name} {limits.DID_NOT_FINISH} in time"):
                    heard = engine.transcribe(
                        wav,
                        language=extraction.asr_lang,
                        settings=settings,
                        run=limits.limited(
                            state.runner, limits.transcription_seconds(seconds)
                        ),
                    )
            record = engine.provenance(
                settings, limits.limited(state.runner, limits.SHORT_CALL_SECONDS)
            )
        finally:
            state.ENGINE_LOCK.release()

        if not record.vad and state.first_time("no vad"):
            emit(_NO_VAD_NOTICE)

        text = transcript_text(heard.segments)
        if not text.strip():
            return ConversionResult.failure(self.name, decode.NOTHING_HEARD)
        if all(phantoms.is_certain(segment.text) for segment in heard.segments):
            return ConversionResult.failure(self.name, ONLY_PHANTOMS)

        pinned = extraction.asr_lang != "auto"
        language = extraction.asr_lang if pinned else heard.language
        record = replace(
            record,
            language=language,
            language_pinned=pinned,
            duration_seconds=round(seconds, 3),
            suspect=tuple(
                segment.text
                for segment in heard.segments
                if phantoms.is_suspect(segment.text)
            ),
            replaced_bytes=heard.replaced_bytes,
        )
        return replace(
            ConversionResult.success(
                text,
                self.name,
                detail=f"transcribed, {language or 'language unknown'}, {_clock(seconds)}",
            ),
            transcript=record,
        )


@contextmanager
def _time_limit_as(reason: str) -> Iterator[None]:
    """A program that ran into its time limit fails the file with this fixed reason."""
    try:
        yield
    except subprocess.TimeoutExpired:
        raise SpeechError(reason) from None


def read_given_transcript(given: Path) -> ConversionResult:
    """The words of a transcript that arrived with its recording; no engine runs.

    The record names no engine and no model, because the sender does not say
    which ones it used.
    """
    try:
        lines = given_lines(given)
    except OSError as e:
        return ConversionResult.failure(
            GIVEN_TRANSCRIPT, f"transcript not readable ({type(e).__name__})"
        )
    if not lines:
        return ConversionResult.failure(GIVEN_TRANSCRIPT, decode.NOTHING_HEARD)
    if all(phantoms.is_certain(line) for line in lines):
        return ConversionResult.failure(GIVEN_TRANSCRIPT, ONLY_PHANTOMS)
    suspect = tuple(line for line in lines if phantoms.is_suspect(line))
    return replace(
        ConversionResult.success(
            given_text(lines),
            GIVEN_TRANSCRIPT,
            detail="the transcript that came with it",
        ),
        transcript=TranscriptRecord(suspect=suspect),
    )


def given_lines(given: Path) -> list[str]:
    decoded = decode_text(given.read_bytes()).text
    words = (" ".join(line.split()) for line in decoded.splitlines())
    return [line for line in words if line]


def given_text(lines: list[str]) -> str:
    return unicodedata.normalize("NFC", "\n".join(lines)) + "\n"


def _checks(engine: Transcriber, settings: "PipelineSettings") -> tuple[str, ...]:
    """Every reason nothing can be transcribed on this machine, once per run.

    All of them, in one fixed order, so one message names everything missing.
    No subprocess starts here.
    """
    extraction = settings.extraction

    def compute() -> list[str]:
        reasons = engine.check(settings, state.which)
        if state.which(decode.FFMPEG) is None:
            reasons.append(decode.NO_FFMPEG)
        return reasons

    key = (engine.name, extraction.asr_model, extraction.asr_vad_model)
    return state.checked(key, compute)


def _clock(seconds: float) -> str:
    """``0:42``, ``12:05``, ``1:02:03``."""
    whole = int(round(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"
