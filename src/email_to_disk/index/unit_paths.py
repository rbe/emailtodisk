"""Archive-relative paths the index lists for a unit folder name (W-64).

A write request of ``corpus serve`` names its unit by folder name. Listing
every unit folder to find that one name cost 85 to 100 ms per request on
2,250 units; the index already holds every path, so one query answers it.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from email_to_disk.index.schema import INDEX_VERSION, index_path


def indexed_unit_paths(archive_root: Path, name: str) -> list[str]:
    """Each ``units.path`` whose last component is ``name``.

    Empty when there is no index, when it has another version, or when it
    cannot be read: the caller then lists the folders instead.
    """
    path = index_path(archive_root)
    if not path.exists():
        return []
    try:
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        if conn.execute("PRAGMA user_version").fetchone()[0] != INDEX_VERSION:
            return []
        rows = conn.execute(
            "SELECT path FROM units WHERE path = ? OR path LIKE ? ESCAPE '\\'",
            (name, "%/" + _like_literal(name)),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return sorted(str(row[0]) for row in rows if str(row[0]).rsplit("/", 1)[-1] == name)


def _like_literal(text: str) -> str:
    """``text`` with the LIKE wildcards ``%`` and ``_`` matched as themselves."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
