"""The timeline as per-month files plus an index, rather than one growing file.

[Feature 14](../../../docs/features/14-scale-sqlite-state-and-sharding.md)
predicted `MASTER_TIMELINE.md` would stop being openable, and on the owner's
archive it did. The shape it decided - per-period files plus an index, not one
file with a size ceiling - is what this module writes.

**Shards are keyed on the *event* date, not the message date.** The timeline is
event-ordered, and a message sent in August routinely carries an event dated
March. Keying on the containing folder would file that event under August and
quietly break the chronology the timeline exists for. So one message can
contribute events to several shards, and its own entry in the *Messages*
section appears once, in the month it was sent.

**Month, not day or week.** Shards then line up with the `%Y-%m` folders the
archive already uses, and at a few thousand events across several years a
per-day shard is mostly empty files. Day becomes right when one month stops
being openable; the key is one function, so that change is a re-render rather
than a migration.

**Undated events keep their own shard.** `render` already refuses to wedge an
event with no readable date into an invented position in the chronology. That
survives sharding rather than being tidied away.

Every file here is derived: `render` rebuilds all of it with no model calls, so
adopting or changing the layout costs a re-render.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import tzinfo
from typing import Iterable, Sequence

from email_to_disk.analysis.links import UnitLinks, build_unit_paths
from email_to_disk.analysis.render import (
    DEFAULT_NEAR_MISS_THRESHOLD,
    DEFAULT_ZONE,
    TimelineEntry,
    DerivedFiles,
    WhoSaid,
    collect_timeline_entries,
    render_timeline_document,
)
from email_to_disk.analysis.schema import EmailAnalysis, EventKind
from email_to_disk.archive import time_frame

#: Directory under the archive root holding the shards. No underscore in the
#: name, deliberately: `list_unit_dirs` matches any directory with one, so a
#: folder called `timeline_shards` would be walked as if it were a unit.
SHARD_DIRNAME = "timeline"

#: The shard for events whose date the model could not produce or write
#: readably. A separate file rather than a section at the end of the last month,
#: because it belongs to no month.
UNDATED_SHARD = "undated"

INDEX_TITLE = "Master Communication Timeline"

#: A shard filename this module owns and may therefore delete when it no longer
#: has content. Anything else in the directory is left alone.
_OURS = re.compile(rf"^(\d{{4}}-\d{{2}}|{UNDATED_SHARD})\.md$")


@dataclass
class Shard:
    """One period's slice of the timeline."""

    key: str
    dated: list[TimelineEntry] = field(default_factory=list)
    undated: list[TimelineEntry] = field(default_factory=list)
    messages: list[EmailAnalysis] = field(default_factory=list)

    @property
    def events(self) -> int:
        return len(self.dated) + len(self.undated)

    @property
    def filename(self) -> str:
        return f"{self.key}.md"

    @property
    def title(self) -> str:
        if self.key == UNDATED_SHARD:
            return "Communication Timeline - undated events"
        return f"Communication Timeline - {self.key}"

    @property
    def summary_lines(self) -> list[str]:
        """The two counts, each saying what it is keyed on.

        A shard's events and its messages are selected by *different* dates, so
        labelling them "Events" and "Messages analyzed" the way the whole-corpus
        document does would read as though one produced the other.
        """
        if self.key == UNDATED_SHARD:
            return [
                f"- **Events with no readable date:** {self.events}",
                f"- **Messages with no readable date:** {len(self.messages)}",
            ]
        return [
            f"- **Events dated {self.key}:** {self.events}",
            f"- **Messages sent {self.key}:** {len(self.messages)}",
        ]


def shard_key(date: str | None) -> str:
    """``YYYY-MM`` from an ISO date, or ``undated`` when there is no month in it.

    Reads the prefix rather than parsing: the date may legitimately be partial
    (``2024-07``), and a year-only date still belongs to no single month, so it
    is undated as far as a month shard is concerned. Nothing is inferred - a
    bare year does not become January.
    """
    text = (date or "").strip()
    return text[:7] if re.match(r"^\d{4}-\d{2}", text) else UNDATED_SHARD


def _message_key(analysis: EmailAnalysis, zone: tzinfo | str) -> str:
    """The month a message was sent in the declared zone, or ``undated``.

    Not the prefix of the recorded stamp: a mail stamped ``2024-03-31T22:30
    +00:00`` was sent in April in Berlin, and its entry belongs with April's.
    A value that is not a whole timestamp falls back to its prefix, as before.
    """
    return time_frame.month_of(analysis.sent_at, zone) or shard_key(analysis.sent_at)


def build_shards(
    analyses: Sequence[EmailAnalysis],
    kinds: Iterable[EventKind | str] | None = None,
    *,
    include_unverified: bool = False,
    near_miss_threshold: float | None = None,
    zone: tzinfo | str = DEFAULT_ZONE,
) -> list[Shard]:
    """Partition the corpus into shards, newest first.

    Which events count is decided once, by ``collect_timeline_entries`` - the
    grade filter, the kind filter and the readable-date test are not repeated
    here, because a shard that disagreed with the document it was split out of
    would be worse than no shard at all.

    Events go by their own date as written; a message's own entry goes by the
    month it was sent in the archive's declared ``zone``.
    """
    kwargs = {"include_unverified": include_unverified}
    if near_miss_threshold is not None:
        kwargs["near_miss_threshold"] = near_miss_threshold
    dated, undated = collect_timeline_entries(analyses, kinds, **kwargs)

    shards: dict[str, Shard] = {}

    def shard_for(key: str) -> Shard:
        return shards.setdefault(key, Shard(key=key))

    for analysis, event in dated:
        shard_for(shard_key(event.date)).dated.append((analysis, event))
    for analysis, event in undated:
        shard_for(UNDATED_SHARD).undated.append((analysis, event))

    # A message's own entry belongs to the month it was sent, once, even when
    # its events landed in several shards. A message that produced no events at
    # all still gets an entry: "the model found nothing here" is a finding.
    for analysis in analyses:
        shard_for(_message_key(analysis, zone)).messages.append(analysis)

    ordered = sorted(
        shards.values(),
        # Undated last, everything else newest first.
        key=lambda s: (s.key == UNDATED_SHARD, _descending(s.key)),
    )
    return ordered


def _descending(key: str) -> str:
    """Sort helper: invert a YYYY-MM so plain ascending order reads newest first."""
    return "".join(chr(0x10FFFF - ord(c)) if c.isdigit() else c for c in key)


def render_shard(
    shard: Shard,
    kinds: Iterable[EventKind | str] | None = None,
    links: UnitLinks | None = None,
    *,
    near_miss_threshold: float = DEFAULT_NEAR_MISS_THRESHOLD,
    zone: tzinfo | str = DEFAULT_ZONE,
    said: WhoSaid | None = None,
    derived: DerivedFiles | None = None,
) -> str:
    """One shard as Markdown, at the same cut its entries were selected at.

    ``near_miss_threshold`` is not only ``build_shards``' business: the caveat
    printed on a shown record is computed from it too, so dropping it here
    captioned a near-miss "unverified" on the one path the pipeline writes
    (audit A1/A2). ``zone`` is the same kind of parameter: it chose the shard a
    message went to, and it has to be the clock its heading is shown in.
    ``said`` gives each event of a unit it holds its ``said:`` line; ``derived``
    marks the ``source:`` line of a transcript.
    """
    return render_timeline_document(
        shard.messages,
        shard.dated,
        shard.undated,
        title=shard.title,
        kinds=kinds,
        near_miss_threshold=near_miss_threshold,
        summary_lines=shard.summary_lines,
        links=links,
        zone=zone,
        said=said,
        derived=derived,
    )


def render_index(shards: Sequence[Shard], analyses: Sequence[EmailAnalysis]) -> str:
    """``MASTER_TIMELINE.md``: what exists, how big it is, and where to look.

    Deliberately still called `MASTER_TIMELINE.md`. The name is registered in
    `ANALYSIS_OUTPUT_NAMES`, excluded by the translator, and referenced from the
    README and from a dozen doc pages; a new name at the root would be a rename
    with no reader-visible benefit, and the file is still what you open first.
    """
    events = sum(s.events for s in shards)
    lines = [f"# {INDEX_TITLE}", ""]
    lines.append(f"- **Messages analyzed:** {len(analyses)}")
    lines.append(f"- **Events:** {events}")
    lines.append(f"- **Periods:** {len([s for s in shards if s.key != UNDATED_SHARD])}")
    lines.append("")
    lines.append(
        f"_Written per month into `{SHARD_DIRNAME}/`, keyed on each **event's own date** - "
        "so a message sent in one month can appear in several. Every file below is derived: "
        "`render` rebuilds all of it with no model calls._"
    )
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("| period | events | messages sent |")
    lines.append("|---|---:|---:|")
    for shard in shards:
        label = "undated" if shard.key == UNDATED_SHARD else shard.key
        link = f"[{label}]({SHARD_DIRNAME}/{shard.filename})"
        lines.append(f"| {link} | {shard.events} | {len(shard.messages)} |")
    lines.append("")
    undated = next((s for s in shards if s.key == UNDATED_SHARD), None)
    if undated is not None and undated.events:
        lines.append(
            f"{undated.events} event(s) carry no readable date, or one their own quote "
            f"contradicts, and are in "
            f"`{SHARD_DIRNAME}/{undated.filename}` rather than placed in an invented position."
        )
        lines.append("")
    return "\n".join(lines)


def owns(filename: str) -> bool:
    """Whether this module wrote a file, and may therefore remove it."""
    return bool(_OURS.match(filename))


@dataclass
class TimelineWrite:
    """What one timeline render put on disk."""

    index: object = None
    shards: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    events: int = 0
    messages: int = 0


def write_timeline(
    storage,
    analyses: Sequence[EmailAnalysis],
    kinds: Iterable[EventKind | str] | None = None,
    *,
    include_unverified: bool = False,
    near_miss_threshold: float | None = None,
    said: WhoSaid | None = None,
    derived: DerivedFiles | None = None,
) -> TimelineWrite:
    """Write the index and every shard, and remove the shards that emptied.

    Written whole on every render rather than incrementally, for the same reason
    the query index is rebuilt whole: the analyses are the source of truth, a
    render costs no model calls, and an incremental path is a second way to be
    wrong about what is stale.

    ``near_miss_threshold`` reaches both halves of the write - which entries a
    shard holds and how a shown record is captioned. ``None`` means the project
    default, resolved here rather than left to two leaves to default
    independently. The zone is the archive's own, ``storage.zone``.

    ``said`` is who said each record, computed by the caller for the units it
    could attribute (feature 40); every event of those units gets its
    ``said:`` line in its shard. ``derived`` is the same for which cited files
    are a machine transcript.
    """
    cut = (
        DEFAULT_NEAR_MISS_THRESHOLD
        if near_miss_threshold is None
        else near_miss_threshold
    )
    built = build_shards(
        analyses,
        kinds,
        include_unverified=include_unverified,
        near_miss_threshold=cut,
        zone=storage.zone,
    )
    # One directory below the archive root, so every link out of a shard needs
    # a `../` the root index does not.
    links = UnitLinks(build_unit_paths(storage), prefix="../")
    written = []
    for shard in built:
        written.append(
            storage.write_timeline_shard(
                shard.filename,
                render_shard(
                    shard,
                    kinds,
                    links,
                    near_miss_threshold=cut,
                    zone=storage.zone,
                    said=said,
                    derived=derived,
                ),
            )
        )
    removed = storage.prune_timeline_shards({s.filename for s in built}, owns)
    index = storage.write_master_timeline(render_index(built, analyses))
    return TimelineWrite(
        index=index,
        shards=written,
        removed=removed,
        events=sum(s.events for s in built),
        messages=len(analyses),
    )
