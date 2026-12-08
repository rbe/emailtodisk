"""Quoted copies among passages: hidden from a text search, never dropped.

Feature 42 §4, the way feature 40's decision 2 hides records. A reply's quoted
history repeats its original's words; when that original is in the archive,
the quoted passage is marked ``copy_of_unit`` and a text search leaves it out
unless ``--with-quoted-copies`` is given, so a sentence is found where it was
first written. The header that introduced the block was left out of the
passage when it was cut, so the test is over the quoted author's words only.

A paragraph is a copy when its normalised text occurs in the own text of one
thread ancestor, nearest first; a passage is a copy only when all of its
paragraphs occur in that one ancestor. Forwards are not deduplicated, as for
records. Runs after the reply graph is in the index.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from email_to_disk.analysis.attribution import own_texts
from email_to_disk.analysis.verify import occurs_normalised
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.unit_kinds import traits_of
from email_to_disk.index.passage_rows import CopyCandidate
from email_to_disk.index.record_roles import thread_ancestors


def mark_copies(
    conn: sqlite3.Connection,
    storage: ArchiveStorage,
    candidates: Sequence[CopyCandidate],
) -> int:
    """Set ``copy_of_unit`` on each quoted passage an ancestor's own text holds; returns how many."""
    if not candidates:
        return 0
    parents = dict(
        conn.execute(
            "SELECT unit_id, parent_unit_id FROM threads WHERE parent_unit_id IS NOT NULL"
        )
    )
    own: dict[int, tuple[str, ...]] = {}
    updates: list[tuple[int, int]] = []
    for candidate in candidates:
        paragraphs = [p for p in candidate.paragraphs if p]
        if not paragraphs:
            continue
        for ancestor in thread_ancestors(candidate.unit_id, parents):
            texts = _own_text(conn, storage, own, ancestor)
            if texts and all(
                any(occurs_normalised(p, t) for t in texts) for p in paragraphs
            ):
                updates.append((ancestor, candidate.passage_id))
                break
    conn.executemany("UPDATE passages SET copy_of_unit = ? WHERE id = ?", updates)
    return len(updates)


def _own_text(
    conn: sqlite3.Connection,
    storage: ArchiveStorage,
    cache: dict[int, tuple[str, ...]],
    unit_id: int,
) -> tuple[str, ...]:
    """A mail's own text, normalised and cut once however many replies quote it."""
    if unit_id not in cache:
        found: tuple[str, ...] = ()
        row = conn.execute(
            "SELECT path, source_kind FROM units WHERE id = ?", (unit_id,)
        ).fetchone()
        if row is not None and traits_of(row[1]).quotes_history:
            try:
                found = own_texts(storage.base_path / row[0], zone=storage.zone)
            except Exception:  # one unreadable original must not stop the index
                found = ()
        cache[unit_id] = found
    return cache[unit_id]
