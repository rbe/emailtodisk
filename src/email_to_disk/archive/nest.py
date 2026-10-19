"""``corpus nest`` - every import kind into its own tree, in one run.

Two plans, one command, because the owner chose one migration and imports that
refuse until it has run:

- the mail plan (``nest_mail``): IMAP mail into ``<account>/<folder>/``,
  unchanged from ``nest-mail``, which stays as this command's alias;
- the source plan (``nest_sources``): chat, files and web units from dated
  folders at the archive root into ``whatsapp/``, ``telegram/``, ``files/``
  and ``web/``.

Mail runs first, so its store-collision refusal still stops the run before any
unit moves. The index and the timeline are rebuilt once, after both. No IMAP,
no model.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from email_to_disk.archive.nest_mail import (
    MAIL_IN_PLACE,
    MAIL_UNRESOLVED_REFUSES,
    NestStats,
    describe_unresolved,
    mail_move_lines,
    nest_mail_archive,
    rebuild_derived,
)
from email_to_disk.archive.nest_sources import SourcePlan, describe_named, plan_sources
from email_to_disk.archive.reorganize import (
    Move,
    ReorganizePlan,
    apply_moves,
    rewrite_reanalyze_paths,
    rewrite_relation_keys,
)
from email_to_disk.archive.storage import ArchiveStorage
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
    relations_rewritten: int = 0
    reanalyze_rewritten: int = 0
    indexed: bool = False
    rendered: bool = False


def nest_archive(settings: PipelineSettings, *, dry_run: bool = False) -> NestRun:
    """Run the mail plan, then the source plan; rebuild what the moves changed.

    ``dry_run`` writes nothing. A source unit whose destination already exists
    is named by the plan, and one that appears in the meantime is reported as
    a collision by ``apply_moves``; neither is overwritten.
    """
    mail = nest_mail_archive(settings, dry_run=dry_run, rederive=False)
    run = NestRun(mail=mail, sources=plan_sources(settings.output_dir))
    if dry_run:
        return run

    if run.sources.moves:
        storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
        plan = ReorganizePlan(moves=[item.move for item in run.sources.moves])
        run.moved, run.collisions = apply_moves(storage, plan)
        run.relations_rewritten = rewrite_relation_keys(storage.base_path, run.moved)
        run.reanalyze_rewritten = rewrite_reanalyze_paths(storage.base_path, run.moved)

    if mail.moved or run.moved:
        rebuild_derived(settings)
        run.indexed = run.rendered = True
    return run


def format_run(run: NestRun, *, dry_run: bool) -> str:
    """What moved (or would) per tree, what was named and why, and what was rebuilt."""
    mail, sources = run.mail, run.sources
    mail_plan = mail.plan
    lines: list[str] = []

    if not mail_plan.relocations and not sources.moves:
        if mail_plan.unresolved or sources.named:
            lines.append("Nothing to nest that can be moved; what is named below stays where it is.")
        else:
            lines.append(
                f"Nothing to nest. {MAIL_IN_PLACE} No chat, file or web unit is left in a "
                "dated folder at the archive root."
            )
    elif not mail_plan.relocations and not mail_plan.unresolved:
        lines.append(f"No mail to nest. {MAIL_IN_PLACE}")
    lines.extend(mail_move_lines(mail, dry_run=dry_run))

    if sources.moves:
        lines.extend(_source_lines(run, dry_run=dry_run))
    elif mail_plan.relocations and not sources.named:
        lines.append("No chat, file or web unit is left in a dated folder at the archive root.")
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
    return "\n".join(lines)


def _source_lines(run: NestRun, *, dry_run: bool) -> list[str]:
    sources = run.sources
    lines: list[str] = []
    if dry_run:
        lines.append(
            f"Would move {len(sources.moves)} chat, file and web unit(s) out of the archive root:"
        )
        shown = 0
        for tree, items in sources.by_tree().items():
            lines.append(f"  {tree}/  {len(items)} unit(s)")
            for why in sorted({item.why for item in items}):
                lines.append(f"    {why}")
            for item in items:
                if shown >= _SHOWN_MOVES:
                    break
                lines.append(f"    {item.move.old} -> {item.move.new}")
                shown += 1
        if len(sources.moves) > shown:
            lines.append(f"  ... and {len(sources.moves) - shown} more unit(s)")
        return lines

    moved = {move.old for move in run.moved}
    lines.append(f"Moved {len(run.moved)} chat, file and web unit(s) out of the archive root:")
    for tree, items in sources.by_tree().items():
        count = sum(1 for item in items if item.move.old in moved)
        if count:
            lines.append(f"  {tree}/  {count} unit(s)")
    if run.collisions:
        lines.append(f"  collisions {len(run.collisions)}  (source left in place)")
    return lines
