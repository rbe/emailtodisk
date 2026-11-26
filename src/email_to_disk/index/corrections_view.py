"""``query --corrections``: every human correction in the index and what became of it.

The listing feature 41 promises: a correction that was applied, one the model
now agrees with (and can be withdrawn), one a re-analysis moved (still
applied, worth a second look), and the two that apply to nothing - several
records match, or none does. Read from the ``corrections`` table, so it shows
the state as of the last ``corpus index``.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

#: The order a reader wants them in: what needs a look first.
_STATE_ORDER = ("dangling", "ambiguous", "changed", "agrees", "applied", "withdrawn")


@dataclass(frozen=True)
class CorrectionRow:
    path: str
    number: int
    record: str
    action: str
    source_file: str
    quote: str
    values: dict
    was: dict
    reason: str
    created_at: str
    withdrawn_at: str
    state: str


def corrections_listing(conn: sqlite3.Connection) -> list[CorrectionRow]:
    """Every correction, most in need of attention first, then by unit and number."""
    try:
        rows = conn.execute(
            """
            SELECT u.path, c.number, c.record, c.action, c.source_file, c.quote,
                   c.set_values, c.was, c.reason, c.created_at, c.withdrawn_at, c.state
            FROM corrections c JOIN units u ON u.id = c.unit_id
            """
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    listing = [
        CorrectionRow(
            path=row[0],
            number=int(row[1]),
            record=row[2],
            action=row[3],
            source_file=row[4] or "",
            quote=row[5] or "",
            values=_object(row[6]),
            was=_object(row[7]),
            reason=row[8] or "",
            created_at=row[9] or "",
            withdrawn_at=row[10] or "",
            state=row[11],
        )
        for row in rows
    ]
    rank = {state: position for position, state in enumerate(_STATE_ORDER)}
    listing.sort(key=lambda r: (rank.get(r.state, len(rank)), r.path, r.number))
    return listing


def render_corrections_text(rows: list[CorrectionRow], width: int = 96) -> str:
    if not rows:
        return "No corrections in this archive. `corpus correct` writes them."
    lines: list[str] = []
    for row in rows:
        what = row.action
        if row.values:
            what += " " + ", ".join(
                f"{name}={_shown(value)}" for name, value in row.values.items()
            )
        lines.append(
            f"{row.state:<10} {row.path} #{row.number}  {row.record} {what}"[:width]
        )
        if row.quote:
            quote = " ".join(row.quote.split())
            lines.append(f'           {row.source_file}: "{quote}"'[:width])
        if row.reason:
            lines.append(f"           {row.reason}"[:width])
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.state] = counts.get(row.state, 0) + 1
    lines.append("")
    lines.append(
        f"{len(rows)} correction(s): "
        + ", ".join(
            f"{counts[state]} {state}" for state in _STATE_ORDER if counts.get(state)
        )
    )
    if counts.get("agrees"):
        lines.append(
            "agrees: the model now says what the correction says; it can be withdrawn."
        )
    if counts.get("changed"):
        lines.append(
            "changed: a re-analysis moved the record; the correction still applies. Check it."
        )
    if counts.get("dangling") or counts.get("ambiguous"):
        lines.append(
            "dangling / ambiguous: applied to nothing. The quote changed, the model no "
            "longer extracts it, or several records match. corpus correct UNIT --list."
        )
    return "\n".join(lines)


def render_corrections_json(rows: list[CorrectionRow]) -> dict:
    return {
        "corrections": [
            {
                "path": row.path,
                "number": row.number,
                "record": row.record,
                "action": row.action,
                "source_file": row.source_file,
                "quote": row.quote,
                "set": row.values,
                "was": row.was,
                "reason": row.reason,
                "created_at": row.created_at,
                "withdrawn_at": row.withdrawn_at,
                "state": row.state,
            }
            for row in rows
        ]
    }


def _object(text: str | None) -> dict:
    try:
        parsed = json.loads(text or "{}")
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _shown(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, list):
        return ",".join(str(part) for part in value)
    return str(value)
