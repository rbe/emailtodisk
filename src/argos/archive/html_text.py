"""Minimal, dependency-free HTML -> plain text conversion.

Used as the body fallback for HTML-only messages, which are extremely
common and would otherwise export an empty ``message_body.txt``.

Deliberately built on ``html.parser.HTMLParser`` from the standard
library rather than an HTML library: the pipeline is fully local and the
goal is readable text for a downstream language model, not faithful
rendering.

What it handles
---------------
- Drops ``<script>``, ``<style>``, ``<head>``, ``<title>`` and comments.
- Turns block-level elements into line breaks and paragraphs into blank
  lines; ``<br>`` becomes a single newline.
- List items get a leading ``- ``; table cells are separated by tabs and
  table rows by newlines.
- Character/entity references are unescaped (``HTMLParser`` does this
  with ``convert_charrefs=True``).
- ``<img>`` contributes its ``alt`` text when present.
- Collapses runs of whitespace inside a line and runs of blank lines.

What it does NOT handle
-----------------------
- CSS (including ``display:none`` - hidden text is still extracted).
- Link targets: anchor text is kept, the ``href`` URL is dropped.
- Table layout/alignment, colspans, nested table structure.
- Conditional comments and any form of scripting.
- Character-set detection; callers pass an already-decoded ``str``.
"""

from __future__ import annotations

from html.parser import HTMLParser
import re

# Elements whose text content is never part of the readable body. <meta> and
# <link> are void and carry no text, so they need no skipping at all.
_SKIPPED_ELEMENTS = frozenset({"script", "style", "head", "title"})

# What each skipped element may legally contain. A start tag that is not in an
# open region's content model ends that region implicitly - which is how real
# documents end their <head>: browsers close it at the first non-metadata
# element instead of waiting for a </head> that never comes. A browser closing
# the head that way does not discard what it held, it reprocesses those tokens
# as body content, and neither does this module: see _recover_region.
#
# <script>, <style> and (from Python 3.13) <title> hold character data, so
# HTMLParser reports their content as data and never as tags; nothing can
# implicitly close them, which is why the end-of-document rule below exists.
_SKIP_CONTENT_MODEL: dict[str, frozenset[str]] = {
    "head": frozenset(
        {
            "base",
            "basefont",
            "bgsound",
            "link",
            "meta",
            "noscript",
            "script",
            "style",
            "template",
            "title",
        }
    ),
    "title": frozenset(),
    "script": frozenset(),
    "style": frozenset(),
}

# Elements whose own content is never readable body text and which HTMLParser
# may hand back verbatim as data ("title" is RCDATA from Python 3.13 on, plain
# markup before that - it is listed here either way, because a title is not
# body text on any version). When such a region turns out to be unbounded, the
# run of text before the first "<" is its genuine content and is dropped;
# whatever follows is document markup the parser wrongly swallowed and has to
# be parsed again. Regions outside this set (<head>) swallow ordinary character
# data instead, which must NOT be parsed again - see _recover_region.
_OPAQUE_TEXT_ELEMENTS = frozenset({"script", "style", "title"})

# A recovered opaque region may itself contain another unbounded region. The
# nested text always shrinks, so this only guards against pathological input.
_MAX_RECOVERY_DEPTH = 3

# Void elements have no end tag, so handle_endtag never fires for them.
_VOID_ELEMENTS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

# Elements that should start on a new line.
_BLOCK_ELEMENTS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "dd",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "ul",
    }
)

# Block elements that additionally deserve a blank line around them.
_PARAGRAPH_ELEMENTS = frozenset(
    {"blockquote", "div", "h1", "h2", "h3", "h4", "h5", "h6", "p", "pre", "table"}
)

# Sentinels wrapping the raw text of a top-level <pre> region, so
# _normalise_whitespace can find and protect it. Private-use-area code
# points: they cannot appear in real mail content, are single non-whitespace
# characters (so line-stripping and whitespace-collapsing regexes leave them
# alone), and need no escaping to use literally inside a regex.
_PRE_START = ""
_PRE_END = ""


class _SkipRegion:
    """One open skip region, and whatever text it has swallowed so far."""

    __slots__ = ("tag", "swallowed")

    def __init__(self, tag: str) -> None:
        self.tag = tag
        self.swallowed: list[str] = []


class HTMLTextExtractor(HTMLParser):
    """Accumulates the readable text of an HTML document.

    Skip regions (``<head>``, ``<style>``, ...) are tracked as a stack of the
    elements that opened them rather than as a depth counter, because the
    invariant that matters is *bounded*, not *balanced*: a region ends at its
    own end tag, at a start tag its content model cannot hold, or at the end of
    the document - and in the latter two cases the text it swallowed is
    recovered instead of discarded. Mail is full of markup that never closes
    its ``<head>``, and a counter that only a matching end tag could lower
    turned one missing tag into an empty message body.
    """

    def __init__(self, depth: int = 0) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_stack: list[_SkipRegion] = []
        self._pre_depth = 0
        self._depth = depth

    # -- skip-region bookkeeping ------------------------------------------

    def _end_regions_not_holding(self, tag: str) -> None:
        """Close every open region whose content model excludes ``tag``.

        These regions are ended by the surrounding document rather than by
        their own end tag, so what they swallowed is not skip content and is
        recovered instead of dropped.
        """
        closed: list[_SkipRegion] = []
        while self._skip_stack:
            model = _SKIP_CONTENT_MODEL.get(self._skip_stack[-1].tag, frozenset())
            if tag in model:
                break
            closed.append(self._skip_stack.pop())
        # Popped innermost-first, but an outer region's text came first in the
        # document, so recover in the opposite order.
        for region in reversed(closed):
            self._recover_region(region)

    def _end_region_named(self, tag: str) -> bool:
        """Close the innermost region opened by ``tag``. False if there is none.

        No recovery here: a region ended by its own end tag was bounded exactly
        as the author wrote it, so its content really is skip content.
        """
        for index in range(len(self._skip_stack) - 1, -1, -1):
            if self._skip_stack[index].tag == tag:
                del self._skip_stack[index:]
                return True
        return False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._end_regions_not_holding(tag)
        if tag in _SKIPPED_ELEMENTS and tag not in _VOID_ELEMENTS:
            self._skip_stack.append(_SkipRegion(tag))
            return
        if self._skip_stack:
            return

        if tag == "br":
            self._chunks.append("\n")
        elif tag == "img":
            alt = dict(attrs).get("alt")
            if alt:
                self._chunks.append(alt)
        elif tag == "li":
            self._break(1)
            self._chunks.append("- ")
        elif tag in ("td", "th"):
            self._chunks.append("\t")
        elif tag == "pre":
            # Only the outermost <pre> is a block boundary. A nested one is
            # already inside preformatted text, where an injected break would
            # be preserved verbatim by the sentinel region and show up as a
            # blank line the source never had.
            if self._pre_depth == 0:
                self._break(2)
                self._chunks.append(_PRE_START)
            self._pre_depth += 1
        elif tag in _PARAGRAPH_ELEMENTS:
            self._break(2)
        elif tag in _BLOCK_ELEMENTS:
            self._break(1)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Self-closing tags never reach handle_endtag, so they open no region -
        # but they can still end one implicitly (<head><br/> starts the body).
        self._end_regions_not_holding(tag)
        if self._skip_stack:
            return
        if tag == "br":
            self._chunks.append("\n")
        elif tag == "img":
            alt = dict(attrs).get("alt")
            if alt:
                self._chunks.append(alt)
        elif tag == "hr":
            self._break(2)

    def handle_endtag(self, tag: str) -> None:
        if self._skip_stack:
            if self._end_region_named(tag):
                return
            if tag in _SKIPPED_ELEMENTS:
                # A stray </head> with no <head> before it closes nothing.
                return
            # </body> or </html> after an unclosed <head> bounds it just as a
            # start tag would.
            self._end_regions_not_holding(tag)
            if self._skip_stack:
                return
        elif tag in _SKIPPED_ELEMENTS:
            return
        if tag in ("td", "th"):
            # Cells are separated by the tab emitted on the start tag; ending
            # the line here would put every cell on its own row.
            return
        if tag == "pre":
            self._pre_depth = max(0, self._pre_depth - 1)
            if self._pre_depth == 0:
                self._chunks.append(_PRE_END)
                self._break(2)
            # An inner </pre> closes nothing the reader can see - the text is
            # still preformatted - so it must not punch a paragraph break into
            # the middle of the block it is nested in.
            return
        if tag in _PARAGRAPH_ELEMENTS:
            self._break(2)
        elif tag in _BLOCK_ELEMENTS:
            self._break(1)

    def handle_data(self, data: str) -> None:
        if not data:
            return
        if self._skip_stack:
            # Kept, not dropped: if the region turns out never to be closed by
            # its own end tag, this is the document's body text and
            # _recover_region needs it.
            self._skip_stack[-1].swallowed.append(data)
            return
        if self._pre_depth:
            self._chunks.append(data)
            return
        # Outside <pre>, newlines in the source are just whitespace - collapse
        # them here so that only tags can introduce a line break.
        self._chunks.append(re.sub(r"\s+", " ", data))

    def _break(self, count: int) -> None:
        self._chunks.append("\n" * count)

    def _recover_region(self, region: _SkipRegion) -> None:
        """Emit the text of a region the document ended without its end tag.

        A start tag whose element the document never closes itself is not
        trustworthy evidence that what follows is unreadable - one stray
        ``<style>`` would otherwise cost the whole message, and an unterminated
        ``<head>`` is ordinary in real mail. Recovery is keyed on *how* the
        region ended, not on where: being closed by a foreign start tag,
        ``</body>`` or end-of-document all mean the same thing.

        The two region kinds need opposite treatment. A non-opaque region
        (``<head>``) swallowed character data that ``HTMLParser`` has already
        entity-decoded, and the tags around it were reported as real tokens and
        handled normally - so its text is emitted as text. Parsing it again
        would read escaped markup such as ``&lt;p&gt;`` back as a tag and eat
        it. An opaque region's inner markup, by contrast, reaches us *as* data
        and has never been parsed, so the run before the first ``<`` is the
        element's genuine content and is dropped while the rest is converted.
        """
        swallowed = "".join(region.swallowed)
        if region.tag not in _OPAQUE_TEXT_ELEMENTS:
            if swallowed.strip():
                self._chunks.append(re.sub(r"\s+", " ", swallowed))
            return
        if self._depth >= _MAX_RECOVERY_DEPTH:
            return
        markup_start = swallowed.find("<")
        if markup_start == -1:
            return
        markup = swallowed[markup_start:]
        if not markup.strip():
            return
        recovered = _convert(markup, self._depth + 1)
        if recovered:
            self._chunks.append("\n\n" + recovered)

    def _recover_unbounded_regions(self) -> None:
        """Rescue the text of every region still open at the end of the document.

        Everything after an unbounded region's start tag is inside it, so
        appending in stack order (outermost first) preserves document order.
        """
        regions, self._skip_stack = self._skip_stack, []
        for region in regions:
            self._recover_region(region)

    def get_text(self) -> str:
        self._recover_unbounded_regions()
        return _normalise_whitespace("".join(self._chunks))


def _normalise_whitespace(text: str) -> str:
    # Tabs are meaningful (table cells), so they are preserved while other
    # intra-line whitespace runs collapse to a single space.
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")

    # <pre> is the one place source whitespace (indentation, alignment) is
    # significant - code, logs, fixed-width tables. Stash each region behind a
    # single-line placeholder before the line-stripping below, which would
    # otherwise flatten every line's leading/trailing spaces indiscriminately,
    # then restore the verbatim text afterwards.
    pre_blocks: list[str] = []

    def _stash(match: re.Match[str]) -> str:
        pre_blocks.append(match.group(1))
        return f"\x00PRE{len(pre_blocks) - 1}\x00"

    text = re.sub(
        f"{re.escape(_PRE_START)}(.*?){re.escape(_PRE_END)}",
        _stash,
        text,
        flags=re.DOTALL,
    )

    text = re.sub(r"[^\S\n\t]+", " ", text)
    text = re.sub(r" *\t[ \t]*", "\t", text)
    lines = [line.strip(" \t") for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Strip before restoring pre content: the placeholder token is a single
    # non-whitespace character, so strip() stops there and never eats into
    # indentation a <pre> block happens to have at the very start/end of the
    # document.
    text = text.strip()

    for index, block in enumerate(pre_blocks):
        text = text.replace(f"\x00PRE{index}\x00", block)

    return text


def html_to_text(html: str) -> str:
    """Convert an HTML document or fragment to readable plain text."""
    if not html:
        return ""
    return _convert(html, depth=0)


def _convert(html: str, depth: int) -> str:
    parser = HTMLTextExtractor(depth=depth)
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        # HTMLParser is lenient, but never let malformed mail abort an export;
        # whatever was parsed before the failure is still useful.
        pass
    return parser.get_text()
