"""File an existing unit as knowledge or correspondence.

Acquisition writes ``register`` once. The operator can get that wrong
(a URL imported as a letter). This command rewrites the flag on
``unit_metadata.json``, then does the cheap follow-up that Query actually
reads: knowledge re-summarises without a model so invented events go
away; correspondence is queued on Redo so a later ``summarize --unit
--force`` can extract obligations. The index is rebuilt either way.

Feature 37.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from email_to_disk.archive.annotations import AnnotationError, find_unit_dir
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import write_json_document
from email_to_disk.archive.units import (
    REGISTER_KNOWLEDGE,
    REGISTERS,
    unit_register,
)
from email_to_disk.settings import PipelineSettings


class RefileError(Exception):
    """The unit cannot be filed. ``status`` is the workshop HTTP code."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class RefileResult:
    path: str
    register: str
    previous: str
    summarized: bool
    queued_redo: bool
    note: str = ""


def write_register(
    unit_dir: Path, register: str, archive_root: str | Path | None = None
) -> str:
    """Set ``register`` on this unit's metadata. Returns the previous value."""
    wanted = str(register or "").strip()
    if wanted not in REGISTERS:
        raise RefileError(
            "register is knowledge or correspondence.",
            status=400,
        )
    metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root)
    if metadata is None:
        raise RefileError("No unit_metadata.json in that folder.", status=400)
    previous = unit_register(metadata)
    metadata["register"] = wanted
    path = ArchiveStorage.unit_metadata_path(unit_dir)
    write_json_document(path, metadata)
    return previous


def refile_unit(settings: PipelineSettings, token: str, register: str) -> RefileResult:
    """Rewrite the flag, refresh knowledge analysis, rebuild the index."""
    needle = str(token or "").strip()
    if not needle:
        raise RefileError(
            "refile needs a unit folder name or an archive-relative path.",
            status=400,
        )
    wanted = str(register or "").strip()
    if wanted not in REGISTERS:
        raise RefileError(
            "register is knowledge or correspondence.",
            status=400,
        )
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    try:
        unit_dir = find_unit_dir(storage, needle)
    except AnnotationError as exc:
        message = str(exc)
        status = 404 if message.startswith("No unit") else 400
        raise RefileError(message, status=status) from exc
    previous = write_register(unit_dir, wanted, storage.archive_root)
    relative = storage.relative_dir(unit_dir)
    summarized = False
    queued_redo = False
    note = ""
    if wanted == REGISTER_KNOWLEDGE:
        from email_to_disk.analysis.pipeline import process_mailbox_timeline

        job = replace(settings, output_dir=Path(storage.base_path), force=True)
        outcome = process_mailbox_timeline(job, only_units=(relative,))
        summarized = not (outcome.failed or outcome.unreadable)
        if outcome.failed:
            note = (
                "The register changed, but the knowledge analysis could not be "
                "written. Run summarize --unit with --force for this unit."
            )
        elif outcome.unreadable:
            note = (
                "The register changed, but analysis.json of this unit could not be "
                "read and is left as it is."
            )
        elif outcome.unrendered:
            note = "unit_summary.md could not be written. Run render to write it."
    elif previous == REGISTER_KNOWLEDGE:
        queued_redo, note = _queue_correspondence(storage, relative)
    from email_to_disk.index.build import build_index_for

    build_index_for(settings, storage)
    return RefileResult(
        path=relative,
        register=wanted,
        previous=previous,
        summarized=summarized,
        queued_redo=queued_redo,
        note=note,
    )


def run_refile(settings: PipelineSettings, args=None) -> None:
    """``corpus refile UNIT --register knowledge``."""
    token = str(getattr(args, "unit", "") or "") if args is not None else ""
    register = str(getattr(args, "register", "") or "") if args is not None else ""
    if not token:
        print("refile needs a unit: corpus refile UNIT --register knowledge")
        return
    if not register:
        print("refile needs --register knowledge or --register correspondence.")
        return
    try:
        result = refile_unit(settings, token, register)
    except RefileError as exc:
        print(str(exc))
        return
    print(f"Filed {result.path} as {result.register} (was {result.previous}).")
    if result.summarized:
        print("Knowledge analysis rewritten; index rebuilt.")
    elif result.queued_redo:
        print("Queued on Redo. summarize --unit --force when you want obligations.")
    else:
        print("Index rebuilt.")
    if result.note:
        print(result.note)


def _queue_correspondence(storage: ArchiveStorage, relative: str) -> tuple[bool, str]:
    from email_to_disk.index.reanalyze import (
        REANALYZE_FILENAME,
        add_unit,
        load_document,
        write_document,
    )

    path = storage.base_path / REANALYZE_FILENAME
    document = load_document(path)
    if document is None:
        return (
            False,
            "reanalyze.json exists but is not readable JSON; not queued on Redo.",
        )
    write_document(path, add_unit(document, relative, reason="filed as correspondence"))
    return True, ""
