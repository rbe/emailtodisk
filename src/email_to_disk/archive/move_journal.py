"""``.move-journal.json``: the moves a ``nest`` or ``reorganize`` run is making.

Both commands rename unit folders, then rewrite what is keyed by a unit's
archive-relative path: the keys of ``relations.json``, whose verdicts cost
local inference to redo, and the paths in ``reanalyze.json``. Nothing else at
the archive root names a unit by its path (``people.json`` and
``queries.json`` name none; the index and the timeline are rebuilt). The
rewrite runs in a ``finally``, which covers an exception and Ctrl-C but not a
machine that stops: a re-run plans only what has not moved, so the keys of the
units that did would name missing folders for good (DECISIONS #37).

So the run writes its plan here before the first rename, durably (temporary
file, fsync, rename, fsync of the directory), and removes the file only after
a clean finish, once the renames and the rewritten files are durable too. A
run that finds the file on start finishes the rewrite before anything else,
reading the disk rather than trusting the plan: a move whose old folder is gone
and whose new one exists is repointed, one whose old folder is still there and
whose new one is not is pointed back (a rename the power loss undid), and
anything else is left. Doing it twice changes nothing the first time did not.
A dry run never writes or finishes a journal; it says one is pending.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Protocol
import uuid

from email_to_disk.archive.display import shown_path

try:  # absent on Windows, where neither directory fsync nor F_FULLFSYNC exists
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

JOURNAL_FILENAME = ".move-journal.json"
JOURNAL_VERSION = 1


class _MoveLike(Protocol):
    old: str
    new: str


@dataclass(frozen=True)
class PlannedMove:
    old: str
    new: str
    #: The platform ``nest`` records in the unit once it has moved, or "".
    platform: str = ""


@dataclass
class Journal:
    path: Path
    command: str
    started_at: str
    moves: list[PlannedMove] = field(default_factory=list)


@dataclass
class Finished:
    """What finishing a journal found on disk and rewrote."""

    command: str
    started_at: str
    planned: int
    #: Moves whose new folder exists and whose old one is gone (archive-relative).
    done: list = field(default_factory=list)
    #: Moves whose old folder is still there and whose new one is not.
    undone: list = field(default_factory=list)
    relations_rewritten: int = 0
    reanalyze_rewritten: int = 0
    recorded: list[str] = field(default_factory=list)

    @property
    def repointed(self) -> bool:
        """A path some key may have named changed, so the index needs rebuilding."""
        return bool(self.done or self.undone)


class JournalUnreadable(ValueError):
    pass


def journal_path(archive_root: str | Path) -> Path:
    return Path(archive_root) / JOURNAL_FILENAME


# ── Writing and removing ───────────────────────────────────────────────────


def begin(
    archive_root: str | Path,
    command: str,
    moves: Sequence[_MoveLike],
    *,
    platforms: Mapping[str, str] | None = None,
) -> Journal | None:
    """Write the journal for ``moves`` before the first rename; None when there are none.

    A journal an earlier run left is finished first, so a plan never replaces
    one whose rewrite nobody did. ``platforms`` maps a move's old path to the
    platform ``nest`` records in that unit after it moves.
    """
    if not moves:
        return None
    root = Path(archive_root)
    finish_pending(root)
    platforms = platforms or {}
    journal = Journal(
        path=journal_path(root),
        command=command,
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        moves=[
            PlannedMove(move.old, move.new, platforms.get(move.old, ""))
            for move in moves
        ],
    )
    payload = {
        "journal_version": JOURNAL_VERSION,
        "command": journal.command,
        "started_at": journal.started_at,
        "moves": [
            {
                "old": item.old,
                "new": item.new,
                **({"platform": item.platform} if item.platform else {}),
            }
            for item in journal.moves
        ],
    }
    _write_durably(
        journal.path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    )
    return journal


def close(journal: Journal | None, moved: Iterable[_MoveLike]) -> None:
    """Make the renames and the rewritten files durable, then remove the journal.

    Called only after a clean finish: a run that stopped part-way leaves its
    journal for the next run to check against the disk.
    """
    if journal is None:
        return
    root = journal.path.parent
    moved = list(moved)
    recorded = {item.old for item in journal.moves if item.platform}
    _sync_moves(root, moved, recorded)
    journal.path.unlink(missing_ok=True)
    _fsync_dir(root)


# ── Reading and finishing ──────────────────────────────────────────────────


def read_journal(archive_root: str | Path) -> Journal | None:
    """The journal at ``archive_root``, None when there is none.

    Raises ``JournalUnreadable`` for a file that is not one this module wrote.
    """
    path = journal_path(archive_root)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:  # ValueError: not JSON, or not UTF-8
        raise JournalUnreadable(str(error)) from error
    if not isinstance(data, dict) or data.get("journal_version") != JOURNAL_VERSION:
        raise JournalUnreadable(f"not a version {JOURNAL_VERSION} move journal")
    raw = data.get("moves")
    if not isinstance(raw, list):
        raise JournalUnreadable("it lists no moves")
    moves: list[PlannedMove] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("old") or not item.get("new"):
            raise JournalUnreadable("a move without an old and a new path")
        moves.append(
            PlannedMove(
                str(item["old"]), str(item["new"]), str(item.get("platform") or "")
            )
        )
    return Journal(
        path=path,
        command=str(data.get("command") or "nest or reorganize"),
        started_at=str(data.get("started_at") or "an unknown time"),
        moves=moves,
    )


def finish_pending(archive_root: str | Path) -> Finished | None:
    """Finish what an interrupted run's journal names, say so, and remove it.

    Exits (status 1, nothing moved) when the file cannot be read: deleting it
    unread could leave keys naming folders that moved, which is what it is for.
    """
    from email_to_disk.archive.nest import record_platforms
    from email_to_disk.archive.reorganize import (
        Move,
        on_disk_spelling,
        rewrite_reanalyze_paths,
        rewrite_relation_keys,
    )

    root = Path(archive_root)
    try:
        journal = read_journal(root)
    except JournalUnreadable as unreadable:
        _refuse_unreadable(root, str(unreadable))
    if journal is None:
        return None

    done: list = []
    undone: list = []
    for item in journal.moves:
        old, new = root / item.old, root / item.new
        if new.is_dir() and not old.exists():
            done.append(Move(old=item.old, new=item.new))
        elif old.is_dir() and not new.exists():
            undone.append(Move(old=item.new, new=item.old))
    done = on_disk_spelling(root, done)

    finished = Finished(
        command=journal.command,
        started_at=journal.started_at,
        planned=len(journal.moves),
        done=done,
        undone=undone,
    )
    finished.relations_rewritten = rewrite_relation_keys(root, done + undone)
    finished.reanalyze_rewritten = rewrite_reanalyze_paths(root, done + undone)
    wanted = {item.old: item.platform for item in journal.moves if item.platform}
    finished.recorded = record_platforms(root, wanted, done)
    for move in done:
        _prune_emptied(root, root / move.old)
    close(journal, done)
    for line in finished_lines(finished, root):
        print(line)
    return finished


def finished_lines(finished: Finished, archive_root: Path) -> list[str]:
    shown = shown_path(journal_path(archive_root), archive_root)
    lines = [
        f"Finished the rewrite an interrupted {finished.command} left in {shown} "
        f"(started {finished.started_at}): {len(finished.done)} of its {finished.planned} "
        f"move(s) had completed."
    ]
    rewrote = (
        f"  relations.json keys rewritten {finished.relations_rewritten}, "
        f"reanalyze.json entries rewritten {finished.reanalyze_rewritten}"
    )
    if finished.recorded:
        rewrote += f", platform recorded in {len(finished.recorded)} unit(s)"
    lines.append(rewrote + ".")
    if finished.undone:
        lines.append(
            f"  {len(finished.undone)} move(s) had not completed; their units are still "
            "where they were, and this run plans them again."
        )
    return lines


def pending_lines(archive_root: str | Path) -> list[str]:
    """A dry run's account of a journal it leaves alone; [] when there is none."""
    root = Path(archive_root)
    shown = shown_path(journal_path(root), root)
    try:
        journal = read_journal(root)
    except JournalUnreadable as unreadable:
        return [
            f"{shown} is a move journal an interrupted nest or reorganize left, and it "
            f"cannot be read ({unreadable}). nest and reorganize refuse until it is "
            "inspected; see the message a run without --dry-run gives."
        ]
    if journal is None:
        return []
    return [
        f"A move journal from an interrupted {journal.command} is pending: {shown} "
        f"(started {journal.started_at}, {len(journal.moves)} move(s) planned).",
        "  This dry run leaves it. The next nest or reorganize finishes rewriting "
        "relations.json and reanalyze.json from it before it moves anything.",
    ]


def pending_refusal(archive_root: str | Path, command: str) -> list[str]:
    """Why ``command`` waits while a journal does; [] when there is none.

    What it reads may name folders that moved: an import files beside units
    whose keys are stale, and ``relate`` would ask the model again about pairs
    whose verdicts sit under the old paths. One ``stat``; ``nest`` or
    ``reorganize`` finishes the journal. The caller raises its own refusal, so
    the workshop's import answers 409 as for any other ``RelocationRefused``.
    """
    root = Path(archive_root)
    if not journal_path(root).exists():
        return []
    shown = shown_path(journal_path(root), root)
    return [
        f"ERROR: {command} refused: {shown} is a move journal an interrupted nest or "
        "reorganize left, so relations.json and reanalyze.json may still name folders "
        "that moved.",
        "  Run `corpus nest` (or `corpus reorganize`) once; it finishes the rewrite first.",
    ]


def _refuse_unreadable(root: Path, why: str) -> None:
    shown = shown_path(journal_path(root), root)
    print(
        f"ERROR: {shown} is a move journal an interrupted nest or reorganize left, "
        f"and it cannot be read ({why})."
    )
    print(
        "  relations.json and reanalyze.json may still name folders that moved. Compare "
        f"the unit paths they hold with the folders on disk, repoint any by hand, then "
        f"delete {shown}."
    )
    print("  Refusing: nothing was moved.")
    raise SystemExit(1)


def _prune_emptied(root: Path, old: Path) -> None:
    """Drop the folders a finished move emptied, up to the archive. Only empty ones."""
    directory = old.parent
    while directory != root and root in directory.parents:
        try:
            directory.rmdir()
        except OSError:
            return
        directory = directory.parent


# ── Durability ─────────────────────────────────────────────────────────────


def _write_durably(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            _fsync_fd(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    _fsync_dir(path.parent)


def _sync_moves(root: Path, moved: list[_MoveLike], recorded: set[str]) -> None:
    """fsync every directory a rename, ``mkdir`` or ``rmdir`` touched, and the rewritten files.

    Each rename lives in two directory entries and each made or pruned folder
    in its parent, so every ancestor of both ends up to the archive is synced
    (once). Without this a journal removed durably could outlive renames that
    were not, and the keys would name the new folders while the units sat in
    the old ones.
    """
    directories: set[Path] = {root}
    for move in moved:
        for end in (root / move.old, root / move.new):
            directory = end.parent
            while (
                directory != root
                and root in directory.parents
                and directory not in directories
            ):
                directories.add(directory)
                directory = directory.parent
    for directory in sorted(directories, key=lambda d: len(d.parts), reverse=True):
        _fsync_dir(directory)
    from email_to_disk.archive.storage import ArchiveStorage
    from email_to_disk.index.adjudicate import relations_path
    from email_to_disk.index.reanalyze import REANALYZE_FILENAME

    files = [relations_path(root), root / REANALYZE_FILENAME]
    files += [
        ArchiveStorage.unit_metadata_path(root / move.new)
        for move in moved
        if move.old in recorded
    ]
    for path in files:
        _fsync_file(path)


def _fsync_fd(fd: int) -> None:
    """``F_FULLFSYNC`` where it exists: on macOS ``fsync`` leaves data in the drive's cache."""
    full = getattr(fcntl, "F_FULLFSYNC", None) if fcntl is not None else None
    if full is not None:
        try:
            fcntl.fcntl(fd, full)
            return
        except OSError:
            pass
    os.fsync(fd)


def _fsync_file(path: Path) -> None:
    try:
        with open(path, "rb") as handle:
            _fsync_fd(handle.fileno())
    except OSError:
        pass


def _fsync_dir(directory: Path) -> None:
    """Make a directory's entries durable. A missing directory or a platform without it is skipped."""
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        _fsync_fd(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
