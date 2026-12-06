"""A stand-in transcriber for the hermetic suite: fake ``ffmpeg`` and ``whisper-cli``.

Two small programs written into ``tmp_path``, started as real subprocesses, so
what is tested is the argv the pipeline builds and how it reads what comes
back. Nothing is decoded and nothing is heard: the fake ffmpeg writes a silent
WAV of a chosen length, and the fake whisper-cli writes whatever JSON the test
handed it. No network, no model.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import stat
import sys

_FFMPEG = """#!{python}
import json, pathlib, sys, wave
here = pathlib.Path(__file__).resolve().parent
with open(here / "calls.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps(["ffmpeg", *sys.argv[1:]]) + "\\n")
code = int((here / "ffmpeg.exit").read_text()) if (here / "ffmpeg.exit").exists() else 0
if (here / "ffmpeg.stderr").exists():
    sys.stderr.write((here / "ffmpeg.stderr").read_text())
if code == 0:
    seconds = float((here / "seconds").read_text())
    with wave.open(sys.argv[-1], "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\\x00\\x00" * int(16000 * seconds))
sys.exit(code)
"""

_WHISPER = """#!{python}
import json, pathlib, sys
here = pathlib.Path(__file__).resolve().parent
with open(here / "calls.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps(["whisper-cli", *sys.argv[1:]]) + "\\n")
if "--version" in sys.argv:
    print("whisper.cpp version: 1.9.5")
    sys.exit(0)
code = int((here / "whisper.exit").read_text()) if (here / "whisper.exit").exists() else 0
result = here / "whisper.json"
if result.exists():
    out = sys.argv[sys.argv.index("-of") + 1]
    pathlib.Path(out + ".json").write_bytes(result.read_bytes())
sys.exit(code)
"""


def said(*segments: tuple[str, int, int], language: str = "de") -> bytes:
    """whisper-cli's ``-oj`` output for these (text, from ms, to ms) segments."""
    return json.dumps(
        {
            "result": {"language": language},
            "transcription": [
                {"offsets": {"from": start, "to": end}, "text": f" {text}"}
                for text, start, end in segments
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")


@dataclass
class FakeEngine:
    """The directory the two programs live in, and what they will do next."""

    bin: Path
    model: Path
    vad_model: Path

    def which(self, name: str) -> str | None:
        """Only this directory, whatever the machine has installed."""
        candidate = self.bin / name
        return str(candidate) if candidate.is_file() else None

    def will_say(self, *segments: tuple[str, int, int], language: str = "de") -> None:
        self.will_write(said(*segments, language=language))

    def will_write(self, raw: bytes | None) -> None:
        """The bytes of ``out.json``, or None for a run that writes no file."""
        target = self.bin / "whisper.json"
        if raw is None:
            target.unlink(missing_ok=True)
        else:
            target.write_bytes(raw)

    def exits(self, program: str, code: int) -> None:
        (self.bin / f"{program}.exit").write_text(str(code), encoding="utf-8")

    def ffmpeg_complains(self, text: str) -> None:
        """What the fake ffmpeg writes to stderr on its next runs."""
        (self.bin / "ffmpeg.stderr").write_text(text, encoding="utf-8")

    def audio_lasts(self, seconds: float) -> None:
        (self.bin / "seconds").write_text(str(seconds), encoding="utf-8")

    def remove(self, program: str) -> None:
        (self.bin / program).unlink()

    def calls(self, program: str | None = None) -> list[list[str]]:
        log = self.bin / "calls.jsonl"
        if not log.exists():
            return []
        calls = [
            json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()
        ]
        return [call for call in calls if program is None or call[0] == program]

    def settings(self, **more: object) -> dict[str, object]:
        """The overrides that point a run at this engine's model."""
        return {"extraction.asr_model": str(self.model), **more}


def install(
    root: Path, *, programs: tuple[str, ...] = ("ffmpeg", "whisper-cli")
) -> FakeEngine:
    """Write the fake programs and a model file under ``root``."""
    folder = root / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    sources = {"ffmpeg": _FFMPEG, "whisper-cli": _WHISPER}
    for name in programs:
        program = folder / name
        program.write_text(
            sources[name].format(python=sys.executable), encoding="utf-8"
        )
        program.chmod(program.stat().st_mode | stat.S_IXUSR)
    model = root / "models" / "ggml-test.bin"
    model.parent.mkdir(parents=True, exist_ok=True)
    model.write_bytes(b"not a model")
    vad = root / "models" / "ggml-silero-test.bin"
    vad.write_bytes(b"not a vad model")
    engine = FakeEngine(folder, model, vad)
    engine.audio_lasts(42.0)
    return engine
