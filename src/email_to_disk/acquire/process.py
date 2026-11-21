"""After an import: convert and summarize only the units this run wrote."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.convert.driver import run_extraction
from email_to_disk.convert.speech import UnknownEngine
from email_to_disk.settings import PipelineSettings


def archive_relative(output_dir: Path, unit_dir: Path) -> str:
    """Path as ``--unit`` accepts it: relative to the archive root, not a stream tree."""
    # Path arithmetic only: no moment is filed, so no zone is needed.
    return ArchiveStorage(output_dir, zone=None).relative_dir(unit_dir)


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
) -> None:
    """Convert then summarize the named units; do not walk the rest of the archive.

    Empty means this import wrote nothing new, so both stages are skipped
    rather than falling through to a full walk. ``--redo-changed-sources`` is
    on so a chat ``--refresh`` that rewrote a body is re-analysed; a brand-new
    unit has no analysis yet, so the flag is a no-op there.
    """
    only = _tokens(settings, unit_dirs)
    if not only:
        print("No new units to convert or summarize.")
        return
    print(f"\nConvert and summarize {len(only)} new unit(s) only.")
    try:
        history = run_extraction(settings, only_units=only)
    except UnknownEngine as e:
        # Nothing was converted, so nothing is summarized either: an analysis
        # made now would be one without its attachments' text.
        print(str(e))
        raise SystemExit(1) from None
    heard = sum(record.heard_files for record in history.records)
    if heard:
        files = "audio file" if heard == 1 else "audio files"
        print(f"Transcribed {heard:,} {files} of these units, on this machine.")
    process_mailbox_timeline(
        settings,
        only_units=only,
        redo_changed_sources=True,
    )
    print("Next: 'index' if you query this archive.")
