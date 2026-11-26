"""What the host and the settings were, at the moment a run behaved oddly.

Every fact here is read locally. Nothing in this module opens a socket: the
provider host is reported as configured, never contacted, because a diagnostic
that probes the model would change the thing it is measuring - and would spend
inference the owner did not ask for.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from email_to_disk.convert.speech import hub_cache
from email_to_disk.convert.speech.base import NOT_A_URL
from email_to_disk.llm.budget import power_state
from email_to_disk.settings import PipelineSettings


@dataclass(frozen=True)
class Fact:
    label: str
    value: str


def _run(*argv: str) -> str:
    """A short local command's first line, or "" when it cannot be read."""
    if not shutil.which(argv[0]):
        return ""
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip().splitlines()[0].strip() if done.stdout.strip() else ""


def _memory_gb() -> str:
    raw = _run("sysctl", "-n", "hw.memsize")
    if raw.isdigit():
        return f"{int(raw) / (1024**3):.0f} GB"
    return ""


def _free_space(path: os.PathLike[str] | str) -> str:
    try:
        usage = shutil.disk_usage(str(path))
    except OSError:
        return ""
    return f"{usage.free / (1024**3):.0f} GB free of {usage.total / (1024**3):.0f} GB"


def host_facts() -> list[Fact]:
    """Machine and interpreter state that changes how a long run behaves."""
    facts = [
        Fact(
            "Platform",
            f"{platform.system()} {platform.release()} ({platform.machine()})",
        ),
        Fact("Python", sys.version.split()[0]),
    ]
    memory = _memory_gb()
    if memory:
        facts.append(Fact("Memory", memory))
    power = power_state()
    if power:
        # The owner has twice reported a slow run that turned out to be this.
        facts.append(Fact("Power", power))
    return facts


_VERSION = re.compile(r"\d+\.\d+")


def provider_facts(provider: str) -> list[Fact]:
    """The local binary behind the configured provider, when it reports a version.

    Worth recording because a run is only reproducible against the engine that
    produced it: the backends differ in ways that change output, not just speed
    (see `docs/backends.md`), and "which version was this" is unanswerable after
    the fact from the archive alone.

    Asked only of the provider actually in use, and only kept when the answer
    looks like a version: `ollama --version` answers "could not connect to a
    running Ollama instance" when the server is down, and reporting that as a
    version reads as though the binary is missing when it is merely idle.
    `omlx --version` prints a bare version and never contacts the server.
    """
    binaries = {"ollama": ("ollama", "--version"), "omlx": ("omlx", "--version")}
    argv = binaries.get(provider.lower())
    if not argv:
        return []
    answer = _run(*argv)
    if answer and _VERSION.search(answer):
        return [Fact(f"{provider} binary", answer)]
    if answer:
        return [
            Fact(f"{provider} binary", "present, but not answering a version query")
        ]
    return []


def _file_fact(value: str) -> str:
    """A configured model file as its name and size; never the path it sits at."""
    if not value.strip():
        return "not configured"
    if hub_cache.is_reference(value):
        if "://" in value:
            return NOT_A_URL
        located = hub_cache.locate(value)
        if located.problem == hub_cache.MALFORMED:
            return "not a hf:ORG/NAME/FILE reference"
        name = Path(located.file).name
        try:
            if located.path is None:
                return f"{name} (not in the Hugging Face cache)"
            return f"{name} ({located.path.stat().st_size} bytes, Hugging Face cache)"
        except OSError:
            return f"{name} (not in the Hugging Face cache)"
    try:
        path = Path(value).expanduser()
        return f"{path.name} ({path.stat().st_size} bytes)"
    except (OSError, RuntimeError):
        return f"{Path(value).name} (not a readable file)"


def speech_facts(settings: PipelineSettings) -> list[Fact]:
    """The transcription engine, beside the provider's: what produced a transcript.

    Local reads only. Programs are looked up through the speech layer's own
    seams (``state.which``, ``state.runner``) so tests fake them; the facts
    carry file names and sizes, never paths, so redaction is unchanged.
    """
    from email_to_disk.convert import speech
    from email_to_disk.convert.speech import state

    extraction = settings.extraction
    facts = [Fact("Transcription engine", extraction.asr_engine)]
    try:
        engine = speech.engine_for(settings)
    except speech.UnknownEngine:
        engine = None
    if engine is not None:
        # The engine names its own facts; the time-out on a probe is diag's.
        pairs = engine.facts(
            settings, state.which, lambda argv: state.runner(argv, timeout=5)
        )
        facts.extend(Fact(label, value) for label, value in pairs)
    facts.append(Fact("ffmpeg", "found" if state.which("ffmpeg") else "not found"))
    facts.append(Fact("Speech model", _file_fact(extraction.asr_model)))
    facts.append(Fact("Voice activity detection", _vad_fact(extraction.asr_vad_model)))
    return facts


def _vad_fact(value: str) -> str:
    """ "on" only when the configured model file exists; a name is never shown."""
    if not value.strip():
        return "off"
    if hub_cache.is_reference(value):
        return "on" if hub_cache.locate(value).path is not None else "model not found"
    try:
        return "on" if Path(value).expanduser().is_file() else "model not found"
    except (OSError, RuntimeError):
        return "model not found"


def settings_facts(settings: PipelineSettings) -> list[Fact]:
    """The five numbers that govern a run, plus where its output lives."""
    llm = settings.llm
    facts = [
        Fact("Provider", f"{llm.provider} ({llm.host})"),
        Fact("Model", llm.model),
        Fact("Context window", f"{llm.num_ctx} tokens"),
        Fact("Timeout", f"{llm.timeout}s"),
        Fact("Retries", str(llm.max_retries)),
        Fact(
            "Remote providers",
            "this run only"
            if llm.allow_remote_providers
            else "refused (local-only gate)",
        ),
    ]
    space = _free_space(
        settings.output_dir.parent if settings.output_dir.parent.exists() else "."
    )
    if space:
        facts.append(Fact("Disk", space))
    return facts
