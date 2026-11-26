"""What ``corpus nest``'s source plan holds: moves, named units, and ``chat/``.

Its own module so that the document half (``nest_sources``) and the chat half
(``nest_chat``) of the plan build one value without importing each other.
Every path in it is archive-relative and ``/``-separated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePath
from typing import TYPE_CHECKING

from email_to_disk.archive.layout import CHAT
from email_to_disk.archive.reorganize import Move

if TYPE_CHECKING:
    from email_to_disk.archive.chat_exports import ExportScan

#: How a line names the archive root itself, rather than ``.``.
ARCHIVE_ROOT = "the archive root"


@dataclass(frozen=True)
class SourceMove:
    """One unit into the tree it belongs in: from the root, or out of ``chat/``."""

    move: Move
    #: ``whatsapp/Anna-Müller``, ``chat/Club``, ``files/Scans``.
    tree: str
    #: What decided the tree, said without an absolute path.
    why: str
    #: The platform written into the unit's ``unit_metadata.json`` once it has
    #: moved, so the decision is on record; "" when the unit records it already.
    record: str = ""

    @property
    def into_chat(self) -> bool:
        return self.tree.split("/", 1)[0] == CHAT


@dataclass(frozen=True)
class NamedUnits:
    """Units this plan will not move, and why. They stay where they are."""

    units: tuple[str, ...]
    why: str


@dataclass(frozen=True)
class UnsettledChat:
    """A conversation ``chat/`` holds once the plan has run, because nothing settles it."""

    #: ``chat/<conversation>``.
    tree: str
    conversation: str
    #: The first characters of its fingerprint: what ``--platform NAME#id`` picks.
    short_id: str
    #: Units it holds once the plan has run.
    units: int
    #: Its units the plan moves in from the root, by their path there. Its own:
    #: two conversations sharing a name share ``tree`` but not these.
    arriving: tuple[str, ...]
    why: str
    #: Its evidence names more than one platform, so one ``import-chat`` records
    #: joins the disagreement instead of settling it; only ``--platform`` does.
    disputed: bool = False


@dataclass
class SourcePlan:
    #: What every path in this plan is relative to.
    archive_root: Path
    moves: list[SourceMove] = field(default_factory=list)
    named: list[NamedUnits] = field(default_factory=list)
    unsettled: list[UnsettledChat] = field(default_factory=list)
    #: What ``--platform`` overrode, one line per conversation it settled.
    overrides: list[str] = field(default_factory=list)
    #: The ``--exports`` scan, when one was asked for.
    exports: ExportScan | None = None

    def by_tree(self) -> dict[str, list[SourceMove]]:
        """Moves grouped by destination tree, trees in name order."""
        grouped: dict[str, list[SourceMove]] = {}
        for item in sorted(self.moves, key=lambda item: (item.tree, item.move.old)):
            grouped.setdefault(item.tree, []).append(item)
        return grouped


def place(
    plan: SourcePlan, unit_dir: Path, tree: Path, why: str, record: str = ""
) -> bool:
    """Plan one unit into ``tree/<period>/<unit>``, or name it when that is taken.

    ``unit_dir`` sits at ``<period>/<unit>`` under the archive root or under a
    tree (``chat/<conversation>/``); either way the period and unit folder
    names are kept. Returns whether a move was planned.
    """
    old = relative(unit_dir, plan.archive_root)
    new = PurePath(tree, unit_dir.parent.name, unit_dir.name)
    if (plan.archive_root / new).exists():
        plan.named.append(
            NamedUnits((old,), f"{new.as_posix()} already exists, so it stays.")
        )
        return False
    plan.moves.append(
        SourceMove(Move(old=old, new=new.as_posix()), tree.as_posix(), why, record)
    )
    return True


def relative(unit_dir: Path, archive_root: Path) -> str:
    """Archive-relative and ``/``-separated; both are resolved by the plan's callers."""
    return unit_dir.relative_to(archive_root).as_posix()
