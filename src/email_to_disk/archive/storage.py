"""``ArchiveStorage`` — handle to the on-disk mailbox.

Types and constants that used to live here have moved to sibling modules
(``export_state``, ``units``, ``conversion``). They are re-exported below so
every existing ``from email_to_disk.archive.storage import X`` keeps working.
"""

from collections.abc import Callable, Iterable
from dataclasses import asdict
import fnmatch
import json
import os
from pathlib import Path

from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.archive.provenance import read_manifest
from email_to_disk.archive import timestamps

# ── Re-exports (keep every public name importable from this path) ──────────

from email_to_disk.archive.export_state import (  # noqa: F401
    EXPORT_STATE_SCHEMA_VERSION,
    ExportState,
)
from email_to_disk.archive.units import (  # noqa: F401
    ANALYSIS_FILENAME,
    ANALYSIS_OUTPUT_NAMES,
    ANALYSIS_OUTPUT_PREFIXES,
    BODY_FILENAME,
    EMAIL_SUMMARY_FILENAME,
    EXPLAIN_FILENAME,
    LEGACY_UNIT_METADATA_FILENAME,
    MASTER_TIMELINE_FILENAME,
    PIPELINE_OUTPUT_NAMES,
    PIPELINE_OUTPUT_SUFFIXES,
    RECORDED_INPUT_KEYS,
    TIMELINE_DIRNAME,
    UNIT_METADATA_FILENAME,
    AnalysisUnit,
    UnitKind,
    atomic_write_text,
    is_attachment_sidecar,
    is_generated_markdown,
    is_pipeline_output,
    _display_date,
    _identify_message,
    _is_superseded_legacy_sidecar,
    _parse_folder_name,
    _read_addresses,
    _read_recorded_participants,
    _read_threading,
    _read_unit_kind,
    _recorded_input_names,
    _sidecar_sources,
    _split_address,
    recorded_header_participants,
)
from email_to_disk.archive.conversion import (  # noqa: F401
    CONVERSION_HISTORY_SCHEMA_VERSION,
    HISTORY_FILENAME,
    LEGACY_HISTORY_FILENAME,
    ConversionHistory,
    ConversionRecord,
    is_broken_symlink,
    _is_convertible_entry,
    _stable_path,
)

# ── ArchiveStorage ─────────────────────────────────────────────────────────


class ArchiveStorage:

    def __init__(self, base_dir: str | Path):
        self.base_path = Path(base_dir).resolve()
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.history_file = self.base_path / HISTORY_FILENAME
        self.legacy_history_file = self.base_path / LEGACY_HISTORY_FILENAME
        self.export_state_file = self.base_path / "export_state.json"

    # ── Export state ───────────────────────────────────────────────────

    def load_export_state(self) -> ExportState:
        """Load the IMAP export state, returning an empty one if absent or unreadable."""
        if not self.export_state_file.exists():
            return ExportState()
        try:
            data = json.loads(self.export_state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"Warning: failed to parse {self.export_state_file.name}: {e}")
            return ExportState()
        if not isinstance(data, dict):
            return ExportState()

        messages = data.get("messages")
        identities = data.get("identities")
        failed = data.get("failed_uids")
        return ExportState(
            schema_version=int(data.get("schema_version", 0)),
            server=str(data.get("server", "")),
            folder=str(data.get("folder", "")),
            uidvalidity=data.get("uidvalidity"),
            highest_uid_seen=int(data.get("highest_uid_seen", 0)),
            messages={str(k): str(v) for k, v in messages.items()} if isinstance(messages, dict) else {},
            identities=(
                {str(k): str(v) for k, v in identities.items()}
                if isinstance(identities, dict)
                else {}
            ),
            failed_uids=[int(u) for u in failed] if isinstance(failed, list) else [],
            last_run=data.get("last_run"),
        )

    def save_export_state(self, state: ExportState) -> Path:
        """Write the export state atomically so an interrupt cannot truncate it."""
        state.schema_version = EXPORT_STATE_SCHEMA_VERSION
        state.last_run = timestamps.now()
        return atomic_write_text(self.export_state_file, json.dumps(asdict(state), indent=2))

    def clear_export_state(self) -> None:
        self.export_state_file.unlink(missing_ok=True)

    def relative_dir(self, path: Path) -> str:
        """Path relative to the mailbox root, for storage in export_state.json."""
        try:
            return str(Path(path).resolve().relative_to(self.base_path))
        except ValueError:
            return str(path)

    def unit_dir_is_populated(self, relative_dir: str) -> bool:
        """True when a previously exported message directory still exists and has content."""
        candidate = self.base_path / relative_dir
        return candidate.is_dir() and any(candidate.iterdir())

    def existing_unit_dir(self, relative_dir: str) -> Path | None:
        """The folder a message was exported into last time, if it is still there.

        Used to re-export a message *into its own folder* rather than deriving
        a fresh name. The derived name embeds a timestamp, and a message with
        no Date header has one synthesised from the clock, so re-deriving gives
        the same message a second folder every minute (bug 7).
        """
        candidate = self.base_path / relative_dir
        return candidate if candidate.is_dir() else None

    # ── Unit management ───────────────────────────────────────────────

    def create_unit_dir(
            self, msg_date, subject: str, msg_id_str: str
    ) -> Path:
        month_folder = msg_date.strftime("%Y-%m")
        time_stamp = msg_date.strftime("%Y-%m-%d_%H%M")
        sanitized_subj = EmailTools.sanitize_filename(subject)

        email_folder = (
                self.base_path
                / month_folder
                / f"{time_stamp}_{sanitized_subj}_{msg_id_str}"
        )
        email_folder.mkdir(parents=True, exist_ok=True)
        return email_folder

    SUPERSEDED_DIR_PREFIX = ".superseded-"

    def supersede_unit_dirs(self, relative_dirs: Iterable[str], label: str) -> Path | None:
        """Move already-exported message folders into a hidden holding area.

        Used when the UIDs those folders were named after stop meaning anything
        (a UIDVALIDITY change): the same messages are about to be re-exported
        under new names, and the old folders would otherwise stay on disk as a
        second, invisible copy of the mailbox that every later stage still reads
        - so every event in it would be counted twice.

        Only folders this pipeline recorded in ``export_state.json`` are moved,
        and nothing is ever deleted. Hidden directories are skipped by
        ``list_unit_dirs`` and ``find_convertible_attachments``, so the copy is
        out of the pipeline while staying available to the user.

        Returns the holding directory, or None when there was nothing to move.
        """
        holding = self.base_path / f"{self.SUPERSEDED_DIR_PREFIX}{label}"
        moved = 0
        for relative in relative_dirs:
            source = self.base_path / relative
            if not source.is_dir():
                continue
            destination = holding / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                destination = EmailTools.unique_path(destination.parent, destination.name)
            try:
                source.rename(destination)
            except OSError as e:
                print(f"Warning: could not move {relative} aside: {e}")
                continue
            moved += 1
        if not moved:
            return None
        print(f"Moved {moved} superseded message folder(s) into {holding.name}/.")
        return holding

    def _is_hidden(self, path: Path) -> bool:
        """True when any component below the mailbox root starts with a dot."""
        try:
            relative = Path(path).resolve().relative_to(self.base_path)
        except ValueError:
            return False
        return any(part.startswith(".") for part in relative.parts)

    def list_unit_dirs(self) -> list[Path]:
        """Every exported message folder, without walking what is inside them.

        A message folder holds attachments, converted Markdown and sidecars,
        and none of those can contain another message - so the walk stops at
        each match instead of descending. ``rglob("*_*")`` did descend, which
        cost a full enumeration of the archive at the start of every stage that
        calls this; on a synced volume that is minutes before any work begins,
        and it also returned attachment subfolders whose names happen to carry
        an underscore.

        Still a walk rather than a fixed two-level scan: the layout is
        ``<root>/<YYYY-MM>/<message>`` today, and finding messages should not
        be the thing that breaks if that ever changes.
        """
        found: list[Path] = []
        for dirpath, dirnames, _ in os.walk(self.base_path):
            # Hidden directories are the superseded holding areas; skipping
            # them here also keeps os.walk out of them entirely.
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            matched = [d for d in dirnames if "_" in d]
            for name in matched:
                found.append(Path(dirpath) / name)
            dirnames[:] = [d for d in dirnames if d not in set(matched)]
        return sorted(found)

    def load_unit(
            self,
            unit_dir: Path,
            translation_languages: Iterable[str] = (),
    ) -> AnalysisUnit | None:
        """Load one message's analysable text, metadata, and headers.

        Only genuine *inputs* are collected: attachment sidecars and the message
        body. Anything this pipeline generated - ``analysis.json``,
        ``email_summary.md``, translations - is excluded, so a second run can
        never analyse its own output (see ``is_generated_markdown``).

        ``translation_languages`` names the configured translation languages so
        ``report.pdf_German.md`` is recognised even when its source sidecar has
        since been deleted.
        """
        if not unit_dir.is_dir():
            return None

        body_file = unit_dir / BODY_FILENAME
        body_text = (
            body_file.read_text(encoding="utf-8", errors="ignore")
            if body_file.exists()
            else ""
        )

        sibling_names = {p.name for p in unit_dir.iterdir()}
        recorded = read_manifest(unit_dir)
        metadata = self.load_unit_metadata(unit_dir)
        brought_in = _recorded_input_names(metadata)
        documents = {}
        for md_file in sorted(unit_dir.glob("*.md")):
            if is_generated_markdown(
                md_file.name, sibling_names, translation_languages, recorded, brought_in
            ):
                continue
            documents[md_file.name] = md_file.read_text(
                encoding="utf-8", errors="ignore"
            )

        if not body_text and not documents:
            return None

        folder_name = unit_dir.name
        uid, subject, sent_at, date_str = _identify_message(folder_name, metadata)
        sender, recipients = _read_addresses(unit_dir / "email.eml")
        message_id, in_reply_to, references = _read_threading(metadata)
        kind = _read_unit_kind(metadata)
        recorded_participants = _read_recorded_participants(metadata)

        return AnalysisUnit(
            unit_dir=unit_dir,
            unit_name=folder_name,
            date_str=date_str,
            subject=subject,
            body_text=body_text,
            documents=documents,
            uid=uid,
            sent_at=sent_at,
            sender=sender,
            recipients=recipients,
            message_id=message_id,
            in_reply_to=in_reply_to,
            references=references,
            kind=kind,
            recorded_participants=recorded_participants,
        )

    @staticmethod
    def unit_metadata_path(unit_dir: Path) -> Path:
        """Where this unit's metadata is, preferring the current name.

        Returns the current name when neither file exists, so a caller writing
        metadata writes the new one and a caller reading gets a path whose
        ``exists()`` is the honest answer.
        """
        current = unit_dir / UNIT_METADATA_FILENAME
        if current.exists():
            return current
        legacy = unit_dir / LEGACY_UNIT_METADATA_FILENAME
        return legacy if legacy.exists() else current

    @staticmethod
    def load_unit_metadata(unit_dir: Path) -> dict | None:
        path = ArchiveStorage.unit_metadata_path(unit_dir)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"Warning: failed to parse {path.name} in {unit_dir.name}: {e}")
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def recorded_input_names(unit_dir: Path) -> frozenset[str]:
        """What acquisition recorded as files it brought into ``unit_dir``.

        The write paths need this as well as the read path: a name in here is a
        user's document, so it is neither a sidecar of anything nor a legal
        target to write a sidecar onto. Empty when the folder has no metadata,
        which is the "no claim" case every rule that consults it falls back from.
        """
        return _recorded_input_names(ArchiveStorage.load_unit_metadata(Path(unit_dir)))

    # ── Conversion discovery ──────────────────────────────────────────

    def find_convertible_attachments(
            self, suffixes: Iterable[str] | None = None
    ) -> list[Path]:
        """Every attachment under the mailbox that some extractor can convert.

        ``suffixes`` defaults to the suffix set of the default extractor
        registry, so registering a new extractor is enough to make its format
        discoverable - there is no second list to update.

        Pipeline outputs (``*.md`` sidecars, ``email.eml``, ``export_state.json``,
        ``conversion_history.json``, ``MASTER_TIMELINE.md``, dotfiles, ...) are
        excluded unconditionally; see ``is_pipeline_output``.
        """
        if suffixes is None:
            # Imported lazily: convert.registry imports this module, so a
            # module-level import here would be circular.
            from email_to_disk.convert.registry import default_registry

            suffixes = default_registry().suffixes()
        wanted = {s.lower() for s in suffixes}

        found = [
            _stable_path(p)
            for p in self.base_path.rglob("*")
            if _is_convertible_entry(p)
            and p.suffix.lower() in wanted
            and not is_pipeline_output(p)
            # A hidden *directory* hides its contents too, which is what keeps a
            # superseded export from being converted a second time.
            and not self._is_hidden(p)
        ]
        return sorted(found)

    def find_pdf_attachments(self) -> list[Path]:
        """Deprecated: use ``find_convertible_attachments``. PDFs only."""
        return self.find_convertible_attachments(suffixes={".pdf"})

    def find_markdown_files(
            self,
            patterns: list[str] | None = None,
            exclude_patterns: list[str] | None = None,
    ) -> list[Path]:
        """Find Markdown files matching glob patterns and excluding specified patterns.

        Hidden paths are skipped, so a superseded export parked in
        ``.superseded-<label>/`` stays out of the pipeline (see
        ``supersede_unit_dirs``) instead of being translated a second time.
        This matched ``find_convertible_attachments``, which has always excluded
        them; the asymmetry meant a UIDVALIDITY change quietly doubled the
        translate stage's work and wrote new output into a folder meant to be
        inert.
        """
        all_md = sorted(
            p.resolve()
            for p in self.base_path.rglob("*.md")
            if not self._is_hidden(p)
        )
        if not patterns and not exclude_patterns:
            return all_md

        matched = []
        for p in all_md:
            # Check inclusion filters
            if patterns:
                is_match = any(
                    fnmatch.fnmatch(p.name, pat) or fnmatch.fnmatch(p.name.lower(), pat.lower())
                    for pat in patterns
                )
            else:
                is_match = True

            # Check exclusion filters
            if is_match and exclude_patterns:
                is_excluded = any(
                    fnmatch.fnmatch(p.name, pat) or fnmatch.fnmatch(p.name.lower(), pat.lower())
                    for pat in exclude_patterns
                )
                if is_excluded:
                    is_match = False

            if is_match:
                matched.append(p)
        return matched

    def get_unconverted_or_failed_attachments(
            self, suffixes: Iterable[str] | None = None
    ) -> list[Path]:
        """Attachments with no usable sidecar yet (new or legacy name)."""
        return [
            path
            for path in self.find_convertible_attachments(suffixes)
            if self.existing_sidecar_for(path) is None
        ]

    def get_unconverted_or_failed_pdfs(self) -> list[Path]:
        """Deprecated: use ``get_unconverted_or_failed_attachments``."""
        return self.get_unconverted_or_failed_attachments(suffixes={".pdf"})

    def resolve_full_path(self, record_path: str) -> Path:
        p = Path(record_path)
        if p.is_absolute():
            return p
        return (self.base_path / p).resolve()

    def resolve_full_pdf_path(self, record_path: str) -> Path:
        """Deprecated alias for ``resolve_full_path``."""
        return self.resolve_full_path(record_path)

    @staticmethod
    def sidecar_path_for(attachment_path: Path) -> Path:
        """Markdown sidecar name for an attachment: ``report.pdf`` -> ``report.pdf.md``.

        The suffix is *appended*, not replaced. Replacing it (the old
        ``with_suffix('.md')`` behaviour) collapsed ``report.pdf`` and
        ``report.docx`` in the same folder onto a single ``report.md``, so
        whichever converted second silently destroyed the other's text.
        """
        attachment_path = Path(attachment_path)
        return attachment_path.with_name(attachment_path.name + ".md")

    @staticmethod
    def legacy_sidecar_path_for(attachment_path: Path) -> Path:
        """The pre-fix sidecar name: ``report.pdf`` -> ``report.md``.

        Only ever *read*, never written - see ``existing_sidecar_for``.
        """
        return Path(attachment_path).with_suffix(".md")

    @staticmethod
    def get_md_path_for_pdf(pdf_path: Path) -> Path:
        """Deprecated alias for ``sidecar_path_for``."""
        return ArchiveStorage.sidecar_path_for(pdf_path)

    @staticmethod
    def existing_sidecar_for(attachment_path: Path) -> Path | None:
        """The sidecar already on disk for this attachment, or None.

        Checks the current ``X.pdf.md`` name first, then falls back to the
        legacy ``X.md`` name. An existing mailbox is full of legacy sidecars,
        and treating them as already-converted is what stops an upgrade from
        re-running OCR over somebody's whole archive. Legacy files are left
        exactly where they are - nothing is auto-renamed.

        A zero-byte sidecar does not count as converted, matching the previous
        behaviour.

        A candidate acquisition recorded as a document it brought in is not a
        sidecar of anything, however its name reads. The legacy name is the one
        this matters for: a user's own ``report.md`` beside ``report.pdf`` was
        accepted as that PDF's extracted text, so ``convert`` reported a skip
        and wrote a manifest row saying the user's document was our output -
        after which ``--force`` was entitled to drop it as a superseded legacy
        sidecar. Without unit metadata nothing is claimed and the answer is
        exactly what it was before.
        """
        attachment_path = Path(attachment_path)
        brought_in = ArchiveStorage.recorded_input_names(attachment_path.parent)
        for candidate in (
            ArchiveStorage.sidecar_path_for(attachment_path),
            ArchiveStorage.legacy_sidecar_path_for(attachment_path),
        ):
            if candidate.name in brought_in:
                continue
            if candidate.exists() and candidate.stat().st_size > 0:
                return candidate
        return None

    # ── Conversion history ────────────────────────────────────────────

    def load_history(self) -> ConversionHistory:
        """Load the conversion history, migrating the legacy file if needed.

        Order: the current ``conversion_history.json``, then a transparent
        migration of a legacy ``pdf_conversion_history.json``, then a dynamic
        scan of what is already on disk.
        """
        if self.history_file.exists():
            history = self._read_history_file(self.history_file)
            if history is not None:
                return history

        if self.legacy_history_file.exists():
            history = self._read_history_file(self.legacy_history_file)
            if history is not None:
                self.save_history(history)
                print(
                    f"Migrated {len(history.records)} record(s) from"
                    f" {LEGACY_HISTORY_FILENAME} to {HISTORY_FILENAME}."
                    f" The old file is kept as a backup and can be deleted once"
                    f" you are happy with the new one."
                )
                return history

        return self._scan_history_from_disk()

    def _read_history_file(self, path: Path) -> ConversionHistory | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            records = [ConversionRecord.from_dict(r) for r in data.get("records", [])]
            return ConversionHistory(
                schema_version=int(data.get("schema_version", 0)),
                last_run=data.get("last_run"),
                total_found=data.get("total_found", 0),
                converted=data.get("converted", 0),
                skipped=data.get("skipped", 0),
                failed=data.get("failed", 0),
                records=records,
            )
        except Exception as e:
            print(f"Warning: Failed to parse {path.name}: {e}")
            return None

    def _scan_history_from_disk(self) -> ConversionHistory:
        attachments = self.find_convertible_attachments()
        converted_count = 0
        failed_count = 0
        records = []

        for p in attachments:
            existing = self.existing_sidecar_for(p)
            if existing is not None:
                status, err_msg = "converted", None
                sidecar = existing
                converted_count += 1
            else:
                status = "failed"
                err_msg = "No valid Markdown sidecar found"
                sidecar = self.sidecar_path_for(p)
                failed_count += 1

            records.append(
                ConversionRecord(
                    source_path=str(p),
                    sidecar_path=str(sidecar),
                    status=status,
                    timestamp="Dynamic Scan",
                    error_message=err_msg,
                )
            )

        return ConversionHistory(
            last_run="Dynamic Disk Scan",
            total_found=len(attachments),
            converted=converted_count,
            skipped=0,
            failed=failed_count,
            records=records,
        )

    def load_pdf_history(self) -> ConversionHistory:
        """Deprecated alias for ``load_history``."""
        return self.load_history()

    def save_history(self, history: ConversionHistory) -> None:
        history.schema_version = CONVERSION_HISTORY_SCHEMA_VERSION
        history.last_run = timestamps.now()
        data = asdict(history)
        atomic_write_text(self.history_file, json.dumps(data, indent=2))

    def save_pdf_history(self, history: ConversionHistory) -> None:
        """Deprecated alias for ``save_history``."""
        self.save_history(history)

    # ── Timeline writes ───────────────────────────────────────────────

    def write_master_timeline(self, content: str) -> Path:
        timeline_file = self.base_path / MASTER_TIMELINE_FILENAME
        return atomic_write_text(timeline_file, content)

    @property
    def timeline_dir(self) -> Path:
        return self.base_path / TIMELINE_DIRNAME

    def write_timeline_shard(self, filename: str, content: str) -> Path:
        directory = self.timeline_dir
        directory.mkdir(parents=True, exist_ok=True)
        return atomic_write_text(directory / filename, content)

    def prune_timeline_shards(
        self, keep: set[str], owned: Callable[[str], bool]
    ) -> list[Path]:
        """Remove shards that no longer have content, and only those.

        A re-render after messages were removed must not leave a stale month
        behind claiming events that are gone - the timeline is derived, and a
        derived artifact that outlives its source is a lie with a timestamp.
        ``owned`` decides what this module wrote: anything else a user put in
        the directory is left exactly where it is.
        """
        directory = self.timeline_dir
        if not directory.exists():
            return []
        removed: list[Path] = []
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.name not in keep and owned(path.name):
                path.unlink()
                removed.append(path)
        return removed

    @staticmethod
    def write_email_summary(unit_dir: Path, content: str) -> Path:
        summary_file = Path(unit_dir) / EMAIL_SUMMARY_FILENAME
        return atomic_write_text(summary_file, content)
