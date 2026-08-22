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

#: Written by the acquisition stage, matched by the analyzer. Exact strings, not
#: a pattern: a fuzzy match here would silently turn a line of someone's
#: correspondence into a boundary marker.
CONTEXT_BEGIN = "--- earlier context, for reference only ---"
CONTEXT_END = "--- this segment begins here ---"


def split_context(text: str) -> tuple[str, str]:
    """``(context, body)``. Context is empty unless the document opens with one.

    Only a block at the *start* of the document counts, and only when both
    markers are present in order. A document that happens to contain the end
    marker in the middle of a conversation is left entirely alone, because the
    alternative - treating everything above it as unextractable - would silently
    drop real records.
    """
    if not text.startswith(CONTEXT_BEGIN) and CONTEXT_BEGIN not in text[:2000]:
        return "", text
    begin = text.find(CONTEXT_BEGIN)
    if begin == -1:
        return "", text
    end = text.find(CONTEXT_END, begin)
    if end == -1:
        return "", text
    context = text[begin + len(CONTEXT_BEGIN) : end].strip("\n")
    before = text[:begin].rstrip("\n")
    after = text[end + len(CONTEXT_END) :].lstrip("\n")
    body = f"{before}\n{after}" if before else after
    return context, body
