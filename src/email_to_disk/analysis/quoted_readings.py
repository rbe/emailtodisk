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

The same cut decides what the model is asked to extract from (bug 106, review
RV4): `archived_quotes_as_context` hands a reply's quoted history to the model
as a reference-only block when the message it quotes is in the archive, by the
rule ``index`` links a quoted copy to its original
(`index.record_roles.link_quoted_copies`, feature 40 decision 2). Quoted history
whose original is not here stays extractable: it is the only copy.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import timezone
from pathlib import Path
import re

from email_to_disk.analysis.attribution import own_texts
from email_to_disk.analysis.context_block import split_context, with_context
from email_to_disk.analysis.verify import normalise_for_matching, occurs_normalised
from email_to_disk.archive.envelope import UNKNOWN_ENVELOPE, Envelope, Span, SpanKind
from email_to_disk.archive.quoted_history import mail_spans
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.unit_kinds import traits_of
from email_to_disk.archive.units import BODY_FILENAME, AnalysisUnit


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
    if unit is None or not traits_of(unit.kind).quotes_history:
        return {}
    text = unit.source_documents().get(BODY_FILENAME)
    if not text:
        return {}
    plains = tuple(
        span.plain
        for span in mail_spans(
            text, UNKNOWN_ENVELOPE, zone=timezone.utc, file=BODY_FILENAME
        )
        if span.plain and span.plain != span.text
    )
    return {BODY_FILENAME: plains} if plains else {}


# ---------------------------------------------------------------------------
# Quoted history whose original is in the archive (bug 106)
# ---------------------------------------------------------------------------

#: A header field as a mail client writes one above a quoted message: one word,
#: a colon, a value ("Betreff: ...", "Cc: ..."). Read only inside a header
#: block whose other lines the cutter already read as cues (``_header_lines``).
_FIELD_LINE = re.compile(r"^[^\s:]{1,20}:(?:\s|$)")

#: The separator a client writes over a quoted header block
#: ("-----Ursprüngliche Nachricht-----", "-----Original Message-----").
_SEPARATOR_LINE = re.compile(r"^-{3,}.*-{3,}$")

#: The shortest line taken for one line of a cue wrapped over several. Shorter
#: ones - a signature's "Anna" - are inside every attribution that names Anna.
_CUE_PART = 15


class QuotedOriginals:
    """The archive's reply graph and its mails' own text: what decides whether a quote is a copy.

    One per ``summarize`` run, built the first time a unit is analysed, as
    `attribution.conversation_members` is: the graph is read from every unit's
    metadata, so building it per unit would read the archive once per unit.
    The graph is `threads.build_thread_graph` - ``In-Reply-To`` first, then
    ``References`` - the one ``index`` writes its ``threads`` table from, and an
    ancestor's own text is `attribution.own_texts`, the one
    `index.record_roles.link_quoted_copies` reads. Offline: headers already on
    disk, no model and no network.
    """

    def __init__(self, storage: ArchiveStorage, parents: Mapping[str, str]) -> None:
        self._storage = storage
        self._parents = dict(parents)
        self._own: dict[str, tuple[str, ...]] = {}

    @classmethod
    def of(cls, storage: ArchiveStorage) -> "QuotedOriginals":
        # Here, not at the top: `threads` imports the acquisition package,
        # which the analysis modules importing this one do not otherwise need.
        from email_to_disk.analysis.threads import (
            build_thread_graph,
            load_thread_messages,
        )

        graph = build_thread_graph(load_thread_messages(storage))
        return cls(
            storage,
            {
                key: link.parent_key
                for key, link in graph.parents.items()
                if link.parent_key
            },
        )

    def ancestors(self, unit_dir: Path) -> list[str]:
        """The unit's thread ancestors in the archive, nearest first, by the index's own walk."""
        # Here, not at the top: the index package imports this module.
        from email_to_disk.index.record_roles import thread_ancestors

        return thread_ancestors(self._storage.relative_dir(unit_dir), self._parents)

    def own_text(self, key: str) -> tuple[str, ...]:
        """One ancestor's own text, normalised for matching; read once per run."""
        if key not in self._own:
            try:
                found = own_texts(
                    self._storage.base_path / key, zone=self._storage.zone
                )
            except Exception:  # one unreadable original must not stop a run
                found = ()
            self._own[key] = found
        return self._own[key]

    def holds(self, ancestors: list[str], span: Span) -> bool:
        """True when one ancestor's own text holds what ``span`` quotes, below its header.

        The rule ``index`` links a quoted record to its original by, applied to
        the quoted text instead of one record's quote, because here it is asked
        before there are records. All of it, not part: a span lifted out of the
        extraction region takes every statement in it along, and one that the
        original does not hold would be lost. So a quote the replier edited, or
        a block that runs on past the original's text, stays extractable, as it
        was before this rule existed.
        """
        for needle in _quoted_texts(span):
            for key in ancestors:
                if any(occurs_normalised(needle, text) for text in self.own_text(key)):
                    return True
        return False


def archived_quotes_as_context(
    unit: AnalysisUnit, originals: QuotedOriginals | None
) -> AnalysisUnit:
    """The unit as the model is asked about it: quoted history it already holds, as context.

    Feature 40, decision 2. A reply's quoted block whose original is in the
    archive moves into the reference-only block a chat's previous burst uses
    (`context_block.with_context`), so the model reads it and is told to
    extract nothing from it; the original's own analysis is where its records
    come from. A quoted block whose original is not here stays where it was,
    extractable, because it is the only copy. A forward is never lifted, as
    ``index`` never hides one.

    Only the copy handed to the model changes. ``message_body.txt`` keeps
    every line, and verification reads the unit as loaded, so a record the
    model takes from the block anyway verifies, and ``index`` attributes it to
    the quoted author and links it to its original as before. A unit with no
    such block - not mail, no ancestor in the archive, nothing quoted, or a
    body that already opens with a block - comes back as it was, the same
    object.
    """
    if (
        originals is None
        or not traits_of(unit.kind).quotes_history
        or not unit.body_text
    ):
        return unit
    text = unit.body_text
    if split_context(text)[1] != text:
        return unit
    ancestors = originals.ancestors(unit.unit_dir)
    if not ancestors:
        return unit
    spans = mail_spans(text, UNKNOWN_ENVELOPE, zone=timezone.utc, file=BODY_FILENAME)
    lifted = [
        span.kind == SpanKind.QUOTED.value and originals.holds(ancestors, span)
        for span in spans
    ]
    if not any(lifted):
        return unit
    context = _joined(span.text for span, out in zip(spans, lifted) if out)
    body = "".join(span.text for span, out in zip(spans, lifted) if not out)
    document = with_context(context, body)
    if document is None or not split_context(document)[1].strip():
        # Nothing of the writer's own would be left to extract from, or the
        # block could not be told apart again: ask about the text as it is.
        return unit
    return replace(unit, body_text=document)


def _joined(pieces) -> str:
    """Lifted stretches in text order, each on lines of its own."""
    out = ""
    for piece in pieces:
        if out and not out.endswith("\n"):
            out += "\n"
        out += piece
    return out


def _quoted_texts(span: Span):
    """What the span quotes, normalised: the whole of it, then without each header line in turn.

    The header a client wrote above a quoted message ("Am ... schrieb Anna:",
    an Outlook ``Von:`` block) belongs to the span (``archive/envelope.Span``)
    but is not in the original's text, so it is set aside before the search.
    Only lines the cutter itself read as the header may be: the shortest cut
    that is found wins, and nothing below the header is ever dropped.
    """
    lines = (span.plain or span.text).splitlines()
    for skip in range(_header_lines(lines, span.envelope) + 1):
        needle = normalise_for_matching("\n".join(lines[skip:]))
        if needle:
            yield needle


def _header_lines(lines: list[str], envelope: Envelope) -> int:
    """How many leading lines are the quoted message's header; 0 when it has none.

    A header line holds a cue the cutter read the envelope from (the
    attribution, ``Von:``, ``An:``, the date), or is blank, or a separator, or
    - inside a block of ``Name: value`` cue lines - another field such as
    ``Betreff:``. The header ends at its last cue line, or at the last field
    line after it, so prose that merely has a colon in it is never set aside.
    """
    cues = _cues(envelope)
    if not cues:
        return 0
    end = 0
    fields = False
    for index, line in enumerate(lines):
        read = normalise_for_matching(line)
        if not read or _SEPARATOR_LINE.match(line.strip()):
            continue
        if any(cue in read or (len(read) >= _CUE_PART and read in cue) for cue in cues):
            end = index + 1
            fields = fields or bool(_FIELD_LINE.match(line.strip()))
            continue
        if fields and end == index and _FIELD_LINE.match(line.strip()):
            end = index + 1
            continue
        break
    return end


def _cues(envelope: Envelope) -> tuple[str, ...]:
    """The text each field of a quoted envelope was read from, normalised."""
    parties = (*envelope.authors, *envelope.addressees, envelope.signed_by)
    found = [party.cue for party in parties if party is not None and party.cue]
    if envelope.said_at is not None and envelope.said_at.text:
        found.append(envelope.said_at.text)
    return tuple(cue for cue in (normalise_for_matching(text) for text in found) if cue)
