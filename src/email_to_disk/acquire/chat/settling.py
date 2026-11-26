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

Before the refusal says "run nest", nest's own rule is run on those bursts
(``chat_evidence.settle``, with the platform just recorded): when their stored
evidence disagrees, plain ``nest`` keeps them under ``chat/`` for good, and the
refusal names the ``--platform`` choice that does move them instead.

A ``--refresh`` pairs stored bursts with this export's by where they begin and
rewrites them with its fingerprint and platform, so those bursts are this
conversation's too. When any of them sit under ``chat/`` or at the root the
refresh still writes them first - that fingerprint is what lets ``nest`` tell
them from a same-named conversation beside them - and then stops the same way,
before any new burst.

Bursts under the name the importer could not show to be this conversation are
never written; when a new burst is filed while they stay under ``chat/`` or at
the root, the import says so rather than refusing, since nothing it can name
would lift that refusal. It recommends what would make them this
conversation's only where that command would: ``--backfill-fingerprints`` when
its own check stamps this export's fingerprint, else the ``nest --platform``
id they are listed by, else separating them by hand.

This module plans and words. The importer decides which bursts are the
conversation's (by fingerprint, never by name) and does the writing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.archive import layout
from email_to_disk.archive.chat_evidence import (
    RECORDED,
    Evidence,
    merge,
    settle,
    unit_evidence,
)
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.nest_chat import computed_fingerprint
from email_to_disk.archive.nest_platform import SHORT_ID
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

#: Why ``--backfill-fingerprints`` would not stamp this export's fingerprint
#: on a name (``importer.backfill_verdict``); "" when it would.
COLLISION = "collision"
UNREADABLE = "unreadable"
DISAGREEMENT = "disagreement"
ANOTHER = "another"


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
    #: This export's fingerprint: what ``nest --platform "NAME#<id>=..."`` picks by.
    fingerprint: str = ""
    #: Why ``corpus nest`` would keep ``unnested`` where they are even once
    #: they record ``platform`` (``settle``'s reason); "" when it would move them.
    held: str = ""
    #: This conversation's only because this ``--refresh`` pairs them, which
    #: rewrites them with its fingerprint and platform (so ``unrecorded``
    #: leaves them out). When any are ``unnested`` the refresh writes them
    #: before it stops: nest tells them from a same-named conversation by it.
    stamped: list[StoredBurst] = field(default_factory=list)
    #: New bursts the run files when nothing stops it.
    filing: int = 0
    #: Why ``--backfill-fingerprints`` would not stamp this export's
    #: fingerprint under this name (``COLLISION`` ...), "" when it would. The
    #: importer runs the backfill's own check; it says nothing until then.
    backfill: str = UNREADABLE
    #: The id ``corpus nest`` lists the unproven bursts under ``chat/`` or at
    #: the root by; "" when they have none to pick them by.
    unproven_id: str = ""

    @property
    def refresh_first(self) -> bool:
        """Whether the refusal for ``nest`` waits for this refresh to stamp its bursts."""
        unnested = {id(burst) for burst in self.unnested}
        return any(id(burst) in unnested for burst in self.stamped)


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
    *,
    fingerprint: str = "",
    stamped: list[StoredBurst] | None = None,
) -> Settlement:
    """Sort this conversation's stored bursts by what settling them takes. Reads only.

    ``own`` are the bursts the importer has shown to be this conversation;
    ``stamped`` those a ``--refresh`` makes its own by pairing them, and
    ``others`` the rest under its name, which are never written. A burst in
    the other platform's tree contradicts this export as plainly as one that
    records the other platform: recording over either would leave its folder
    or its metadata saying the wrong thing.
    """
    settlement = Settlement(
        platform=platform,
        tree=tree,
        fingerprint=fingerprint,
        stamped=list(stamped or []),
    )
    by_refresh = {id(burst) for burst in settlement.stamped}
    for burst in [*own, *settlement.stamped]:
        recorded = recorded_platform(burst.metadata)
        place = place_of(burst.unit_dir, storage.base_path, tree)
        if recorded and recorded != platform:
            settlement.contradicting.append((burst, f"records platform {recorded}"))
            continue
        if place in layout.CHAT_PLATFORMS and place != platform:
            settlement.contradicting.append((burst, f"filed under {place}/"))
            continue
        if not recorded and id(burst) not in by_refresh:
            settlement.unrecorded.append(burst)
        if place in _WHERE_NEST_MOVES_FROM:
            settlement.unnested.append(burst)
    settlement.unproven = [
        burst
        for burst in others
        if not burst.fingerprint and not recorded_platform(burst.metadata)
    ]
    if settlement.unnested:
        settlement.held = nest_holds(platform, settlement.unnested)
    return settlement


def nest_holds(platform: str, bursts: list[StoredBurst]) -> str:
    """Why ``corpus nest`` keeps these bursts where they are once they record ``platform``.

    "" when it moves them. Nest's own rule, over what each burst stores plus
    the record this import writes: a refusal that says "run nest" over bursts
    whose evidence disagrees would be given again after every nest run. The
    export at ``source_path`` is left out: nest counts it only when it is this
    conversation, and then it names this platform and changes nothing here.
    """
    found: Evidence = {platform: {RECORDED}}
    for burst in bursts:
        merge(found, unit_evidence(burst.metadata, burst.unit_dir))
    settled, why = settle(found)
    return "" if settled == platform else why


def note_remedies(
    settlement: Settlement,
    storage: ArchiveStorage,
    bursts: list[StoredBurst],
    backfill: str,
) -> None:
    """Fill ``backfill`` and ``unproven_id``, read from the archive as the run leaves it.

    ``bursts`` is every burst under the name and ``backfill`` the backfill's
    own verdict on them. The id is the one ``corpus nest`` lists the
    fingerprintless bursts under ``chat/`` or at the root by, computed by its
    own rule: a ``--platform`` choice naming another would be refused. Read
    before the run (a preview), ``stamped`` bursts already count as carrying
    the fingerprint the refresh writes on them.
    """
    settlement.backfill = backfill
    base, tree = storage.base_path, settlement.tree
    stamped = {id(burst) for burst in settlement.stamped}
    group = [
        (burst.unit_dir, burst.metadata)
        for burst in bursts
        if not burst.fingerprint
        and id(burst) not in stamped
        and place_of(burst.unit_dir, base, tree) in _WHERE_NEST_MOVES_FROM
    ]
    settlement.unproven_id = (
        computed_fingerprint(group, storage.zone)[:SHORT_ID] if group else ""
    )


def unproven_away(settlement: Settlement, storage: ArchiveStorage) -> list[StoredBurst]:
    """Unproven bursts under ``chat/`` or at the root: a new burst filed now sits apart from them."""
    base, tree = storage.base_path, settlement.tree
    return [
        burst
        for burst in settlement.unproven
        if place_of(burst.unit_dir, base, tree) in _WHERE_NEST_MOVES_FROM
    ]


def platform_choices(settlement: Settlement, name: str) -> str:
    """``corpus nest --platform "Anna#1a2b3c4d=whatsapp"``: the choice that moves ``unnested``.

    By the id nest lists the conversation under: the fingerprint a burst
    stores, else this export's, which is what nest computes for a burst shown
    to be this conversation by its bodies.
    """
    named = sorted(
        {
            f"{name}#{short}" if short else name
            for short in (
                (burst.fingerprint or settlement.fingerprint)[:SHORT_ID]
                for burst in settlement.unnested
            )
        }
    )
    return "corpus nest " + " ".join(
        f'--platform "{conversation}={settlement.platform}"' for conversation in named
    )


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


def contradiction_lines(
    settlement: Settlement, name: str, storage: ArchiveStorage
) -> list[str]:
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
    count = len(settlement.unnested)
    if settlement.held:
        lines = [
            (
                f"{count} earlier burst(s) of '{name}' now record platform "
                f"{settlement.platform}, but 'corpus nest' will not move them on that alone: "
                f"{settlement.held}"
            ),
            *listed(
                [(burst.unit_dir, "") for burst in settlement.unnested],
                storage.archive_root,
            ),
            (
                f"  This export is {settlement.platform}. If these bursts are its "
                f"conversation, '{platform_choices(settlement, name)}' moves them to "
                f"{tree}/; then re-run this import."
            ),
        ]
    else:
        lines = [
            (
                f"{count} earlier burst(s) of '{name}' now record platform "
                f"{settlement.platform}; run 'corpus nest' to move them to {tree}/, then "
                f"re-run this import."
            ),
            *listed(
                [(burst.unit_dir, "") for burst in settlement.unnested],
                storage.archive_root,
            ),
        ]
    if recorded:
        lines.append(
            f"  Recorded platform {settlement.platform} on {recorded} burst(s) that recorded "
            f"none: unit_metadata.json only, bodies and analyses untouched."
        )
    if settlement.refresh_first:
        lines.append(f"  {stamping(settlement, 'rewrote')}")
    lines.append(
        f"  No new burst was written: it would be filed under {tree}/ while these are "
        f"not, one conversation in two places."
    )
    return lines


def stamping(settlement: Settlement, done: str) -> str:
    """What a ``--refresh`` writes on bursts under ``chat/`` before it stops for ``nest``."""
    unnested = {id(burst) for burst in settlement.unnested}
    count = sum(1 for burst in settlement.stamped if id(burst) in unnested)
    return (
        f"This --refresh {done} {count} of them first, which records this export's "
        f"fingerprint on them: 'corpus nest' tells them from another conversation of this "
        f"name by it."
    )


def unproven_lines(
    settlement: Settlement,
    name: str,
    storage: ArchiveStorage,
    *,
    filed: int = 0,
    preview: bool = False,
) -> list[str]:
    """Bursts under this name the import could neither settle nor rule out.

    ``filed`` is how many new bursts the run wrote, or for a ``preview``
    would write. Unproven bursts under ``chat/`` or at the root then sit apart
    from the new ones, and that is said outright: refusing instead would
    never lift, since nothing can prove them. When the run files nothing, it
    splits nothing, and nothing is said.
    """
    if not settlement.unproven:
        return []
    lines = [
        (
            f"  {len(settlement.unproven)} burst(s) under '{name}' record neither a platform "
            f"nor a fingerprint, and could not be shown to be this conversation, so they "
            f"were left as they are:"
        ),
        *listed(
            [(burst.unit_dir, "") for burst in settlement.unproven],
            storage.archive_root,
        ),
    ]
    away = len(unproven_away(settlement, storage))
    tree = shown_tree(storage, settlement.tree)
    if away and filed and preview:
        lines.append(
            f"  {filed} new burst(s) would be filed under {tree}/ while {away} of these stay "
            f"under chat/ or at the archive root: if they are this conversation, it would "
            f"then be in two places."
        )
    elif away and filed:
        lines.append(
            f"  {filed} new burst(s) were filed under {tree}/ while {away} of these stay "
            f"under chat/ or at the archive root: if they are this conversation, it is now "
            f"in two places."
        )
    lines.extend(remedy_lines(settlement, name, storage, away))
    return lines


def remedy_lines(
    settlement: Settlement, name: str, storage: ArchiveStorage, away: int
) -> list[str]:
    """The one command that would make the unproven bursts this conversation's, if any.

    Each is named only where it acts: ``--backfill-fingerprints`` when its own
    check stamps this export's fingerprint, else ``nest --platform`` by the id
    nest lists the ones under ``chat/`` or at the root by. Advice that is
    refused when followed sends the operator round in a circle.
    """
    if not settlement.backfill:
        return [
            (
                "  'import-chat --backfill-fingerprints' stamps this export's fingerprint on "
                "them from their bodies; importing this export again after it can settle them."
            )
        ]
    why = {
        COLLISION: (
            f"two bursts under '{name}' claim one segment, so the name holds more than one "
            f"conversation (or one burst twice), and it skips such a name"
        ),
        DISAGREEMENT: (
            f"a burst under '{name}' records a fingerprint the bodies under the name do not "
            f"open as, and it skips such a name"
        ),
        ANOTHER: "the bodies under the name open differently from this export",
    }.get(settlement.backfill, "their opening cannot be read back from the bodies")
    lines = [
        (
            f"  'import-chat --backfill-fingerprints' cannot show them to be this "
            f"conversation: {why}."
        )
    ]
    if away and settlement.unproven_id:
        choice = f'--platform "{name}#{settlement.unproven_id}={settlement.platform}"'
        lines.append(
            f"  If they are, 'corpus nest {choice}' moves the {away} under chat/ or at the "
            f"archive root to {shown_tree(storage, settlement.tree)}/."
        )
    elif away:
        lines.append(
            "  'corpus nest' lists them with no id a --platform choice could pick them by, "
            "so they have to be separated by hand."
        )
    return lines


def preview_lines(
    settlement: Settlement, name: str, storage: ArchiveStorage
) -> list[str]:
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
        if settlement.held:
            lines.append(
                f"  {len(settlement.unnested)} earlier burst(s) of '{name}' are not under "
                f"{tree}/, so the import would record that and stop, and 'corpus nest' "
                f"would not move them on that alone: {settlement.held} If they are this "
                f"conversation, '{platform_choices(settlement, name)}' moves them to "
                f"{tree}/, then this import is re-run."
            )
        else:
            lines.append(
                f"  {len(settlement.unnested)} earlier burst(s) of '{name}' are not under "
                f"{tree}/, so the import would record that and stop: 'corpus nest' has to "
                f"move them to {tree}/ first, then this import is re-run."
            )
        lines.extend(
            listed(
                [(burst.unit_dir, "") for burst in settlement.unnested],
                storage.archive_root,
            )
        )
        if settlement.refresh_first:
            lines.append(f"  {stamping(settlement, 'would rewrite')}")
        # The run stops for nest here and says nothing of the unproven ones.
        return lines
    lines.extend(
        unproven_lines(settlement, name, storage, filed=settlement.filing, preview=True)
    )
    return lines
