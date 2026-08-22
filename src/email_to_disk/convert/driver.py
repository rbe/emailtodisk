"""Batch orchestration: walk the mailbox, dispatch per-file conversion, record history.

Sidecars are written next to the attachment as ``<original name>.md``
(``report.pdf`` -> ``report.pdf.md``). A legacy ``report.md`` from before that
rule existed is honoured as already-converted, so upgrading does not re-OCR an
existing archive. See ``ArchiveStorage.existing_sidecar_for``.

Extraction writes the **full** Markdown, however large. Splitting documents for
a model's context window is the analysis stage's job (it owns
``email_to_disk.llm.chunking``); truncating here would throw away text that
stage is perfectly capable of handling. Very large documents only get a printed
notice so the user is not surprised later.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from email_to_disk.archive import control
from email_to_disk.convert.base import ConversionResult, emit
from email_to_disk.convert.registry import ConverterRegistry, default_registry
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    merged_manifest,
    render_manifest,
    sidecar_shows_ocr,
)
from email_to_disk.settings import PipelineSettings, build_overrides
from email_to_disk.archive import timestamps
from email_to_disk.archive.storage import (
    ConversionHistory,
    ConversionRecord,
    ArchiveStorage,
    atomic_write_text,
)
from email_to_disk.convert.sidecar import (
    LARGE_DOCUMENT_NOTICE_CHARS,
    convert_file,
)


def _normalise_only(only: tuple[str, ...] | list[str] | None) -> set[str] | None:
    """Turn --only values ('pdf', '.PDF', 'pdf,docx') into a lowercase suffix set."""
    if not only:
        return None
    suffixes: set[str] = set()
    for item in only:
        for part in str(item).split(","):
            part = part.strip().lower()
            if not part:
                continue
            suffixes.add(part if part.startswith(".") else f".{part}")
    return suffixes or None


def run_extraction(
        settings: PipelineSettings,
        registry: ConverterRegistry | None = None,
        only: tuple[str, ...] | list[str] | None = None,
) -> ConversionHistory:
    """Convert every convertible attachment under ``settings.output_dir``."""
    registry = registry or default_registry()
    overwrite = settings.force
    verbose = settings.verbose
    retry_failed_only = settings.retry_failed

    storage = ArchiveStorage(settings.output_dir)

    known_suffixes = registry.suffixes()
    only_suffixes = _normalise_only(only)
    if only_suffixes is not None:
        unknown = only_suffixes - known_suffixes
        if unknown:
            print(f"Warning: no extractor is registered for {', '.join(sorted(unknown))}")
        known_suffixes = known_suffixes & only_suffixes
        print(
            f"Only processing {', '.join(sorted(known_suffixes))} - this run's history "
            f"will describe those formats alone, so 'stats' will under-report until a "
            f"full 'convert' rebuilds it. Nothing on disk is removed."
        )

    all_files = storage.find_convertible_attachments(known_suffixes)

    if retry_failed_only:
        targets = storage.get_unconverted_or_failed_attachments(known_suffixes)
        print(
            f"Retry Mode: Found {len(targets)} failed or unconverted attachment(s)"
            " for reprocessing."
        )
    else:
        targets = all_files

    history = storage.load_history()
    history.total_found = len(all_files)
    history.records.clear()

    if not targets:
        print("No attachments to process.")
        storage.save_history(history)
        print_stats_summary(history, storage=storage, verbose=verbose)
        return history

    target_set = set(targets)
    converted, skipped, failed = 0, 0, 0
    workers = max(1, settings.extraction.workers)

    def process(path: Path) -> tuple[str, Path, ConversionResult]:
        if path in target_set or overwrite:
            return convert_file(
                path,
                settings,
                registry=registry,
                overwrite=(overwrite or retry_failed_only),
            )
        existing = storage.existing_sidecar_for(path)
        extractor = registry.for_path(path)
        name = extractor.name if extractor is not None else "none"
        if existing is not None:
            return "skipped", existing, ConversionResult.skipped(name, "Sidecar already exists")
        return (
            "failed",
            ArchiveStorage.sidecar_path_for(path),
            ConversionResult.failure(name, "No valid Markdown sidecar found"),
        )

    stopped_early = False

    def process_with_control(path):
        """One file, unless the run has been paused or stopped meanwhile.

        Checked inside the worker rather than before the pool, because
        `pool.map` submits everything at once - a check outside would only ever
        see the state at submission time. A stopped run returns each remaining
        file untouched, which reads downstream as "not converted" rather than
        as a failure.
        """
        nonlocal stopped_early
        state = control.wait_while_paused(settings.output_dir)
        if state.is_stopping:
            stopped_early = True
            return ("skipped", ArchiveStorage.sidecar_path_for(path), None)
        return process(path)

    if workers > 1:
        print(f"Converting with {workers} workers.")
        with ThreadPoolExecutor(max_workers=workers) as pool:
            # Results are collected into a dict and read back below in
            # `all_files` order, never in completion order. Two runs over the
            # same mailbox must produce byte-identical conversion_history.json,
            # or `stats` starts varying between runs for no reason and a diff
            # of the history stops meaning anything.
            outcomes = dict(zip(all_files, pool.map(process_with_control, all_files)))
    else:
        outcomes = {path: process_with_control(path) for path in all_files}

    if stopped_early:
        # Cleared here because the stop has now been honoured: leaving the file
        # in place would make the next `convert` stop before converting
        # anything, which reads as the stage having nothing left to do.
        control.clear(settings.output_dir)
        print(
            "\n⏹  Stopped early. Files not yet converted are untouched; re-run the "
            "same command to continue."
        )

    # Collected here and written once per directory below, rather than from
    # inside `process`: the workers run concurrently and would race each other
    # over one shared file per folder.
    manifest_records: dict[Path, dict[str, SidecarRecord]] = {}

    for path in all_files:
        status, sidecar, result = outcomes[path]
        if result is None:
            # Left untouched by a stop; nothing to record, and the next run
            # picks it up exactly as it would have without this one.
            continue
        history.records.append(
            ConversionRecord(
                # Not path.resolve(): discovery already resolved what could be
                # resolved, and re-resolving a broken symlink here reports the
                # missing *target* instead of the attachment sitting in the
                # mailbox - the exact misnaming that admitting broken symlinks
                # to discovery was meant to fix.
                source_path=str(path),
                sidecar_path=str(sidecar),
                status=status,
                timestamp=timestamps.now(),
                error_message=result.error_message,
                extractor=result.extractor or None,
                used_ocr=result.used_ocr,
                page_count=result.page_count,
            )
        )

        # Recorded for a skip as well as a conversion. A skip means "the
        # sidecar is already there", which is the same fact - and recording it
        # is what lets one `convert` over an archive written before this
        # feature end up with a complete record, without re-extracting a
        # single document.
        if status in ("converted", "skipped") and sidecar.exists():
            # A skip ran no extractor, so `result.used_ocr` is the dataclass
            # default and means "not measured" - writing it as False recorded a
            # negative nothing had checked, and because a recorded value
            # suppresses the marker scan downstream, it *hid* the evidence that
            # said otherwise (bug 53). The sidecar's own markers are what the
            # skip path has to go on, and they are exactly what it should use.
            used_ocr = (
                sidecar_shows_ocr(sidecar) if status == "skipped" else result.used_ocr
            )
            manifest_records.setdefault(sidecar.parent, {})[sidecar.name] = SidecarRecord(
                source_file=path.name,
                extractor=result.extractor or "",
                used_ocr=used_ocr,
                generated_at=timestamps.now(),
            )

        if status == "converted":
            converted += 1
        elif status == "skipped":
            skipped += 1
        elif status == "failed":
            failed += 1

    _write_manifests(manifest_records)

    history.converted = converted
    history.skipped = skipped
    history.failed = failed

    storage.save_history(history)
    print_stats_summary(history, storage=storage, verbose=verbose)
    return history


def _write_manifests(by_directory: dict[Path, dict[str, SidecarRecord]]) -> None:
    """Merge this run's records into each directory's manifest, one write each.

    A failure to write one is reported and does not stop the run: the manifest
    makes later readings *better*, and losing the whole conversion because a
    folder is read-only would be a worse trade than losing the record. The
    heuristic that existed before this is still there to fall back on.
    """
    for directory, records in by_directory.items():
        merged = merged_manifest(directory, records)
        try:
            atomic_write_text(directory / SIDECAR_MANIFEST_NAME, render_manifest(merged))
        except OSError as e:
            emit(f"⚠️  Could not record sidecar provenance in {directory.name}: {e}")


def print_stats_summary(
        history: ConversionHistory,
        storage: ArchiveStorage | None = None,
        verbose: bool = False,
):
    print("\n" + "=" * 45)
    print("    ATTACHMENT EXTRACTION STATISTICS HISTORY  ")
    print("=" * 45)
    print(f" Last Run Timestamp       : {history.last_run or 'N/A'}")
    print(f" Total Attachments Found  : {history.total_found}")
    print(f" Successfully Converted   : {history.converted}")
    print(f" Skipped (Already Exists) : {history.skipped}")
    print(f" Failed / Empty Output    : {history.failed}")

    by_extractor = history.counts_by_extractor()
    if by_extractor:
        print("-" * 45)
        print(" By extractor:")
        for name in sorted(by_extractor):
            counts = by_extractor[name]
            ocr = f", {counts['ocr']} via OCR" if counts["ocr"] else ""
            print(
                f"   {name:<10} {counts['converted']} converted,"
                f" {counts['skipped']} skipped, {counts['failed']} failed{ocr}"
            )
    print("=" * 45)

    if verbose:
        failed_records = [r for r in history.records if r.status == "failed"]
        if failed_records:
            print("\nFAILED / UNCONVERTED ATTACHMENT FULL PATHS:")
            for rec in failed_records:
                full_path = (
                    storage.resolve_full_path(rec.source_path)
                    if storage
                    else Path(rec.source_path).resolve()
                )
                err = f"\n     Reason: {rec.error_message}" if rec.error_message else ""
                print(f"  ❌ {full_path}{err}")
        else:
            print("\n No failed or empty conversions recorded.")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert downloaded attachments (with OCR fallback) to Markdown."
    )
    parser.add_argument("--dir", type=str, default=None)
    parser.add_argument("--force", action="store_true", default=None)
    parser.add_argument("-v", "--verbose", action="store_true", default=None)
    parser.add_argument("--retry-failed", action="store_true", default=None)
    parser.add_argument(
        "--ocr-lang",
        type=str,
        default=None,
        help="Tesseract OCR language codes (default: deu+eng)",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        default=None,
        metavar="SUFFIX",
        help="Only process these file suffixes, e.g. --only png jpg (default: all known)",
    )
    args = parser.parse_args()

    settings = PipelineSettings.resolve(overrides=build_overrides(args))
    run_extraction(settings, only=args.only)


if __name__ == "__main__":
    main()
