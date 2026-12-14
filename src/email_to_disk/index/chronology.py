"""The draft of a chronology: the records of one person or one dispute, as Markdown (ADR-2026-12-14-z4w).

A chronology is one file `chronologies/<kind>-<slug>.md` in the archive. This
module writes only the draft text. `corpus serve` writes it on a request and
the operator edits it. The records are those of the timeline filter
(`index/role_people.py`): for a person, the records where the person holds a
role; for a dispute, the records where a member of a group that names the
dispute holds a role. Quoted copies are left out, as the query leaves them out
by default. Records stand by the day they are filed, the undated last.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from email_to_disk.index.disputes import (
    DISPUTES_FILENAME,
    UNREADABLE,
    dispute_entries,
    load_disputes_document,
)
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME, normalise
from email_to_disk.index.people_draft import load_people_document
from email_to_disk.index.people_groups import group_details, group_entries
from email_to_disk.index.query_command import index_unavailable, open_index
from email_to_disk.index.role_people import select_records
from email_to_disk.index.timeline import _RECORDS, record_statements

FOLDER = "chronologies"
KINDS = ("person", "dispute")
#: The most characters of a slug, so a file name stays short.
SLUG_LIMIT = 60
NO_DISPUTE = "No dispute of that id or name exists."
NO_RECORDS = "No record matches this filter."

_ORDER = "ORDER BY e.date_filed IS NULL, e.date_filed, u.path, e.ordinal"
_GERMAN = str.maketrans(
    {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "ae", "Ö": "oe", "Ü": "ue", "ß": "ss"}
)
_INLINE_SIGNS = re.compile(r"([\\`*_<>\[\]])")
_LINE_SIGNS = re.compile(r"^(\s*)([#+\-])")


class DraftRefused(Exception):
    """A draft that cannot be written: the status and the message for the answer."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class Draft:
    """The text of a draft, the file name it belongs to, and what to tell the reader."""

    file: str
    text: str
    notes: tuple[str, ...]


def slug(text: str) -> str:
    """Letters, digits and hyphens only, at most `SLUG_LIMIT` characters, never empty.

    German umlauts and ß become letters; other accents drop. A text with no
    letter or digit that this keeps (for example only symbols) becomes the
    first eight characters of its SHA-256, so the same text gives the same file.
    """
    folded = unicodedata.normalize("NFKD", str(text or "").translate(_GERMAN))
    ascii_only = folded.encode("ascii", "ignore").decode("ascii").lower()
    words = re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")[:SLUG_LIMIT].strip("-")
    if words:
        return words
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()[:8]


def file_name(kind: str, text: str) -> str:
    return f"{kind}-{slug(text)}.md"


def escape(text: str) -> str:
    """Text that the renderer of the page shows as written, whatever signs it holds.

    A backslash before a sign of Markdown makes it a plain character. Signs
    that open a heading or a list are escaped at the start of a line only.
    """
    lines = []
    for line in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        tidy = _INLINE_SIGNS.sub(r"\\\1", line.rstrip())
        lines.append(_LINE_SIGNS.sub(r"\1\\\2", tidy))
    return "\n".join(lines)


def _quote(text: str) -> str:
    """A blockquote that keeps the line breaks of the quote."""
    kept = [f"> {line}".rstrip() for line in escape(text).split("\n")]
    return "  \n".join(kept)


def _names(roles: dict, *kinds: str) -> str:
    seen: list[str] = []
    for kind in kinds:
        for party in roles.get(kind) or []:
            name = party.get("person") or party.get("value") or ""
            if name and name not in seen:
                seen.append(name)
    return ", ".join(seen)


def _parties(roles: dict) -> str:
    by = _names(roles, "speaker", "signer") or "not stated"
    to = _names(roles, "addressee") or "not stated"
    line = f"Said by: {escape(by)}. To: {escape(to)}."
    about = _names(roles, "about")
    passed = _names(roles, "passed_on_by")
    if about:
        line += f" About: {escape(about)}."
    if passed:
        line += f" Passed on by: {escape(passed)}."
    return line


def _day(row: sqlite3.Row) -> str:
    return row["date_filed"] or row["date"] or "undated"


def _record(row: sqlite3.Row, stated: dict) -> str:
    kind = row["kind"] or "record"
    parts = [f"## {escape(_day(row))} - {escape(kind)}", _parties(stated["roles"])]
    if row["quote"]:
        parts.append(_quote(row["quote"]))
    if row["description"]:
        parts.append(escape(row["description"]))
    parts.append(f"Unit: `{str(row['path']).replace('`', chr(39))}`")
    return "\n\n".join(parts)


def _rows(conn: sqlite3.Connection, event_ids: frozenset[int]) -> list[dict]:
    """The records of these events, quoted copies left out, in the order of the draft."""
    conn.row_factory = sqlite3.Row
    rows = [
        row for row in conn.execute(_RECORDS + _ORDER) if int(row["id"]) in event_ids
    ]
    stated = record_statements(conn, [int(row["id"]) for row in rows])
    return [
        {"row": row, "stated": stated[int(row["id"])]}
        for row in rows
        if not stated[int(row["id"])]["quoted_copy"]
    ]


def _text(title: str, filter_line: str, records: list[dict], today: date) -> str:
    head = f"# {escape(title)}\n\n{filter_line} Written on {today.isoformat()}."
    if not records:
        return head + f"\n\n{NO_RECORDS}\n"
    body = "\n\n".join(_record(item["row"], item["stated"]) for item in records)
    return f"{head}\n\n{body}\n"


def _open(root: Path) -> sqlite3.Connection:
    conn = open_index(root, quiet=True)
    if conn is None:
        raise DraftRefused(404, index_unavailable(root))
    return conn


def person_draft(root: Path, person: str, today: date | None = None) -> Draft:
    """The draft for one person, named by a name or an address."""
    wanted = str(person or "").strip()
    conn = _open(root)
    try:
        selection = select_records(conn, root, people=[wanted])
        assert selection is not None
        records = _rows(conn, selection.event_ids)
    finally:
        conn.close()
    filter_line = f'Filter: person "{escape(wanted)}".'
    text = _text(f"Chronology of {wanted}", filter_line, records, today or date.today())
    return Draft(file_name("person", wanted), text, selection.notes)


def find_dispute(root: Path, wanted: str) -> dict:
    """The dispute of this id or name, else a refusal: 400 when disputes.json is unreadable, 404 when unknown.

    The status 409 stays for a file that exists, so the page can tell the two apart.
    """
    document = load_disputes_document(Path(root) / DISPUTES_FILENAME)
    if document is None:
        raise DraftRefused(400, UNREADABLE)
    tidy = str(wanted or "").strip()
    entries = dispute_entries(document)
    for entry in entries:
        if entry["id"] == tidy:
            return entry
    for entry in entries:
        if normalise(entry["name"]) == normalise(tidy):
            return entry
    raise DraftRefused(404, NO_DISPUTE)


def _sides(root: Path, dispute_id: str) -> list[str]:
    document = load_people_document(Path(root) / MANUAL_PEOPLE_FILENAME) or {}
    return [
        group["name"]
        for group in group_entries(document)
        if group_details(group)["dispute"] == dispute_id
    ]


def dispute_draft(root: Path, dispute: str, today: date | None = None) -> Draft:
    """The draft for one dispute: the records of the members of each group that names it."""
    found = find_dispute(root, dispute)
    sides = _sides(root, found["id"])
    conn = _open(root)
    notes: list[str] = []
    try:
        ids: set[int] = set()
        for side in sides:
            selection = select_records(conn, root, group=side)
            assert selection is not None
            ids.update(selection.event_ids)
            notes.extend(selection.notes)
        records = _rows(conn, frozenset(ids))
    finally:
        conn.close()
    if not sides:
        notes.append("No group names this dispute.")
    notes = [note for note in dict.fromkeys(notes) if note != NO_RECORDS]
    if not records:
        notes.append(NO_RECORDS)
    filter_line = f'Filter: dispute "{escape(found["name"])}".'
    text = _text(
        f"Chronology of the dispute {found['name']}",
        filter_line,
        records,
        today or date.today(),
    )
    return Draft(file_name("dispute", found["name"]), text, tuple(notes))
