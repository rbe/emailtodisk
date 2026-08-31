"""Reduce a local model server's log to the few numbers a run is judged on.

The owner's 2026-08-13 sessions pasted 1,016 lines of ``srv update_slots``
telemetry into chat to answer three questions: how fast were tokens coming out,
how far had the context grown, and what failed. Those lines carry the answer one
sample at a time, which is why it took a whole log to see it. This reads the same
lines and reports the distribution instead.

Format-agnostic on purpose: it harvests ``key = value`` pairs rather than
matching one server's grammar, so llama.cpp, Ollama and oMLX all digest.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

# `tg = 12.34 t/s`, `n_past = 4096`, `kv cache = 1.5` - value may carry a unit.
_PAIR = re.compile(r"\b([a-z][\w.]{1,23})\s*=\s*(-?\d+(?:\.\d+)?)")
_SEVERE = re.compile(r"\b(error|failed|failure|traceback|out of memory|oom|timed? ?out)\b", re.I)
_WARN = re.compile(r"\b(warn|warning|deprecat|retry|retrying|slow)\b", re.I)
_IDLE = re.compile(r"all slots are idle|no tasks|waiting for", re.I)

# Pairs worth reporting. Everything else is harvested but not printed, so a new
# server naming its throughput differently still shows up under "other".
INTERESTING = ("tg", "pp", "n_past", "n_ctx", "n_decoded", "n_prompt_tokens", "t_ms", "lcp")

MAX_BYTES = 4_000_000
KEEP_LINES = 6


@dataclass(frozen=True)
class Series:
    """A metric's distribution across the log, not its last value."""

    name: str
    count: int
    low: float
    median: float
    p90: float
    high: float

    def line(self) -> str:
        if self.count == 1:
            return f"{self.name} = {self.high:g} (one sample)"
        return (
            f"{self.name}: n={self.count} min={self.low:g} "
            f"median={self.median:g} p90={self.p90:g} max={self.high:g}"
        )


@dataclass
class LogDigest:
    source: str
    lines: int = 0
    truncated: bool = False
    series: dict[str, Series] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    idle_markers: int = 0
    error_total: int = 0
    warning_total: int = 0

    @property
    def empty(self) -> bool:
        return self.lines == 0


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    index = min(len(values) - 1, max(0, round(fraction * (len(values) - 1))))
    return values[index]


def _summarise(name: str, values: list[float]) -> Series:
    ordered = sorted(values)
    return Series(
        name=name,
        count=len(ordered),
        low=ordered[0],
        median=_percentile(ordered, 0.5),
        p90=_percentile(ordered, 0.9),
        high=ordered[-1],
    )


def digest_text(text: str, source: str = "<text>", truncated: bool = False) -> LogDigest:
    """Digest already-read log text. Split out so the parser is testable."""
    digest = LogDigest(source=source, truncated=truncated)
    harvested: dict[str, list[float]] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        digest.lines += 1
        if _IDLE.search(line):
            digest.idle_markers += 1
        if _SEVERE.search(line):
            digest.error_total += 1
            if len(digest.errors) < KEEP_LINES:
                digest.errors.append(line[:300])
        elif _WARN.search(line):
            digest.warning_total += 1
            if len(digest.warnings) < KEEP_LINES:
                digest.warnings.append(line[:300])
        for key, value in _PAIR.findall(line):
            try:
                harvested.setdefault(key, []).append(float(value))
            except ValueError:
                continue
    digest.series = {name: _summarise(name, values) for name, values in harvested.items() if values}
    return digest


def digest_file(path: str | os.PathLike[str], max_bytes: int = MAX_BYTES) -> LogDigest:
    """Digest the tail of a log file, reading at most ``max_bytes``."""
    text_path = str(path)
    try:
        size = os.path.getsize(text_path)
        with open(text_path, "rb") as handle:
            truncated = size > max_bytes
            if truncated:
                handle.seek(size - max_bytes)
                handle.readline()  # drop the partial line the seek landed in
            body = handle.read().decode("utf-8", errors="replace")
    except OSError as exc:
        digest = LogDigest(source=text_path)
        digest.errors.append(f"could not read log: {exc.strerror or exc}")
        return digest
    return digest_text(body, source=text_path, truncated=truncated)


def candidate_logs() -> list[str]:
    """Local model-server logs this machine might have, most likely first."""
    home = os.path.expanduser("~")
    return [
        p
        for p in (
            os.path.join(home, ".ollama", "logs", "server.log"),
            os.path.join(home, "Library", "Logs", "Ollama", "server.log"),
            os.path.join(home, ".cache", "omlx", "server.log"),
        )
        if os.path.isfile(p)
    ]
