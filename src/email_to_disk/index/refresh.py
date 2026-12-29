"""Bring the index up to date after one correction or one people change, in place (W-62).

`corpus serve` rebuilt the whole index inside the request after each
correction and each people change: 19.9 s on 10,251 units. A correction
changes the rows of one unit; a people change none. What both change across
the archive is what `build.derive_across_units` derives from all units: the
people, the roles resolved to them, the copies, and the relations. So a
refresh rewrites the one unit, clears what is derived, and derives it again.

Ids stay stable: the unit keeps its id, and the person model reads the
participants in unit order, as a full build writes them. The unit's passages
and their full-text rows are kept, because a full-text row cannot be deleted
without its original text; the passages are cut again and compared with the
kept rows. If any differs, the refresh writes nothing and returns False, and
the caller rebuilds the whole index. It does the same when there is no index
of this version, or the index has no row for the unit, or SQLite refuses the
write (a locked file, or an I/O error on a mounted archive folder): the
rebuild writes in `TMPDIR`.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from email_to_disk.analysis.attribution import ABOUT_IN_QUOTE, conversation_members
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import UnitKind, read_unit_kind
from email_to_disk.index import trigram
from email_to_disk.index.record_roles import ROLE_ABOUT
from email_to_disk.index.build import (
    IndexStats,
    UnitBuild,
    current_prompt_ids,
    derive_across_units,
    index_unit,
)
from email_to_disk.index.freshness import PEOPLE_DIGEST_KEY
from email_to_disk.index.passage_rows import PassagesChanged, kept_passages
from email_to_disk.index.schema import INDEX_VERSION, index_path
from email_to_disk.settings import PipelineSettings

#: Each unit's own rows, by the column that names the unit; the order deletes children first.
_UNIT_TABLES = (
    "fts",
    "statements",
    "record_roles",
    "passage_roles",
    "corrections",
    "annotations",
    "all_participants",
    "all_action_items",
    "all_events",
    "documents",
)


def refresh_unit_records(
    storage: ArchiveStorage,
    unit_dir: Path,
    *,
    translation_languages: tuple[str, ...] = (),
    owner_addresses: tuple[str, ...] = (),
    actors_prompts: frozenset[str] | None = None,
) -> bool:
    """Rewrite one unit's rows after a correction, then derive across units again.

    False, with nothing written, when the caller must rebuild the whole index.
    """
    conn = _open_current(storage)
    if conn is None:
        return False
    try:
        unit = conn.execute(
            "SELECT id FROM units WHERE path = ?", (storage.relative_dir(unit_dir),)
        ).fetchone()
        if unit is None:
            return False
        unit_id = int(unit[0])
        metadata = ArchiveStorage.load_unit_metadata(
            unit_dir, archive_root=storage.archive_root
        )
        build = _unit_build(
            conn,
            storage,
            translation_languages=translation_languages,
            actors_prompts=actors_prompts,
            members=_members_for(storage, metadata),
        )
        with conn:
            kept = kept_passages(conn, unit_id)
            _delete_unit_rows(conn, unit_id)
            _clear_derived(conn)
            index_unit(
                conn, build, unit_dir, metadata, unit_id=unit_id, kept_passages=kept
            )
            _derive(conn, build, owner_addresses)
        return True
    except (PassagesChanged, sqlite3.Error):
        return False
    finally:
        conn.close()


def refresh_people(
    storage: ArchiveStorage, *, owner_addresses: tuple[str, ...] = ()
) -> bool:
    """Derive the people, roles, copies and relations again after ``people.json`` changed.

    False, with nothing written, when there is no index of this version or
    SQLite refuses the write; the caller then rebuilds.
    """
    conn = _open_current(storage)
    if conn is None:
        return False
    try:
        build = _unit_build(conn, storage)
        with conn:
            _clear_derived(conn)
            _derive(conn, build, owner_addresses)
        return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def refresh_unit_records_for(
    settings: PipelineSettings, storage: ArchiveStorage, unit_dir: Path
) -> bool:
    """`refresh_unit_records` with the settings `build.build_index_for` reads."""
    return refresh_unit_records(
        storage,
        unit_dir,
        translation_languages=(settings.translation.target_language,),
        owner_addresses=settings.archive_owner_addresses,
        actors_prompts=current_prompt_ids(settings),
    )


def refresh_people_for(settings: PipelineSettings, storage: ArchiveStorage) -> bool:
    """`refresh_people` with the owner addresses of the settings."""
    return refresh_people(storage, owner_addresses=settings.archive_owner_addresses)


def _open_current(storage: ArchiveStorage) -> sqlite3.Connection | None:
    """The index, when it exists and was built by this index version."""
    path = index_path(storage.base_path)
    if not path.exists():
        return None
    conn = sqlite3.connect(path)
    try:
        version = conn.execute(
            "SELECT value FROM meta WHERE key = 'index_version'"
        ).fetchone()
    except sqlite3.Error:
        version = None
    if version is None or version[0] != str(INDEX_VERSION):
        conn.close()
        return None
    return conn


def _unit_build(
    conn: sqlite3.Connection,
    storage: ArchiveStorage,
    *,
    translation_languages: tuple[str, ...] = (),
    actors_prompts: frozenset[str] | None = None,
    members: dict[str, tuple[str, ...]] | None = None,
) -> UnitBuild:
    stats = IndexStats()
    stats.fts_available = _has_table(conn, "fts")
    return UnitBuild(
        storage=storage,
        stats=stats,
        translation_languages=translation_languages,
        members=members or {},
        actors_prompts=actors_prompts,
        trigram_mode=trigram.mode(conn),
    )


def _members_for(
    storage: ArchiveStorage, metadata: dict | None
) -> dict[str, tuple[str, ...]]:
    """The archive's chat conversation members, read only for a chat unit, which cuts by them."""
    if read_unit_kind(metadata) is not UnitKind.CHAT:
        return {}
    return conversation_members(storage)


def _delete_unit_rows(conn: sqlite3.Connection, unit_id: int) -> None:
    """Every row of the unit but its passages and their full-text rows."""
    conn.execute(
        "DELETE FROM event_actors WHERE event_id IN "
        "(SELECT id FROM all_events WHERE unit_id = ?)",
        (unit_id,),
    )
    for table in _UNIT_TABLES:
        if table == "fts" and not _has_table(conn, "fts"):
            continue
        conn.execute(f"DELETE FROM {table} WHERE unit_id = ?", (unit_id,))
    conn.execute("DELETE FROM units WHERE id = ?", (unit_id,))


def _clear_derived(conn: sqlite3.Connection) -> None:
    """What `derive_across_units` writes, so it can write it again.

    An ``about`` row from a record's quote is derived; one from the model's
    actors or from the document stays, because only its unit writes it.
    """
    for table in ("mentions", "aliases", "shared_names", "people", "relations"):
        conn.execute(f"DELETE FROM {table}")
    conn.execute(
        "DELETE FROM record_roles WHERE role = ? AND evidence = ?",
        (ROLE_ABOUT, ABOUT_IN_QUOTE),
    )
    conn.execute("UPDATE statements SET quoted_from_unit = NULL, duplicate_of = NULL")
    conn.execute("UPDATE all_events SET owner_side = ''")


def _derive(
    conn: sqlite3.Connection, build: UnitBuild, owner_addresses: tuple[str, ...]
) -> None:
    """`derive_across_units`, then the counts and the digest the index's ``meta`` keeps."""
    people_file = derive_across_units(conn, build, owner_addresses=owner_addresses)
    events = conn.execute("SELECT count(*) FROM events").fetchone()[0]
    conn.executemany(
        "UPDATE meta SET value = ? WHERE key = ?",
        [
            (str(events), "events"),
            (str(build.stats.people.people), "people"),
            (str(build.stats.relations.total), "relations"),
            (people_file, PEOPLE_DIGEST_KEY),
        ],
    )


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    return (
        conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone()
        is not None
    )
