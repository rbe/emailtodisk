"""`import-files`: a directory of documents becomes units the pipeline owns.

**`import-files` is to a directory what `import-imap` is to IMAP.** Both copy from a source
this pipeline does not control into a tree it does, and after that every
downstream stage - extraction, analysis, rendering - is identical and needs no
special case for where a unit came from. That framing is
[feature 11](../../../docs/features/11-directory-as-input-source.md)'s decision and
it is what keeps [feature 9](../../../docs/features/09-source-abstraction.md)'s
abstraction thin: a source answers "how do I enumerate", never "where do I
write".

**Why copying rather than reading in place.** Every write path in this pipeline
puts derived output *next to* its input - `sidecar_path_for` appends `.md` in
the attachment's own directory, `write_email_summary` writes into the unit
folder. Pointed at a mailbox this pipeline created, that is correct. Pointed at
somebody's own documents folder it would scatter `.md` sidecars and summaries
through directories we do not own, with the timeline having nowhere to land at
all.

**What one unit is.** A subdirectory of the import root is one unit however many
files it holds - the shape the mailbox already models, where a message is a body
plus its attachments - so a folder of scanned pages belonging to one document
lands as one unit whose events can be quoted against the right page. A loose
file at the root is its own unit, so four hundred invoices dropped in a folder
become four hundred units. **No switch chooses between these**: the user
expresses the intent by how they lay the input out, which is what they were
already doing when they organised their documents.

Nested directories below the first level belong to the unit their top-level
ancestor defines. The unit boundary is the *first* level under the import root,
not every level.

**Where the units land.** ``files/<the import root's name>/<day>/<unit>/``
(``archive.layout``), loose files and subdirectories alike, so a scanned letter
does not share a day folder with a chat and the path says which folder it came
from.

**The size guard refuses rather than reinterprets.** Someone will eventually
point this at a folder of five thousand loose files nested one level down.
Turning that into a single unit would mean one unit whose text fits no chunk
budget and whose verification summary describes five thousand documents at once.
It is named and skipped, with the flag to override printed, rather than silently
becoming something else.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone, tzinfo
import json
import shutil
from pathlib import Path

from email_to_disk.archive.display import shown_path
from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.archive.identity import digest_file, identity_for_documents
from email_to_disk.archive.nest_mail import refuse_until_nested
from email_to_disk.archive.provenance import SIDECAR_MANIFEST_NAME, written_sidecars
from email_to_disk.archive import layout, time_frame, timestamps
from email_to_disk.archive.storage import (
    LEGACY_UNIT_METADATA_FILENAME,
    PIPELINE_OUTPUT_NAMES,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)
from email_to_disk.archive.units import (
    REGISTER_CORRESPONDENCE,
    REGISTER_KNOWLEDGE,
    unit_register,
)

#: Above this many files, a subdirectory is refused rather than made one unit.
#: Not a tuned number - it is far above any folder that is genuinely one
#: document and far below any folder that is somebody's whole disk.
MAX_FILES_PER_UNIT = 200


@dataclass
class UnitPlan:
    """One unit `import` intends to create, before anything is copied."""

    title: str
    source: Path
    files: list[Path] = field(default_factory=list)

    @property
    def newest_mtime(self) -> datetime:
        """The most recent mtime among this unit's files, as an aware instant (UTC).

        A file's mtime is not when anything *happened* - it is when the bytes
        were last written - so the unit records it with ``date_synthesised``
        set, exactly as a message with no Date header does. Downstream stages
        already know not to treat that as evidence.

        An instant rather than a wall time: the folder and the recorded stamp
        are filed in the archive's declared zone (DECISIONS #32), never in the
        clock of the machine that ran the import.
        """
        stamps = []
        for path in self.files:
            try:
                stamps.append(path.stat().st_mtime)
            except OSError:
                continue
        if stamps:
            return datetime.fromtimestamp(max(stamps), tz=timezone.utc)
        return datetime.now(tz=timezone.utc).replace(microsecond=0)


@dataclass
class ImportPlan:
    units: list[UnitPlan] = field(default_factory=list)
    #: (name, file count) for directories the size guard turned away.
    refused: list[tuple[str, int]] = field(default_factory=list)
    #: Archive-relative paths of units this run actually wrote.
    created: list[str] = field(default_factory=list)


def _is_our_own_folder(directory: Path) -> bool:
    """Whether this source directory is one this pipeline previously wrote.

    A positive record, as everywhere: a unit metadata file or a sidecar
    manifest. It decides how the reserved filenames are treated - in one of our
    folders `unit_summary.md` is our output and must not be re-ingested, and in
    somebody's own folder it is their document and must not be dropped.
    """
    return any(
        (directory / name).exists()
        for name in (UNIT_METADATA_FILENAME, LEGACY_UNIT_METADATA_FILENAME, SIDECAR_MANIFEST_NAME)
    )


def _is_importable(path: Path, generated: frozenset[str], ours: bool = False) -> bool:
    """Whether one file in the source directory is a document to bring in.

    **Deliberately not `is_pipeline_output`.** That rule claims the whole `.md`
    extension, on the correct reasoning that inside a *mailbox* every Markdown
    file is something this pipeline wrote. In somebody's own documents folder
    the opposite is true, and applying the mailbox rule here would silently skip
    exactly the files [feature 12](../../../docs/features/12-text-and-markdown-as-input.md)
    exists to accept.

    So the exclusions are narrowed to what is actually decidable:

    - dotfiles, which are nobody's document;
    - anything the source folder's own `.sidecars.json` claims to have
      generated, and - only when the folder is recognisably one of ours - the
      pipeline's reserved filenames. That is how pointing `import-files` at a
      previous archive avoids re-ingesting its own sidecars and summaries, without
      dropping a document from a folder that merely happens to contain a file
      called `unit_summary.md`. A folder with no such record makes no claim,
      and its `.md` files come in as documents.

    A reserved name that does come in is renamed on copy rather than refused -
    see ``_safe_name``.
    """
    name = path.name
    if name.startswith("."):
        return False
    if ours and name in PIPELINE_OUTPUT_NAMES:
        return False
    return name not in generated


def _unit_files(directory: Path) -> list[Path]:
    """Every importable file under one unit directory, at any depth."""
    return [
        path
        for path in sorted(directory.rglob("*"))
        if path.is_file()
        and _is_importable(
            path, frozenset(written_sidecars(path.parent)), _is_our_own_folder(path.parent)
        )
    ]


def plan_import(source_root: Path, max_files: int = MAX_FILES_PER_UNIT) -> ImportPlan:
    """What `import` would create, without touching anything."""
    plan = ImportPlan()
    source_root = Path(source_root)
    try:
        entries = sorted(source_root.iterdir())
    except OSError:
        return plan

    for entry in entries:
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            files = _unit_files(entry)
            if not files:
                continue
            if len(files) > max_files:
                plan.refused.append((entry.name, len(files)))
                continue
            plan.units.append(UnitPlan(title=entry.name, source=entry, files=files))
        elif entry.is_file() and _is_importable(
            entry, frozenset(written_sidecars(source_root)), _is_our_own_folder(source_root)
        ):
            plan.units.append(UnitPlan(title=entry.stem, source=entry, files=[entry]))
    return plan


def existing_identities(storage: ArchiveStorage) -> dict[str, str]:
    """Identity -> relative unit directory, for every unit already in the archive.

    Read from each unit's own recorded metadata rather than from a state file:
    the archive is the thing being asked about, and a state file would introduce
    a second answer that can disagree with it. `report` already walks the tree
    this way on every run.
    """
    found: dict[str, str] = {}
    for unit_dir in storage.list_unit_dirs():
        metadata = ArchiveStorage.load_unit_metadata(
            unit_dir, archive_root=storage.archive_root
        ) or {}
        identity = str(metadata.get("message_identity", "") or "")
        if identity:
            found.setdefault(identity, storage.relative_dir(unit_dir))
    return found


def _digests(files: list[Path]) -> dict[str, str]:
    return {path.name: digest_file(path) for path in files}


def _fresh_unit_dir(
    storage: ArchiveStorage, unit: UnitPlan, identity: str, sequence: int, tree: Path
) -> Path:
    """A directory for this unit that is not already holding a different one.

    The id is taken from the *identity* rather than from a counter, and that is
    not cosmetic. `create_unit_dir` builds a name from timestamp, title and id
    and calls `mkdir(exist_ok=True)` - so with a counter, importing an edited
    version of the same folder in the same minute derived the same name and
    copied the new files **on top of the old ones**, leaving one unit holding
    two versions of a document with no sign anything had happened. An
    identity-derived id cannot collide unless the content and names are
    identical, which is the case that never reaches here.

    The trailing loop covers the remaining case: a folder whose metadata could
    not be read, so its identity was not in the index while its directory exists.
    A second unit is the safe answer there - a duplicate is findable, a merged
    folder is not.
    """
    token = identity[7:15] if identity.startswith("sha256:") else f"{sequence:04d}"
    candidate = storage.create_unit_dir(unit.newest_mtime, unit.title, f"i{token}", tree=tree)
    suffix = 2
    while any(candidate.iterdir()):
        candidate = storage.create_unit_dir(
            unit.newest_mtime, unit.title, f"i{token}-{suffix}", tree=tree
        )
        suffix += 1
    return candidate


def _safe_name(raw: str) -> str:
    """A filename that cannot collide with something this pipeline writes.

    `unique_path` resolves a collision with a file that is already there; it
    cannot resolve one with a file we have not written yet. A user's folder may
    legitimately hold `analysis.json` or `unit_summary.md`, and copying one in
    under its own name would mean the analysis stage overwrites their document
    with ours - a silent loss of the input, which is the failure class this
    whole area of the codebase keeps producing.
    """
    name = EmailTools.sanitize_filename(raw)
    return f"imported_{name}" if name in PIPELINE_OUTPUT_NAMES else name


def import_unit(
    storage: ArchiveStorage,
    unit: UnitPlan,
    sequence: int,
    known: dict[str, str],
    *,
    tree: Path,
    register: str = REGISTER_CORRESPONDENCE,
) -> tuple[str, Path | None]:
    """Copy one unit into the archive. Returns ``(status, unit_dir)``.

    Status is ``imported`` or ``already_present``. Identity is computed from the
    files' bytes *and* their names before anything is copied, so a re-import
    costs a read rather than a duplicate folder - the answer
    [feature 11](../../../docs/features/11-directory-as-input-source.md) left open,
    and the mechanism [feature 5](../../../docs/features/05-content-addressed-message-identity.md)
    already built for the mailbox case rather than a second one invented here.

    ``tree`` is ``files/<source>`` (``layout.files_tree``), the same for every
    unit of one run. The identity check reads the whole archive, so a document
    already imported from a folder of another name is still ``already_present``.
    """
    digests = _digests(unit.files)
    identity = identity_for_documents(digests)
    if identity and identity in known:
        return "already_present", None

    unit_dir = _fresh_unit_dir(storage, unit, identity, sequence, tree)
    copied: list[str] = []
    for path in unit.files:
        destination = EmailTools.unique_path(unit_dir, _safe_name(path.name))
        shutil.copy2(path, destination)
        copied.append(destination.name)

    write_unit_metadata(
        unit_dir, unit, identity, copied, digests, register=register, zone=storage.zone
    )
    if identity:
        known[identity] = storage.relative_dir(unit_dir)
    return "imported", unit_dir


def write_unit_metadata(
    unit_dir: Path,
    unit: UnitPlan,
    identity: str,
    copied: list[str],
    digests: dict[str, str],
    *,
    register: str = REGISTER_CORRESPONDENCE,
    zone: tzinfo | str,
) -> None:
    """Record what this unit is, where it came from, and what we put in it.

    ``documents`` is the load-bearing field and the reason
    [feature 12](../../../docs/features/12-text-and-markdown-as-input.md) becomes
    possible here: it names every file this stage copied in, so a `.md` among
    them is provably the user's input rather than something we generated. In a
    mailbox that question can only be guessed at from the filename; at import
    time it is simply known, and writing it down is the whole of feature 2's
    argument applied one stage earlier.

    ``date_synthesised`` is True without exception. A file's mtime says when its
    bytes were last written, which is not when anything described inside it
    happened, and the archive already has a field that means precisely "this
    timestamp is ours, not the world's". It is written in ``zone``, the
    archive's declared zone, with its offset.
    """
    metadata = {
        "kind": UnitKind.DOCUMENT.value,
        "title": unit.title,
        "date": time_frame.stamp_in(unit.newest_mtime, zone),
        "date_synthesised": True,
        "subject": unit.title,
        # Where it came from, so derived output can be traced back to a document
        # on the user's own disk that this pipeline does not own and never writes to.
        # Absolute: `run_import` resolved the folder it read from.
        "source_path": str(unit.source),
        "imported_at": timestamps.now(),
        "register": unit_register({"register": register}),
        "documents": copied,
        "document_digests": {name: digests.get(name, "") for name in digests},
        "message_identity": identity,
        "content_digest": identity[7:] if identity.startswith("sha256:") else "",
    }
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )


def run_import(
    settings,
    source_dir: str | Path,
    *,
    dry_run: bool = False,
    max_files: int = MAX_FILES_PER_UNIT,
    register: str = REGISTER_CORRESPONDENCE,
) -> ImportPlan:
    """`corpus import-files --from DIR`. Reads DIR, writes only inside the archive.

    Every unit of one run is filed under ``files/<DIR's name>/``
    (``layout.files_tree``). DIR is resolved first, for two reasons: ``--from .``
    has no name of its own until it is, and ``source_path`` is recorded so that
    a later run - a migration, a reader asking where a document came from - can
    find the folder again, which a bare relative ``subdir`` from wherever the
    import happened to be run cannot do.

    Refused, a dry run included, while ``corpus nest`` has anything to move
    (``refuse_until_nested``): checked before DIR is read, and before the
    storage handle creates the archive directory.
    """
    source_root = Path(source_dir).expanduser()
    if not source_root.is_dir():
        print(f"Nothing to import: {source_root} is not a directory.")
        return ImportPlan()
    refuse_until_nested(settings)
    source_root = source_root.resolve()
    tree = layout.files_tree(source_root.name)

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    plan = plan_import(source_root, max_files)

    if not plan.units and not plan.refused:
        print(f"Nothing to import: {source_root} holds no documents.")
        return plan

    print(f"Importing from '{source_root}' into '{storage.base_path}'.")
    for name, count in plan.refused:
        print(
            f"⚠️  Skipping '{name}': {count} files, above the {max_files}-file limit for one "
            f"unit. Re-run with --max-files to accept it as a single unit, or split it up."
        )

    if dry_run:
        for unit in plan.units:
            kind = "directory" if unit.source.is_dir() else "file"
            print(f"  would import {kind:<9} {unit.title}  ({len(unit.files)} file(s))")
        filed_under = shown_path(storage.base_path / tree, storage.archive_root)
        print(
            f"\nDry run: {len(plan.units)} unit(s) would be created under {filed_under}/. "
            f"Nothing was written."
        )
        return plan

    known = existing_identities(storage)
    imported = already = 0
    for sequence, unit in enumerate(plan.units, start=1):
        status, unit_dir = import_unit(
            storage, unit, sequence, known, tree=tree, register=register
        )
        if status == "already_present":
            already += 1
            print(f"  Already imported: {unit.title}")
        else:
            imported += 1
            plan.created.append(storage.relative_dir(unit_dir))
            print(f"  Imported {unit.title} -> {shown_path(unit_dir, storage.archive_root)}")

    print(
        f"\nFinished. Imported {imported}, skipped {already} already present, "
        f"{len(plan.refused)} refused."
    )
    print(
        "Next: 'convert' then 'summarize' (walks the archive), "
        "or pass --process on this import for only these new units."
    )
    return plan


def main(argv: list[str] | None = None) -> int:
    from email_to_disk.settings import build_overrides, resolve_or_exit

    parser = argparse.ArgumentParser(description="Import a directory of documents.")
    parser.add_argument("--from", dest="source", required=True)
    parser.add_argument(
        "--archive-dir",
        "--dir",
        dest="dir",
        help="The archive this pipeline owns: where units are written and analysed",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-files", type=int, default=MAX_FILES_PER_UNIT)
    parser.add_argument("--knowledge", action="store_true")
    args = parser.parse_args(argv)

    settings = resolve_or_exit(overrides=build_overrides(args))
    knowledge = bool(getattr(args, "knowledge", False))
    run_import(
        settings,
        args.source,
        dry_run=args.dry_run,
        max_files=args.max_files,
        register=REGISTER_KNOWLEDGE if knowledge else REGISTER_CORRESPONDENCE,
    )
    return 0
