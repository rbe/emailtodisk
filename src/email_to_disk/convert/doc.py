"""``.doc`` attachments: Word 97-2003, and what else arrives under that name.

A ``.doc`` is whatever the sending program wrote and called a Word file. Word
itself writes the binary format (``cfb`` and ``word97``), but programs that
"export to Word" often write RTF, an HTML page or Word's single-file web page
(MHTML), and a ``.docx`` sometimes travels renamed. So the converter looks at
the bytes, never at the name, and hands each kind to the reader that already
exists for it: ``rtf``, ``archive.html_text`` for HTML (the same converter the
exporter uses for HTML bodies), MarkItDown for a ``.docx``. A plain-text file
saved as ``.doc`` is read as text. Anything else is refused with what it is not,
rather than guessed at.

**Why not LibreOffice or antiword.** Both would read more of the format, and
both are a program the owner has to install, behave differently per machine,
and - for LibreOffice - can load linked images and data from the network while
opening a document, which a local-only pipeline cannot allow for attachments
from strangers. The readers here are the standard library and nothing else.
"""

from __future__ import annotations

import email
import email.policy
import re
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.archive.html_text import html_to_text
from email_to_disk.convert.base import Converter, ConversionResult
from email_to_disk.convert.cfb import CompoundFile, CompoundFileError, is_compound_file
from email_to_disk.convert.rtf import RtfError, rtf_to_markdown
from email_to_disk.convert.word97 import WordFormatError, read_word_document

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

_HTML_START = re.compile(rb"<(!doctype\s+html|html|head|body|meta|div|p|table)[\s>]")
_CHARSET = re.compile(rb"charset\s*=\s*[\"']?([A-Za-z0-9_.:-]+)")
_WORD2_MAGIC = b"\xdb\xa5"


class DocConverter(Converter):
    name = "doc"
    suffixes = (".doc",)

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        try:
            data = path.read_bytes()
        except OSError as e:
            return ConversionResult.failure(self.name, f"Could not read the file: {e}")
        if not data.strip(b"\x00 \t\r\n"):
            return ConversionResult.failure(self.name, "The file is empty")
        try:
            text = _read(path, data)
        except (WordFormatError, CompoundFileError, RtfError) as e:
            return ConversionResult.failure(
                self.name, f"Not a readable Word document: {e}"
            )
        except (
            Exception
        ) as e:  # the fail-soft contract: one bad file never stops the batch
            return ConversionResult.failure(
                self.name, f"Word extraction failed: {type(e).__name__}: {e}"
            )
        if not text.strip():
            return ConversionResult.failure(
                self.name, "Document contained no extractable text"
            )
        return ConversionResult.success(text, self.name)


def _read(path: Path, data: bytes) -> str:
    if is_compound_file(data):
        return read_word_document(CompoundFile(data))
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    lowered = head.lower()
    if lowered.startswith(b"{\\rtf"):
        return rtf_to_markdown(data)
    if data[:4] == b"PK\x03\x04":
        return _renamed_docx(path)
    if lowered.startswith(b"mime-version:") or (
        lowered.startswith(b"content-") and b"multipart/related" in lowered
    ):
        return _web_archive(data)
    if lowered.startswith(b"<") and _HTML_START.search(lowered):
        return html_to_text(_decode_html(data, head))
    if data[:2] == _WORD2_MAGIC:
        raise WordFormatError("a Word 2.0 document; Word 6.0 and later can be read")
    text = _plain_text(data)
    if text is None:
        raise WordFormatError(
            "unrecognised content: not Word 97-2003 or 6.0/95, RTF, HTML or a renamed .docx"
        )
    return text


def _renamed_docx(path: Path) -> str:
    """A ``.docx`` sent as ``.doc``: read by the converter for ``.docx``."""
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
    if "word/document.xml" not in names:
        raise WordFormatError("a ZIP archive, but not a Word document inside")
    # Imported here: only this rare path needs MarkItDown.
    from markitdown import StreamInfo

    from email_to_disk.convert.engine import markitdown_engine

    result = markitdown_engine().convert(
        str(path), stream_info=StreamInfo(extension=".docx")
    )
    return result.text_content if result else ""


def _web_archive(data: bytes) -> str:
    """Word's single-file web page (MHTML): the HTML part, as HTML."""
    message = email.message_from_bytes(data, policy=email.policy.default)
    for part in message.walk():
        if part.get_content_type() == "text/html":
            return html_to_text(part.get_content())
    raise WordFormatError("a web archive (MHTML) without an HTML page in it")


def _decode_html(data: bytes, head: bytes) -> str:
    declared = _CHARSET.search(head)
    for encoding in ((declared.group(1).decode("ascii"),) if declared else ()) + (
        "utf-8",
    ):
        try:
            return data.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("cp1252", errors="replace")


def _plain_text(data: bytes) -> str | None:
    """The file as text, when it is plainly text: no NUL bytes and almost all printable.

    Nearly every byte is a printable character in Windows-1252, so text that is
    not UTF-8 must also be mostly ASCII, as Western text is; otherwise a run of
    any one high byte would pass as a document.
    """
    if b"\x00" in data[:8192]:
        return None
    try:
        text, western = data.decode("utf-8"), False
    except UnicodeDecodeError:
        text, western = data.decode("cp1252", errors="replace"), True
    sample = text[:8192]
    printable = sum(ch.isprintable() or ch in "\t\r\n" for ch in sample)
    if printable < 0.98 * len(sample):
        return None
    if western and sum(ch.isascii() for ch in sample) < 0.8 * len(sample):
        return None
    return text
