"""The chat-specific lines of ``corpus nest``'s report.

What ``--exports`` read, which units get their platform recorded, what
``chat/`` holds and why, and how to settle it. ``nest.format_run`` places them
among the mail and per-tree lines. Every path is archive-relative, or relative
to the ``--exports`` directory as the operator typed it.
"""

from __future__ import annotations

from pathlib import PurePath
from typing import TYPE_CHECKING

from email_to_disk.archive.chat_evidence import platform_name
from email_to_disk.archive.chat_exports import ExportScan
from email_to_disk.archive.nest_plan import SourcePlan

if TYPE_CHECKING:
    from email_to_disk.archive.nest import NestRun


def exports_lines(scan: ExportScan | None, *, asked: bool) -> list[str]:
    """What ``--exports`` found, what it matched, and what it did not read."""
    if not asked:
        return []
    if scan is None:
        return [
            "--exports was not read: no chat at the archive root or under chat/ is "
            "waiting for its platform."
        ]
    counts: dict[str, int] = {}
    for export in scan.found:
        counts[export.platform] = counts.get(export.platform, 0) + 1
    kinds = ", ".join(
        f"{count} {platform_name(platform)}"
        for platform, count in sorted(counts.items())
    )
    lines = [
        f"Read {len(scan.found)} export(s) under {scan.shown_root}"
        + (f" ({kinds})" if kinds else "")
        + f"; {len(scan.matched)} matched a conversation by its fingerprint, none by its name."
    ]
    declared, *recorded = scan.zones
    zones = f"  Each was read on the clock of {declared}, the archive's time zone"
    if recorded:
        zones += f", and of {', '.join(recorded)}, which the units recorded as their export's"
    lines.append(zones + ".")
    for export in scan.found:
        if export.shown in scan.matched:
            lines.append(
                f"  matched: {export.shown} ({platform_name(export.platform)}) is "
                f"{scan.matched[export.shown]}"
            )
    unmatched = len(scan.found) - len(scan.matched)
    if unmatched:
        lines.append(
            f"  {unmatched} export(s) matched no conversation waiting for its platform."
        )
    for shown, why in scan.skipped:
        lines.append(f"  Skipped {shown}: {why}")
    if scan.zips:
        lines.append(
            f"  {scan.zips} ZIP file(s) under it were not opened: nest reads unzipped "
            "exports only."
        )
    if scan.telegram_json:
        lines.append(
            f"  {len(scan.telegram_json)} Telegram JSON export(s) are not read: nest reads "
            "Telegram's HTML export (messages.html). Export the chat again as HTML and "
            "put it under --exports."
        )
        for shown in scan.telegram_json:
            lines.append(f"    {shown}")
    if scan.too_deep:
        lines.append(
            f"  {scan.too_deep} folder(s) below the depth limit were not entered: the walk "
            f"enters at most {scan.depth_limit} directories below {scan.shown_root}. Point "
            "--exports at a folder nearer the exports."
        )
    if scan.stopped:
        lines.append(f"  {scan.stopped}")
    return lines


def recording_lines(
    sources: SourcePlan, recorded: list[str], *, dry_run: bool
) -> list[str]:
    """Which units get ``platform`` written into their metadata, per tree."""
    if dry_run:
        trees = [item.tree for item in sources.moves if item.record]
        if not trees:
            return []
        lines = [
            f'Would record "platform" in {len(trees)} unit(s)\' unit_metadata.json, '
            "so the decision is on record:"
        ]
    else:
        trees = ["/".join(PurePath(path).parts[:2]) for path in recorded]
        if not trees:
            return []
        lines = [f'Recorded "platform" in {len(trees)} unit(s)\' unit_metadata.json:']
    for tree in sorted(set(trees)):
        lines.append(f"  {tree}/  {trees.count(tree)} unit(s)")
    return lines


def chat_lines(run: NestRun, *, dry_run: bool, shown_moves: int) -> list[str]:
    """Each conversation ``chat/`` holds, why, and what moves in from the root."""
    sources = run.sources
    if not sources.unsettled:
        return []
    new_path = {
        item.move.old: item.move.new for item in sources.moves if item.into_chat
    }
    moved = {move.old for move in run.moved}
    arriving = sum(len(entry.arriving) for entry in sources.unsettled)
    if dry_run:
        lines = [
            f"chat/ would hold {len(sources.unsettled)} conversation(s) whose platform "
            f"nothing settles; {arriving} unit(s) would move in from the archive root:"
        ]
    else:
        arrived = sum(
            1 for entry in sources.unsettled for old in entry.arriving if old in moved
        )
        lines = [
            f"chat/ holds {len(sources.unsettled)} conversation(s) whose platform nothing "
            f"settles; {arrived} unit(s) moved in from the archive root:"
        ]
    shown = 0
    for entry in sources.unsettled:
        ident = f"#{entry.short_id}" if entry.short_id else ""
        units = entry.units
        if not dry_run:
            units -= sum(1 for old in entry.arriving if old not in moved)
        lines.append(f"  {entry.tree}/  {entry.conversation}{ident}  {units} unit(s)")
        lines.append(f"    {entry.why}")
        if dry_run:
            for old in entry.arriving:
                if shown >= shown_moves:
                    break
                lines.append(f"    {old} -> {new_path[old]}")
                shown += 1
    if dry_run and arriving > shown:
        lines.append(f"  ... and {arriving - shown} more unit(s)")
    return lines


def hint_lines(sources: SourcePlan) -> list[str]:
    """How the owner settles what ``chat/`` holds, when it holds anything.

    ``import-chat`` only adds the platform it records to the evidence, so for
    a conversation whose evidence already disagrees the next nest still keeps
    it; that one is pointed at ``--platform``, the only thing that overrides.
    """
    if not sources.unsettled:
        return []
    lines = [
        "chat/ holds conversations whose platform is not settled. To settle one:",
        "  corpus nest --exports DIR                     reads the original exports under "
        "DIR and matches them by fingerprint, never by name",
        '  corpus nest --platform "NAME=whatsapp"        or =telegram; '
        '"NAME#<id>=..." picks one of two conversations sharing NAME',
        "  corpus import-chat --refresh --from <export>  records the platform from the "
        "export; the next nest moves it when none of its other evidence disagrees",
    ]
    disputed = [entry for entry in sources.unsettled if entry.disputed]
    if disputed:
        lines.append(
            "  Evidence already disagrees for these; importing records one more claim and "
            "settles nothing, so only --platform moves them:"
        )
        for entry in disputed:
            ident = f"#{entry.short_id}" if entry.short_id else ""
            lines.append(
                f'    corpus nest --platform "{entry.conversation}{ident}=..."'
            )
    return lines
