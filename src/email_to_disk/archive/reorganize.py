"""``corpus reorganize`` - migrate an archive's layout, then rederive.

Three things in one command, because doing any of them alone leaves the archive
inconsistent:

1. Re-shard unit folders from ``YYYY-MM`` to ``YYYY-MM-DD``
   (``ArchiveStorage.create_unit_dir`` writes day folders since feature 14b).
2. Rebuild each stream's ``.acquisition.sqlite3`` from the units on disk. This
   is the command that makes "the database is derived, not authoritative" a
   property rather than a claim: it is the only code path that reconstructs the
   whole store from the tree, so if it stops working, the claim has stopped
   being true.
3. Fix up what a move would otherwise have quietly invalidated - the keys in
   ``relations.json``, the unit paths in ``reanalyze.json``, the paths in the
   query index, and the links in the rendered timeline.

No model calls and no IMAP connection. Everything rebuilt here is rebuilt by
reading the archive.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace as dataclass_replace
from functools import lru_cache
import os
from pathlib import Path, PurePath
import re
from typing import TYPE_CHECKING
import unicodedata

from email_to_disk.archive import move_journal
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.settings import PipelineSettings

if TYPE_CHECKING:  # the real import is circular: nest_mail builds on this module
    from email_to_disk.archive.nest_mail import NestPending

#: ``YYYY-MM`` (the old layout) or ``YYYY-MM-DD`` (the new one).
_PERIOD_DIR = re.compile(r"\d{4}-\d{2}(?:-\d{2})?")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class Move:
    """One unit folder's archive-relative path, before and after."""

    old: str
    new: str


@dataclass
class ReorganizePlan:
    moves: list[Move] = field(default_factory=list)
    #: Units already filed under the day folder they belong in.
    already_sharded: int = 0
    #: ``(relative path, why)`` for a unit this command will not touch.
    left_in_place: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class ReorganizeStats:
    #: What a line naming a store is relative to.
    archive_root: Path
    plan: ReorganizePlan = field(default_factory=ReorganizePlan)
    moved: list[Move] = field(default_factory=list)
    #: Destinations that already existed. Nothing is overwritten and nothing is
    #: deleted, so the source stays exactly where it is and is reported.
    collisions: list[Move] = field(default_factory=list)
    relations_rewritten: int = 0
    reanalyze_rewritten: int = 0
    stores: list[Path] = field(default_factory=list)
    indexed: bool = False
    rendered: bool = False
    #: A dry run on an archive ``nest`` has not migrated yet.
    nest_first: bool = False
    #: What finishing an interrupted run's move journal rewrote, if one was found.
    journal: move_journal.Finished | None = None


# ── Planning ───────────────────────────────────────────────────────────────


def day_folder_for(
    unit_dir: Path, archive_root: str | Path | None = None
) -> str | None:
    """Which ``YYYY-MM-DD`` this unit belongs under, or None if nothing says.

    The folder name is asked first and the metadata second, which is the
    opposite of how the rest of the pipeline reads a unit - deliberately. The
    name is what the destination has to agree with (a unit called
    ``2024-03-11_1400_...`` under ``2024-03-12/`` would read as a lie whatever
    its metadata says), and every unit this pipeline writes takes its name from
    the same date the metadata records.
    """
    head = unit_dir.name[:10]
    if _DAY.fullmatch(head):
        return head
    metadata = (
        ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root) or {}
    )
    recorded = str(metadata.get("date") or "")[:10]
    return recorded if _DAY.fullmatch(recorded) else None


def plan_moves(storage: ArchiveStorage) -> ReorganizePlan:
    """What a reorganisation would do, without doing any of it.

    Only the period component immediately above a unit changes. An account slug
    or folder slug above that (``PipelineSettings.tree_for``) is part of which
    *stream* the unit belongs to, and moving a unit out of its stream would
    orphan it from the acquisition store that records it.
    """
    plan = ReorganizePlan()
    for unit_dir in sorted(storage.list_unit_dirs()):
        relative = storage.relative_dir(unit_dir)
        parts = Path(relative).parts
        day = day_folder_for(unit_dir, storage.archive_root)
        if day is None:
            plan.left_in_place.append((relative, "no readable date"))
            continue
        if len(parts) < 2 or not _PERIOD_DIR.fullmatch(parts[-2]):
            plan.left_in_place.append((relative, "not filed under a dated folder"))
            continue
        if parts[-2] == day:
            plan.already_sharded += 1
            continue
        plan.moves.append(
            Move(old=relative, new=str(Path(*parts[:-2], day, parts[-1])))
        )
    return plan


# ── Moving ─────────────────────────────────────────────────────────────────


def apply_moves(
    storage: ArchiveStorage,
    plan: ReorganizePlan,
    *,
    moved: list[Move] | None = None,
    collisions: list[Move] | None = None,
) -> tuple[list[Move], list[Move]]:
    """Carry out the plan. Returns ``(moved, collisions)``.

    ``Path.rename`` within one archive, so the move is a metadata operation on
    the same filesystem and everything inside the unit - ``email.eml``,
    ``analysis.json``, the human-authored ``annotations.json`` - travels with it
    untouched. An existing destination is never overwritten and never removed;
    the source stays where it is and the collision is reported.

    ``moved`` and ``collisions`` may be the caller's own lists, filled as each
    move happens, so a run stopped part-way (Ctrl-C, an exception) still knows
    which units left their old path and can rewrite what keys on it. Each
    recorded ``Move.new`` is the spelling the directory entries hold, which on
    a case-insensitive or normalising file system can differ from the plan's.
    """
    moved = [] if moved is None else moved
    collisions = [] if collisions is None else collisions
    spelling = _OnDiskSpelling(storage.base_path)
    for move in plan.moves:
        source = storage.base_path / move.old
        destination = storage.base_path / move.new
        if not source.is_dir():
            continue
        if destination.exists():
            print(
                f"⚠️  {shown_path(destination, storage.archive_root)} already exists; "
                f"leaving {shown_path(source, storage.archive_root)} where it is."
            )
            collisions.append(move)
            continue
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            source.rename(destination)
        except OSError as e:
            print(f"⚠️  Could not move {shown_path(source, storage.archive_root)}: {e}")
            collisions.append(move)
            spelling.unsettled()
            continue
        # Recorded before the spelling is looked up, so an interruption in
        # between still leaves the move on record, under the planned name.
        moved.append(move)
        old = _parts(move.old)
        spelling.removed(old)
        moved[-1] = spelling.of(move)
        if _remove_if_empty(source.parent):
            spelling.removed(old[:-1])
    return moved, collisions


def _remove_if_empty(directory: Path) -> bool:
    """Drop a period folder the last unit just left. Only ever an empty directory."""
    try:
        directory.rmdir()
    except OSError:
        return False
    return True


def _parts(relative: str) -> tuple[str, ...]:
    """``PurePath(relative).parts`` for a plain relative path, without its cost per move."""
    if os.altsep:
        relative = relative.replace(os.altsep, os.sep)
    return tuple(part for part in relative.split(os.sep) if part and part != ".")


def _folded(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _spelt_alike_everywhere(name: str) -> bool:
    """No normalising file system stores ``name`` in another form than it was given."""
    return (
        unicodedata.normalize("NFC", name) == name == unicodedata.normalize("NFD", name)
    )


#: HFS+ decomposes every name except characters in these ranges, which it
#: stores as given. A name holding one that decomposes (``≠``) would be kept
#: exactly and wrongly decide that its whole form is.
_KEPT_BY_HFS = ((0x2000, 0x2FFF), (0xF900, 0xFAFF), (0x2F800, 0x2FAFF))


@lru_cache(maxsize=None)
def _kept_by_hfs(char: str) -> bool:
    """A character that decomposes, but that HFS+ may store as given.

    Those in ``_KEPT_BY_HFS``, and those whose decomposition is newer than
    the Unicode 3.2 tables HFS+ froze (Balinese ``ᬆ``).
    """
    if unicodedata.normalize("NFD", char) == char:
        return False
    if any(low <= ord(char) <= high for low, high in _KEPT_BY_HFS):
        return True
    return unicodedata.ucd_3_2_0.normalize("NFD", char) == char


def _form(name: str) -> str:
    """``"NFC"`` or ``"NFD"`` for a name in exactly that form, else ``""``.

    ``""`` too for a name that holds a decomposable character HFS+ keeps as
    given: it says nothing about how the file system treats the rest.
    """
    if name.isascii():
        return "NFC"
    if any(_kept_by_hfs(char) for char in name if not char.isascii()):
        return ""
    if unicodedata.normalize("NFC", name) == name:
        return "NFC"
    return "NFD" if unicodedata.normalize("NFD", name) == name else ""


@dataclass
class _Listing:
    """One directory's entries, exactly and by NFC casefold."""

    names: set[str] = field(default_factory=set)
    folded: dict[str, set[str]] = field(default_factory=dict)

    def add(self, name: str) -> None:
        self.names.add(name)
        self.folded.setdefault(_folded(name), set()).add(name)

    def discard(self, name: str) -> None:
        if name not in self.names:
            return
        self.names.discard(name)
        key = _folded(name)
        self.folded[key].discard(name)
        if not self.folded[key]:
            del self.folded[key]

    def match(self, part: str) -> str:
        if part in self.names:
            return part
        spellings = self.folded.get(_folded(part))
        return min(spellings) if spellings else part


class _OnDiskSpelling:
    """The spelling a moved unit's path has on disk, read from directory entries.

    On a case-insensitive file system ``mkdir(exist_ok=True)`` into
    ``chat/anna/`` lands in an existing ``chat/Anna/``, and a normalising one
    stores its own form of the name. ``relations.json`` and ``reanalyze.json``
    are matched by exact string against paths the index reads from disk, so
    they must hold that spelling, not the plan's. An exact name is always
    preferred over one that merely folds to it.

    Each directory is listed once per run and then kept in step with the
    run's own renames, removals and creations, because re-listing the archive
    root or a large tree on every move is quadratic in the number of periods.
    That assumes nothing else writes to the archive during the run, which
    ``apply_moves`` assumes already. Directories are keyed by their
    archive-relative components, not by ``Path``, whose hashing would
    otherwise cost more than the moves themselves.

    A new name that reads otherwise in NFC and NFD (any umlaut) is listed
    afresh, because a normalising file system may have stored another form.
    The first such name in NFC decides for every later one in NFC, and the
    first in NFD for NFD: if the listing holds it exactly, this file system
    stores that form as given, and later ones are taken as made, as an ASCII
    name is. Per form, because a file system that stores NFD keeps a name
    given in NFD and still decomposes one given in NFC. Otherwise, and for a
    name in neither form, every one is listed, which is quadratic in a dense
    day folder but correct.
    """

    def __init__(self, base: Path) -> None:
        self.base = os.fspath(base)
        self._listed: dict[tuple[str, ...], _Listing] = {}
        #: Per normal form, whether a new name in it is stored as given.
        self._keeps: dict[str, bool] = {}

    def removed(self, parts: tuple[str, ...]) -> None:
        """The directory at ``parts`` was renamed away or removed; spell a later one afresh."""
        self._listed.pop(parts, None)
        parent = self._listed.get(parts[:-1])
        if parent is not None and parts:
            parent.discard(parts[-1])

    def unsettled(self) -> None:
        """A failed move may have made directories; list everything afresh.

        Not only along the planned chain: listings are keyed by the on-disk
        spelling, which a plan spelling ``Web/`` for ``web/`` would miss.
        """
        self._listed.clear()

    def of(self, move: Move) -> Move:
        planned = _parts(move.new)
        parts: list[str] = []
        for depth, part in enumerate(planned, start=1):
            parts.append(
                self._entry(tuple(parts), part, made_empty=depth < len(planned))
            )
        if tuple(parts) == planned:
            return move
        return Move(old=move.old, new=str(PurePath(*parts)))

    def _entry(self, directory: tuple[str, ...], part: str, *, made_empty: bool) -> str:
        """``part``'s spelling inside ``directory``.

        ``made_empty`` says that if this move made ``part``, ``mkdir`` made it
        and it held nothing until this move's own next component, which the
        caller asks about next. The unit's own folder arrives full, by rename.
        """
        listing = self._listed.get(directory)
        made = False
        if listing is not None:
            if part in listing.names:
                return part
            # Absent when listed and nothing folds to it, so this run made it.
            made = _folded(part) not in listing.folded
            if made and (
                _spelt_alike_everywhere(part) or self._keeps.get(_form(part), False)
            ):
                listing.add(part)
                if made_empty:
                    self._listed[(*directory, part)] = _Listing()
                return part
        try:
            names = os.listdir(os.path.join(self.base, *directory))
        except OSError:
            return part
        listing = _Listing()
        for name in names:
            listing.add(name)
        self._listed[directory] = listing
        form = _form(part)
        if (
            made
            and form
            and form not in self._keeps
            and _folded(part) in listing.folded
        ):
            self._keeps[form] = part in listing.names
        return listing.match(part)


def on_disk_spelling(base: Path, moves: list[Move]) -> list[Move]:
    """Each move's ``new`` as the directory entries spell it; every ``new`` must exist."""
    spelling = _OnDiskSpelling(base)
    return [spelling.of(move) for move in moves]


# ── relations.json ─────────────────────────────────────────────────────────


def rewrite_relation_keys(archive_root: Path, moves: list[Move]) -> int:
    """Point stored verdicts at the units' new paths. Returns how many moved.

    A verdict is keyed ``<unit path>#<ordinal>``
    (``index.adjudicate.event_key``), so re-sharding the folders without this
    would silently orphan every decision the model was asked to make - and a
    decided pair is never re-asked, so nothing would ever say so.

    Nothing is invented: only the unit-path half of a key is substituted, and
    each verdict's kind and quote descriptors are carried across unchanged so
    the staleness check they exist for still applies. An absent or unreadable
    file is left exactly as it is, which is ``read_verdicts``' own rule.
    """
    from email_to_disk.index.adjudicate import (
        Verdict,
        relations_path,
        read_verdicts,
        write_verdicts,
    )

    if not moves or not relations_path(archive_root).exists():
        return 0
    verdicts = read_verdicts(archive_root)
    if not verdicts:
        return 0

    renames = {move.old: move.new for move in moves}
    rewritten: dict[tuple[str, str], Verdict] = {}
    changed = 0
    for verdict in verdicts.values():
        from_key = _rekey(verdict.from_key, renames)
        to_key = _rekey(verdict.to_key, renames)
        if (from_key, to_key) != (verdict.from_key, verdict.to_key):
            changed += 1
        rewritten[(from_key, to_key)] = dataclass_replace(
            verdict, from_key=from_key, to_key=to_key
        )

    if changed:
        write_verdicts(archive_root, rewritten)
    return changed


def _rekey(key: str, renames: dict[str, str]) -> str:
    unit_path, separator, ordinal = key.rpartition("#")
    if not separator:
        return key
    moved = renames.get(unit_path)
    return f"{moved}#{ordinal}" if moved else key


# ── reanalyze.json ─────────────────────────────────────────────────────────


def rewrite_reanalyze_paths(archive_root: Path, moves: list[Move]) -> int:
    """Point the operator's redo list at the units' new paths. Returns how many moved.

    ``reanalyze.json`` names units by archive-relative path, as ``relations.json``
    keys do, so every command that moves a unit (``reorganize``, ``nest``)
    calls this beside ``rewrite_relation_keys``.
    """
    if not moves:
        return 0
    from email_to_disk.index.reanalyze import rewrite_unit_paths

    return rewrite_unit_paths(archive_root, {move.old: move.new for move in moves})


# ── Rebuilding the derived state ───────────────────────────────────────────


def stream_roots(settings: PipelineSettings) -> list[Path]:
    """Every tree that holds its own acquisition store.

    One store per stream, because that is how the export writes them: each
    account/folder pair gets its own tree from ``PipelineSettings.tree_for``,
    and its UID map is relative to that tree. One store at ``output_dir`` would
    record a second account's UID 4711 over the first's.

    ``output_dir`` itself only when no stream is configured at all, which is an
    archive this command cannot tell the streams of. A configured stream never
    lives there, so a configured archive whose trees do not exist yet has no
    store to rebuild, rather than one at the root that ``import-imap`` would
    then read as mail waiting for ``nest``.
    """
    roots = {
        settings.tree_for(account, folder)
        for account in settings.mail_accounts
        for folder in account.folders
    }
    if not roots:
        return [Path(settings.output_dir)]
    return sorted(root for root in roots if root.is_dir())


def rebuild_acquisition_stores(settings: PipelineSettings) -> list[Path]:
    """Rederive each stream's store from the units in that stream's tree."""
    written: list[Path] = []
    for root in stream_roots(settings):
        storage = ArchiveStorage(
            root, zone=settings.time_zone, archive_root=settings.output_dir
        )
        store = storage.acquisition_store()
        try:
            state = store.rebuild_from_tree(storage)
        finally:
            store.close()
        print(
            f"  {shown_path(storage.acquisition_file, settings.output_dir)}: "
            f"{len(state.messages)} message(s), "
            f"{len(state.identities)} identity/identities, "
            f"highest UID {state.highest_uid_seen}"
        )
        written.append(storage.acquisition_file)
    return written


# ── The command ────────────────────────────────────────────────────────────


def reorganize_archive(
    settings: PipelineSettings,
    *,
    dry_run: bool = False,
    keep_layout: bool = False,
) -> ReorganizeStats:
    """Re-shard, rebuild, and repair whatever the re-sharding would have broken.

    ``dry_run`` writes nothing at all - no moves, no store, no index, no render.
    ``keep_layout`` moves nothing and rebuilds only the acquisition stores,
    which is the "my database is gone" path: no path changed, so nothing that
    keys on a path needs touching - unless finishing a journal repointed some,
    and then the index and the timeline are rebuilt too.

    Both refuse while ``nest`` has anything to move, or mail to name. The
    stores are rebuilt inside ``tree_for``, so on an archive that has not been
    nested they would be rebuilt where the mail is not, and the stream would
    start again from UID 1 beside its own copy. A chat, file or web unit still
    at the archive root is ``nest``'s to file first, so each unit is
    re-sharded once, in the tree it stays in. A dry run still prints its plan
    and says so.

    A move journal an interrupted ``nest`` or ``reorganize`` left
    (``move_journal``) is finished first, before the refusal too, since it
    only repoints keys; a dry run says it is pending and leaves it.
    """
    from email_to_disk.archive.nest_mail import pending_work

    finished = None
    if dry_run:
        for line in move_journal.pending_lines(settings.output_dir):
            print(line)
    else:
        finished = move_journal.finish_pending(settings.output_dir)

    pending = pending_work(settings)
    if pending and not dry_run:
        _refuse_until_nested(pending)

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    stats = ReorganizeStats(
        archive_root=storage.archive_root,
        plan=plan_moves(storage),
        nest_first=bool(pending),
        journal=finished,
    )

    if dry_run:
        return stats

    if not keep_layout:
        # A re-run counts a unit already in its day folder as sharded and never
        # moves it again, so the keys of the moves this run did complete are
        # rewritten even when it stops part-way. Power loss skips the finally;
        # the journal is what the next run finishes the rewrite from.
        journal = move_journal.begin(storage.base_path, "reorganize", stats.plan.moves)
        try:
            apply_moves(
                storage, stats.plan, moved=stats.moved, collisions=stats.collisions
            )
        finally:
            stats.relations_rewritten = rewrite_relation_keys(
                storage.base_path, stats.moved
            )
            stats.reanalyze_rewritten = rewrite_reanalyze_paths(
                storage.base_path, stats.moved
            )
        move_journal.close(journal, stats.moved)

    stats.stores = rebuild_acquisition_stores(settings)

    if not keep_layout or (finished is not None and finished.repointed):
        # Both are derived from paths this command may just have changed, and
        # both are seconds: an index that still names the old folders answers
        # every query with a file that is not there any more.
        from email_to_disk.analysis.pipeline import render_mailbox
        from email_to_disk.index.build import build_index_for

        build_index_for(settings, storage)
        stats.indexed = True
        render_mailbox(settings)
        stats.rendered = True

    return stats


def _refuse_until_nested(pending: NestPending) -> None:
    from email_to_disk.archive.nest_mail import describe_pending
    from email_to_disk.archive.nest_sources import describe_moves

    lines: list[str] = []
    if pending.mail:
        lines.append(
            "ERROR: mail still lives outside the <account>/<folder>/ directory its stream requires."
        )
        lines.extend(describe_pending(pending.mail))
        lines.append(
            "  reorganize rebuilds each stream's acquisition store inside that "
            "directory, so it would rebuild them where the mail is not."
        )
    if pending.sources.moves:
        if not pending.mail:
            lines.append(
                "ERROR: this archive has not been nested into one tree per source yet."
            )
        lines.extend(describe_moves(pending.sources))
        lines.append(
            "  nest files them first, so that reorganize re-shards each unit once, "
            "in the tree it stays in."
        )
    lines.append(
        "  Refusing. Run 'corpus nest --dry-run', then 'corpus nest', then reorganize."
    )
    print("\n".join(lines))
    raise SystemExit(1)


def format_stats(stats: ReorganizeStats, *, dry_run: bool, keep_layout: bool) -> str:
    plan = stats.plan
    lines: list[str] = []
    if dry_run:
        lines.append(f"Would move {len(plan.moves)} unit folder(s):")
        for move in plan.moves[:20]:
            lines.append(f"  {move.old} -> {move.new}")
        if len(plan.moves) > 20:
            lines.append(f"  ... and {len(plan.moves) - 20} more")
    elif keep_layout:
        lines.append("Layout kept (--keep-layout); nothing was moved.")
    else:
        lines.append(f"Moved {len(stats.moved)} unit folder(s) into day folders.")

    lines.append(f"  already day-sharded {plan.already_sharded:>6}")
    if stats.collisions:
        lines.append(
            f"  collisions          {len(stats.collisions):>6}  (source left in place)"
        )
    if plan.left_in_place:
        lines.append(f"  left in place       {len(plan.left_in_place):>6}")
        for relative, reason in plan.left_in_place[:5]:
            lines.append(f"    {relative}: {reason}")
    if stats.relations_rewritten:
        lines.append(f"  relations.json keys rewritten {stats.relations_rewritten}")
    if stats.reanalyze_rewritten:
        lines.append(f"  reanalyze.json entries rewritten {stats.reanalyze_rewritten}")
    for path in stats.stores:
        lines.append(
            f"  acquisition state rebuilt at {shown_path(path, stats.archive_root)}"
        )
    if not dry_run and not stats.stores:
        lines.append(
            "  no acquisition state rebuilt: no configured stream has a directory yet"
        )
    if stats.indexed:
        lines.append("  query index rebuilt")
    if stats.rendered:
        lines.append("  timeline re-rendered")
    if stats.nest_first:
        lines.append(
            "nest must run first: mail still lives outside the <account>/<folder>/ "
            "directory its stream requires, or chat, files and web units still sit "
            "at the archive root, and reorganize refuses until they do not. "
            "Run 'corpus nest --dry-run'."
        )
    return "\n".join(lines)
