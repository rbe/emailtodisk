"""The one escape in a rendered chat body (review RC22, wave 99's limit 9).

``import-chat`` writes a message as ``[YYYY-MM-DD HH:MM] Who: text``, and a
line without that prefix continues the message above it. A message whose own
text holds a line beginning ``[2024-03-01 10:00]`` - a pasted log, a quoted
chat - was written verbatim, so every reader of the body took that line for a
message of its own: ``speaker_of_quote`` named whoever the pasted line named,
and for Telegram the body read back one message more than the export had, so a
fingerprint computed from bodies matched no export.

**The rule.** When a body is written, a line of a message's text - any line
after its first, which follows the prefix and can never start a line - that
begins with a bracketed minute, ``[YYYY-MM-DD HH:MM]``, after any run of
backslashes, gets one more backslash in front::

    [2024-03-01 10:00] Bob: x     is written   \\[2024-03-01 10:00] Bob: x
    \\[2024-03-01 10:00] Bob: x    is written   \\\\[2024-03-01 10:00] Bob: x

and a reader removes exactly one. A line that is one of the two context
markers (``CONTEXT_BEGIN``, ``CONTEXT_END``), after any backslashes and with
any trailing whitespace, is escaped the same way: unescaped it would end the
message it sits in, and open or close a context block that is not there, in
every reader that finds the markers by line.

That is the whole of it: reversible for every text, visible to a person
opening the file, and no invisible character. Every other line is written as
it always was, so a body that needed no escape is byte for byte what the
writer before this rule wrote. "Line" means what ``str.splitlines`` splits
on, the widest any reader of a body uses.

``analysis.context_block.split_context`` finds the markers by line too
(``context_bounds``), so an escaped marker, or one mid-line, never moves the
block it lifts for the model.

The minute need not be a real date: ``[2024-02-30 10:00]`` is escaped too, so
no reader has to decide. A body written before this rule may still hold such a
line unescaped; ``messages_from_body`` keeps reading one whose stamp is no date
as text, as it did, and one whose stamp is a date is what ``import-chat
--refresh --reparse`` rewrites.
"""

from __future__ import annotations

import re

from email_to_disk.analysis.context_block import CONTEXT_BEGIN, CONTEXT_END

#: Every character ``str.splitlines`` ends a line at.
_LINE_END = "\n\r\x0b\x0c\x1c\x1d\x1e\x85  "

#: A rendered message's opening minute, as ``importer._line`` writes it.
_MINUTE = r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}\]"

#: A line that is one of the context markers ``render_segment`` writes, give or
#: take trailing whitespace: every line reader of a body strips that before
#: comparing (and every line end is whitespace).
_MARKER_LINE = rf"(?:{re.escape(CONTEXT_BEGIN)}|{re.escape(CONTEXT_END)})(?=\s*(?:[{_LINE_END}]|\Z))"

#: What an escaped line begins with, after its backslashes.
_ESCAPABLE = rf"(?:{_MINUTE}|{_MARKER_LINE})"

#: Where a backslash goes in: the start of a line, before any backslashes
#: already there, when an escapable line follows them.
_NEEDS_ESCAPE = re.compile(rf"(?<=[{_LINE_END}])(?=\\*{_ESCAPABLE})")

#: The backslash a writer put in, at the same place.
_ESCAPED = re.compile(rf"(?<=[{_LINE_END}])\\(?=\\*{_ESCAPABLE})")


def escape_text(text: str) -> str:
    """A message's text as it is written into a body."""
    return _NEEDS_ESCAPE.sub("\\\\", text)


def unescape_text(text: str) -> str:
    """A message's text as it was before ``escape_text``."""
    return _ESCAPED.sub("", text)
