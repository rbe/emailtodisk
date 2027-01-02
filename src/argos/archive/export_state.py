"""IMAP export bookkeeping as an in-memory snapshot.

Persistence is ``.acquisition.sqlite3`` (feature 14b). A leftover
``export_state.json`` is still *read* so an archive exported before that
wave resumes rather than re-fetching; nothing writes the JSON any more.
"""

from dataclasses import dataclass, field
from typing import Any


EXPORT_STATE_SCHEMA_VERSION = 1


def as_optional_int(value: Any) -> int | None:
    """An integer, or None when the JSON value is missing or not a number.

    ``bool`` is a subclass of ``int`` in Python; a JSON ``true`` must not
    become UIDVALIDITY 1. A quoted ``"9000"`` must become 9000, or a string
    ``uidvalidity`` compares unequal to the server's int and the export
    treats the whole mailbox as a new namespace (audit ACQ-4).
    """
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text.lstrip("+-").isdigit():
            return int(text)
    return None


def as_int(value: Any, default: int = 0) -> int:
    parsed = as_optional_int(value)
    return default if parsed is None else parsed


def as_int_list(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    found: list[int] = []
    for item in value:
        parsed = as_optional_int(item)
        if parsed is not None:
            found.append(parsed)
    return found


@dataclass
class ExportState:
    """IMAP export bookkeeping: UID map, identity index, and resume cursor.

    Held in memory for one run; ``AcquisitionStore`` is what survives it.

    ``uidvalidity`` is the server's UIDVALIDITY for ``folder`` at the time the
    UIDs below were recorded. If the server reports a different value, every
    stored UID refers to a different message and the whole state must be
    discarded (see ``mail_exporter.export_emails``).

    ``messages`` maps a UID (as a string, because JSON object keys are always
    strings) to the exported folder path *relative to* the mailbox root, so the
    mailbox stays movable.
    """

    schema_version: int = EXPORT_STATE_SCHEMA_VERSION
    server: str = ""
    folder: str = ""
    uidvalidity: int | None = None
    highest_uid_seen: int = 0
    messages: dict[str, str] = field(default_factory=dict)
    #: Message identity -> exported folder, relative to the mailbox root. The
    #: UID map above answers "have I fetched this UID", which is a question
    #: about the server; this answers "do I already have this message", which is
    #: a question about the message and survives a UID namespace being reissued
    #: or a Date-less message being re-exported (feature 5, bugs 7 and 26).
    #:
    #: Not covered by ``schema_version``: it defaults to empty, an older state
    #: file loads without it, and it fills in as messages are exported. Bumping
    #: the version would invalidate the whole state and force a full re-export
    #: to gain an index that can be rebuilt from the folders themselves.
    identities: dict[str, str] = field(default_factory=dict)
    failed_uids: list[int] = field(default_factory=list)
    last_run: str | None = None

    def matches(self, server: str, folder: str, uidvalidity: int | None) -> bool:
        """True when this state was recorded for the same mailbox and UID namespace."""
        return (
            self.schema_version == EXPORT_STATE_SCHEMA_VERSION
            and self.server == server
            and self.folder == folder
            and uidvalidity is not None
            and self.uidvalidity == uidvalidity
        )

    def record_success(self, uid: int, relative_dir: str) -> None:
        self.messages[str(uid)] = relative_dir
        self.highest_uid_seen = max(self.highest_uid_seen, uid)
        if uid in self.failed_uids:
            self.failed_uids.remove(uid)

    def record_failure(self, uid: int) -> None:
        self.messages.pop(str(uid), None)
        self.highest_uid_seen = max(self.highest_uid_seen, uid)
        if uid not in self.failed_uids:
            self.failed_uids.append(uid)

    def path_for(self, uid: int) -> str | None:
        return self.messages.get(str(uid))

    def record_identity(self, identity: str, relative_dir: str) -> None:
        if identity:
            self.identities[identity] = relative_dir

    def path_for_identity(self, identity: str) -> str | None:
        return self.identities.get(identity) if identity else None
