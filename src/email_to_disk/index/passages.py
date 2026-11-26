"""One file's spans, cut into passages: what a text search finds and shows.

[Feature 42](../../../docs/features/42-voice-messages-and-every-sentence-findable.md) §4.
A passage is small enough to show and to rank, and keeps the envelope of the
span it lies in, so a sentence found by text says who said it as a record
quoted from it does. Pure: nothing here reads a file or writes a row.

- **A chat message** is one passage: the text after the line's
  ``[time] Who…:`` cue, so a name search hits the roles and not every line a
  person wrote. Its offsets cover the whole line. A message that is only a
  media placeholder (``<voice message>``, ``<photo>``) is none, and an
  attachment marker is removed from the indexed text.
- **Own text, quoted history and forwards** are cut into paragraphs, grouped
  to about `GROUP_CHARS`; a paragraph over `SPLIT_CHARS` is split at a
  sentence end. A quoted block is read by its ``plain`` lines (no ``>``), its
  offsets by its ``text``, and the header that introduces it is left out.
- **A document, a page or a transcript** is cut first at its structure (an
  OCR page marker, a ZIP member's ``##`` heading), then into paragraphs.
- **``other``** text (headers, context markers) is nobody's and is not
  indexed, except a file a cutter could not cut at all, which is one ``other``
  span over the whole file and is indexed with nobody named.
- **The previous burst's context** is not indexed: it is indexed in its own unit.

The rules are versioned as ``meta.passage_rules`` (`PASSAGE_RULES`): a change
to them bumps it.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass

from email_to_disk.archive.chat_spans import CHAT_LINE
from email_to_disk.archive.envelope import Span, SpanKind

#: The line the exporter closes an inline forward with (``acquire.mime.FORWARDED_CLOSING``,
#: held to it by a test): it lies inside the forwarded span and is not forwarded text.
FORWARD_CLOSING = "--- End of forwarded message ---"

#: What ``meta.passage_rules`` records. Bumped by any change to the cutting rules.
PASSAGE_RULES = "1"

#: Paragraphs are grouped into a passage up to about this many characters.
GROUP_CHARS = 1_200
#: A paragraph longer than this is split, at a sentence end where there is one.
SPLIT_CHARS = 4_000
#: A file is indexed up to this many characters, and counted when it is longer.
FILE_LIMIT = 2_000_000

#: A page marker a converter wrote: it starts a new part and is nobody's text.
_PAGE_MARKER = re.compile(r"^<!--\s*Page\s+\d+\b.*-->$")
#: A heading (a ZIP member's name, a document's section): it starts a new part
#: and stays in it, because a heading is findable text.
_HEADING = re.compile(r"^## .+$")
#: A message whose whole text is a media placeholder the importer wrote.
_PLACEHOLDER = re.compile(r"^<[^<>\n]+>$")
#: A sentence end a long paragraph may be split after.
_SENTENCE_END = re.compile(r"[.!?…][\"'»”)\]]*\s")

_MAIL = frozenset({SpanKind.OWN.value, SpanKind.QUOTED.value, SpanKind.FORWARDED.value})
_WHOLE = frozenset({SpanKind.DOCUMENT.value, SpanKind.PAGE.value, SpanKind.VOICE.value})


@dataclass(frozen=True)
class Passage:
    """One passage of one file.

    ``start``/``end`` are offsets into the file's text as it was read;
    ``text`` is what is shown, ``indexed`` what the full-text row holds
    (before folding). ``paragraphs`` are the paragraphs it was grouped from,
    as shown: a quoted passage is a copy only when every one of them is.
    """

    file: str
    ordinal: int
    start: int
    end: int
    text: str
    indexed: str
    span: Span
    paragraphs: tuple[str, ...]


@dataclass(frozen=True)
class FileCut:
    """A file's passages, and whether the file was longer than `FILE_LIMIT`."""

    passages: tuple[Passage, ...]
    cut_short: bool


@dataclass(frozen=True)
class _Line:
    """One line as shown: where it starts in the file, and how much of it the markers took."""

    start: int  # of the line in the file
    lead: int  # characters before ``shown``: the ``>`` markers
    shown: str


def passages_of(file: str, text: str, spans: Sequence[Span]) -> FileCut:
    """Every passage of one file, in file order, numbered from 1."""
    limit = FILE_LIMIT
    whole_other = (
        len(spans) == 1
        and spans[0].kind == SpanKind.OTHER.value
        and spans[0].start == 0
        and spans[0].end == len(text)
    )
    pieces: list[tuple[int, int, str, str, Span, tuple[str, ...]]] = []
    for span in spans:
        if span.reference_only or span.start >= limit:
            continue
        if span.kind == SpanKind.CHAT.value:
            chat = _chat(span, limit)
            if chat is not None:
                pieces.append(chat)
        elif span.kind in _MAIL:
            pieces += _grouped(span, _span_lines(span, limit), structure=False)
        elif span.kind in _WHOLE or whole_other:
            pieces += _grouped(span, _span_lines(span, limit), structure=True)
    passages = tuple(
        Passage(file, ordinal, start, end, shown, indexed, span, paragraphs)
        for ordinal, (start, end, shown, indexed, span, paragraphs) in enumerate(
            pieces, start=1
        )
    )
    return FileCut(passages, len(text) > limit)


def indexed_text(shown: str, span_kind: str) -> str:
    """What the full-text row holds for a passage shown as ``shown`` (before folding).

    A chat message loses its attachment marker and its line breaks; every
    other passage is indexed as shown. The LIKE fallback (no FTS5) reads a
    stored passage through this, so both search the same text.
    """
    if span_kind != SpanKind.CHAT.value:
        return shown
    from email_to_disk.acquire.chat.whatsapp import _ATTACHMENT

    return " ".join(_ATTACHMENT.sub(" ", shown).split())


def _chat(
    span: Span, limit: int
) -> tuple[int, int, str, str, Span, tuple[str, ...]] | None:
    """One chat message: its text after the cue, or None for a placeholder or nothing."""
    first, _, rest = span.text.partition("\n")
    match = CHAT_LINE.match(first.rstrip())
    if match is None:
        return None
    lines = [match.group("text") or "", *rest.split("\n")]
    shown = "\n".join(line.rstrip("\r") for line in lines).strip()
    if not shown or _PLACEHOLDER.fullmatch(shown):
        return None
    indexed = indexed_text(shown, span.kind)
    if not indexed or _PLACEHOLDER.fullmatch(indexed):
        return None
    end = min(span.start + len(span.text.rstrip("\n")), limit)
    return span.start, end, shown, indexed, span, (shown,)


def _span_lines(span: Span, limit: int) -> list[_Line]:
    """The span's lines as shown, the header left out, none past ``limit``."""
    text_lines = span.text.split("\n")
    plain_lines = span.plain.split("\n") if span.plain else text_lines
    if len(plain_lines) != len(text_lines):
        plain_lines = text_lines
    skip = span.text[: span.header_end].count("\n") if span.header_end else 0
    forwarded = span.kind == SpanKind.FORWARDED.value
    lines: list[_Line] = []
    position = span.start
    for index, (raw, plain) in enumerate(zip(text_lines, plain_lines)):
        start = position
        position += len(raw) + 1
        if index < skip or start >= limit:
            continue
        if forwarded and plain.strip() == FORWARD_CLOSING:
            # The exporter's own closing line: it ends the forward, nobody said it.
            continue
        lead = len(raw) - len(plain) if raw.endswith(plain) else 0
        shown = (plain if raw.endswith(plain) else raw).rstrip("\r")
        room = limit - (start + lead)
        lines.append(_Line(start, lead, shown[: max(room, 0)]))
    return lines


def _grouped(
    span: Span, lines: list[_Line], *, structure: bool
) -> list[tuple[int, int, str, str, Span, tuple[str, ...]]]:
    """Paragraphs of ``lines``, long ones split, grouped up to `GROUP_CHARS` within each part."""
    found: list[tuple[int, int, str, str, Span, tuple[str, ...]]] = []
    for section in _sections(lines, structure):
        group: list[tuple[int, int, str]] = []
        size = 0
        for paragraph in _paragraphs(section):
            for piece in _split(paragraph):
                if group and size + len(piece[2]) > GROUP_CHARS:
                    found.append(_joined(span, group))
                    group, size = [], 0
                group.append(piece)
                size += len(piece[2]) + 2
        if group:
            found.append(_joined(span, group))
    return found


def _joined(
    span: Span, group: list[tuple[int, int, str]]
) -> tuple[int, int, str, str, Span, tuple[str, ...]]:
    """One passage of grouped pieces: the file's own slice, or, under markers, the plain pieces."""
    texts = tuple(piece[2] for piece in group)
    start, end = group[0][0], group[-1][1]
    if span.plain and span.plain != span.text:
        shown = "\n\n".join(texts)
    else:
        shown = span.text[start - span.start : end - span.start]
    return start, end, shown, shown, span, texts


def _sections(lines: list[_Line], structure: bool) -> list[list[_Line]]:
    """The lines cut before each heading and at each page marker, which belongs to no section."""
    if not structure:
        return [lines]
    sections: list[list[_Line]] = [[]]
    for line in lines:
        content = line.shown.strip()
        if _PAGE_MARKER.match(content):
            sections.append([])
        elif _HEADING.match(content):
            sections.append([line])
        else:
            sections[-1].append(line)
    return [section for section in sections if section]


def _paragraphs(lines: list[_Line]) -> list[list[_Line]]:
    """Runs of lines with something on them."""
    paragraphs: list[list[_Line]] = []
    current: list[_Line] = []
    for line in lines:
        if line.shown.strip():
            current.append(line)
        elif current:
            paragraphs.append(current)
            current = []
    if current:
        paragraphs.append(current)
    return paragraphs


def _split(paragraph: list[_Line]) -> list[tuple[int, int, str]]:
    """``(start, end, shown)`` pieces of one paragraph, none over `SPLIT_CHARS`."""
    joined = "\n".join(line.shown for line in paragraph)
    offsets: list[int] = []
    position = 0
    for line in paragraph:
        offsets.append(position)
        position += len(line.shown) + 1

    def where(index: int) -> int:
        """The file offset of character ``index`` of ``joined``."""
        line_no = bisect_right(offsets, index) - 1
        line = paragraph[line_no]
        return line.start + line.lead + min(index - offsets[line_no], len(line.shown))

    pieces: list[tuple[int, int, str]] = []
    begin = 0
    while begin < len(joined):
        while begin < len(joined) and joined[begin].isspace():
            begin += 1
        if begin >= len(joined):
            break
        stop = len(joined)
        if stop - begin > SPLIT_CHARS:
            window = joined[begin : begin + SPLIT_CHARS]
            ends = [
                m.start() + len(m.group()) - 1 for m in _SENTENCE_END.finditer(window)
            ]
            spaces = [n for n, char in enumerate(window) if char.isspace()]
            cut = ends[-1] if ends else (spaces[-1] if spaces else SPLIT_CHARS)
            stop = begin + max(cut, 1)
        piece = joined[begin:stop].rstrip()
        if piece:
            pieces.append((where(begin), where(begin + len(piece) - 1) + 1, piece))
        begin = stop
    return pieces
