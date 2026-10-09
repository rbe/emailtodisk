"""Single-file sidecar write: convert one attachment and record the result.

``convert_file`` is the unit of work the driver dispatches to each worker.
Everything here deals with one path at a time; batch orchestration,
history, and manifests live in ``driver.py``.

Sidecar naming: ``report.pdf`` → ``report.pdf.md``. A legacy ``report.md``
from before that rule is honoured as already-converted so upgrading does not
re-OCR existing archives. See ``ArchiveStorage.existing_sidecar_for``.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from email_to_disk.convert.base import ConversionResult, emit
from email_to_disk.convert.registry import ConverterRegistry, default_registry
from email_to_disk.archive.storage import (
    ArchiveStorage,
    atomic_write_text,
    is_broken_symlink,
)
from email_to_disk.settings import PipelineSettings

# Documents past this size get a printed heads-up that the analysis stage will
# chunk them. Nothing is truncated - this is purely informational.
LARGE_DOCUMENT_NOTICE_CHARS = 100_000

#: A file still being read after this many seconds says so, and again after
#: each further interval. A line is printed when a file is *done*, so without
#: this a long OCR left the previous file's line on screen and looked like a
#: hang on that file. Read at call time, so tests can shorten it.
SLOW_NOTICE_SECONDS = 20.0


def convert_file(
        path: Path,
        settings: PipelineSettings,
        registry: ConverterRegistry | None = None,
        overwrite: bool = False,
) -> tuple[str, Path, ConversionResult]:
    """Convert one attachment. Returns (record status, sidecar path, result).

    Record status is one of ``converted`` / ``skipped`` / ``failed``. This
    never raises: an extractor that blows up despite the fail-soft contract is
    caught here and recorded as a failure so the batch continues.
    """
    registry = registry or default_registry()
    sidecar_path = ArchiveStorage.sidecar_path_for(path)
    extractor = registry.for_path(path)

    if is_broken_symlink(path):
        # Named here rather than left to the extractor's own read error, which
        # would report it as an unhandled failure and bury the one detail that
        # makes it actionable: the link's target is what is missing, not the
        # attachment's content.
        return (
            "failed",
            sidecar_path,
            ConversionResult.failure(
                extractor.name if extractor is not None else "none",
                f"Broken symlink: {path.name} points at {os.readlink(path)}, which does not exist",
            ),
        )

    if extractor is None:
        return (
            "failed",
            sidecar_path,
            ConversionResult.failure(
                "none", f"No extractor registered for {path.suffix or 'this file'}"
            ),
        )

    if extractor is registry.skip_converter:
        result = extractor.to_markdown(path, settings)
        return "skipped", sidecar_path, result

    # Checked before extraction rather than before the write: OCR-ing a scan for
    # minutes and then refusing to store the text is the same loss of work as
    # not looking at all, minus the minutes. The only path in this codebase that
    # could destroy a user's bytes went through here - `--force` skips the
    # already-converted check below and writes onto `sidecar_path` regardless,
    # so a user who attached or imported a file named `report.pdf.md` lost it to
    # the remedy for an unrelated bug.
    if sidecar_path.name in ArchiveStorage.recorded_input_names(path.parent):
        return (
            "failed",
            sidecar_path,
            ConversionResult.failure(
                extractor.name,
                f"Cannot convert {path.name}: its sidecar would be {sidecar_path.name},"
                f" which acquisition recorded as a document of this unit. Rename the"
                f" attachment, or move that document, and convert again.",
            ),
        )

    existing = ArchiveStorage.existing_sidecar_for(path)
    if existing is not None and not overwrite:
        if existing != sidecar_path:
            emit(f" Keeping legacy sidecar: {path.name} -> {existing.name}")
        return (
            "skipped",
            existing,
            ConversionResult.skipped(extractor.name, "Sidecar already exists"),
        )

    result, took = _extract(extractor, path, settings)

    if not result.ok:
        msg = result.error_message or "Extraction produced no text"
        emit(f"❌ Error converting [{path}]: {msg}{took}")
        return "failed", sidecar_path, result

    # An extractor improvement usually changes a handful of documents, not all
    # of them. Rewriting a sidecar whose text is byte-identical would refresh
    # its mtime anyway, which destroys the only cheap signal for "this
    # message's inputs actually changed" - the signal `summarize
    # --redo-changed-sources` uses to re-analyse the affected messages and
    # nothing else. So an unchanged result is left alone on disk.
    if _unchanged_on_disk(sidecar_path, result.text):
        emit(f" Unchanged: {path.name} (re-extracted, same text){took}")
        return "converted", sidecar_path, result

    try:
        atomic_write_text(sidecar_path, result.text)
    except OSError as e:
        emit(f"❌ Error writing sidecar for [{path}]: {e}")
        return "failed", sidecar_path, ConversionResult.failure(extractor.name, f"Write failed: {e}")

    how = result.detail or ("OCR" if result.used_ocr else "Direct")
    emit(f" Converted ({how}): {path.name} -> {sidecar_path.name}{took}")
    _note_if_large(path, result.text)
    return "converted", sidecar_path, result


def _extract(extractor, path: Path, settings: PipelineSettings) -> tuple[ConversionResult, str]:
    """Run one extractor, saying so while it is slow. Returns the result and its duration note.

    The note is "" for a file read within ``SLOW_NOTICE_SECONDS`` - nearly
    all of them, whose lines stay as they were - and " in 2 min 10 s" for one
    that took longer. The watcher only waits and prints, so it costs nothing
    when the file is quick, and it is stopped before this returns.
    """
    interval = SLOW_NOTICE_SECONDS
    started = time.monotonic()
    done = threading.Event()

    def watch() -> None:
        while not done.wait(interval):
            emit(f" Still reading: {path.name} ({_duration(time.monotonic() - started)} so far)")

    watcher = threading.Thread(target=watch, name=f"slow notice: {path.name}", daemon=True)
    watcher.start()
    try:
        result = extractor.to_markdown(path, settings)
    except Exception as e:
        # The Converter contract forbids this; belt and braces so one bad file
        # can never take down the run.
        result = ConversionResult.failure(extractor.name, f"Unhandled extractor error: {e}")
    finally:
        done.set()
        watcher.join()
    elapsed = time.monotonic() - started
    return result, (f" in {_duration(elapsed)}" if elapsed >= interval else "")


def _duration(seconds: float) -> str:
    """``45 s``, ``2 min 10 s``, ``1 h 3 min``."""
    whole = int(seconds)
    if whole < 60:
        return f"{whole} s"
    minutes, secs = divmod(whole, 60)
    if minutes < 60:
        return f"{minutes} min {secs} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min"


def _unchanged_on_disk(sidecar_path: Path, text: str) -> bool:
    """True when the sidecar already holds exactly this text."""
    if not sidecar_path.exists():
        return False
    try:
        return sidecar_path.read_text(encoding="utf-8") == text
    except OSError:
        return False


def _note_if_large(path: Path, text: str) -> None:
    if len(text) < LARGE_DOCUMENT_NOTICE_CHARS:
        return
    emit(
        f" ℹ️ Large document: {path.name} produced {len(text):,} characters"
        f" ({len(text) / 1024:.0f} KiB) of Markdown. It is written in full;"
        f" the analysis stage will split it into chunks."
    )
