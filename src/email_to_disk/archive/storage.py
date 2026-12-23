"""``ArchiveStorage`` — handle to the on-disk mailbox.

Types and constants that used to live here have moved to sibling modules
(``export_state``, ``units``, ``conversion``). They are re-exported below so
every existing ``from email_to_disk.archive.storage import X`` keeps working.
"""

from collections.abc import Callable, Iterable, Iterator
from datetime import tzinfo
import fnmatch
import json
import os
import sqlite3
from pathlib import Path

from email_to_disk.archive import time_frame
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.email_tools import EmailTools, normalise_filename
from email_to_disk.archive.provenance import (
    STATUS_CONVERTED,
    STATUS_FAILED,
    STATUS_NOTHING_FOUND,
    STATUS_SKIPPED,
    SidecarRecord,
    found_nothing,
    is_heard_name,
    read_manifest,
    written_sidecars,
)
from email_to_disk.archive import timestamps
from email_to_disk.archive.text_decoding import decode_text

# ── Re-exports (keep every public name importable from this path) ──────────

from email_to_disk.archive.export_state import (  # noqa: F401
    EXPORT_STATE_SCHEMA_VERSION,
    ExportState,
    as_int,
    as_int_list,
    as_optional_int,
)
from email_to_disk.archive.acquisition import (  # noqa: F401
    ACQUISITION_FILENAME,
    ACQUISITION_SCHEMA_VERSION,
    AcquisitionStore,
    acquisition_path,
    state_from_tree,
)
from email_to_disk.archive.units import (  # noqa: F401
    ANALYSIS_FILENAME,
    ANALYSIS_OUTPUT_NAMES,
    ANALYSIS_OUTPUT_PREFIXES,
    ANNOTATIONS_FILENAME,
    BODY_FILENAME,
    EMAIL_SUMMARY_FILENAME,
    EML_FILENAME,
    EXPLAIN_FILENAME,
    EXPLAIN_RECORD_FILENAME,
    LEGACY_UNIT_METADATA_FILENAME,
    MASTER_TIMELINE_FILENAME,
    NOT_DOCUMENT_SUFFIXES,
    PIPELINE_OUTPUT_NAMES,
    PIPELINE_OUTPUT_SUFFIXES,
    RECORDED_INPUT_KEYS,
    TIMELINE_DIRNAME,
    UNIT_METADATA_FILENAME,
    AnalysisUnit,
    REGISTER_CORRESPONDENCE,
    REGISTER_KNOWLEDGE,
    REGISTERS,
    UnitKind,
    unit_register,
    atomic_write_text,
    carries_translation_record,
    is_attachment_sidecar,
    is_generated_markdown,
    is_not_document,
    is_pipeline_output,
    is_recorded_translation,
    _display_date,
    _identify_message,
    _is_superseded_legacy_sidecar,
    _parse_folder_name,
    _read_addresses,
    _read_recorded_participants,
    _read_threading,
    read_unit_kind,
    recorded_input_names,
    UnitMetadata,
    _sidecar_sources,
    _split_address,
    recorded_header_participants,
    recorded_transcripts,
)
from email_to_disk.archive.conversion import (  # noqa: F401
    HISTORY_FILENAME,
    LEGACY_HISTORY_FILENAME,
    ConversionHistory,
    ConversionRecord,
    is_broken_symlink,
    _is_convertible_entry,
    _stable_path,
)


def iter_unit_dirs(base_path: str | Path) -> Iterator[Path]:
    """Every message folder under ``base_path``, lazily, without walking inside one.

    The rule ``ArchiveStorage.list_unit_dirs`` sorts, for callers that read a
    capped sample (``budget``, ``diag``) and must not touch the archive: no
    directory is created, and an absent or unreadable one yields nothing. A
    name carrying ``_`` is a unit and the walk stops there; an account,
    folder or source slug never carries one (``archive.layout``), so mail at
    ``<account>/<folder>/<period>/`` is reached the same way as chat at
    ``whatsapp/<conversation>/<period>/`` or a unit an older archive filed at
    ``<period>/``. Directory names are visited in sorted order, so a capped
    sample is the same on every run.
    """
    for dirpath, dirnames, _ in os.walk(base_path):
        # Hidden directories are the superseded holding areas; skipping
        # them here also keeps os.walk out of them entirely.
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in dirnames:
            if "_" in name:
                yield Path(dirpath) / name
        dirnames[:] = [d for d in dirnames if "_" not in d]


def is_markdown_name(name: str) -> bool:
    """Whether a file named ``name`` is Markdown: ``.md`` in any case.

    ``is_pipeline_output``, which keeps ``convert`` off Markdown, and the index
    lower the suffix too, and ``import-files`` brings a ``NOTES.MD`` in as a
    document. Which Markdown is an *input* is ``is_generated_markdown``'s
    question; this pipeline only ever writes a lowercase ``.md``.
    """
    return name.lower().endswith(".md")


def is_markdown_input(
    name: str,
    *,
    sibling_names: Iterable[str],
    translation_languages: Iterable[str] = (),
    recorded_names: Iterable[str] = (),
    input_names: Iterable[str] = (),
    unit_dir: Path | None = None,
) -> bool:
    """Whether the file ``name`` in a unit folder is Markdown a stage reads.

    The one rule, asked by ``analysable_inputs`` for what the model reads and
    by the index for a file's role, so the two cannot drift (module 7):
    Markdown in any case (``is_markdown_name``), not something this pipeline
    generated (``is_generated_markdown``), and not a translation that carries
    the translator's record in its head (``carries_translation_record``).
    ``unit_dir`` is where that head is read; without one only the names and
    the records decide.
    """
    if not is_markdown_name(name):
        return False
    if is_generated_markdown(
        name, sibling_names, translation_languages, recorded_names, input_names
    ):
        return False
    return unit_dir is None or not carries_translation_record(
        Path(unit_dir) / name, recorded_names, input_names
    )


#: Input files whose decoding this process has said already (bug 138). The
#: index, ``render`` and ``report`` load every unit, so a line per load would
#: repeat; one per file per run is what ``convert`` says for a ``.txt``.
_DECODING_SAID: set[str] = set()


def _read_markdown_input(path: Path, archive_root: str | Path | None) -> str:
    """An input Markdown file's text, decoded as a ``.txt`` attachment is (bug 138).

    Through ``text_decoding``: a file that is not UTF-8 keeps every byte and
    the run says how it was read, once per file. A file with a UTF-8 byte-order
    mark is UTF-8 and says nothing.
    """
    decoded = decode_text(path.read_bytes())
    if decoded.encoding == "utf-8" and not decoded.replaced:
        return decoded.text
    key = os.path.abspath(path)
    if key not in _DECODING_SAID:
        _DECODING_SAID.add(key)
        shown = (
            shown_path(path, archive_root)
            if archive_root is not None
            else f"{path.parent.name}/{path.name}"
        )
        where = (
            f"; {decoded.replaced} byte(s) were not UTF-8, the first on line {decoded.first_line}"
            if decoded.basis == "fallback"
            else ""
        )
        print(f"Note: {shown} is not UTF-8; read as {decoded.note}{where}.")
    return decoded.text


def analysable_inputs(
    unit_dir: Path,
    translation_languages: Iterable[str] = (),
    metadata: dict | None = None,
    archive_root: str | Path | None = None,
) -> Iterator[tuple[str, str]]:
    """Every input a stage reads in this folder, as ``(name, text)``, lazily.

    The one definition of "what the model reads" (bug 104): ``load_unit``
    collects all of it, and ``report.has_analysable_text`` asks only whether
    there is a first one, so the two cannot count a folder differently.

    The body comes first, under ``BODY_FILENAME``, and only when its text is
    not empty. It is read as UTF-8 and a byte that is not UTF-8 is dropped:
    this pipeline writes the file itself, always as UTF-8 (``acquire/mime.py``,
    the chat importer), so the shared decoder for files of unknown encoding
    (``text_decoding``) is not the rule here, and a body with no UTF-8 in it
    gives the model nothing.

    Then each input Markdown file in name order, its text however short:
    which files those are is ``is_markdown_input``. A Markdown file is a file
    of unknown encoding, imported as the user had it, so it is read through
    ``text_decoding`` and one that is not UTF-8 is said, relative to
    ``archive_root`` (bug 138).

    ``metadata`` is the unit's, already loaded: it names what acquisition
    brought in. A read that fails raises ``OSError``.
    """
    body_file = unit_dir / BODY_FILENAME
    if body_file.is_file():
        body_text = body_file.read_text(encoding="utf-8", errors="ignore")
        if body_text:
            yield BODY_FILENAME, body_text

    entries = sorted(unit_dir.iterdir())
    sibling_names = {p.name for p in entries}
    recorded = written_sidecars(unit_dir)
    brought_in = recorded_input_names(metadata)
    for md_file in entries:
        # import-files keeps a folder's shape, so "notes.md" can be a directory.
        if not is_markdown_name(md_file.name) or not md_file.is_file():
            continue
        if not is_markdown_input(
            md_file.name,
            sibling_names=sibling_names,
            translation_languages=translation_languages,
            recorded_names=recorded,
            input_names=brought_in,
            unit_dir=unit_dir,
        ):
            continue
        yield md_file.name, _read_markdown_input(md_file, archive_root)


# ── ArchiveStorage ─────────────────────────────────────────────────────────


class ArchiveStorage:
    def __init__(
        self,
        base_dir: str | Path,
        *,
        zone: str | tzinfo | None = None,
        archive_root: str | Path | None = None,
    ):
        """``zone`` is the archive's declared zone (``settings.time_zone``).

        Every stage that files or orders by time reads it from here. It
        defaults to ``DEFAULT_TIME_ZONE`` for a caller holding no settings (a
        test); every production caller passes the setting, which
        ``tests/test_time_frame.py`` checks by reading the source.

        ``archive_root`` is what a line on screen is relative to. It is
        ``base_dir`` unless this handle is for one stream inside the archive
        (``<archive>/<account>/<folder>``), which passes ``settings.output_dir``
        so a warning names ``work/INBOX/...`` and not a path from the stream.
        """
        self.zone: tzinfo = time_frame.zone_of(zone or time_frame.DEFAULT_TIME_ZONE)
        self.base_path = Path(base_dir).resolve()
        self.archive_root = (
            Path(archive_root).expanduser().resolve()
            if archive_root is not None
            else self.base_path
        )
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.export_state_file = self.base_path / "export_state.json"
        self.acquisition_file = acquisition_path(self.base_path)
        self._acquisition: AcquisitionStore | None = None

    # ── Export state ───────────────────────────────────────────────────

    def acquisition_store(self) -> AcquisitionStore:
        """This tree's acquisition store. Opens nothing until it is used."""
        if self._acquisition is None:
            self._acquisition = AcquisitionStore(self.acquisition_file)
        return self._acquisition

    def close_acquisition_store(self) -> None:
        if self._acquisition is not None:
            self._acquisition.close()
            self._acquisition = None

    def load_export_state(self) -> ExportState:
        """The acquisition bookkeeping: SQLite, then a leftover JSON, then empty.

        SQLite wins outright once it exists. ``save_export_state`` no longer
        writes ``export_state.json`` and nothing in this pipeline deletes from a
        mailbox, so a migrated archive keeps a frozen copy of what was true on
        the day the store took over - and merging that back in would resurrect a
        UID map the export has since moved past.

        An unreadable database is a warning and a fall back to whatever JSON is
        still there, never an exception: the file is derived, and failing the
        export over it would be losing a run to protect a cache.
        """
        if self.acquisition_file.exists():
            try:
                return self.acquisition_store().snapshot()
            except sqlite3.Error as e:
                print(
                    f"Warning: failed to read {shown_path(self.acquisition_file, self.archive_root)}: {e}"
                )
                self.close_acquisition_store()
        return self._load_export_state_json()

    def _load_export_state_json(self) -> ExportState:
        """The pre-14b file, still read so an existing archive resumes rather than re-exports."""
        if not self.export_state_file.exists():
            return ExportState()
        try:
            data = json.loads(self.export_state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:  # ValueError: not JSON, or not UTF-8
            print(
                f"Warning: failed to parse {shown_path(self.export_state_file, self.archive_root)}: {e}"
            )
            return ExportState()
        if not isinstance(data, dict):
            return ExportState()

        messages = data.get("messages")
        identities = data.get("identities")
        last_run = data.get("last_run")
        return ExportState(
            schema_version=as_int(data.get("schema_version", 0), 0),
            server=str(data.get("server", "") or ""),
            folder=str(data.get("folder", "") or ""),
            uidvalidity=as_optional_int(data.get("uidvalidity")),
            highest_uid_seen=as_int(data.get("highest_uid_seen", 0), 0),
            messages={str(k): str(v) for k, v in messages.items()}
            if isinstance(messages, dict)
            else {},
            identities=(
                {str(k): str(v) for k, v in identities.items()}
                if isinstance(identities, dict)
                else {}
            ),
            failed_uids=as_int_list(data.get("failed_uids")),
            last_run=last_run if isinstance(last_run, str) else None,
        )

    def save_export_state(self, state: ExportState) -> Path:
        """Sync the whole state into the store, in one transaction.

        Writes SQLite and only SQLite. It does not write ``export_state.json``
        and it does not delete one: this pipeline does not remove files from a
        mailbox, and a leftover is already excluded from attachment discovery by
        ``PIPELINE_OUTPUT_NAMES``.
        """
        state.schema_version = EXPORT_STATE_SCHEMA_VERSION
        state.last_run = timestamps.now()
        self.acquisition_store().replace(state)
        return self.acquisition_file

    def clear_export_state(self) -> None:
        """Forget everything acquired here - both stores.

        The JSON has to go too. ``load_export_state`` prefers SQLite, so
        removing only the database would let a leftover ``export_state.json``
        stand back up as the state a caller just asked to be rid of.
        """
        self.close_acquisition_store()
        self.export_state_file.unlink(missing_ok=True)
        for suffix in ("", "-wal", "-shm"):
            self.acquisition_file.with_name(self.acquisition_file.name + suffix).unlink(
                missing_ok=True
            )

    def relative_dir(self, path: Path) -> str:
        """Path relative to the mailbox root, as the acquisition store records it."""
        try:
            return str(Path(path).resolve().relative_to(self.base_path))
        except ValueError:
            return str(path)

    def relative_to_root(self, path: Path) -> str:
        """A file named *inside* the archive, for any record that outlives the run.

        The mailbox is designed to be movable - ``SourceRef`` says outright that
        a source reference is a filename inside the folder and never an absolute
        path - and a record naming a location on the machine that wrote it is
        silently about nothing once the tree is copied
        (bug 52).
        ``ArchiveStorage.resolve_full_path`` is the way back to something a human
        can open.

        Unlike ``relative_dir`` this does not ``resolve()``: attachment
        discovery already resolved what could be resolved, and resolving a
        broken symlink reports the missing target rather than the entry sitting
        in the mailbox. A path from outside the archive falls back to its
        filename - still not an absolute location.
        """
        path = Path(path)
        try:
            return str(path.relative_to(self.base_path))
        except ValueError:
            return path.name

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
        self,
        msg_date,
        subject: str,
        msg_id_str: str,
        *,
        tree: str | Path | None = None,
    ) -> Path:
        """``<root>[/<tree>]/<YYYY-MM-DD>/<YYYY-MM-DD_HHMM_subject_id>``.

        Day rather than month (feature 14b): at tens of thousands of messages a
        month holds thousands of entries, and enumerating a directory is the
        first cost every stage pays. Existing month folders are *not* migrated
        by this - ``list_unit_dirs`` walks rather than assuming a shape, so both
        layouts are found in the same archive, and ``corpus reorganize``
        is the migration.

        ``tree`` is where one import kind files under this handle's root
        (``archive.layout``: ``whatsapp/<conversation>``, ``files/<source>``,
        ``web/<host>``). The IMAP export passes none: its handle is already
        rooted at ``<account>/<folder>``. A tree must stay inside the root, so
        an absolute one or one climbing out with ``..`` is refused rather than
        written wherever it points.

        The day and time are the archive's declared zone's (ADR-0012), not
        the machine's and not the sender's: a mail stamped ``23:30 +0000`` is
        filed under the next day in Berlin. A naive ``msg_date`` is read as
        already being in that zone.
        """
        filed = time_frame.read_in(msg_date, self.zone).astimezone(self.zone)
        day_folder = filed.strftime("%Y-%m-%d")
        time_stamp = filed.strftime("%Y-%m-%d_%H%M")
        sanitized_subj = EmailTools.sanitize_filename(subject)

        email_folder = (
            self._tree_root(tree)
            / day_folder
            / f"{time_stamp}_{sanitized_subj}_{msg_id_str}"
        )
        email_folder.mkdir(parents=True, exist_ok=True)
        return email_folder

    def _tree_root(self, tree: str | Path | None) -> Path:
        """``base_path / tree``, or a ValueError when ``tree`` would leave the root."""
        if tree is None:
            return self.base_path
        relative = Path(tree)
        if relative.is_absolute() or relative.drive or ".." in relative.parts:
            raise ValueError(
                f"A unit's tree must be relative to the archive and stay inside it: {tree}"
            )
        return self.base_path / relative

    SUPERSEDED_DIR_PREFIX = ".superseded-"

    def supersede_unit_dirs(
        self, relative_dirs: Iterable[str], label: str
    ) -> Path | None:
        """Move already-exported message folders into a hidden holding area.

        Used when the UIDs those folders were named after stop meaning anything
        (a UIDVALIDITY change): the same messages are about to be re-exported
        under new names, and the old folders would otherwise stay on disk as a
        second, invisible copy of the mailbox that every later stage still reads
        - so every event in it would be counted twice.

        Only folders this pipeline recorded in the acquisition store are moved,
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
                destination = EmailTools.unique_path(
                    destination.parent, destination.name
                )
            try:
                source.rename(destination)
            except OSError as e:
                print(
                    f"Warning: could not move {shown_path(source, self.archive_root)} aside: {e}"
                )
                continue
            moved += 1
        if not moved:
            return None
        print(
            f"Moved {moved} superseded message folder(s) into "
            f"{shown_path(holding, self.archive_root)}/."
        )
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

        Still a walk rather than a fixed two-level scan, and feature 14b is why
        that was worth keeping: ``<root>/<YYYY-MM>/<message>`` became
        ``<root>/<YYYY-MM-DD>/<message>`` without this method changing, so an
        archive holding both layouts at once - which is exactly what a
        half-finished ``reorganize`` leaves - lists the same either way. The
        walk itself is ``iter_unit_dirs``.
        """
        return sorted(iter_unit_dirs(self.base_path))

    def load_unit(
        self,
        unit_dir: Path,
        translation_languages: Iterable[str] = (),
    ) -> AnalysisUnit | None:
        """Load one message's analysable text, metadata, and headers.

        Only genuine *inputs* are collected: attachment sidecars and the message
        body. Anything this pipeline generated - ``analysis.json``,
        ``unit_summary.md``, translations - is excluded, so a second run can
        never analyse its own output (see ``is_generated_markdown``).

        ``translation_languages`` names the configured translation languages so
        ``report.pdf_German.md`` is recognised even when its source sidecar has
        since been deleted. A translation that carries the translator's front
        matter is recognised by that record whatever its name and whatever is
        configured now (``is_recorded_translation``, review RV3); the language
        list only matters for one written before the record existed.

        What counts as an input is ``analysable_inputs``, which ``report``
        asks too.
        """
        if not unit_dir.is_dir():
            return None

        metadata = self.load_unit_metadata(unit_dir, archive_root=self.archive_root)
        documents = self.source_documents(
            unit_dir, translation_languages, metadata=metadata
        )
        # A ``.md`` can never be named ``message_body.txt``.
        body_text = documents.pop(BODY_FILENAME, "")

        if not body_text and not documents:
            return None

        folder_name = unit_dir.name
        uid, subject, sent_at, date_str = _identify_message(folder_name, metadata)
        sender, recipients = _read_addresses(unit_dir / EML_FILENAME, self.archive_root)
        message_id, in_reply_to, references = _read_threading(metadata)
        kind = read_unit_kind(metadata)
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

    def source_documents(
        self,
        unit_dir: Path,
        translation_languages: Iterable[str] = (),
        *,
        metadata: dict | None,
    ) -> dict[str, str]:
        """``load_unit(unit_dir).source_documents()``, given the metadata already read.

        The same texts, in the same order: the body first when it is not
        empty, then the input Markdown files (``analysable_inputs``, which
        ``load_unit`` reads them through). Empty where ``load_unit`` returns
        None. For a caller that needs only the texts verification read (the
        index cutting every unit), without the headers, addresses and
        threading ``load_unit`` reads besides.
        """
        if not unit_dir.is_dir():
            return {}
        return dict(
            analysable_inputs(
                unit_dir, translation_languages, metadata, self.archive_root
            )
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
    def load_unit_metadata(
        unit_dir: Path, *, archive_root: str | Path | None = None
    ) -> dict | None:
        """The unit's metadata, or None. ``archive_root`` is what a warning is relative to.

        A static method cannot know the archive; a caller that does passes it.
        Without it the warning names the file and its folder as it always did.
        """
        path = ArchiveStorage.unit_metadata_path(unit_dir)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:  # ValueError: not JSON, or not UTF-8
            where = (
                shown_path(path, archive_root)
                if archive_root is not None
                else f"{path.name} in {unit_dir.name}"
            )
            print(f"Warning: failed to parse {where}: {e}")
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def read_metadata(
        unit_dir: Path, *, archive_root: str | Path | None = None
    ) -> UnitMetadata | None:
        """The unit's metadata as ``UnitMetadata``, or None where ``load_unit_metadata`` gives None."""
        data = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root)
        return None if data is None else UnitMetadata.from_dict(data)

    @staticmethod
    def recorded_input_names(unit_dir: Path) -> frozenset[str]:
        """What acquisition recorded as files it brought into ``unit_dir``.

        The write paths need this as well as the read path: a name in here is a
        user's document, so it is neither a sidecar of anything nor a legal
        target to write a sidecar onto. Empty when the folder has no metadata,
        which is the "no claim" case every rule that consults it falls back from.
        """
        return recorded_input_names(ArchiveStorage.load_unit_metadata(Path(unit_dir)))

    @staticmethod
    def given_transcript(recording: Path) -> Path | None:
        """The text file that arrived as the transcript of ``recording``, or None.

        Only a ``.txt`` counts. A ``.vtt`` says the same words again.
        """
        recording = Path(recording)
        named = recorded_transcripts(
            ArchiveStorage.load_unit_metadata(recording.parent)
        )
        for text, heard in named.items():
            path = recording.with_name(text)
            if heard == recording.name and path.suffix.lower() == ".txt":
                return path if path.is_file() else None
        return None

    # ── Conversion discovery ──────────────────────────────────────────

    def find_convertible_attachments(
        self,
        suffixes: Iterable[str],
        *,
        unit_dirs: Iterable[Path] | None = None,
    ) -> list[Path]:
        """Every attachment under the mailbox that some extractor can convert.

        ``suffixes`` is the suffix set of the extractor registry, which the
        caller passes (``convert.registry.default_registry().suffixes()``), so
        registering a new extractor is enough to make its format discoverable.
        This module does not import ``convert``: the archive layer loads no
        layer above it.

        Pipeline outputs (``*.md`` sidecars, ``email.eml``, ``export_state.json``,
        ``MASTER_TIMELINE.md``, dotfiles, ...) are excluded unconditionally; see
        ``is_pipeline_output``. That list still names the retired
        ``conversion_history.json``, so a leftover copy in an existing archive
        is not offered to an extractor.

        Scoped to the analysis units rather than to the whole tree. ``rglob("*")``
        over the archive root enumerated everything on every ``convert`` and
        every ``summarize``, at a cost with no relation to how much was new -
        which feature 14
        named as degrading before the JSON did. The walk *inside* each unit
        stays, because ``import`` can bring in a directory of nested files.

        ``unit_dirs`` narrows that walk to named folders (``convert --unit``).
        It is a restriction, not a different discovery rule.

        A consequence worth naming: an attachment sitting at the archive root,
        outside any unit, is no longer found. It never belonged to a unit, so no
        stage after conversion could have read its sidecar anyway.
        """
        wanted = self._extractor_suffixes(suffixes)
        return sorted(
            p
            for p in self._attachment_candidates(unit_dirs)
            if p.suffix.lower() in wanted
        )

    def find_unreadable_attachments(
        self,
        suffixes: Iterable[str],
        *,
        unit_dirs: Iterable[Path] | None = None,
    ) -> list[Path]:
        """Every attachment no extractor reads: the rest of what the walk above sees.

        Review RC8: a ``.doc``, ``.xls``,
        ``.rtf``, ``.heic``, ``.msg``, ``winmail.dat``, ``.zip`` or voice
        message was neither converted nor counted, so a message whose content
        was only that reported nothing missing. Counting it is the whole fix
        here; reading one of those formats is a converter's job, and until one
        is registered the file is kept, listed, and not guessed at.

        What is no document at all - a signature, an icon - is not a gap, and is
        left to ``find_non_documents``.
        """
        wanted = self._extractor_suffixes(suffixes)
        return sorted(
            p
            for p in self._attachment_candidates(unit_dirs)
            if p.suffix.lower() not in wanted and not is_not_document(p)
        )

    def find_non_documents(
        self,
        suffixes: Iterable[str],
        *,
        unit_dirs: Iterable[Path] | None = None,
    ) -> list[Path]:
        """Attachments that are no document (``NOT_DOCUMENT_SUFFIXES``): kept, counted apart.

        A suffix an extractor is registered for is that extractor's, even when
        it is listed as no document: registering a reader is the stronger claim.
        """
        wanted = self._extractor_suffixes(suffixes)
        return sorted(
            p
            for p in self._attachment_candidates(unit_dirs)
            if is_not_document(p) and p.suffix.lower() not in wanted
        )

    @staticmethod
    def _extractor_suffixes(suffixes: Iterable[str]) -> set[str]:
        return {s.lower() for s in suffixes}

    def _attachment_candidates(self, unit_dirs: Iterable[Path] | None) -> list[Path]:
        """Every file in the units that is not pipeline output, whatever its format.

        A transcript that arrived with its recording is left out: ``convert``
        reads it as the text of that recording (``given_transcript``).
        """
        scan = list(unit_dirs) if unit_dirs is not None else self.list_unit_dirs()
        return [
            _stable_path(p)
            for unit_dir in scan
            for transcripts in (self._transcript_files(unit_dir),)
            for p in unit_dir.rglob("*")
            if _is_convertible_entry(p)
            and p not in transcripts
            and not is_pipeline_output(p)
            # A hidden *directory* hides its contents too, which is what keeps a
            # superseded export from being converted a second time.
            and not self._is_hidden(p)
        ]

    @staticmethod
    def _transcript_files(unit_dir: Path) -> frozenset[Path]:
        names = recorded_transcripts(ArchiveStorage.load_unit_metadata(unit_dir))
        return frozenset(unit_dir / name for name in names)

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

        ``NOTES.MD`` is found as ``notes.md`` is (``is_markdown_name``, bug
        104): ``rglob("*.md")`` is case-sensitive on every POSIX system, macOS
        included, so ``translate`` passed over a document ``load_unit`` reads.
        """
        all_md = sorted(
            p.resolve()
            for p in self.base_path.rglob("*")
            if is_markdown_name(p.name) and p.is_file() and not self._is_hidden(p)
        )
        if not patterns and not exclude_patterns:
            return all_md

        matched = []
        for p in all_md:
            # Check inclusion filters
            if patterns:
                is_match = any(
                    fnmatch.fnmatch(p.name, pat)
                    or fnmatch.fnmatch(p.name.lower(), pat.lower())
                    for pat in patterns
                )
            else:
                is_match = True

            # Check exclusion filters
            if is_match and exclude_patterns:
                is_excluded = any(
                    fnmatch.fnmatch(p.name, pat)
                    or fnmatch.fnmatch(p.name.lower(), pat.lower())
                    for pat in exclude_patterns
                )
                if is_excluded:
                    is_match = False

            if is_match:
                matched.append(p)
        return matched

    def get_unconverted_or_failed_attachments(
        self,
        suffixes: Iterable[str],
        *,
        unit_dirs: Iterable[Path] | None = None,
    ) -> list[Path]:
        """Attachments with no usable sidecar yet (new or legacy name)."""
        return [
            path
            for path in self.find_convertible_attachments(suffixes, unit_dirs=unit_dirs)
            if self.existing_sidecar_for(path) is None
        ]

    def recorded_nothing_found(self, attachment_path: Path) -> SidecarRecord | None:
        """The folder's failed row for this attachment when it says the file holds no text.

        None when a sidecar exists, when no row is recorded, or when the
        recorded reason is any other failure. A plain ``convert`` passes over
        such a file instead of reading it again (ADR-0006).
        """
        if self.existing_sidecar_for(attachment_path) is not None:
            return None
        sidecar = self.sidecar_path_for(attachment_path)
        row = read_manifest(sidecar.parent).get(normalise_filename(sidecar.name))
        if row is None or row.status != STATUS_FAILED:
            return None
        return row if found_nothing(row.error_message) else None

    def get_unconverted_or_failed_pdfs(self) -> list[Path]:
        """Deprecated: use ``get_unconverted_or_failed_attachments``."""
        return self.get_unconverted_or_failed_attachments(suffixes={".pdf"})

    def resolve_full_path(self, record_path: str) -> Path:
        """A recorded name turned back into a path on this machine.

        The inverse of ``relative_to_root``, and what makes a relative record
        printable: ``stats --verbose`` has to name a file the user can open. An
        already-absolute value is returned untouched, so a record written by an
        older version still resolves.

        A broken symlink is returned as itself: ``resolve()`` reports the target
        it points at, which exists nowhere, and ``stats --verbose`` would then
        name something that is not the attachment the user has to go and fix.
        """
        p = Path(record_path)
        if p.is_absolute():
            return p
        full = self.base_path / p
        return full if is_broken_symlink(full) else full.resolve()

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
        candidates = [ArchiveStorage.sidecar_path_for(attachment_path)]
        # Audio became convertible long after the legacy name was retired, so
        # `memo.md` beside `memo.ogg` is some other file's text, never its
        # transcript. Taking it for one left the recording unheard for good.
        if not is_heard_name(attachment_path.name):
            candidates.append(ArchiveStorage.legacy_sidecar_path_for(attachment_path))
        for candidate in candidates:
            if candidate.name in brought_in:
                continue
            if candidate.exists() and candidate.stat().st_size > 0:
                return candidate
        return None

    # ── Conversion history ────────────────────────────────────────────

    def load_history(self, suffixes: Iterable[str]) -> ConversionHistory:
        """What conversion has done to this archive, reconstructed from the archive.

        ``suffixes`` is the suffix set of the extractor registry, as for
        ``find_convertible_attachments``.

        There is no history *file* any more. ``conversion_history.json`` stored
        absolute paths, so copying the mailbox left every record naming a
        location on the machine that wrote it, and it was cleared and rebuilt on
        every run, so it only ever described the latest one
        (bug 52, old decision 4). Both are
        properties of being one file at the archive root, which is why it was
        retired rather than repaired: ``.sidecars.json`` already records the same
        event per folder, relatively, merged.

        So this walks the attachments and asks each folder's manifest. A
        leftover ``conversion_history.json`` or ``pdf_conversion_history.json``
        in an existing archive is **ignored** - and left alone, because nothing
        in this pipeline deletes from a mailbox. It stays in
        ``PIPELINE_OUTPUT_NAMES``, so it is still not mistaken for an attachment.

        The reconstruction is honest about what it cannot know. A sidecar with
        no record reads as converted, because the sidecar is there; a missing
        sidecar reads as failed, with the recorded reason when a failed attempt
        left one and the generic finding when it did not.
        """
        attachments = self.find_convertible_attachments(suffixes)
        manifests: dict[Path, dict[str, SidecarRecord]] = {}
        counts = {
            STATUS_CONVERTED: 0,
            STATUS_SKIPPED: 0,
            STATUS_FAILED: 0,
            STATUS_NOTHING_FOUND: 0,
        }
        records: list[ConversionRecord] = []

        for path in attachments:
            directory = path.parent
            if directory not in manifests:
                manifests[directory] = read_manifest(directory)
            record = self._reconstructed_record(path, manifests[directory])
            counts[record.status] += 1
            records.append(record)

        recorded_at = [r.timestamp for r in records if r.timestamp != self.SCAN_LABEL]
        return ConversionHistory(
            last_run=max(recorded_at, default=self.SCAN_LABEL),
            total_found=len(attachments),
            converted=counts[STATUS_CONVERTED],
            skipped=counts[STATUS_SKIPPED],
            failed=counts[STATUS_FAILED],
            nothing_found=counts[STATUS_NOTHING_FOUND],
            records=records,
            unreadable=[
                self.relative_to_root(p)
                for p in self.find_unreadable_attachments(suffixes)
            ],
            not_documents=[
                self.relative_to_root(p) for p in self.find_non_documents(suffixes)
            ],
        )

    #: Stands in for the timestamp a manifest did not record, which is every
    #: sidecar in an archive converted before the manifest existed.
    SCAN_LABEL = "Archive scan"

    def _reconstructed_record(
        self, path: Path, manifest: dict[str, SidecarRecord]
    ) -> ConversionRecord:
        """One attachment's outcome, from the sidecar on disk and the folder's record.

        Whether the sidecar is *there* is the outcome; the manifest only says
        more about it. A record of a **failed** attempt is not read as
        describing a file that now exists under that name - nothing was written
        under it - which is the rule ``provenance.written_sidecars`` applies
        everywhere else.
        """
        existing = self.existing_sidecar_for(path)
        sidecar = existing if existing is not None else self.sidecar_path_for(path)
        recorded = manifest.get(sidecar.name)

        if existing is None:
            error_message = (
                recorded.error_message
                if recorded is not None and recorded.error_message
                else "No valid Markdown sidecar found"
            )
            status = (
                STATUS_NOTHING_FOUND if found_nothing(error_message) else STATUS_FAILED
            )
        else:
            if recorded is not None and recorded.status == STATUS_FAILED:
                recorded = None
            status = (
                recorded.status
                if recorded is not None
                and recorded.status in (STATUS_CONVERTED, STATUS_SKIPPED)
                else STATUS_CONVERTED
            )
            error_message = None

        return ConversionRecord(
            source_path=self.relative_to_root(path),
            sidecar_path=self.relative_to_root(sidecar),
            status=status,
            timestamp=recorded.generated_at
            if recorded is not None
            else self.SCAN_LABEL,
            error_message=error_message,
            extractor=(recorded.extractor or None) if recorded is not None else None,
            used_ocr=recorded.used_ocr if recorded is not None else False,
            page_count=recorded.page_count if recorded is not None else None,
            transcribed=existing is not None
            and (
                is_heard_name(path.name)
                or (
                    recorded is not None
                    and (recorded.transcribed or bool(recorded.transcribed_members))
                )
            ),
        )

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
