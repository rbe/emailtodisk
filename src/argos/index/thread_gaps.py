"""Why "nothing came after this message" may be a gap in the archive, not silence.

A thread whose later messages live in a folder this pipeline never exported
looks exactly like a thread that went quiet. Where the thread graph knows it is
incomplete, the index stores the reason on ``threads``, and an absence query
marks its finding uncertain rather than dropping or asserting it.
"""

from __future__ import annotations

# The strings are the user-facing reason; the index stores them on `threads`.
UNCERTAIN_DANGLING_PARENT = "this message replies to something outside the archive"
UNCERTAIN_MISSING_ANCESTORS = (
    "this thread references messages the archive does not hold"
)


def gap_reason(*, dangling_parent: bool, thread_incomplete: bool) -> str:
    """Why "nothing came after this" might be an artifact rather than a fact.

    Most specific reason first. A dangling parent is *also* a missing ancestor
    of its thread, so checking the thread first would make the message-level
    reason unreachable and report the vaguer of two true statements.
    """
    if dangling_parent:
        return UNCERTAIN_DANGLING_PARENT
    if thread_incomplete:
        return UNCERTAIN_MISSING_ANCESTORS
    return ""
