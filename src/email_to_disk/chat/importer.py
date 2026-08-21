"""`import-chat`: a conversation export becomes analysis units.

The third acquisition stage, beside `export` (IMAP) and `import` (a directory),
and the one that finally makes [feature 9](../../../docs/features/09-source-abstraction.md)'s
seam carry three implementations rather than two. It does exactly what that page
says a Source does - enumerate, segment, identify, materialise - and owns no
extraction: media referenced by the conversation are copied in as files and the
registry converts them, the same as any attachment.

**Each segment is materialised as a real document, and that is a constraint
rather than a detail.** `verify_analysis` checks every quote against a mapping
of filename to text, so a record citing a segment that only ever existed in
memory is unverifiable by construction - every quote in a chat analysis would
fail for the wrong reason. The segment is therefore written as the unit's body
before anything reads it.

**The threshold is frozen on first import.** Re-computing it against a larger
gap distribution when new messages arrive would move boundaries in history and
invalidate `analysis.json` files already paid for, so the value derived the
first time is stored and reused. Appending to a conversation still changes the
*last* segment, because it was open when it was written; every earlier one is
stable.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil

from email_to_disk.chat import telegram, whatsapp
from email_to_disk.chat.messages import ChatMessage, Conversation
from email_to_disk.chat.segmentation import Segment, adaptive_threshold, segment
from email_to_disk.identity import digest_text, identity_for_documents
from email_to_disk import timestamps
from email_to_disk.context_block import CONTEXT_BEGIN, CONTEXT_END
from email_to_disk.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)

#: Where frozen per-conversation thresholds live, at the archive root.
CHAT_STATE_FILENAME = "chat_state.json"

#: Messages of the previous segment carried into the next one for context.
DEFAULT_OVERLAP = 3


@dataclass
class ImportReport:
    conversation: str = ""
    segments: int = 0
    imported: int = 0
    already_present: int = 0
    threshold: timedelta = timedelta()
    threshold_was_frozen: bool = False
    media_copied: int = 0
    media_missing: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Recognising an export
# ---------------------------------------------------------------------------


def read_conversation(source: Path) -> Conversation | None:
    """Parse whatever kind of export ``source`` is, or None if it is neither.

    Recognised by structure rather than by being told: a Telegram export is a
    directory of ``messages*.html``, a WhatsApp export is a ``_chat.txt`` (or a
    directory holding one, which is what unzipping the export gives you).
    """
    source = Path(source)
    if source.is_file() and source.suffix.lower() == ".txt":
        return whatsapp.parse_chat(
            source.read_text(encoding="utf-8", errors="ignore"), name=source.parent.name
        )
    if not source.is_dir():
        return None
    if any(source.glob("messages*.html")):
        return telegram.parse_export(source)
    chats = sorted(source.glob("*_chat.txt")) or sorted(source.glob("*.txt"))
    if chats:
        return whatsapp.parse_chat(
            chats[0].read_text(encoding="utf-8", errors="ignore"), name=source.name
        )
    return None


# ---------------------------------------------------------------------------
# The frozen threshold
# ---------------------------------------------------------------------------


def _state_path(storage: ArchiveStorage) -> Path:
    return storage.base_path / CHAT_STATE_FILENAME


def load_chat_state(storage: ArchiveStorage) -> dict:
    try:
        payload = json.loads(_state_path(storage).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def frozen_threshold(state: dict, conversation: str) -> timedelta | None:
    entry = state.get(conversation)
    if not isinstance(entry, dict):
        return None
    seconds = entry.get("threshold_seconds")
    return timedelta(seconds=float(seconds)) if isinstance(seconds, (int, float)) else None


def freeze_threshold(
    storage: ArchiveStorage, state: dict, conversation: str, threshold: timedelta, messages: int
) -> None:
    state[conversation] = {
        "threshold_seconds": threshold.total_seconds(),
        # Kept for a reader wondering why a conversation segments the way it
        # does. Nothing reads them back: the threshold is the decision, and
        # re-deriving it from these would be the recomputation this avoids.
        "frozen_at": timestamps.now(),
        "messages_at_freeze": messages,
    }
    storage.base_path.mkdir(parents=True, exist_ok=True)
    _state_path(storage).write_text(json.dumps(state, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Materialising one segment
# ---------------------------------------------------------------------------


def _line(message: ChatMessage) -> str:
    who = message.sender or "(system)"
    return f"[{message.sent_at:%Y-%m-%d %H:%M}] {who}: {message.text}".rstrip()


def render_segment(conversation: str, part: Segment, index: int, total: int) -> str:
    """The unit's body text: what a quote will be checked against.

    Context from the previous segment is included and **marked**, because the
    reference it exists to resolve - "wie besprochen" - is unreadable without
    it. The marking is no longer advisory: ``context_block.split_context``
    lifts the marked block out of the extraction region when the prompt is
    built, so the model is given it as background and told it may not extract
    from it. The block stays in the file either way - removing it would break
    the quote check for anything that legitimately cites it, and throw away
    readable history for a human opening the folder.
    """
    head = [
        f"# {conversation}",
        f"# Segment {index} of {total}: {part.started_at:%Y-%m-%d %H:%M}"
        f" to {part.ended_at:%Y-%m-%d %H:%M}",
        "",
    ]
    if part.context:
        head += [
            CONTEXT_BEGIN,
            *(_line(m) for m in part.context),
            CONTEXT_END,
        ]
    return "\n".join([*head, *(_line(m) for m in part.messages), ""])


def segment_identity(conversation: str, body: str) -> str:
    return identity_for_documents({conversation: digest_text(body)})


def _copy_media(part: Segment, source_root: Path, unit_dir: Path, report: ImportReport) -> list[str]:
    """Bring in the files this segment refers to, if the export included them."""
    copied: list[str] = []
    for message in part.messages:
        for name in message.attachments:
            candidate = source_root / name
            if not candidate.is_file():
                report.media_missing.append(name)
                continue
            destination = unit_dir / Path(name).name
            if not destination.exists():
                shutil.copy2(candidate, destination)
                report.media_copied += 1
            copied.append(destination.name)
    return copied


def import_segment(
    storage: ArchiveStorage,
    conversation: Conversation,
    part: Segment,
    index: int,
    total: int,
    source_root: Path,
    known: dict[str, str],
    report: ImportReport,
) -> str:
    body = render_segment(conversation.name, part, index, total)
    identity = segment_identity(conversation.name, body)
    if identity in known:
        return "already_present"

    unit_dir = storage.create_unit_dir(
        part.started_at, f"{conversation.name} {index:04d}", f"c{identity[7:15]}"
    )
    (unit_dir / BODY_FILENAME).write_text(body, encoding="utf-8")
    media = _copy_media(part, source_root, unit_dir, report)

    metadata = {
        "kind": UnitKind.CHAT.value,
        "conversation": conversation.name,
        "segment": index,
        "segments_total": total,
        "title": f"{conversation.name} {index}/{total}",
        "subject": f"{conversation.name} {part.started_at:%Y-%m-%d}",
        # The export states when each line was sent, so this is a real
        # timestamp - unlike an imported file's mtime, which is not.
        "date": timestamps.stamp(part.started_at),
        "date_synthesised": False,
        "ended_at": timestamps.stamp(part.ended_at),
        # Ground truth in the same sense mail headers are: the export says who
        # spoke, so it is never left to the model (schema 7's ParticipantSource).
        "participants": list(part.participants),
        "source_path": str(source_root),
        "documents": [BODY_FILENAME, *media],
        "message_identity": identity,
        "content_digest": identity[7:] if identity.startswith("sha256:") else "",
    }
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    known[identity] = storage.relative_dir(unit_dir)
    return "imported"


# ---------------------------------------------------------------------------
# The driver
# ---------------------------------------------------------------------------


def existing_identities(storage: ArchiveStorage) -> dict[str, str]:
    found: dict[str, str] = {}
    for unit_dir in storage.list_unit_dirs():
        metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
        identity = str(metadata.get("message_identity", "") or "")
        if identity:
            found.setdefault(identity, storage.relative_dir(unit_dir))
    return found


def run_chat_import(
    settings,
    source: str | Path,
    *,
    dry_run: bool = False,
    overlap: int = DEFAULT_OVERLAP,
) -> ImportReport:
    """`email-pipeline import-chat --from DIR`. Writes only inside the archive."""
    source_root = Path(source).expanduser()
    conversation = read_conversation(source_root)
    report = ImportReport()
    if conversation is None:
        print(
            f"Nothing to import: {source_root} is neither a WhatsApp _chat.txt nor a "
            f"Telegram export directory."
        )
        return report
    if not conversation.messages:
        print(f"Nothing to import: {source_root} holds no readable messages.")
        return report

    storage = ArchiveStorage(settings.output_dir)
    state = load_chat_state(storage)
    threshold = frozen_threshold(state, conversation.name)
    report.threshold_was_frozen = threshold is not None
    if threshold is None:
        threshold = adaptive_threshold(conversation.messages)

    parts = segment(conversation.messages, threshold, overlap_messages=overlap)
    report.conversation = conversation.name
    report.segments = len(parts)
    report.threshold = threshold

    hours = threshold.total_seconds() / 3600
    origin = "frozen on an earlier import" if report.threshold_was_frozen else "derived from this conversation"
    print(
        f"'{conversation.name}': {len(conversation.messages)} message(s), "
        f"{len(parts)} segment(s) at a {hours:.1f}h silence threshold ({origin})."
    )

    if dry_run:
        for index, part in enumerate(parts, 1):
            print(
                f"  would import segment {index:>4}  {part.started_at:%Y-%m-%d %H:%M}"
                f" .. {part.ended_at:%Y-%m-%d %H:%M}  {len(part.messages):>4} message(s)"
            )
        print(f"\nDry run: {len(parts)} unit(s) would be created. Nothing was written.")
        return report

    known = existing_identities(storage)
    root_for_media = source_root if source_root.is_dir() else source_root.parent
    for index, part in enumerate(parts, 1):
        status = import_segment(
            storage, conversation, part, index, len(parts), root_for_media, known, report
        )
        if status == "imported":
            report.imported += 1
        else:
            report.already_present += 1

    if not report.threshold_was_frozen:
        freeze_threshold(storage, state, conversation.name, threshold, len(conversation.messages))

    print(
        f"\nFinished. Imported {report.imported}, skipped {report.already_present} "
        f"already present, copied {report.media_copied} media file(s)."
    )
    if report.media_missing:
        print(
            f"  {len(report.media_missing)} referenced file(s) were not in the export "
            f"and could not be copied."
        )
    print("Next: 'convert' to extract any media, then 'summarize'.")
    return report


def main(argv: list[str] | None = None) -> int:
    from email_to_disk.settings import PipelineSettings, build_overrides

    parser = argparse.ArgumentParser(description="Import a chat export.")
    parser.add_argument("--from", dest="source", required=True)
    parser.add_argument("--dir")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overlap", type=int, default=DEFAULT_OVERLAP)
    args = parser.parse_args(argv)

    settings = PipelineSettings.resolve(overrides=build_overrides(args))
    run_chat_import(settings, args.source, dry_run=args.dry_run, overlap=args.overlap)
    return 0
