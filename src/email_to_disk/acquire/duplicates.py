"""Find and set aside message folders that were exported more than once.

Why this exists. Export walks the UIDs in one IMAP folder and writes one
directory per UID. ``message_id`` is recorded in ``export_metadata.json`` but
was never compared to anything, so a message sitting in that folder under two
UIDs - a thread dragged back in by a mail client, a re-import, a migration -
became two complete exports. Measured on a real archive: 13 of 434 messages,
each one analysed twice and each of its events landing in the timeline twice.

Two refusals shape this, both about not trusting a header alone:

- **A matching Message-ID is not enough to act on.** It is trivially forgeable
  and some mailers reuse them. The bodies must match too, and so must the
  attachments (review RC19: two invoices under one Message-ID and one covering
  text differ only by the PDF). When either does not, the group is reported
  and left exactly where it is - that disagreement is the interesting finding,
  not an obstacle to clearing it.
- **Nothing is deleted, ever.** Redundant folders are moved into the hidden
  ``.superseded-`` area that ``supersede_unit_dirs`` already uses for the
  UIDVALIDITY case. Later stages skip hidden directories, so the copy leaves
  the pipeline while staying on disk for the user.

Dry run by default. Reading is free and reversible; moving is neither.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from email.parser import BytesHeaderParser
import email
import hashlib
import json
import re
from pathlib import Path

from email_to_disk.acquire.mime import (
    MESSAGE_POLICY,
    collect_body,
    folder_attachments_digest,
    parse_message_id,
)
from email_to_disk.archive.html_text import html_to_text
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive.storage import BODY_FILENAME, ArchiveStorage

_TRAILING_UID = re.compile(r"_(\d+)$")


@dataclass(frozen=True)
class Export:
    """One exported message folder, reduced to what deduping needs."""

    relative: str
    message_id: str
    body_digest: str
    uid: int
    #: ``imap.attachments_digest``; "" when it could not be read. Filled in only
    #: for folders that share a Message-ID, since only those are compared.
    attachments_digest: str = ""


@dataclass(frozen=True)
class DuplicateGroup:
    """Several folders claiming one Message-ID."""

    message_id: str
    keep: Export
    redundant: tuple[Export, ...]
    bodies_agree: bool
    #: False also when any copy's attachments could not be read: an unreadable
    #: ``.eml`` is no evidence that two folders hold the same files.
    attachments_agree: bool = True

    @property
    def actionable(self) -> bool:
        return self.bodies_agree and self.attachments_agree

    @property
    def why_untouched(self) -> str:
        """What disagrees, for the report; "" for an actionable group."""
        unread = sum(
            1 for e in (self.keep, *self.redundant) if not e.attachments_digest
        )
        differing = [] if self.bodies_agree else ["bodies"]
        if not self.attachments_agree and not unread:
            differing.append("attachments")
        reasons = [f"whose {' and '.join(differing)} DIFFER"] if differing else []
        if unread:
            copies = "copy" if unread == 1 else "copies"
            reasons.append(f"whose attachments could not be read for {unread} {copies}")
        return ", ".join(reasons)


def _uid_of(relative: str) -> int:
    """The UID the folder name ends with; -1 when it carries none.

    Used only to decide which copy to keep - the lowest UID is the earliest
    arrival, so it is the one existing analyses and timelines already point at.
    """
    match = _TRAILING_UID.search(Path(relative).name)
    return int(match.group(1)) if match else -1


def _message_id(folder: Path) -> str:
    """The Message-ID this folder claims, normalised the same way export stores it.

    Metadata and the ``.eml`` used to be two sources with two normalisations:
    ``str.strip()`` (brackets kept) versus ``BytesHeaderParser()`` under
    Compat32. A quoted ``<id@x>`` and a bare ``id@x`` then looked like two
    messages, so ``dedupe`` missed the pair it exists to find (audit ACQ-5).
    """
    metadata = ArchiveStorage.unit_metadata_path(folder)
    if metadata.is_file():
        try:
            stored = json.loads(metadata.read_text(encoding="utf-8")).get("message_id")
            parsed = parse_message_id(None if stored is None else str(stored))
            if parsed:
                return parsed
        except (OSError, json.JSONDecodeError):
            pass
    eml = folder / "email.eml"
    if not eml.is_file():
        return ""
    try:
        with eml.open("rb") as handle:
            header = (
                BytesHeaderParser(policy=MESSAGE_POLICY).parse(handle).get("Message-ID")
            )
        return parse_message_id(None if header is None else str(header))
    except OSError:
        return ""


def _body_digest(folder: Path) -> str:
    """A hash of the message's readable text, whitespace-normalised.

    Prefers the exported ``message_body.txt`` because that is what every later
    stage actually reads; falls back to deriving the body from the stored
    ``email.eml``. Raw ``.eml`` bytes are deliberately NOT hashed: two copies of
    one message routinely differ in Received and X- headers the server added on
    each delivery, which would make every real duplicate look like a conflict.
    """
    body = folder / BODY_FILENAME
    text = ""
    if body.is_file():
        try:
            text = body.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
    if not text.strip():
        eml = folder / "email.eml"
        if eml.is_file():
            try:
                message = email.message_from_bytes(eml.read_bytes())
                plain, html = collect_body(message)
                text = plain.strip() or html_to_text(html)
            except (OSError, UnicodeDecodeError):
                text = ""
    normalised = " ".join(text.split())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def _attachments_digest(folder: Path) -> str:
    """The folder's attachments digest: recorded by export, else read from ``email.eml``.

    Every folder exported before the field existed has none, and those are the
    folders a re-import duplicated, so the ``.eml`` is parsed for them - offline,
    and only for folders that share a Message-ID with another. Returns "" when
    neither source can be read, which the caller treats as disagreement.
    """
    stored: dict = {}
    metadata = ArchiveStorage.unit_metadata_path(folder)
    if metadata.is_file():
        try:
            stored = json.loads(metadata.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            stored = {}
    return folder_attachments_digest(folder, stored)


def scan(settings: PipelineSettings) -> tuple[list[DuplicateGroup], int, int]:
    """``(groups, scanned, without_message_id)``. Reads only; writes nothing."""
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    # Resolved on both sides: list_unit_dirs returns absolute paths while
    # output_dir is whatever the user typed, so relative_to on the raw pair
    # raises for any relative --dir. The relative form is what
    # supersede_unit_dirs joins back onto base_path.
    root = Path(settings.output_dir).resolve()
    by_id: dict[str, list[Export]] = defaultdict(list)
    scanned = without_id = 0

    for folder in storage.list_unit_dirs():
        if not (folder / "email.eml").is_file():
            continue
        scanned += 1
        relative = str(Path(folder).resolve().relative_to(root))
        message_id = _message_id(folder)
        if not message_id:
            without_id += 1
            continue
        by_id[message_id].append(
            Export(
                relative=relative,
                message_id=message_id,
                body_digest=_body_digest(folder),
                uid=_uid_of(relative),
            )
        )

    groups: list[DuplicateGroup] = []
    for message_id, exports in sorted(by_id.items()):
        if len(exports) < 2:
            continue
        # Lowest UID first, so the survivor is the earliest arrival. A folder
        # with no parseable UID sorts last and is never chosen as the keeper
        # over one that has one, because -1 would win otherwise.
        ordered = sorted(exports, key=lambda e: (e.uid < 0, e.uid, e.relative))
        ordered = [
            replace(e, attachments_digest=_attachments_digest(root / e.relative))
            for e in ordered
        ]
        digests = {e.body_digest for e in exports}
        attachments = {e.attachments_digest for e in ordered}
        groups.append(
            DuplicateGroup(
                message_id=message_id,
                keep=ordered[0],
                redundant=tuple(ordered[1:]),
                bodies_agree=len(digests) == 1,
                attachments_agree=len(attachments) == 1 and "" not in attachments,
            )
        )
    return groups, scanned, without_id


def dedupe_mailbox(settings: PipelineSettings, apply: bool = False) -> int:
    """Report duplicate exports, and optionally move the redundant ones aside."""
    groups, scanned, without_id = scan(settings)

    print(
        f"{scanned} exported message folder(s) scanned, {without_id} with no Message-ID."
    )
    if not groups:
        print("No Message-ID was exported more than once.")
        return 0

    actionable = [g for g in groups if g.actionable]
    conflicts = [g for g in groups if not g.actionable]
    redundant_count = sum(len(g.redundant) for g in actionable)

    print(
        f"{len(groups)} Message-ID(s) exported more than once"
        f" -> {redundant_count} redundant folder(s).\n"
    )

    for group in actionable:
        print(f"{group.message_id}")
        print(f"    keep       {group.keep.relative}")
        for extra in group.redundant:
            print(f"    supersede  {extra.relative}")

    for group in conflicts:
        # Same identifier, different text or files. Never resolved
        # automatically: one of these is a message we would otherwise destroy
        # on the strength of a header anyone can write.
        print(
            f"\n⚠️  {group.message_id} appears in {len(group.redundant) + 1} folders"
            f" {group.why_untouched}. Left untouched - inspect these by hand:"
        )
        for export in (group.keep, *group.redundant):
            print(f"    {export.relative}")

    if not apply:
        print(
            f"\nDry run: nothing was moved. Re-run with --apply to move"
            f" {redundant_count} folder(s) into a hidden .superseded- directory."
        )
        return 0

    if not redundant_count:
        print("\nNothing to move.")
        return 0

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    storage.supersede_unit_dirs(
        [extra.relative for group in actionable for extra in group.redundant],
        label="duplicate-message-ids",
    )
    print(
        "\nThe superseded folders are hidden from every later stage but still on disk."
        "\nRun 'render' to rebuild MASTER_TIMELINE.md without them - no model calls."
    )
    return 0
