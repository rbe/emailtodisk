"""OpenDocument (`.odt`, `.ods`, `.odp`, `.fodt`) to Markdown, with the stdlib only.

An OpenDocument file is a ZIP holding `content.xml`, and both halves of that are
in the standard library. So this format costs no new package, no C extension and
nothing that could reach the network - the bar this project sets, and the reason
the old bug list recorded an HTML parsing
library being *rejected* for a ten-line fix.

**Why not wait for MarkItDown to grow the format.** It is already a dependency
and might. Relying on that makes a silent capability depend on an upstream
release, and the failure mode is the one this closes: with no extractor
registered, an `.odt` attachment is not converted, not reported, and not even a
failure - it is simply absent from the analysis. A registered extractor that
fails loudly is better than an unregistered format that fails invisibly.

**The container is checked, not assumed.** `zipfile.is_zipfile` accepts any
well-formed archive, so a renamed `.zip` would pass it - the same trap
`office.py` documents. The `mimetype` member is what makes an OpenDocument file
identifiable, and it is checked before anything is parsed.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree

from email_to_disk.convert.base import Converter, ConversionResult

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_META = "urn:oasis:names:tc:opendocument:xmlns:meta:1.0"
_DC = "http://purl.org/dc/elements/1.1/"

_MIMETYPE_PREFIX = "application/vnd.oasis.opendocument"

#: Suffixes that are a ZIP container, and the flat single-XML variants that are
#: not. `.fodt` falls out almost free once the XML mapping exists.
_ZIPPED = (".odt", ".ods", ".odp")
_FLAT = (".fodt", ".fods", ".fodp")

#: A member that says it unpacks to more than this is not read. A mailed file
#: of a few megabytes can otherwise unpack to gigabytes in memory.
MAX_MEMBER_BYTES = 256 * 1024 * 1024


class MemberTooLarge(Exception):
    """A member of the container is larger than MAX_MEMBER_BYTES."""


def _read_member(archive: zipfile.ZipFile, name: str) -> bytes:
    """The bytes of one member; MemberTooLarge above MAX_MEMBER_BYTES.

    `zipfile` unpacks no more bytes than the size the directory of the ZIP
    states, so that size is the limit of the read.
    """
    if archive.getinfo(name).file_size > MAX_MEMBER_BYTES:
        raise MemberTooLarge(name)
    return archive.read(name)


def _tag(element) -> tuple[str, str]:
    """``(namespace, local name)`` for an element, without the `{...}` noise."""
    tag = element.tag
    if isinstance(tag, str) and tag.startswith("{"):
        namespace, _, local = tag[1:].partition("}")
        return namespace, local
    return "", str(tag)


#: A note's own paragraphs, and a comment's, are not body text: they are read
#: into the note where the mark is placed, and the body walk passes them by.
_NOTE_CONTAINERS = {(_TEXT, "note"), (_OFFICE, "annotation")}

#: Never body text. `text:tracked-changes` holds the change log: the text a
#: tracked deletion removed (and the author's change comments), kept so the
#: deletion can be undone. Inserted text is in the body itself, between
#: `text:change-start` and `text:change-end` markers that carry no text.
_NOT_BODY = _NOTE_CONTAINERS | {(_TEXT, "tracked-changes")}

#: Label prefix and heading per kind, as the `.doc` and RTF readers write them
#: (`word97.py`, `rtf.py`), so one letter reads the same in every format.
_NOTE_HEADINGS = (("", "Footnotes"), ("e", "Endnotes"), ("c", "Comments"))


class _Notes:
    """Footnotes, endnotes and comments met in the body, in the order met.

    The body keeps a Markdown footnote mark (``[^1]``, ``[^e1]``, ``[^c1]``)
    where the note was anchored; the note's text is written once, after the
    body, under the heading for its kind.
    """

    def __init__(self) -> None:
        self._entries: dict[str, list[tuple[str, str]]] = {
            p: [] for p, _ in _NOTE_HEADINGS
        }

    def mark(self, prefix: str, text: str) -> str:
        """The mark to put in the body for a note with this text; "" for an empty one."""
        text = " ".join(text.split())
        if not text:
            return ""
        entries = self._entries[prefix]
        label = f"{prefix}{len(entries) + 1}"
        entries.append((label, text))
        return f"[^{label}]"

    def blocks(self) -> list[str]:
        return [
            f"## {heading}\n\n"
            + "\n".join(f"[^{label}]: {text}" for label, text in entries)
            for prefix, heading in _NOTE_HEADINGS
            if (entries := self._entries[prefix])
        ]


def _note_mark(element, notes: _Notes) -> str:
    """The mark for a `text:note` or an `office:annotation`, recording its text.

    A note's body is its `text:note-body`; its `text:note-citation` is the
    number the application showed and is replaced by the mark. A comment's
    author (`dc:creator`) leads its text, as the RTF reader writes it; its
    `dc:date` is left out.
    """
    namespace, local = _tag(element)
    if namespace == _TEXT:
        kind = element.get(f"{{{_TEXT}}}note-class") or "footnote"
        body = element.find(f"{{{_TEXT}}}note-body")
        text = _block_text(body, notes) if body is not None else ""
        return notes.mark("e" if kind == "endnote" else "", text)
    author = " ".join((element.findtext(f"{{{_DC}}}creator") or "").split())
    text = _block_text(element, notes)
    return notes.mark("c", f"{author}: {text}" if author and text.strip() else text)


def _block_text(container, notes: _Notes) -> str:
    """The paragraphs and headings under a note or a comment, as one run of text.

    Lists and sections inside the note are walked into; a paragraph is read
    whole by ``_inline_text``, so what is nested in it is not visited twice.
    """
    parts: list[str] = []
    for child in container:
        kind = _tag(child)
        if kind in {(_TEXT, "p"), (_TEXT, "h")}:
            parts.append(_inline_text(child, notes))
        elif kind not in _NOTE_CONTAINERS and kind != (_DC, "creator"):
            parts.append(_block_text(child, notes))
    return " ".join(parts)


def _inline_text(element, notes: _Notes) -> str:
    """All text under one element, with OpenDocument's own whitespace elements.

    `text:s` carries a repeat count and `text:tab` and `text:line-break` are
    elements rather than characters, so a naive ``itertext`` silently runs words
    together - which reads as a conversion that worked. A note or a comment
    becomes its mark (``_Notes``), never part of the sentence it hangs off.
    """
    parts: list[str] = [element.text or ""]
    for child in element:
        namespace, local = _tag(child)
        if namespace == _TEXT and local == "line-break":
            parts.append("\n")
        elif namespace == _TEXT and local == "tab":
            parts.append(" ")
        elif namespace == _TEXT and local == "s":
            count = child.get(f"{{{_TEXT}}}c")
            parts.append(" " * (int(count) if count and count.isdigit() else 1))
        elif (namespace, local) in _NOTE_CONTAINERS:
            parts.append(_note_mark(child, notes))
        elif (namespace, local) == (_OFFICE, "annotation-end"):
            pass
        else:
            parts.append(_inline_text(child, notes))
        parts.append(child.tail or "")
    return "".join(parts)


def _heading(element, notes: _Notes) -> str:
    level = element.get(f"{{{_TEXT}}}outline-level") or "1"
    depth = min(int(level), 6) if level.isdigit() else 1
    return f"{'#' * depth} {_inline_text(element, notes).strip()}"


def _list_lines(element, notes: _Notes, depth: int = 0) -> list[str]:
    lines: list[str] = []
    for item in element:
        namespace, local = _tag(item)
        if namespace != _TEXT or local not in {"list-item", "list-header"}:
            continue
        first = True
        for block in item:
            block_ns, block_local = _tag(block)
            if block_ns == _TEXT and block_local == "list":
                lines.extend(_list_lines(block, notes, depth + 1))
            elif block_ns == _TEXT and block_local in {"p", "h"}:
                text = _inline_text(block, notes).strip()
                if text:
                    marker = "- " if first else "  "
                    lines.append(f"{'  ' * depth}{marker}{text}")
                    first = False
    return lines


def _table_lines(element, notes: _Notes) -> list[str]:
    """A Markdown table, treating the first row as the header.

    OpenDocument has no notion of a header row unless the document says so, and
    most do not - so the first row is used, which is what a reader of the
    Markdown will assume anyway. Pipes in cell text are escaped, because one
    unescaped pipe turns the rest of the table into prose.
    """
    rows: list[list[str]] = []
    for row in element.iter(f"{{{_TABLE}}}table-row"):
        cells: list[str] = []
        for cell in row:
            namespace, local = _tag(cell)
            if namespace != _TABLE or local not in {"table-cell", "covered-table-cell"}:
                continue
            text = " ".join(_inline_text(p, notes).strip() for p in cell).strip()
            cells.append(text.replace("|", "\\|").replace("\n", " "))
        if cells:
            rows.append(cells)
    if not rows:
        return []
    width = max(len(r) for r in rows)
    padded = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(padded[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in padded[1:]]
    return lines


def _render(body) -> str:
    notes = _Notes()
    parents = {child: parent for parent in body.iter() for child in parent}
    blocks: list[str] = []
    for element in body.iter():
        namespace, local = _tag(element)
        # Anything inside a note or a comment is that note's text, rendered
        # once after the body; rendering it here would print it twice. Text
        # in the change log is text the document no longer contains.
        if (namespace, local) in {
            (_TEXT, "h"),
            (_TEXT, "p"),
            (_TEXT, "list"),
            (_TABLE, "table"),
        }:
            if _inside(parents, element, _NOT_BODY):
                continue
        if namespace == _TEXT and local == "h":
            blocks.append(_heading(element, notes))
        elif namespace == _TEXT and local == "p":
            # A paragraph inside a list or a table cell is rendered by its
            # container; rendering it again would duplicate every line.
            if _inside(parents, element, {(_TEXT, "list"), (_TABLE, "table")}):
                continue
            text = _inline_text(element, notes).strip()
            if text:
                blocks.append(text)
        elif namespace == _TEXT and local == "list":
            if _inside(parents, element, {(_TEXT, "list")}):
                continue
            lines = _list_lines(element, notes)
            if lines:
                blocks.append("\n".join(lines))
        elif namespace == _TABLE and local == "table":
            lines = _table_lines(element, notes)
            if lines:
                blocks.append("\n".join(lines))
    body_text = "\n\n".join(blocks).strip()
    return "\n\n".join([body_text, *notes.blocks()]) if body_text else ""


def _inside(parents: dict, target, containers: set[tuple[str, str]]) -> bool:
    """Whether ``target`` has an ancestor of one of these kinds.

    ElementTree gives no parent pointers, so ``parents`` (child to parent, built
    once per document) is walked. The alternative - rendering a paragraph both
    on its own and again as part of its list - duplicates every line of every
    list.
    """
    node = parents.get(target)
    while node is not None:
        if _tag(node) in containers:
            return True
        node = parents.get(node)
    return False


def _page_count(archive: zipfile.ZipFile) -> int | None:
    """The page count the last application to save the file recorded, if any.

    Read when present and left unknown when not - never estimated from the
    character count, which is the same rule schema 4 applies to an amount that
    the text does not name.
    """
    try:
        meta = ElementTree.fromstring(_read_member(archive, "meta.xml"))
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile, MemberTooLarge):
        return None
    for statistic in meta.iter(f"{{{_META}}}document-statistic"):
        value = statistic.get(f"{{{_META}}}page-count")
        if value and value.isdigit():
            return int(value)
    return None


class OpenDocumentConverter(Converter):
    """`.odt` and its siblings, including the flat single-XML variants."""

    name = "opendocument"
    suffixes = _ZIPPED + _FLAT

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        suffix = path.suffix.lower()
        try:
            if suffix in _FLAT:
                root = ElementTree.fromstring(path.read_bytes())
                pages = None
            else:
                if not zipfile.is_zipfile(path):
                    return ConversionResult.failure(
                        self.name, "Not a readable OpenDocument file (not a container)"
                    )
                with zipfile.ZipFile(path) as archive:
                    mimetype = _read_mimetype(archive)
                    if not mimetype.startswith(_MIMETYPE_PREFIX):
                        # A renamed .zip passes is_zipfile. The mimetype member
                        # is what makes the container identifiable, and checking
                        # it is why this cannot "succeed" on an unrelated archive.
                        return ConversionResult.failure(
                            self.name,
                            "Not a readable OpenDocument file (container is not "
                            "an OpenDocument package)",
                        )
                    root = ElementTree.fromstring(_read_member(archive, "content.xml"))
                    pages = _page_count(archive)
        except ElementTree.ParseError as e:
            return ConversionResult.failure(
                self.name, f"OpenDocument XML is malformed: {e}"
            )
        except (KeyError, zipfile.BadZipFile) as e:
            return ConversionResult.failure(
                self.name, f"OpenDocument container unreadable: {e}"
            )
        except MemberTooLarge as e:
            return ConversionResult.failure(
                self.name,
                f"OpenDocument member {e} is larger than "
                f"{MAX_MEMBER_BYTES // (1024 * 1024)} MB and was not read",
            )
        except OSError as e:
            return ConversionResult.failure(self.name, f"Could not read the file: {e}")

        body = root.find(f"{{{_OFFICE}}}body")
        text = _render(body) if body is not None else ""
        if not text.strip():
            return ConversionResult.failure(
                self.name, "Document contained no extractable text"
            )
        return ConversionResult.success(text, self.name, page_count=pages)


def _read_mimetype(archive: zipfile.ZipFile) -> str:
    try:
        return (
            _read_member(archive, "mimetype").decode("ascii", errors="replace").strip()
        )
    except (KeyError, zipfile.BadZipFile, MemberTooLarge):
        return ""
