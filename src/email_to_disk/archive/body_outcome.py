"""What the body extraction of one message actually produced.

Why this exists. Four different things produce a message folder with no
readable body, and today they are indistinguishable: a message that genuinely
carries none (a bare attachment forward, a calendar invite), a message whose
text parts were empty, a message whose HTML converted to nothing because the
converter has a bug, and a message with nothing in it at all. Only the third is
a defect, and it is the one this project has already shipped twice - the
``<meta>`` regression that returned ``""`` for every HTML document while 285
tests stayed green, and [bug 18](../../../docs/bugs/export.md), an unclosed
``<head>`` doing the same thing again. Both were found by accident.

A raw "N messages have no body" count could not have found either, because it
has a non-zero floor: some messages legitimately have none, so the number is
never zero and a reader learns to ignore it. That is the open question
[feature 4](../../../docs/features/04-extraction-coverage-reporting.md) raised, and
the answer here is to classify rather than to count. ``HTML_UNREADABLE`` has a
floor of zero - an HTML body that yields no text is always a conversion failure
- so it can be alarming without ever crying wolf, and the benign classes are
reported beside it without diluting it.

The classification is **pure**: it takes the facts and returns the verdict, so
the export writes it from what it just did and a reader derives the same verdict
for an archive exported before this existed. Both sides must agree, which is why
neither owns the rule.
"""

from __future__ import annotations

from enum import Enum


class BodyOutcome(str, Enum):
    """What came out of one message's body extraction."""

    #: A text/plain part carried the body.
    TEXT = "text"
    #: The HTML rendering was the real body and converted to readable text.
    FROM_HTML = "from_html"
    #: An HTML body was present and produced no text. Always a defect.
    HTML_UNREADABLE = "html_unreadable"
    #: No body text, but the message carried attachments - the usual shape of a
    #: bare forward or a calendar invite, and not by itself a problem.
    ATTACHMENTS_ONLY = "attachments_only"
    #: No body, no HTML, no attachments. Nothing was lost in conversion, because
    #: there was nothing to convert.
    EMPTY = "empty"


#: The outcomes whose floor is zero. Everything else has a legitimate non-zero
#: count in any real mailbox, so only these may be reported as a fault.
ALARMING = frozenset({BodyOutcome.HTML_UNREADABLE})

#: The outcomes that put no text in front of the analysis stage. Not faults -
#: `ATTACHMENTS_ONLY` is ordinary - but they are the messages whose facts can
#: only come from an attachment, so a missing sidecar silences them entirely.
NO_BODY_TEXT = frozenset(
    {BodyOutcome.HTML_UNREADABLE, BodyOutcome.ATTACHMENTS_ONLY, BodyOutcome.EMPTY}
)


def classify_body(
    *,
    body_chars: int,
    has_html_body: bool,
    body_from_html: bool,
    attachment_count: int,
) -> BodyOutcome:
    """The verdict for one message, from facts either side can supply.

    Order matters: a body that exists is the answer regardless of what else the
    message carried, and an HTML part that produced none is checked before the
    benign classes so a conversion failure in a message that also has
    attachments is not filed under ``ATTACHMENTS_ONLY``.
    """
    if body_chars > 0:
        return BodyOutcome.FROM_HTML if body_from_html else BodyOutcome.TEXT
    if has_html_body:
        return BodyOutcome.HTML_UNREADABLE
    if attachment_count > 0:
        return BodyOutcome.ATTACHMENTS_ONLY
    return BodyOutcome.EMPTY


def parse_outcome(value: object) -> BodyOutcome | None:
    """A recorded outcome, or None when the record has none or one we don't know.

    An unrecognised value reads as None rather than as a guess: a record written
    by a later version naming an outcome this one has never heard of is exactly
    the case where deriving the verdict from the files on disk is the honest
    answer.
    """
    if not isinstance(value, str) or not value:
        return None
    try:
        return BodyOutcome(value)
    except ValueError:
        return None
