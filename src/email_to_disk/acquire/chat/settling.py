"""A re-import settles which messenger its conversation came from, and never splits it.

``corpus nest`` files a conversation whose platform nothing settles under
``chat/<conversation>/`` (``layout.unsettled_chat_tree``) and moves it on to
``whatsapp/`` or ``telegram/`` once its units record one. Most old chat units
record none, and their exports are gone. An export imported again is the
strongest evidence there will ever be: the parser that recognised it names the
platform for certain. So a re-import records it on every stored burst of its
conversation that lacks it - ``unit_metadata.json`` only, with or without
``--refresh`` - and refuses when a burst says the other messenger.

It must not split the conversation either. New bursts go to
``layout.chat_tree``; earlier ones left under ``chat/`` or at the archive root
would put one conversation in two places. So the import writes no new burst
until ``corpus nest`` has moved them, and stops with ``RelocationRefused``, the
refusal every import gives while ``nest`` has work. A burst elsewhere in the
same platform's tree (``whatsapp/<an older name>/``) stays where it is, as it
always has: ``nest`` does not move it, so a refusal over it would never lift.

This module plans and words. The importer decides which bursts are the
conversation's (by fingerprint, never by name) and does the writing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.archive import layout
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import ArchiveStorage

if TYPE_CHECKING:
    from email_to_disk.acquire.chat.importer import StoredBurst

#: How many units a message lists before it counts the rest.
LISTED = 5

#: Where a stored burst sits, as far as settling it goes.
HOME = "home"
UNSETTLED = "unsettled"
ROOT = "root"
ELSEWHERE = "elsewhere"

_WHERE_NEST_MOVES_FROM = (UNSETTLED, ROOT)


@dataclass
class Settlement:
    """What a re-import does about its conversation's stored bursts, before it writes any."""

    platform: str
    #: Archive-relative: where new bursts are filed (``whatsapp/<conversation>``).
    tree: Path
    #: This conversation's bursts that record no platform: each gains ``platform``.
    unrecorded: list[StoredBurst] = field(default_factory=list)
    #: This conversation's bursts that say another messenger, and what says so.
    #: Any at all and nothing is written.
    contradicting: list[tuple[StoredBurst, str]] = field(default_factory=list)
    #: This conversation's bursts where ``corpus nest`` moves from: under
    #: ``chat/`` or at the archive root. Any at all and no new burst is written.
    unnested: list[StoredBurst] = field(default_factory=list)
    #: Bursts under this name that record neither a platform nor a fingerprint
    #: and could not be shown to be this conversation. Left as they are.
    unproven: list[StoredBurst] = field(default_factory=list)


def recorded_platform(metadata: dict) -> str:
    """The platform a unit records, compared without case as ``nest`` compares it."""
    return str(metadata.get("platform") or "").strip().casefold()


def place_of(unit_dir: Path, base: Path, tree: Path) -> str:
    """``HOME``, ``UNSETTLED``, ``ROOT``, a platform's name, or ``ELSEWHERE``.

    A platform's name means the burst is filed in that platform's tree but not
    in ``tree``: the other messenger's, or this one's under another directory.
    """
    try:
        parts = Path(unit_dir).resolve().relative_to(base).parts
    except ValueError:
        return ELSEWHERE
    if parts[: len(tree.parts)] == tree.parts:
        return HOME
    first = parts[0].casefold() if parts else ""
    if first == layout.CHAT:
        return UNSETTLED
    if len(parts) == 2:
        # <period>/<unit>: where every import filed before the trees, and
        # where nest's source plan reads.
        return ROOT
    if first in layout.CHAT_PLATFORMS:
        return first
    return ELSEWHERE


def plan_settlement(
    storage: ArchiveStorage,
    platform: str,
    tree: Path,
    own: list[StoredBurst],
    others: list[StoredBurst],
) -> Settlement:
    """Sort this conversation's stored bursts by what settling them takes. Reads only.

    ``own`` are the bursts the importer has shown to be this conversation;
    ``others`` the rest under its name, which are never written. A burst in
    the other platform's tree contradicts this export as plainly as one that
    records the other platform: recording over either would leave its folder
    or its metadata saying the wrong thing.
    """
    settlement = Settlement(platform=platform, tree=tree)
    for burst in own:
        recorded = recorded_platform(burst.metadata)
        place = place_of(burst.unit_dir, storage.base_path, tree)
        if recorded and recorded != platform:
            settlement.contradicting.append((burst, f"records platform {recorded}"))
            continue
        if place in layout.CHAT_PLATFORMS and place != platform:
            settlement.contradicting.append((burst, f"filed under {place}/"))
            continue
        if not recorded:
            settlement.unrecorded.append(burst)
        if place in _WHERE_NEST_MOVES_FROM:
            settlement.unnested.append(burst)
    settlement.unproven = [
        burst
        for burst in others
        if not burst.fingerprint and not recorded_platform(burst.metadata)
    ]
    return settlement


# ── What a line says ───────────────────────────────────────────────────────


def shown_tree(storage: ArchiveStorage, tree: Path) -> str:
    """``whatsapp/Anna-Müller``: the tree as a line names it, from the archive root."""
    return shown_path(storage.base_path / tree, storage.archive_root)


def listed(units: list[tuple[Path, str]], archive_root: Path) -> list[str]:
    """Up to ``LISTED`` units, each with why it is named when there is a why."""
    lines = [
        f"    {shown_path(unit_dir, archive_root)}{f'  ({why})' if why else ''}"
        for unit_dir, why in units[:LISTED]
    ]
    if len(units) > LISTED:
        lines.append(f"    ... and {len(units) - LISTED} more")
    return lines


def contradiction_lines(settlement: Settlement, name: str, storage: ArchiveStorage) -> list[str]:
    """Why the import was refused because a stored burst says the other messenger."""
    count = len(settlement.contradicting)
    return [
        (
            f"Refusing to import '{name}': this export is {settlement.platform}, and "
            f"{count} burst(s) already imported from this conversation say otherwise:"
        ),
        *listed(
            [(burst.unit_dir, why) for burst, why in settlement.contradicting],
            storage.archive_root,
        ),
        (
            "  A conversation is exported by one messenger, so one of the two statements "
            "is wrong, and recording over it would hide which."
        ),
        (
            "  Nothing was written. A unit's platform is in its unit_metadata.json; settle "
            "which is right before importing this export again."
        ),
    ]


def relocation_lines(
    settlement: Settlement, name: str, storage: ArchiveStorage, recorded: int
) -> list[str]:
    """``RelocationRefused``'s message: what was recorded, and why the import stops."""
    tree = shown_tree(storage, settlement.tree)
    lines = [
        (
            f"{len(settlement.unnested)} earlier burst(s) of '{name}' now record platform "
            f"{settlement.platform}; run 'corpus nest' to move them to {tree}/, then re-run "
            f"this import."
        ),
        *listed([(burst.unit_dir, "") for burst in settlement.unnested], storage.archive_root),
    ]
    if recorded:
        lines.append(
            f"  Recorded platform {settlement.platform} on {recorded} burst(s) that recorded "
            f"none: unit_metadata.json only, bodies and analyses untouched."
        )
    lines.append(
        f"  No new burst was written: it would be filed under {tree}/ while these are "
        f"not, one conversation in two places."
    )
    return lines


def unproven_lines(settlement: Settlement, name: str, storage: ArchiveStorage) -> list[str]:
    """Bursts under this name the import could neither settle nor rule out."""
    if not settlement.unproven:
        return []
    return [
        (
            f"  {len(settlement.unproven)} burst(s) under '{name}' record neither a platform "
            f"nor a fingerprint, and could not be shown to be this conversation, so they "
            f"were left as they are:"
        ),
        *listed([(burst.unit_dir, "") for burst in settlement.unproven], storage.archive_root),
        (
            "  'import-chat --backfill-fingerprints' stamps a fingerprint from their bodies; "
            "importing this export again after it can settle them."
        ),
    ]


def preview_lines(settlement: Settlement, name: str, storage: ArchiveStorage) -> list[str]:
    """A dry run's account of the settling: what it would record, and whether it would stop."""
    if settlement.contradicting:
        return contradiction_lines(settlement, name, storage)
    lines: list[str] = []
    if settlement.unrecorded:
        lines.append(
            f"  Would record platform {settlement.platform} on {len(settlement.unrecorded)} "
            f"burst(s) of this conversation that record none (unit_metadata.json only)."
        )
    if settlement.unnested:
        tree = shown_tree(storage, settlement.tree)
        lines.append(
            f"  {len(settlement.unnested)} earlier burst(s) of '{name}' are not under "
            f"{tree}/, so the import would record that and stop: 'corpus nest' has to "
            f"move them to {tree}/ first, then this import is re-run."
        )
        lines.extend(
            listed([(burst.unit_dir, "") for burst in settlement.unnested], storage.archive_root)
        )
    lines.extend(unproven_lines(settlement, name, storage))
    return lines
