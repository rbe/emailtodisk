"""Bring the ``unit_metadata.json`` of older units up to what acquisition writes now.

``corpus upgrade`` is the one command for such a rewrite (ADR-0005). Today it
has one upgrade: a page that ``import-url`` fetched before the kind
``webpage`` existed says ``kind: document`` with a ``source_url``, and gets
``kind: webpage``. It writes metadata only: no body, no analysis, no model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import UnitKind, UnitMetadata, write_json_document


@dataclass
class UpgradeReport:
    """The units ``upgrade`` rewrote, or would rewrite on a dry run."""

    webpages: list[Path] = field(default_factory=list)


def needs_webpage_kind(unit: UnitMetadata) -> bool:
    """A fetched page that an older ``import-url`` recorded as a document."""
    return (
        unit.kind_recorded
        and unit.kind is UnitKind.DOCUMENT
        and bool(unit.source_url.strip())
    )


def upgrade_archive(storage: ArchiveStorage, *, dry_run: bool) -> UpgradeReport:
    """Rewrite each unit that ``needs_webpage_kind``; on ``dry_run`` only list it."""
    report = UpgradeReport()
    for unit_dir in storage.list_unit_dirs():
        unit = ArchiveStorage.read_metadata(unit_dir, archive_root=storage.archive_root)
        if unit is None or not needs_webpage_kind(unit):
            continue
        report.webpages.append(unit_dir)
        if not dry_run:
            metadata = dict(unit.raw)
            metadata["kind"] = UnitKind.WEBPAGE.value
            write_json_document(ArchiveStorage.unit_metadata_path(unit_dir), metadata)
    return report


def run_upgrade(settings, args=None) -> None:
    """``corpus upgrade [--dry-run]``."""
    dry_run = bool(getattr(args, "dry_run", False)) if args is not None else False
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    report = upgrade_archive(storage, dry_run=dry_run)
    verb = "Would set" if dry_run else "Set"
    for unit_dir in report.webpages:
        print(f"  {verb} kind webpage: {shown_path(unit_dir, storage.archive_root)}")
    count = len(report.webpages)
    if not count:
        print("Nothing to upgrade.")
    elif dry_run:
        print(f"\nDry run: {count} unit(s) would be upgraded. Nothing was written.")
    else:
        print(f"\n{count} unit(s) upgraded. Run 'corpus index' to rebuild the index.")
