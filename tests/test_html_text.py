import pytest

from email_to_disk.archive.html_text import _SKIPPED_ELEMENTS, html_to_text


def test_empty_input():
    """id: ADR-0012"""
    assert html_to_text("") == ""
    assert html_to_text("   ") == ""


def test_script_and_style_content_is_dropped():
    """id: ADR-0012"""
    html = (
        "<html><head><style>body{color:red}</style>"
        "<title>Ignored title</title></head>"
        "<body><script>var secret = 1;</script><p>Visible</p></body></html>"
    )
    text = html_to_text(html)
    assert text == "Visible"
    assert "color:red" not in text
    assert "var secret" not in text
    assert "Ignored title" not in text


def test_paragraphs_become_blank_line_separated():
    """id: ADR-0012"""
    text = html_to_text("<p>One</p><p>Two</p>")
    assert text == "One\n\nTwo"


def test_br_becomes_a_single_newline():
    """id: ADR-0012"""
    assert html_to_text("<p>Line one<br>Line two</p>") == "Line one\nLine two"


def test_list_items_get_a_bullet():
    """id: ADR-0012"""
    text = html_to_text("<ul><li>Alpha</li><li>Beta</li></ul>")
    assert "- Alpha" in text
    assert "- Beta" in text
    assert text.index("- Alpha") < text.index("- Beta")


def test_entities_are_unescaped():
    """id: ADR-0012"""
    assert (
        html_to_text("<p>A &amp; B &lt;tag&gt; &quot;q&quot; &#233;</p>")
        == 'A & B <tag> "q" é'
    )


def test_non_breaking_space_becomes_a_normal_space():
    """id: ADR-0012"""
    assert html_to_text("<p>a&nbsp;b</p>") == "a b"


def test_whitespace_runs_collapse():
    """id: ADR-0012"""
    assert html_to_text("<p>lots     of\n\n   space</p>") == "lots of space"


def test_table_cells_are_tab_separated_and_rows_newline_separated():
    """id: ADR-0012"""
    text = html_to_text(
        "<table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>"
    )
    lines = [line for line in text.split("\n") if line]
    assert lines == ["a\tb", "c\td"]


def test_image_alt_text_is_kept():
    """id: ADR-0012"""
    assert (
        html_to_text('<p><img src="cid:x" alt="Company logo"> Hello</p>')
        == "Company logo Hello"
    )


def test_link_text_is_kept_and_the_href_is_dropped():
    """id: ADR-0012"""
    text = html_to_text(
        '<p>See <a href="https://example.invalid/secret">the doc</a>.</p>'
    )
    assert text == "See the doc."
    assert "example.invalid" not in text


def test_headings_are_separated_from_following_text():
    """id: ADR-0012"""
    text = html_to_text("<h1>Title</h1><p>Body</p>")
    assert text == "Title\n\nBody"


def test_blank_line_runs_are_collapsed():
    """id: ADR-0012"""
    text = html_to_text("<div><p>a</p></div><div></div><div><p>b</p></div>")
    assert "\n\n\n" not in text


def test_pre_blocks_keep_their_line_breaks():
    """id: ADR-0012"""
    text = html_to_text("<pre>line one\nline two</pre>")
    assert text == "line one\nline two"


def test_pre_blocks_keep_their_indentation():
    """Bug: _normalise_whitespace stripped every line unconditionally,
    including inside <pre>, so code/log/table indentation was destroyed
    before anything downstream saw it.

    id: ADR-0012
    """
    html = "<pre>  def foo():\n      return 1</pre>"
    text = html_to_text(html)
    assert "  def foo():" in text
    assert "      return 1" in text


def test_pre_block_indentation_survives_surrounding_paragraphs():
    """id: ADR-0012"""
    html = "<p>before</p><pre>  indented\n    more indented</pre><p>after</p>"
    text = html_to_text(html)
    assert "before" in text
    assert "  indented" in text
    assert "    more indented" in text
    assert "after" in text
    # Surrounding text still gets normal whitespace collapsing/line-stripping.
    assert not text.startswith(" ")


def test_pre_block_at_very_start_of_document_keeps_leading_indentation():
    """Regression guard: the final overall .strip() must not eat into a
    <pre> block's own indentation just because it happens to sit at the
    very start of the document, after only whitespace.

    id: ADR-0012
    """
    text = html_to_text("<pre>    indented from the start</pre>")
    assert "    indented from the start" in text


def test_multiple_pre_blocks_each_keep_their_own_indentation():
    """id: ADR-0012"""
    html = "<pre>  one\n    two</pre><p>middle</p><pre>   three</pre>"
    text = html_to_text(html)
    assert "  one" in text
    assert "    two" in text
    assert "middle" in text
    assert "   three" in text


def test_non_pre_indentation_is_still_collapsed_as_before():
    """The fix must be scoped to <pre> only - ordinary paragraph indentation
    stays normalised, matching every other existing whitespace test.

    id: ADR-0012
    """
    text = html_to_text("<p>   lots   of   space   </p>")
    assert text == "lots of space"


def test_malformed_html_does_not_raise():
    """id: ADR-0012"""
    text = html_to_text("<p>unclosed <b>bold <div>nested</p></b>")
    assert "unclosed" in text
    assert "nested" in text


def test_plain_text_without_tags_passes_through():
    """id: ADR-0012"""
    assert html_to_text("just words") == "just words"


def test_realistic_html_email_body():
    """id: ADR-0012"""
    html = """
    <html><body style="font-family:sans-serif">
      <div class="wrapper">
        <p>Dear Sir or Madam,</p>
        <p>please find the summary below:</p>
        <ul><li>Item one</li><li>Item two</li></ul>
        <p>Kind regards,<br>A. Sender</p>
      </div>
    </body></html>
    """
    text = html_to_text(html)
    assert text.startswith("Dear Sir or Madam,")
    assert "- Item one" in text
    assert text.endswith("Kind regards,\nA. Sender")


# --------------------------------------------------------------------------
# Void elements in the skip set: <meta>/<link> have no end tag, so treating
# them as containers raised the skip counter forever and swallowed the whole
# document. Every real HTML email carries <meta charset>, so this silently
# emptied both HTML attachments and the exporter's HTML body fallback.
# --------------------------------------------------------------------------

REALISTIC_HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><link rel="stylesheet" href="mail.css">
<title>Ignored</title><style>p { color: red; }</style></head>
<body><p>Sehr geehrte Frau M&uuml;ller,</p>
<p>anbei die Unterlagen.</p></body></html>"""


def test_meta_and_link_do_not_swallow_the_document():
    """id: ADR-0012"""
    text = html_to_text(REALISTIC_HTML)
    assert "Sehr geehrte Frau Müller," in text
    assert "anbei die Unterlagen." in text


def test_head_only_content_is_still_dropped():
    """id: ADR-0012"""
    text = html_to_text(REALISTIC_HTML)
    assert "Ignored" not in text
    assert "color: red" not in text


def test_self_closing_meta_also_survives():
    """id: ADR-0012"""
    assert "Body text" in html_to_text(
        '<html><head><meta charset="utf-8" /></head><body>Body text</body></html>'
    )


def test_bare_meta_outside_head_does_not_truncate():
    """id: ADR-0012"""
    assert "After" in html_to_text(
        '<div>Before</div><meta name="x" content="y"><div>After</div>'
    )


# --------------------------------------------------------------------------
# Unbounded skip regions. The void-element bug above was the first instance of
# a class: a skip region that nothing ever closes swallows the rest of the
# document. An unclosed <head> is ordinary in real mail (browsers close it
# implicitly at <body>), and an unclosed <style> is a single missing tag away.
# These tests are written over the whole skip set so a *new* member of it
# cannot reopen the class.
# --------------------------------------------------------------------------

BODY_MARKER = "Wichtiger Vertragstext ueber 1.200 EUR."
OPAQUE = "opaque{content:that belongs to the element}"

# <script>/<style>/<title> hold character data, so text inside an unclosed one
# is genuinely theirs and stays dropped. <head> holds elements, so text inside
# an unclosed one is body text the document misplaced - HTML5 reprocesses it
# into the body rather than discarding it, and so must we: that text is
# indistinguishable from the body of an HTML-only message.
_OPAQUE_SKIP_ELEMENTS = sorted(_SKIPPED_ELEMENTS - {"head"})
_ELEMENT_SKIP_ELEMENTS = sorted(_SKIPPED_ELEMENTS & {"head"})


@pytest.mark.parametrize("tag", _OPAQUE_SKIP_ELEMENTS)
def test_an_unclosed_opaque_element_never_swallows_the_document(tag: str):
    """id: ADR-0012"""
    html = (
        '<html><head><meta charset="utf-8">'
        f"<{tag}>{OPAQUE}"
        f"<body><p>{BODY_MARKER}</p></body></html>"
    )
    text = html_to_text(html)
    assert BODY_MARKER in text
    assert "opaque" not in text


@pytest.mark.parametrize("tag", _ELEMENT_SKIP_ELEMENTS)
def test_an_unclosed_element_region_never_swallows_the_document(tag: str):
    """id: ADR-0012"""
    html = (
        '<html><head><meta charset="utf-8">'
        f"<{tag}>{OPAQUE}"
        f"<body><p>{BODY_MARKER}</p></body></html>"
    )
    text = html_to_text(html)
    assert BODY_MARKER in text
    assert OPAQUE in text


@pytest.mark.parametrize("tag", _OPAQUE_SKIP_ELEMENTS)
def test_an_unclosed_opaque_element_without_a_body_tag_still_yields_its_text(tag: str):
    # Nothing here bounds the region except the block element that cannot live
    # inside it, or the end of the document.
    """id: ADR-0012"""
    html = f"<html><{tag}>{OPAQUE}<p>{BODY_MARKER}</p></html>"
    text = html_to_text(html)
    assert BODY_MARKER in text
    assert "opaque" not in text


@pytest.mark.parametrize("tag", _ELEMENT_SKIP_ELEMENTS)
def test_an_unclosed_element_region_without_a_body_tag_still_yields_its_text(tag: str):
    """id: ADR-0012"""
    html = f"<html><{tag}>{OPAQUE}<p>{BODY_MARKER}</p></html>"
    text = html_to_text(html)
    assert BODY_MARKER in text
    assert OPAQUE in text


@pytest.mark.parametrize("tag", sorted(_SKIPPED_ELEMENTS))
def test_a_closed_skip_element_still_drops_its_content(tag: str):
    """id: ADR-0012"""
    html = f"<html><body><{tag}>{OPAQUE}</{tag}><p>{BODY_MARKER}</p></body></html>"
    text = html_to_text(html)
    assert text == BODY_MARKER


@pytest.mark.parametrize("tag", sorted(_SKIPPED_ELEMENTS))
def test_a_stray_end_tag_for_a_skip_element_changes_nothing(tag: str):
    """id: ADR-0012"""
    html = f"<html><body><p>Vorher</p></{tag}><p>{BODY_MARKER}</p></body></html>"
    text = html_to_text(html)
    assert "Vorher" in text
    assert BODY_MARKER in text


def test_style_nested_in_head_closes_only_the_style():
    """id: ADR-0012"""
    html = (
        "<html><head><style>p{color:red}</style><title>Ignoriert</title></head>"
        f"<body><p>{BODY_MARKER}</p></body></html>"
    )
    text = html_to_text(html)
    assert text == BODY_MARKER


def test_unclosed_style_inside_an_unclosed_head_still_yields_the_body():
    """id: ADR-0012"""
    html = (
        '<html><head><meta charset="utf-8"><style>p{color:red}'
        f"<body><p>{BODY_MARKER}</p></body></html>"
    )
    text = html_to_text(html)
    assert BODY_MARKER in text
    assert "color:red" not in text


def test_a_document_that_is_only_an_unclosed_skip_element_stays_empty():
    """id: ADR-0012"""
    assert html_to_text("<html><head><style>p{color:red}") == ""


# --------------------------------------------------------------------------
# How a skip region *ends* decided whether its text was recovered or thrown
# away: only the end-of-document path recovered, so a <head> closed implicitly
# by the next start tag or by </body> silently destroyed everything it had
# swallowed. Since every real HTML mail ends </body></html>, that is the shape
# that matters, and it was the one shape none of the earlier cases covered.
# --------------------------------------------------------------------------

SENTENCE = "Guten Tag, bitte zahlen Sie 1.250,00 EUR bis zum 15.03.2021."


def test_a_closed_head_puts_the_body_sentence_in_the_output():
    """Control: the shape that always worked.

    id: ADR-0012
    """
    html = f"<html><head><title>Ignoriert</title></head><body><p>{SENTENCE}</p></body></html>"
    text = html_to_text(html)
    assert SENTENCE in text
    assert "Ignoriert" not in text


@pytest.mark.parametrize(
    "label, html, expected",
    [
        (
            "unbounded to EOF",
            f"<html><head>{SENTENCE}",
            [SENTENCE],
        ),
        (
            "closed by a start tag its content model rejects",
            f"<html><head>{SENTENCE}<p>Mit freundlichen Gruessen",
            [SENTENCE, "Mit freundlichen Gruessen"],
        ),
        (
            "closed by a block start tag",
            f"<html><head>{SENTENCE}<div>Anlage",
            [SENTENCE, "Anlage"],
        ),
        (
            "closed by </body>",
            f"<html><head>{SENTENCE}</body></html>",
            [SENTENCE],
        ),
        (
            "closed by </html>",
            f"<html><head>{SENTENCE}</html>",
            [SENTENCE],
        ),
    ],
)
def test_an_unclosed_head_keeps_its_text_however_it_ends(
    label: str, html: str, expected: list[str]
):
    """id: ADR-0012"""
    text = html_to_text(html)
    for fragment in expected:
        assert fragment in text, f"{label}: lost {fragment!r} (got {text!r})"


def test_tags_after_an_implicitly_closed_head_are_still_processed():
    """The common mail shape: <meta> keeps the head open, <body> ends it, and
    the markup that follows must be parsed as markup rather than recovered.

    id: ADR-0012
    """
    html = f'<html><head><meta charset="utf-8"><body><p>{SENTENCE}</p>'
    text = html_to_text(html)
    assert text == SENTENCE


def test_recovered_head_text_precedes_the_markup_that_closed_it():
    """id: ADR-0012"""
    html = f"<html><head>{SENTENCE}<p>Mit freundlichen Gruessen</p></body></html>"
    text = html_to_text(html)
    assert text.index(SENTENCE) < text.index("Mit freundlichen Gruessen")


def test_escaped_markup_in_an_unclosed_head_is_not_re_parsed_as_markup():
    """convert_charrefs has already turned &lt;p&gt; into the characters <p>,
    so feeding recovered <head> text back through the parser would read it as
    a tag and eat it. Head text is character data and stays character data.

    id: ADR-0012
    """
    text = html_to_text("<html><head>see &lt;p&gt; here</body></html>")
    assert text == "see <p> here"


def test_escaped_markup_in_a_head_unbounded_to_eof_is_not_re_parsed_either():
    """id: ADR-0012"""
    text = html_to_text("<html><head>see &lt;p&gt; here")
    assert text == "see <p> here"


def test_an_unclosed_head_holding_only_metadata_recovers_nothing():
    """id: ADR-0012"""
    html = (
        '<html><head><meta charset="utf-8"><link rel="stylesheet" href="mail.css">'
        f"<title>Ignoriert</title><body><p>{BODY_MARKER}</p></body></html>"
    )
    text = html_to_text(html)
    assert text == BODY_MARKER


def test_nested_pre_does_not_inject_a_paragraph_break():
    """Bug 12, second half: <pre> emitted a paragraph break on every start and
    end tag, including nested ones. Inside a sentinel-protected region those
    breaks were preserved *verbatim*, so a nested <pre> put two blank lines
    into the middle of a block that had none in the source.

    id: ADR-0012
    """
    text = html_to_text("<pre>outer <pre>inner</pre> after</pre>")
    assert text == "outer inner after"
    assert "\n" not in text


def test_nested_pre_still_preserves_indentation_throughout():
    """id: ADR-0012"""
    html = "<pre>  outer\n<pre>    inner</pre>\n  tail</pre>"
    text = html_to_text(html)
    assert "  outer" in text
    assert "    inner" in text
    assert "  tail" in text
