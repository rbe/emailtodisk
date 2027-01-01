"""Batch orchestration: walk the mailbox, dispatch per-file conversion, record provenance.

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

from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
import itertools
from pathlib import Path
import threading

from email_to_disk.archive import control
from email_to_disk.archive.annotations import AnnotationError, resolve_unit_dirs
from email_to_disk.archive.display import fault_reason, shown_path
from email_to_disk.archive.email_tools import normalise_filename
from email_to_disk.convert import limits
from email_to_disk.convert.audio import given_lines, given_text
from email_to_disk.convert.base import ConversionResult, emit
from email_to_disk.convert.registry import ConverterRegistry, default_registry
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    STATUS_FAILED,
    STATUS_NOTHING_FOUND,
    SidecarRecord,
    found_nothing,
    merged_manifest,
    read_manifest,
    render_manifest,
    is_heard_name,
    sidecar_digest,
    sidecar_shows_ocr,
    transcript_fields,
)
from email_to_disk.convert import speech
from email_to_disk.convert.speech import base as speech_base
from email_to_disk.convert.speech import state as speech_state
from email_to_disk.run_watch import STEP_CONVERT, UNWATCHED, RunWatch, must_stop
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive import timestamps
from email_to_disk.archive.storage import (
    ConversionHistory,
    ConversionRecord,
    ArchiveStorage,
    atomic_write_text,
    is_pipeline_output,
)

# Explicit alias: other modules import this name from here.
from email_to_disk.convert.sidecar import (
    LARGE_DOCUMENT_NOTICE_CHARS as LARGE_DOCUMENT_NOTICE_CHARS,
)
from email_to_disk.convert.sidecar import (
    STATUS_KEPT_EDITED,
    convert_file,
    edited_by_hand,
)


#: One file's status, its sidecar, its result (None: left untouched by a stop),
#: and the digest of the sidecar that was written.
Outcome = tuple[str, Path, ConversionResult | None, str]

#: Why a ``keep_transcripts`` run skipped a file; ``kept_transcripts`` reads it back.
TRANSCRIPT_KEPT = "Transcript kept"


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


def _restrict_to_only_suffixes(
    registry: ConverterRegistry, only: tuple[str, ...] | list[str] | None
) -> set[str]:
    """Return the suffixes this run converts: the registry's, narrowed by ``--only``."""
    known_suffixes = registry.suffixes()
    only_suffixes = _normalise_only(only)
    if only_suffixes is not None:
        unknown = only_suffixes - known_suffixes
        if unknown:
            print(
                f"Warning: no extractor is registered for {', '.join(sorted(unknown))}"
            )
        known_suffixes = known_suffixes & only_suffixes
        print(
            f"Only processing {', '.join(sorted(known_suffixes))} - the summary below "
            f"describes those formats alone. 'stats' reads the archive itself, so it "
            f"still reports every format. Nothing on disk is removed."
        )
    return known_suffixes


def _select_targets(
    storage: ArchiveStorage,
    known_suffixes: set[str],
    selected_dirs: list[Path] | None,
    all_files: list[Path],
    retry_failed_only: bool,
) -> list[Path]:
    """Return the attachments to process: all of them, or only failed ones on a retry.

    A retry leaves out a file whose recorded failure says it holds no text:
    reading it again gives the same answer (ADR-0006).
    """
    if retry_failed_only:
        targets = [
            path
            for path in storage.get_unconverted_or_failed_attachments(
                known_suffixes, unit_dirs=selected_dirs
            )
            if storage.recorded_nothing_found(path) is None
        ]
        print(
            f"Retry Mode: Found {len(targets)} failed or unconverted attachment(s)"
            " for reprocessing."
        )
    else:
        targets = all_files
    return targets


def _start_history(
    storage: ArchiveStorage,
    registry: ConverterRegistry,
    selected_dirs: list[Path] | None,
    all_files: list[Path],
) -> ConversionHistory:
    """Open this run's history with the files found and the ones nothing reads."""
    # This run, and nothing else. Nothing is loaded first and nothing is
    # written afterwards: the durable record is each folder's `.sidecars.json`,
    # and `stats` reconstructs the archive-wide view from those (bug 52).
    return ConversionHistory(
        last_run=timestamps.now(),
        total_found=len(all_files),
        # Against the whole registry, not --only: a format nothing reads is the
        # finding whichever formats this run converts (review RC8).
        unreadable=[
            storage.relative_to_root(p)
            for p in storage.find_unreadable_attachments(
                registry.suffixes(), unit_dirs=selected_dirs
            )
        ],
        not_documents=[
            storage.relative_to_root(p)
            for p in storage.find_non_documents(
                registry.suffixes(), unit_dirs=selected_dirs
            )
        ],
    )


def _extract_or_pass_over(
    path: Path,
    settings: PipelineSettings,
    registry: ConverterRegistry,
    storage: ArchiveStorage,
    target_set: set[Path],
    keep_transcripts: bool,
    discard_edits: bool,
    manifests: _FolderManifests,
) -> Outcome:
    """One file's outcome, plus the digest of the sidecar it wrote ("" otherwise)."""
    overwrite = settings.force
    retry_failed_only = settings.retry_failed
    kept_transcript = keep_transcripts and _holds_transcript(path, storage)
    # A transcript that arrives later is news about a file that was read before.
    given = storage.given_transcript(path)
    nothing = (
        None if overwrite or given is not None else storage.recorded_nothing_found(path)
    )
    renewed = given is not None and _given_transcript_changed(path, given, storage)
    if nothing is not None:
        # Read before, and it held no text: reading it again gives the
        # same answer, so only --force does (ADR-0006).
        return (
            STATUS_NOTHING_FOUND,
            ArchiveStorage.sidecar_path_for(path),
            ConversionResult.failure(
                nothing.extractor, nothing.error_message, used_ocr=nothing.used_ocr
            ),
            "",
        )
    # A given transcript costs no engine run, so --keep-transcripts lets it in.
    if (path in target_set or overwrite or renewed) and (
        renewed or not kept_transcript
    ):
        status, sidecar, result = convert_file(
            path,
            settings,
            registry=registry,
            overwrite=(overwrite or retry_failed_only or renewed),
            discard_edits=discard_edits,
            accept=_unless_interrupted(manifests, _heard_members_guard(path, storage)),
        )
        if status == STATUS_FAILED and manifests.interrupted:
            # Ctrl-C reaches the tools too, so this failure says nothing about
            # the file.
            return _untouched(path)
        # Taken here, in the worker, straight after the write: read at the
        # end of a long run instead, it could record an edit made meanwhile
        # as convert's own text, and that file would never be protected.
        digest = sidecar_digest(sidecar) if status == "converted" else ""
        return status, sidecar, result, digest
    existing = storage.existing_sidecar_for(path)
    extractor = registry.for_path(path)
    name = extractor.name if extractor is not None else "none"
    if existing is not None:
        # --retry-failed passes over every file that has a sidecar, so a
        # hand-edited one is never overwritten here; it is still counted.
        if edited_by_hand(existing):
            return (
                STATUS_KEPT_EDITED,
                existing,
                ConversionResult.skipped(name, "Hand-edited sidecar kept"),
                "",
            )
        return (
            "skipped",
            existing,
            ConversionResult.skipped(
                name,
                TRANSCRIPT_KEPT if kept_transcript else "Sidecar already exists",
            ),
            "",
        )
    return (
        "failed",
        ArchiveStorage.sidecar_path_for(path),
        ConversionResult.failure(name, "No valid Markdown sidecar found"),
        "",
    )


def _failed_outcome(
    path: Path,
    error: Exception,
    registry: ConverterRegistry,
    settings: PipelineSettings,
) -> Outcome:
    """What a file counts as when an error came past ``convert_file``, which raises none."""
    reason = fault_reason(error)
    emit(f"❌ Error converting [{shown_path(path, settings.output_dir)}]: {reason}")
    extractor = registry.for_path(path)
    return (
        STATUS_FAILED,
        ArchiveStorage.sidecar_path_for(path),
        ConversionResult.failure(
            extractor.name if extractor is not None else "none", reason
        ),
        "",
    )


def _convert_all(
    settings: PipelineSettings,
    registry: ConverterRegistry,
    storage: ArchiveStorage,
    all_files: list[Path],
    target_set: set[Path],
    keep_transcripts: bool,
    discard_edits: bool,
    watch: RunWatch,
    manifests: _FolderManifests,
) -> bool:
    """Convert every file, in one thread or a pool, and hand each outcome to ``manifests``.

    Answers whether a stop cut the run short. Ctrl-C ends the run with
    ``KeyboardInterrupt``, after the rows of the finished files are written.
    """
    workers = max(1, settings.extraction.workers)
    stopped_early = False
    started = itertools.count()

    def process_with_control(path):
        """One file, unless the run has been paused or stopped meanwhile.

        Checked inside the worker rather than before the pool, because
        `pool.map` submits everything at once - a check outside would only ever
        see the state at submission time. A stopped run returns each remaining
        file untouched, which reads downstream as "not converted" rather than
        as a failure.
        """
        nonlocal stopped_early
        state = control.wait_while_paused(
            settings.output_dir, ended=lambda: manifests.interrupted
        )
        if must_stop(state, watch) or manifests.interrupted:
            stopped_early = True
            manifests.add(path, _untouched(path))
            return
        watch.report(STEP_CONVERT, next(started), len(all_files))
        try:
            outcome = _extract_or_pass_over(
                path,
                settings,
                registry,
                storage,
                target_set,
                keep_transcripts,
                discard_edits,
                manifests,
            )
        except Exception as e:  # one file must not end the run
            outcome = _failed_outcome(path, e, registry, settings)
        manifests.add(path, outcome)

    if workers == 1:
        with _rows_kept_on_interrupt(manifests):
            for path in all_files:
                process_with_control(path)
        return stopped_early

    print(f"Converting with {workers} workers.")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # Inside the pool, whose end waits for the files in work: the rows are
        # written before that wait, so nothing that ends the wait can lose them.
        with _rows_kept_on_interrupt(manifests):
            for _ in pool.map(process_with_control, all_files):
                pass
    return stopped_early


@contextmanager
def _rows_kept_on_interrupt(manifests: _FolderManifests) -> Iterator[None]:
    """Write the rows of the finished files when Ctrl-C ends the block."""
    try:
        yield
    except KeyboardInterrupt:
        manifests.interrupt()
        print(
            "\n⏹  Interrupted. What was converted is recorded; run the same command"
            " again to continue."
        )
        raise


def _untouched(path: Path) -> Outcome:
    """A file that a stop left as it was: nothing to record."""
    return ("skipped", ArchiveStorage.sidecar_path_for(path), None, "")


def _acknowledge_stop(settings: PipelineSettings) -> None:
    """Clear the stop request that ended the run early, and say so."""
    # Cleared here because the stop has now been honoured: leaving the file
    # in place would make the next `convert` stop before converting
    # anything, which reads as the stage having nothing left to do.
    control.clear(settings.output_dir)
    print(
        "\n⏹  Stopped early. Files not yet converted are untouched; re-run the "
        "same command to continue."
    )


def _previous_row(
    previous: dict[Path, dict[str, SidecarRecord]], sidecar: Path
) -> SidecarRecord | None:
    """The folder's manifest row for ``sidecar`` as it stood before this run."""
    if sidecar.parent not in previous:
        previous[sidecar.parent] = read_manifest(sidecar.parent)
    return previous[sidecar.parent].get(normalise_filename(sidecar.name))


def _conversion_record(
    storage: ArchiveStorage,
    path: Path,
    sidecar: Path,
    status: str,
    result: ConversionResult,
) -> ConversionRecord:
    """The history record of one file's outcome."""
    heard = result.transcript is not None or bool(result.transcribed_members)
    return ConversionRecord(
        # Named inside the archive, never as a location on this
        # machine (bug 52). `relative_to_root` does not resolve:
        # discovery already resolved what could be resolved, and
        # re-resolving a broken symlink here reports the missing
        # *target* instead of the attachment sitting in the mailbox -
        # the exact misnaming that admitting broken symlinks to
        # discovery was meant to fix.
        source_path=storage.relative_to_root(path),
        sidecar_path=storage.relative_to_root(sidecar),
        status=status,
        timestamp=timestamps.now(),
        error_message=result.error_message,
        extractor=result.extractor or None,
        used_ocr=result.used_ocr,
        page_count=result.page_count,
        # What this run heard, as `used_ocr` is what this run scanned;
        # `stats` counts the archive's transcripts from the rows.
        transcribed=heard and status == "converted",
        heard_files=(
            0
            if status != "converted"
            else (result.transcript is not None) + len(result.transcribed_members)
        ),
    )


def _sidecar_row_for_success_or_skip(
    path: Path,
    sidecar: Path,
    status: str,
    result: ConversionResult,
    digest: str,
    previous: dict[Path, dict[str, SidecarRecord]],
) -> SidecarRecord:
    """The manifest row of a sidecar that was converted or found already there."""
    # A skip ran no extractor, so `result.used_ocr` is the dataclass
    # default and means "not measured" - writing it as False recorded a
    # negative nothing had checked, and because a recorded value
    # suppresses the marker scan downstream, it *hid* the evidence that
    # said otherwise (bug 53). The sidecar's own markers are what the
    # skip path has to go on, and they are exactly what it should use.
    used_ocr = sidecar_shows_ocr(sidecar) if status == "skipped" else result.used_ocr
    if status == "converted":
        sha256, hand_edited = digest, False
        transcript = result.transcript
        provenance: dict[str, object] = {
            "transcribed": transcript is not None,
            "transcribed_members": result.transcribed_members,
            **(transcript_fields(transcript) if transcript is not None else {}),
        }
    else:
        # A skip wrote nothing, so a digest already recorded is still
        # the one of convert's own text and is carried as it is.
        # Taking the bytes found now would re-baseline a file edited
        # since, and erase its protection. Only a row with no digest
        # gets one: the legacy baseline (feature 41, decision 6).
        old = _previous_row(previous, sidecar)
        sha256 = (
            old.sha256 if old is not None and old.sha256 else sidecar_digest(sidecar)
        )
        hand_edited = old.hand_edited if old is not None else False
        # A skip heard nothing either, so what an earlier run recorded
        # about the transcript is carried as it is. A failed row
        # describes no file, so nothing is taken from one. An audio
        # file's sidecar is a transcript whoever wrote its row.
        carried = old if old is not None and old.status != STATUS_FAILED else None
        provenance = {
            "transcribed": (carried is not None and carried.transcribed)
            or is_heard_name(path.name),
        }
        if carried is not None:
            provenance.update(
                transcript_fields(carried),
                transcribed_members=carried.transcribed_members,
                last_error=carried.last_error,
            )
    return SidecarRecord(
        source_file=path.name,
        extractor=result.extractor or "",
        used_ocr=used_ocr,
        generated_at=timestamps.now(),
        status=status,
        page_count=result.page_count,
        sha256=sha256,
        hand_edited=hand_edited,
        **provenance,
    )


def _sidecar_row_for_failure(
    path: Path,
    intended: Path,
    status: str,
    result: ConversionResult,
    previous: dict[Path, dict[str, SidecarRecord]],
) -> SidecarRecord:
    """The manifest row of a sidecar that this attempt meant to write and did not."""
    # A failed re-extraction leaves the old sidecar on disk, so its
    # digest still describes that file. Dropping it would let the
    # next plain run baseline whatever the file holds by then.
    old = _previous_row(previous, intended) if intended.is_file() else None
    if old is not None and old.status != STATUS_FAILED:
        # The sidecar of an earlier success is still there. A
        # `failed` row over it would drop it from
        # `written_sidecars`, and with it its provenance and its
        # link to the attachment: a `--force` on a machine without
        # the engine would orphan every transcript. So the row
        # stays, and says why this attempt failed.
        return replace(old, last_error=result.error_message or "failed")
    return SidecarRecord(
        source_file=path.name,
        extractor=result.extractor or "",
        generated_at=timestamps.now(),
        status=status,
        used_ocr=result.used_ocr,
        error_message=result.error_message or "",
        page_count=result.page_count,
        sha256=old.sha256 if old is not None else "",
        hand_edited=old.hand_edited if old is not None else False,
    )


class _FolderManifests:
    """The outcomes of one run, and each folder's manifest as soon as the folder is done.

    A run that ends in any way, a closed terminal included, so loses at most the
    rows of the folders in work. Ctrl-C loses none of a finished file. One write
    for each folder, under one lock: the workers run concurrently and would race
    each other over the one file of a folder.
    """

    def __init__(
        self, all_files: list[Path], settings: PipelineSettings, storage: ArchiveStorage
    ) -> None:
        self._settings = settings
        self._storage = storage
        self._files: dict[Path, list[Path]] = {}
        for path in all_files:
            self._files.setdefault(path.parent, []).append(path)
        self._left = {folder: len(files) for folder, files in self._files.items()}
        self._written: set[Path] = set()
        self._lock = threading.Lock()
        self.outcomes: dict[Path, Outcome] = {}
        #: Suffixes of passed-over transcripts that another engine or model made.
        self.other_engine: list[str] = []
        self.interrupted = False

    def add(self, path: Path, outcome: Outcome) -> None:
        folder = path.parent
        with self._lock:
            self.outcomes[path] = outcome
            self._left[folder] -= 1
            if self._left[folder] == 0 or self.interrupted:
                self._write(folder)

    def interrupt(self) -> None:
        """Write what is known now. A file still in work no longer writes its text."""
        self.interrupted = True
        limits.interrupted.set()
        with self._lock:
            for folder in {path.parent for path in self.outcomes} - self._written:
                self._write(folder)

    def _write(self, folder: Path) -> None:
        done = [path for path in self._files[folder] if path in self.outcomes]
        try:
            rows, other_engine = _manifest_rows(done, self.outcomes, self._settings)
        except Exception as e:  # one folder must not end the run
            emit(
                f"⚠️  Could not record sidecar provenance in"
                f" {shown_path(folder, self._settings.output_dir)}: {fault_reason(e)}"
            )
            return
        self.other_engine.extend(other_engine)
        _write_manifests(rows, self._settings.output_dir)
        self._written.add(folder)


def _unless_interrupted(
    manifests: _FolderManifests,
    accept: Callable[[ConversionResult], str | None] | None,
) -> Callable[[ConversionResult], str | None]:
    """``accept``, and a refusal of each text that was read while Ctrl-C ended the run.

    The terminal sends Ctrl-C to the tools too. A killed Poppler looks like a
    page without text, so a text finished after that can lack a part.
    """

    def refusal(result: ConversionResult) -> str | None:
        if manifests.interrupted:
            return "interrupted"
        return accept(result) if accept is not None else None

    return refusal


def _record_history(
    history: ConversionHistory,
    all_files: list[Path],
    outcomes: dict[Path, Outcome],
    storage: ArchiveStorage,
) -> None:
    """Append each outcome to ``history``, in the order of ``all_files``.

    Never in completion order: two runs over the same mailbox must print the
    same records in the same order.
    """
    for path in all_files:
        status, sidecar, result, _digest = outcomes[path]
        if result is None:
            # Left untouched by a stop; nothing to record, and the next run
            # picks it up exactly as it would have without this one.
            continue
        history.records.append(
            _conversion_record(
                storage, path, sidecar, _counted_status(status, result), result
            )
        )


def _manifest_rows(
    files: list[Path],
    outcomes: dict[Path, Outcome],
    settings: PipelineSettings,
) -> tuple[dict[Path, dict[str, SidecarRecord]], list[str]]:
    """The manifest rows per folder of ``files``, and the suffixes of transcripts made by another engine."""
    manifest_records: dict[Path, dict[str, SidecarRecord]] = {}
    # Each folder's rows as they stood before this run's merge: what a skip
    # carries forward, and what tells a legacy row (no digest) from one that
    # has its baseline already.
    previous: dict[Path, dict[str, SidecarRecord]] = {}

    # Transcripts this run passed over that another engine or model made:
    # the suffixes to name in the notice, and how many.
    other_engine: list[str] = []

    for path in files:
        status, sidecar, result, digest = outcomes[path]
        if result is None:
            continue
        if status == "skipped":
            old = _previous_row(previous, sidecar)
            if (
                old is not None
                and old.status != STATUS_FAILED
                and _made_otherwise(old, settings)
            ):
                other_engine.append(path.suffix.lower().lstrip("."))

        # Recorded for a skip as well as a conversion. A skip means "the
        # sidecar is already there", which is the same fact - and recording it
        # is what lets one `convert` over an archive written before this
        # feature end up with a complete record, without re-extracting a
        # single document.
        if status in ("converted", "skipped") and sidecar.exists():
            manifest_records.setdefault(sidecar.parent, {})[sidecar.name] = (
                _sidecar_row_for_success_or_skip(
                    path, sidecar, status, result, digest, previous
                )
            )
        elif status == STATUS_KEPT_EDITED:
            # Nothing recorded: the folder's row stays exactly as it was, and
            # its digest is what keeps the file protected on the next run.
            pass
        elif status == "failed":
            # Keyed by the sidecar this attempt *meant* to write, which is where
            # the reason now lives: the archive-wide history that used to hold it
            # is retired (bug 52). A failed row is not a claim that the name is
            # ours - see `provenance.written_sidecars`, which every classifier
            # goes through.
            #
            # Except when acquisition recorded that name as a document it
            # brought in. Then the failure *is* the refusal to write over the
            # user's file, and a row naming it is the false claim that once let
            # `--force` drop their document as a superseded sidecar.
            intended = ArchiveStorage.sidecar_path_for(path)
            if intended.name not in ArchiveStorage.recorded_input_names(
                intended.parent
            ):
                manifest_records.setdefault(intended.parent, {})[intended.name] = (
                    _sidecar_row_for_failure(path, intended, status, result, previous)
                )
    return manifest_records, other_engine


def _counted_status(status: str, result: ConversionResult) -> str:
    """The status a record counts under: a failure that found no text is ``nothing_found``.

    The manifest row of such a file stays ``failed``, like any failure.
    """
    if status == STATUS_FAILED and found_nothing(result.error_message):
        return STATUS_NOTHING_FOUND
    return status


def _count_outcomes(history: ConversionHistory) -> None:
    """Set the converted, skipped, failed and no-text counts from the records."""
    # STATUS_KEPT_EDITED is in none of the counts; `kept_hand_edited` reads it
    # back from the records.
    history.converted = sum(r.status == "converted" for r in history.records)
    history.skipped = sum(r.status == "skipped" for r in history.records)
    history.failed = sum(r.status == "failed" for r in history.records)
    history.nothing_found = sum(
        r.status == STATUS_NOTHING_FOUND for r in history.records
    )


def _print_follow_up_notices(other_engine: list[str]) -> None:
    """Name the audio files left untranscribed and the transcripts made by another engine."""
    for reason, count in sorted(speech_state.not_transcribed().items()):
        files = "audio file" if count == 1 else "audio files"
        print(
            f"\n🔇 {count:,} {files} not transcribed: {reason}. Once that is fixed,"
            f" convert --retry-failed transcribes a file that has no sidecar yet;"
            f" one inside a ZIP needs convert --force --only zip, and one whose"
            f" earlier transcript was kept needs convert --force --only SUFFIX."
        )
    if other_engine:
        only = ",".join(sorted(set(other_engine)))
        made = "transcript was" if len(other_engine) == 1 else "transcripts were"
        print(
            f"\nℹ️ {len(other_engine):,} {made} made with another engine or model;"
            f" convert --force --only {only} re-transcribes them."
        )


def run_extraction(
    settings: PipelineSettings,
    registry: ConverterRegistry | None = None,
    only: tuple[str, ...] | list[str] | None = None,
    only_units: tuple[str, ...] = (),
    discard_edits: bool = False,
    keep_transcripts: bool = False,
    watch: RunWatch = UNWATCHED,
) -> ConversionHistory:
    """Convert every convertible attachment under ``settings.output_dir``.

    ``keep_transcripts`` makes ``force`` pass over an audio file that already
    has a sidecar, and over a ZIP whose row names transcribed members (the
    whole ZIP: its other members are not re-read either). A transcription takes minutes where a re-read takes
    seconds, so the workshop's Redo, which runs inside one request, only
    re-transcribes when it is asked to.

    ``only_units`` is a restriction like ``--only``, not a fifth staleness
    axis: it names which folders may be touched. A missing folder is a
    refusal; the rest of the archive is not walked.

    A hand-edited sidecar is kept, ``force`` or not, and counted apart
    (``kept_hand_edited``). ``discard_edits`` re-extracts exactly those, after
    setting each human version aside; with ``force`` it re-extracts everything.
    """
    registry = registry or default_registry()
    verbose = settings.verbose

    # What the last run in this process learned about the transcriber is
    # forgotten: the owner may have installed it since (the workshop converts
    # again and again in one process).
    speech.reset_checks()
    # Raises `speech.UnknownEngine` before anything is walked. Not an empty
    # history: a caller that went on from one summarized every unit without
    # its attachments' text. Each entry point says it and stops.
    speech.engine_for(settings)

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)

    known_suffixes = _restrict_to_only_suffixes(registry, only)

    selected_dirs: list[Path] | None = None
    if only_units:
        try:
            selected_dirs = resolve_unit_dirs(storage, only_units)
        except AnnotationError as e:
            print(str(e))
            return ConversionHistory(last_run=timestamps.now(), total_found=0)

    all_files = storage.find_convertible_attachments(
        known_suffixes, unit_dirs=selected_dirs
    )
    targets = _select_targets(
        storage, known_suffixes, selected_dirs, all_files, settings.retry_failed
    )
    history = _start_history(storage, registry, selected_dirs, all_files)

    if not targets:
        print("No attachments to process.")
        print_stats_summary(history, storage=storage, verbose=verbose)
        return history

    limits.interrupted.clear()
    manifests = _FolderManifests(all_files, settings, storage)
    stopped_early = _convert_all(
        settings,
        registry,
        storage,
        all_files,
        set(targets),
        keep_transcripts,
        discard_edits,
        watch,
        manifests,
    )
    if stopped_early:
        _acknowledge_stop(settings)

    _record_history(history, all_files, manifests.outcomes, storage)
    _count_outcomes(history)
    _print_follow_up_notices(manifests.other_engine)

    print_stats_summary(history, storage=storage, verbose=verbose)
    return history


def _given_transcript_changed(path: Path, given: Path, storage: ArchiveStorage) -> bool:
    """Whether the sidecar of ``path`` holds an older text of the transcript that came with it.

    A sidecar that an engine of this pipeline wrote, which its row names, holds
    what this machine heard. The transcript that came with the recording
    replaces it (ADR-2026-12-18-65v), unless a person edited the sidecar.
    """
    existing = storage.existing_sidecar_for(path)
    if existing is None:
        return False
    row = read_manifest(existing.parent).get(normalise_filename(existing.name))
    if row is None or not row.transcribed:
        return False
    if row.engine:
        return not edited_by_hand(existing)
    try:
        return existing.read_text(encoding="utf-8") != given_text(given_lines(given))
    except (OSError, ValueError):
        return False


def _holds_transcript(path: Path, storage: ArchiveStorage) -> bool:
    """Whether ``path`` already has a sidecar that an engine heard, in whole or in part.

    An audio file with a sidecar, or a ZIP whose row names transcribed
    members: re-reading that ZIP would transcribe each of them again.
    """
    existing = storage.existing_sidecar_for(path)
    if existing is None:
        return False
    if is_heard_name(path.name):
        return True
    row = read_manifest(existing.parent).get(normalise_filename(existing.name))
    return (
        row is not None
        and row.status != STATUS_FAILED
        and bool(row.transcribed_members)
    )


def _heard_members_guard(
    path: Path, storage: ArchiveStorage
) -> Callable[[ConversionResult], str | None] | None:
    """What refuses a re-read of a ZIP that would lose a transcript it holds.

    One readable member makes a ZIP a success, so a re-read on a machine
    without the engine would write "not read" where the words of its voice
    notes were, and a row without their provenance. The new text is refused
    when a member the row names as transcribed is no longer transcribed; the
    sidecar and the row then stay, as they do for a single audio file.
    """
    existing = storage.existing_sidecar_for(path)
    if existing is None or is_heard_name(path.name):
        return None
    row = read_manifest(existing.parent).get(normalise_filename(existing.name))
    if row is None or row.status == STATUS_FAILED or not row.transcribed_members:
        return None
    before = {member.member for member in row.transcribed_members}

    def accept(result: ConversionResult) -> str | None:
        lost = before - {member.member for member in result.transcribed_members}
        if not lost:
            return None
        files = "audio file" if len(lost) == 1 else "audio files"
        return (
            f"{len(lost):,} {files} inside could not be transcribed again;"
            f" the earlier transcript is kept"
        )

    return accept


def kept_transcripts(history: ConversionHistory) -> list[str]:
    """The sidecars a ``keep_transcripts`` run passed over, archive-relative."""
    return [
        r.sidecar_path
        for r in history.records
        if r.status == "skipped" and r.error_message == TRANSCRIPT_KEPT
    ]


def _made_otherwise(row: SidecarRecord, settings: PipelineSettings) -> bool:
    """Whether a transcript's row names another engine or model than this run's.

    For a ZIP, whether any member's does. The model is compared by file name;
    by digest only when this run already computed it for a transcription, so a
    plain ``convert`` never hashes a 1.5 GiB model just to compare.
    """
    extraction = settings.extraction
    model = speech_base.model_path(extraction.asr_model)
    digest = speech_state.computed_digest(model) if model is not None else ""

    def differs(engine: str, name: str, sha256: str) -> bool:
        if not engine:
            return False
        if engine != extraction.asr_engine:
            return True
        if model is None:
            return False
        return name != model.name or bool(digest and sha256 and digest != sha256)

    if row.transcribed and differs(row.engine, row.model, row.model_sha256):
        return True
    return any(
        differs(member.engine, member.model, member.model_sha256)
        for member in row.transcribed_members
    )


def _write_manifests(
    by_directory: dict[Path, dict[str, SidecarRecord]], archive_root: Path
) -> None:
    """Merge this run's records into each directory's manifest, one write each.

    A failure to write one is reported and does not stop the run: the manifest
    makes later readings *better*, and losing the whole conversion because a
    folder is read-only would be a worse trade than losing the record. The
    heuristic that existed before this is still there to fall back on.
    """
    for directory, records in by_directory.items():
        merged = merged_manifest(directory, records)
        try:
            atomic_write_text(
                directory / SIDECAR_MANIFEST_NAME, render_manifest(merged)
            )
        except OSError as e:
            emit(
                f"⚠️  Could not record sidecar provenance in"
                f" {shown_path(directory, archive_root)}: {e}"
            )


def kept_hand_edited(history: ConversionHistory) -> list[str]:
    """The sidecars a run left alone because a human edited them, archive-relative.

    Read from the records rather than kept as a count beside them, so a caller
    holding only the history - the workshop's Redo - can name them too.
    """
    return [r.sidecar_path for r in history.records if r.status == STATUS_KEPT_EDITED]


def mark_hand_edited(settings: PipelineSettings, paths: Iterable[str]) -> list[Path]:
    """Record that the owner corrected these sidecars by hand (``--mark-edited``).

    For a file edited before digests existed: the first `convert` to see it
    recorded the edited bytes as its baseline, so nothing else can tell. Each
    name is an absolute path, a path inside the archive, or one relative to
    the current directory, tried in that order. Every name is checked before
    any is marked, and one refusal marks none. Converts nothing.
    """
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    marked: dict[Path, SidecarRecord] = {}
    refusals: list[str] = []
    for token in paths:
        sidecar, problem = _markable_sidecar(storage, str(token))
        if problem:
            refusals.append(f"Refused {token}: {problem}")
        else:
            assert sidecar is not None
            marked[sidecar] = _marked_record(sidecar)
    if refusals:
        for line in refusals:
            print(line)
        print("Nothing was marked.")
        return []

    by_directory: dict[Path, dict[str, SidecarRecord]] = {}
    for sidecar, record in marked.items():
        by_directory.setdefault(sidecar.parent, {})[sidecar.name] = record
    done: list[Path] = []
    for directory, records in by_directory.items():
        try:
            atomic_write_text(
                directory / SIDECAR_MANIFEST_NAME,
                render_manifest(merged_manifest(directory, records)),
            )
        except OSError as e:
            print(
                f"Could not record the mark in {storage.relative_to_root(directory)}: {e}"
            )
            continue
        done.extend(directory / name for name in records)
    for sidecar in done:
        print(f"Marked hand-edited: {storage.relative_to_root(sidecar)}")
    if done:
        print(
            "convert, --force and the workshop's Redo now keep them;"
            " convert --discard-edits replaces them."
        )
    return done


def _markable_sidecar(storage: ArchiveStorage, token: str) -> tuple[Path | None, str]:
    """The sidecar ``token`` names, or why it cannot be marked."""
    given = Path(token).expanduser()
    candidates = (
        [given]
        if given.is_absolute()
        else [storage.base_path / given, Path.cwd() / given]
    )
    found = next((p for p in candidates if p.is_file()), None)
    if found is None:
        return None, "no such file, inside the archive or relative to here"
    sidecar = found.resolve()
    try:
        relative = sidecar.relative_to(storage.base_path)
    except ValueError:
        return None, f"not inside the archive at {storage.base_path}"
    if any(part.startswith(".") for part in relative.parts):
        return None, "a hidden file is the pipeline's own, never a sidecar"
    if sidecar.suffix.lower() != ".md":
        return None, "a sidecar is the .md file convert writes beside an attachment"
    if sidecar.name in ArchiveStorage.recorded_input_names(sidecar.parent):
        return None, (
            "acquisition recorded it as a document of this unit: it is what was"
            " received, and convert never writes it"
        )
    row = read_manifest(sidecar.parent).get(normalise_filename(sidecar.name))
    if (row is None or row.status == STATUS_FAILED) and _attachment_of(sidecar) is None:
        return (
            None,
            "no attachment in its folder converts to it, so convert never writes it",
        )
    return sidecar, ""


def _attachment_of(sidecar: Path) -> Path | None:
    """The attachment beside ``sidecar`` that convert reads into it, if any."""
    registry = default_registry()
    for sibling in sorted(sidecar.parent.iterdir()):
        if (
            sibling.is_file()
            and not is_pipeline_output(sibling)
            and registry.for_path(sibling) is not None
            and ArchiveStorage.existing_sidecar_for(sibling) == sidecar
        ):
            return sibling
    return None


def _marked_record(sidecar: Path) -> SidecarRecord:
    """The folder's row with ``hand_edited`` set, or a new row naming its attachment.

    A new row takes no digest: the bytes on disk are the owner's, and the digest
    means what convert wrote. A failed row is no claim, so it is replaced too.
    """
    row = read_manifest(sidecar.parent).get(normalise_filename(sidecar.name))
    if row is not None and row.status != STATUS_FAILED:
        return replace(row, hand_edited=True)
    source = _attachment_of(sidecar)
    return SidecarRecord(
        source_file=source.name if source is not None else "",
        used_ocr=sidecar_shows_ocr(sidecar),
        generated_at=timestamps.now(),
        hand_edited=True,
        # An audio file's sidecar is a transcript, corrected or not.
        transcribed=source is not None and is_heard_name(source.name),
    )


def print_stats_summary(
    history: ConversionHistory,
    storage: ArchiveStorage | None = None,
    verbose: bool = False,
):
    """Print one ``ConversionHistory``, whichever produced it.

    ``run_extraction`` passes what it just did; `stats` passes
    ``ArchiveStorage.load_history``'s reconstruction of the whole archive. Both
    name their files inside the archive, and the verbose lists print them so:
    an absolute path put the owner's home directory into every pasted log.
    """
    print("\n" + "=" * 45)
    print("    ATTACHMENT EXTRACTION STATISTICS HISTORY  ")
    print("=" * 45)
    print(f" Last Run Timestamp       : {history.last_run or 'N/A'}")
    print(f" Total Attachments Found  : {history.total_found}")
    print(f" Successfully Converted   : {history.converted}")
    print(f" Skipped (Already Exists) : {history.skipped}")
    # Only a run produces this line: `stats` reconstructs from the manifests
    # and does not compare digests, so a 0 there would be a claim never checked.
    kept = kept_hand_edited(history)
    if kept:
        print(f" {'Kept (Hand-Edited)':<25}: {len(kept)}")
    print(f" Failed / Empty Output    : {history.failed}")
    # Part of the total: read, and no text or speech in it. Only --force reads
    # such a file again (ADR-0006).
    if history.nothing_found:
        by_count = sorted(
            history.nothing_found_by_suffix().items(),
            key=lambda item: (-item[1], item[0]),
        )
        shown = ", ".join(f"{suffix} {count}" for suffix, count in by_count)
        suffixes = f" ({shown})" if shown else ""
        print(f" {'No Text Found':<25}: {history.nothing_found}{suffixes}")
    # Neither line below is part of the total above: those were offered to an
    # extractor, these have none. Kept on disk and never guessed at (review
    # RC8). A signature or an icon is no document, so it is no gap either and
    # gets its own line, leaving the first to name what is missing.
    for label, names, by_suffix in (
        ("No Extractor For Format", history.unreadable, history.unreadable_by_suffix()),
        ("Not A Document", history.not_documents, history.not_documents_by_suffix()),
    ):
        if by_suffix:
            by_count = sorted(by_suffix.items(), key=lambda item: (-item[1], item[0]))
            shown = ", ".join(f"{suffix} {count}" for suffix, count in by_count)
            print(f" {label:<25}: {len(names)} ({shown})")

    by_extractor = history.counts_by_extractor()
    if by_extractor:
        print("-" * 45)
        print(" By extractor:")
        for name in sorted(by_extractor):
            counts = by_extractor[name]
            ocr = f", {counts['ocr']} via OCR" if counts["ocr"] else ""
            heard = (
                f", {counts['transcribed']} via transcription"
                if counts["transcribed"]
                else ""
            )
            empty = (
                f", {counts[STATUS_NOTHING_FOUND]} no text"
                if counts[STATUS_NOTHING_FOUND]
                else ""
            )
            print(
                f"   {name:<10} {counts['converted']} converted,"
                f" {counts['skipped']} skipped, {counts['failed']} failed"
                f"{empty}{ocr}{heard}"
            )
    print("=" * 45)

    if verbose:
        failed_records = [r for r in history.records if r.status == "failed"]
        if failed_records:
            print("\nFAILED / UNCONVERTED ATTACHMENTS:")
            for rec in failed_records:
                err = f"\n     Reason: {rec.error_message}" if rec.error_message else ""
                print(f"  ❌ {_shown_record(rec.source_path, storage)}{err}")
        else:
            print("\n No failed or empty conversions recorded.")
        nothing_found = [r for r in history.records if r.status == STATUS_NOTHING_FOUND]
        if nothing_found:
            print("\nNO TEXT FOUND (convert --force reads them again):")
            for rec in nothing_found:
                print(
                    f"  ∅ {_shown_record(rec.source_path, storage)}"
                    f"\n     Reason: {rec.error_message}"
                )
        if kept:
            print(
                "\nHAND-EDITED SIDECARS KEPT (convert --discard-edits replaces them):"
            )
            for name in kept:
                print(f"  ✎ {_shown_record(name, storage)}")
        if history.unreadable:
            print("\nATTACHMENTS NO EXTRACTOR READS (kept, not converted):")
            for name in history.unreadable:
                print(f"  ∅ {_shown_record(name, storage)}")
    print()


def _shown_record(name: str, storage: ArchiveStorage | None) -> str:
    """A recorded name as a line shows it: relative to the archive.

    Records are archive-relative already. Joined to the root first, so one an
    older version wrote as an absolute path inside the archive reads the same,
    while an absolute one outside it is still shown in full.
    """
    if storage is None:
        return name
    return shown_path(storage.base_path / name, storage.base_path)


def edit_option_refusal(
    settings: PipelineSettings,
    *,
    only: Iterable[str] | None = None,
    only_units: tuple[str, ...] = (),
    discard_edits: bool = False,
    mark_edited: tuple[str, ...] = (),
) -> str:
    """Why this combination of the two edit options must not run, or "".

    ``--mark-edited`` converts nothing, so an option that changes what a
    conversion does would parse and be ignored - the defect `--only` once was.
    ``--retry-failed`` only touches attachments without a sidecar, and a
    hand-edited sidecar is never one, so ``--discard-edits`` would do nothing
    beside it.
    """
    if mark_edited:
        given = [
            flag
            for flag, on in (
                ("--force", settings.force),
                ("--retry-failed", settings.retry_failed),
                ("--discard-edits", discard_edits),
                ("--only", bool(only)),
                ("--unit", bool(only_units)),
            )
            if on
        ]
        if given:
            return (
                f"--mark-edited converts nothing, so {', '.join(given)} would be"
                " ignored. Mark first, then convert."
            )
    elif discard_edits and settings.retry_failed:
        return (
            "--discard-edits does nothing with --retry-failed, which only touches"
            " attachments with no sidecar. Run it without --retry-failed."
        )
    return ""
