"""A source document may carry a leading section that is reference only.

[Feature 13](../../../docs/features/13-chat-exports-as-a-source.md) segments a chat
into bursts and carries the previous burst's tail into the next one, because the
reference it exists to rescue - *"wie besprochen"* - is unreadable without it.
That carried tail was marked in the document and **the marking was advisory**:
`build_extraction_prompt` wrapped the whole document in the BEGIN/END markers
that rule 1 restricts extraction to, so a model could take a record out of the
context block and the same event appeared in two units. Nothing deduplicates
across units - `merge_results` dedupes within one, and `dedupe` is about
duplicated *messages*.

The convention lives here rather than in `chat/` because it is a property of a
**document**, not of chat: any acquisition stage that wants to hand the model
background it must not extract from can write these two lines, and the analyzer
will keep them outside the extraction boundary without knowing where they came
from.

**The context stays in the file.** Only its position in the *prompt* changes.
Removing it would break the quote check for anything that legitimately cites it
and would throw away readable history for a human opening the folder; what has
to change is which text the model is told it may extract from.
"""

from __future__ import annotations

import re

#: Written by the acquisition stage, matched by the analyzer. Exact strings, not
#: a pattern: a fuzzy match here would silently turn a line of someone's
#: correspondence into a boundary marker.
CONTEXT_BEGIN = "--- earlier context, for reference only ---"
CONTEXT_END = "--- this segment begins here ---"

#: How far into a document the block may begin: it opens the document, below
#: at most a few header lines.
CONTEXT_WINDOW = 2000


def _marker_line(marker: str) -> re.Pattern[str]:
    """``marker`` as a line of its own: after a newline or at the start, and
    followed only by trailing whitespace before the next newline or the end.

    A line, not a substring. The marker words inside a message - mid-line, or
    on a line the importer escaped with a backslash (``acquire/chat/body_lines``)
    - are someone's text and never a boundary. Trailing whitespace is allowed
    because every line reader of a chat body (``chat_spans``, the importer's
    ``_rendered_messages``) strips it before comparing.
    """
    return re.compile(rf"(?:(?<=\n)|\A){re.escape(marker)}(?=[^\S\n]*(?:\n|\Z))")


_BEGIN_LINE = _marker_line(CONTEXT_BEGIN)
_END_LINE = _marker_line(CONTEXT_END)


def context_bounds(text: str) -> tuple[int, int] | None:
    """Where the block's two marker lines start, or None when there is no block.

    The one place the markers are found; ``split_context`` and the chat span
    reader (``archive/chat_spans``) both take the block from here, so the text
    the model may not extract from and the spans marked reference-only are the
    same text.
    """
    begin = _BEGIN_LINE.search(text)
    if begin is None or begin.end() > CONTEXT_WINDOW:
        return None
    end = _END_LINE.search(text, begin.end())
    if end is None:
        return None
    return begin.start(), end.start()


def split_context(text: str) -> tuple[str, str]:
    """``(context, body)``. Context is empty unless the document opens with one.

    Only a block at the *start* of the document counts (its first marker
    within ``CONTEXT_WINDOW`` characters), only when both markers are present
    in order, and only a marker that is a line of its own (``context_bounds``).
    A document that happens to contain the end marker in the middle of a
    conversation is left entirely alone, because the alternative - treating
    everything above it as unextractable - would silently drop real records.
    """
    bounds = context_bounds(text)
    if bounds is None:
        return "", text
    begin, end = bounds
    context = text[begin + len(CONTEXT_BEGIN) : end].strip("\n")
    before = text[:begin].rstrip("\n")
    after = text[end + len(CONTEXT_END) :].lstrip("\n")
    body = f"{before}\n{after}" if before else after
    return context, body


def with_context(context: str, body: str) -> str | None:
    """A document that opens with ``context`` as its block and continues with ``body``.

    The other direction of `split_context`, for a stage that decides what is
    reference only when the model is asked rather than when the file is
    written: a mail reply's quoted history whose original is in the archive
    (bug 106, `quoted_readings.archived_quotes_as_context`). Written with the
    same two marker lines, so the analyzer lifts it by the one rule it lifts a
    chat's previous burst by and needs no prompt text of its own.

    None when the result would not split back into exactly these two texts:
    a marker line already inside either one, or a body that already opens with
    a block. Leaving the text as it was is the safe answer there, because a
    marker read in the wrong place either promotes context or drops records.
    """
    context = context.strip("\n")
    body = body.lstrip("\n")
    if not context.strip():
        return None
    for text in (context, body):
        if _BEGIN_LINE.search(text) or _END_LINE.search(text):
            return None
    document = f"{CONTEXT_BEGIN}\n{context}\n{CONTEXT_END}\n{body}"
    if split_context(document) != (context, body):
        return None
    return document
