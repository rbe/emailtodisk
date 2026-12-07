"""Assemble a bounded, redacted diagnostic bundle.

Replaces the habit this file was written for: pasting a whole run log into a
conversation. Four of those pastes ran to 330,000 characters between them and
carried, between them, about forty numbers that mattered. This writes those
numbers to a file small enough to read.

Nothing here runs a pipeline stage. Every source is a file already on disk, a
setting already resolved, or a local command that reports the machine.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import ANALYSIS_FILENAME, iter_unit_dirs
from email_to_disk.diag import backend_log, machine
from email_to_disk.diag.redact import redact
from email_to_disk.settings import PipelineSettings

MAX_UNITS_SCANNED = 20_000


def archive_facts(output_dir: Path) -> list[machine.Fact]:
    """Date-folder, unit and analysis counts, without descending into attachments.

    A unit sits at ``<period>/<unit>`` (chat, imports) or
    ``<account>/<folder>/<period>/<unit>`` (mail), and the levels below it are
    attachments, so the walk is ``iter_unit_dirs``'s, which stops at each
    unit. A fixed two-level scan counted an account directory as a date
    folder and a folder directory as a unit (wave 92). A date folder is any
    directory a unit sits in, so the same day under two streams counts twice.
    """
    root = str(output_dir)
    if not os.path.isdir(root):
        return [machine.Fact("Archive", f"{output_dir} does not exist yet")]
    try:
        with os.scandir(root):
            pass
    except OSError as exc:
        return [machine.Fact("Archive", f"unreadable: {exc.strerror or exc}")]
    periods: set[Path] = set()
    units = analyses = 0
    for unit in iter_unit_dirs(root):
        units += 1
        periods.add(unit.parent)
        if (unit / ANALYSIS_FILENAME).is_file():
            analyses += 1
        if units >= MAX_UNITS_SCANNED:
            break
    unanalysed = units - analyses
    return [
        machine.Fact("Root", str(output_dir)),
        machine.Fact("Date folders", str(len(periods))),
        machine.Fact(
            "Units", f"{units}{'+ (scan capped)' if units >= MAX_UNITS_SCANNED else ''}"
        ),
        machine.Fact("Analysed", f"{analyses} ({unanalysed} without analysis.json)"),
    ]


def _facts_block(title: str, facts: list[machine.Fact]) -> list[str]:
    if not facts:
        return []
    width = max(len(f.label) for f in facts)
    lines = [f"## {title}", ""]
    lines += [f"    {f.label.ljust(width)}  {f.value}" for f in facts]
    lines.append("")
    return lines


def _log_block(digest: backend_log.LogDigest) -> list[str]:
    lines = [f"## Backend log — {digest.source}", ""]
    if digest.empty and not digest.errors:
        lines += ["    no log found; pass --log PATH to point at one"]
        # A server that never started has no structured log to find, and this is
        # the moment someone is looking. Say where the bind error went.
        lines += [
            f"    a server that failed to start logs here instead: {p}"
            for p in backend_log.stdout_logs()
        ]
        lines.append("")
        return lines
    lines.append(
        f"    {digest.lines} lines read{' (tail only)' if digest.truncated else ''}"
    )
    if digest.idle_markers:
        lines.append(f"    {digest.idle_markers} idle markers")
    crash = backend_log.crash_log()
    if crash:
        lines.append(f"    crash log is NOT empty: {crash}")
    lines.append("")
    named = [digest.series[k] for k in backend_log.INTERESTING if k in digest.series]
    if named:
        lines += ["    Metrics — samples as distributions, counters per operation:", ""]
        lines += [f"      {s.line()}" for s in named]
        lines.append("")
    others = sorted(set(digest.series) - set(backend_log.INTERESTING))
    if others:
        lines += [f"    Other metrics seen: {', '.join(others[:20])}", ""]
    if digest.errors:
        lines.append(
            f"    Errors ({digest.error_total} total, first {len(digest.errors)}):"
        )
        lines += [f"      {line}" for line in digest.errors]
        lines.append("")
    if digest.warnings:
        lines.append(
            f"    Warnings ({digest.warning_total} total, first {len(digest.warnings)}):"
        )
        lines += [f"      {line}" for line in digest.warnings]
        lines.append("")
    return lines


def build_bundle(settings: PipelineSettings, log_path: str | None = None) -> str:
    """Render the bundle as Markdown. Redaction is applied to the whole text."""
    if log_path:
        digest = backend_log.digest_file(log_path)
    else:
        found = backend_log.candidate_logs()
        digest = (
            backend_log.digest_file(found[0])
            if found
            else backend_log.LogDigest(source="none found")
        )

    lines = [
        "# Diagnostic bundle",
        "",
        f"Generated {datetime.now().isoformat(timespec='seconds')}. "
        "Local reads only — no stage was run and no model was called.",
        "",
    ]
    lines += _facts_block(
        "Machine", machine.host_facts() + machine.provider_facts(settings.llm.provider)
    )
    lines += _facts_block("Transcription", machine.speech_facts(settings))
    lines += _facts_block(
        "Settings that govern a run", machine.settings_facts(settings)
    )
    lines += _facts_block("Archive", archive_facts(settings.output_dir))
    lines += _log_block(digest)
    lines += [
        "---",
        "",
        "Addresses, account numbers, phone numbers and unit names are replaced with",
        "placeholders. Read it before sharing it: redaction is a filter, not a promise.",
        "",
    ]
    return redact("\n".join(lines))


def write_bundle(settings: PipelineSettings, log_path: str | None = None) -> Path:
    """Write the bundle under ``.bench/diag/`` and return its path."""
    text = build_bundle(settings, log_path=log_path)
    out_dir = Path(".bench") / "diag"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = out_dir / f"diag-{stamp}.md"
    path.write_text(text, encoding="utf-8")
    return path


def report_diag(
    settings: PipelineSettings, log_path: str | None = None, echo: bool = False
) -> Path:
    """Write the bundle, then say where it is (and optionally print it)."""
    path = write_bundle(settings, log_path=log_path)
    text = path.read_text(encoding="utf-8")
    if echo:
        print(text)
    else:
        print(text.split("## Backend log")[0].rstrip())
        print()
    print(
        f"Wrote {shown_path(path, settings.output_dir)} "
        f"({len(text.splitlines())} lines, {len(text)} characters)."
    )
    print("Read it before sharing it.")
    return path
