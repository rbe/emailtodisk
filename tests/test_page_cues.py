"""Page cues: who an imported web page says wrote it, and when.

Feature 40, the "web page" row: the page's own metadata, else its publisher,
else the site it was fetched from; addressed to the public. Literal HTML with
invented names and ``example.test`` hosts; nothing is fetched.
"""

from __future__ import annotations

import json
import random

import pytest

from email_to_disk.archive.envelope import Envelope, Moment, Party
from email_to_disk.archive.page_cues import MAX_HTML_CHARS, page_envelope

URL = "https://news.example.test/2018/06/stellplatz"
SITE = Party(name="news.example.test", evidence="page", cue=URL)


def page(head: str = "", body: str = "<p>Text.</p>") -> str:
    return (
        "<!doctype html><html><head><title>Stellplatz</title>"
        f"{head}</head><body>{body}</body></html>"
    )


def json_ld(data: object) -> str:
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def meta(key: str, value: str, attribute: str = "name") -> str:
    return f'<meta {attribute}="{key}" content="{value}">'


def stated(name: str) -> Party:
    return Party(name=name, evidence="page", cue=name)


def authors(html: str, url: str = URL) -> tuple[Party, ...]:
    return page_envelope(html, url=url).authors


def said_at(html: str) -> Moment | None:
    return page_envelope(html, url=URL).said_at


# ---------------------------------------------------------------------------
# Who
# ---------------------------------------------------------------------------


def test_a_page_is_addressed_to_the_public_and_names_its_author():
    """id: ADR-0012"""
    envelope = page_envelope(page(meta("author", "Anna Schmidt")), url=URL)

    assert envelope == Envelope(
        authors=(stated("Anna Schmidt"),), addressees=(), public=True
    )


@pytest.mark.parametrize(
    "data",
    [
        {"@type": "NewsArticle", "author": {"@type": "Person", "name": "Anna Schmidt"}},
        [
            {"@type": "WebSite", "name": "Beispiel News"},
            {"@type": "Article", "author": {"name": "Anna Schmidt"}},
        ],
        {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "WebPage", "name": "Stellplatz"},
                {
                    "@type": "Article",
                    "author": {"@id": "https://news.example.test/#anna"},
                },
                {
                    "@type": "Person",
                    "@id": "https://news.example.test/#anna",
                    "name": "Anna Schmidt",
                },
            ],
        },
        {"@type": "BlogPosting", "author": "Anna Schmidt"},
        {"@type": "Article", "author": [{"@type": "Person", "name": "Anna Schmidt"}]},
        {"@type": "Article", "author": {"name": {"@value": "Anna Schmidt"}}},
    ],
    ids=["object", "array", "graph-with-reference", "string", "list", "value-object"],
)
def test_json_ld_states_the_author_in_each_of_its_shapes(data):
    """id: ADR-0012"""
    assert authors(page(json_ld(data))) == (stated("Anna Schmidt"),)


def test_several_authors_are_all_kept():
    """id: ADR-0012"""
    data = {
        "@type": "Article",
        "author": [{"name": "Anna Schmidt"}, {"name": "Bob Beispiel"}],
    }

    assert authors(page(json_ld(data))) == (
        stated("Anna Schmidt"),
        stated("Bob Beispiel"),
    )


def test_the_author_of_a_nested_node_did_not_write_the_page():
    """id: ADR-0012"""
    review = {"@type": "Review", "author": {"name": "Carla Muster"}}
    data = {"@type": "Product", "name": "Stellplatz", "review": [review]}

    assert authors(page(json_ld(data))) == (SITE,)


def test_meta_author_comes_before_json_ld_and_article_author():
    """id: ADR-0012"""
    head = (
        json_ld({"@type": "Article", "author": {"name": "Bob Beispiel"}})
        + meta("article:author", "Carla Muster", "property")
        + meta("author", "Anna Schmidt")
    )

    assert authors(page(head)) == (stated("Anna Schmidt"),)


def test_json_ld_comes_before_article_author():
    """id: ADR-0012"""
    head = meta("article:author", "Carla Muster", "property") + json_ld(
        {"author": "Bob Beispiel"}
    )

    assert authors(page(head)) == (stated("Bob Beispiel"),)


def test_article_author_counts_when_it_is_a_name():
    """id: ADR-0012"""
    head = meta("article:author", "Carla Muster", "property")

    assert authors(page(head)) == (stated("Carla Muster"),)


def test_article_author_that_is_a_profile_url_is_not_a_name():
    """id: ADR-0012"""
    head = meta(
        "article:author", "https://social.example.test/carla", "property"
    ) + meta("og:site_name", "Beispiel News", "property")

    assert authors(page(head)) == (stated("Beispiel News"),)


PUBLISHER = {"@type": "Organization", "name": "Beispiel News"}


@pytest.mark.parametrize(
    ("head", "publisher"),
    [
        (meta("publisher", "Beispiel Verlag GmbH"), "Beispiel Verlag GmbH"),
        (json_ld({"@type": "Article", "publisher": PUBLISHER}), "Beispiel News"),
        (meta("og:site_name", "Beispiel News", "property"), "Beispiel News"),
        (
            json_ld(
                {
                    "@graph": [
                        {"@type": "Article", "publisher": {"@id": "#org"}},
                        {"@id": "#org", "name": "Beispiel News"},
                    ]
                }
            ),
            "Beispiel News",
        ),
    ],
    ids=["meta", "json-ld", "og-site-name", "json-ld-reference"],
)
def test_without_an_author_the_publisher_stands(head, publisher):
    """id: ADR-0012"""
    assert authors(page(head)) == (stated(publisher),)


def test_the_publisher_order_is_meta_then_json_ld_then_site_name():
    """id: ADR-0012"""
    head = (
        meta("og:site_name", "Seitenname", "property")
        + json_ld({"publisher": {"name": "Beispiel News"}})
        + meta("publisher", "Beispiel Verlag GmbH")
    )

    assert authors(page(head)) == (stated("Beispiel Verlag GmbH"),)
    assert authors(page(head.split("<meta name")[0])) == (stated("Beispiel News"),)


def test_without_author_or_publisher_the_site_stands():
    """id: ADR-0012"""
    assert authors(page()) == (SITE,)


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://News.Example.TEST/Seite", "news.example.test"),
        ("https://user@news.example.test:8443/seite?x=1#y", "news.example.test"),
    ],
)
def test_the_site_is_the_host_alone(url, host):
    """id: ADR-0012"""
    assert authors(page(), url=url) == (Party(name=host, evidence="page", cue=url),)


@pytest.mark.parametrize("url", ["", "keine Adresse", "https://[::1/kaputt"])
def test_without_a_host_there_is_no_author(url):
    """id: ADR-0012"""
    assert authors(page(), url=url) == ()


def test_entities_and_whitespace_in_a_value_are_read_as_text():
    """id: ADR-0012"""
    assert authors(
        page('<meta name="author" content="  Anna\n  M&uuml;ller &amp; Bob ">')
    ) == (stated("Anna Müller & Bob"),)


# ---------------------------------------------------------------------------
# When
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "stamp", "precision"),
    [
        ("2018-06-07T10:00:00+02:00", "2018-06-07T10:00:00+02:00", "second"),
        ("2018-06-07T08:00:00Z", "2018-06-07T08:00:00+00:00", "second"),
        ("2018-06-07T08:00:00.000Z", "2018-06-07T08:00:00+00:00", "second"),
        ("2018-06-07T10:00:00+0200", "2018-06-07T10:00:00+02:00", "second"),
        ("2018-06-07T10:00:00+05:45", "2018-06-07T10:00:00+05:45", "second"),
        ("2018-06-07T10:00", "2018-06-07T10:00", "minute"),
        ("2018-06-07 10:00:00", "2018-06-07T10:00:00", "second"),
        ("2018-06-07", "2018-06-07", "day"),
        ("Thu, 07 Jun 2018 08:00:00 GMT", "2018-06-07T08:00:00+00:00", "second"),
        ("June 7, 2018", "2018-06-07", "day"),
        ("7. Juni 2018", "2018-06-07", "day"),
    ],
)
def test_the_published_time_keeps_its_offset_and_its_precision(value, stamp, precision):
    """id: ADR-0012"""
    head = meta("article:published_time", value, "property")

    expected = Moment(stamp=stamp, precision=precision, evidence="page", text=value)

    assert said_at(page(head)) == expected


@pytest.mark.parametrize(
    "head_or_body",
    [
        json_ld({"@type": "Article", "datePublished": "2018-06-07"}),
        meta("date", "2018-06-07"),
        meta("dcterms.date", "2018-06-07"),
        meta("DC.date", "2018-06-07"),
        '<time datetime="2018-06-07">7. Juni</time>',
    ],
    ids=["json-ld", "meta-date", "dcterms", "dc", "time"],
)
def test_each_place_a_page_states_its_date(head_or_body):
    """id: ADR-0012"""
    assert said_at(page(head_or_body)) == Moment(
        stamp="2018-06-07", precision="day", evidence="page", text="2018-06-07"
    )


def test_the_date_order_is_published_time_json_ld_meta_dublin_core_time():
    """id: ADR-0012"""
    sources = [
        meta("article:published_time", "2018-06-01", "property"),
        json_ld({"datePublished": "2018-06-02"}),
        meta("date", "2018-06-03"),
        meta("dcterms.date", "2018-06-04"),
        '<time datetime="2018-06-05">x</time>',
    ]
    for index in range(len(sources)):
        assert (
            said_at(page("".join(reversed(sources[index:])))).stamp
            == f"2018-06-0{index + 1}"
        )


def test_the_first_time_element_is_the_one_read():
    """id: ADR-0012"""
    body = (
        '<time datetime="2018-06-07T10:00Z">7. Juni</time><p>Kommentar</p>'
        '<time datetime="2019-01-01">1. Januar</time>'
    )

    assert said_at(page(body=body)).stamp == "2018-06-07T10:00+00:00"


def test_a_stated_date_that_does_not_read_gives_way_to_one_that_does():
    """id: ADR-0012"""
    unreadable = meta("article:published_time", "gestern", "property")
    head = unreadable + json_ld({"datePublished": "2018-06-07T08:00:00Z"})

    assert said_at(page(head)).stamp == "2018-06-07T08:00:00+00:00"


@pytest.mark.parametrize(
    "value",
    [
        "gestern",
        "2018",
        "2018-06",
        "2018-13-40",
        "2018-06-07T25:00",
        "2018-06-07T10:00+99:00",
    ],
)
def test_a_date_that_does_not_read_keeps_its_text_with_no_stamp(value):
    """id: ADR-0012"""
    unread = Moment(stamp="", precision="", evidence="page", text=value)

    assert said_at(page(meta("date", value))) == unread


def test_a_page_that_states_no_date_has_none():
    """id: ADR-0012"""
    assert said_at(page()) is None


# ---------------------------------------------------------------------------
# Malformed and hostile pages
# ---------------------------------------------------------------------------


def test_broken_json_ld_is_passed_over():
    """id: ADR-0012"""
    broken = '<script type="application/ld+json">{"author": {"name": "Anna"</script>'
    head = broken + meta("publisher", "Beispiel News")

    assert authors(page(head)) == (stated("Beispiel News"),)


def test_json_ld_wrapped_in_a_comment_or_cdata_is_read():
    """id: ADR-0012"""
    for wrapped in ("<!-- {} -->", "//<![CDATA[ {} //]]>"):
        script = wrapped.format(json.dumps({"author": "Anna Schmidt"}))
        html = page(f'<script type="application/ld+json">{script}</script>')
        assert authors(html) == (stated("Anna Schmidt"),)


def test_an_unclosed_document_is_read_as_far_as_it_goes():
    """id: ADR-0012"""
    html = (
        '<html><head><meta name="author" content="Anna Schmidt">'
        '<script type="application/ld+json">{"datePublished": "2018-06-07"}'
    )

    envelope = page_envelope(html, url=URL)

    assert envelope.authors == (stated("Anna Schmidt"),)
    assert envelope.said_at.stamp == "2018-06-07"


def test_json_ld_nested_past_any_sensible_depth_does_not_raise():
    """id: ADR-0012"""
    deep = (
        '<script type="application/ld+json">'
        + "[" * 50_000
        + "]" * 50_000
        + "</script>"
    )

    assert authors(page(deep)) == (SITE,)


def test_a_huge_page_is_read_only_as_far_as_the_cap():
    """id: ADR-0012"""
    late = meta("author", "Anna Schmidt")
    html = page(body="<p>" + "x" * MAX_HTML_CHARS + "</p>" + late)

    assert authors(html) == (SITE,)


_PAGES = (
    page(
        meta("author", "Anna Schmidt")
        + meta("article:published_time", "2018-06-07T10:00:00+02:00", "property")
    ),
    page(
        json_ld(
            {
                "@graph": [
                    {
                        "@type": "Article",
                        "author": {"@id": "#a"},
                        "datePublished": "2018-06-07",
                    },
                    {"@id": "#a", "name": "A"},
                ]
            }
        )
    ),
    page(
        meta("og:site_name", "Beispiel News", "property"),
        '<time datetime="2018-06-07">x</time>',
    ),
)
_DEBRIS = "<>/=\"' !-[]{}:,;&#xa0123456789abcdefABCDEF\n\t\x00€ü@\\"


def _damaged_pages() -> tuple[str, ...]:
    rng = random.Random(4040)
    pages: list[str] = []
    for _ in range(240):
        chars = list(rng.choice(_PAGES))
        for _ in range(rng.choice((1, 4, 16, 64))):
            position = rng.randrange(len(chars) + 1)
            roll = rng.random()
            if roll < 0.4 or not chars:
                chars.insert(position, rng.choice(_DEBRIS))
            elif roll < 0.7:
                del chars[min(position, len(chars) - 1)]
            else:
                chars[min(position, len(chars) - 1)] = rng.choice(_DEBRIS)
        if rng.random() < 0.2:
            chars = chars[: rng.randrange(len(chars) + 1)]
        pages.append("".join(chars))
    for _ in range(60):
        pages.append("".join(rng.choice(_DEBRIS) for _ in range(rng.randrange(600))))
    pages.extend(["", "<", "<![", "<!--", "<script>", "<meta content>"])
    pages.append('<script type="application/ld+json">')
    return tuple(pages)


DAMAGED = _damaged_pages()


def test_damaged_pages_never_raise_and_always_name_someone():
    """id: ADR-0012"""
    for html in DAMAGED:
        envelope = page_envelope(html, url=URL)
        assert envelope.public is True
        assert envelope.addressees == ()
        assert envelope.authors  # the site, when nothing else


def test_what_is_not_html_reads_as_the_site():
    """id: ADR-0012"""
    for value in (None, b"<meta name='author' content='A'>", 42):
        assert page_envelope(value, url=URL).authors == (SITE,)  # type: ignore[arg-type]
