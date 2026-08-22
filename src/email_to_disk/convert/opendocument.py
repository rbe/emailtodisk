"""OpenDocument (`.odt`, `.ods`, `.odp`, `.fodt`) to Markdown, with the stdlib only.

An OpenDocument file is a ZIP holding `content.xml`, and both halves of that are
in the standard library. So this format costs no new package, no C extension and
nothing that could reach the network - the bar this project sets, and the reason
[`docs/bugs/README.md`](../../../docs/bugs/README.md) records an HTML parsing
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

_MIMETYPE_PREFIX = "application/vnd.oasis.opendocument"

#: Suffixes that are a ZIP container, and the flat single-XML variants that are
#: not. `.fodt` falls out almost free once the XML mapping exists.
_ZIPPED = (".odt", ".ods", ".odp")
_FLAT = (".fodt", ".fods", ".fodp")


def _tag(element) -> tuple[str, str]:
    """``(namespace, local name)`` for an element, without the `{...}` noise."""
    tag = element.tag
    if isinstance(tag, str) and tag.startswith("{"):
        namespace, _, local = tag[1:].partition("}")
        return namespace, local
    return "", str(tag)


def _inline_text(element) -> str:
    """All text under one element, with OpenDocument's own whitespace elements.

    `text:s` carries a repeat count and `text:tab` and `text:line-break` are
    elements rather than characters, so a naive ``itertext`` silently runs words
    together - which reads as a conversion that worked.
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
        else:
            parts.append(_inline_text(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _heading(element) -> str:
    level = element.get(f"{{{_TEXT}}}outline-level") or "1"
    depth = min(int(level), 6) if level.isdigit() else 1
    return f"{'#' * depth} {_inline_text(element).strip()}"


def _list_lines(element, depth: int = 0) -> list[str]:
    lines: list[str] = []
    for item in element:
        namespace, local = _tag(item)
        if namespace != _TEXT or local not in {"list-item", "list-header"}:
            continue
        first = True
        for block in item:
            block_ns, block_local = _tag(block)
            if block_ns == _TEXT and block_local == "list":
                lines.extend(_list_lines(block, depth + 1))
            elif block_ns == _TEXT and block_local in {"p", "h"}:
                text = _inline_text(block).strip()
                if text:
                    marker = "- " if first else "  "
                    lines.append(f"{'  ' * depth}{marker}{text}")
                    first = False
    return lines


def _table_lines(element) -> list[str]:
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
            text = " ".join(_inline_text(p).strip() for p in cell).strip()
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
    blocks: list[str] = []
    for element in body.iter():
        namespace, local = _tag(element)
        if namespace == _TEXT and local == "h":
            blocks.append(_heading(element))
        elif namespace == _TEXT and local == "p":
            # A paragraph inside a list or a table cell is rendered by its
            # container; rendering it again would duplicate every line.
            if _inside(body, element, {(_TEXT, "list"), (_TABLE, "table")}):
                continue
            text = _inline_text(element).strip()
            if text:
                blocks.append(text)
        elif namespace == _TEXT and local == "list":
            if _inside(body, element, {(_TEXT, "list")}):
                continue
            lines = _list_lines(element)
            if lines:
                blocks.append("\n".join(lines))
        elif namespace == _TABLE and local == "table":
            lines = _table_lines(element)
            if lines:
                blocks.append("\n".join(lines))
    return "\n\n".join(blocks).strip()


def _inside(root, target, containers: set[tuple[str, str]]) -> bool:
    """Whether ``target`` has an ancestor of one of these kinds, under ``root``.

    ElementTree gives no parent pointers, so this walks. The tree is one
    document and the alternative - rendering a paragraph both on its own and
    again as part of its list - duplicates every line of every list.
    """
    parents = {child: parent for parent in root.iter() for child in parent}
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
        meta = ElementTree.fromstring(archive.read("meta.xml"))
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile):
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
                    root = ElementTree.fromstring(archive.read("content.xml"))
                    pages = _page_count(archive)
        except ElementTree.ParseError as e:
            return ConversionResult.failure(self.name, f"OpenDocument XML is malformed: {e}")
        except (KeyError, zipfile.BadZipFile) as e:
            return ConversionResult.failure(self.name, f"OpenDocument container unreadable: {e}")
        except OSError as e:
            return ConversionResult.failure(self.name, f"Could not read the file: {e}")

        body = root.find(f"{{{_OFFICE}}}body")
        text = _render(body) if body is not None else ""
        if not text.strip():
            return ConversionResult.failure(self.name, "Document contained no extractable text")
        return ConversionResult.success(text, self.name, page_count=pages)


def _read_mimetype(archive: zipfile.ZipFile) -> str:
    try:
        return archive.read("mimetype").decode("ascii", errors="replace").strip()
    except (KeyError, zipfile.BadZipFile):
        return ""
