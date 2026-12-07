"""The source half of ``corpus nest``: chat, files and web units into their trees.

``archive.layout`` gives every import kind a tree of its own
(``whatsapp/<conversation>/``, ``telegram/<chat>/``, ``files/<source>/``,
``web/<host>/``). An archive written before that holds those units in dated
folders at the root, beside each other and beside any mail the old IMAP rule
wrote there. This plan says where each one goes, from what the unit records
and never from a guess:

- mail belongs to the mail plan (``nest_mail``), which is unchanged;
- an imported document goes to ``web/<host>/`` when it records the URL it was
  fetched from, otherwise to ``files/<the directory it was imported from>/``;
- a chat unit goes to its conversation's platform tree when the evidence
  settles it, and to ``chat/<conversation>/`` when it does not
  (``nest_chat``); a conversation already under ``chat/`` moves on once
  something settles it.

What the plan cannot place - a unit that records no conversation or no kind an
import writes, a destination that already exists - is named and stays where it
is.

Only the root's period folders, ``chat/``, and their units are read, plus the
chat export still at the absolute path a unit recorded - in the guard, only
for a conversation it could find pending: every import's guard runs this plan,
so it must never walk the archive.
"""

from __future__ import annotations

from datetime import tzinfo
from pathlib import Path, PurePath

from email_to_disk.archive import time_frame
from email_to_disk.archive.chat_evidence import merge, settle, unit_evidence
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.layout import CHAT, files_tree, web_tree
from email_to_disk.archive.nest_chat import ChatRequest, plan_chats
from email_to_disk.archive.nest_plan import (
    ARCHIVE_ROOT,
    NamedUnits,
    SourceMove,
    SourcePlan,
    UnsettledChat,
    place,
    relative,
)
from email_to_disk.archive.reorganize import _PERIOD_DIR
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.unit_kinds import traits_of
from email_to_disk.archive.units import (
    EML_FILENAME,
    UnitKind,
    UnitMetadata,
)

__all__ = [
    "ARCHIVE_ROOT",
    "ChatRequest",
    "NamedUnits",
    "SourceMove",
    "SourcePlan",
    "UnsettledChat",
    "chat_platform",
    "classify_metadata",
    "classify_unit",
    "describe_moves",
    "describe_named",
    "plan_sources",
    "root_units",
    "shown_place",
]


def shown_place(path: str | Path, archive_root: str | Path) -> str:
    """``shown_path``, except the root itself is "the archive root" rather than ``.``."""
    shown = shown_path(path, archive_root)
    return ARCHIVE_ROOT if shown == "." else shown


# ── Which kind a unit is ───────────────────────────────────────────────────


def classify_unit(unit_dir: Path, archive_root: Path | None = None) -> str:
    """``\"mail\"``, ``\"chat\"``, ``\"document\"`` or ``\"not mail\"``.

    ``archive_root`` is what a warning about unreadable metadata is relative to.
    """
    metadata = (
        ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root) or {}
    )
    return classify_metadata(unit_dir, metadata)


def classify_metadata(unit_dir: Path, metadata: dict) -> str:
    """What a unit is by what it records, for a caller that has read its metadata.

    A recorded ``kind`` of chat, document or webpage wins even if
    ``email.eml`` is present: that file is how mail is recognised, not how
    what acquisition wrote is overridden. A web page goes where a document
    goes: its ``source_url`` names its tree. Absent kind plus a UID (or an
    ``email.eml``) is pre-kind mail. Anything else is left and reported,
    never guessed.
    """
    unit = UnitMetadata.from_dict(metadata)
    if unit.kind_recorded and unit.kind is UnitKind.CHAT:
        return "chat"
    if unit.kind_recorded and traits_of(unit.kind).whole_files:
        return "document"
    if (unit_dir / EML_FILENAME).is_file():
        return "mail"
    if unit.kind_recorded:
        return "mail"
    if not str(metadata.get("kind") or "").strip() and "uid" in metadata:
        return "mail"
    return "not mail"


# ── The plan ───────────────────────────────────────────────────────────────


def plan_sources(
    archive_root: str | Path,
    *,
    zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE,
    request: ChatRequest | None = None,
    guard: bool = False,
) -> SourcePlan:
    """Where every non-mail unit at the root, and every chat under ``chat/``, belongs.

    Reads; never moves. ``zone`` is the archive's declared zone, which a
    fingerprint is computed in. ``request`` carries ``--exports`` and
    ``--platform``; a ``--platform`` nest cannot act on raises
    ``PlatformRefused`` here, before anything moves. ``guard`` asks only
    whether a move is pending (``refuse_until_nested``), and reads no more
    than that needs.
    """
    archive = Path(archive_root).resolve()
    plan = SourcePlan(archive_root=archive)
    chats: list[tuple[Path, dict]] = []
    for unit_dir in root_units(archive):
        metadata = (
            ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive) or {}
        )
        kind = classify_metadata(unit_dir, metadata)
        if kind == "mail":
            continue
        if kind == "chat":
            chats.append((unit_dir, metadata))
        elif kind == "document":
            tree, why = _document_tree(metadata)
            place(plan, unit_dir, tree, why)
        else:
            plan.named.append(
                NamedUnits((relative(unit_dir, archive),), _why_not_a_source(metadata))
            )
    plan_chats(plan, chats, zone=zone, request=request, guard=guard)
    plan.named.sort(key=lambda group: group.units)
    plan.unsettled.sort(key=lambda entry: (entry.tree, entry.short_id))
    return plan


def root_units(archive: Path) -> list[Path]:
    """``<period>/<unit>`` directly under the archive root: where older imports filed.

    A unit folder is one whose name carries ``_``, the rule ``iter_unit_dirs``
    walks by; hidden holding areas are never units.
    """
    return [
        unit_dir
        for period in _subdirs(archive)
        if _PERIOD_DIR.fullmatch(period.name)
        for unit_dir in _subdirs(period)
        if "_" in unit_dir.name
    ]


def chat_platform(units: list[dict]) -> tuple[str | None, str]:
    """What the metadata of a conversation's units settles, without reading a body.

    The rule ``nest`` applies, given only metadata: every piece of evidence
    (``chat_evidence``) must name one platform. Returns ``(None, why)`` when it
    disagrees or there is none. The export at ``source_path`` is not read:
    it counts only when its fingerprint is the conversation's, which takes
    the bodies.
    """
    found: dict[str, set[str]] = {}
    for metadata in units:
        merge(found, unit_evidence(metadata, None))
    return settle(found)


def _document_tree(metadata: dict) -> tuple[Path, str]:
    """``web/<host>`` for a fetched page, else ``files/<the directory imported from>``."""
    url = str(metadata.get("source_url") or "").strip()
    if url:
        tree = web_tree(url)
        return tree, f"fetched from {tree.name}"
    source = str(metadata.get("source_path") or "").strip()
    name = PurePath(source).parent.name if source else ""
    tree = files_tree(name)
    if not name:
        return tree, "imported with no source directory recorded"
    return tree, f"imported from a directory named {tree.name}"


def _why_not_a_source(metadata: dict) -> str:
    kind = str(metadata.get("kind") or "").strip()
    if kind:
        return f"It records kind {kind!r}, which no import writes, so nothing says which tree it belongs in."
    return (
        "It records no kind, and holds no email.eml or uid that would make it "
        "mail, so nothing says which tree it belongs in."
    )


def _subdirs(directory: Path) -> list[Path]:
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return []
    return [
        entry for entry in entries if entry.is_dir() and not entry.name.startswith(".")
    ]


# ── What a line says ───────────────────────────────────────────────────────


def describe_moves(plan: SourcePlan) -> list[str]:
    """A refusal's lines: how many units each tree is still waiting for, and from where."""
    lines: list[str] = []
    from_chat = [item for item in plan.moves if item.move.old.startswith(f"{CHAT}/")]
    from_root = [
        item for item in plan.moves if not item.move.old.startswith(f"{CHAT}/")
    ]
    if from_root:
        lines.append(
            "  Chat, files and web units still sit in dated folders at the archive "
            "root; each belongs in its own tree:"
        )
        lines.extend(_per_tree(from_root))
    if from_chat:
        lines.append(
            "  Chats under chat/ now record their platform; each belongs in that "
            "platform's tree:"
        )
        lines.extend(_per_tree(from_chat))
    return lines


def _per_tree(items: list[SourceMove]) -> list[str]:
    counts: dict[str, int] = {}
    for item in items:
        counts[item.tree] = counts.get(item.tree, 0) + 1
    return [f"    {tree}/: {count} unit(s)" for tree, count in sorted(counts.items())]


def describe_named(plan: SourcePlan, *, limit: int = 5) -> list[str]:
    """Each group the plan will not move: its units (up to ``limit``) and why."""
    if not plan.named:
        return []
    count = sum(len(group.units) for group in plan.named)
    lines = [f"Named, not moved ({count} unit(s); they stay where they are):"]
    for group in plan.named:
        for unit in group.units[:limit]:
            lines.append(f"  {unit}")
        if len(group.units) > limit:
            lines.append(f"  ... and {len(group.units) - limit} more")
        lines.append(f"    {group.why}")
    return lines
