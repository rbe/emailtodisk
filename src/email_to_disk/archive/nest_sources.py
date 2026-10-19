"""The source half of ``corpus nest``: chat, files and web units out of the archive root.

``archive.layout`` gives every import kind a tree of its own
(``whatsapp/<conversation>/``, ``telegram/<chat>/``, ``files/<source>/``,
``web/<host>/``). An archive written before that holds those units in dated
folders at the root, beside each other and beside any mail the old IMAP rule
wrote there. This plan says where each one goes, from what the unit records
and never from a guess:

- mail belongs to the mail plan (``nest_mail``), which is unchanged;
- a chat unit goes to its conversation's tree, on the platform every piece of
  evidence for that conversation names;
- an imported document goes to ``web/<host>/`` when it records the URL it was
  fetched from, otherwise to ``files/<the directory it was imported from>/``.

Anything the plan cannot settle - a conversation whose evidence disagrees or
says nothing, a unit that records no conversation or no kind an import
writes, a destination that already exists - is named and stays where it is.

Only the root's period folders and their units' ``unit_metadata.json`` are
read, plus whether a chat export still sits at the absolute path it recorded:
every import's guard runs this plan, so it must never walk the archive.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePath

from email_to_disk.archive.display import shown_path
from email_to_disk.archive.layout import (
    CHAT_PLATFORMS,
    TELEGRAM,
    WHATSAPP,
    chat_tree,
    files_tree,
    web_tree,
)
from email_to_disk.archive.reorganize import _PERIOD_DIR, Move
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import UnitKind

ARCHIVE_ROOT = "the archive root"

_WHY_NO_CONVERSATION = (
    "Chat that records no conversation, so there is no conversation directory "
    "to file it under."
)
_WHY_NO_PLATFORM = (
    "Chat whose units record no platform and no message ids, and whose export "
    "is not at the absolute source path it recorded, so nothing says whether it "
    "is WhatsApp or Telegram. If the export still exists, put it back at that "
    "path and run nest again."
)
_HOW_KNOWN = {
    "platform": "the platform it records",
    "ids": "its message ids",
    "no ids": "its units carrying no message ids",
    "export": "the export at its source path",
}


@dataclass(frozen=True)
class SourceMove:
    """One unit from ``<period>/<unit>`` at the root into the tree it belongs in."""

    move: Move
    #: Archive-relative, ``/``-separated: ``whatsapp/Anna-Müller``.
    tree: str
    #: What decided the tree, said without an absolute path.
    why: str


@dataclass(frozen=True)
class NamedUnits:
    """Units this plan will not move, and why. They stay where they are."""

    #: Archive-relative, ``/``-separated.
    units: tuple[str, ...]
    why: str


@dataclass
class SourcePlan:
    #: What every path in this plan is relative to.
    archive_root: Path
    moves: list[SourceMove] = field(default_factory=list)
    named: list[NamedUnits] = field(default_factory=list)

    def by_tree(self) -> dict[str, list[SourceMove]]:
        """Moves grouped by destination tree, trees in name order."""
        grouped: dict[str, list[SourceMove]] = {}
        for item in sorted(self.moves, key=lambda item: (item.tree, item.move.old)):
            grouped.setdefault(item.tree, []).append(item)
        return grouped


def shown_place(path: str | Path, archive_root: str | Path) -> str:
    """``shown_path``, except the root itself is "the archive root" rather than ``.``."""
    shown = shown_path(path, archive_root)
    return ARCHIVE_ROOT if shown == "." else shown


# ── Which kind a unit is ───────────────────────────────────────────────────


def classify_unit(unit_dir: Path, archive_root: Path | None = None) -> str:
    """``\"mail\"``, ``\"chat\"``, ``\"document\"`` or ``\"not mail\"``.

    ``archive_root`` is what a warning about unreadable metadata is relative to.
    """
    metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root) or {}
    return classify_metadata(unit_dir, metadata)


def classify_metadata(unit_dir: Path, metadata: dict) -> str:
    """What a unit is by what it records, for a caller that has read its metadata.

    A recorded ``kind`` of chat or document wins even if ``email.eml`` is
    present: that file is how mail is recognised, not how what acquisition
    wrote is overridden. Absent kind plus a UID (or an ``email.eml``) is
    pre-kind mail. Anything else is left and reported, never guessed.
    """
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


# ── The plan ───────────────────────────────────────────────────────────────


def plan_sources(archive_root: str | Path) -> SourcePlan:
    """Where every non-mail unit at the archive root belongs. Reads; never moves."""
    archive = Path(archive_root).resolve()
    plan = SourcePlan(archive_root=archive)
    conversations: dict[tuple[str, str], list[tuple[Path, dict]]] = {}
    for unit_dir in root_units(archive):
        metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive) or {}
        kind = classify_metadata(unit_dir, metadata)
        if kind == "mail":
            continue
        if kind == "chat":
            key = (
                str(metadata.get("conversation") or ""),
                str(metadata.get("conversation_fingerprint") or ""),
            )
            conversations.setdefault(key, []).append((unit_dir, metadata))
        elif kind == "document":
            tree, why = _document_tree(metadata)
            _place(plan, unit_dir, tree, why)
        else:
            plan.named.append(NamedUnits((_relative(unit_dir),), _why_not_a_source(metadata)))

    for (conversation, _fingerprint), units in sorted(conversations.items()):
        if not conversation.strip():
            plan.named.append(NamedUnits(_relatives(units), _WHY_NO_CONVERSATION))
            continue
        platform, why = chat_platform([metadata for _unit_dir, metadata in units])
        if platform is None:
            plan.named.append(NamedUnits(_relatives(units), why))
            continue
        tree = chat_tree(platform, conversation)
        for unit_dir, _metadata in units:
            _place(plan, unit_dir, tree, why)
    plan.named.sort(key=lambda group: group.units)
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
    """The one platform every piece of evidence for a conversation names, and how.

    Three kinds of evidence, all of which must agree:

    - a recorded ``platform``;
    - ``message_id``: Telegram states an id for every message, so its bursts
      carry ``chat:<key>:<anchor>``; WhatsApp states none, so its bursts carry
      an empty one. A unit with no ``message_id`` at all was written before
      units recorded it (wave 19), and says nothing either way;
    - the export at the recorded ``source_path``, if it is still there and the
      path is absolute: the shape ``read_conversation`` recognises.

    Returns ``(None, why)`` when the evidence disagrees or there is none.
    """
    found: dict[str, set[str]] = {}
    probed: dict[str, str | None] = {}
    for metadata in units:
        recorded = str(metadata.get("platform") or "").strip().casefold()
        if recorded:
            found.setdefault(recorded, set()).add("platform")
        if "message_id" in metadata:
            if str(metadata.get("message_id") or "").strip():
                found.setdefault(TELEGRAM, set()).add("ids")
            else:
                found.setdefault(WHATSAPP, set()).add("no ids")
        source = str(metadata.get("source_path") or "").strip()
        if source and PurePath(source).is_absolute():
            if source not in probed:
                probed[source] = export_platform(Path(source))
            if probed[source]:
                found.setdefault(probed[source], set()).add("export")

    if not found:
        return None, _WHY_NO_PLATFORM
    unknown = sorted(platform for platform in found if platform not in CHAT_PLATFORMS)
    if unknown:
        return None, (
            f"Chat that records platform {', '.join(map(repr, unknown))}, which is "
            "neither WhatsApp nor Telegram, so it has no tree to go to."
        )
    if len(found) == 1:
        platform, how = next(iter(found.items()))
        return platform, f"{_platform_name(platform)}, by {_how(how)}"
    claims = "; ".join(
        f"{_platform_name(platform)} by {_how(how)}" for platform, how in sorted(found.items())
    )
    return None, f"Chat whose evidence disagrees ({claims}), so nothing is moved on a guess."


def export_platform(source: Path) -> str | None:
    """What a chat export still on disk is, by the shape ``read_conversation`` reads.

    A ``.txt`` file, or a directory holding one, is WhatsApp; a directory of
    ``messages*.html`` is Telegram and wins over a stray text file beside it,
    as it does on import. Anything else, or nothing there, says nothing.
    """
    try:
        if source.is_file():
            return WHATSAPP if source.suffix.lower() == ".txt" else None
        if source.is_dir():
            if any(source.glob("messages*.html")):
                return TELEGRAM
            if any(source.glob("*.txt")):
                return WHATSAPP
    except OSError:
        return None
    return None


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


def _place(plan: SourcePlan, unit_dir: Path, tree: Path, why: str) -> None:
    """Plan one move, or name the unit if its destination is already taken."""
    old = PurePath(unit_dir.parent.name, unit_dir.name)
    new = PurePath(tree, old)
    if (plan.archive_root / new).exists():
        plan.named.append(
            NamedUnits((old.as_posix(),), f"{new.as_posix()} already exists, so it stays.")
        )
        return
    plan.moves.append(
        SourceMove(Move(old=old.as_posix(), new=new.as_posix()), tree.as_posix(), why)
    )


def _why_not_a_source(metadata: dict) -> str:
    kind = str(metadata.get("kind") or "").strip()
    if kind:
        return f"It records kind {kind!r}, which no import writes, so nothing says which tree it belongs in."
    return (
        "It records no kind, and holds no email.eml or uid that would make it "
        "mail, so nothing says which tree it belongs in."
    )


def _platform_name(platform: str) -> str:
    return {WHATSAPP: "WhatsApp", TELEGRAM: "Telegram"}.get(platform, repr(platform))


def _how(how: set[str]) -> str:
    said = [_HOW_KNOWN[item] for item in sorted(how)]
    return said[0] if len(said) == 1 else f"{', '.join(said[:-1])} and {said[-1]}"


def _relative(unit_dir: Path) -> str:
    return PurePath(unit_dir.parent.name, unit_dir.name).as_posix()


def _relatives(units: list[tuple[Path, dict]]) -> tuple[str, ...]:
    return tuple(_relative(unit_dir) for unit_dir, _metadata in units)


def _subdirs(directory: Path) -> list[Path]:
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return []
    return [entry for entry in entries if entry.is_dir() and not entry.name.startswith(".")]


# ── What a line says ───────────────────────────────────────────────────────


def describe_moves(plan: SourcePlan) -> list[str]:
    """A refusal's lines: how many units each tree is still waiting for."""
    lines = [
        "  Chat, files and web units still sit in dated folders at the archive "
        "root; each belongs in its own tree:"
    ]
    for tree, items in plan.by_tree().items():
        lines.append(f"    {tree}/: {len(items)} unit(s)")
    return lines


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
