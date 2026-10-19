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
entries, and a ZIP is not opened. Nothing is written under DIR.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import tzinfo
import os
from pathlib import Path
from typing import Iterable

#: Directories below DIR the walk enters. An unzipped export sits a level or
#: two below wherever exports were collected (``Exports/WhatsApp/Anna/``).
MAX_EXPORT_DEPTH = 4
#: Entries (files and directories) the walk lists before it stops: enough for
#: a folder of exports with their media, few enough that ``--exports ~`` ends.
MAX_EXPORT_ENTRIES = 50_000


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
) -> ExportScan:
    """Every export under ``directory``, with its platform and fingerprints.

    A directory holding ``messages*.html`` is one Telegram export and is not
    entered further; otherwise its ``*_chat.txt`` files - or, without one, its
    ``*.txt`` files - are WhatsApp candidates, as ``read_conversation`` picks
    them, and its subdirectories are walked. A text file that parses to no
    message is not an export and is passed over without a line.
    """
    scan = ExportScan(shown_root=shown_root, zones=tuple(dict.fromkeys(zones)))
    queue: deque[tuple[Path, int]] = deque([(directory, 0)])
    listed = 0
    while queue:
        folder, depth = queue.popleft()
        try:
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda entry: entry.name)
        except OSError as error:
            scan.skipped.append((_shown(folder, directory), f"could not be listed ({error.strerror})."))
            continue
        listed += len(entries)
        if listed > MAX_EXPORT_ENTRIES:
            scan.stopped = (
                f"Stopped after listing {MAX_EXPORT_ENTRIES} entries; exports past "
                f"that point were not read. Point --exports at the folder that holds them."
            )
            break
        visible = [entry for entry in entries if not entry.name.startswith(".")]
        files = [entry for entry in visible if entry.is_file(follow_symlinks=False)]
        scan.zips += sum(1 for entry in files if entry.name.lower().endswith(".zip"))
        pages = [entry for entry in visible if _is_page(entry.name)]
        if pages:
            if any(entry.is_symlink() for entry in pages):
                scan.skipped.append(
                    (_shown(folder, directory), "holds a symlinked page, and nest follows no symlink.")
                )
            else:
                _read(scan, folder, directory, filing_zone, date_order)
            continue
        chats = [entry for entry in files if entry.name.endswith("_chat.txt")]
        for entry in chats or [entry for entry in files if entry.name.lower().endswith(".txt")]:
            _read(scan, Path(entry.path), directory, filing_zone, date_order)
        if depth < MAX_EXPORT_DEPTH:
            queue.extend(
                (Path(entry.path), depth + 1)
                for entry in visible
                if entry.is_dir(follow_symlinks=False)
            )
    return scan


def _read(
    scan: ExportScan, source: Path, directory: Path, filing_zone: tzinfo | str, date_order: str | None
) -> None:
    """Parse one export in each zone and keep its fingerprints, or say why not."""
    # Imported here, not at the top: the chat importer imports the guard, and
    # the guard's plan imports this module.
    from email_to_disk.acquire.chat.importer import conversation_fingerprint, read_conversation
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


def _is_page(name: str) -> bool:
    """``messages*.html``, the pages ``read_conversation`` takes for a Telegram export."""
    return name.startswith("messages") and name.endswith(".html")


def _shown(path: Path, directory: Path) -> str:
    """Relative to DIR, ``/``-separated; DIR itself is ``.``."""
    try:
        return path.relative_to(directory).as_posix()
    except ValueError:
        return path.name
