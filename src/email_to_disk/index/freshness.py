"""Whether the index still reflects ``people.json`` (bug 125, review RW7).

The index resolves names through ``people.json`` when it is built and never
again, so an edit made since, in the workshop or with ``corpus people``, is in
no answer until the next ``corpus index``. The build records a digest of the
file's bytes under ``meta.people_digest``; a reader compares it with the file
as it is now. A file missing then and now is not a change.

Shown, not rebuilt: the owner decided on 16 November that the workshop says
the index is behind and offers a Rebuild button, so a batch of edits costs one
rebuild. An index built before the key existed reads as unknown (``None``) and
the workshop shows nothing; one ``corpus index`` starts the record.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import sqlite3

from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME

PEOPLE_DIGEST_KEY = "people_digest"
ABSENT = "absent"
UNREADABLE = "unreadable"


def people_digest(archive_root: Path | str) -> str:
    """``sha256:<hex>`` of ``people.json``'s bytes, ``absent`` or ``unreadable``."""
    path = Path(archive_root) / MANUAL_PEOPLE_FILENAME
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return ABSENT
    except OSError:
        return UNREADABLE
    return "sha256:" + hashlib.sha256(data).hexdigest()


def index_freshness(archive_root: Path | str) -> dict:
    """``has_index``, ``built_at`` and ``people_changed`` for the workshop.

    ``people_changed`` is True or False, or None when there is no index of
    this version or it records no digest.
    """
    from email_to_disk.index.query import open_index

    conn = open_index(archive_root, quiet=True)
    if conn is None:
        return {"has_index": False, "built_at": "", "people_changed": None}
    try:
        meta = {
            str(key): str(value)
            for key, value in conn.execute(
                "SELECT key, value FROM meta WHERE key IN (?, ?)",
                (PEOPLE_DIGEST_KEY, "built_at"),
            )
        }
    except sqlite3.Error:
        meta = {}
    finally:
        conn.close()
    recorded = meta.get(PEOPLE_DIGEST_KEY)
    return {
        "has_index": True,
        "built_at": meta.get("built_at", ""),
        "people_changed": None
        if recorded is None
        else recorded != people_digest(archive_root),
    }
