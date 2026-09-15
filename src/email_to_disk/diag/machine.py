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
        done = subprocess.run(argv, capture_output=True, text=True, timeout=5, check=False)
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
        Fact("Platform", f"{platform.system()} {platform.release()} ({platform.machine()})"),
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
        return [Fact(f"{provider} binary", "present, but not answering a version query")]
    return []


def settings_facts(settings: PipelineSettings) -> list[Fact]:
    """The five numbers that govern a run, plus where its output lives."""
    llm = settings.llm
    facts = [
        Fact("Provider", f"{llm.provider} ({llm.host})"),
        Fact("Model", llm.model),
        Fact("Context window", f"{llm.num_ctx} tokens"),
        Fact("Timeout", f"{llm.timeout}s"),
        Fact("Retries", str(llm.max_retries)),
        Fact("Remote providers", "this run only" if llm.allow_remote_providers else "refused (local-only gate)"),
    ]
    space = _free_space(settings.output_dir.parent if settings.output_dir.parent.exists() else ".")
    if space:
        facts.append(Fact("Disk", space))
    return facts
