"""Where one analysis unit of a conversation ends and the next begins.

This is the feature; the parsers are the easy part. A chat export is 40,000
lines with no document boundary in it, and the two obvious answers both fail:

- **per message** is hopeless. One model call per line, and no context: "Ja,
  heute Abend" carries no extractable fact on its own, and every record's quote
  would be the whole message.
- **per day** is arbitrary. It splits a conversation at midnight and merges two
  unrelated ones that happened to share a Tuesday. Its only virtue is that it is
  easy to name.

**Silence is the one topic boundary a chat actually provides.** Group messages
until the gap to the next one exceeds a threshold, and the rule self-scales with
activity - a busy exchange becomes one dense unit, a quiet week becomes small
ones, without either being configured for.

The threshold is **derived per conversation** rather than fixed globally,
because a group that talks all day and a contact messaged twice a month have
different natural silences and one constant is wrong for at least one of them.
It is then **frozen** by the caller (see the importer): recomputing it against a
larger gap distribution on a later import would re-segment history and
invalidate analyses already paid for.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import quantiles

from email_to_disk.acquire.chat.messages import ChatMessage

#: Used when a conversation is too short to have a gap distribution worth
#: reading. The page's starting suggestion, and only ever a fallback.
DEFAULT_THRESHOLD = timedelta(hours=3)

#: The adaptive threshold is clamped into this range. Below the floor, an
#: ordinary pause for thought would start a new unit; above the ceiling, a
#: conversation that runs for weeks never gets split by silence at all and the
#: span cap ends up doing all the work.
MIN_THRESHOLD = timedelta(minutes=20)
MAX_THRESHOLD = timedelta(hours=24)

#: Gaps at or above this percentile are read as topic boundaries. High, because
#: the cost of splitting too eagerly is a reference that points across the
#: boundary, while the cost of splitting too rarely is bounded by the caps.
GAP_PERCENTILE = 90

#: A unit larger than this is split regardless of silence, so one very busy day
#: cannot produce a unit that fits no chunk budget.
MAX_SEGMENT_CHARS = 12_000

#: ...and one that covers longer than this is split regardless of size, so a
#: slow trickle never accumulates into a single unit spanning three weeks.
MAX_SEGMENT_SPAN = timedelta(days=3)

#: At most this many messages are pulled in because a reply points at them.
#: Context is background the model is told it may not extract from, so every
#: line of it costs budget and returns nothing directly; a burst answering
#: twenty old messages is better served by the nearest few than by a digest of
#: the whole conversation. The nearest are kept, being the likeliest referents.
MAX_REPLY_CONTEXT = 6


@dataclass(frozen=True)
class Segment:
    """One analysis unit: the messages in it, plus the tail of the one before.

    ``context`` exists for the reference that points backwards - "wie
    besprochen", answering a question asked yesterday. It is carried into the
    materialised document and marked there, because a reader of a quote needs to
    know which side of the boundary it came from.
    """

    messages: tuple[ChatMessage, ...]
    context: tuple[ChatMessage, ...] = ()

    @property
    def message_ids(self) -> frozenset[str]:
        """Ids of the messages this segment *owns* - context excluded.

        Context is quotable but not owned: the message belongs to the burst it
        was sent in, and an edge must land on one segment rather than on every
        segment that happens to show the line.
        """
        return frozenset(m.message_id for m in self.messages if m.message_id)

    @property
    def started_at(self) -> datetime:
        return self.messages[0].sent_at

    @property
    def ended_at(self) -> datetime:
        return self.messages[-1].sent_at

    @property
    def participants(self) -> tuple[str, ...]:
        seen: list[str] = []
        for message in self.messages:
            if message.sender and message.sender not in seen:
                seen.append(message.sender)
        return tuple(seen)


def _widen_context(
    segments: list[Segment], by_id: dict[str, ChatMessage]
) -> list[Segment]:
    """Show a burst the messages its replies answer, when they fall outside it.

    Feature 33's stated consequence, and the reason it is *not* a reason to
    re-segment: a reply edge crossing a boundary is exactly the backward
    reference overlap already exists to rescue, and it is better evidence than
    the gap because the export states it rather than the clock implying it.
    Widening the window leaves every boundary - and so every unit identity -
    where the silence put it.
    """
    if not by_id:
        return segments

    widened: list[Segment] = []
    for part in segments:
        present = {id(m) for m in part.messages} | {id(m) for m in part.context}
        pulled: dict[int, ChatMessage] = {}
        for message in part.messages:
            target = by_id.get(message.reply_to) if message.reply_to else None
            if target is not None and id(target) not in present:
                pulled[id(target)] = target
        if not pulled:
            widened.append(part)
            continue
        extra = sorted(pulled.values(), key=lambda m: m.sent_at)[-MAX_REPLY_CONTEXT:]
        context = sorted([*part.context, *extra], key=lambda m: m.sent_at)
        widened.append(Segment(messages=part.messages, context=tuple(context)))
    return widened


def gaps_between(messages: list[ChatMessage]) -> list[timedelta]:
    return [
        b.sent_at - a.sent_at
        for a, b in zip(messages, messages[1:])
        if b.sent_at >= a.sent_at
    ]


def adaptive_threshold(messages: list[ChatMessage]) -> timedelta:
    """The silence this conversation treats as a topic boundary.

    Read off the conversation's own gap distribution and then clamped. A short
    conversation gets the default rather than a threshold derived from three
    numbers, which would be a measurement in name only.
    """
    gaps = gaps_between(messages)
    if len(gaps) < 20:
        return DEFAULT_THRESHOLD

    seconds = sorted(g.total_seconds() for g in gaps)
    cut = quantiles(seconds, n=100, method="inclusive")[GAP_PERCENTILE - 1]
    return max(MIN_THRESHOLD, min(MAX_THRESHOLD, timedelta(seconds=cut)))


def segment(
    messages: list[ChatMessage],
    threshold: timedelta,
    *,
    overlap_messages: int = 3,
    max_chars: int = MAX_SEGMENT_CHARS,
    max_span: timedelta = MAX_SEGMENT_SPAN,
) -> list[Segment]:
    """Split a conversation into units at silences, size and span.

    The caps are not tuning knobs with the same standing as the threshold: the
    threshold decides where a boundary *should* be, and the caps only stop a
    unit growing past what a later stage can handle. A unit split by a cap is
    still a unit; a unit that cannot fit a chunk budget is a failure.
    """
    if not messages:
        return []

    segments: list[Segment] = []
    current: list[ChatMessage] = []
    size = 0

    def close() -> None:
        if not current:
            return
        previous = segments[-1].messages if segments else ()
        tail = tuple(previous[-overlap_messages:]) if overlap_messages else ()
        segments.append(Segment(messages=tuple(current), context=tail))

    for message in messages:
        if current:
            silent = message.sent_at - current[-1].sent_at >= threshold
            too_long = size + len(message.text) > max_chars
            too_wide = message.sent_at - current[0].sent_at > max_span
            if silent or too_long or too_wide:
                close()
                current, size = [], 0
        current.append(message)
        size += len(message.text)

    close()
    return _widen_context(segments, {m.message_id: m for m in messages if m.message_id})
