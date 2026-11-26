"""``corpus nest`` - every import kind into its own tree, in one run.

Two plans, one command, because the owner chose one migration and imports that
refuse until it has run:

- the mail plan (``nest_mail``): IMAP mail into ``<account>/<folder>/``,
  unchanged from ``nest-mail``, which stays as this command's alias;
- the source plan (``nest_sources``): chat, files and web units from dated
  folders at the archive root into ``whatsapp/``, ``telegram/``, ``files/``
  and ``web/``, a chat whose platform nothing settles into ``chat/``, and a
  conversation under ``chat/`` on to its platform once something settles it.

The source plan is made first, because a ``--platform`` it cannot act on is
refused before anything moves. Mail then runs first, so its store-collision
refusal still stops the run before any unit moves. A chat moved into a
platform's tree on anything but the platform its units record gets that
platform written into its metadata. The index and the timeline are rebuilt
once, after both. No IMAP, no model.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import json
from pathlib import Path, PurePath
from typing import Sequence

from email_to_disk.archive import move_journal
from email_to_disk.archive.layout import CHAT
from email_to_disk.archive.nest_mail import (
    MAIL_IN_PLACE,
    MAIL_UNRESOLVED_REFUSES,
    NestStats,
    describe_unresolved,
    mail_move_lines,
    nest_mail_archive,
    rebuild_derived,
)
from email_to_disk.archive.nest_platform import parse_choices
from email_to_disk.archive.nest_report import (
    chat_lines,
    exports_lines,
    hint_lines,
    recording_lines,
)
from email_to_disk.archive.nest_sources import (
    ChatRequest,
    SourceMove,
    SourcePlan,
    describe_named,
    plan_sources,
    shown_place,
)
from email_to_disk.archive.reorganize import (
    Move,
    ReorganizePlan,
    apply_moves,
    rewrite_reanalyze_paths,
    rewrite_relation_keys,
)
from email_to_disk.archive.storage import ArchiveStorage, atomic_write_text
from email_to_disk.settings import PipelineSettings

#: Unit moves a dry run lists one by one before it only counts.
_SHOWN_MOVES = 20


@dataclass
class NestRun:
    mail: NestStats
    sources: SourcePlan
    #: Source-plan moves carried out; the mail plan's are in ``mail.moved``.
    moved: list[Move] = field(default_factory=list)
    collisions: list[Move] = field(default_factory=list)
    #: Archive-relative units whose metadata now records the platform nest decided.
    recorded: list[str] = field(default_factory=list)
    relations_rewritten: int = 0
    reanalyze_rewritten: int = 0
    indexed: bool = False
    rendered: bool = False
    #: ``--exports`` was given, whether or not anything needed it read.
    exports_asked: bool = False
    #: What finishing an interrupted run's move journal rewrote, if one was found.
    journal: move_journal.Finished | None = None


def nest_archive(
    settings: PipelineSettings,
    *,
    dry_run: bool = False,
    exports: str | Path | None = None,
    date_order: str | None = None,
    platforms: Sequence[str] = (),
) -> NestRun:
    """Plan the sources, run the mail plan, then move the sources; rebuild once.

    ``dry_run`` writes nothing. ``exports`` is ``--exports DIR``, read and never
    written; ``date_order`` is how its ambiguous WhatsApp dates are read.
    ``platforms`` are ``--platform`` values; one nest cannot act on raises
    ``PlatformRefused`` before anything moves. A source unit whose destination
    already exists is named by the plan, and one that appears in the meantime
    is reported as a collision by ``apply_moves``; neither is overwritten.

    A move journal an interrupted ``nest`` or ``reorganize`` left
    (``move_journal``) is finished before anything is planned; a dry run says
    it is pending and leaves it.
    """
    request = ChatRequest(
        exports=Path(exports).expanduser() if exports is not None else None,
        exports_shown=str(exports) if exports is not None else "",
        date_order=date_order,
        choices=tuple(parse_choices(platforms)),
    )
    finished = None
    if dry_run:
        for line in move_journal.pending_lines(settings.output_dir):
            print(line)
    else:
        finished = move_journal.finish_pending(settings.output_dir)
    sources = plan_sources(
        settings.output_dir, zone=settings.time_zone, request=request
    )
    mail = nest_mail_archive(settings, dry_run=dry_run, rederive=False)
    run = NestRun(
        mail=mail, sources=sources, exports_asked=exports is not None, journal=finished
    )
    if dry_run:
        return run

    if sources.moves:
        storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
        plan = ReorganizePlan(moves=[item.move for item in sources.moves])
        wanted = {item.move.old: item.record for item in sources.moves if item.record}
        # A re-run plans only what is still at the root or under chat/, so the
        # moves this run did complete are recorded and rewritten even when it
        # stops part-way; nothing else would ever repoint them. Power loss
        # skips the finally; the journal is what the next run finishes from.
        journal = move_journal.begin(
            storage.base_path, "nest", plan.moves, platforms=wanted
        )
        try:
            apply_moves(storage, plan, moved=run.moved, collisions=run.collisions)
        finally:
            run.recorded = record_platforms(storage.base_path, wanted, run.moved)
            _prune_chat(storage.base_path, run.moved)
            run.relations_rewritten = rewrite_relation_keys(
                storage.base_path, run.moved
            )
            run.reanalyze_rewritten = rewrite_reanalyze_paths(
                storage.base_path, run.moved
            )
        move_journal.close(journal, run.moved)

    if mail.moved or run.moved or (finished is not None and finished.repointed):
        rebuild_derived(settings)
        run.indexed = run.rendered = True
    return run


def record_platforms(
    archive: Path, wanted: Mapping[str, str], moved: list[Move]
) -> list[str]:
    """Write ``platform`` into each moved unit the plan said to record it for.

    ``wanted`` maps a planned move's old path to the platform decided for it.
    That key only, atomically, at the unit's new path, serialised as
    ``import-chat`` serialises the file: so a decision made from evidence or by
    ``--platform`` is on record in the unit, as ``import-chat`` records it. A
    unit that did not move records nothing, and one that records that
    platform already is left as it is (a journal finished twice).
    """
    recorded: list[str] = []
    for move in moved:
        platform = wanted.get(move.old)
        if not platform:
            continue
        unit_dir = archive / move.new
        metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive)
        if metadata is None:
            print(
                f"⚠️  Could not record the platform of {shown_place(unit_dir, archive)}: no readable metadata."
            )
            continue
        if metadata.get("platform") == platform:
            continue
        metadata["platform"] = platform
        try:
            atomic_write_text(
                ArchiveStorage.unit_metadata_path(unit_dir),
                json.dumps(metadata, indent=2),
            )
        except OSError as error:
            print(
                f"⚠️  Could not record the platform of {shown_place(unit_dir, archive)}: {error}"
            )
            continue
        recorded.append(move.new)
    return recorded


def _prune_chat(archive: Path, moved: list[Move]) -> None:
    """Drop ``chat/<conversation>/`` and ``chat/`` once a move emptied them. Only empty ones."""
    emptied = {
        archive / PurePath(move.old).parts[0] / PurePath(move.old).parts[1]
        for move in moved
        if PurePath(move.old).parts[0] == CHAT
    }
    if not emptied:
        return
    for directory in sorted(emptied) + [archive / CHAT]:
        try:
            directory.rmdir()
        except OSError:
            pass


def format_run(run: NestRun, *, dry_run: bool) -> str:
    """What moved (or would) per tree, what ``chat/`` holds and why, and what was rebuilt."""
    mail, sources = run.mail, run.sources
    mail_plan = mail.plan
    filing = [item for item in sources.moves if not item.into_chat]
    lines: list[str] = []

    if not mail_plan.relocations and not sources.moves:
        if mail_plan.unresolved or sources.named or sources.unsettled:
            lines.append(
                "Nothing to nest that can be moved; what is named or under chat/ below "
                "stays where it is."
            )
        else:
            lines.append(
                f"Nothing to nest. {MAIL_IN_PLACE} No chat, file or web unit is left in a "
                "dated folder at the archive root."
            )
    elif not mail_plan.relocations and not mail_plan.unresolved:
        lines.append(f"No mail to nest. {MAIL_IN_PLACE}")
    lines.extend(mail_move_lines(mail, dry_run=dry_run))
    lines.extend(exports_lines(sources.exports, asked=run.exports_asked))

    if filing:
        lines.extend(_source_lines(run, filing, dry_run=dry_run))
    elif mail_plan.relocations and not sources.named and not sources.unsettled:
        lines.append(
            "No chat, file or web unit is left in a dated folder at the archive root."
        )
    lines.extend(sources.overrides)
    lines.extend(recording_lines(sources, run.recorded, dry_run=dry_run))
    lines.extend(chat_lines(run, dry_run=dry_run, shown_moves=_SHOWN_MOVES))
    lines.extend(describe_named(sources))

    relations = mail.relations_rewritten + run.relations_rewritten
    reanalyze = mail.reanalyze_rewritten + run.reanalyze_rewritten
    if relations:
        lines.append(f"  relations.json keys rewritten {relations}")
    if reanalyze:
        lines.append(f"  reanalyze.json entries rewritten {reanalyze}")
    if run.indexed:
        lines.append("  query index rebuilt")
    if run.rendered:
        lines.append("  timeline re-rendered")

    for group in mail_plan.unresolved:
        lines.extend(describe_unresolved(group, mail_plan.archive_root))
    if mail_plan.unresolved:
        lines.append(MAIL_UNRESOLVED_REFUSES)
    elif not dry_run and (mail.moved or mail.state_moved or run.moved):
        lines.append("Next: imports resume, each into its own tree.")
    lines.extend(hint_lines(sources))
    return "\n".join(lines)


def _source_lines(
    run: NestRun, filing: list[SourceMove], *, dry_run: bool
) -> list[str]:
    """The moves into ``whatsapp/``, ``telegram/``, ``files/`` and ``web/``, per tree."""
    by_tree: dict[str, list[SourceMove]] = {}
    for item in sorted(filing, key=lambda item: (item.tree, item.move.old)):
        by_tree.setdefault(item.tree, []).append(item)
    lines: list[str] = []
    if dry_run:
        lines.append(
            f"Would move {len(filing)} chat, file and web unit(s) into their trees:"
        )
        shown = 0
        for tree, items in by_tree.items():
            lines.append(f"  {tree}/  {len(items)} unit(s)")
            for why in sorted({item.why for item in items}):
                lines.append(f"    {why}")
            for item in items:
                if shown >= _SHOWN_MOVES:
                    break
                lines.append(f"    {item.move.old} -> {item.move.new}")
                shown += 1
        if len(filing) > shown:
            lines.append(f"  ... and {len(filing) - shown} more unit(s)")
        return lines

    moved = {move.old for move in run.moved}
    count = sum(1 for item in filing if item.move.old in moved)
    lines.append(f"Moved {count} chat, file and web unit(s) into their trees:")
    for tree, items in by_tree.items():
        done = sum(1 for item in items if item.move.old in moved)
        if done:
            lines.append(f"  {tree}/  {done} unit(s)")
    if run.collisions:
        lines.append(f"  collisions {len(run.collisions)}  (source left in place)")
    return lines
