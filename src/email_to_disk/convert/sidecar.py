"""Single-file sidecar write: convert one attachment and record the result.

``convert_file`` is the unit of work the driver dispatches to each worker.
Everything here deals with one path at a time; batch orchestration,
history, and manifests live in ``driver.py``.

Sidecar naming: ``report.pdf`` → ``report.pdf.md``. A legacy ``report.md``
from before that rule is honoured as already-converted so upgrading does not
re-OCR existing archives. See ``ArchiveStorage.existing_sidecar_for``.

A sidecar a human corrected is never overwritten without being asked
([feature 41](../../../docs/features/41-a-correction-a-re-run-cannot-erase.md)):
``--force`` keeps it, and only ``discard_edits`` replaces it, after setting
the human's version aside as a hidden sibling.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import os
import threading
import time
from pathlib import Path

from email_to_disk.convert.base import (
    ConversionResult,
    display_path,
    emit,
    recording_ocr_headers,
)
from email_to_disk.convert.registry import ConverterRegistry, default_registry
from email_to_disk.archive.provenance import is_hand_edited, recorded_sidecar
from email_to_disk.archive.storage import (
    ArchiveStorage,
    atomic_write_text,
    is_broken_symlink,
)
from email_to_disk.settings import PipelineSettings

#: A sidecar left as it was because a human edited it. Not a failure and not a
#: skip: the run was free to replace it and did not. Never written to a
#: manifest - the folder's row is carried forward unchanged, digest included,
#: because re-recording an edited file's digest would erase its protection.
STATUS_KEPT_EDITED = "kept_edited"

# Two attachments can share one legacy sidecar (``report.pdf`` and
# ``report.docx`` both fall back to ``report.md``), so two workers may try to
# set the same file aside at once.
_SET_ASIDE_LOCK = threading.Lock()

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
    *,
    discard_edits: bool = False,
    accept: Callable[[ConversionResult], str | None] | None = None,
) -> tuple[str, Path, ConversionResult]:
    """Convert one attachment. Returns (record status, sidecar path, result).

    Record status is one of ``converted`` / ``skipped`` / ``failed`` /
    ``kept_edited``. This never raises: an extractor that blows up despite the
    fail-soft contract is caught here and recorded as a failure so the batch
    continues.

    A hand-edited sidecar comes back ``kept_edited`` with its own path, with
    or without ``overwrite``. ``discard_edits`` is the one way past that: the
    human's version is moved to ``.<name>.edited-<stamp>`` and the attachment
    is extracted again, whether or not ``overwrite`` is set - so that flag
    alone re-extracts exactly the edited sidecars and nothing else.

    ``accept`` sees a successful extraction before anything is written and
    returns a reason to refuse it, or None. A refusal is a failure that leaves
    the sidecar on disk exactly as it was.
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
    # Before extraction, for the same reason as the check above: a long OCR
    # whose result is then not written is the same outcome minus the minutes.
    set_aside: tuple[Path, Path] | None = None
    if existing is not None and edited_by_hand(existing):
        if not discard_edits:
            if overwrite:
                emit(
                    f" Kept hand-edited: {display_path(existing, settings)}"
                    f" (pass --discard-edits to replace it)"
                )
            return (
                STATUS_KEPT_EDITED,
                existing,
                ConversionResult.skipped(extractor.name, "Hand-edited sidecar kept"),
            )
        try:
            hidden = _set_aside(existing)
        except OSError as e:
            return (
                "failed",
                sidecar_path,
                ConversionResult.failure(
                    extractor.name,
                    f"Could not set the hand-edited {existing.name} aside, so it was"
                    f" not replaced: {e}",
                ),
            )
        if hidden is not None:
            emit(
                f" Set aside hand-edited: {display_path(existing, settings)} -> {hidden.name}"
            )
            set_aside = (existing, hidden)
        existing = None

    if existing is not None and not overwrite:
        if existing != sidecar_path:
            emit(
                f" Keeping legacy sidecar: {display_path(path, settings)} -> {existing.name}"
            )
        return (
            "skipped",
            existing,
            ConversionResult.skipped(extractor.name, "Sidecar already exists"),
        )

    result, took, headed = _extract(extractor, path, settings)
    shown = display_path(path, settings)

    if not result.ok:
        msg = (
            result.console_message
            or result.error_message
            or "Extraction produced no text"
        )
        if headed:
            emit(f"   ❌ {_own_name(path, settings)}{msg}{took}")
        else:
            emit(f"❌ Error converting [{shown}]: {msg}{took}")
        _restore(set_aside, settings)
        return "failed", sidecar_path, result

    refusal = accept(result) if accept is not None else None
    if refusal:
        if headed:
            emit(f"   ❌ {_own_name(path, settings)}{refusal}{took}")
        else:
            emit(f"❌ Error converting [{shown}]: {refusal}{took}")
        _restore(set_aside, settings)
        return "failed", sidecar_path, ConversionResult.failure(extractor.name, refusal)

    # An extractor improvement usually changes a handful of documents, not all
    # of them. Rewriting a sidecar whose text is byte-identical would refresh
    # its mtime anyway, which destroys the only cheap signal for "this
    # message's inputs actually changed" - the signal `summarize
    # --redo-changed-sources` uses to re-analyse the affected messages and
    # nothing else. So an unchanged result is left alone on disk.
    if _unchanged_on_disk(sidecar_path, result.text):
        # A transcript says how long the recording is here too, so a re-run
        # shows what the time went on.
        heard = f"; {result.detail}" if result.transcript is not None else ""
        if headed:
            emit(
                f"   👍 Unchanged: {sidecar_path.name} (re-extracted, same text{heard}){took}"
            )
        else:
            emit(f" Unchanged: {shown} (re-extracted, same text{heard}){took}")
        return "converted", sidecar_path, result

    try:
        atomic_write_text(sidecar_path, result.text)
    except OSError as e:
        if headed:
            emit(f"   ❌ Could not write {sidecar_path.name}: {e}")
        else:
            emit(f"❌ Error writing sidecar for [{shown}]: {e}")
        _restore(set_aside, settings)
        return (
            "failed",
            sidecar_path,
            ConversionResult.failure(extractor.name, f"Write failed: {e}"),
        )

    how = result.detail or ("OCR" if result.used_ocr else "Direct")
    if headed:
        emit(f"   👍 Converted ({how}) to {sidecar_path.name}{took}")
    else:
        emit(f" Converted ({how}): {shown} -> {sidecar_path.name}{took}")
    _note_if_large(shown, result.text)
    return "converted", sidecar_path, result


def _own_name(path: Path, settings: PipelineSettings) -> str:
    """``"video.jpg: "`` when several workers run, else "".

    A continuation sits under its own header only when one file is converted
    at a time; with several workers another file's lines can come between, so
    a failure, the one continuation naming no file, names its own. The other
    continuations already name the sidecar.
    """
    return f"{path.name}: " if settings.extraction.workers > 1 else ""


def _extract(
    extractor, path: Path, settings: PipelineSettings
) -> tuple[ConversionResult, str, bool]:
    """Run one extractor, saying so while it is slow.

    Returns the result, its duration note, and whether an OCR header was
    printed for ``path`` itself - which decides whether the result line is a
    continuation under it. The note is "" for a file read within
    ``SLOW_NOTICE_SECONDS`` - nearly all of them, whose lines stay as they
    were - and " in 2 min 10 s" for one that took longer. The watcher only
    waits and prints, so it costs nothing when the file is quick, and it is
    stopped before this returns.
    """
    interval = SLOW_NOTICE_SECONDS
    started = time.monotonic()
    done = threading.Event()
    shown = display_path(path, settings)

    def watch() -> None:
        while not done.wait(interval):
            emit(
                f" Still reading: {shown} ({_duration(time.monotonic() - started)} so far)"
            )

    watcher = threading.Thread(
        target=watch, name=f"slow notice: {path.name}", daemon=True
    )
    watcher.start()
    try:
        with recording_ocr_headers() as announced:
            result = extractor.to_markdown(path, settings)
    except Exception as e:
        # The Converter contract forbids this; belt and braces so one bad file
        # can never take down the run.
        result = ConversionResult.failure(
            extractor.name, f"Unhandled extractor error: {e}"
        )
    finally:
        done.set()
        watcher.join()
    elapsed = time.monotonic() - started
    took = f" in {_duration(elapsed)}" if elapsed >= interval else ""
    return result, took, Path(path) in announced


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


def edited_by_hand(sidecar: Path) -> bool:
    """Whether the folder's manifest says this sidecar no longer holds what convert wrote."""
    return is_hand_edited(recorded_sidecar(sidecar.parent, sidecar.name), sidecar)


def edited_copy_name(sidecar_name: str, moment: datetime | None = None) -> str:
    """``.report.pdf.md.edited-20261017-101200``: hidden, so never read as input.

    The leading dot is what ``is_pipeline_output`` and the index's role rules
    already treat as the pipeline's own, and the name does not end in ``.md``,
    so no Markdown glob and no sidecar-name rule can take it for a document.
    """
    stamp = (moment or datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f".{sidecar_name}.edited-{stamp}"


def _set_aside(sidecar: Path) -> Path | None:
    """Move a hand-edited sidecar to a hidden sibling. Never overwrites a copy.

    Returns the copy's path, or None when the file is already gone - another
    worker set aside the same legacy sidecar first, and there is nothing left
    here to protect.
    """
    with _SET_ASIDE_LOCK:
        if not sidecar.exists():
            return None
        base = edited_copy_name(sidecar.name)
        target = sidecar.with_name(base)
        counter = 2
        while target.exists() or target.is_symlink():
            target = sidecar.with_name(f"{base}-{counter}")
            counter += 1
        sidecar.rename(target)
        return target


def _restore(set_aside: tuple[Path, Path] | None, settings: PipelineSettings) -> None:
    """Put a set-aside human version back when nothing replaced it.

    ``--discard-edits`` asks for the fresh extraction *instead of* the human's
    text, not for no text at all: a failed extraction would otherwise leave the
    unit without this document until someone found the hidden copy.
    """
    if set_aside is None:
        return
    original, hidden = set_aside
    with _SET_ASIDE_LOCK:
        if original.exists() or original.is_symlink():
            emit(
                f"⚠️  Kept {display_path(hidden, settings)}: {original.name} exists again,"
                f" so it was not put back"
            )
            return
        try:
            hidden.rename(original)
        except OSError as e:
            emit(
                f"⚠️  Could not put {display_path(hidden, settings)} back as"
                f" {original.name}: {e}"
            )
            return
    emit(
        f" Restored hand-edited: {display_path(original, settings)} (nothing replaced it)"
    )


def _unchanged_on_disk(sidecar_path: Path, text: str) -> bool:
    """True when the sidecar already holds exactly this text."""
    if not sidecar_path.exists():
        return False
    try:
        return sidecar_path.read_text(encoding="utf-8") == text
    except OSError:
        return False


def _note_if_large(shown: str, text: str) -> None:
    if len(text) < LARGE_DOCUMENT_NOTICE_CHARS:
        return
    emit(
        f" ℹ️ Large document: {shown} produced {len(text):,} characters"
        f" ({len(text) / 1024:.0f} KiB) of Markdown. It is written in full;"
        f" the analysis stage will split it into chunks."
    )
