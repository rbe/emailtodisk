"""A unit's text as a reader sees it under the mail client's ``>`` markers (bug 91).

``message_body.txt`` keeps its ``>`` markers: the model reads them and the
cutter needs them. A quote that runs across two ``>``-quoted lines therefore
is not in the file verbatim - the markers sit between its words - although it
is in the message verbatim. Attribution already reads the marker-free form,
``Span.plain`` from `quoted_history.mail_spans`, through ``SpanIndex.holding``.
`marker_free_readings` hands verification the same texts, so the two ask one
question of one reading.

One span at a time, never the body with every marker stripped: a span is one
author's text at one quoting depth, so the replier's last line and the first
quoted line below it are in different spans, and a quote joining them is
still not verbatim anywhere.

Only a mail body is cut this way, as `attribution.unit_spans` decides it: a
chat body is cut by its own rules and has no quoting markers to remove, and a
document is one span with nothing a mail client added.
"""

from __future__ import annotations

from datetime import timezone

from email_to_disk.archive.envelope import UNKNOWN_ENVELOPE
from email_to_disk.archive.quoted_history import mail_spans
from email_to_disk.archive.units import BODY_FILENAME, AnalysisUnit, UnitKind


def marker_free_readings(unit: AnalysisUnit | None) -> dict[str, tuple[str, ...]]:
    """Each file's marker-free span texts, for the files that have any; {} for the rest.

    The envelope does not decide where the cutter cuts or what ``plain`` holds,
    only who and when a span states, so it is not read here: verification needs
    the text and nothing from the headers. With no envelope there is no mail
    ``Date`` to file, so the zone ``mail_spans`` takes is never consulted.
    ``mail_spans`` never raises; a body it cannot cut is one span with no
    ``plain``, and so adds no reading. None (a unit that could not be read)
    has none.
    """
    if unit is None or unit.kind is not UnitKind.MAIL:
        return {}
    text = unit.source_documents().get(BODY_FILENAME)
    if not text:
        return {}
    plains = tuple(
        span.plain
        for span in mail_spans(text, UNKNOWN_ENVELOPE, zone=timezone.utc, file=BODY_FILENAME)
        if span.plain and span.plain != span.text
    )
    return {BODY_FILENAME: plains} if plains else {}
