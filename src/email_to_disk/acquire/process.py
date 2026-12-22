"""After an import: convert and summarize only the units this run wrote."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.convert.driver import run_extraction
from email_to_disk.run_watch import UNWATCHED, RunWatch
from email_to_disk.settings import PipelineSettings


def _tokens(
    settings: PipelineSettings, unit_dirs: Sequence[str | Path | None]
) -> tuple[str, ...]:
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    tokens: list[str] = []
    seen: set[str] = set()
    for item in unit_dirs:
        if item is None:
            continue
        if isinstance(item, Path):
            token = storage.relative_dir(item)
        else:
            token = str(item).strip().rstrip("/\\")
        if not token or token in seen:
            continue
        seen.add(token)
        tokens.append(token)
    return tuple(tokens)


def process_new_units(
    settings: PipelineSettings,
    unit_dirs: Sequence[str | Path | None],
    watch: RunWatch = UNWATCHED,
    summarizes: bool = True,
) -> None:
    """Convert then summarize the named units; do not walk the rest of the archive.

    Empty means this import wrote nothing new, so both stages are skipped
    rather than falling through to a full walk. ``--redo-changed-sources`` is
    on so a chat ``--refresh`` that rewrote a body is re-analysed; a brand-new
    unit has no analysis yet, so the flag is a no-op there. Without
    ``summarizes`` the units are only converted.
    """
    only = _tokens(settings, unit_dirs)
    if not only:
        print("No new units to convert or summarize.")
        return
    steps = "Convert and summarize" if summarizes else "Convert"
    print(f"\n{steps} {len(only)} new unit(s) only.")
    # Raises `speech.UnknownEngine` before anything is converted, and so before
    # anything is summarized: an analysis made now would lack its attachments'
    # text. The CLI prints it and exits; the workshop answers its request.
    history = run_extraction(settings, only_units=only, watch=watch)
    heard = sum(record.heard_files for record in history.records)
    if heard:
        files = "audio file" if heard == 1 else "audio files"
        print(f"Transcribed {heard:,} {files} of these units, on this machine.")
    if watch.stopped():
        # `convert` has read the stop request and deleted it, so `summarize`
        # would run to its end.
        print("Stopped before summarize.")
        return
    if not summarizes:
        print("Next: 'summarize', when a model server is in reach.")
        return
    process_mailbox_timeline(
        settings,
        only_units=only,
        redo_changed_sources=True,
        watch=watch,
    )
    print("Next: 'index' if you query this archive.")
