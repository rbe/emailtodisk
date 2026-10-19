"""The chat half of ``corpus nest``'s source plan: where each conversation goes.

Two places hold chat that is not yet in a platform's tree: dated folders at the
archive root, where imports filed before each had a tree, and ``chat/``, where
nest files a conversation nothing settles. Both are read, and nothing else is:
every import's guard runs this plan.

A conversation is every unit sharing ``conversation`` and
``conversation_fingerprint``. It goes

- to ``whatsapp/<conversation>/`` or ``telegram/<conversation>/`` when
  ``--platform`` names it, or when every piece of evidence names the same app
  (``chat_evidence``, plus an export under ``--exports`` whose fingerprint is
  the conversation's). Each unit that does not already record that platform
  gets it written into its metadata once it has moved;
- otherwise to ``chat/<conversation>/``, claiming nothing and recording
  nothing. A unit already there stays.

So after nest no chat is left at the root, except a unit that records no
conversation: it has no directory to go to, and is named where it is.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import tzinfo
from pathlib import Path

from email_to_disk.archive import time_frame
from email_to_disk.archive.chat_evidence import (
    EXPORTS,
    Evidence,
    claims,
    merge,
    platform_name,
    settle,
    unit_evidence,
)
from email_to_disk.archive.chat_exports import ExportScan, scan_exports
from email_to_disk.archive.layout import CHAT, CHAT_PLATFORMS, chat_tree, unsettled_chat_tree
from email_to_disk.archive.nest_plan import (
    ARCHIVE_ROOT,
    NamedUnits,
    SourcePlan,
    UnsettledChat,
    place,
    relative,
)
from email_to_disk.archive.nest_platform import (
    SHORT_ID,
    Candidate,
    PlatformChoice,
    resolve_choices,
)
from email_to_disk.archive.reorganize import _PERIOD_DIR
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import UnitKind

WHY_NO_CONVERSATION = (
    "Chat that records no conversation, so there is no conversation directory "
    "to file it under."
)


@dataclass(frozen=True)
class ChatRequest:
    """What the operator gave nest beyond the units: ``--exports`` and ``--platform``."""

    exports: Path | None = None
    #: ``--exports`` as typed, for the lines that name it.
    exports_shown: str = ""
    date_order: str | None = None
    choices: tuple[PlatformChoice, ...] = ()


@dataclass
class ChatGroup:
    """The units of one conversation, wherever nest found them."""

    conversation: str
    #: As stored; "" for units written before it was.
    fingerprint: str
    units: list[tuple[Path, dict]] = field(default_factory=list)
    #: The stored fingerprint, else one computed from the bodies; "" when neither.
    effective: str = ""
    evidence: Evidence = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str]:
        return (self.conversation, self.fingerprint)


def plan_chats(
    plan: SourcePlan,
    root_chats: list[tuple[Path, dict]],
    *,
    zone: tzinfo | str,
    request: ChatRequest | None = None,
    guard: bool = False,
) -> None:
    """Add every chat move, ``chat/`` entry and named chat unit to ``plan``.

    ``root_chats`` are the chat units at the root, with their metadata, as the
    caller read them. ``guard`` is the import guard asking only whether a move
    is pending: a conversation wholly under ``chat/`` is then read further only
    when one of its units records WhatsApp or Telegram (``import-chat`` writes
    it there), since nothing else that changes after nest filed it can settle
    it; otherwise its bodies are left unread.
    """
    archive = plan.archive_root
    in_chat: list[tuple[Path, dict]] = []
    for unit_dir in chat_dir_units(archive):
        metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive) or {}
        if str(metadata.get("kind") or "").strip() == UnitKind.CHAT.value:
            in_chat.append((unit_dir, metadata))
    groups: list[ChatGroup] = []
    for group in _grouped(root_chats + in_chat):
        if group.conversation.strip():
            groups.append(group)
            continue
        at_root = [unit_dir for unit_dir, _metadata in group.units if _at_root(unit_dir, archive)]
        if at_root:
            plan.named.append(
                NamedUnits(tuple(relative(unit, archive) for unit in at_root), WHY_NO_CONVERSATION)
            )
    if guard:
        groups = [
            group
            for group in groups
            if any(
                _at_root(unit_dir, archive) or _recorded(metadata) in CHAT_PLATFORMS
                for unit_dir, metadata in group.units
            )
        ]

    probed: dict[str, str | None] = {}
    for group in groups:
        for unit_dir, metadata in group.units:
            merge(group.evidence, unit_evidence(metadata, unit_dir, probed))
    if not guard:
        for group in groups:
            group.effective = group.fingerprint or computed_fingerprint(group.units, zone)

    request = request or ChatRequest()
    if request.exports is not None and groups:
        plan.exports = _match_exports(groups, request, zone)
    picked: dict[tuple[str, str], PlatformChoice] = {}
    if request.choices:
        picked = resolve_choices(
            list(request.choices),
            [_candidate(group, archive, zone) for group in groups],
            lambda name: _filed_under(archive, name),
        )

    for group in sorted(groups, key=lambda group: group.key):
        choice = picked.get(group.key)
        if choice is not None:
            platform, why = _chosen(plan, group, choice)
        else:
            platform, why = settle(group.evidence)
        if platform is not None:
            tree = chat_tree(platform, group.conversation)
            for unit_dir, metadata in group.units:
                record = "" if _recorded(metadata) == platform else platform
                place(plan, unit_dir, tree, why, record)
        else:
            _hold(plan, group, why, record_entry=not guard)


def chat_dir_units(archive: Path) -> list[Path]:
    """``chat/<conversation>/<period>/<unit>``: what an earlier nest filed unsettled."""
    return [
        unit_dir
        for conversation in _subdirs(archive / CHAT)
        if "_" not in conversation.name
        for period in _subdirs(conversation)
        if _PERIOD_DIR.fullmatch(period.name)
        for unit_dir in _subdirs(period)
        if "_" in unit_dir.name
    ]


def computed_fingerprint(units: list[tuple[Path, dict]], zone: tzinfo | str) -> str:
    """The fingerprint ``import-chat --backfill-fingerprints`` would stamp, or "".

    Reconstructed from the opening bodies by segment number, exactly as the
    backfill does, and given up the same way: two units claiming one segment
    are two conversations or a copy, and a body that cannot be read leaves
    nothing to compute from.
    """
    # Imported here, not at the top: the chat importer imports the guard, and
    # the guard's plan imports this module.
    from email_to_disk.acquire.chat.importer import (
        conversation_fingerprint,
        opening_messages_from_units,
    )

    by_segment: dict[int, Path] = {}
    for unit_dir, metadata in units:
        segment = metadata.get("segment")
        if not isinstance(segment, int):
            continue
        if segment in by_segment:
            return ""
        by_segment[segment] = unit_dir
    opening = opening_messages_from_units(by_segment)
    return conversation_fingerprint(opening, zone) if opening else ""


def _chosen(plan: SourcePlan, group: ChatGroup, choice: PlatformChoice) -> tuple[str, str]:
    """The operator's platform, and what of the evidence it overrode."""
    why = f'{platform_name(choice.platform)}, by --platform "{choice.given}"'
    others = {platform: kinds for platform, kinds in group.evidence.items() if platform != choice.platform}
    if others:
        overridden = claims(others)
        why = f"{why}, overriding {overridden}"
        plan.overrides.append(
            f"  {group.conversation}#{group.effective[:SHORT_ID]}: "
            f'--platform "{choice.given}" overrode {overridden}.'
        )
    return choice.platform, why


def _hold(plan: SourcePlan, group: ChatGroup, why: str, *, record_entry: bool) -> None:
    """Root units into ``chat/<conversation>/``; units already under ``chat/`` stay."""
    archive = plan.archive_root
    tree = unsettled_chat_tree(group.conversation)
    arriving: list[str] = []
    staying = 0
    for unit_dir, _metadata in group.units:
        if not _at_root(unit_dir, archive):
            staying += 1
        elif place(plan, unit_dir, tree, why):
            arriving.append(relative(unit_dir, archive))
    if record_entry and (arriving or staying):
        plan.unsettled.append(
            UnsettledChat(
                tree=tree.as_posix(),
                conversation=group.conversation,
                short_id=group.effective[:SHORT_ID],
                units=len(arriving) + staying,
                arriving=tuple(sorted(arriving)),
                why=why,
            )
        )


def _match_exports(groups: list[ChatGroup], request: ChatRequest, zone: tzinfo | str) -> ExportScan:
    """Scan ``--exports`` and add each matching export's platform to its conversation."""
    declared = time_frame.zone_name(zone)
    recorded = set()
    for group in groups:
        for _unit_dir, metadata in group.units:
            name = str(metadata.get("source_zone") or "").strip()
            if name and name != declared:
                try:
                    time_frame.load_zone(name)
                except ValueError:
                    continue
                recorded.add(name)
    scan = scan_exports(
        request.exports,
        shown_root=request.exports_shown or str(request.exports),
        zones=[declared, *sorted(recorded)],
        filing_zone=zone,
        date_order=request.date_order,
    )
    for group in groups:
        for export in scan.matching(group.effective):
            merge(group.evidence, {export.platform: {EXPORTS}})
            scan.matched[export.shown] = f"{group.conversation}#{group.effective[:SHORT_ID]}"
    return scan


def _candidate(group: ChatGroup, archive: Path, zone: tzinfo | str) -> Candidate:
    starts = [time_frame.day_of(metadata.get("date"), zone) for _unit, metadata in group.units]
    ends = [
        time_frame.day_of(metadata.get("ended_at") or metadata.get("date"), zone)
        for _unit, metadata in group.units
    ]
    places = sorted(
        {
            ARCHIVE_ROOT if _at_root(unit_dir, archive) else relative(unit_dir.parent.parent, archive)
            for unit_dir, _metadata in group.units
        }
    )
    return Candidate(
        key=group.key,
        conversation=group.conversation,
        fingerprint=group.effective,
        first_day=min((day for day in starts if day), default=""),
        last_day=max((day for day in ends if day), default=""),
        units=len(group.units),
        where=" and ".join(places),
        evidence=claims(group.evidence) or "no evidence",
    )


def _filed_under(archive: Path, name: str) -> list[str]:
    """The platform trees that already hold a conversation directory of this name."""
    return [
        chat_tree(platform, name).as_posix()
        for platform in CHAT_PLATFORMS
        if (archive / chat_tree(platform, name)).is_dir()
    ]


def _grouped(units: list[tuple[Path, dict]]) -> list[ChatGroup]:
    groups: dict[tuple[str, str], ChatGroup] = {}
    for unit_dir, metadata in units:
        conversation = str(metadata.get("conversation") or "")
        fingerprint = str(metadata.get("conversation_fingerprint") or "")
        group = groups.setdefault(
            (conversation, fingerprint), ChatGroup(conversation=conversation, fingerprint=fingerprint)
        )
        group.units.append((unit_dir, metadata))
    return list(groups.values())


def _recorded(metadata: dict) -> str:
    return str(metadata.get("platform") or "").strip().casefold()


def _at_root(unit_dir: Path, archive: Path) -> bool:
    return unit_dir.parent.parent == archive


def _subdirs(directory: Path) -> list[Path]:
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return []
    return [entry for entry in entries if entry.is_dir() and not entry.name.startswith(".")]
