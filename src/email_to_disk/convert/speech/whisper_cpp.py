"""whisper.cpp, through its ``whisper-cli`` program.

Every decoding knob is pinned and recorded, because the CLI's defaults are not
the library's: without ``-l`` it decodes German as English. The exit code
alone does not say whether it worked - an unknown argument and an unknown
language both exit 0 - so success is exit 0 *and* a JSON file holding a
``transcription`` array.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.convert.speech import state
from email_to_disk.convert.speech.base import (
    Runner,
    Segment,
    SpeechError,
    Transcriber,
    Transcript,
    TranscriptRecord,
    Which,
    model_path,
    model_reasons,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

BINARY = "whisper-cli"
NO_BINARY = "whisper-cli not found (brew install whisper.cpp)"
NO_TRANSCRIPT = "whisper-cli wrote no transcript"
BEAM_SIZE = 5


def failed(code: int) -> str:
    return f"whisper-cli failed (exit {code})"


class WhisperCpp(Transcriber):
    name = "whisper.cpp"
    local = True

    def check(self, settings: "PipelineSettings", which: Which) -> list[str]:
        reasons = model_reasons(settings)
        if which(BINARY) is None:
            reasons.append(NO_BINARY)
        return reasons

    def argv(
        self,
        binary: str,
        wav: Path,
        out: Path,
        *,
        language: str,
        settings: "PipelineSettings",
    ) -> list[str]:
        """The pinned command. ``-tr`` (translate) is never passed."""
        extraction = settings.extraction
        command = [
            binary,
            "-m",
            str(model_path(extraction.asr_model)),
            "-f",
            str(wav),
            "-l",
            language,
            "-oj",
            "-of",
            str(out),
            "-np",
            "-nf",
            "-tp",
            "0",
            "-bs",
            str(BEAM_SIZE),
            "-mc",
            "0",
            "-sns",
            "-t",
            str(extraction.asr_threads),
        ]
        vad = model_path(extraction.asr_vad_model)
        if vad is not None:
            command += ["--vad", "-vm", str(vad)]
        return command

    def transcribe(
        self,
        wav: Path,
        *,
        language: str,
        settings: "PipelineSettings",
        run: Runner,
    ) -> Transcript:
        binary = state.which(BINARY)
        if binary is None:
            raise SpeechError(NO_BINARY)
        out = wav.with_name("out")
        done = run(self.argv(binary, wav, out, language=language, settings=settings))
        if done.returncode != 0:
            raise SpeechError(failed(done.returncode))
        return read_result(out.with_name("out.json"))

    def facts(
        self, settings: "PipelineSettings", which: Which, run: Runner
    ) -> list[tuple[str, str]]:
        binary = which(BINARY)
        found = [(BINARY, "found" if binary else "not found")]
        if binary:
            found.append((f"{BINARY} version", version_number(binary, run)))
        return found

    def provenance(self, settings: "PipelineSettings", run: Runner) -> TranscriptRecord:
        extraction = settings.extraction
        binary = state.which(BINARY)
        model = model_path(extraction.asr_model)
        vad = model_path(extraction.asr_vad_model)
        return TranscriptRecord(
            engine=self.name,
            engine_version=state.version(self.name, lambda: _version(binary, run)),
            engine_sha256=state.file_digest(Path(binary).resolve()) if binary else "",
            model=model.name if model is not None else "",
            model_sha256=state.file_digest(model) if model is not None else "",
            vad_model=vad.name if vad is not None else "",
            vad_model_sha256=state.file_digest(vad) if vad is not None else "",
            vad=vad is not None,
            decoding=(
                f"beam {BEAM_SIZE}, temperature 0, no fallback, max-context 0,"
                f" suppress-nst, threads {extraction.asr_threads}"
            ),
            local=self.local,
        )


#: A dotted version number standing alone: what both the stored row and ``diag`` keep.
VERSION_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)+(?![\w.])")


def version_number(binary: str, run: Runner) -> str:
    """Only the version number ``--version`` prints, never the line.

    The program's own text can carry a build path or a user name; a number
    cannot. A failure, a time-out or no match is "unknown".
    """
    try:
        done = run([binary, "--version"])
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if done.returncode != 0:
        return "unknown"
    for line in (done.stdout or b"").decode("utf-8", errors="replace").splitlines():
        if "version" in line.lower():
            found = VERSION_NUMBER.search(line)
            if found:
                return found.group(0)
    return "unknown"


def _version(binary: str | None, run: Runner) -> str:
    """``1.9.5``, "" when there is no program, "unknown" from a build that does not say."""
    return "" if binary is None else version_number(binary, run)


def read_result(path: Path) -> Transcript:
    """Read ``out.json`` leniently; raise ``SpeechError`` when it is no transcript.

    Read as bytes and decoded with replacement: a multi-byte character split
    across two tokens used to come out as invalid UTF-8 (whisper.cpp issue
    1798). Parsed with ``strict=False`` because the CLI escapes only ``"`` and
    ``\\``, so a control character can sit inside a string.
    """
    try:
        raw = path.read_bytes()
    except OSError:
        raise SpeechError(NO_TRANSCRIPT) from None
    text = raw.decode("utf-8", errors="replace")
    # Only what this decoding replaced: a U+FFFD the engine wrote itself is
    # valid UTF-8 and is part of what it heard.
    replaced = max(0, text.count("�") - raw.count("�".encode("utf-8")))
    try:
        payload = json.loads(text, strict=False)
    except ValueError:
        raise SpeechError(NO_TRANSCRIPT) from None
    items = payload.get("transcription") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise SpeechError(NO_TRANSCRIPT)

    segments: list[Segment] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        # A string or nothing: `str(None)` would be the spoken word "None",
        # and quotes are verified against what this returns.
        said = item.get("text")
        words = said.strip() if isinstance(said, str) else ""
        if not words:
            continue
        offsets = item.get("offsets") if isinstance(item.get("offsets"), dict) else {}
        segments.append(
            Segment(words, _ms(offsets.get("from")), _ms(offsets.get("to")))
        )

    # With VAD and no speech, detection never ran and the file says "en".
    language = ""
    if segments:
        result = (
            payload.get("result") if isinstance(payload.get("result"), dict) else {}
        )
        named = result.get("language")
        language = named.strip() if isinstance(named, str) else ""
    return Transcript(tuple(segments), language, replaced_bytes=replaced)


def _ms(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
