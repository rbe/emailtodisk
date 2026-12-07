"""The list of name mentions that no person could be matched to."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from email_to_disk.index.query_spec import QuerySpec


@dataclass
class UnresolvedGroup:
    """One string the person model could not reach, and why it could not."""

    value: str
    normalised: str
    resolution: str
    mentions: int


@dataclass
class UnresolvedPeople:
    groups: list[UnresolvedGroup] = field(default_factory=list)
    total_groups: int = 0
    shared_mentions: int = 0
    shared_names: int = 0
    notes: list[str] = field(default_factory=list)


def unresolved_people(conn: sqlite3.Connection, spec: QuerySpec) -> UnresolvedPeople:
    """Which strings a person query cannot reach - the names behind the count.

    `index` prints how many mentions went unresolved and never which, because a
    build report is not the place a name belongs. The count alone cannot tell you
    what to do with it: unreachable mentions are either merge-shaped (one actor
    written two ways, which `people.json` can settle by hand) or not people at
    all. So the strings are listed here, where an operator asked for them.

    `shared` is left out on purpose. Those strings name an organisation or a role
    - the demotion `shared_names` records - and merging one into `people.json` as
    a person would write down something untrue. They are counted and explained
    instead of listed as candidates.
    """
    conn.row_factory = sqlite3.Row
    spellings = conn.execute(
        """
        SELECT normalised, resolution, value, count(*) AS mentions
        FROM mentions
        WHERE resolution IN ('unknown', 'ambiguous') AND normalised <> ''
        GROUP BY normalised, resolution, value
        """
    ).fetchall()

    totals: dict[tuple[str, str], int] = {}
    # (count, spelling) per group, so the representative is the commonest
    # spelling with ties broken alphabetically rather than by row order.
    written: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for row in spellings:
        key = (row["normalised"], row["resolution"])
        totals[key] = totals.get(key, 0) + int(row["mentions"])
        written.setdefault(key, []).append((int(row["mentions"]), row["value"]))

    groups = [
        UnresolvedGroup(
            value=sorted(written[key], key=lambda pair: (-pair[0], pair[1]))[0][1],
            normalised=key[0],
            resolution=key[1],
            mentions=count,
        )
        for key, count in totals.items()
    ]
    groups.sort(key=lambda g: (-g.mentions, g.value))

    listing = UnresolvedPeople(total_groups=len(groups))
    listing.groups = groups[: spec.limit] if spec.limit > 0 else groups

    shared = conn.execute(
        "SELECT count(*), count(DISTINCT normalised) FROM mentions WHERE resolution = 'shared'"
    ).fetchone()
    listing.shared_mentions, listing.shared_names = int(shared[0]), int(shared[1])
    if listing.shared_mentions:
        listing.notes.append(
            f"{listing.shared_mentions} mention(s) of {listing.shared_names} further "
            "string(s) resolve to `shared`: they are display names on enough different "
            "addresses to name an organisation or a role. They are not listed, because "
            "merging one as a person would record something untrue - query one of its "
            "addresses instead."
        )
    listing.notes.append(
        "Nothing was written. Draft stubs with `corpus people --draft`, revise, "
        "then rebuild with `corpus index`."
    )
    return listing


def render_unresolved_text(listing: UnresolvedPeople, spec: QuerySpec) -> str:
    if not listing.total_groups:
        lines = ["Every name mention in this index resolves to a person."]
        return "\n".join(lines + [""] + [f"note: {n}" for n in listing.notes]).rstrip()

    lines = [f"{'mentions':>8}  {'reason':<10} string"]
    for group in listing.groups:
        lines.append(f"{group.mentions:>8}  {group.resolution:<10} {group.value}")
    lines.append("")
    summary = f"{listing.total_groups} unresolved string(s)"
    if len(listing.groups) < listing.total_groups:
        summary += f", {len(listing.groups)} shown (--limit {spec.limit})"
    lines.append(summary)
    for note in listing.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines).rstrip()


def render_unresolved_json(listing: UnresolvedPeople) -> dict:
    return {
        "groups": listing.total_groups,
        "shared_excluded": {
            "mentions": listing.shared_mentions,
            "strings": listing.shared_names,
        },
        "unresolved": [
            {
                "value": group.value,
                "normalised": group.normalised,
                "resolution": group.resolution,
                "mentions": group.mentions,
            }
            for group in listing.groups
        ],
        "notes": list(listing.notes),
    }
