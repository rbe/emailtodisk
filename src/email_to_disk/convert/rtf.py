"""RTF to Markdown, with the stdlib only.

Here for ``.doc`` attachments that are RTF under a Word name, which is what many
programs mean by "export to Word" (see ``doc.py``). RTF is a stream of groups
``{...}``, control words such as ``\\par``, and text; reading it is keeping the
text that belongs to the document and dropping the groups that describe it.

**Not every ignorable group is ignorable.** ``{\\*\\...}`` marks a destination
an old reader may skip, and a naive stripper skips them all - but writers put
footnotes (``{\\*\\footnote``), comments (``{\\*\\annotation``) and a field's
instruction (``{\\*\\fldinst``) there. Footnotes, endnotes and comments are kept
the way the Word reader keeps them, as Markdown footnotes; a ``HYPERLINK`` field
keeps its address as a Markdown link; headers and footers follow the body.
``\\listtext`` is kept too: it is the list number or bullet a writer spells out
for readers that do not number lists themselves, which is exactly this one.

**Characters come from three places.** ``\\uN`` is a Unicode character, followed
by ``\\ucN`` fallback characters meant for older readers, which must not be
printed as well. ``\\'hh`` is a byte in the code page of the current font's
charset, or of ``\\ansicpg``; consecutive bytes are decoded together, because
East Asian code pages spend two of them on one character. Plain text is ASCII.

Tables come out as Markdown tables through ``textflow``: ``\\intbl`` marks a
paragraph as being in a table, ``\\cell`` and ``\\row`` close a cell and a row.
"""

from __future__ import annotations

import re

from email_to_disk.convert.textflow import TextFlow

#: Windows font charsets whose text is not in the document's ANSI code page.
_CHARSET_CODEPAGES = {
    77: "mac_roman",
    128: "cp932",
    129: "cp949",
    134: "cp936",
    136: "cp950",
    161: "cp1253",
    162: "cp1254",
    163: "cp1258",
    177: "cp1255",
    178: "cp1256",
    186: "cp1257",
    204: "cp1251",
    222: "cp874",
    238: "cp1250",
    255: "cp437",
}

#: Destinations whose text is never part of the document.
_SKIPPED = frozenset(
    {
        "fonttbl",
        "colortbl",
        "stylesheet",
        "info",
        "pict",
        "listtable",
        "listoverridetable",
        "revtbl",
        "rsidtbl",
        "generator",
        "xmlnstbl",
        "themedata",
        "colorschememapping",
        "datastore",
        "latentstyles",
        "filetbl",
        "pgdsctbl",
        "objdata",
        "objclass",
        "datafield",
        "bkmkstart",
        "bkmkend",
        "ftnsep",
        "ftnsepc",
        "aftnsep",
        "aftnsepc",
        "atnid",
        "atndate",
        "atnref",
        "shppict",
        "nonshppict",
        "fldtype",
        "pn",
    }
)
_HEADERS = frozenset(
    {
        "header",
        "headerl",
        "headerr",
        "headerf",
        "footer",
        "footerl",
        "footerr",
        "footerf",
    }
)
_CHARACTERS = {
    "emdash": "\u2014",
    "endash": "\u2013",
    "lquote": "\u2018",
    "rquote": "\u2019",
    "ldblquote": "\u201c",
    "rdblquote": "\u201d",
    "bullet": "\u2022",
    "emspace": " ",
    "enspace": " ",
    "qmspace": " ",
    "line": "\n",
    "tab": "\t",
}
_SYMBOLS = {"~": " ", "-": "", "_": "-", "{": "{", "}": "}", "\\": "\\"}
_TOKEN = re.compile(
    r"\\([a-zA-Z]{1,32})(-?\d{1,10})? ?"  # control word, its parameter, its delimiter
    r"|\\'([0-9a-fA-F]{2})"  # a byte in the current code page
    r"|\\([^a-zA-Z'])"  # control symbol
    r"|([{}])"
    r"|([^\\{}\r\n]+)"  # text
    r"|[\r\n]+",  # line breaks in the file are not text
)
_LINK = re.compile(r'^\s*HYPERLINK\s+"([^"]+)"', re.IGNORECASE)
_NOTE_HEADINGS = (("", "Footnotes"), ("e", "Endnotes"), ("c", "Comments"))


class RtfError(ValueError):
    """Not readable as RTF; the message says why."""


def rtf_to_markdown(data: bytes) -> str:
    text = data.decode("latin-1")
    if not text.lstrip().startswith("{\\rtf"):
        raise RtfError("not RTF (no {\\rtf header)")
    return _Reader().read(text)


class _State:
    """What a group sees: inherited from its parent, restored at its ``}``."""

    __slots__ = ("sink", "skip", "uc", "codepage", "in_table", "fonts")

    def __init__(self) -> None:
        self.sink = "body"
        self.skip = False
        self.uc = 1
        self.codepage = "cp1252"
        self.in_table = False
        self.fonts = False

    def copy(self) -> "_State":
        other = _State.__new__(_State)
        for name in self.__slots__:
            setattr(other, name, getattr(self, name))
        return other


class _Reader:
    def __init__(self) -> None:
        self._state = _State()
        self._stack: list[_State] = []
        self._ansi = "cp1252"
        self._font_codepages: dict[int, str] = {}
        self._defining_font: int | None = None
        self._flows = {"body": TextFlow(), "headers": TextFlow()}
        self._lines: dict[str, list[str]] = {"body": [], "headers": []}
        self._notes: list[tuple[str, str]] = []  # (label, sink)
        self._counts = {"": 0, "e": 0, "c": 0}
        self._author = ""
        self._bytes = bytearray()
        self._fallback = 0  # \uc characters still to drop after a \u
        self._starting = False  # the next control word opens this group
        self._ignorable = False  # ... and was marked \*
        # Open fields: [instruction parts, sink, result start, group depth].
        self._fields: list[list] = []

    def read(self, text: str) -> str:
        pos = 0
        while pos < len(text):
            match = _TOKEN.match(text, pos)
            if match is None:  # a lone backslash at the very end
                break
            pos = match.end()
            word, param, hex_byte, symbol, brace, plain = match.groups()
            if hex_byte is not None:
                self._byte(int(hex_byte, 16))
                continue
            self._flush_bytes()
            if word is not None:
                if word == "bin" and param:
                    pos += max(0, int(param))  # raw binary data, never text
                else:
                    self._control(word, int(param) if param else None)
            elif symbol is not None:
                self._symbol(symbol)
            elif brace == "{":
                self._stack.append(self._state.copy())
                self._starting, self._ignorable, self._fallback = True, False, 0
            elif brace == "}":
                self._end_group()
            elif plain is not None:
                self._text(plain)
        self._flush_bytes()
        return self._markdown()

    # ── tokens ───────────────────────────────────────────────────────────

    def _control(self, word: str, param: int | None) -> None:
        state = self._state
        opens_group, ignorable = self._starting, self._ignorable
        self._starting = self._ignorable = False
        if state.fonts:
            if word == "f" and param is not None:
                self._defining_font = param
            elif (
                word == "fcharset"
                and param in _CHARSET_CODEPAGES
                and self._defining_font is not None
            ):
                self._font_codepages[self._defining_font] = _CHARSET_CODEPAGES[param]
            return
        if word == "u" and param is not None:
            value = param + 65536 if param < 0 else param
            self._fallback = 0
            if value <= 0x10FFFF:
                self._write(chr(value))
            self._fallback = state.uc
            return
        self._fallback = 0
        if word == "uc" and param is not None:
            state.uc = max(0, param)
        elif word == "ansicpg" and param:
            self._ansi = state.codepage = f"cp{param}"
        elif word == "f" and param is not None:
            state.codepage = self._font_codepages.get(param, self._ansi)
        elif word == "fonttbl":
            state.fonts = state.skip = True
        elif word in _SKIPPED:
            state.skip = True
        elif word in _HEADERS:
            state.sink = "headers"
        elif word == "footnote":
            self._open_note("")
        elif word == "ftnalt" and state.sink.startswith("note:"):
            self._make_endnote()
        elif word == "annotation":
            self._open_note("c")
        elif word == "atnauthor":
            state.sink, self._author = "author", ""
        elif word == "field":
            self._fields.append([[], state.sink, None, len(self._stack)])
        elif word == "fldinst":
            state.sink = "fieldinst"
        elif word == "fldrslt" and self._fields:
            state.sink = self._fields[-1][1]
            self._fields[-1][2] = len(self._lines.setdefault(state.sink, []))
        elif word in ("par", "sect", "page"):
            self._paragraph()
        elif word in ("cell", "nestcell"):
            self._paragraph(end_cell=True)
        elif word in ("row", "nestrow"):
            if not state.skip and state.sink in self._flows:
                self._flows[state.sink].end_row()
        elif word == "intbl":
            state.in_table = True
        elif word == "pard":
            state.in_table = False
        elif word in _CHARACTERS:
            self._write(_CHARACTERS[word])
        elif opens_group and ignorable:
            state.skip = (
                True  # a destination this reader does not know, marked skippable
            )

    def _symbol(self, symbol: str) -> None:
        self._fallback = 0
        if symbol == "*":
            self._ignorable = True
            return
        self._starting = self._ignorable = False
        if symbol in "\r\n":  # a backslash before a line break is a paragraph mark
            self._paragraph()
        elif symbol in _SYMBOLS:
            self._write(_SYMBOLS[symbol])

    def _text(self, text: str) -> None:
        self._starting = self._ignorable = False
        if self._fallback:
            dropped = min(self._fallback, len(text))
            text, self._fallback = text[dropped:], self._fallback - dropped
        if text:
            self._write(text)

    def _byte(self, value: int) -> None:
        self._starting = self._ignorable = False
        if self._fallback:
            self._fallback -= 1
        else:
            self._bytes.append(value)

    def _flush_bytes(self) -> None:
        if not self._bytes:
            return
        raw, self._bytes = bytes(self._bytes), bytearray()
        try:
            decoded = raw.decode(self._state.codepage, errors="replace")
        except LookupError:  # a code page Python does not know
            decoded = raw.decode("cp1252", errors="replace")
        self._write(decoded)

    # ── groups and where text goes ───────────────────────────────────────

    def _end_group(self) -> None:
        self._starting = self._ignorable = False
        self._fallback = 0
        if self._fields and self._fields[-1][3] == len(self._stack):
            self._close_field()
        if self._stack:
            self._state = self._stack.pop()

    def _open_note(self, prefix: str) -> None:
        self._counts[prefix] += 1
        label = f"{prefix}{self._counts[prefix]}"
        self._write(f"[^{label}]")  # into the text the note hangs off
        sink = f"note:{label}"
        self._notes.append((label, sink))
        self._lines[sink] = (
            [f"{self._author}: "] if prefix == "c" and self._author else []
        )
        self._author = ""
        self._state.sink, self._state.skip, self._state.in_table = sink, False, False

    def _make_endnote(self) -> None:
        """``\\ftnalt`` turns the footnote just opened into an endnote."""
        label, sink = self._notes.pop()
        self._counts[""] -= 1
        self._counts["e"] += 1
        new_label = f"e{self._counts['e']}"
        self._notes.append((new_label, f"note:{new_label}"))
        self._lines[f"note:{new_label}"] = self._lines.pop(sink)
        self._state.sink = f"note:{new_label}"
        parent = self._lines.get(self._stack[-1].sink if self._stack else "body", [])
        for i in range(len(parent) - 1, -1, -1):
            if parent[i] == f"[^{label}]":
                parent[i] = f"[^{new_label}]"
                break

    def _close_field(self) -> None:
        instruction, sink, start, _ = self._fields.pop()
        match = _LINK.match("".join(instruction))
        line = self._lines.get(sink, [])
        if match and start is not None and start <= len(line):
            label = "".join(line[start:]).strip()
            if label:
                line[start:] = [f"[{label}]({match.group(1)})"]

    def _write(self, text: str) -> None:
        state = self._state
        if state.skip:
            return
        if state.sink == "fieldinst":
            if self._fields:
                self._fields[-1][0].append(text)
        elif state.sink == "author":
            self._author += text
        else:
            self._lines.setdefault(state.sink, []).append(text)

    def _paragraph(self, *, end_cell: bool = False) -> None:
        state = self._state
        if state.skip or state.sink in ("fieldinst", "author"):
            return
        line = self._lines.setdefault(state.sink, [])
        text = _clean("".join(line))
        line.clear()
        for field in self._fields:  # a link never spans paragraphs
            if field[1] == state.sink:
                field[2] = None
        if state.sink.startswith("note:"):
            line.append(text + " ")  # a note is kept as one line
            return
        flow = self._flows[state.sink]
        if end_cell:
            flow.end_cell(text)
        else:
            flow.paragraph(text, in_table=state.in_table)

    # ── output ───────────────────────────────────────────────────────────

    def _markdown(self) -> str:
        for sink, flow in self._flows.items():
            rest = _clean("".join(self._lines[sink]))
            if rest:
                flow.paragraph(rest)
        blocks = [self._flows["body"].markdown()]
        for prefix, heading in _NOTE_HEADINGS:
            entries = [
                f"[^{label}]: {' '.join(''.join(self._lines[sink]).split())}"
                for label, sink in self._notes
                if label.rstrip("0123456789") == prefix
            ]
            if entries:
                blocks.append(f"## {heading}\n\n" + "\n".join(entries))
        headers: list[str] = []
        for block in self._flows["headers"].markdown().split("\n\n"):
            if block and block not in headers:
                headers.append(block)
        if headers:
            blocks.append("## Headers and footers\n\n" + "\n\n".join(headers))
        text = "\n\n".join(b for b in blocks if b.strip()).strip()
        # \u gives surrogate halves for characters beyond the BMP; join them.
        return text.encode("utf-16-le", errors="surrogatepass").decode(
            "utf-16-le", errors="replace"
        )


def _clean(text: str) -> str:
    return re.sub(r"[\x00-\x08\x0b-\x1f]", "", text).strip()
