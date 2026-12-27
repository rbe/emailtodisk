"""``chat_state.json``: what import-chat froze for a conversation, found by more than its name.

**A conversation is its name, its fingerprint and its platform.** ``read_conversation``
names a conversation after the directory it was handed, so a WhatsApp "Anna" and a
Telegram "Anna" - or two exports unzipped into folders of one name - arrive under
one name. Keyed by the name alone, the second inherited the first's frozen
threshold, and its ``--refresh`` was refused as "a different conversation" for as
long as the first was in the archive. So each entry records the conversation it
stands for (``conversation``, ``conversation_fingerprint``, ``platform``), and an
import finds its own by evidence, strongest first (``conversation_entry``):

1. the entry that records this export's fingerprint;
2. one whose bursts this export begins, cut at that entry's threshold: the same
   conversation read differently since (a parser fix, a short conversation that
   grew), or an entry frozen before fingerprints existed;
3. one none of whose bursts are left: nothing says it is another conversation, so
   the name decides, as it always did;
4. a copy of the threshold under the name, when this conversation's bursts are in
   the archive and it has no entry of its own (below);
5. for ``--reparse``, which states that this export is the conversation under its
   name, the one entry that could be;
6. otherwise none: the import freezes a new entry beside the others.

An entry that records another messenger, or whose bursts do, is never this
export's: a conversation is exported by one messenger.

**A name-keyed file is read, not migrated.** The first conversation under a name
keeps the key ``<name>`` and the flat shape every earlier version wrote and read;
another conversation's entry is stored as ``<name>#<fingerprint id>`` with
``conversation`` naming it, the id ``corpus nest`` lists a conversation by. Until
now every conversation under a name was segmented at the one threshold frozen
there, so one whose bursts are in the archive and that has no entry of its own
takes a copy of it (``INHERITED``) rather than deriving another: a re-derived
threshold would move the boundaries its bursts were cut at. The entry it was
copied from is never overwritten.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import json
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from email_to_disk.acquire.chat.settling import recorded_platform
from email_to_disk.archive import timestamps
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.nest_platform import SHORT_ID
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import write_json_document

if TYPE_CHECKING:
    from email_to_disk.acquire.chat.importer import StoredBurst

#: Where frozen per-conversation thresholds live, at the archive root.
CHAT_STATE_FILENAME = "chat_state.json"

#: How ``conversation_entry`` found an entry: the numbered steps above.
FINGERPRINT = "fingerprint"
BEGUN = "begun"
ORPHANED = "orphaned"
INHERITED = "inherited"
VOUCHED = "vouched"

#: The fields a copied threshold carries over from the entry it was frozen in.
_THRESHOLD_FIELDS = ("threshold_seconds", "frozen_at", "messages_at_freeze")


class ChatStateUnreadable(SystemExit):
    """``chat_state.json`` exists and cannot be read. Exits 1 and prints why.

    Read as empty, it would be written over, and each frozen threshold and
    fingerprint would be lost.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class Entry:
    """One conversation's record in ``chat_state.json``, and how it was found."""

    #: Where the record is stored, or will be once the import writes it.
    key: str
    record: dict
    #: ``FINGERPRINT`` ... ``VOUCHED``, or "" for a conversation this file has
    #: no entry for: ``record`` is then empty and nothing is written for it
    #: until ``freeze_threshold``.
    found: str = ""

    @property
    def threshold(self) -> timedelta | None:
        seconds = self.record.get("threshold_seconds")
        return (
            timedelta(seconds=float(seconds))
            if isinstance(seconds, (int, float))
            else None
        )

    @property
    def fingerprint(self) -> str:
        return _fingerprint(self.record)


def _state_path(storage: ArchiveStorage) -> Path:
    return storage.base_path / CHAT_STATE_FILENAME


def load_chat_state(storage: ArchiveStorage) -> dict:
    """The stored entries; empty only when there is no file yet."""
    path = _state_path(storage)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):  # ValueError: not JSON, or not UTF-8
        payload = None
    if not isinstance(payload, dict):
        raise ChatStateUnreadable(
            f"{shown_path(path, storage.archive_root)} exists but is not readable "
            "JSON. Fix it by hand."
        )
    return payload


def write_state(storage: ArchiveStorage, state: dict) -> None:
    storage.base_path.mkdir(parents=True, exist_ok=True)
    write_json_document(_state_path(storage), state)


def _fingerprint(record: dict) -> str:
    return str(record.get("conversation_fingerprint") or "")


def entries_for(state: dict, name: str) -> list[tuple[str, dict]]:
    """Every entry for a conversation called ``name``, in file order.

    An entry written before conversations shared a name has no ``conversation``
    field: its key is the name.
    """
    return [
        (key, record)
        for key, record in state.items()
        if isinstance(record, dict) and str(record.get("conversation") or key) == name
    ]


def _may_be(record: dict, named: list[StoredBurst], platform: str) -> bool:
    """Whether nothing says this entry is another messenger's conversation."""
    if recorded_platform(record) not in ("", platform):
        return False
    stored = _fingerprint(record)
    return not stored or not any(
        burst.fingerprint == stored
        and recorded_platform(burst.metadata) not in ("", platform)
        for burst in named
    )


def conversation_entry(
    state: dict,
    name: str,
    fingerprint: str,
    platform: str,
    named: list[StoredBurst],
    compatible: list[StoredBurst],
    begins: Callable[[timedelta, list[StoredBurst]], bool],
    *,
    vouched: bool = False,
) -> Entry:
    """This export's entry, by the evidence the module docstring orders. Reads only.

    ``named`` is every burst under the name and ``compatible`` those not shown
    to be another messenger's. ``begins(threshold, bursts)`` says whether this
    export, cut at ``threshold``, begins a burst where one of ``bursts`` begins.
    ``vouched`` is ``--reparse``.
    """
    candidates = [
        (key, record)
        for key, record in entries_for(state, name)
        if _may_be(record, named, platform)
    ]
    for key, record in candidates:
        if _fingerprint(record) == fingerprint:
            return Entry(key, record, FINGERPRINT)
    for key, record in candidates:
        own = [
            burst for burst in compatible if burst.fingerprint == _fingerprint(record)
        ]
        threshold = Entry(key, record).threshold
        if own and threshold is not None and begins(threshold, own):
            return Entry(key, record, BEGUN)
    for key, record in candidates:
        if not any(burst.fingerprint == _fingerprint(record) for burst in named):
            return Entry(key, record, ORPHANED)
    inherited = _inherited(state, name, fingerprint, compatible, begins)
    if inherited is not None:
        return inherited
    if vouched and len(candidates) == 1:
        key, record = candidates[0]
        return Entry(key, record, VOUCHED)
    return Entry(new_key(state, name, fingerprint), {})


def _inherited(
    state: dict,
    name: str,
    fingerprint: str,
    compatible: list[StoredBurst],
    begins: Callable[[timedelta, list[StoredBurst]], bool],
) -> Entry | None:
    """A copy of the threshold under ``<name>``, for a conversation it already cut.

    Its bursts are in the archive when they record this export's fingerprint,
    or record none and this export, cut at that threshold, begins one of them.
    """
    shared = state.get(name)
    if not isinstance(shared, dict):
        return None
    threshold = Entry(name, shared).threshold
    if threshold is None:
        return None
    if not any(burst.fingerprint == fingerprint for burst in compatible) and not begins(
        threshold, [burst for burst in compatible if not burst.fingerprint]
    ):
        return None
    record = {field: shared[field] for field in _THRESHOLD_FIELDS if field in shared}
    record["threshold_from"] = name
    return Entry(new_key(state, name, fingerprint), record, INHERITED)


def new_key(state: dict, name: str, fingerprint: str) -> str:
    """``<name>`` while it is free, else ``<name>#<id>``: where a new entry is stored."""
    key = name if name not in state else f"{name}#{fingerprint[:SHORT_ID]}"
    number = 2
    while key in state:
        key = f"{name}#{fingerprint[:SHORT_ID]}-{number}"
        number += 1
    return key


def _stamp(entry: Entry, name: str, fingerprint: str, platform: str) -> bool:
    """Fill what the entry does not say yet; True when that changed it.

    Only ever fills a gap. Replacing a stored fingerprint with the incoming one
    would let a colliding export authorise itself on the next run, which is the
    whole thing the guard is for; ``replace_fingerprint`` is the one exception.
    """
    record = entry.record
    changed = False
    if entry.key != name and record.get("conversation") != name:
        record["conversation"] = name
        changed = True
    for field, value in (
        ("conversation_fingerprint", fingerprint),
        ("platform", platform),
    ):
        if value and not record.get(field):
            record[field] = value
            changed = True
    return changed


def freeze_threshold(
    storage: ArchiveStorage,
    state: dict,
    entry: Entry,
    name: str,
    threshold: timedelta,
    messages: int,
    *,
    fingerprint: str = "",
    platform: str = "",
) -> None:
    entry.record.update(
        {
            "threshold_seconds": threshold.total_seconds(),
            # Which conversation this entry stands for. The name is a folder
            # basename, so without these a second export unzipped under the
            # same name would inherit a threshold derived from someone else's
            # gaps.
            "conversation_fingerprint": fingerprint,
            "platform": platform,
            # Kept for a reader wondering why a conversation segments the way it
            # does. Nothing reads them back: the threshold is the decision, and
            # re-deriving it from these would be the recomputation this avoids.
            "frozen_at": timestamps.now(),
            "messages_at_freeze": messages,
        }
    )
    _stamp(entry, name, fingerprint, platform)
    state[entry.key] = entry.record
    write_state(storage, state)


def remember_fingerprint(
    storage: ArchiveStorage,
    state: dict,
    entry: Entry,
    name: str,
    fingerprint: str,
    platform: str = "",
) -> None:
    """Fill in the fingerprint and platform beside a threshold frozen before they existed.

    An ``INHERITED`` entry is stored here for the first time.
    """
    stored = state.get(entry.key) is entry.record
    if _stamp(entry, name, fingerprint, platform) or not stored:
        state[entry.key] = entry.record
        write_state(storage, state)


def replace_fingerprint(
    storage: ArchiveStorage,
    state: dict,
    entry: Entry,
    name: str,
    fingerprint: str,
    platform: str = "",
) -> None:
    """Record a re-parsed conversation's digest: the one path that replaces a stored one.

    ``remember_fingerprint`` only fills a gap, so that a colliding export cannot
    authorise itself on the next run. ``--reparse`` is the operator stating that
    this export is the conversation, so its digest takes the old one's place;
    the old one is kept beside it for a reader asking what changed.
    """
    record = entry.record
    previous = _fingerprint(record)
    record["conversation_fingerprint"] = fingerprint
    if previous and previous != fingerprint:
        record["replaced_fingerprint"] = previous
    record["reparsed_at"] = timestamps.now()
    _stamp(entry, name, fingerprint, platform)
    state[entry.key] = record
    write_state(storage, state)


def fill_backfilled(
    storage: ArchiveStorage, state: dict, name: str, fingerprint: str
) -> None:
    """``--backfill-fingerprints``: name the conversation of an entry that names none.

    Never creates an entry, and leaves the name's entries alone when one of
    them already records this fingerprint: a second entry for it would leave
    the conversation with two thresholds to be found by.
    """
    entries = entries_for(state, name)
    if any(_fingerprint(record) == fingerprint for _key, record in entries):
        return
    for _key, record in entries:
        if not _fingerprint(record):
            record["conversation_fingerprint"] = fingerprint
            write_state(storage, state)
            return
