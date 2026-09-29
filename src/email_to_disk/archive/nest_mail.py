"""``corpus nest-mail`` — put IMAP mail under the stream directory ``tree_for`` requires.

Adding a second IMAP account or folder changes where ``tree_for`` says a stream
lives. ``import-imap`` refuses to guess that move (ACQ-1): the UID map would
stay behind, every message would be fetched again, and later stages would read
both copies. Chat and ``import-files`` units share dated folders with mail, so
the operator cannot do this by eye.

Two layouts this command repairs:

- Mail still at the archive root → ``<account>/<folder>/`` (or ``<folder>/``
  when the only extra stream is another folder of one account).
- Mail already under an account slug but not under a folder slug
  (``<account>/<period>/``) → ``<account>/<folder>/<period>/``. That is the
  shape a second account with several folders already uses, so the primary
  is not special-cased as "one folder, skip the folder level".

Chat and documents stay where they are. No IMAP, no model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from email_to_disk.archive.acquisition import ACQUISITION_FILENAME, acquisition_path
from email_to_disk.archive.reorganize import (
    Move,
    ReorganizePlan,
    _PERIOD_DIR,
    apply_moves,
    rewrite_relation_keys,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import UnitKind
from email_to_disk.settings import PipelineSettings, _tree_slug

_EXPORT_STATE_JSON = "export_state.json"
_SQLITE_SIDECARS = ("", "-wal", "-shm")
_PERIOD_DIR_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]*"


@dataclass
class NestRelocation:
    source: Path
    destination: Path
    dest_relative: str
    moves: list[Move] = field(default_factory=list)
    state_files: list[str] = field(default_factory=list)
    store_collision: bool = False


@dataclass
class NestPlan:
    relocations: list[NestRelocation] = field(default_factory=list)
    left_in_place: list[tuple[str, str]] = field(default_factory=list)
    #: Config does not nest, or every stream already lives at ``tree_for``.
    nothing_to_do: bool = False

    @property
    def already_at_root(self) -> bool:
        """Wave 52 name: nothing is shallower than ``tree_for``."""
        return self.nothing_to_do

    @property
    def moves(self) -> list[Move]:
        return [move for item in self.relocations for move in item.moves]

    @property
    def state_files(self) -> list[str]:
        return [name for item in self.relocations for name in item.state_files]

    @property
    def destination(self) -> Path | None:
        return self.relocations[0].destination if self.relocations else None


@dataclass
class NestStats:
    plan: NestPlan
    moved: list[Move] = field(default_factory=list)
    collisions: list[Move] = field(default_factory=list)
    state_moved: list[str] = field(default_factory=list)
    relations_rewritten: int = 0
    indexed: bool = False
    rendered: bool = False


def primary_stream_root(settings: PipelineSettings) -> Path:
    """Where the primary IMAP stream must live under the current configuration."""
    primary = settings.imap
    folders = primary.folders
    if not folders:
        return Path(settings.output_dir)
    return settings.tree_for(primary, folders[0])


def mail_lives_at(root: Path) -> bool:
    """Whether this directory is a stream root holding mail (not merely chat)."""
    if (root / _EXPORT_STATE_JSON).exists():
        return True
    if acquisition_path(root).exists():
        return True
    if not root.is_dir():
        return False
    for period_dir in sorted(root.glob(_PERIOD_DIR_GLOB)):
        if not period_dir.is_dir():
            continue
        for unit_dir in sorted(period_dir.iterdir()):
            if not unit_dir.is_dir() or unit_dir.name.startswith("."):
                continue
            if classify_unit(unit_dir) == "mail":
                return True
    return False


def pending_relocations(settings: PipelineSettings) -> list[tuple[Path, Path]]:
    """``(source, dest)`` pairs where mail still lives shallower than ``tree_for``.

    Only the account's first configured folder inherits mail from a shallower
    tree: that is the folder the archive was exported from before a second
    stream existed. Extra folders of the same account already have their own
    trees and are not filled from the parent.
    """
    archive = Path(settings.output_dir).resolve()
    pending: list[tuple[Path, Path]] = []
    seen: set[tuple[Path, Path]] = set()

    def add(source: Path, dest: Path) -> None:
        source = source.resolve()
        dest = dest.resolve()
        if source == dest:
            return
        key = (source, dest)
        if key in seen:
            return
        seen.add(key)
        pending.append(key)

    dest = primary_stream_root(settings).resolve()
    if dest != archive and mail_lives_at(archive):
        add(archive, dest)

    if settings.accounts:
        for account in settings.mail_accounts:
            folders = account.folders
            if not folders:
                continue
            dest = settings.tree_for(account, folders[0]).resolve()
            account_root = (archive / _tree_slug(account.name)).resolve()
            if dest == account_root:
                continue
            if dest.parent == account_root and mail_lives_at(account_root):
                add(account_root, dest)

    return pending


def classify_unit(unit_dir: Path) -> str:
    """``\"mail\"`` or a reason to leave the folder where it is.

    A recorded ``kind`` of chat or document wins even if ``email.eml`` is
    present: that file is how we recognise mail, not how we override what
    acquisition already wrote. Absent kind plus a UID (or an ``email.eml``)
    is pre-kind mail. Anything else is left and reported, never guessed.
    """
    metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
    recorded = str(metadata.get("kind") or "").strip()
    if recorded == UnitKind.CHAT.value:
        return "chat"
    if recorded == UnitKind.DOCUMENT.value:
        return "document"
    if (unit_dir / "email.eml").is_file():
        return "mail"
    if recorded == UnitKind.MAIL.value:
        return "mail"
    if recorded == "" and "uid" in metadata:
        return "mail"
    return "not mail"


def _state_filenames() -> list[str]:
    acquisition = Path(ACQUISITION_FILENAME)
    return [acquisition.name + suffix for suffix in _SQLITE_SIDECARS] + [_EXPORT_STATE_JSON]


def _dest_relative(dest: Path, archive: Path) -> str:
    try:
        return str(dest.resolve().relative_to(archive.resolve()))
    except ValueError:
        return dest.name


def _prefix_parts(source: Path, archive: Path) -> tuple[str, ...]:
    if source.resolve() == archive.resolve():
        return ()
    return Path(source.resolve().relative_to(archive.resolve())).parts


def plan_nest(settings: PipelineSettings) -> NestPlan:
    """What ``nest-mail`` would do, without doing any of it."""
    archive = Path(settings.output_dir)
    pending = pending_relocations(settings)
    if not pending:
        return NestPlan(nothing_to_do=True)

    storage = ArchiveStorage(archive, zone=settings.time_zone)
    plan = NestPlan()
    for source, dest in pending:
        relocation = NestRelocation(
            source=source,
            destination=dest,
            dest_relative=_dest_relative(dest, archive),
        )
        if acquisition_path(source).is_file() and acquisition_path(dest).is_file():
            relocation.store_collision = True
            plan.relocations.append(relocation)
            continue

        prefix = _prefix_parts(source, archive)
        for unit_dir in storage.list_unit_dirs():
            relative = storage.relative_dir(unit_dir)
            parts = Path(relative).parts
            if parts[: len(prefix)] != prefix:
                continue
            rest = parts[len(prefix) :]
            if len(rest) < 2 or not _PERIOD_DIR.fullmatch(rest[0]):
                continue
            kind = classify_unit(unit_dir)
            if kind != "mail":
                if prefix == ():
                    plan.left_in_place.append((relative, kind))
                continue
            relocation.moves.append(
                Move(old=relative, new=str(Path(relocation.dest_relative, *rest)))
            )

        for name in _state_filenames():
            if (source / name).exists() and not (dest / name).exists():
                relocation.state_files.append(name)
        plan.relocations.append(relocation)
    return plan


def nest_mail_archive(settings: PipelineSettings, *, dry_run: bool = False) -> NestStats:
    """Move mail from a shallower stream root into ``tree_for``; leave the rest.

    ``dry_run`` writes nothing. A store collision refuses before any unit
    moves: two ``.acquisition.sqlite3`` files are two UID maps, which is the
    fork this command exists to prevent.
    """
    plan = plan_nest(settings)
    stats = NestStats(plan=plan)

    if plan.nothing_to_do:
        return stats
    colliding = next((item for item in plan.relocations if item.store_collision), None)
    if colliding is not None:
        print(
            "ERROR: both the source and the destination already hold "
            f"{ACQUISITION_FILENAME}.\n"
            f"  Source: {colliding.source / ACQUISITION_FILENAME}\n"
            f"  Destination: {colliding.destination / ACQUISITION_FILENAME}\n"
            "  Moving either would leave two UID maps for one stream. Inspect "
            "both stores; do not merge them."
        )
        raise SystemExit(1)
    if dry_run:
        return stats

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    storage.close_acquisition_store()

    all_moves: list[Move] = []
    for relocation in plan.relocations:
        all_moves.extend(relocation.moves)
    if all_moves:
        apply_plan = ReorganizePlan(moves=list(all_moves), left_in_place=list(plan.left_in_place))
        stats.moved, stats.collisions = apply_moves(storage, apply_plan)
        stats.relations_rewritten = rewrite_relation_keys(storage.base_path, stats.moved)

    for relocation in plan.relocations:
        if not relocation.state_files:
            continue
        ArchiveStorage(relocation.source, zone=settings.time_zone).close_acquisition_store()
        relocation.destination.mkdir(parents=True, exist_ok=True)
        for name in relocation.state_files:
            source = relocation.source / name
            destination = relocation.destination / name
            if not source.exists() or destination.exists():
                continue
            try:
                source.rename(destination)
            except OSError as e:
                print(f"⚠️  Could not move {name}: {e}")
                continue
            stats.state_moved.append(name)

    if stats.moved:
        from email_to_disk.analysis.pipeline import render_mailbox
        from email_to_disk.index.build import build_index
        from email_to_disk.index.schema import index_path

        build_index(
            storage,
            translation_languages=(settings.translation.target_language,),
            destination=index_path(storage.base_path),
        )
        stats.indexed = True
        render_mailbox(settings)
        stats.rendered = True

    return stats


def format_stats(stats: NestStats, *, dry_run: bool) -> str:
    plan = stats.plan
    lines: list[str] = []
    if plan.nothing_to_do:
        lines.append(
            "Nothing to nest. Every IMAP stream already lives where the "
            "current configuration puts it, or this is still a single-stream archive."
        )
        return "\n".join(lines)

    move_count = sum(len(item.moves) for item in plan.relocations)
    if dry_run:
        lines.append(f"Would move {move_count} mail unit(s):")
        shown = 0
        for item in plan.relocations:
            lines.append(f"  {item.source} -> {item.destination}/")
            for move in item.moves:
                if shown >= 20:
                    break
                lines.append(f"    {move.old} -> {move.new}")
                shown += 1
            for name in item.state_files:
                lines.append(f"    {name} -> {item.dest_relative}/{name}")
        leftover = move_count - shown
        if leftover > 0:
            lines.append(f"  ... and {leftover} more unit(s)")
    else:
        lines.append(f"Moved {len(stats.moved)} mail unit(s) into account/folder directories.")
        if stats.state_moved:
            lines.append("  acquisition state moved:")
            for name in stats.state_moved:
                lines.append(f"    {name}")

    left = _count_left(plan.left_in_place)
    if left:
        parts = [f"{reason} {count}" for reason, count in left]
        lines.append(f"  left at archive root: {', '.join(parts)}")
    if stats.collisions:
        lines.append(f"  collisions {len(stats.collisions)}  (source left in place)")
    if stats.relations_rewritten:
        lines.append(f"  relations.json keys rewritten {stats.relations_rewritten}")
    if stats.indexed:
        lines.append("  query index rebuilt")
    if stats.rendered:
        lines.append("  timeline re-rendered")
    if not dry_run and (stats.moved or stats.state_moved):
        lines.append("Next: 'corpus import-imap' to fetch the added account or folder.")
    return "\n".join(lines)


def _count_left(left: list[tuple[str, str]]) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for _path, reason in left:
        counts[reason] = counts.get(reason, 0) + 1
    return sorted(counts.items())
