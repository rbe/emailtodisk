"""Feature 40's core: whose text a record's quote lies in, and whom it names.

The rule every test here pins is the feature's own: a quote from someone else's
text is attributed to its own author or to nobody, never to the person quoting
it. The spans are hand-built - the span builders are separate modules - so
each test states the cut it attributes against.

The people tests at the end build a real index, because the rule that resolves
a record's speaker has to be the rule that resolves a mention, read from the
same tables.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.attribution import (
    LOCATION_AMBIGUOUS,
    LOCATION_CITATION,
    LOCATION_NO_SOURCE,
    LOCATION_QUOTE,
    LOCATION_UNLOCATED,
    AliasMatcher,
    SpanIndex,
    attribute,
    mail_envelope,
    members_for,
    named_in,
    own_texts,
    same_normalised_statement,
    same_party,
    same_statement,
)
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.analysis.verify import (
    match_quote,
    normalise_for_matching,
    occurs_normalised,
)
from email_to_disk.archive.envelope import (
    UNKNOWN_ENVELOPE,
    Envelope,
    Evidence,
    Moment,
    Party,
    Span,
    SpanKind,
    partition_problem,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.people import (
    MANUAL_PEOPLE_FILENAME,
    PersonResolver,
    alias_entries,
    resolve_record_roles,
    shared_name_keys,
)
from email_to_disk.index.schema import INDEX_VERSION, create_schema, index_path

BODY = "message_body.txt"
HEADERS = Evidence.HEADERS.value
QUOTED_HEADER = Evidence.QUOTED_HEADER.value
CONVERSATION = Evidence.CONVERSATION.value


def cut(*pieces: dict) -> tuple[str, list[Span]]:
    """A source and its spans, from pieces in text order. Each piece is Span keywords."""
    source, spans, position = "", [], 0
    for piece in pieces:
        text = piece["text"]
        spans.append(
            Span(
                file=BODY,
                start=position,
                end=position + len(text),
                kind=piece["kind"],
                envelope=piece.get("envelope", UNKNOWN_ENVELOPE),
                text=text,
                plain=piece.get("plain", ""),
                depth=piece.get("depth", 0),
                reference_only=piece.get("reference_only", False),
            )
        )
        source += text
        position += len(text)
    assert partition_problem(source, spans) == ""
    return source, spans


# ---------------------------------------------------------------------------
# A mail: the sender's own text, and the history it quotes
# ---------------------------------------------------------------------------

RALF = Party(
    name="Ralf Bensmann",
    address="ralf@example.test",
    evidence=HEADERS,
    cue="From: Ralf",
)
ANNA = Party(
    name="Anna Schmidt", address="anna@example.test", evidence=HEADERS, cue="To: Anna"
)
ANNA_QUOTED = Party(
    name="Anna Schmidt",
    address="anna@example.test",
    evidence=QUOTED_HEADER,
    cue="Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:",
)
REPLY_SENT = Moment(
    stamp="2018-06-08T09:00:00+02:00", precision="second", evidence=HEADERS
)
QUOTED_SENT = Moment(
    stamp="2018-06-07T10:00", precision="minute", evidence=QUOTED_HEADER
)

QUOTED_TEXT = (
    "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
    "> Die Miete ist seit März offen.\n"
    "> Bitte zahlen Sie bis Freitag.\n"
)


def quoted_block(author: Party = ANNA_QUOTED, *, with_plain: bool = True) -> dict:
    return {
        "text": QUOTED_TEXT,
        "kind": SpanKind.QUOTED.value,
        "envelope": Envelope(authors=(author,), said_at=QUOTED_SENT),
        "plain": QUOTED_TEXT.replace("> ", "") if with_plain else "",
        "depth": 1,
    }


def own_text(text: str, author: Party = RALF) -> dict:
    return {
        "text": text,
        "kind": SpanKind.OWN.value,
        "envelope": Envelope(authors=(author,), addressees=(ANNA,), said_at=REPLY_SENT),
    }


def reply(
    own: str = "Hallo Anna,\nich habe die Rechnung bezahlt.\n\n", **quoted
) -> SpanIndex:
    _, spans = cut(own_text(own), quoted_block(**quoted))
    return SpanIndex(spans)


def test_a_quote_from_the_quoted_history_is_its_author_s_never_the_replier_s():
    """id: ADR-0007"""
    found = attribute("Die Miete ist seit März offen", reply())

    assert found.location == LOCATION_QUOTE
    assert found.span.kind == SpanKind.QUOTED.value
    assert found.span.depth == 1
    assert found.envelope.authors == (ANNA_QUOTED,)
    assert found.envelope.said_at == QUOTED_SENT
    assert RALF not in found.envelope.authors


def test_the_replier_s_own_sentence_is_the_replier_s():
    """id: ADR-0007"""
    found = attribute("ich habe die Rechnung bezahlt", reply())

    assert found.location == LOCATION_QUOTE
    assert found.span.kind == SpanKind.OWN.value
    assert found.envelope.authors == (RALF,)
    assert found.envelope.addressees == (ANNA,)
    assert found.envelope.said_at == REPLY_SENT


def test_a_quote_across_two_quoted_lines_is_found_through_the_plain_form():
    """id: ADR-0007"""
    quote = "seit März offen. Bitte zahlen Sie"

    found = attribute(quote, reply())
    # Without `plain` the "> " between the two lines is in the way, and the
    # quote is not there verbatim; the file has two authors, so it is nobody's.
    without_plain = attribute(quote, reply(with_plain=False))

    assert found.location == LOCATION_QUOTE
    assert found.envelope.authors == (ANNA_QUOTED,)
    assert without_plain.location == LOCATION_UNLOCATED
    assert without_plain.envelope == UNKNOWN_ENVELOPE


def test_the_same_words_in_own_text_and_in_another_author_s_history_are_ambiguous():
    """id: ADR-0007"""
    spans = reply("Sie schreiben: Die Miete ist seit März offen. Das stimmt nicht.\n\n")

    found = attribute("Die Miete ist seit März offen", spans)

    assert found.location == LOCATION_AMBIGUOUS
    assert found.envelope == UNKNOWN_ENVELOPE
    assert found.span is None


def test_one_author_in_own_text_and_quoted_history_is_read_from_the_own_text():
    """Anna answering her own mail: the record is hers, and not a copy.

    id: ADR-0007
    """
    anna_writes = Party(
        name="anna  SCHMIDT", address="Anna@Example.Test", evidence=HEADERS
    )
    _, spans = cut(
        own_text("Wie gesagt: Die Miete ist seit März offen.\n\n", author=anna_writes),
        quoted_block(),
    )

    found = attribute("Die Miete ist seit März offen", SpanIndex(spans))

    assert found.location == LOCATION_QUOTE
    assert found.span.kind == SpanKind.OWN.value
    # Compared as people: the same name and address, however cased or spaced.
    assert found.envelope.authors == (anna_writes,)
    # She said it twice, at two times, to two audiences: the merged envelope
    # keeps neither rather than choosing.
    assert found.envelope.said_at is None
    assert found.envelope.addressees == ()


def test_below_the_quoted_history_the_own_text_is_still_where_it_is_read_from():
    """A bottom-posted reply: the quoted history comes first in the file.

    id: ADR-0007
    """
    anna_writes = Party(
        name="Anna Schmidt", address="anna@example.test", evidence=HEADERS
    )
    _, spans = cut(
        quoted_block(),
        own_text("\nWie gesagt: Die Miete ist seit März offen.\n", author=anna_writes),
    )

    found = attribute("Die Miete ist seit März offen", SpanIndex(spans))

    assert found.location == LOCATION_QUOTE
    assert found.span is spans[1]
    assert found.envelope.authors == (anna_writes,)


def test_every_field_two_copies_disagree_on_becomes_unknown():
    """A notice forwarded twice: one author, one forwarder, two times of passing it on.

    id: ADR-0007
    """
    author = Party(name="Hausverwaltung Nord", evidence=Evidence.FORWARDED.value)

    def forward(text: str, minute: str, cue: str, signer: Party | None) -> dict:
        return {
            "text": text,
            "kind": SpanKind.FORWARDED.value,
            "envelope": Envelope(
                authors=(author,),
                passed_on_by=Party(
                    name="Ralf Bensmann", address="RALF@example.test", cue=cue
                ),
                passed_on_at=Moment(stamp=f"2018-06-08T{minute}", precision="minute"),
                signed_by=signer,
                public=False,
            ),
        }

    _, spans = cut(
        forward("Die Miete ist fällig.\n", "09:00", "first", Party(name="i.A. Weber")),
        forward("Die Miete ist fällig, sagten wir.\n", "09:30", "second", None),
    )

    found = attribute("Die Miete ist fällig", SpanIndex(spans))

    assert found.location == LOCATION_QUOTE
    assert found.envelope.authors == (author,)
    # The same forwarder as a person, though each copy cites its own line.
    assert found.envelope.passed_on_by == spans[0].envelope.passed_on_by
    assert found.envelope.passed_on_at is None
    assert found.envelope.signed_by is None
    assert found.envelope.public is False


def test_a_name_stated_once_with_and_once_without_an_address_is_one_author():
    """The From header and an attribution line naming the same "Anna Schmidt" in one mail.

    id: ADR-0007
    """
    name_only = Party(name="anna  SCHMIDT", evidence=QUOTED_HEADER)
    anna_writes = Party(
        name="Anna Schmidt", address="anna@example.test", evidence=HEADERS
    )
    _, spans = cut(
        own_text("Wie gesagt: Die Miete ist seit März offen.\n\n", author=anna_writes),
        quoted_block(author=name_only),
    )

    found = attribute("Die Miete ist seit März offen", SpanIndex(spans))

    assert found.location == LOCATION_QUOTE
    assert found.span.kind == SpanKind.OWN.value
    assert found.envelope.authors == (anna_writes,)


def test_one_name_on_two_addresses_is_two_people():
    """id: ADR-0007"""
    other_anna = Party(
        name="Anna Schmidt", address="a.schmidt@other.test", evidence=QUOTED_HEADER
    )
    anna_writes = Party(
        name="Anna Schmidt", address="anna@example.test", evidence=HEADERS
    )
    _, spans = cut(
        own_text("Wie gesagt: Die Miete ist seit März offen.\n\n", author=anna_writes),
        quoted_block(author=other_anna),
    )

    assert attribute("Die Miete ist seit März offen", SpanIndex(spans)).location == (
        LOCATION_AMBIGUOUS
    )


def test_one_address_under_two_names_is_one_person():
    """id: ADR-0007"""
    renamed = Party(
        name="A. Schmidt", address="ANNA@example.test", evidence=QUOTED_HEADER
    )
    anna_writes = Party(
        name="Anna Schmidt", address="anna@example.test", evidence=HEADERS
    )
    _, spans = cut(
        own_text("Wie gesagt: Die Miete ist seit März offen.\n\n", author=anna_writes),
        quoted_block(author=renamed),
    )

    assert (
        attribute("Die Miete ist seit März offen", SpanIndex(spans)).location
        == LOCATION_QUOTE
    )


def test_a_bare_name_does_not_join_two_addresses_into_one_person():
    """'Anna' matches each of two Annas, and they still do not match each other.

    id: ADR-0007
    """
    _, spans = cut(
        own_text(
            "Die Miete ist offen.\n", author=Party(name="Anna", address="a@one.test")
        ),
        own_text("Die Miete ist offen.\n", author=Party(name="Anna")),
        own_text(
            "Die Miete ist offen.\n", author=Party(name="Anna", address="a@two.test")
        ),
    )

    assert (
        attribute("Die Miete ist offen", SpanIndex(spans)).location
        == LOCATION_AMBIGUOUS
    )
    assert (
        attribute("Die Miete ist offen", SpanIndex(spans[:2])).location
        == LOCATION_QUOTE
    )
    assert same_party(Party(name="Anna"), Party(name="anna", address="a@one.test"))
    assert not same_party(
        Party(name="Anna", address="a@one.test"),
        Party(name="Anna", address="a@two.test"),
    )
    assert not same_party(Party(name=""), Party(name=""))


def test_words_inside_a_longer_word_are_not_an_occurrence():
    """id: ADR-0007"""
    found = attribute("zahlen", reply("Ich habe bezahlen wollen.\n\n"))

    # "zahlen" sits in the quoted block on its own, and inside "bezahlen" in
    # the own text; only the first is an occurrence, so it is not ambiguous.
    assert found.location == LOCATION_QUOTE
    assert found.envelope.authors == (ANNA_QUOTED,)
    assert reply().locate("ahlen") == []


def test_odd_quotes_and_odd_spans_never_raise():
    """id: ADR-0007"""
    _, spans = cut(
        {"text": "", "kind": SpanKind.OWN.value, "envelope": Envelope(authors=(RALF,))},
        own_text("Betrag (1.250,00 €)? Ja.\n"),
        {"text": "\n", "kind": SpanKind.OTHER.value},
    )
    index = SpanIndex(spans)

    assert attribute("(1.250,00 €)?", index).location == LOCATION_QUOTE
    for quote in ("?", "\\", "[", ".*", "€", "\x00", "x" * 10_000):
        assert attribute(quote, index).location in (LOCATION_CITATION, LOCATION_QUOTE)


# ---------------------------------------------------------------------------
# A chat burst: one span per message, headers are nobody's
# ---------------------------------------------------------------------------


def chat_message(
    minute: str, who: str, text: str, *, to: str = "Ralf", **extra
) -> dict:
    prefix = f"[2024-03-01 {minute}] {who}:"
    authors = (
        (Party(name=who, evidence=HEADERS, cue=prefix),) if who != "(system)" else ()
    )
    return {
        "text": f"{prefix} {text}\n",
        "kind": SpanKind.CHAT.value,
        "envelope": Envelope(
            authors=authors,
            # The same addressee on every line, with that line's own cue: equal
            # as a person, never as an object.
            addressees=(Party(name=to, evidence=CONVERSATION, cue=prefix),)
            if to
            else (),
            said_at=Moment(
                stamp=f"2024-03-01T{minute}", precision="minute", evidence=HEADERS
            ),
        ),
        **extra,
    }


HEADER = {
    "text": "# Familie Schmidt\n# Segment 3: 2024-03-01 10:00 to 2024-03-01 10:30\n\n",
    "kind": SpanKind.OTHER.value,
}


def test_one_speaker_saying_it_twice_is_one_speaker():
    """id: ADR-0007"""
    _, spans = cut(
        HEADER,
        chat_message("10:00", "Anna", "Ich zahle nichts mehr"),
        chat_message("10:05", "Ralf", "Warum nicht?", to="Anna"),
        chat_message("10:07", "Anna", "Ich zahle nichts mehr, sagte ich doch"),
    )

    found = attribute("Ich zahle nichts mehr", SpanIndex(spans))

    assert found.location == LOCATION_QUOTE
    assert found.span is spans[1]
    assert [p.name for p in found.envelope.authors] == ["Anna"]
    # Both lines are addressed to Ralf: kept, though each party carries its
    # own line as the cue.
    assert [p.name for p in found.envelope.addressees] == ["Ralf"]
    # 10:00 and 10:07 are two times; the merged envelope states neither.
    assert found.envelope.said_at is None


def test_a_system_note_holding_the_same_words_makes_the_quote_ambiguous():
    """id: ADR-0007"""
    _, spans = cut(
        HEADER,
        chat_message("10:00", "(system)", "Anna hat die Gruppe erstellt", to=""),
        chat_message("10:02", "Bob", "Anna hat die Gruppe erstellt? Wann?"),
    )
    index = SpanIndex(spans)

    both = attribute("Anna hat die Gruppe erstellt", index)
    note_only = attribute("Wann?", index)

    assert both.location == LOCATION_AMBIGUOUS
    assert both.envelope == UNKNOWN_ENVELOPE
    # Where only Bob wrote it, it is Bob's; the system note is not a rival.
    assert note_only.location == LOCATION_QUOTE
    assert [p.name for p in note_only.envelope.authors] == ["Bob"]


def test_a_system_note_alone_is_located_and_names_no_author():
    """id: ADR-0007"""
    _, spans = cut(
        HEADER,
        chat_message("10:00", "(system)", "Anna hat die Gruppe erstellt", to=""),
        chat_message("10:02", "Bob", "Hallo"),
    )

    found = attribute("Anna hat die Gruppe erstellt", SpanIndex(spans))

    assert found.location == LOCATION_QUOTE
    assert found.envelope.authors == ()


def test_header_lines_are_never_a_location_and_never_an_author():
    """id: ADR-0007"""
    _, spans = cut(
        HEADER,
        chat_message("10:00", "Anna", "Familie Schmidt zahlt nicht"),
        chat_message("10:03", "Anna", "Ganz sicher nicht"),
    )
    index = SpanIndex(spans)

    in_both = attribute("Familie Schmidt", index)
    paraphrase = attribute("Anna will nicht zahlen", index)
    header_only = attribute("Segment 3", index)

    # The header holds the words too, and does not make them ambiguous.
    assert in_both.location == LOCATION_QUOTE
    assert [p.name for p in in_both.envelope.authors] == ["Anna"]
    # Nor does it stop the burst counting as one author's text.
    assert paraphrase.location == LOCATION_CITATION
    assert paraphrase.span is spans[1]
    # And text the pipeline wrote is nobody's, even in a one-speaker burst.
    assert header_only.location == LOCATION_UNLOCATED
    assert header_only.envelope == UNKNOWN_ENVELOPE
    assert index.locate("Segment 3") == []


def test_context_from_the_previous_burst_is_not_where_a_record_is_read_from():
    """id: ADR-0007"""
    _, spans = cut(
        HEADER,
        chat_message("09:00", "Anna", "Ich zahle nichts mehr", reference_only=True),
        chat_message("10:00", "Anna", "Ich zahle nichts mehr"),
    )
    only_context = SpanIndex(spans[:2])

    assert attribute("Ich zahle nichts mehr", SpanIndex(spans)).span is spans[2]
    assert attribute("Ich zahle nichts mehr", only_context).span is spans[1]


# ---------------------------------------------------------------------------
# Citation, unlocated, no source, empty quote
# ---------------------------------------------------------------------------


def test_a_paraphrase_in_one_author_s_text_is_a_citation():
    """id: ADR-0007"""
    _, spans = cut(own_text("Hallo Anna,\nich habe die Rechnung bezahlt.\n"))

    found = attribute("Ich habe gezahlt", SpanIndex(spans))

    assert found.location == LOCATION_CITATION
    assert found.span is spans[0]
    assert found.envelope == spans[0].envelope


def test_a_paraphrase_in_two_authors_text_is_unlocated():
    """id: ADR-0007"""
    found = attribute("Ich habe gezahlt", reply())

    assert found.location == LOCATION_UNLOCATED
    assert found.envelope == UNKNOWN_ENVELOPE
    assert found.span is None


def test_a_citation_over_one_author_s_two_spans_keeps_only_what_they_agree_on():
    """id: ADR-0007"""
    anna_writes = Party(
        name="Anna Schmidt", address="anna@example.test", evidence=HEADERS
    )
    _, spans = cut(own_text("Siehe unten.\n\n", author=anna_writes), quoted_block())

    found = attribute("Bitte bald zahlen", SpanIndex(spans))

    assert found.location == LOCATION_CITATION
    assert found.span.kind == SpanKind.OWN.value
    assert found.envelope.authors == (anna_writes,)
    assert found.envelope.said_at is None
    assert found.envelope.addressees == ()


def test_a_file_that_was_not_cut_is_no_source():
    """id: ADR-0007"""
    assert attribute("Die Miete", None).location == LOCATION_NO_SOURCE
    assert attribute("Die Miete", SpanIndex([])).location == LOCATION_NO_SOURCE
    assert attribute("Die Miete", None).envelope == UNKNOWN_ENVELOPE
    assert attribute("Die Miete", None).span is None


def test_an_empty_quote_is_not_located_and_the_citation_rule_decides():
    """id: ADR-0007"""
    _, one_author = cut(own_text("Hallo Anna.\n"))

    for empty in ("", "   \n ", None):
        assert attribute(empty, SpanIndex(one_author)).location == LOCATION_CITATION
        assert attribute(empty, reply()).location == LOCATION_UNLOCATED
    assert reply().locate("") == []


# ---------------------------------------------------------------------------
# The verifier's rule, shared
# ---------------------------------------------------------------------------


def test_occurs_normalised_is_the_rule_match_quote_verifies_by():
    """id: ADR-0007"""
    source = "Ich habe die Rechnung bezahlt. Sie ist unzumutbar."
    haystack = normalise_for_matching(source)

    for quote in (
        "die Rechnung bezahlt",
        "RECHNUNG",
        "zahlt",
        "zumutbar",
        "unzumutbar.",
        "",
    ):
        needle = normalise_for_matching(quote)
        assert occurs_normalised(needle, haystack) == (
            match_quote(quote, source, fuzzy_threshold=1.0) == ""
        ), quote


def test_the_same_statement_is_equal_or_one_inside_the_other():
    """id: ADR-0007"""
    assert same_statement("Die Miete ist offen.", "die  miete ist OFFEN.")
    assert same_statement("„Ich zahle nicht“", '"Ich zahle nicht"')
    assert same_statement("Die Miete ist seit März offen", "seit März offen")
    assert same_statement("seit März offen", "Die Miete ist seit März offen")


def test_a_statement_is_not_found_inside_a_longer_word():
    """id: ADR-0007"""
    assert not same_statement("zahlen", "Bitte bezahlen Sie")
    assert not same_statement("Bitte bezahlen Sie", "zahlen")
    assert not same_statement("Die Miete ist offen", "Die Rechnung ist offen")
    assert not same_statement("", "")
    assert not same_statement("Die Miete", None)


def test_the_normalised_twin_decides_as_same_statement_does():
    """id: ADR-0007"""
    pairs = [
        ("Die Miete ist seit März offen", "seit März offen"),
        ("zahlen", "Bitte bezahlen Sie"),
        ("„Ich zahle nicht“", '"Ich zahle nicht"'),
        ("", "irgendwas"),
    ]

    for a, b in pairs:
        assert same_normalised_statement(
            normalise_for_matching(a), normalise_for_matching(b)
        ) == same_statement(a, b), (a, b)


# ---------------------------------------------------------------------------
# One unit's parts: who the mail is from, whom a document names
# ---------------------------------------------------------------------------


def test_the_mail_s_own_envelope_is_read_from_its_headers(tmp_path):
    """id: ADR-0007"""
    (tmp_path / "email.eml").write_text(
        "From: =?utf-8?q?Schmidt=2C_Anna?= <anna@example.test>\n"
        "To: Ralf Bensmann <ralf@example.test>, bernd@example.test\n"
        "Cc: Ralf Bensmann <ralf@example.test>, Dora <dora@example.test>\n"
        f"Date: {format_datetime(datetime(2018, 6, 7, 10, 0, tzinfo=timezone(timedelta(hours=2))))}\n"
        "Subject: s\n\nbody\n",
        encoding="utf-8",
    )

    envelope = mail_envelope(tmp_path, {"date": "2018-06-07T10:00:00+02:00"})

    # "Nachname, Vorname" is one person (review RC9), and one person is listed once.
    assert [p.value for p in envelope.authors] == ["Schmidt, Anna <anna@example.test>"]
    assert [p.value for p in envelope.addressees] == [
        "Ralf Bensmann <ralf@example.test>",
        "bernd@example.test",
        "Dora <dora@example.test>",
    ]
    assert envelope.authors[0].cue == 'From: "Schmidt, Anna" <anna@example.test>'
    assert envelope.addressees[2].cue.startswith("Cc: ")
    assert {p.evidence for p in (*envelope.authors, *envelope.addressees)} == {
        "headers"
    }
    assert envelope.said_at == Moment(
        stamp="2018-06-07T10:00:00+02:00", precision="second", evidence="headers"
    )


def test_without_an_eml_the_analysis_s_header_participants_stand_in(tmp_path):
    """id: ADR-0007"""
    analysed = EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1",
        sent_at="2018-06-07T10:00:00+02:00",
        subject="s",
        language="German",
        participants=(
            Participant(
                "Anna Schmidt", "anna@example.test", "sender", provenance="headers"
            ),
            Participant(
                "ralf@example.test",
                "ralf@example.test",
                "recipient",
                provenance="headers",
            ),
            Participant(
                "Bernd Krause",
                "",
                "recipient",
                provenance="document",
                source=SourceRef("brief.pdf.md", "Bernd Krause"),
            ),
        ),
        gist="g",
        events=(),
        action_items=(),
        model="m",
        generated_at="2024",
    )

    envelope = mail_envelope(tmp_path, None, analysed)

    assert [p.value for p in envelope.authors] == ["Anna Schmidt <anna@example.test>"]
    # A name that only repeats the address is no name; a document participant is no header.
    assert [p.value for p in envelope.addressees] == ["ralf@example.test"]
    assert envelope.said_at.stamp == "2018-06-07T10:00:00+02:00"


def test_named_in_is_the_verified_document_participants_of_one_file():
    """id: ADR-0007"""

    def named(name, role, file="brief.md", **kwargs):
        return Participant(
            name,
            "",
            role,
            provenance="document",
            source=SourceRef(file, name),
            **kwargs,
        )

    analysed = EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1",
        sent_at="",
        subject="s",
        language="German",
        participants=(
            named("Anna Schmidt", "sender"),
            named("Bernd Krause", "mentioned"),
            named("Erfunden", "mentioned", verified=False),
            named("Dora", "mentioned", file="anderes.md"),
            Participant("Ralf", "ralf@example.test", "sender", provenance="headers"),
        ),
        gist="g",
        events=(),
        action_items=(),
        model="m",
        generated_at="2024",
    )

    assert [p.name for p in named_in(analysed, "brief.md")] == [
        "Anna Schmidt",
        "Bernd Krause",
    ]
    assert [p.name for p in named_in(analysed, "brief.md", role="mentioned")] == [
        "Bernd Krause"
    ]
    assert named_in(analysed, "brief.md")[1].quote == "Bernd Krause"


def test_a_chat_unit_s_members_are_the_archive_s_and_its_own():
    """id: ADR-0007"""
    members = {"familie schmidt": ("Anna", "Bob")}
    metadata = {"conversation": "Familie  SCHMIDT", "participants": ["Dora", "Anna"]}

    assert members_for(members, metadata) == ("Anna", "Bob", "Dora")
    assert members_for(None, metadata) == ("Dora", "Anna")
    assert members_for(members, None) == ()


def test_a_mail_s_own_text_leaves_its_quoted_history_out(tmp_path):
    """id: ADR-0007"""
    (tmp_path / "message_body.txt").write_text(
        "Erledigt.\n\nAm 07.06.2018 um 10:00 schrieb Anna Schmidt:\n> Bitte zahlen Sie.\n",
        encoding="utf-8",
    )

    texts = own_texts(tmp_path, zone="Europe/Berlin")

    assert any("erledigt." in text for text in texts)
    assert not any("bitte zahlen" in text for text in texts)
    assert own_texts(tmp_path / "missing", zone="Europe/Berlin") == ()


# ---------------------------------------------------------------------------
# About whom: exact aliases in the quote
# ---------------------------------------------------------------------------

CHAT = "WhatsApp mit N"

ENTRIES = [
    ("anna@example.test", 1, "address", "", False),
    ("Anna Schmidt", 1, "name", "", False),
    ("Anna", 1, "name", "", False),  # one word, from headers: too often a first name
    ("Bernd Krause", 2, "name", "", False),
    ("Krause", 2, "name", "", True),  # one word, from people.json
    ("Nancy", 3, "name", CHAT, False),  # one word, a display name in its chat
    ("Nancy Miller", 3, "name", CHAT, False),
    ("Maria Weber", 4, "name", "", False),
    ("Maria Weber", 5, "name", "", False),  # two people answer to it
    ("Buchhaltung Nord", 6, "name", "", False),  # listed in shared_names
    ("Anna Maria Schmidt", 7, "name", "", False),
    ("Maria Schmidt", 8, "name", "", False),
    ("Frau Dr. Klee", 9, "name", "", True),
]
MATCHER = AliasMatcher(ENTRIES, shared=["buchhaltung nord"])


def test_an_address_is_found_anywhere_casefolded():
    """id: ADR-0007"""
    for quote in (
        "Bitte an <ANNA@Example.Test> schicken.",
        "mailto:anna@example.test",
        "Schreiben Sie an anna@example.test.",
        "(anna@example.test)",
    ):
        assert MATCHER.people_in(quote) == [(1, "anna@example.test")], quote


def test_an_address_inside_a_longer_address_is_not_found():
    """id: ADR-0007"""
    for quote in (
        "hanna@example.test",
        "anna@example.test.de",
        "x.anna@example.test",
        "-anna@example.test",
        "anna@example.testing",
    ):
        assert MATCHER.people_in(quote) == [], quote


def test_a_name_is_found_on_word_boundaries_after_quote_normalisation():
    """id: ADR-0007"""
    assert MATCHER.people_in("Gestern rief anna\n  SCHMIDT an.") == [
        (1, "Anna Schmidt")
    ]
    assert MATCHER.people_in("„Bernd Krause“ hat gezahlt") == [(2, "Bernd Krause")]
    assert MATCHER.people_in("Johanna Schmidtke hat gezahlt") == []
    # Exact means exact: no inflection, no honorific dropped or added.
    assert MATCHER.people_in("Anna Schmidts Wohnung") == []
    assert MATCHER.people_in("Frau Schmidt hat gezahlt") == []
    assert MATCHER.people_in("Laut Frau Dr. Klee nicht") == [(9, "Frau Dr. Klee")]


def test_a_one_word_name_needs_people_json_or_its_own_conversation():
    """id: ADR-0007"""
    assert MATCHER.people_in("Anna hat gezahlt") == []
    assert MATCHER.people_in("Krause hat gezahlt") == [(2, "Krause")]
    assert MATCHER.people_in("Nancy hat gezahlt", conversation=CHAT) == [(3, "Nancy")]
    assert MATCHER.people_in("Nancy hat gezahlt", conversation=" whatsapp  MIT n ") == [
        (3, "Nancy")
    ]


def test_a_display_name_is_an_alias_only_inside_its_conversation():
    """id: ADR-0007"""
    assert MATCHER.people_in("Nancy hat gezahlt") == []
    assert MATCHER.people_in("Nancy Miller hat gezahlt") == []
    assert (
        MATCHER.people_in("Nancy Miller hat gezahlt", conversation="Telegram Gruppe")
        == []
    )
    assert MATCHER.people_in("Nancy Miller hat gezahlt", conversation=CHAT) == [
        (3, "Nancy Miller")
    ]


def test_a_conversation_s_own_speaker_wins_over_a_corpus_wide_alias():
    """id: ADR-0007"""
    matcher = AliasMatcher(
        [
            ("Bernd Krause", 2, "name", "", False),
            ("Bernd Krause", 12, "name", "Gruppe", False),
        ]
    )

    assert matcher.people_in("Bernd Krause zahlt", conversation="Gruppe") == [
        (12, "Bernd Krause")
    ]
    assert matcher.people_in("Bernd Krause zahlt", conversation="Andere") == [
        (2, "Bernd Krause")
    ]
    assert matcher.people_in("Bernd Krause zahlt") == [(2, "Bernd Krause")]


def test_an_ambiguous_or_shared_name_never_matches():
    """id: ADR-0007"""
    assert MATCHER.people_in("Maria Weber hat gezahlt") == []
    assert MATCHER.people_in("Die Buchhaltung Nord mahnt") == []
    # Shared outranks people.json here: the list says it names no one person.
    shared_and_manual = AliasMatcher(
        [("Support", 1, "name", "", True)], shared=["support"]
    )
    assert shared_and_manual.people_in("Support schreibt") == []


def test_the_longer_occurrence_decides():
    """id: ADR-0007"""
    assert MATCHER.people_in("Anna Maria Schmidt hat gezahlt") == [
        (7, "Anna Maria Schmidt")
    ]
    assert MATCHER.people_in("Maria Schmidt hat gezahlt") == [(8, "Maria Schmidt")]

    ambiguous_longer = AliasMatcher(
        [
            ("Anna Maria Schmidt", 7, "name", "", False),
            ("Anna Maria Schmidt", 10, "name", "", False),
            ("Maria Schmidt", 8, "name", "", False),
        ]
    )
    # The quote names one of two Anna Maria Schmidts - not Maria Schmidt.
    assert ambiguous_longer.people_in("Anna Maria Schmidt hat gezahlt") == []


def test_a_name_inside_an_address_is_not_a_name():
    """id: ADR-0007"""
    matcher = AliasMatcher([("Schmidt", 11, "name", "", True)])

    assert matcher.people_in("Bitte an anna.schmidt@firma.test") == []
    assert matcher.people_in("Schmidt, bitte an anna.schmidt@firma.test") == [
        (11, "Schmidt")
    ]


def test_each_person_once_in_text_order():
    """id: ADR-0007"""
    quote = (
        "Bernd Krause schrieb an anna@example.test, Kopie an Anna Schmidt und Krause"
    )

    assert MATCHER.people_in(quote) == [(2, "Bernd Krause"), (1, "anna@example.test")]
    assert MATCHER.people_in("") == []
    assert MATCHER.people_in(None) == []


def test_tens_of_thousands_of_aliases_are_indexed_by_their_first_word():
    """id: ADR-0007"""
    entries = [(f"Vorname{i} Nachname{i}", i, "name", "", False) for i in range(30_000)]
    entries.append(("Anna Schmidt", 99_999, "name", "", False))
    matcher = AliasMatcher(entries)

    assert matcher.people_in("Laut Vorname29999 Nachname29999 und Anna Schmidt") == [
        (29_999, "Vorname29999 Nachname29999"),
        (99_999, "Anna Schmidt"),
    ]
    assert matcher.people_in("Laut Vorname29999 Nachname29998") == []


# ---------------------------------------------------------------------------
# The person rule, shared by mentions and record roles
# ---------------------------------------------------------------------------


def _mail(root: Path, name: str, participants, actors=()) -> None:
    unit = root / name
    unit.mkdir(parents=True)
    (unit / BODY).write_text("the quoted span", encoding="utf-8")
    events = ()
    if actors:
        events = (
            Event(
                date="2024-03-01",
                precision="day",
                kind=EventKind.STATEMENT,
                subtype="",
                description="d",
                actors=tuple(actors),
                source=SourceRef(file=BODY, quote="the quoted span"),
                confidence=0.9,
            ),
        )
    store.save(
        unit,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=name[-4:],
            sent_at="2024-01-15T09:30:00+01:00",
            subject="s",
            language="German",
            participants=tuple(participants),
            gist="g",
            events=events,
            action_items=(),
            model="m",
            generated_at="2024-02-01T00:00:00+00:00",
        ),
    )


def _chat(root: Path, name: str, conversation: str, speakers) -> None:
    unit = root / name
    unit.mkdir(parents=True)
    (unit / BODY).write_text("[2024-03-01 10:00] Nancy: hallo\n", encoding="utf-8")
    (unit / "unit_metadata.json").write_text(
        json.dumps(
            {"kind": "chat", "conversation": conversation, "participants": speakers}
        ),
        encoding="utf-8",
    )


def people_archive(root: Path) -> sqlite3.Connection:
    """Every resolution outcome once: address, conversation, name, manual, shared, ambiguous, unknown."""
    p = Participant
    _mail(
        root,
        "2024-01-01_0900_a_0001",
        [
            p("Anna Schmidt", "anna@example.test", "sender"),
            p("Bernd Krause", "bernd@example.test", "recipient"),
        ],
        ["Anna Schmidt", "Krause", "Maria Weber", "Buchhaltung", "Unbekannt"],
    )
    _mail(
        root, "2024-01-02_0900_b_0002", [p("Maria Weber", "maria@one.test", "sender")]
    )
    _mail(
        root, "2024-01-03_0900_c_0003", [p("Maria Weber", "maria@two.test", "sender")]
    )
    for i in range(3):
        _mail(
            root,
            f"2024-01-1{i}_0900_d_00{10 + i}",
            [p("Buchhaltung", f"b{i}@firma.test", "sender")],
        )
    _chat(root, "2024-02-01_1000_chat_0040", "WhatsApp mit N", ["Nancy", "Ralf"])
    (root / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [
                    {
                        "name": "Bernd Krause",
                        "aliases": ["bernd@example.test", "Krause"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    build_index(ArchiveStorage(root))
    return sqlite3.connect(index_path(root))


def _unit_id(conn: sqlite3.Connection, name: str) -> int:
    [unit_id] = [
        i
        for i, path in conn.execute("SELECT id, path FROM units")
        if path.endswith(name)
    ]
    return unit_id


def test_the_resolver_read_back_from_the_index_is_the_rule_mentions_were_resolved_by(
    tmp_path,
):
    """id: ADR-0007"""
    conn = people_archive(tmp_path)
    resolver = PersonResolver.from_index(conn)
    rows = conn.execute(
        """
        SELECT m.value, m.origin, m.person_id, m.resolution, u.conversation, p.address
        FROM mentions m
        JOIN units u ON u.id = m.unit_id
        LEFT JOIN participants p ON p.id = m.participant_id
        """
    ).fetchall()

    for value, origin, person_id, resolution, conversation, address in rows:
        if origin == "actor":
            address = value if "@" in value else ""
        found = resolver.resolve(
            value, address=address or "", conversation=conversation
        )
        assert (found.person_id, found.resolution) == (person_id, resolution), value
    assert {row[3] for row in rows} == {
        "address",
        "conversation",
        "name",
        "manual",
        "shared",
        "ambiguous",
        "unknown",
    }


def test_record_roles_are_resolved_by_that_rule_and_are_not_mentions(tmp_path):
    """id: ADR-0007"""
    conn = people_archive(tmp_path)
    mail_unit = _unit_id(conn, "a_0001")
    chat_unit = _unit_id(conn, "chat_0040")
    mentions_before = conn.execute("SELECT count(*) FROM mentions").fetchone()[0]
    # Only the rows below: since module 9 the archive's own events give
    # `about` rows from their actors, which this rule test does not ask about.
    conn.execute("DELETE FROM record_roles")
    roles = [
        (
            mail_unit,
            "speaker",
            "Anna Schmidt <anna@example.test>",
            "Anna Schmidt",
            "anna@example.test",
        ),
        (mail_unit, "addressee", "Krause", "Krause", ""),
        (mail_unit, "about", "Maria Weber", "Maria Weber", ""),
        (mail_unit, "about", "Buchhaltung", "Buchhaltung", ""),
        (mail_unit, "about", "Nancy", "Nancy", ""),
        (chat_unit, "speaker", "Nancy", "Nancy", ""),
        (chat_unit, "addressee", "", "", ""),
    ]
    conn.executemany(
        """
        INSERT INTO record_roles (record_kind, record_id, unit_id, role, value, name, address)
        VALUES ('event', 1, ?, ?, ?, ?, ?)
        """,
        roles,
    )

    stats = resolve_record_roles(conn)
    resolved = conn.execute(
        "SELECT role, value, normalised, person_id IS NOT NULL, resolution FROM record_roles ORDER BY id"
    ).fetchall()

    assert [row[4] for row in resolved] == [
        "address",
        "manual",
        "ambiguous",
        "shared",
        "unknown",  # a chat display name names nobody in a mail
        "conversation",  # and its speaker inside its own conversation
        "unknown",
    ]
    assert resolved[0][2] == "anna schmidt"
    assert [row[3] for row in resolved] == [1, 1, 0, 0, 0, 1, 0]
    assert (
        stats.rows,
        stats.resolved,
        stats.ambiguous,
        stats.shared,
        stats.unresolved,
    ) == (
        7,
        3,
        1,
        1,
        2,
    )
    assert (
        conn.execute("SELECT count(*) FROM mentions").fetchone()[0] == mentions_before
    )


def test_a_matcher_from_the_index_finds_only_people_the_resolver_agrees_on(tmp_path):
    """id: ADR-0007"""
    conn = people_archive(tmp_path)
    resolver = PersonResolver.from_index(conn)
    matcher = AliasMatcher(alias_entries(conn), shared=shared_name_keys(conn))
    quotes = [
        ("Anna Schmidt und Bernd Krause schrieben an anna@example.test", ""),
        ("Krause und Maria Weber", ""),
        ("Die Buchhaltung mahnt", ""),
        ("Nancy und Ralf", "WhatsApp mit N"),
        ("Nancy und Ralf", ""),
    ]

    found = {
        (quote, conversation): matcher.people_in(quote, conversation=conversation)
        for quote, conversation in quotes
    }
    for (quote, conversation), people in found.items():
        for person_id, alias in people:
            agreed = resolver.resolve(
                alias, address=alias if "@" in alias else "", conversation=conversation
            )
            assert agreed.person_id == person_id, (quote, alias)

    assert [alias for _, alias in found[quotes[0]]] == ["Anna Schmidt", "Bernd Krause"]
    assert [alias for _, alias in found[quotes[1]]] == ["Krause"]
    assert found[quotes[2]] == []
    assert [alias for _, alias in found[quotes[3]]] == ["Nancy", "Ralf"]
    assert found[quotes[4]] == []


def test_matcher_and_resolver_agree_where_a_speaker_shares_an_overridden_header_name(
    tmp_path,
):
    """ "Buchhaltung" is three mailboxes' display name, people.json gives it to one,
    and a chat member is called that too. The member has no alias row - the
    demoted name is not written for anyone but the people.json person - and
    still names the member inside their own chat.

    id: ADR-0007
    """
    p = Participant
    for i in range(3):
        _mail(
            tmp_path,
            f"2024-01-1{i}_0900_d_00{10 + i}",
            [p("Buchhaltung", f"b{i}@firma.test", "sender")],
        )
    _chat(tmp_path, "2024-02-01_1000_chat_0040", "Verein", ["Buchhaltung", "Ralf"])
    (tmp_path / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [
                    {"name": "Buchhaltung", "aliases": ["b0@firma.test", "Buchhaltung"]}
                ]
            }
        ),
        encoding="utf-8",
    )
    build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    resolver = PersonResolver.from_index(conn)
    matcher = AliasMatcher(alias_entries(conn), shared=shared_name_keys(conn))

    member = resolver.resolve("Buchhaltung", conversation="Verein")
    owner = resolver.resolve("Buchhaltung")

    assert (member.resolution, owner.resolution) == ("conversation", "manual")
    assert matcher.people_in("Die Buchhaltung mahnt", conversation="Verein") == [
        (member.person_id, "Buchhaltung")
    ]
    assert matcher.people_in("Die Buchhaltung mahnt") == [
        (owner.person_id, "Buchhaltung")
    ]


# ---------------------------------------------------------------------------
# Index version 11
# ---------------------------------------------------------------------------


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def test_a_fresh_index_is_version_twenty_one_with_statements_and_record_roles():
    """id: ADR-0007"""
    conn = sqlite3.connect(":memory:")
    create_schema(conn)

    assert INDEX_VERSION == 21
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 21
    assert _columns(conn, "statements") == [
        "record_kind",
        "record_id",
        "unit_id",
        "span_kind",
        "location",
        "depth",
        "reference_only",
        "said_at",
        "said_at_instant",
        "said_at_original",
        "said_at_precision",
        "said_at_evidence",
        "passed_on_at",
        "quoted_from_unit",
        "duplicate_of",
    ]
    assert _columns(conn, "record_roles") == [
        "id",
        "record_kind",
        "record_id",
        "unit_id",
        "role",
        "value",
        "name",
        "address",
        "normalised",
        "person_id",
        "resolution",
        "evidence",
        "disputed",
        "cue",
    ]
    names = [
        row[1] for row in conn.execute("PRAGMA index_list(record_roles)").fetchall()
    ]
    indexed = {
        tuple(info[2] for info in conn.execute(f"PRAGMA index_info({name})").fetchall())
        for name in names
    }
    # By record, by person, and by the string a person query falls back to.
    assert {
        ("record_kind", "record_id"),
        ("person_id", "role"),
        ("normalised", "role"),
    } <= indexed


def test_one_statement_row_per_record():
    """id: ADR-0007"""
    conn = sqlite3.connect(":memory:")
    create_schema(conn)
    conn.execute(
        "INSERT INTO units (path, source_kind, analysis_state) VALUES ('u_1', 'mail', 'analysed')"
    )
    row = "INSERT INTO statements (record_kind, record_id, unit_id, location) VALUES (?, ?, 1, 'quote')"
    conn.execute(row, ("event", 1))
    conn.execute(row, ("action_item", 1))

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(row, ("event", 1))
