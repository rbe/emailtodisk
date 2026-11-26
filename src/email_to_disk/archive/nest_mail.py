"""The mail plan of ``corpus nest``, and the guard every import runs before writing.

Every IMAP stream lives at ``<output_dir>/<account>/<folder>/`` from its first
export (``PipelineSettings.tree_for``). An archive written before that rule
holds mail somewhere else, and ``import-imap`` refuses to guess the move
(ACQ-1): the UID map would stay behind, every message would be fetched again,
and later stages would read both copies. Chat and ``import-files`` units share
dated folders with mail, so the operator cannot do this by eye. ``corpus nest``
(``nest-mail`` before it took the other import kinds too) is the one-time
migration; this module is its mail half, and ``nest_sources`` the rest.

Four layouts it repairs, each into ``<account>/<folder>/``:

- Mail at the archive root: one account exporting one folder, which used to
  write straight into ``output_dir``. It becomes the primary's first folder.
- Mail under an account slug but not a folder slug (``<account>/<period>/``,
  wave 52). It becomes that account's first folder.
- Mail under a folder slug but not an account slug (``<folder>/``): one account
  exporting several folders used to leave the account out. Each configured
  folder of the primary takes its own tree.
- A stream whose account was renamed. ``label`` names the account directory,
  so adding, changing or removing one leaves the tree under a directory no
  configured account maps to. It moves when its store records the server and
  folder of exactly one configured stream that has no store, and that stream
  has no other candidate. Anything else fits more than one way and is named,
  not moved.

A tree whose own store records another server or folder than the stream a
rule sends it to is named, not moved, too: the export would not take that
store as the stream's own. Chat and documents are left to ``nest_sources``.
No IMAP, no model.

``refuse_until_nested`` is the guard: an import refuses while either plan has
a move pending, so one migration runs before any source is filed twice.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile

from email_to_disk.archive import move_journal
from email_to_disk.archive.acquisition import ACQUISITION_FILENAME, acquisition_path
from email_to_disk.archive.layout import CHAT
from email_to_disk.archive.nest_sources import (
    SourcePlan,
    classify_unit,
    describe_moves,
    plan_sources,
    shown_place,
)
from email_to_disk.archive.reorganize import (
    Move,
    ReorganizePlan,
    _PERIOD_DIR,
    _remove_if_empty,
    apply_moves,
    rewrite_reanalyze_paths,
    rewrite_relation_keys,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.settings import ImapSettings, PipelineSettings, _tree_slug

_EXPORT_STATE_JSON = "export_state.json"
_SQLITE_SIDECARS = ("", "-wal", "-shm")
_PERIOD_DIR_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]*"

_WHY_ROOT = (
    "Mail at the archive root, exported before every stream had its own "
    "<account>/<folder>/ directory."
)
_WHY_ACCOUNT_ONLY = (
    "Mail under the account's directory without a folder directory, exported "
    "before every stream had one."
)
_WHY_FOLDER_ONLY = (
    "Mail under a folder's directory without the account's, exported when one "
    "account with several folders left the account out."
)
_WHY_TWO_HOMES = (
    "This directory could be an account's or a folder's, so its mail fits more "
    "than one stream."
)
_WHY_RENAMED_MANY = (
    "Trees under account directories no configured account uses record the "
    "server and folder of streams that have no store, and more than one "
    "pairing fits."
)
_REMEDY = (
    "nest will not choose. Move each tree into the stream it belongs to "
    "by hand, then re-run. A tree that belongs to an account you removed stays "
    "its own if that account stays in imap.accounts with no folders."
)
_REMEDY_RENAMED = (
    "nest will not choose. If a tree is a configured account's under an "
    "earlier label, give that account its directory name as label again; if it "
    "belongs to an account you removed, keep that account in imap.accounts "
    "with no folders. Either way nothing moves."
)


@dataclass(frozen=True)
class PendingMove:
    """One tree whose mail ``tree_for`` puts in another directory."""

    source: Path
    destination: Path
    why: str


@dataclass(frozen=True)
class Unresolved:
    """Trees whose stream nothing on disk settles. Named, never moved."""

    sources: tuple[Path, ...]
    destinations: tuple[Path, ...]
    why: str
    remedy: str = _REMEDY


@dataclass
class PendingNest:
    """Everything ``import-imap`` would fork today, and the mail plan repairs or names."""

    #: What a line naming one of these trees is relative to.
    archive_root: Path
    moves: list[PendingMove] = field(default_factory=list)
    unresolved: list[Unresolved] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.moves or self.unresolved)


@dataclass
class NestRelocation:
    source: Path
    destination: Path
    dest_relative: str
    moves: list[Move] = field(default_factory=list)
    state_files: list[str] = field(default_factory=list)
    store_collision: bool = False
    why: str = ""


@dataclass
class NestPlan:
    #: What a line naming a tree is relative to.
    archive_root: Path
    relocations: list[NestRelocation] = field(default_factory=list)
    left_in_place: list[tuple[str, str]] = field(default_factory=list)
    #: Trees whose stream nothing on disk settles. Named, never moved.
    unresolved: list[Unresolved] = field(default_factory=list)
    #: Every IMAP stream already lives at ``tree_for``, or none is configured.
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
    #: Archive-relative, so several streams' stores can be told apart.
    state_moved: list[str] = field(default_factory=list)
    relations_rewritten: int = 0
    reanalyze_rewritten: int = 0
    indexed: bool = False
    rendered: bool = False


class RelocationRefused(SystemExit):
    """An import refusing until ``corpus nest`` has run. Exits 1, as it always has.

    Its own type so the workshop can tell this refusal from a missing IMAP
    configuration and show the operator why, rather than the wrong reason.
    """

    def __init__(self, message: str) -> None:
        super().__init__(1)
        self.message = message


@dataclass
class NestPending:
    """What ``corpus nest`` still has to do: the mail plan's and the source plan's."""

    mail: PendingNest
    sources: SourcePlan

    def __bool__(self) -> bool:
        """Units the source plan only names do not count: they would block forever."""
        return bool(self.mail) or bool(self.sources.moves)


def pending_work(settings: PipelineSettings) -> NestPending:
    """Both plans, read the cheap way: no walk of the archive, nothing written."""
    return NestPending(
        mail=pending_nest(settings),
        sources=plan_sources(
            Path(settings.output_dir), zone=settings.time_zone, guard=True
        ),
    )


def refuse_until_nested(settings: PipelineSettings) -> None:
    """Refuse an import while ``corpus nest`` has anything to move.

    Mail outside the ``tree_for`` its stream requires is today's rule, kept
    whole: ``export_one_stream`` loads the store from ``tree_for`` only, so
    exporting now would start that stream again from UID 1 beside the copy on
    disk, and a tree the mail plan names is refused as well. A chat, file or
    web unit still at the archive root refuses too, ``chat/`` its destination
    included: every import files into its own tree now, and importing before
    the old units are there would leave one source in two places. So does a
    conversation under ``chat/`` that now records its platform (``import-chat
    --refresh`` writes it) and that nest would move on to that platform's tree.
    A unit the source plan only names does not refuse, nor does a conversation
    ``chat/`` keeps; ``corpus nest`` lists both.

    Reads the root's period folders, ``chat/``, and their units, never the
    whole archive, because every import runs this first. Under ``chat/`` only
    the metadata is read, and, for a conversation that records WhatsApp or
    Telegram, its bodies and the export at a unit's recorded ``source_path``,
    so that a platform that export contradicts is held here as nest holds it
    rather than refused as a pending move. A conversation ``chat/`` holds that
    records no platform has neither read.
    """
    from email_to_disk.archive.move_journal import pending_refusal

    journal = pending_refusal(settings.output_dir, "this import")
    if journal:
        message = "\n".join(journal)
        print(message)
        raise RelocationRefused(message)
    pending = pending_work(settings)
    if not pending:
        return
    message = "\n".join(_refusal_lines(pending))
    print(message)
    raise RelocationRefused(message)


def _refusal_lines(pending: NestPending) -> list[str]:
    lines: list[str] = []
    if pending.mail:
        lines.append(
            "ERROR: this configuration would relocate the mail already exported here."
        )
        lines.extend(describe_pending(pending.mail))
        lines.append(
            "  No import migrates it: import-imap would leave the acquisition "
            "state, the UID map and the identity index behind, re-fetch every "
            "message from UID 1, and leave the units already on disk in place as "
            "duplicates that every later stage reads twice."
        )
    if pending.sources.moves:
        if not pending.mail and all(
            item.move.old.startswith(f"{CHAT}/") for item in pending.sources.moves
        ):
            lines.append(
                "ERROR: corpus nest has chats to move out of chat/ into their platform's tree."
            )
        elif not pending.mail:
            lines.append(
                "ERROR: this archive has not been nested into one tree per source yet."
            )
        lines.extend(describe_moves(pending.sources))
        lines.append(
            "  Every import files into its own tree now; importing before these "
            "move would leave one source in two places."
        )
    lines.append(
        "  Refusing to import. Run 'corpus nest --dry-run' to see what would "
        "move, then 'corpus nest', then re-run the import."
    )
    return lines


def primary_stream_root(settings: PipelineSettings) -> Path:
    """Where the primary IMAP stream must live under the current configuration."""
    primary = settings.imap
    folders = primary.folders
    if not folders:
        return Path(settings.output_dir)
    return settings.tree_for(primary, folders[0])


def mail_lives_at(root: Path, archive_root: Path | None = None) -> bool:
    """Whether this directory is a stream root holding mail (not merely chat).

    ``archive_root`` is only what a warning about an unreadable unit is
    relative to; without it, ``root`` is taken for the archive.
    """
    archive_root = archive_root or root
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
            if classify_unit(unit_dir, archive_root) == "mail":
                return True
    return False


def pending_relocations(settings: PipelineSettings) -> list[tuple[Path, Path]]:
    """``(source, dest)`` pairs the mail plan would move. Excludes what it only names."""
    return [(move.source, move.destination) for move in pending_nest(settings).moves]


def pending_nest(settings: PipelineSettings) -> PendingNest:
    """What still lives outside the ``<account>/<folder>/`` tree its stream requires.

    Only the account's first configured folder inherits mail from the root or
    from an account directory with no folder level: that is the folder the
    archive was exported from before a second stream existed. A folder
    directory with no account level belongs to the primary, the only account
    that layout was ever written for.

    A directory that two of those rules send to different streams, and a
    renamed account's tree that fits more than one stream, are ``unresolved``:
    every import refuses them as it refuses a move, and ``nest`` names
    them and leaves them where they are. So is a tree whose own store records
    a server or folder other than the stream a rule sends it to (accounts or
    folders reordered since): ``export_one_stream`` would find that store not
    reusable and replace it, losing the UID map the move was for.
    """
    archive = Path(settings.output_dir).resolve()
    found: list[tuple[PendingMove, ImapSettings, str]] = []

    def add(source: Path, account: ImapSettings, folder: str, why: str) -> None:
        source = source.resolve()
        dest = settings.tree_for(account, folder).resolve()
        if source == dest:
            return
        if any(
            (move.source, move.destination) == (source, dest) for move, _a, _f in found
        ):
            return
        found.append((PendingMove(source, dest, why), account, folder))

    primary = settings.imap
    if primary.folders and mail_lives_at(archive, archive):
        add(archive, primary, primary.folders[0], _WHY_ROOT)

    for account in settings.mail_accounts:
        folders = account.folders
        if not folders:
            continue
        account_root = archive / _tree_slug(account.name)
        if mail_lives_at(account_root, archive):
            add(account_root, account, folders[0], _WHY_ACCOUNT_ONLY)

    for folder in primary.folders:
        folder_root = archive / _tree_slug(folder)
        if mail_lives_at(folder_root, archive):
            add(folder_root, primary, folder, _WHY_FOLDER_ONLY)

    pending = PendingNest(archive_root=archive)
    homes: dict[Path, list[Path]] = {}
    for move, _account, _folder in found:
        homes.setdefault(move.source, []).append(move.destination)
    for move, account, folder in found:
        if len(homes[move.source]) > 1:
            continue
        recorded = recorded_stream(move.source)
        if recorded is not None and _contradicts(recorded, account, folder):
            why = _why_recorded_elsewhere(recorded, account, folder)
            pending.unresolved.append(
                Unresolved((move.source,), (move.destination,), why)
            )
        else:
            pending.moves.append(move)
    for source, destinations in homes.items():
        if len(destinations) > 1:
            pending.unresolved.append(
                Unresolved((source,), tuple(sorted(destinations)), _WHY_TWO_HOMES)
            )

    claimed = set(homes) | {move.destination for move, _account, _folder in found}
    renamed, unresolved = _renamed_streams(settings, archive, claimed)
    pending.moves.extend(renamed)
    pending.unresolved.extend(unresolved)
    return pending


def _renamed_streams(
    settings: PipelineSettings, archive: Path, claimed: set[Path]
) -> tuple[list[PendingMove], list[Unresolved]]:
    """Trees left behind by an account rename, matched to the streams that lost them.

    A stream is a candidate when its ``tree_for`` holds no acquisition state. A
    tree is a candidate when it holds state, sits under an account directory no
    configured account maps to, and records the same server and folder as that
    stream. A fresh account on the same server and folder as an existing one is
    not a candidate pair: the existing tree's directory is a configured
    account's.

    A pair moves only on evidence that it is one login under two names: the
    tree's directory is what the account would be called without its
    ``label`` (its username, else its server), which is what adding a label
    leaves behind. The store records a server and folder, not a login, so
    without that evidence an account renamed from one label to another and an
    account removed while another was added on the same server and folder
    look the same - and the wrong guess files one person's mail under
    another's directory, whose export then finds a different UIDVALIDITY and
    sets every unit aside. Those are named, with the two remedies that need no
    move, and never moved. The evidence also narrows a tree's candidates: a
    second account on the same server and folder that has not exported yet is
    not a rival for a tree named after the first.
    """
    wanting = [
        (account, folder, settings.tree_for(account, folder).resolve())
        for account in settings.mail_accounts
        for folder in account.folders
    ]
    wanting = [
        (account, folder, dest)
        for account, folder, dest in wanting
        if dest not in claimed and not _holds_state(dest)
    ]
    if not wanting:
        return [], []

    mapped = {_tree_slug(account.name) for account in settings.mail_accounts}
    orphans: list[tuple[Path, str, str, str]] = []
    for account_dir, root in _state_roots(archive):
        if account_dir in mapped or root in claimed:
            continue
        recorded = recorded_stream(root)
        if recorded is None:
            continue
        orphans.append((root, account_dir, *recorded))

    links: dict[Path, set[Path]] = {}
    evidenced: set[tuple[Path, Path]] = set()
    for root, account_dir, server, recorded_folder in orphans:
        matching = [
            (account, dest)
            for account, folder, dest in wanting
            if _same_stream(account, folder, server, recorded_folder)
        ]
        named = [
            dest
            for account, dest in matching
            if _unlabelled_slug(account) == account_dir
        ]
        evidenced.update((root, dest) for dest in named)
        for dest in named or [dest for _account, dest in matching]:
            links.setdefault(dest, set()).add(root)
            links.setdefault(root, set()).add(dest)

    wanted = {dest for _account, _folder, dest in wanting}
    describe = {
        root: (account_dir, server, folder)
        for root, account_dir, server, folder in orphans
    }
    moves: list[PendingMove] = []
    unresolved: list[Unresolved] = []
    seen: set[Path] = set()
    for start in sorted(links):
        if start in seen:
            continue
        group = _connected(start, links)
        seen |= group
        destinations = tuple(sorted(node for node in group if node in wanted))
        sources = tuple(sorted(node for node in group if node not in wanted))
        if len(sources) == 1 and len(destinations) == 1:
            account_dir, server, folder = describe[sources[0]]
            if (sources[0], destinations[0]) in evidenced:
                moves.append(
                    PendingMove(
                        sources[0],
                        destinations[0],
                        _why_renamed(account_dir, server, folder),
                    )
                )
            else:
                unresolved.append(
                    Unresolved(
                        sources,
                        destinations,
                        _why_renamed_or_replaced(account_dir, server, folder),
                        _REMEDY_RENAMED,
                    )
                )
        else:
            unresolved.append(
                Unresolved(sources, destinations, _WHY_RENAMED_MANY, _REMEDY_RENAMED)
            )
    return moves, unresolved


def _same_stream(
    account: ImapSettings, folder: str, server: str, recorded_folder: str
) -> bool:
    """A recorded server and folder name this account's stream. Both must be recorded."""
    return bool(server and recorded_folder) and (server, recorded_folder) == (
        account.server,
        folder,
    )


def _contradicts(recorded: tuple[str, str], account: ImapSettings, folder: str) -> bool:
    """``state_is_reusable``'s test: an empty value is no claim, a different one is."""
    server, recorded_folder = recorded
    return bool(server and server != account.server) or bool(
        recorded_folder and recorded_folder != folder
    )


def _why_recorded_elsewhere(
    recorded: tuple[str, str], account: ImapSettings, folder: str
) -> str:
    server, recorded_folder = recorded
    return (
        f"Its store records {server or '?'} / {recorded_folder or '?'}, but this "
        f"configuration's stream for it is {account.server} / {folder}, which "
        "would find that store not its own and start again from UID 1."
    )


def _unlabelled_slug(account: ImapSettings) -> str:
    """The directory ``account`` would have without its label: ``ImapSettings.name``'s fallback."""
    return _tree_slug(account.username or account.server or "account")


def _connected(start: Path, links: dict[Path, set[Path]]) -> set[Path]:
    group = {start}
    frontier = [start]
    while frontier:
        for neighbour in links.get(frontier.pop(), ()):
            if neighbour not in group:
                group.add(neighbour)
                frontier.append(neighbour)
    return group


def _why_renamed(account_dir: str, server: str, folder: str) -> str:
    return (
        f"No configured account uses {account_dir}/, and its store records "
        f"{server} / {folder}, which the stream above exports and has no store "
        f"for. {account_dir} is what that account is called without its label, "
        "so this is the same login under a new name."
    )


def _why_renamed_or_replaced(account_dir: str, server: str, folder: str) -> str:
    return (
        f"No configured account uses {account_dir}/, and its store records "
        f"{server} / {folder}, which the stream below exports and has no store "
        "for. That is this account under an earlier label, or an account "
        "removed while another was added on the same server and folder, and "
        "nothing on disk tells the two apart."
    )


def _holds_state(root: Path) -> bool:
    return acquisition_path(root).exists() or (root / _EXPORT_STATE_JSON).exists()


def _state_roots(archive: Path) -> list[tuple[str, Path]]:
    """``(account directory, root)`` for each directory holding acquisition state.

    A stream root sits at ``<x>/`` or ``<x>/<y>/``, so two levels are read and
    no period or unit folder is entered: this runs on every ``import-imap`` that
    has a stream with no store yet, and must not cost a walk of the archive.
    """
    found: list[tuple[str, Path]] = []
    for first in _layout_dirs(archive):
        if _holds_state(first):
            found.append((first.name, first.resolve()))
        for second in _layout_dirs(first):
            if _holds_state(second):
                found.append((first.name, second.resolve()))
    return found


def _layout_dirs(directory: Path) -> list[Path]:
    """Subdirectories that could be an account or folder directory.

    A slug never carries ``_`` and a unit folder always does; a period folder
    and a hidden holding area are never a stream root either.
    """
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return []
    return [
        entry
        for entry in entries
        if entry.is_dir()
        and not entry.name.startswith(".")
        and "_" not in entry.name
        and not _PERIOD_DIR.fullmatch(entry.name)
    ]


def recorded_stream(root: Path) -> tuple[str, str] | None:
    """``(server, folder)`` as the acquisition state at ``root`` records them, or None.

    Read the way ``ArchiveStorage.load_export_state`` reads - SQLite, then a
    leftover ``export_state.json`` - but writing nothing, because this runs in
    every import's guard and in ``nest --dry-run``. Even a read-only
    SQLite connection leaves ``-wal`` and ``-shm`` beside a WAL database, so a
    store with no log is opened immutable, and one with a log (a run that was
    killed, or one still going) is read from a copy that sees the log's rows.
    """
    database = acquisition_path(root)
    if database.is_file():
        meta = _store_meta(database)
        if meta is not None:
            return meta.get("server", ""), meta.get("folder", "")
    legacy = root / _EXPORT_STATE_JSON
    if not legacy.is_file():
        return None
    try:
        data = json.loads(legacy.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # ValueError: not JSON, or not UTF-8
        return None
    if not isinstance(data, dict):
        return None
    return str(data.get("server", "") or ""), str(data.get("folder", "") or "")


def _store_meta(database: Path) -> dict[str, str] | None:
    log = database.with_name(database.name + "-wal")
    try:
        if not log.exists():
            uri = f"{database.resolve().as_uri()}?mode=ro&immutable=1"
            return _read_meta(sqlite3.connect(uri, uri=True))
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch) / database.name
            shutil.copyfile(database, copy)
            shutil.copyfile(log, copy.with_name(log.name))
            return _read_meta(sqlite3.connect(copy))
    except (OSError, sqlite3.Error):
        return None


def _read_meta(conn: sqlite3.Connection) -> dict[str, str]:
    try:
        return {
            str(key): str(value)
            for key, value in conn.execute("SELECT key, value FROM meta")
        }
    finally:
        conn.close()


def _state_filenames() -> list[str]:
    acquisition = Path(ACQUISITION_FILENAME)
    return [acquisition.name + suffix for suffix in _SQLITE_SIDECARS] + [
        _EXPORT_STATE_JSON
    ]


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
    """What the mail plan would do, without doing any of it."""
    archive = Path(settings.output_dir)
    pending = pending_nest(settings)
    if not pending:
        return NestPlan(archive_root=archive, nothing_to_do=True)

    plan = NestPlan(archive_root=archive, unresolved=list(pending.unresolved))
    if not pending.moves:
        return plan
    storage = ArchiveStorage(archive, zone=settings.time_zone)
    unit_dirs = storage.list_unit_dirs()
    for pending_move in pending.moves:
        source, dest = pending_move.source, pending_move.destination
        relocation = NestRelocation(
            source=source,
            destination=dest,
            dest_relative=_dest_relative(dest, archive),
            why=pending_move.why,
        )
        if acquisition_path(source).is_file() and acquisition_path(dest).is_file():
            relocation.store_collision = True
            plan.relocations.append(relocation)
            continue

        prefix = _prefix_parts(source, archive)
        for unit_dir in unit_dirs:
            relative = storage.relative_dir(unit_dir)
            parts = Path(relative).parts
            if parts[: len(prefix)] != prefix:
                continue
            rest = parts[len(prefix) :]
            if len(rest) < 2 or not _PERIOD_DIR.fullmatch(rest[0]):
                continue
            kind = classify_unit(unit_dir, storage.archive_root)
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

    _flag_shared_destinations(plan.relocations)
    return plan


def _flag_shared_destinations(relocations: list[NestRelocation]) -> None:
    """Two trees bringing acquisition state into one stream are two UID maps for it."""
    carrying: dict[Path, list[NestRelocation]] = {}
    for relocation in relocations:
        if relocation.state_files:
            carrying.setdefault(relocation.destination, []).append(relocation)
    for group in carrying.values():
        if len(group) > 1:
            for relocation in group:
                relocation.store_collision = True


def nest_mail_archive(
    settings: PipelineSettings, *, dry_run: bool = False, rederive: bool = True
) -> NestStats:
    """Move mail into the ``tree_for`` its stream requires; leave the rest.

    ``dry_run`` writes nothing. A store collision refuses before any unit
    moves: two ``.acquisition.sqlite3`` files are two UID maps, which is the
    fork this command exists to prevent. Unresolved trees are named in the
    stats and never moved. ``rederive=False`` leaves the index and timeline to
    a caller that moves more afterwards (``corpus nest``) and rebuilds once.
    """
    plan = plan_nest(settings)
    stats = NestStats(plan=plan)

    if plan.nothing_to_do:
        return stats
    colliding = [item for item in plan.relocations if item.store_collision]
    if colliding:
        _refuse_collision(colliding, plan.archive_root)
    if dry_run or not plan.relocations:
        return stats

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    storage.close_acquisition_store()

    all_moves: list[Move] = []
    for relocation in plan.relocations:
        all_moves.extend(relocation.moves)
    if all_moves:
        apply_plan = ReorganizePlan(
            moves=list(all_moves), left_in_place=list(plan.left_in_place)
        )
        # The rewrites follow every move that completed, even when the run
        # stops part-way: a re-run never plans a unit that already moved.
        # Power loss skips the finally; the journal covers that.
        journal = move_journal.begin(storage.base_path, "nest", apply_plan.moves)
        try:
            apply_moves(
                storage, apply_plan, moved=stats.moved, collisions=stats.collisions
            )
        finally:
            stats.relations_rewritten = rewrite_relation_keys(
                storage.base_path, stats.moved
            )
            stats.reanalyze_rewritten = rewrite_reanalyze_paths(
                storage.base_path, stats.moved
            )
        move_journal.close(journal, stats.moved)

    for relocation in plan.relocations:
        if relocation.state_files:
            ArchiveStorage(
                relocation.source, zone=settings.time_zone
            ).close_acquisition_store()
            relocation.destination.mkdir(parents=True, exist_ok=True)
        for name in relocation.state_files:
            source = relocation.source / name
            destination = relocation.destination / name
            if not source.exists() or destination.exists():
                continue
            try:
                source.rename(destination)
            except OSError as e:
                print(
                    f"⚠️  Could not move {shown_place(source, storage.archive_root)}: {e}"
                )
                continue
            stats.state_moved.append(str(Path(relocation.dest_relative, name)))
        _prune_emptied(relocation.source, storage.base_path)

    if stats.moved and rederive:
        rebuild_derived(settings)
        stats.indexed = stats.rendered = True

    return stats


def rebuild_derived(settings: PipelineSettings) -> None:
    """Rebuild the query index and re-render the timeline after units moved.

    Both are derived from unit paths a move just changed, and both take
    seconds: an index naming the old folders answers every query with a file
    that is not there any more. No model, no IMAP.
    """
    from email_to_disk.analysis.pipeline import render_mailbox
    from email_to_disk.index.build import build_index_for

    build_index_for(
        settings, ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    )
    render_mailbox(settings)


def _refuse_collision(colliding: list[NestRelocation], archive_root: Path) -> None:
    """Name each stream two acquisition states would claim, and move nothing.

    Either the destination already holds a store, or more than one tree would
    bring its state into the same destination.
    """
    print("ERROR: moving this mail would leave two UID maps for one stream.")
    by_destination: dict[Path, list[NestRelocation]] = {}
    for item in colliding:
        by_destination.setdefault(item.destination, []).append(item)
    for destination, items in by_destination.items():
        if acquisition_path(destination).is_file():
            held_store = shown_place(acquisition_path(destination), archive_root)
            print(f"  Destination already holds: {held_store}")
        else:
            print(f"  Destination: {shown_place(destination, archive_root)}")
        for item in items:
            held = [
                name for name in _state_filenames() if (item.source / name).exists()
            ]
            print(
                f"  Source: {shown_place(item.source, archive_root)} ({', '.join(held)})"
            )
    print("  Nothing was moved. Inspect each store; do not merge them.")
    raise SystemExit(1)


def _prune_emptied(source: Path, archive: Path) -> None:
    """Drop the directories a relocation emptied, up to the archive. Only empty ones."""
    archive = archive.resolve()
    directory = source.resolve()
    while directory != archive and archive in directory.parents:
        _remove_if_empty(directory)
        if directory.exists():
            return
        directory = directory.parent


def describe_unresolved(group: Unresolved, archive_root: Path) -> list[str]:
    """A refusal's or a report's lines for trees whose stream nothing on disk settles."""
    lines = [f"  Cannot tell where this mail belongs. {group.why}"]
    for source in group.sources:
        lines.append(f"    tree:   {shown_place(source, archive_root)}")
    for destination in group.destinations:
        lines.append(f"    stream: {shown_place(destination, archive_root)}")
    lines.append(f"    {group.remedy}")
    return lines


def describe_pending(pending: PendingNest) -> list[str]:
    """A refusal's lines for everything the mail plan has still to do or name."""
    lines: list[str] = []
    for move in pending.moves:
        lines.append(
            f"  Exported mail lives in: {shown_place(move.source, pending.archive_root)}"
        )
        lines.append(
            f"  Its stream's directory is: {shown_place(move.destination, pending.archive_root)}"
        )
        lines.append(f"    {move.why}")
    for group in pending.unresolved:
        lines.extend(describe_unresolved(group, pending.archive_root))
    return lines


#: Said when the mail plan has nothing to move or name.
MAIL_IN_PLACE = (
    "Every IMAP stream already lives in the <account>/<folder>/ directory the "
    "current configuration puts it in."
)
#: Said under the trees the mail plan names, which every import refuses until resolved.
MAIL_UNRESOLVED_REFUSES = (
    "Imports refuse until every tree named above is in its stream."
)


def format_stats(stats: NestStats, *, dry_run: bool) -> str:
    """The mail plan's report on its own, as ``nest_mail_archive`` callers print it."""
    plan = stats.plan
    if plan.nothing_to_do:
        return f"Nothing to nest. {MAIL_IN_PLACE}"

    lines = mail_move_lines(stats, dry_run=dry_run)
    left = _count_left(plan.left_in_place)
    if left:
        parts = [f"{reason} {count}" for reason, count in left]
        lines.append(f"  left at archive root: {', '.join(parts)}")
    if stats.relations_rewritten:
        lines.append(f"  relations.json keys rewritten {stats.relations_rewritten}")
    if stats.reanalyze_rewritten:
        lines.append(f"  reanalyze.json entries rewritten {stats.reanalyze_rewritten}")
    if stats.indexed:
        lines.append("  query index rebuilt")
    if stats.rendered:
        lines.append("  timeline re-rendered")
    for group in plan.unresolved:
        lines.extend(describe_unresolved(group, plan.archive_root))
    if plan.unresolved:
        lines.append(MAIL_UNRESOLVED_REFUSES)
    elif not dry_run and (stats.moved or stats.state_moved):
        lines.append(
            "Next: 'corpus import-imap' resumes each stream from its own store."
        )
    return "\n".join(lines)


def mail_move_lines(stats: NestStats, *, dry_run: bool) -> list[str]:
    """What the mail plan would move or moved, and what collided. No totals, no verdict."""
    plan = stats.plan
    lines: list[str] = []
    if plan.relocations:
        move_count = sum(len(item.moves) for item in plan.relocations)
        if dry_run:
            lines.append(f"Would move {move_count} mail unit(s):")
            shown = 0
            for item in plan.relocations:
                lines.append(
                    f"  {shown_place(item.source, plan.archive_root)} -> "
                    f"{shown_place(item.destination, plan.archive_root)}/"
                )
                if item.why:
                    lines.append(f"    {item.why}")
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
            lines.append(
                f"Moved {len(stats.moved)} mail unit(s) into account/folder directories."
            )
            if stats.state_moved:
                lines.append("  acquisition state moved:")
                for name in stats.state_moved:
                    lines.append(f"    {name}")
    if stats.collisions:
        lines.append(f"  collisions {len(stats.collisions)}  (source left in place)")
    return lines


def _count_left(left: list[tuple[str, str]]) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for _path, reason in left:
        counts[reason] = counts.get(reason, 0) + 1
    return sorted(counts.items())
