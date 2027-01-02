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

# `tg = 12.34 t/s` (Ollama) and `boundary_snapshot_save=10946.3ms/1553` (oMLX)
# share a syntax and mean opposite things. The Ollama form is a sample: one
# measurement, and a run is judged on how the samples are distributed. The oMLX
# form is a *cumulative counter over N operations*, which only ever rises - so
# summarising it as min/median/max describes the log's length, not the server's
# behaviour, and reads as a 10-second operation when it is 7 milliseconds.
# The trailing `/N` is what tells them apart, so it is captured.
_PAIR = re.compile(
    r"\b([a-z][\w.]{1,23})\s*=\s*(-?\d+(?:\.\d+)?)\s*(t/s|ms|s|MiB|GiB|%)?(?:/(\d+))?"
)
_SEVERE = re.compile(
    r"\b(error|failed|failure|traceback|out of memory|oom|timed? ?out)\b", re.I
)
_WARN = re.compile(r"\b(warn|warning|deprecat|retry|retrying|slow)\b", re.I)
_IDLE = re.compile(r"all slots are idle|no tasks|waiting for", re.I)

# oMLX logs through Python's `logging`, so it states its own severity. Trust that
# over keyword matching: an INFO line that merely mentions a failed request is not
# an error, and counting it as one makes the digest cry wolf on a healthy run.
_LEVEL = re.compile(r"^[\d-]{8,10} [\d:,]{8,12} - [\w.]+ - (\w+) - ")

# Pairs worth reporting, in print order. Two backends name nothing alike:
# llama.cpp/Ollama emit `tg`/`pp`/`n_past` per token batch, oMLX emits cache
# phase timings and the token caps. Everything not named here is still harvested
# and listed under "other", so a third backend is legible before it is supported.
INTERESTING = (
    # llama.cpp / Ollama
    "tg",
    "pp",
    "n_past",
    "n_ctx",
    "n_decoded",
    "n_prompt_tokens",
    "lcp",
    # oMLX. max_tokens and request_max_tokens are the pair behind the truncation
    # failure that took eight days to close - a run where they disagree is the
    # whole diagnosis, and it is one line here.
    "max_tokens",
    "request_max_tokens",
    "boundary_capture_extract",
    "boundary_capture_sync",
    "boundary_snapshot_save",
    "store_cache_main_collect",
    "store_cache_worker_sync",
    "cleanup_finished_sync",
)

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
    unit: str = ""
    operations: int = 0

    @property
    def cumulative(self) -> bool:
        """A counter carrying its own operation count, rather than a sample."""
        return self.operations > 0

    def line(self) -> str:
        suffix = f" {self.unit}" if self.unit else ""
        if self.cumulative:
            each = self.high / self.operations if self.operations else 0.0
            return (
                f"{self.name}: {each:.3g}{suffix} per op "
                f"({self.high:g}{suffix} over {self.operations} ops, cumulative)"
            )
        if self.count == 1:
            return f"{self.name} = {self.high:g}{suffix} (one sample)"
        return (
            f"{self.name}: n={self.count} min={self.low:g} "
            f"median={self.median:g} p90={self.p90:g} max={self.high:g}{suffix}"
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


def _summarise(
    name: str, values: list[float], unit: str = "", operations: int = 0
) -> Series:
    ordered = sorted(values)
    return Series(
        name=name,
        count=len(ordered),
        low=ordered[0],
        median=_percentile(ordered, 0.5),
        p90=_percentile(ordered, 0.9),
        high=ordered[-1],
        operations=operations,
        unit=unit,
    )


def _severity(line: str) -> str:
    """ "error", "warning" or "" - from the log's own level field where it has one.

    A Python-logging line states its level, and that beats reading the message:
    oMLX logs `Chat completion: ... finish_reason=error_length` at INFO on a run
    that is behaving exactly as configured.
    """
    stated = _LEVEL.match(line)
    if stated:
        level = stated.group(1).upper()
        if level in ("ERROR", "CRITICAL", "FATAL"):
            return "error"
        if level == "WARNING":
            return "warning"
        return ""
    if _SEVERE.search(line):
        return "error"
    if _WARN.search(line):
        return "warning"
    return ""


def digest_text(
    text: str, source: str = "<text>", truncated: bool = False
) -> LogDigest:
    """Digest already-read log text. Split out so the parser is testable."""
    digest = LogDigest(source=source, truncated=truncated)
    harvested: dict[str, list[float]] = {}
    units: dict[str, str] = {}
    operations: dict[str, int] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        digest.lines += 1
        if _IDLE.search(line):
            digest.idle_markers += 1
        severity = _severity(line)
        if severity == "error":
            digest.error_total += 1
            if len(digest.errors) < KEEP_LINES:
                digest.errors.append(line[:300])
        elif severity == "warning":
            digest.warning_total += 1
            if len(digest.warnings) < KEEP_LINES:
                digest.warnings.append(line[:300])
        for key, value, unit, ops in _PAIR.findall(line):
            try:
                harvested.setdefault(key, []).append(float(value))
            except ValueError:
                continue
            if unit:
                units.setdefault(key, unit)
            if ops:
                # Counters only rise, so the last reading carries the whole run.
                operations[key] = max(operations.get(key, 0), int(ops))
    digest.series = {
        name: _summarise(name, values, units.get(name, ""), operations.get(name, 0))
        for name, values in harvested.items()
        if values
    }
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
    """Local model-server logs this machine might have, most likely first.

    Both supported backends rotate daily and keep the live file unsuffixed, so
    only the live file is a candidate; ``--log`` reaches a rotated one.
    """
    home = os.path.expanduser("~")
    return [
        p
        for p in (
            os.path.join(home, ".omlx", "logs", "server.log"),
            os.path.join(home, ".ollama", "logs", "server.log"),
            os.path.join(home, "Library", "Logs", "Ollama", "server.log"),
        )
        if os.path.isfile(p)
    ]


def crash_log() -> str:
    """A non-empty oMLX crash log, which is worth saying out loud when it exists."""
    path = os.path.join(os.path.expanduser("~"), ".omlx", "logs", "crash.log")
    try:
        return path if os.path.getsize(path) > 0 else ""
    except OSError:
        return ""


def stdout_logs() -> list[str]:
    """Where a backend's stdout lands, whichever way it was launched.

    A server that fails to *start* never writes its structured log at all - the
    bind error goes to stdout and nowhere else. That is exactly when someone runs
    `diag`, so "no log found" would be the least useful thing it could say. Not a
    digest candidate: this stream is startup noise plus the occasional fatal
    line, not metrics.

    Both launch modes are listed because the machine can be in either and the
    answer must not depend on which: `brew services` sends stdout to Homebrew's
    log directory, a hand-launched server to wherever it was redirected, for
    which `~/.omlx/logs/` is the natural home next to the structured log.
    """
    home = os.path.expanduser("~")
    return [
        p
        for p in (
            os.path.join(home, ".omlx", "logs", "stdout.log"),
            "/opt/homebrew/var/log/omlx.log",
            "/opt/homebrew/var/log/ollama.log",
        )
        if os.path.isfile(p)
    ]
