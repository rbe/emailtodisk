"""``corpus nest --exports DIR``: original chat exports, read to settle a platform.

Most chat units written before ``platform`` was recorded say nothing about the
messenger, and the exports they were imported from are gone from the paths
they recorded. If the operator still has them somewhere, this reads them: each
export ``read_conversation`` recognises names its platform by which parser
read it, and is matched to a conversation by its fingerprint - how the
conversation opens - **never by its name**, since the owner has used both
messengers and a name collides across them.

The fingerprint is computed exactly as ``import-chat`` computed the stored one:
the export read on the clock its phone showed, its opening minutes written on
the archive's declared zone. Which clock the phone showed is not in the export,
so every zone the units recorded as ``source_zone`` is tried, beside the
archive's own; a parse in the wrong zone only fails to match.

Read-only. Symlinks are never followed, hidden entries are skipped, the walk
stops at ``MAX_EXPORT_DEPTH`` directories down and after ``MAX_EXPORT_ENTRIES``
entries, and a ZIP is not opened. Nothing is written under DIR. What it passes
over is counted for the report, so a conversation left in ``chat/`` says why:
ZIPs, the folders below the depth limit, and Telegram JSON exports
(``result.json``), which no parser reads; Telegram is read from its HTML export.

The archive itself is never read as an export, though ``--exports ~`` holds
it: its root, every unit directory (one holding ``unit_metadata.json``) and
every ``message_body.txt`` are passed over. A body's ``[YYYY-MM-DD HH:MM]
Name:`` lines parse as a WhatsApp export whose fingerprint is the
conversation's own, so reading one would confirm any chat as WhatsApp.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import tzinfo
import os
from pathlib import Path
from typing import Iterable

from email_to_disk.archive.units import BODY_FILENAME, UNIT_METADATA_FILENAME

#: Directories below DIR the walk enters. An unzipped export sits a level or
#: two below wherever exports were collected (``Exports/WhatsApp/Anna/``).
MAX_EXPORT_DEPTH = 4
#: Entries (files and directories) the walk lists before it stops: enough for
#: a folder of exports with their media, few enough that ``--exports ~`` ends.
MAX_EXPORT_ENTRIES = 50_000
#: The file that shows an export of a whole account: what ``acquire.chat.signal_app``
#: and ``messages_app`` read.
ACCOUNT_FILES = {"main.jsonl": "a Signal export", "chat.db": "a copy of Messages"}


@dataclass(frozen=True)
class FoundExport:
    """One export the parsers recognised, named relative to DIR."""

    shown: str
    platform: str
    #: One per zone it was read in; the parse decides which matches.
    fingerprints: frozenset[str]


@dataclass
class ExportScan:
    #: DIR as the operator gave it, for the lines that name it.
    shown_root: str
    #: The zones every export was read in, the archive's first.
    zones: tuple[str, ...] = ()
    found: list[FoundExport] = field(default_factory=list)
    #: ``(export, why)`` for each one not read.
    skipped: list[tuple[str, str]] = field(default_factory=list)
    zips: int = 0
    #: Folders one level below ``depth_limit``, which the walk did not enter.
    too_deep: int = 0
    #: ``MAX_EXPORT_DEPTH`` as the walk applied it.
    depth_limit: int = 0
    #: Telegram JSON exports (a folder's ``result.json``); only the HTML export is read.
    telegram_json: list[str] = field(default_factory=list)
    #: Why the walk stopped early, or "".
    stopped: str = ""
    #: ``shown`` -> the conversation it was matched to, as ``NAME#<id>``.
    matched: dict[str, str] = field(default_factory=dict)

    def matching(self, fingerprint: str) -> list[FoundExport]:
        if not fingerprint:
            return []
        return [export for export in self.found if fingerprint in export.fingerprints]


def scan_exports(
    directory: Path,
    *,
    shown_root: str,
    zones: Iterable[str],
    filing_zone: tzinfo | str,
    date_order: str | None = None,
    archive_root: Path | None = None,
) -> ExportScan:
    """Every export under ``directory``, with its platform and fingerprints.

    A directory holding ``messages*.html`` is one Telegram export and is not
    entered further; otherwise its ``*_chat.txt`` files - or, without one, its
    ``*.txt`` files - are WhatsApp candidates, as ``read_conversation`` picks
    them, and its subdirectories are walked. A text file that parses to no
    message is not an export and is passed over without a line.

    ``archive_root`` and every unit directory are neither read nor entered,
    and no ``message_body.txt`` is read (see the module docstring).
    """
    scan = ExportScan(
        shown_root=shown_root,
        zones=tuple(dict.fromkeys(zones)),
        depth_limit=MAX_EXPORT_DEPTH,
    )
    queue: deque[tuple[Path, int]] = deque([(directory, 0)])
    listed = 0
    while queue:
        folder, depth = queue.popleft()
        if archive_root is not None and _same(folder, archive_root):
            scan.skipped.append(
                (
                    _shown(folder, directory),
                    "is the archive itself, which nest never reads as an export.",
                )
            )
            continue
        try:
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda entry: entry.name)
        except OSError as error:
            scan.skipped.append(
                (_shown(folder, directory), f"could not be listed ({error.strerror}).")
            )
            continue
        listed += len(entries)
        if listed > MAX_EXPORT_ENTRIES:
            scan.stopped = (
                f"Stopped after listing {MAX_EXPORT_ENTRIES} entries; exports past "
                f"that point were not read. Point --exports at the folder that holds them."
            )
            break
        if any(entry.name == UNIT_METADATA_FILENAME for entry in entries):
            continue
        visible = [entry for entry in entries if not entry.name.startswith(".")]
        files = [
            entry
            for entry in visible
            if entry.is_file(follow_symlinks=False) and entry.name != BODY_FILENAME
        ]
        scan.zips += sum(1 for entry in files if entry.name.lower().endswith(".zip"))
        account = next(
            (ACCOUNT_FILES[e.name] for e in files if e.name in ACCOUNT_FILES), ""
        )
        if account:
            # Its units record their messenger, so nest has nothing to settle with
            # it. A text file that somebody sent lies in there, and is no export.
            scan.skipped.append(
                (
                    _shown(folder, directory),
                    f"is {account}, which settles no chat.",
                )
            )
            continue
        pages = [entry for entry in visible if _is_page(entry.name)]
        if not pages and any(_is_telegram_json(entry) for entry in files):
            scan.telegram_json.append(_shown(folder, directory))
        if pages:
            if any(entry.is_symlink() for entry in pages):
                scan.skipped.append(
                    (
                        _shown(folder, directory),
                        "holds a symlinked page, and nest follows no symlink.",
                    )
                )
            else:
                _read(scan, folder, directory, filing_zone, date_order)
            continue
        chats = [entry for entry in files if entry.name.endswith("_chat.txt")]
        for entry in chats or [
            entry for entry in files if entry.name.lower().endswith(".txt")
        ]:
            _read(scan, Path(entry.path), directory, filing_zone, date_order)
        below = [
            Path(entry.path) for entry in visible if entry.is_dir(follow_symlinks=False)
        ]
        if depth < MAX_EXPORT_DEPTH:
            queue.extend((path, depth + 1) for path in below)
        else:
            scan.too_deep += len(below)
    return scan


#: How much of a ``result.json`` is read to tell Telegram's JSON export from any other.
_JSON_HEAD = 4096


def _is_telegram_json(entry: os.DirEntry) -> bool:
    """``result.json`` as Telegram Desktop writes it: an object whose opening keys
    are a chat's (``"name"``, ``"type"``, ``"id"``, then ``"messages"``) or a whole
    account's (``"about"``, ... ``"chats"``). Read only as far as its head."""
    if entry.name != "result.json":
        return False
    try:
        with open(entry.path, "rb") as handle:
            head = handle.read(_JSON_HEAD).decode("utf-8", errors="replace")
    except OSError:
        return False
    if not head.lstrip("﻿ \t\r\n").startswith("{"):
        return False
    return (
        '"messages"' in head
        or '"chats"' in head
        or ('"type"' in head and '"id"' in head)
        or ('"about"' in head and "Telegram" in head)
    )


def _read(
    scan: ExportScan,
    source: Path,
    directory: Path,
    filing_zone: tzinfo | str,
    date_order: str | None,
) -> None:
    """Parse one export in each zone and keep its fingerprints, or say why not."""
    # Imported here, not at the top: the chat importer imports the guard, and
    # the guard's plan imports this module.
    from email_to_disk.acquire.chat.importer import (
        conversation_fingerprint,
        read_conversation,
    )
    from email_to_disk.acquire.chat.whatsapp import DateOrderError

    shown = _shown(source, directory)
    platform = ""
    fingerprints: set[str] = set()
    for zone in scan.zones:
        try:
            conversation = read_conversation(source, date_order=date_order, zone=zone)
        except DateOrderError as refused:
            scan.skipped.append((shown, f"its dates cannot be read: {refused}"))
            return
        except (OSError, ValueError) as error:
            scan.skipped.append((shown, f"could not be read ({error})."))
            return
        if conversation is None or not conversation.messages:
            return
        platform = conversation.platform
        fingerprints.add(conversation_fingerprint(conversation.messages, filing_zone))
    if platform:
        scan.found.append(FoundExport(shown, platform, frozenset(fingerprints)))


def read_export(
    source: Path, *, zone: str, filing_zone: tzinfo | str, date_order: str | None = None
) -> tuple[str, str] | None:
    """``(platform, fingerprint)`` of the export at ``source`` read on ``zone``'s clock.

    None when nothing there parses to a message, or it cannot be read: the
    export a unit recorded as its ``source_path`` either is the conversation
    or says nothing.
    """
    # Imported here, not at the top: the chat importer imports the guard, and
    # the guard's plan imports this module.
    from email_to_disk.acquire.chat.importer import (
        conversation_fingerprint,
        read_conversation,
    )

    try:
        conversation = read_conversation(source, date_order=date_order, zone=zone)
    except (OSError, ValueError):
        # DateOrderError is a ValueError: an export whose day/month order is
        # not stated says nothing here, as --exports names it skipped.
        return None
    if conversation is None or not conversation.messages:
        return None
    return conversation.platform, conversation_fingerprint(
        conversation.messages, filing_zone
    )


def _same(folder: Path, archive_root: Path) -> bool:
    """One directory by identity, not spelling: case-folding and NFD file systems included."""
    try:
        return os.path.samefile(folder, archive_root)
    except OSError:
        return False


def _is_page(name: str) -> bool:
    """``messages*.html``, the pages ``read_conversation`` takes for a Telegram export."""
    return name.startswith("messages") and name.endswith(".html")


def _shown(path: Path, directory: Path) -> str:
    """Relative to DIR, ``/``-separated; DIR itself is ``.``."""
    try:
        return path.relative_to(directory).as_posix()
    except ValueError:
        return path.name
