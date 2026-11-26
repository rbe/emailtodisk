"""Acquisition bookkeeping in SQLite: one row per message, one INSERT per message.

``export_state.json`` recorded the same facts and was rewritten in full after
every message - on purpose, so a Ctrl-C cost at most the message in flight.
Correct durability, quadratic cost: message N rewrote N mappings, so a 50k
message export wrote on the order of a billion mappings' worth of JSON to do
50k messages' worth of work. A transaction per message buys the same contract
at a constant price
([feature 14](../../../docs/features/14-scale-sqlite-state-and-sharding.md)).

**Not the read index.** ``.index.sqlite3`` is rebuilt wholesale and moved into
place, so write-path state kept in it would be destroyed by every
``corpus index`` - resume state included. This is a separate file, and
each IMAP stream gets its own, exactly as each stream had its own
``export_state.json`` (``PipelineSettings.tree_for``).

**Derived, not authoritative.** ``rebuild_from_tree`` reconstructs everything
the export needs from the ``unit_metadata.json`` files already on disk, which
is what keeps "losing this database is an inconvenience, not data loss" true by
construction rather than by assertion.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar
import sqlite3

from email_to_disk.archive import timestamps
from email_to_disk.archive.export_state import (
    EXPORT_STATE_SCHEMA_VERSION,
    ExportState,
    as_int,
    as_optional_int,
)
from email_to_disk.archive.units import UnitKind, _read_unit_kind

if TYPE_CHECKING:  # the real import is circular: storage re-exports this module
    from email_to_disk.archive.storage import ArchiveStorage

_Value = TypeVar("_Value")

#: A dotfile, for the same reason ``.index.sqlite3`` and ``.sidecars.json`` are:
#: ``is_pipeline_output`` excludes every name starting with a dot, so neither
#: this file nor the ``-wal``/``-shm`` sidecars that inherit its prefix can be
#: offered to an extractor as an attachment.
ACQUISITION_FILENAME = ".acquisition.sqlite3"

#: The shape of the tables below. Independent of ``EXPORT_STATE_SCHEMA_VERSION``,
#: which versions what an ``ExportState`` *means* rather than where it is kept.
ACQUISITION_SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    uid          INTEGER PRIMARY KEY,
    relative_dir TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS identities (
    identity     TEXT PRIMARY KEY,
    relative_dir TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS failed_uids (
    uid INTEGER PRIMARY KEY
);
"""


def acquisition_path(root: str | Path) -> Path:
    """Where one stream's acquisition store lives: beside its ``export_state.json``."""
    return Path(root) / ACQUISITION_FILENAME


class AcquisitionStore:
    """A stream's UID map, identity index and cursor, held in one SQLite file.

    The connection is opened lazily and the file is created only on first use,
    so constructing an ``ArchiveStorage`` over a directory never puts a database
    in it. That matters: ``mail_lives_at`` reads the file's
    presence as evidence that mail was exported here.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: sqlite3.Connection | None = None

    # ── Connection ────────────────────────────────────────────────────

    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            conn = sqlite3.connect(self.path, isolation_level="DEFERRED")
            try:
                # One writer, and a reader that wants the last committed message
                # rather than a torn one. A volume that refuses WAL keeps the
                # rollback journal, which is slower and just as correct.
                conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.DatabaseError:
                pass
            # The contract this replaces was "the state file is on disk before
            # the next message is fetched". Anything less than FULL would make
            # the new path faster than the old one by being less durable.
            conn.execute("PRAGMA synchronous=FULL")
            conn.executescript(SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)",
                (str(ACQUISITION_SCHEMA_VERSION),),
            )
            conn.commit()
            self._conn = conn
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    # ── Reading ───────────────────────────────────────────────────────

    def snapshot(self) -> ExportState:
        """The whole store as the in-memory state the export loop already uses.

        Read through the same coercions the JSON parser uses (audit ACQ-4): a
        meta value is text, and a ``uidvalidity`` that comes back as ``"9000"``
        must compare equal to the server's ``9000`` or the export treats the
        mailbox as a new UID namespace and supersedes every folder in it.
        """
        conn = self.connection()
        meta = {
            str(key): str(value)
            for key, value in conn.execute("SELECT key, value FROM meta")
        }
        return ExportState(
            schema_version=EXPORT_STATE_SCHEMA_VERSION,
            server=meta.get("server", ""),
            folder=meta.get("folder", ""),
            uidvalidity=as_optional_int(meta.get("uidvalidity")),
            highest_uid_seen=as_int(meta.get("highest_uid_seen"), 0),
            messages={
                str(uid): str(relative)
                for uid, relative in conn.execute(
                    "SELECT uid, relative_dir FROM messages ORDER BY uid"
                )
            },
            identities={
                str(identity): str(relative)
                for identity, relative in conn.execute(
                    "SELECT identity, relative_dir FROM identities ORDER BY identity"
                )
            },
            failed_uids=[
                int(row[0])
                for row in conn.execute("SELECT uid FROM failed_uids ORDER BY uid")
            ],
            last_run=meta.get("last_run") or None,
        )

    # ── Writing ───────────────────────────────────────────────────────

    def replace(self, state: ExportState) -> None:
        """Make the store say exactly what ``state`` says, in one transaction.

        The full sync, used once at the start of a run and once in its
        ``finally``. The per-message path below is the one that must stay O(1).
        """
        conn = self.connection()
        with conn:
            conn.execute("DELETE FROM messages")
            conn.execute("DELETE FROM identities")
            conn.execute("DELETE FROM failed_uids")
            conn.executemany(
                "INSERT OR REPLACE INTO messages (uid, relative_dir) VALUES (?, ?)",
                _numeric_pairs(state.messages),
            )
            conn.executemany(
                "INSERT OR REPLACE INTO identities (identity, relative_dir) VALUES (?, ?)",
                [(str(k), str(v)) for k, v in state.identities.items() if k],
            )
            conn.executemany(
                "INSERT OR REPLACE INTO failed_uids (uid) VALUES (?)",
                [(int(uid),) for uid in state.failed_uids],
            )
            _write_meta(
                conn,
                {
                    "schema_version": ACQUISITION_SCHEMA_VERSION,
                    "server": state.server,
                    "folder": state.folder,
                    "uidvalidity": state.uidvalidity,
                    "highest_uid_seen": state.highest_uid_seen,
                    "last_run": state.last_run or timestamps.now(),
                },
            )

    def record_success(
        self,
        uid: int,
        relative_dir: str,
        highest_uid_seen: int,
        identity: str = "",
    ) -> None:
        """One message landed: one transaction, no rewrite of the rest.

        The identity rides in the same commit. The JSON path wrote both in one
        file; two transactions would let a kill keep the UID and lose the
        identity, so a later UIDVALIDITY change would not find the folder it
        already holds.
        """
        conn = self.connection()
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO messages (uid, relative_dir) VALUES (?, ?)",
                (int(uid), str(relative_dir)),
            )
            conn.execute("DELETE FROM failed_uids WHERE uid = ?", (int(uid),))
            _write_meta(conn, {"highest_uid_seen": int(highest_uid_seen)})
            if identity:
                conn.execute(
                    "INSERT OR REPLACE INTO identities (identity, relative_dir) VALUES (?, ?)",
                    (str(identity), str(relative_dir)),
                )

    def record_failure(self, uid: int, highest_uid_seen: int) -> None:
        """One message did not land. The UID is remembered so the next run retries it."""
        conn = self.connection()
        with conn:
            conn.execute("DELETE FROM messages WHERE uid = ?", (int(uid),))
            conn.execute(
                "INSERT OR REPLACE INTO failed_uids (uid) VALUES (?)", (int(uid),)
            )
            _write_meta(conn, {"highest_uid_seen": int(highest_uid_seen)})

    def record_identity(self, identity: str, relative_dir: str) -> None:
        if not identity:
            return
        conn = self.connection()
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO identities (identity, relative_dir) VALUES (?, ?)",
                (str(identity), str(relative_dir)),
            )

    # ── Rebuild ───────────────────────────────────────────────────────

    def rebuild_from_tree(self, storage: "ArchiveStorage") -> ExportState:
        """Throw the store away and derive it again from the units on disk.

        One transaction, so an interrupted rebuild rolls back to what was there
        rather than leaving a half-populated UID map behind the name the export
        resumes from.
        """
        state = state_from_tree(storage)
        self.replace(state)
        return state


def _numeric_pairs(messages: dict[str, str]) -> list[tuple[int, str]]:
    """``{uid: path}`` with the keys that are not UIDs dropped, not guessed at."""
    pairs: list[tuple[int, str]] = []
    for key, value in messages.items():
        uid = as_optional_int(key)
        if uid is not None:
            pairs.append((uid, str(value)))
    return pairs


def _write_meta(conn: sqlite3.Connection, values: dict[str, object]) -> None:
    """Upsert meta rows. ``last_run`` arrives already stamped by
    ``email_to_disk.archive.timestamps`` - no module here reads its own clock."""
    conn.executemany(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        [
            (str(key), "" if value is None else str(value))
            for key, value in values.items()
        ],
    )


def state_from_tree(storage: "ArchiveStorage") -> ExportState:
    """What the archive itself says has been acquired.

    Everything here comes from ``unit_metadata.json``, which acquisition has
    written per unit since before this store existed - so an archive exported
    months ago rebuilds without a re-export.

    Two honest gaps. ``failed_uids`` cannot be reconstructed, because a failure
    left nothing on disk to read; the cost is retrying old failures once, which
    is inconvenience rather than loss. And ``server`` is only on units written
    since it was added to ``write_export_metadata``, so an older archive
    rebuilds with an empty server - which ``state_is_reusable`` treats as "no
    claim" rather than as a mismatch.

    ``folder`` and ``uidvalidity`` are taken from the mail units. When they
    disagree - a tree that was hand-merged, or one stream's units sitting under
    another's root - the value held by the most messages wins, because the
    alternative is discarding a UID map over one stray folder.
    """
    from email_to_disk.archive.storage import ArchiveStorage

    messages: dict[str, str] = {}
    identities: dict[str, str] = {}
    servers: Counter[str] = Counter()
    folders: Counter[str] = Counter()
    uidvalidities: Counter[int] = Counter()
    highest = 0

    for unit_dir in storage.list_unit_dirs():
        metadata = ArchiveStorage.load_unit_metadata(
            unit_dir, archive_root=storage.archive_root
        )
        if not metadata:
            continue
        relative = storage.relative_dir(unit_dir)

        identity = str(metadata.get("message_identity") or "")
        if identity:
            identities[identity] = relative

        if _read_unit_kind(metadata) is not UnitKind.MAIL:
            continue
        uid = as_optional_int(metadata.get("uid"))
        if uid is None:
            continue
        messages[str(uid)] = relative
        highest = max(highest, uid)

        server = str(metadata.get("server") or "")
        if server:
            servers[server] += 1
        folder = str(metadata.get("folder") or "")
        if folder:
            folders[folder] += 1
        uidvalidity = as_optional_int(metadata.get("uidvalidity"))
        if uidvalidity is not None:
            uidvalidities[uidvalidity] += 1

    return ExportState(
        schema_version=EXPORT_STATE_SCHEMA_VERSION,
        server=_most_common(servers) or "",
        folder=_most_common(folders) or "",
        uidvalidity=_most_common(uidvalidities),
        highest_uid_seen=highest,
        messages=messages,
        identities=identities,
        failed_uids=[],
        last_run=timestamps.now(),
    )


def _most_common(counts: Counter[_Value]) -> _Value | None:
    return counts.most_common(1)[0][0] if counts else None
