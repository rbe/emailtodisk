"""A chat body's spans, each line given the second its export stated.

``chat_spans`` reads the body, which is minute-precise on purpose (the
conversation fingerprint is, see ``acquire/chat/importer.py``). The second a
line was sent at is stored beside it (``line_seconds`` in
``unit_metadata.json``) and read back checked by
``carrying_line.line_seconds``, which alone decides what is believed. This
puts a believed second on the line's own time: ``said_at`` for a line the
speaker wrote, ``passed_on_at`` for a forward (when its author wrote it is not
stated, so ``said_at`` stays empty). The moment keeps its evidence
(``headers``) and gains precision ``second``. A line with no believed second,
every other span and every other field are returned as they were, so a unit
with no stored seconds is cut exactly as ``chat_spans`` cut it. Nothing here
raises.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from email_to_disk.archive.carrying_line import line_seconds
from email_to_disk.archive.envelope import Envelope, Moment, Span, SpanKind


def with_seconds(spans: Sequence[Span], metadata: Mapping | None) -> tuple[Span, ...]:
    """``spans`` with each own line's moment at the second ``metadata`` stores for it, where it does."""
    spans = tuple(spans)
    try:
        seconds = line_seconds(metadata, spans)
        if not seconds:
            return spans
        own = [
            s for s in spans if s.kind == SpanKind.CHAT.value and not s.reference_only
        ]
        by_id = {id(own[ordinal - 1]): moment for ordinal, moment in seconds.items()}
        return tuple(
            replace(span, envelope=_at(span.envelope, by_id[id(span)]))
            if id(span) in by_id
            else span
            for span in spans
        )
    except Exception:  # an odd list is no seconds; the minute is still the line's time
        return spans


def _at(envelope: Envelope, when) -> Envelope:
    """The envelope with the line's own minute replaced by ``when`` to the second."""
    if envelope.said_at is not None:
        return replace(envelope, said_at=_second(envelope.said_at, when))
    if envelope.passed_on_at is not None:
        return replace(envelope, passed_on_at=_second(envelope.passed_on_at, when))
    return envelope


def _second(minute: Moment, when) -> Moment:
    return replace(
        minute,
        stamp=when.isoformat(timespec="seconds"),
        precision="second",
        text=f"[{when.strftime('%Y-%m-%d %H:%M:%S')}]",
    )
