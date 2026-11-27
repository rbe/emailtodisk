"""Records read from one attachment that several messages carry: the first reading is the record.

ADR-0008 states the rule. The same invoice attached to two mails is read by the model
once per mail, so each payment in it was listed once per message. The index
now knows a file by a digest of its bytes (`documents.content_digest`) and
marks a later record as a copy (`statements.duplicate_of`) when an earlier
message's record of the same kind reads the same statement from a file with
the same digest. The copy is kept and hidden, as a quoted copy is
(`record_roles.link_quoted_copies`), so a wrong match can still be found.

What it does not do, on purpose:

- compare quote text across different files. Two invoices that share a
  standard sentence are two payments; the owner's reading of his archive
  found 27 of 33 repeated quotes to be such different payments;
- compare a file by its name. Two different invoices are both ``Rechnung.pdf``;
- touch the message body. The same text written again as a message's own
  text is not an attachment;
- mark a record against one of the same message: two records there are two
  readings the model chose to make.

Earlier means the earlier send time (``units.instant``), then the lower unit
id; a unit with no send time comes last. Only files that a record cites are
hashed, so a large archive is not read in full for each rebuild.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from email_to_disk.analysis.attribution import (
    same_normalised_statement,
    source_of,
)
from email_to_disk.analysis.verify import normalise_for_matching
from email_to_disk.archive.units import BODY_FILENAME

_ROLE_INPUT = "input"
_ROLE_SIDECAR = "sidecar"

#: Read size for the digest: the file is never held in memory whole.
_CHUNK_BYTES = 1 << 20

_CITED = f"""
    SELECT s.record_kind, s.record_id, s.unit_id, u.path,
           d.id, d.filename, d.role,
           COALESCE(e.kind, ''), COALESCE(e.quote, a.quote, '')
    FROM statements s
    JOIN units u ON u.id = s.unit_id
    LEFT JOIN events e ON s.record_kind = 'event' AND e.id = s.record_id
    LEFT JOIN action_items a ON s.record_kind = 'action_item' AND a.id = s.record_id
    JOIN documents d
      ON d.unit_id = s.unit_id AND d.filename = COALESCE(e.source_file, a.source_file)
    WHERE s.duplicate_of IS NULL
      AND d.role IN ('{_ROLE_INPUT}', '{_ROLE_SIDECAR}')
      AND d.filename <> '{BODY_FILENAME}'
    ORDER BY u.instant IS NULL, u.instant, u.id, s.record_kind, s.record_id
"""


@dataclass(frozen=True)
class _Reading:
    """One record already seen in a group: where it is and what it says."""

    unit_id: int
    record_id: int
    statement: str


def link_attachment_copies(conn: sqlite3.Connection, archive_root: Path) -> int:
    """Store each cited file's digest, mark each later reading of the same attachment; returns how many."""
    digests: dict[int, str] = {}
    by_path: dict[Path, str] = {}
    seen: dict[tuple[str, str, str], list[_Reading]] = {}
    copies: list[tuple[int, str, int]] = []
    for (
        record_kind,
        record_id,
        unit_id,
        unit_path,
        document_id,
        filename,
        role,
        kind,
        quote,
    ) in conn.execute(_CITED).fetchall():
        if document_id not in digests:
            digests[document_id] = _attachment_digest(
                archive_root / unit_path, filename, role, by_path
            )
        digest = digests[document_id]
        statement = normalise_for_matching(quote or "")
        if not digest or not statement:
            continue
        group = seen.setdefault((digest, record_kind, kind), [])
        original = next(
            (
                reading
                for reading in group
                if reading.unit_id != unit_id
                and same_normalised_statement(statement, reading.statement)
            ),
            None,
        )
        if original is None:
            group.append(_Reading(unit_id, record_id, statement))
        else:
            copies.append((original.record_id, record_kind, record_id))
    conn.executemany(
        "UPDATE documents SET content_digest = ? WHERE id = ?",
        [(digest, document_id) for document_id, digest in digests.items() if digest],
    )
    conn.executemany(
        "UPDATE statements SET duplicate_of = ? WHERE record_kind = ? AND record_id = ?",
        copies,
    )
    return len(copies)


def _attachment_digest(
    unit_dir: Path, filename: str, role: str, by_path: dict[Path, str]
) -> str:
    """SHA-256 of the attachment a cited file is, or was converted from; '' when there is none."""
    attachment = filename
    if role == _ROLE_SIDECAR:
        attachment, _ = source_of(unit_dir, filename)
    path = unit_dir / attachment
    if not attachment or attachment == BODY_FILENAME or not path.is_file():
        return ""
    if path not in by_path:
        by_path[path] = _file_digest(path)
    return by_path[path]


def _file_digest(path: Path) -> str:
    """SHA-256 of the file's bytes, read in chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()
