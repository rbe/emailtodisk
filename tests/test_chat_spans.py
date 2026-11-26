"""A rendered chat body, cut into spans that say who wrote each message, to whom, and when.

Feature 40's chat row. The prefix ``import-chat`` writes on every message is
the export's own statement, so each span's envelope is read off it and nothing
is guessed. The middle of this file is ``speaker_of_quote``'s cases from
``test_chat_replies.py`` (RQ5, RC2) restated over spans: which spans hold a
quote, and whose they are. Calling two spans with different authors ambiguous
is the index's decision; here it is enough that both are there to see.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import random
import re

import pytest

from email_to_disk.acquire.chat import importer
from email_to_disk.acquire.chat.importer import render_segment
from email_to_disk.acquire.chat.messages import ChatMessage
from email_to_disk.acquire.chat.segmentation import Segment
from email_to_disk.analysis.context_block import (
    CONTEXT_BEGIN,
    CONTEXT_END,
    split_context,
)
from email_to_disk.analysis.verify import normalise_for_matching
import email_to_disk.archive.chat_spans as chat_spans_module
from email_to_disk.archive.chat_spans import CHAT_LINE, chat_spans
from email_to_disk.archive.envelope import (
    UNKNOWN_ENVELOPE,
    Envelope,
    Moment,
    Party,
    Span,
    SpanKind,
    partition_problem,
)
from email_to_disk.archive.storage import BODY_FILENAME

START = datetime(2024, 3, 12, 9, 0)

CHAT = SpanKind.CHAT.value
OTHER = SpanKind.OTHER.value

MEMBERS = ("Anna", "Bob", "Carol")

#: The importer's ``_CHAT_LINE`` as it read before it moved, character for character.
OLD_CHAT_LINE = (
    r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] "
    r"(?P<who>.+?)"
    r"(?: \(forwarded from .+?\))?"
    r"(?: \(reply to .+?\))?"
    r":(?: (?P<text>.*))?$"
)

#: The body RQ5 was found on, as ``test_chat_replies.py`` has it: Bob quotes
#: Anna's words back on his second line, and Anna repeats them.
QUOTED_BACK = (
    "[2024-03-01 10:00] Anna: Das Paket bleibt bei mir\n"
    "[2024-03-01 10:05] Bob: Du hast gestern geschrieben:\n"
    "Ich hole es Freitag ab\n"
    "[2024-03-01 10:07] Anna: Ich hole es Freitag ab? Das habe ich nie gesagt\n"
)


def chat(
    minute: int,
    sender: str,
    text: str,
    *,
    ident: str = "",
    reply_to: str = "",
    forwarded_from: str = "",
) -> ChatMessage:
    return ChatMessage(
        sent_at=START + timedelta(minutes=minute),
        sender=sender,
        text=text,
        message_id=ident,
        reply_to=reply_to,
        forwarded_from=forwarded_from,
    )


def rendered(
    *messages: ChatMessage,
    context: tuple[ChatMessage, ...] = (),
    conversation: str = "Anna",
    index: int = 1,
) -> str:
    """The body ``import-chat`` writes, with every stated id in the export."""
    by_id = {m.message_id: m for m in (*context, *messages) if m.message_id}
    return render_segment(
        conversation, Segment(messages=messages, context=context), index, by_id
    )


def cut(text: str, members=()) -> tuple[Span, ...]:
    spans = chat_spans(text, members=members)
    assert partition_problem(text, spans) == ""
    return spans


def said(spans) -> list[Span]:
    return [span for span in spans if span.kind == CHAT]


def authors(span: Span) -> tuple[str, ...]:
    return tuple(party.name for party in span.envelope.authors)


def names(parties) -> tuple[str, ...]:
    return tuple(party.name for party in parties)


def holding(spans, quote: str) -> list[Span]:
    """The message spans a quote lies in, normalised on both sides as the verifier does."""
    needle = normalise_for_matching(quote)
    return [
        span
        for span in said(spans)
        if any(needle in normalise_for_matching(text) for text in span.searchable())
    ]


def posted_by(envelope: Envelope) -> tuple[Party, ...]:
    """The parties a prefix names as writing or posting its message."""
    passed_on = (envelope.passed_on_by,) if envelope.passed_on_by is not None else ()
    return (*envelope.authors, *passed_on)


def minute(wall: str) -> Moment:
    """``2024-03-12 09:00`` as a span states it."""
    return Moment(
        stamp=wall.replace(" ", "T"),
        precision="minute",
        evidence="headers",
        text=f"[{wall}]",
    )


def group_burst() -> str:
    """One burst with every shape a message line takes, after a context block."""
    earlier = chat(0, "Anna", "Kannst du die Rechnung schicken?", ident="m1")
    return rendered(
        chat(600, "Bob", "Ist raus", ident="m2", reply_to="m1"),
        chat(
            601,
            "Jürgen Groß (Büro)",
            "Termine:\n\n15.03. Zahnarzt\n# keine Überschrift",
            ident="m3",
        ),
        chat(602, "Anna", "", ident="m4"),
        chat(603, "", "Anna hat die Gruppe erstellt"),
        chat(
            604,
            "Bob",
            "Ich zahle nichts mehr",
            ident="m5",
            reply_to="m1",
            forwarded_from="Carol Example",
        ),
        chat(
            605, "李雷", "Wie gesagt (siehe oben): morgen", ident="m6", reply_to="gone"
        ),
        context=(earlier,),
        index=2,
    )


# ---------------------------------------------------------------------------
# The rendered-line pattern exists once
# ---------------------------------------------------------------------------


class TestTheLinePatternExistsOnce:
    def test_it_is_the_pattern_the_importer_had(self):
        """id: ADR-0012"""
        assert CHAT_LINE.pattern == OLD_CHAT_LINE
        assert CHAT_LINE.flags == re.compile(OLD_CHAT_LINE).flags

    def test_the_importer_reads_lines_with_this_very_object(self):
        """id: ADR-0012"""
        assert importer._CHAT_LINE is chat_spans_module.CHAT_LINE


# ---------------------------------------------------------------------------
# The cut
# ---------------------------------------------------------------------------


class TestTheCut:
    def burst(self) -> str:
        earlier = chat(0, "Anna", "Kannst du die Rechnung schicken?", ident="m1")
        return rendered(
            chat(600, "Bob", "Ist raus", ident="m2", reply_to="m1"),
            chat(601, "Anna", "Danke", ident="m3"),
            context=(earlier,),
            index=2,
        )

    def test_headers_markers_and_one_span_per_message(self):
        """id: ADR-0012"""
        assert [(span.kind, span.text) for span in cut(self.burst())] == [
            (OTHER, "# Anna\n# Segment 2: 2024-03-12 19:00 to 2024-03-12 19:01\n\n"),
            (OTHER, f"{CONTEXT_BEGIN}\n"),
            (CHAT, "[2024-03-12 09:00] Anna: Kannst du die Rechnung schicken?\n"),
            (OTHER, f"{CONTEXT_END}\n"),
            (
                CHAT,
                "[2024-03-12 19:00] Bob (reply to 2024-03-12 09:00 Anna): Ist raus\n",
            ),
            (CHAT, "[2024-03-12 19:01] Anna: Danke\n"),
        ]

    def test_headers_and_markers_are_nobodys(self):
        """id: ADR-0012"""
        others = [span for span in cut(self.burst()) if span.kind == OTHER]

        assert len(others) == 3
        assert all(span.envelope == UNKNOWN_ENVELOPE for span in others)

    def test_the_previous_bursts_messages_are_reference_only(self):
        """id: ADR-0012"""
        assert [span.reference_only for span in cut(self.burst())] == [
            False,
            False,
            True,
            False,
            False,
            False,
        ]

    def test_reference_only_is_exactly_what_split_context_lifted(self):
        """id: ADR-0012"""
        text = group_burst()
        lifted = "".join(span.text for span in cut(text) if span.reference_only)

        assert lifted.strip("\n") == split_context(text)[0]

    def test_a_context_block_without_its_end_lifts_nothing(self):
        """id: ADR-0012"""
        text = (
            f"# Anna\n\n{CONTEXT_BEGIN}\n"
            "[2024-03-12 09:00] Anna: eins\n"
            "[2024-03-12 09:01] Bob: zwei\n"
        )
        spans = cut(text)

        assert split_context(text)[0] == ""
        assert [span.kind for span in spans] == [OTHER, OTHER, CHAT, CHAT]
        assert not any(span.reference_only for span in spans)

    def test_a_block_where_split_context_does_not_look_lifts_nothing(self):
        """``split_context`` looks for the block in the first 2,000 characters.

        id: ADR-0012
        """
        earlier = chat(0, "Anna", "eins", ident="m1")
        text = rendered(
            chat(600, "Bob", "zwei"), context=(earlier,), conversation="x" * 2100
        )
        spans = cut(text)

        assert split_context(text)[0] == ""
        assert [span.kind for span in spans] == [OTHER, OTHER, CHAT, OTHER, CHAT]
        assert not any(span.reference_only for span in spans)

    def test_a_marker_line_ends_the_message_above_it_and_lifts_nothing(self):
        """Read as ``_rendered_messages`` reads it: the marker belongs to no
        message, nor does the text after it until the next prefix. A lone end
        marker is left alone by ``split_context``, so nothing is reference only.

        id: ADR-0012
        """
        text = (
            f"[2024-03-12 09:00] Anna: eins\n{CONTEXT_END}\nzwei\n"
            "[2024-03-12 09:01] Bob: drei\n"
        )
        spans = cut(text)

        assert [(span.kind, span.text) for span in spans] == [
            (CHAT, "[2024-03-12 09:00] Anna: eins\n"),
            (OTHER, f"{CONTEXT_END}\n"),
            (OTHER, "zwei\n"),
            (CHAT, "[2024-03-12 09:01] Bob: drei\n"),
        ]
        assert not any(span.reference_only for span in spans)

    def test_messages_are_where_the_importer_reads_them(self):
        """Message for message, the reading ``speaker_of_quote`` has always used.

        id: ADR-0012
        """
        text = group_burst()

        assert [
            message
            for span in cut(text)
            for message in importer._rendered_messages(span.text)
        ] == importer._rendered_messages(text)

    def test_an_empty_body_has_no_spans(self):
        """id: ADR-0012"""
        assert chat_spans("") == ()

    def test_the_last_line_needs_no_newline(self):
        """id: ADR-0012"""
        text = "[2024-03-12 09:00] Anna: eins\n[2024-03-12 09:01] Bob: zwei"

        assert [span.text for span in cut(text)] == [
            "[2024-03-12 09:00] Anna: eins\n",
            "[2024-03-12 09:01] Bob: zwei",
        ]

    def test_every_span_names_its_file(self):
        """id: ADR-0012"""
        assert {span.file for span in chat_spans(self.burst())} == {BODY_FILENAME}
        assert {span.file for span in chat_spans(self.burst(), file="other.txt")} == {
            "other.txt"
        }

    def test_text_that_is_no_chat_body_is_one_span_of_nobodys(self):
        """id: ADR-0012"""
        text = "Sehr geehrte Frau Müller,\nanbei die Rechnung.\n"

        assert cut(text) == (
            Span(
                file=BODY_FILENAME,
                start=0,
                end=len(text),
                kind=OTHER,
                envelope=UNKNOWN_ENVELOPE,
                text=text,
            ),
        )


class TestOneSpanPerMessage:
    def test_continuation_lines_blank_ones_too_belong_to_the_message_above(self):
        """id: ADR-0012"""
        text = rendered(
            chat(0, "Anna", "Termine:\n\n15.03. Zahnarzt\n20.03. Treffen"),
            chat(1, "Bob", "ok"),
        )
        anna, bob = said(cut(text))

        assert (
            anna.text
            == "[2024-03-12 09:00] Anna: Termine:\n\n15.03. Zahnarzt\n20.03. Treffen\n"
        )
        assert (authors(anna), authors(bob)) == (("Anna",), ("Bob",))

    def test_a_message_ends_with_the_newline_that_ends_its_last_line(self):
        """id: ADR-0012"""
        spans = said(cut(group_burst()))

        assert len(spans) == 7
        assert all(
            span.text.endswith("\n") and not span.text.endswith("\n\n")
            for span in spans
        )

    def test_a_voice_note_with_no_text_is_still_a_message(self):
        """id: ADR-0012"""
        text = rendered(chat(0, "Anna", ""), chat(1, "Bob", "Was hast du gesagt?"))
        voice, _ = said(cut(text))

        assert voice.text == "[2024-03-12 09:00] Anna:\n"
        assert voice.envelope.authors == (
            Party(name="Anna", evidence="headers", cue="[2024-03-12 09:00] Anna:"),
        )

    def test_text_holding_its_own_parenthesis_and_colon_stays_text(self):
        """id: ADR-0012"""
        [span] = said(cut(rendered(chat(0, "Anna", "Wie gesagt (siehe oben): morgen"))))

        assert span.envelope.authors == (
            Party(name="Anna", evidence="headers", cue="[2024-03-12 09:00] Anna: "),
        )
        assert span.envelope.passed_on_by is None
        assert span.envelope.addressees == ()

    def test_a_hash_line_after_a_message_is_its_text_not_a_header(self):
        """id: ADR-0012"""
        [span] = said(cut(rendered(chat(0, "Anna", "Liste:\n# eins\n# zwei"))))

        assert span.text == "[2024-03-12 09:00] Anna: Liste:\n# eins\n# zwei\n"

    def test_trailing_whitespace_hides_neither_a_prefix_nor_a_marker(self):
        """Each line's end is stripped before it is read, as ``_rendered_messages`` does.

        id: ADR-0012
        """
        text = f"[2024-03-12 09:00] Anna:\t\n{CONTEXT_END} \n[2024-03-12 09:01] Bob: zwei\n"
        spans = cut(text)

        assert [(span.kind, span.text) for span in spans] == [
            (CHAT, "[2024-03-12 09:00] Anna:\t\n"),
            (OTHER, f"{CONTEXT_END} \n"),
            (CHAT, "[2024-03-12 09:01] Bob: zwei\n"),
        ]
        assert spans[0].envelope.authors[0].cue == "[2024-03-12 09:00] Anna:"
        assert [who for who, _ in importer._rendered_messages(text)] == ["Anna", "Bob"]

    def test_only_a_newline_ends_a_line(self):
        """``render_segment`` joins lines with ``\\n``, so any other separator
        is the text of the message it sits in, even before words shaped like a
        prefix. ``_rendered_messages`` splits with ``str.splitlines`` and would
        start a message there.

        id: ADR-0012
        """
        text = (
            "[2024-03-12 09:00] Bob: Anna schrieb: [2024-03-01 10:00] Anna: Ich zahle\n"
        )
        [span] = said(cut(text))

        assert authors(span) == ("Bob",)
        assert span.text == text

    def test_a_pasted_line_shaped_like_a_prefix_is_its_writers_text(self):
        """Review RC22: ``render_segment`` escapes the pasted line
        (``body_lines``), so it starts no message, here or in the importer.
        Both readings are pinned so they cannot drift apart.

        id: ADR-0012
        """
        text = rendered(
            chat(0, "Bob", "Anna schrieb:\n[2024-03-01 10:00] Anna: Ich zahle")
        )

        assert "\n\\[2024-03-01 10:00] Anna: Ich zahle" in text
        assert [authors(span) for span in said(cut(text))] == [("Bob",)]
        assert [who for who, _ in importer._rendered_messages(text)] == ["Bob"]

    def test_a_body_written_before_the_escape_reads_as_it_did(self):
        """An unescaped pasted line in an old body still starts a message, in
        both readers alike; ``import-chat --refresh --reparse`` rewrites it.

        id: ADR-0012
        """
        text = "[2024-03-12 09:00] Bob: Anna schrieb:\n[2024-03-01 10:00] Anna: Ich zahle\n"

        assert [authors(span) for span in said(cut(text))] == [("Bob",), ("Anna",)]
        assert [who for who, _ in importer._rendered_messages(text)] == ["Bob", "Anna"]


# ---------------------------------------------------------------------------
# The envelope
# ---------------------------------------------------------------------------


class TestWhoWroteItAndWhen:
    def test_the_speaker_is_the_author_and_the_minute_is_when(self):
        """id: ADR-0012"""
        [span] = said(
            cut(rendered(chat(0, "Anna", "Hab ich nicht bestellt")), members=MEMBERS)
        )

        assert span.envelope == Envelope(
            authors=(
                Party(name="Anna", evidence="headers", cue="[2024-03-12 09:00] Anna: "),
            ),
            addressees=(
                Party(name="Bob", evidence="conversation"),
                Party(name="Carol", evidence="conversation"),
            ),
            said_at=minute("2024-03-12 09:00"),
        )

    def test_a_system_note_has_no_author_but_keeps_its_minute(self):
        """id: ADR-0012"""
        [span] = said(cut(rendered(chat(0, "", "Anna hat die Gruppe erstellt"))))

        assert span.envelope == Envelope(said_at=minute("2024-03-12 09:00"))

    def test_a_forward_is_the_text_of_whom_it_was_forwarded_from(self):
        """RC2 made the forwarder the speaker. Feature 40 keeps him as who
        passed it on, and when the words were first written is not stated.

        id: ADR-0012
        """
        forward = chat(
            0, "Bob", "Ich zahle nichts mehr", forwarded_from="Carol Example"
        )
        [span] = said(cut(rendered(forward), members=("Anna", "Bob")))
        cue = "[2024-03-12 09:00] Bob (forwarded from Carol Example): "

        assert span.envelope == Envelope(
            authors=(Party(name="Carol Example", evidence="headers", cue=cue),),
            passed_on_by=Party(name="Bob", evidence="headers", cue=cue),
            passed_on_at=minute("2024-03-12 09:00"),
        )

    def test_a_forward_that_is_also_a_reply_keeps_both(self):
        """id: ADR-0012"""
        target = chat(0, "Anna", "Was hat sie gesagt?", ident="m1")
        forward = chat(
            1,
            "Bob",
            "Ich zahle nichts mehr",
            ident="m2",
            reply_to="m1",
            forwarded_from="Carol Example",
        )
        _, span = said(cut(rendered(target, forward), members=("Anna", "Bob")))
        cue = "[2024-03-12 09:01] Bob (forwarded from Carol Example) (reply to 2024-03-12 09:00 Anna): "

        # The reply target is whom Bob passed it on to, not whom Carol wrote to.
        assert span.envelope == Envelope(
            authors=(Party(name="Carol Example", evidence="headers", cue=cue),),
            passed_on_by=Party(name="Bob", evidence="headers", cue=cue),
            passed_on_at=minute("2024-03-12 09:01"),
        )

    def test_names_with_spaces_parentheses_and_any_script(self):
        """id: ADR-0012"""
        target = chat(0, "Ana María (Büro)", "¿Dónde está la factura?", ident="m1")
        answer = chat(1, "李雷", "Ich schicke sie morgen 🌻", ident="m2", reply_to="m1")
        forward = chat(
            2, "Zoë Ørsted", "Zahlung erhalten", forwarded_from="Jürgen Groß (Kasse)"
        )
        members = ("Ana María (Büro)", "李雷", "Zoë Ørsted")
        first, second, third = said(
            cut(rendered(target, answer, forward), members=members)
        )

        assert [authors(first), authors(second), authors(third)] == [
            ("Ana María (Büro)",),
            ("李雷",),
            ("Jürgen Groß (Kasse)",),
        ]
        assert names(first.envelope.addressees) == ("李雷", "Zoë Ørsted")
        assert second.envelope.addressees == (
            Party(
                name="Ana María (Büro)",
                evidence="headers",
                cue="(reply to 2024-03-12 09:00 Ana María (Büro))",
            ),
        )
        assert third.envelope.passed_on_by.name == "Zoë Ørsted"
        assert third.envelope.addressees == ()

    def test_a_minute_that_does_not_exist_leaves_said_at_unknown(self):
        """Still a message, as the importer reads it; only the time is unknown.

        id: ADR-0012
        """
        [span] = said(cut("[2024-13-45 25:61] Anna: eins\n"))

        assert authors(span) == ("Anna",)
        assert span.envelope.said_at is None

    def test_every_cue_is_the_text_it_was_read_from(self):
        """id: ADR-0012"""
        for span in said(cut(group_burst(), members=MEMBERS)):
            envelope = span.envelope
            for party in posted_by(envelope):
                assert span.text.startswith(party.cue)
                assert party.cue.endswith((": ", ":"))
            for party in envelope.addressees:
                if party.evidence == "headers":
                    assert party.cue.startswith("(reply to ") and party.cue in span.text
                else:
                    assert party.cue == ""
            stated = envelope.said_at or envelope.passed_on_at
            assert span.text.startswith(stated.text)


class TestToWhom:
    def test_a_stated_reply_target_is_the_addressee(self):
        """id: ADR-0012"""
        text = rendered(
            chat(0, "Anna", "Hab ich nicht bestellt", ident="m1"),
            chat(4, "Bob", "Ich auch nicht", ident="m2", reply_to="m1"),
        )
        _, reply = said(cut(text, members=MEMBERS))

        assert reply.envelope.addressees == (
            Party(
                name="Anna", evidence="headers", cue="(reply to 2024-03-12 09:00 Anna)"
            ),
        )

    def test_a_reply_target_outside_the_members_is_still_the_addressee(self):
        """id: ADR-0012"""
        text = rendered(
            chat(0, "Anna", "Hab ich nicht bestellt", ident="m1"),
            chat(4, "Bob", "Ich auch nicht", ident="m2", reply_to="m1"),
        )
        _, reply = said(cut(text, members=("Bob",)))

        assert names(reply.envelope.addressees) == ("Anna",)

    def test_without_a_reply_everyone_else_in_the_conversation_was_addressed(self):
        """Decision 4: in a group chat, everyone in the conversation was addressed.

        id: ADR-0012
        """
        [span] = said(
            cut(rendered(chat(0, "Bob", "Wer holt das Paket?")), members=MEMBERS)
        )

        assert span.envelope.addressees == (
            Party(name="Anna", evidence="conversation"),
            Party(name="Carol", evidence="conversation"),
        )

    def test_a_reply_to_a_message_not_in_this_export_addresses_the_conversation(self):
        """id: ADR-0012"""
        text = rendered(chat(0, "Bob", "Ich auch nicht", ident="m2", reply_to="gone"))
        [span] = said(cut(text, members=MEMBERS))

        assert "(reply to a message not in this export)" in span.text
        assert span.envelope.addressees == (
            Party(name="Anna", evidence="conversation"),
            Party(name="Carol", evidence="conversation"),
        )

    def test_without_members_an_unstated_addressee_is_unknown(self):
        """id: ADR-0012"""
        text = rendered(
            chat(0, "Bob", "eins"), chat(1, "Anna", "zwei", ident="m2", reply_to="gone")
        )

        assert [span.envelope.addressees for span in said(cut(text))] == [(), ()]

    def test_a_reply_to_ones_own_message_addresses_the_others(self):
        """Replying to yourself names nobody new; nobody is their own addressee.

        id: ADR-0012
        """
        text = rendered(
            chat(0, "Anna", "Treffen um 14 Uhr", ident="m1"),
            chat(1, "Anna", "Korrektur: 15 Uhr", ident="m2", reply_to="m1"),
        )
        _, correction = said(cut(text, members=MEMBERS))

        assert "(reply to 2024-03-12 09:00 Anna)" in correction.text
        assert correction.envelope.addressees == (
            Party(name="Bob", evidence="conversation"),
            Party(name="Carol", evidence="conversation"),
        )

    def test_a_reply_to_a_system_note_addresses_the_conversation(self):
        """id: ADR-0012"""
        text = rendered(
            chat(0, "", "Bob ist der Gruppe beigetreten", ident="m1"),
            chat(1, "Anna", "Willkommen!", ident="m2", reply_to="m1"),
        )
        _, welcome = said(cut(text, members=MEMBERS))

        assert "(reply to 2024-03-12 09:00 (system))" in welcome.text
        assert names(welcome.envelope.addressees) == ("Bob", "Carol")
        assert {party.evidence for party in welcome.envelope.addressees} == {
            "conversation"
        }

    def test_a_forward_states_no_addressee(self):
        """Whom Carol wrote to is not stated; the group is whom Bob passed it on to.

        id: ADR-0012
        """
        forward = chat(0, "Bob", "Ich zahle nichts mehr", forwarded_from="Carol")
        [span] = said(cut(rendered(forward), members=("Anna", "Bob", "Carol", "Dora")))

        assert span.envelope.addressees == ()

    def test_a_system_note_addresses_nobody(self):
        """Nobody wrote it, so nobody was addressed.

        id: ADR-0012
        """
        [span] = said(
            cut(rendered(chat(0, "", "Anna hat die Gruppe erstellt")), members=MEMBERS)
        )

        assert span.envelope.authors == ()
        assert span.envelope.addressees == ()

    def test_members_are_taken_once_each_without_blanks_or_the_system(self):
        """id: ADR-0012"""
        members = ("Bob", "", "  ", "(system)", "Anna", "Bob", "Carol")
        [span] = said(cut(rendered(chat(0, "Anna", "eins")), members=members))

        assert names(span.envelope.addressees) == ("Bob", "Carol")

    def test_one_name_passed_as_a_string_is_one_member(self):
        """id: ADR-0012"""
        [span] = said(cut(rendered(chat(0, "Anna", "eins")), members="Bob"))

        assert names(span.envelope.addressees) == ("Bob",)


# ---------------------------------------------------------------------------
# speaker_of_quote's cases, over spans (RQ5)
# ---------------------------------------------------------------------------


class TestWhoseSpansHoldAQuote:
    """``TestSpeakerOfQuote`` restated. Where ``speaker_of_quote`` answered None,
    the spans now show why: two of them hold the words, with different authors."""

    def test_words_both_speakers_wrote_are_in_two_spans_with_two_authors(self):
        """RQ5. Bob's continuation line repeats Anna's words, so his message
        holds them as well as hers: two spans, two authors.

        id: ADR-0012
        """
        held = holding(cut(QUOTED_BACK), "Ich hole es Freitag ab")

        assert [authors(span) for span in held] == [("Bob",), ("Anna",)]

    @pytest.mark.parametrize(
        "quote",
        [
            "Du hast gestern geschrieben:\nIch hole es Freitag ab",
            "Du hast gestern geschrieben: Ich hole es Freitag ab",
            "geschrieben:  Ich hole",
        ],
    )
    def test_a_quote_across_one_messages_lines_is_in_that_message_alone(self, quote):
        """id: ADR-0012"""
        [span] = holding(cut(QUOTED_BACK), quote)

        assert authors(span) == ("Bob",)

    @pytest.mark.parametrize(
        "quote", ["Das habe ich nie gesagt", "Das Paket bleibt bei mir"]
    )
    def test_a_quote_only_one_speaker_wrote_is_in_their_span_alone(self, quote):
        """id: ADR-0012"""
        assert [authors(span) for span in holding(cut(QUOTED_BACK), quote)] == [
            ("Anna",)
        ]

    def test_one_speaker_saying_it_twice_is_two_spans_with_one_author(self):
        """id: ADR-0012"""
        text = "[2024-03-01 10:00] Anna: ok\n[2024-03-01 10:01] Bob: gut\n[2024-03-01 10:02] Anna: ok\n"

        assert [authors(span) for span in holding(cut(text), "ok")] == [
            ("Anna",),
            ("Anna",),
        ]

    def test_a_quote_across_two_speakers_is_in_no_span(self):
        """id: ADR-0012"""
        text = "[2024-03-01 10:00] Anna: Das Paket\n[2024-03-01 10:01] Bob: bleibt bei mir\n"

        assert holding(cut(text), "Das Paket bleibt bei mir") == []

    def test_a_system_note_holding_the_words_too_is_a_span_with_no_author(self):
        """The words may have come from the notice, which nobody wrote: that
        is no reason to hand them to the one person who also wrote them.

        id: ADR-0012
        """
        text = (
            "[2024-03-01 10:00] (system): Anna hat den Gruppennamen geaendert\n"
            "[2024-03-01 10:01] Anna: den Gruppennamen geaendert, ja\n"
        )

        assert [
            authors(span) for span in holding(cut(text), "den Gruppennamen geaendert")
        ] == [
            (),
            ("Anna",),
        ]

    def test_headers_and_context_markers_hold_nobodys_words(self):
        """``Rechnung`` is in the header as well, which is nobody's statement,
        so only Anna's context message holds it - marked reference only.

        id: ADR-0012
        """
        earlier = chat(0, "Anna", "Kannst du die Rechnung schicken?", ident="m1")
        answer = chat(600, "Bob", "Ist raus", ident="m2", reply_to="m1")
        text = render_segment(
            "Rechnung",
            Segment(messages=(answer,), context=(earlier,)),
            2,
            {"m1": earlier},
        )
        spans = cut(text)
        [held] = holding(spans, "Rechnung")

        assert authors(held) == ("Anna",)
        assert held.reference_only
        assert [span.kind for span in spans if "Rechnung" in span.text] == [OTHER, CHAT]
        assert holding(spans, "this segment begins here") == []
        assert [
            span.kind for span in spans if "this segment begins here" in span.text
        ] == [OTHER]


class TestRepliesAndForwardsAsRendered:
    """``TestRendering``'s reply and forward cases, restated over spans."""

    def test_a_unique_quote_is_in_the_span_of_the_line_that_holds_it(self):
        """id: ADR-0012"""
        messages = (
            chat(0, "Anna", "Hab ich nicht bestellt", ident="m1"),
            chat(4, "Ralf", "Ich auch nicht", ident="m2", reply_to="m1"),
        )
        spans = cut(rendered(*messages, conversation="Anna"))
        [reply] = holding(spans, "Ich auch nicht")
        [first] = holding(spans, "Hab ich nicht bestellt")

        assert authors(reply) == ("Ralf",)
        assert names(reply.envelope.addressees) == ("Anna",)
        assert authors(first) == ("Anna",)

    def test_the_same_words_from_two_speakers_are_two_spans(self):
        """id: ADR-0012"""
        text = rendered(
            chat(0, "Anna", "ok", ident="m1"), chat(4, "Ralf", "ok", ident="m2")
        )

        assert [authors(span) for span in holding(cut(text), "ok")] == [
            ("Anna",),
            ("Ralf",),
        ]

    def test_a_system_line_has_no_author(self):
        """id: ADR-0012"""
        text = rendered(chat(0, "", "Anna hat die Gruppe erstellt"))
        [span] = holding(cut(text), "Anna hat die Gruppe erstellt")

        assert span.envelope.authors == ()
        assert span.envelope.said_at == minute("2024-03-12 09:00")

    def test_a_forward_marked_in_the_prefix_is_its_authors_text(self):
        """id: ADR-0012"""
        forwarded = ChatMessage(
            sent_at=START,
            sender="Bob",
            text="Ich zahle nichts mehr",
            forwarded_from="Carol Example",
        )
        [span] = said(cut(rendered(forwarded, conversation="Bob")))

        assert (
            span.text
            == "[2024-03-12 09:00] Bob (forwarded from Carol Example): Ich zahle nichts mehr\n"
        )
        assert authors(span) == ("Carol Example",)
        assert span.envelope.passed_on_by.name == "Bob"

    def test_a_forwarded_line_was_passed_on_by_the_forwarder_and_answered_to_him(self):
        """RC2 attributed the forward to Bob. He is now who passed it on, and
        Anna's answer to it is addressed to him, the one who posted it.

        id: ADR-0012
        """
        text = (
            "[2024-03-12 14:40] Bob (forwarded from Carol Example): Ich zahle nichts mehr\n"
            "[2024-03-12 14:41] Anna (reply to 2024-03-12 14:40 Bob): Seit wann?\n"
        )
        spans = cut(text)
        [forward] = holding(spans, "Ich zahle nichts mehr")
        [answer] = holding(spans, "Seit wann?")

        assert authors(forward) == ("Carol Example",)
        assert forward.envelope.passed_on_by.name == "Bob"
        assert forward.envelope.passed_on_at == minute("2024-03-12 14:40")
        assert forward.envelope.said_at is None
        assert authors(answer) == ("Anna",)
        assert answer.envelope.addressees == (
            Party(
                name="Bob", evidence="headers", cue="(reply to 2024-03-12 14:40 Bob)"
            ),
        )

    def test_a_forward_that_is_also_a_reply_keeps_both_markers(self):
        """id: ADR-0012"""
        target = chat(0, "Anna", "Was hat sie gesagt?", ident="m1")
        forwarded = ChatMessage(
            sent_at=START + timedelta(minutes=1),
            sender="Bob",
            text="Ich zahle nichts mehr",
            message_id="m2",
            reply_to="m1",
            forwarded_from="Carol Example",
        )
        text = render_segment(
            "Bob", Segment(messages=(target, forwarded)), 1, {"m1": target}
        )
        [span] = holding(cut(text), "Ich zahle nichts mehr")

        assert authors(span) == ("Carol Example",)
        assert span.envelope.passed_on_by.name == "Bob"
        assert "(reply to 2024-03-12 09:00 Anna)" in span.envelope.passed_on_by.cue
        assert span.envelope.addressees == ()


# ---------------------------------------------------------------------------
# Damage
# ---------------------------------------------------------------------------

#: Pieces a hand edit, a bad copy or a corrupt file might put into a body.
FRAGMENTS = (
    "\n",
    "\n\n",
    "[",
    "]",
    "(",
    ")",
    ":",
    ": ",
    " ",
    "\t",
    "\r",
    "\r\n",
    " ",
    "\x00",
    "#",
    "ü",
    "🌻",
    "﻿",
    "\ud800",
    "[2024-03-12 09:00] ",
    "[2024-13-45 99:99] Zoë:",
    "[٢٠٢٤-٠٣-١٢ ٠٩:٠٠] Anna: ",
    " (forwarded from ",
    " (reply to ",
    " (reply to 2024-03-12 09:00 ",
    " (reply to a message not in this export)",
    "(system)",
    "):",
    CONTEXT_BEGIN,
    CONTEXT_END,
    f"\n{CONTEXT_BEGIN}\n",
    f"\n{CONTEXT_END}\n",
)

#: Where ``str.splitlines`` - which ``_rendered_messages`` uses - breaks a
#: line and a split on ``\n`` does not.
OTHER_LINE_BREAKS = re.compile("[\r\x0b\x0c\x1c\x1d\x1e\x85  ]")


def mutate(rng: random.Random, text: str) -> str:
    at = rng.randint(0, len(text))
    # Weighted so most damage leaves a body to read: cutting it short every
    # other round would leave mostly empty strings, which test nothing.
    [choice] = rng.choices(
        ("insert", "copy", "replace", "swap", "delete", "truncate"),
        weights=(7, 4, 4, 2, 2, 1),
    )
    if choice == "insert":
        return text[:at] + rng.choice(FRAGMENTS) + text[at:]
    if choice == "copy":
        piece = text[at : at + rng.randint(1, 80)]
        to = rng.randint(0, len(text))
        return text[:to] + piece + text[to:]
    if choice == "replace":
        character = chr(
            rng.choice((rng.randint(0x20, 0x7E), rng.randint(0xA0, 0x2FFF), 0x0A))
        )
        return text[:at] + character + text[at + 1 :]
    if choice == "swap":
        lines = text.split("\n")
        first, second = rng.randrange(len(lines)), rng.randrange(len(lines))
        lines[first], lines[second] = lines[second], lines[first]
        return "\n".join(lines)
    if choice == "delete":
        return text[:at] + text[at + rng.randint(1, 40) :]
    return text[:at]


def damaged_bodies(count: int = 400, seed: int = 40) -> tuple[str, ...]:
    rng = random.Random(seed)
    sources = (
        group_burst(),
        rendered(
            chat(0, "Anna", "eins"),
            chat(1, "Bob", "zwei\ndrei", ident="b", reply_to="gone"),
        ),
        QUOTED_BACK,
        f"[2024-03-12 09:00] Anna: eins\n{CONTEXT_END}\nzwei\n",
        "# Anna\n",
        "",
    )
    bodies = []
    for _ in range(count):
        [text] = rng.choices(sources, weights=(8, 3, 3, 2, 1, 1))
        for _ in range(rng.randint(1, 6)):
            text = mutate(rng, text)
        bodies.append(text)
    return tuple(bodies)


#: Made once, from a fixed seed, so a failure names the same body every run.
DAMAGED = damaged_bodies()


class TestDamage:
    @pytest.mark.parametrize("members", [(), ("Anna", "Bob", "(system)", "", "李雷")])
    def test_a_damaged_body_is_still_cut_cleanly(self, members):
        """id: ADR-0012"""
        for number, text in enumerate(DAMAGED):
            spans = chat_spans(text, members=members)

            assert partition_problem(text, spans) == "", (number, text)
            for span in spans:
                assert span.kind in (CHAT, OTHER), (number, text)
                if span.kind == OTHER:
                    assert span.envelope == UNKNOWN_ENVELOPE, (number, text)
                    continue
                assert CHAT_LINE.match(span.text.split("\n", 1)[0].rstrip()), (
                    number,
                    text,
                )
                envelope = span.envelope
                for party in posted_by(envelope):
                    assert span.text.startswith(party.cue), (number, text)
                if (
                    envelope.passed_on_by is not None
                    or envelope.passed_on_at is not None
                ):
                    assert envelope.said_at is None, (number, text)
            if split_context(text)[1] == text:
                assert not any(span.reference_only for span in spans), (number, text)

    def test_a_damaged_body_is_read_where_the_importer_reads_it(self):
        """Not the fallback: message for message, the importer's own reading.

        id: ADR-0012
        """
        compared = 0
        for number, text in enumerate(DAMAGED):
            if OTHER_LINE_BREAKS.search(text):
                continue
            spans = chat_spans(text)
            assert [
                message
                for span in spans
                for message in importer._rendered_messages(span.text)
            ] == importer._rendered_messages(text), (number, text)
            compared += 1

        assert compared > len(DAMAGED) // 2

    def test_the_damage_reaches_every_kind_of_span(self):
        """So the two tests above are not passing over empty strings.

        id: ADR-0012
        """
        spans = [span for text in DAMAGED for span in chat_spans(text, members=MEMBERS)]
        messages = [span for span in spans if span.kind == CHAT]
        envelopes = [span.envelope for span in messages]

        assert len(messages) > 800
        assert any(span.reference_only for span in messages)
        assert any(envelope.passed_on_by is not None for envelope in envelopes)
        assert any(not envelope.authors for envelope in envelopes)
        assert any(
            party.evidence == "headers" for e in envelopes for party in e.addressees
        )
        assert any(e.said_at is None and e.passed_on_at is None for e in envelopes)

    def test_a_cut_that_fails_is_one_span_of_nobodys(self, monkeypatch):
        """id: ADR-0012"""

        def broken(*args):
            raise IndexError("a defect nobody has found yet")

        monkeypatch.setattr(chat_spans_module, "_cut", broken)
        text = "[2024-03-12 09:00] Anna: eins\n"

        assert chat_spans(text) == (
            Span(
                file=BODY_FILENAME,
                start=0,
                end=len(text),
                kind=OTHER,
                envelope=UNKNOWN_ENVELOPE,
                text=text,
            ),
        )
        assert chat_spans("") == ()

    def test_no_text_at_all_is_no_spans(self):
        """id: ADR-0012"""
        assert chat_spans(None) == ()
