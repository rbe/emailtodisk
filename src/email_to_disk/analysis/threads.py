"""Reconstruct conversations from RFC 5322 threading headers.

Deterministic and model-free. ``Message-ID``, ``In-Reply-To`` and
``References`` are join keys, so reply structure is *read*, never inferred:
where an edge exists here it is a fact about the message, not a guess, and
"did this get answered" needs no inference at all.

Two rules shape everything below.

**Real mail is not a clean tree.** ``In-Reply-To`` is frequently absent;
``References`` is truncated by some clients and rewritten by others; gateways
rewrite ``Message-ID``; a reply may point at a message that was never exported
or lives in a folder this pipeline does not have. So reconstruction produces a
*forest*, tolerates parents that are not present, and survives cycles. A broken
link becomes a visible gap - kept, marked and counted - never an error and
never a silently invented root. That is the same contract the rest of the
pipeline applies to unverified records.

**A missing ``Message-ID`` is never fabricated.** An absent header stays ``""``
all the way through. Nodes are therefore keyed by their folder, which is unique
on disk, while message *identity* stays the ``Message-ID`` and may be empty; a
message with no id can still be a child, and simply cannot be anyone's parent.
Synthesising one here would create a second, incompatible notion of "the same
message" and quietly undo the content-addressed identity design before it is
built.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from email.parser import BytesParser
from pathlib import Path

from email_to_disk.archive import time_frame
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.acquire.mime import MESSAGE_POLICY, extract_threading_headers
from email_to_disk.archive.storage import EML_FILENAME, ArchiveStorage

# Why a message has the parent it has. Recorded rather than derived so the
# reconstruction can be audited: "which edges came from a truncated References
# chain rather than a real In-Reply-To" is a question about data quality, and
# it is unanswerable if the provenance is thrown away once the edge is built.
LINK_IN_REPLY_TO = "in-reply-to"
LINK_REFERENCES = "references"
LINK_DANGLING = "dangling"
LINK_ROOT = "root"
LINK_CYCLE = "cycle"


@dataclass(frozen=True)
class ThreadMessage:
    """One exported message, as the conversation graph sees it."""

    key: str  # the folder, relative to the mailbox root - unique, never invented
    message_id: str  # "" when the message carried no Message-ID
    in_reply_to: tuple[str, ...]
    references: tuple[str, ...]
    subject: str = ""
    sender: str = ""
    sent_at: str = ""  # ISO 8601 as recorded, or "" when unknown/unparseable
    #: The archive's declared zone: what an offset-less ``sent_at`` (a stamp
    #: written before ADR-0012) is read in.
    zone: str = time_frame.DEFAULT_TIME_ZONE

    def timestamp(self) -> datetime | None:
        """The moment this message was sent, aware, or None when unknown.

        Aware whatever ``sent_at`` looks like, so a legacy naive stamp and a
        header's ``+0000`` compare as the instants they are rather than raising.
        """
        return time_frame.parse(self.sent_at, self.zone)


@dataclass(frozen=True)
class ParentLink:
    """The resolved parent of one message, and how it was resolved."""

    parent_key: str  # "" when this message roots its thread
    parent_id: str  # the id pointed at, even when it is not present
    reason: str
    present: bool  # is the parent actually in this corpus?


@dataclass
class Thread:
    """One conversation: a connected component of the reply graph."""

    thread_id: str
    message_keys: list[str] = field(default_factory=list)
    missing_ancestors: set[str] = field(default_factory=set)

    def size(self) -> int:
        return len(self.message_keys)


@dataclass
class ThreadGraph:
    """Every message, every resolved edge, grouped into conversations."""

    messages: dict[str, ThreadMessage]
    parents: dict[str, ParentLink]
    threads: list[Thread]
    duplicate_ids: dict[str, list[str]]

    def children_of(self, key: str) -> list[str]:
        return sorted(
            child for child, link in self.parents.items() if link.parent_key == key
        )

    def roots(self) -> list[str]:
        return sorted(k for k, link in self.parents.items() if not link.parent_key)

    def unanswered(self) -> list[str]:
        """Messages nobody replied to - the "who went quiet" query, deterministic."""
        with_children = {
            link.parent_key for link in self.parents.values() if link.parent_key
        }
        return sorted(key for key in self.messages if key not in with_children)

    def reply_latencies(self) -> list[tuple[str, str, float]]:
        """``(child_key, parent_key, seconds)`` for every edge that can be timed.

        An edge whose either end has no usable date is omitted rather than
        assigned a zero, which would quietly pull every average toward it.
        A negative delta is kept: it means the clocks disagree, and hiding
        that would misrepresent the data rather than clean it.
        """
        timed = []
        for child_key, link in self.parents.items():
            if not link.parent_key or not link.present:
                continue
            child = self.messages[child_key].timestamp()
            parent = self.messages[link.parent_key].timestamp()
            if child is None or parent is None:
                continue
            timed.append((child_key, link.parent_key, (child - parent).total_seconds()))
        return sorted(timed)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def _parse_headers(eml_path: Path, archive_root: Path):
    """Parse one stored message's headers, once. None when unreadable.

    Headers only - the bodies in a real archive are the bulk of it, and a
    thread scan has no use for them.
    """
    if not eml_path.exists():
        return None
    try:
        with eml_path.open("rb") as handle:
            return BytesParser(policy=MESSAGE_POLICY).parse(handle, headersonly=True)
    except (OSError, ValueError) as e:
        print(
            f"Warning: failed to read headers from {shown_path(eml_path, archive_root)}: "
            f"{getattr(e, 'strerror', None) or e}"
        )
        return None


def _read_threading_from_metadata(metadata: dict | None) -> tuple[str, tuple, tuple]:
    """The captured threading fields, defensively typed.

    A hand-edited or corrupted file reads back as absent rather than raising:
    this is read-only join data, not something worth failing a scan over.
    """
    if not metadata:
        return "", (), ()
    message_id = metadata.get("message_id")
    message_id = message_id if isinstance(message_id, str) else ""
    in_reply_to = metadata.get("in_reply_to")
    in_reply_to = (
        tuple(i for i in in_reply_to if isinstance(i, str))
        if isinstance(in_reply_to, list)
        else ()
    )
    references = metadata.get("references")
    references = (
        tuple(r for r in references if isinstance(r, str))
        if isinstance(references, list)
        else ()
    )
    return message_id, in_reply_to, references


def load_thread_messages(
    storage: ArchiveStorage, metadata_of: Mapping[Path, dict | None] | None = None
) -> list[ThreadMessage]:
    """Every exported message, with whatever threading data it has.

    ``export_metadata.json`` is authoritative where it exists; the stored
    ``email.eml`` is the fallback. That fallback is the whole backfill story:
    every exported folder already holds the full message bytes, so an archive
    exported before these headers were captured gains a conversation graph from
    a local scan - no IMAP, no re-export, no network.

    The fallback reuses the exporter's own parser and normalisation, so a
    backfilled identifier is byte-identical to a captured one. Two spellings of
    the same id would not compare equal, and comparing equal is this data's only
    job.

    A caller that has read every unit's metadata already passes it as
    ``metadata_of``, so the archive is not walked and read a second time.
    """
    if metadata_of is None:
        metadata_of = {
            unit_dir: storage.load_unit_metadata(
                unit_dir, archive_root=storage.archive_root
            )
            for unit_dir in storage.list_unit_dirs()
        }
    messages = []
    for unit_dir, metadata in metadata_of.items():
        message_id, in_reply_to, references = _read_threading_from_metadata(metadata)
        subject = str((metadata or {}).get("subject") or "")
        sent_at = str((metadata or {}).get("date") or "")

        # One parse, and only when something is actually missing.
        needs_headers = (
            not (message_id or in_reply_to or references) or not subject or not sent_at
        )
        msg = (
            _parse_headers(unit_dir / EML_FILENAME, storage.archive_root)
            if needs_headers
            else None
        )
        sender = ""
        if msg is not None:
            if not (message_id or in_reply_to or references):
                headers = extract_threading_headers(msg)
                message_id = headers.message_id
                in_reply_to = tuple(headers.in_reply_to)
                references = tuple(headers.references)
            if not subject:
                subject = EmailTools.decode_header_str(msg.get("Subject"))
            if not sent_at:
                parsed = EmailTools.parse_header_date(msg, storage.zone)
                sent_at = (
                    parsed.isoformat(timespec="seconds") if parsed is not None else ""
                )
            sender = EmailTools.decode_header_str(msg.get("From"))

        messages.append(
            ThreadMessage(
                key=storage.relative_dir(unit_dir),
                message_id=message_id,
                in_reply_to=tuple(in_reply_to),
                references=tuple(references),
                subject=subject,
                sender=sender,
                sent_at=sent_at,
                zone=time_frame.zone_name(storage.zone),
            )
        )
    return messages


# ---------------------------------------------------------------------------
# Reconstruction
# ---------------------------------------------------------------------------


def _index_by_message_id(
    messages: list[ThreadMessage],
) -> tuple[dict[str, str], dict[str, list[str]]]:
    """``message_id -> key``, plus every id claimed by more than one message.

    Duplicate ids are real: gateways and mailing lists reissue them, and a
    message can be exported from two folders. First wins for resolution, and
    the collision is reported rather than hidden, because an id that identifies
    two messages breaks the assumption every edge here rests on.

    The reported list starts with the folder that won, then the others
    (audit ACQ-7): a collision you cannot name the survivor of cannot be acted
    on.
    """
    by_id: dict[str, str] = {}
    duplicates: dict[str, list[str]] = defaultdict(list)
    for message in messages:
        if not message.message_id:
            continue
        if message.message_id in by_id:
            claimed = duplicates.setdefault(
                message.message_id, [by_id[message.message_id]]
            )
            claimed.append(message.key)
            continue
        by_id[message.message_id] = message.key
    return by_id, {k: [v[0], *sorted(v[1:])] for k, v in duplicates.items()}


def resolve_parent(message: ThreadMessage, by_id: dict[str, str]) -> ParentLink:
    """Pick one parent for a message, preferring the most trustworthy evidence.

    ``In-Reply-To`` first: it names the direct parent, which is exactly the
    edge wanted. ``References`` second, walked from the *end*, because that
    list is ordered oldest-to-newest so its last entry is the nearest ancestor.
    Clients that truncate ``References`` drop entries from the front, so the
    tail is also the part most likely to have survived.

    When nothing named is present the message keeps the id it pointed at and is
    marked dangling: the gap is data, and dropping it would turn "this reply's
    parent is missing from the archive" into the very different claim "this
    message started a conversation".
    """
    for candidate in message.in_reply_to:
        if candidate and candidate in by_id and by_id[candidate] != message.key:
            return ParentLink(by_id[candidate], candidate, LINK_IN_REPLY_TO, True)

    for candidate in reversed(message.references):
        if candidate and candidate in by_id and by_id[candidate] != message.key:
            return ParentLink(by_id[candidate], candidate, LINK_REFERENCES, True)

    # Skip this message's own id: citing yourself is not a missing ancestor
    # (audit ACQ-8). A dangling edge is only for an id nobody in the archive
    # owns.
    pointed_at = ""
    for candidate in message.in_reply_to:
        if candidate and by_id.get(candidate) != message.key:
            pointed_at = candidate
            break
    if not pointed_at:
        for candidate in reversed(message.references):
            if candidate and by_id.get(candidate) != message.key:
                pointed_at = candidate
                break

    if pointed_at:
        return ParentLink("", pointed_at, LINK_DANGLING, False)
    return ParentLink("", "", LINK_ROOT, False)


def _break_cycles(parents: dict[str, ParentLink]) -> dict[str, ParentLink]:
    """Demote one edge per cycle to a root, so every walk upward terminates.

    Cycles occur when clients rewrite identifiers - two messages can end up
    each naming the other. Rather than refusing the whole corpus, the cycle is
    cut at the message the walk revisits, and marked, so the damage is one
    edge and a visible note instead of a hung traversal.
    """
    resolved = dict(parents)
    for start in list(resolved):
        seen = [start]
        current = start
        while True:
            link = resolved.get(current)
            if link is None or not link.parent_key:
                break
            nxt = link.parent_key
            if nxt in seen:
                resolved[current] = ParentLink(
                    "", link.parent_id, LINK_CYCLE, link.present
                )
                break
            seen.append(nxt)
            current = nxt
    return resolved


def _group(
    messages: list[ThreadMessage], parents: dict[str, ParentLink]
) -> list[Thread]:
    """Union every message with each identifier it names, present or not.

    Unioning on the *named* ids rather than only on resolved edges is what
    makes truncation and missing ancestors harmless: two replies that both cite
    a root this archive never exported still land in one conversation, joined
    through the absent id. ``References`` is a single thread's ancestor chain
    by definition, so everything in it belongs to the same conversation.
    """
    parent_of: dict[str, str] = {}

    def find(item: str) -> str:
        parent_of.setdefault(item, item)
        root = item
        while parent_of[root] != root:
            root = parent_of[root]
        while parent_of[item] != root:  # path compression
            parent_of[item], item = root, parent_of[item]
        return root

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent_of[ra] = rb

    for message in messages:
        find(message.key)
        for identifier in (
            message.message_id,
            *message.in_reply_to,
            *message.references,
        ):
            if identifier:
                union(message.key, f"id:{identifier}")

    known_ids = {m.message_id for m in messages if m.message_id}
    grouped: dict[str, Thread] = {}
    for message in messages:
        root = find(message.key)
        thread = grouped.setdefault(root, Thread(thread_id=root))
        thread.message_keys.append(message.key)

    # A referenced id nobody in the corpus owns is a hole in that conversation.
    for message in messages:
        thread = grouped[find(message.key)]
        for identifier in (*message.in_reply_to, *message.references):
            if identifier and identifier not in known_ids:
                thread.missing_ancestors.add(identifier)

    threads = []
    for thread in grouped.values():
        thread.message_keys.sort()
        threads.append(thread)
    threads.sort(key=lambda t: (-t.size(), t.message_keys[0] if t.message_keys else ""))
    for index, thread in enumerate(threads, start=1):
        thread.thread_id = f"thread-{index:04d}"
    return threads


def build_thread_graph(messages: list[ThreadMessage]) -> ThreadGraph:
    """Resolve every parent, break cycles, and group into conversations."""
    by_id, duplicates = _index_by_message_id(messages)
    parents = {m.key: resolve_parent(m, by_id) for m in messages}
    parents = _break_cycles(parents)
    return ThreadGraph(
        messages={m.key: m for m in messages},
        parents=parents,
        threads=_group(messages, parents),
        duplicate_ids=duplicates,
    )


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _hours(seconds: float) -> str:
    if abs(seconds) < 3600:
        return f"{seconds / 60:.0f}m"
    if abs(seconds) < 86400:
        return f"{seconds / 3600:.1f}h"
    return f"{seconds / 86400:.1f}d"


def summarise(graph: ThreadGraph) -> dict:
    """Everything the report prints, as plain data so --json is the same pass."""
    reasons: dict[str, int] = defaultdict(int)
    for link in graph.parents.values():
        reasons[link.reason] += 1

    multi = [t for t in graph.threads if t.size() > 1]
    latencies = [seconds for _, _, seconds in graph.reply_latencies()]
    with_headers = sum(
        1
        for m in graph.messages.values()
        if m.message_id or m.in_reply_to or m.references
    )
    missing = sorted({a for t in graph.threads for a in t.missing_ancestors})

    return {
        "messages": {
            "scanned": len(graph.messages),
            "with_threading_headers": with_headers,
            "without_message_id": sum(
                1 for m in graph.messages.values() if not m.message_id
            ),
        },
        "conversations": {
            "total": len(graph.threads),
            "multi_message": len(multi),
            "largest": max((t.size() for t in graph.threads), default=0),
        },
        "edges": {
            "in_reply_to": reasons[LINK_IN_REPLY_TO],
            "references": reasons[LINK_REFERENCES],
            "dangling": reasons[LINK_DANGLING],
            "cycles_broken": reasons[LINK_CYCLE],
            "roots": reasons[LINK_ROOT],
        },
        "reply_latency_seconds": {
            "timed_edges": len(latencies),
            "median": _median(latencies),
            "fastest": min(latencies, default=0.0),
            "slowest": max(latencies, default=0.0),
        },
        "gaps": {
            "missing_ancestors": missing,
            "duplicate_message_ids": graph.duplicate_ids,
        },
        "unanswered": graph.unanswered(),
    }


def format_report(graph: ThreadGraph, *, limit: int = 10) -> str:
    """Human-readable conversation report. Writes nothing, calls no model."""
    data = summarise(graph)
    lines = ["", "Conversations", "=" * 45]
    lines.append(f" Messages scanned        : {data['messages']['scanned']}")
    lines.append(
        f" With threading headers  : {data['messages']['with_threading_headers']}"
    )
    if data["messages"]["without_message_id"]:
        lines.append(
            f" Without a Message-ID    : {data['messages']['without_message_id']}"
            "  (never fabricated - they can be replies, not parents)"
        )
    lines.append(f" Conversations           : {data['conversations']['total']}")
    lines.append(f" Multi-message threads   : {data['conversations']['multi_message']}")
    lines.append(
        f" Largest thread          : {data['conversations']['largest']} message(s)"
    )

    edges = data["edges"]
    lines += ["", " Reply edges, by evidence"]
    lines.append(f"   from In-Reply-To      : {edges['in_reply_to']}")
    lines.append(f"   from References       : {edges['references']}")
    lines.append(f"   dangling (parent absent): {edges['dangling']}")
    if edges["cycles_broken"]:
        lines.append(f"   cycles broken         : {edges['cycles_broken']}")
    lines.append(f"   thread roots          : {edges['roots']}")

    latency = data["reply_latency_seconds"]
    if latency["timed_edges"]:
        lines += ["", f" Reply latency over {latency['timed_edges']} timed edge(s)"]
        lines.append(f"   median                : {_hours(latency['median'])}")
        lines.append(f"   fastest               : {_hours(latency['fastest'])}")
        lines.append(f"   slowest               : {_hours(latency['slowest'])}")

    missing = data["gaps"]["missing_ancestors"]
    if missing:
        lines += ["", f" Referenced but not in this archive: {len(missing)}"]
        for identifier in missing[:limit]:
            lines.append(f"   {identifier}")
        if len(missing) > limit:
            lines.append(f"   ... and {len(missing) - limit} more")

    duplicates = data["gaps"]["duplicate_message_ids"]
    if duplicates:
        lines += [
            "",
            f" ⚠️  Message-IDs claimed by more than one message: {len(duplicates)}",
        ]
        for identifier, keys in list(duplicates.items())[:limit]:
            winner, *rest = keys
            also = f"; also {', '.join(rest)}" if rest else ""
            lines.append(f"   {identifier} -> kept {winner}{also}")

    multi = [t for t in graph.threads if t.size() > 1]
    if multi:
        lines += ["", f" Threads with more than one message ({len(multi)})"]
        for thread in multi[:limit]:
            first = graph.messages[thread.message_keys[0]]
            lines.append(
                f"   {thread.thread_id}  {thread.size()} messages  {first.subject[:48]}"
            )
        if len(multi) > limit:
            lines.append(f"   ... and {len(multi) - limit} more")

    lines.append("")
    return "\n".join(lines)
