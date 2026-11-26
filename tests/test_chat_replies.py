"""Chat has a reply structure, and one of the two formats records it (feature 33).

The whole point of this file is the split the feature page insists on. Telegram
**states** which message a reply answers, so the edge is read and carried
through as a fact. WhatsApp's `_chat.txt` flattens the quote into ordinary text,
so there is nothing to read - and the shape that tempts you to reconstruct one
(a line repeated verbatim) is exactly the shape a genuine agreement takes, which
is why nothing here guesses.

The consequence tested at the bottom is the one that matters: with the edge
captured, a chat segment enters the *same* reply graph mail has had since
feature 18, and `threads.py` needs no idea that a chat exists.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json

import pytest

from email_to_disk.acquire.chat.importer import (
    CHAT_STATE_FILENAME,
    conversation_fingerprint,
    count_repeats,
    messages_from_body,
    opening_messages_from_units,
    owners_by_message_id,
    read_conversation,
    render_segment,
    run_chat_import,
    run_fingerprint_backfill,
    unit_message_id,
    unit_parents,
)
from email_to_disk.acquire.chat.messages import ChatMessage
from email_to_disk.acquire.chat.segmentation import MAX_REPLY_CONTEXT, Segment, segment
from email_to_disk.acquire.chat.telegram import parse_html
from email_to_disk.analysis.context_block import CONTEXT_BEGIN, CONTEXT_END
from email_to_disk.archive import time_frame
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)
from email_to_disk.analysis.threads import build_thread_graph, load_thread_messages

START = datetime(2024, 3, 12, 9, 0)


def page(*bodies: str) -> str:
    return "<html><body>" + "".join(bodies) + "</body></html>"


def message(
    stamp: str,
    sender: str | None,
    text: str,
    *,
    ident: str = "",
    reply_to: str = "",
    media: str = "",
) -> str:
    name = f'<div class="from_name">{sender}</div>' if sender else ""
    reply = (
        f'<div class="reply_to details">In reply to '
        f'<a href="#go_to_{reply_to}" onclick="return GoToMessage(1)">this message</a></div>'
        if reply_to
        else ""
    )
    link = f'<a class="photo_wrap" href="{media}">Photo</a>' if media else ""
    ident_attr = f' id="{ident}"' if ident else ""
    # The offset Berlin had at that wall time, as a phone there writes it: a
    # June stamp saying UTC+01:00 would be an hour off the clock it shows.
    offset = time_frame.offset_text(
        time_frame.read_in(
            datetime.strptime(stamp, "%d.%m.%Y %H:%M:%S"), "Europe/Berlin"
        )
    )
    return (
        f'<div class="message default clearfix"{ident_attr}><div class="body">'
        f'<div class="pull_right date details" title="{stamp} UTC{offset}">x</div>'
        f'{name}{reply}<div class="text">{text}</div>{link}'
        f"</div></div>"
    )


def chat(
    minute: int, sender: str, text: str, *, ident: str = "", reply_to: str = ""
) -> ChatMessage:
    return ChatMessage(
        sent_at=START + timedelta(minutes=minute),
        sender=sender,
        text=text,
        message_id=ident,
        reply_to=reply_to,
    )


# ---------------------------------------------------------------------------
# Reading the edge
# ---------------------------------------------------------------------------


class TestTelegramStatesTheEdge:
    def test_a_message_keeps_its_own_id(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(message("12.03.2024 14:32:11", "Anna", "hallo", ident="message42"))
        )

        assert m.message_id == "message42"

    def test_a_reply_names_the_message_it_answers(self):
        """id: ADR-0005"""
        first, second = parse_html(
            page(
                message(
                    "12.03.2024 14:32:11",
                    "Anna",
                    "Hab ich nicht bestellt",
                    ident="message42",
                ),
                message(
                    "12.03.2024 14:33:02",
                    "Ralf",
                    "Ich auch nicht",
                    ident="message43",
                    reply_to="message42",
                ),
            )
        )

        assert first.reply_to == ""
        assert second.reply_to == first.message_id == "message42"

    def test_the_two_spellings_normalise_to_one_token(self):
        """`id="message42"` and `href="#go_to_message42"` must compare equal;
        comparing equal is the only job this data has.

        id: ADR-0005
        """
        _, second = parse_html(
            page(
                message("12.03.2024 14:32:11", "Anna", "eins", ident="message42"),
                message(
                    "12.03.2024 14:33:02",
                    "Ralf",
                    "zwei",
                    ident="message43",
                    reply_to="message42",
                ),
            )
        )

        assert second.reply_to == "message42"

    def test_the_reply_link_is_not_read_as_an_attachment(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(
                message(
                    "12.03.2024 14:32:11",
                    "Anna",
                    "hallo",
                    ident="message43",
                    reply_to="message42",
                )
            )
        )

        assert m.attachments == ()

    def test_media_beside_a_reply_is_still_an_attachment(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(
                message(
                    "12.03.2024 14:32:11",
                    "Anna",
                    "hallo",
                    ident="message43",
                    reply_to="message42",
                    media="photos/one.jpg",
                )
            )
        )

        assert m.attachments == ("photos/one.jpg",)

    def test_the_reply_label_does_not_leak_into_the_text(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(
                message(
                    "12.03.2024 14:32:11",
                    "Anna",
                    "Ich auch nicht",
                    ident="m2",
                    reply_to="m1",
                )
            )
        )

        assert m.text == "Ich auch nicht"

    def test_a_message_replying_to_itself_is_a_malformed_export_not_an_edge(self):
        """id: ADR-0005"""
        [m] = parse_html(
            page(
                message(
                    "12.03.2024 14:32:11",
                    "Anna",
                    "hallo",
                    ident="message42",
                    reply_to="message42",
                )
            )
        )

        assert m.reply_to == ""

    def test_an_export_without_ids_still_parses(self):
        """id: ADR-0005"""
        [m] = parse_html(page(message("12.03.2024 14:32:11", "Anna", "hallo")))

        assert m.message_id == "" and m.reply_to == ""


class TestWhatsAppStatesNothing:
    def test_a_repeated_line_is_not_turned_into_a_reply(self, tmp_path):
        """The observed block that raised feature 33. Three identical lines and
        a "me neither": readable only against the quote, and the export does not
        have the quote. Inventing the edge would be right here and wrong every
        time someone genuinely agrees by repeating a phrase.

        id: ADR-0005
        """
        directory = tmp_path / "wa"
        directory.mkdir()
        (directory / "_chat.txt").write_text(
            "\n".join(
                [
                    "[21.11.2018, 16:14:00] R: Hab ich nicht bestellt",
                    "[21.11.2018, 16:17:00] N: Hab ich nicht bestellt",
                    "[21.11.2018, 16:17:30] N: Hab ich nicht bestellt",
                    "[21.11.2018, 16:18:00] N: Ich auch nicht",
                ]
            ),
            encoding="utf-8",
        )

        conversation = read_conversation(directory)

        assert conversation is not None
        assert [m.reply_to for m in conversation.messages] == ["", "", "", ""]
        assert conversation.states_replies is False

    def test_a_telegram_conversation_says_it_states_replies(self):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.messages import ChatConversation

        conversation = ChatConversation(
            name="x",
            messages=[
                chat(0, "Anna", "eins", ident="m1"),
                chat(1, "Ralf", "zwei", ident="m2", reply_to="m1"),
            ],
        )

        assert conversation.states_replies is True


# ---------------------------------------------------------------------------
# The burst widens rather than re-segments
# ---------------------------------------------------------------------------


class TestWideningTheBurst:
    def test_a_reply_across_a_silence_pulls_its_target_into_context(self):
        """id: ADR-0005"""
        messages = [
            chat(0, "Anna", "Kannst du die Rechnung schicken?", ident="m1"),
            chat(1, "Anna", "Danke", ident="m2"),
            *[chat(600 + i, "Ralf", f"fuellen {i}", ident=f"f{i}") for i in range(4)],
            chat(640, "Ralf", "Ist raus", ident="m9", reply_to="m1"),
        ]

        parts = segment(messages, timedelta(hours=2), overlap_messages=0)

        assert len(parts) == 2
        assert "m1" in {m.message_id for m in parts[1].context}

    def test_the_boundary_itself_does_not_move(self):
        """A stated edge is a reason to widen the window, never to re-segment:
        moving a boundary would move every unit identity after it.

        id: ADR-0005
        """
        messages = [
            chat(0, "Anna", "eins", ident="m1"),
            *[chat(600 + i, "Ralf", f"fuellen {i}", ident=f"f{i}") for i in range(4)],
            chat(640, "Ralf", "Ist raus", ident="m9", reply_to="m1"),
        ]

        widened = segment(messages, timedelta(hours=2), overlap_messages=0)
        plain = segment([m for m in messages], timedelta(hours=2), overlap_messages=0)

        assert [len(p.messages) for p in widened] == [len(p.messages) for p in plain]
        assert widened[1].message_ids == plain[1].message_ids

    def test_a_target_already_in_the_burst_is_not_duplicated(self):
        """id: ADR-0005"""
        messages = [
            chat(0, "Anna", "eins", ident="m1"),
            chat(1, "Ralf", "zwei", ident="m2", reply_to="m1"),
        ]

        [part] = segment(messages, timedelta(hours=2), overlap_messages=0)

        assert part.context == ()

    def test_pulled_context_is_capped(self):
        """id: ADR-0005"""
        older = [
            chat(i, "Anna", f"alt {i}", ident=f"a{i}")
            for i in range(MAX_REPLY_CONTEXT + 4)
        ]
        answers = [
            chat(600 + i, "Ralf", f"antwort {i}", ident=f"r{i}", reply_to=f"a{i}")
            for i in range(MAX_REPLY_CONTEXT + 4)
        ]

        parts = segment([*older, *answers], timedelta(hours=2), overlap_messages=0)

        assert len(parts[-1].context) <= MAX_REPLY_CONTEXT

    def test_a_target_outside_the_export_widens_nothing(self):
        """id: ADR-0005"""
        messages = [chat(0, "Anna", "eins", ident="m1", reply_to="gone")]

        [part] = segment(messages, timedelta(hours=2), overlap_messages=0)

        assert part.context == ()


# ---------------------------------------------------------------------------
# What the document says
# ---------------------------------------------------------------------------


class TestRendering:
    def test_a_reply_is_marked_with_the_line_it_answers(self):
        """id: ADR-0005"""
        messages = (
            chat(0, "Anna", "Hab ich nicht bestellt", ident="m1"),
            chat(4, "Ralf", "Ich auch nicht", ident="m2", reply_to="m1"),
        )
        by_id = {m.message_id: m for m in messages}

        body = render_segment("Anna", Segment(messages=messages), 1, by_id)

        assert "(reply to 2024-03-12 09:00 Anna)" in body

    def test_the_message_text_stays_a_literal_substring(self):
        """`verify_analysis` checks a quote against this text. Marking the reply
        inside the message would make every quote from a reply unverifiable.

        id: ADR-0005
        """
        messages = (
            chat(0, "Anna", "eins", ident="m1"),
            chat(4, "Ralf", "Ich auch nicht", ident="m2", reply_to="m1"),
        )

        body = render_segment(
            "Anna", Segment(messages=messages), 1, {m.message_id: m for m in messages}
        )

        assert "Ich auch nicht" in body

    def test_a_target_outside_the_export_is_marked_rather_than_dropped(self):
        """id: ADR-0005"""
        messages = (chat(0, "Ralf", "Ich auch nicht", ident="m2", reply_to="gone"),)

        body = render_segment("Anna", Segment(messages=messages), 1, {})

        assert "reply to a message not in this export" in body

    def test_a_unique_quote_names_the_speaker_on_that_line(self):
        """id: ADR-0005"""
        messages = (
            chat(0, "Anna", "Hab ich nicht bestellt", ident="m1"),
            chat(4, "Ralf", "Ich auch nicht", ident="m2", reply_to="m1"),
        )
        body = render_segment(
            "Anna", Segment(messages=messages), 1, {m.message_id: m for m in messages}
        )

        from email_to_disk.acquire.chat.importer import speaker_of_quote

        assert speaker_of_quote(body, "Ich auch nicht") == "Ralf"
        assert speaker_of_quote(body, "Hab ich nicht bestellt") == "Anna"

    def test_a_quote_on_two_lines_names_nobody(self):
        """id: ADR-0005"""
        messages = (
            chat(0, "Anna", "ok", ident="m1"),
            chat(4, "Ralf", "ok", ident="m2"),
        )
        body = render_segment("Anna", Segment(messages=messages), 1, {})

        from email_to_disk.acquire.chat.importer import speaker_of_quote

        assert speaker_of_quote(body, "ok") is None

    def test_a_system_line_is_not_a_person(self):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        body = render_segment(
            "Anna",
            Segment(messages=(chat(0, "", "Anna hat die Gruppe erstellt"),)),
            1,
            {},
        )

        assert speaker_of_quote(body, "Anna hat die Gruppe erstellt") is None

    def test_a_forward_is_marked_in_the_prefix(self):
        """RC2. Who posted it stays the speaker; who wrote it goes beside the
        name, in the prefix, so the text is still a literal substring.

        id: ADR-0005
        """
        forwarded = ChatMessage(
            sent_at=START,
            sender="Bob",
            text="Ich zahle nichts mehr",
            forwarded_from="Carol Example",
        )

        body = render_segment("Bob", Segment(messages=(forwarded,)), 1, {})

        assert (
            body.splitlines()[3]
            == "[2024-03-12 09:00] Bob (forwarded from Carol Example): Ich zahle nichts mehr"
        )

    def test_a_forwarded_line_is_attributed_to_the_forwarder(self):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        body = (
            "[2024-03-12 14:40] Bob (forwarded from Carol Example): Ich zahle nichts mehr\n"
            "[2024-03-12 14:41] Anna (reply to 2024-03-12 14:40 Bob): Seit wann?\n"
        )

        assert speaker_of_quote(body, "Ich zahle nichts mehr") == "Bob"
        assert speaker_of_quote(body, "Seit wann?") == "Anna"

    def test_a_forward_that_is_also_a_reply_keeps_both_markers(self):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        target = chat(0, "Anna", "Was hat sie gesagt?", ident="m1")
        forwarded = ChatMessage(
            sent_at=START + timedelta(minutes=1),
            sender="Bob",
            text="Ich zahle nichts mehr",
            message_id="m2",
            reply_to="m1",
            forwarded_from="Carol Example",
        )
        body = render_segment(
            "Bob", Segment(messages=(target, forwarded)), 1, {"m1": target}
        )

        assert (
            "[2024-03-12 09:01] Bob (forwarded from Carol Example) (reply to 2024-03-12 09:00 Anna): "
            "Ich zahle nichts mehr"
        ) in body
        assert speaker_of_quote(body, "Ich zahle nichts mehr") == "Bob"
        assert [m.sender for m in messages_from_body(body)] == ["Anna", "Bob"]


# ---------------------------------------------------------------------------
# Who said a quote: per message, not per line (RQ5)
# ---------------------------------------------------------------------------


QUOTED_BACK = (
    "[2024-03-01 10:00] Anna: Das Paket bleibt bei mir\n"
    "[2024-03-01 10:05] Bob: Du hast gestern geschrieben:\n"
    "Ich hole es Freitag ab\n"
    "[2024-03-01 10:07] Anna: Ich hole es Freitag ab? Das habe ich nie gesagt\n"
)


class TestSpeakerOfQuote:
    def test_words_both_speakers_wrote_name_nobody(self):
        """RQ5. The continuation line was skipped, so Bob's copy of the words
        did not count and Anna's line made the quote "unique" - and the index
        then replaced the model's "Bob" with "Anna". Parties quoting each
        other is the common case, not the edge.

        id: ADR-0005
        """
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        assert speaker_of_quote(QUOTED_BACK, "Ich hole es Freitag ab") is None

    @pytest.mark.parametrize(
        "quote",
        [
            "Du hast gestern geschrieben:\nIch hole es Freitag ab",
            "Du hast gestern geschrieben: Ich hole es Freitag ab",
            "geschrieben:  Ich hole",
        ],
    )
    def test_a_quote_across_one_messages_lines_is_that_speakers(self, quote):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        assert speaker_of_quote(QUOTED_BACK, quote) == "Bob"

    def test_a_quote_only_one_speaker_wrote_is_theirs(self):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        assert speaker_of_quote(QUOTED_BACK, "Das habe ich nie gesagt") == "Anna"
        assert speaker_of_quote(QUOTED_BACK, "Das Paket bleibt bei mir") == "Anna"

    def test_one_speaker_saying_it_twice_is_still_one_speaker(self):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        body = "[2024-03-01 10:00] Anna: ok\n[2024-03-01 10:01] Bob: gut\n[2024-03-01 10:02] Anna: ok\n"

        assert speaker_of_quote(body, "ok") == "Anna"

    def test_a_quote_across_two_speakers_names_nobody(self):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        body = "[2024-03-01 10:00] Anna: Das Paket\n[2024-03-01 10:01] Bob: bleibt bei mir\n"

        assert speaker_of_quote(body, "Das Paket bleibt bei mir") is None

    def test_a_system_note_holding_the_words_too_is_ambiguous(self):
        """A system note is not a person and is never returned - but the words
        being there as well means the record may have come from it, which is
        not a reason to hand them to the one person who also wrote them.

        id: ADR-0005
        """
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        body = (
            "[2024-03-01 10:00] (system): Anna hat den Gruppennamen geaendert\n"
            "[2024-03-01 10:01] Anna: den Gruppennamen geaendert, ja\n"
        )

        assert speaker_of_quote(body, "den Gruppennamen geaendert") is None

    def test_headers_and_context_markers_belong_to_no_message(self):
        """id: ADR-0005"""
        from email_to_disk.acquire.chat.importer import speaker_of_quote

        earlier = chat(0, "Anna", "Kannst du die Rechnung schicken?", ident="m1")
        answer = chat(600, "Bob", "Ist raus", ident="m2", reply_to="m1")
        body = render_segment(
            "Rechnung",
            Segment(messages=(answer,), context=(earlier,)),
            2,
            {"m1": earlier},
        )

        assert speaker_of_quote(body, "Rechnung") == "Anna"
        assert speaker_of_quote(body, "this segment begins here") is None


class TestAttributionReachesTheIndex:
    """The consequence RQ5 was about: the index replaces the model's actor
    with the export-stated speaker, so a wrong "unique" speaker overwrote a
    right answer."""

    def index_with(self, tmp_path, settings, quote: str, actors: tuple[str, ...]):
        import sqlite3

        from email_to_disk.analysis import store
        from email_to_disk.analysis.schema import (
            SCHEMA_VERSION,
            EmailAnalysis,
            Event,
            EventKind,
            SourceRef,
        )
        from email_to_disk.index.build import build_index
        from email_to_disk.index.schema import index_path

        export = tmp_path / "wa"
        export.mkdir()
        (export / "_chat.txt").write_text(
            "[01.03.24, 10:00:00] Anna: Das Paket bleibt bei mir\n"
            "[01.03.24, 10:05:00] Bob: Du hast gestern geschrieben:\n"
            "Ich hole es Freitag ab\n"
            "[01.03.24, 10:07:00] Anna: Ich hole es Freitag ab? Das habe ich nie gesagt\n",
            encoding="utf-8",
        )
        run_chat_import(settings, export)
        [unit] = ArchiveStorage(tmp_path / "box").list_unit_dirs()
        assert quote in (unit / BODY_FILENAME).read_text(encoding="utf-8")
        store.save(
            unit,
            EmailAnalysis(
                schema_version=SCHEMA_VERSION,
                message_uid="c1",
                sent_at="2024-03-01T10:00:00",
                subject="wa",
                language="German",
                participants=(),
                gist="a gist",
                events=(
                    Event(
                        date="2024-03-08",
                        precision="day",
                        kind=EventKind.STATEMENT,
                        subtype="",
                        description="someone said they would collect the parcel",
                        actors=actors,
                        source=SourceRef(file=BODY_FILENAME, quote=quote),
                        confidence=0.9,
                    ),
                ),
                action_items=(),
                model="m",
                generated_at="2024-06-01T00:00:00+00:00",
            ),
        )
        build_index(ArchiveStorage(tmp_path / "box"))
        conn = sqlite3.connect(index_path(tmp_path / "box"))
        return [row[0] for row in conn.execute("SELECT actor FROM event_actors")]

    def test_the_models_actor_is_kept_when_both_speakers_wrote_the_quote(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        assert self.index_with(
            tmp_path, settings, "Ich hole es Freitag ab", ("Bob",)
        ) == ["Bob"]

    def test_the_speaker_replaces_the_model_when_only_one_wrote_it(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        actors = self.index_with(
            tmp_path,
            settings,
            "Du hast gestern geschrieben:\nIch hole es Freitag ab",
            ("Anna",),
        )

        assert actors == ["Bob"]

    def test_pulled_context_is_inside_the_marked_block(self):
        """id: ADR-0005"""
        target = chat(0, "Anna", "Kannst du die Rechnung schicken?", ident="m1")
        answer = chat(600, "Ralf", "Ist raus", ident="m2", reply_to="m1")
        part = Segment(messages=(answer,), context=(target,))

        body = render_segment("Anna", part, 2, {"m1": target, "m2": answer})
        block = body.split(CONTEXT_BEGIN)[1].split(CONTEXT_END)[0]

        assert "Rechnung" in block

    def test_a_conversation_without_ids_renders_exactly_as_before(self):
        """WhatsApp bodies must not move: every one of them would otherwise be
        re-imported as a second unit for no gain.

        id: ADR-0005
        """
        messages = (
            ChatMessage(sent_at=START, sender="Anna", text="eins"),
            ChatMessage(
                sent_at=START + timedelta(minutes=1), sender="Ralf", text="zwei"
            ),
        )

        body = render_segment("Anna", Segment(messages=messages), 1, {})

        assert body.splitlines()[3] == "[2024-03-12 09:00] Anna: eins"


# ---------------------------------------------------------------------------
# Lifting the edge to the unit
# ---------------------------------------------------------------------------


class TestUnitLevelEdges:
    def test_a_unit_id_is_namespaced_and_anchored_on_a_stated_id(self):
        """id: ADR-0005"""
        part = Segment(
            messages=(
                chat(0, "Anna", "eins", ident="m1"),
                chat(1, "Ralf", "zwei", ident="m2"),
            )
        )

        assert unit_message_id("Anna", part).startswith("chat:")
        assert unit_message_id("Anna", part).endswith(":m1")

    def test_a_segment_with_no_stated_id_gets_no_unit_id(self):
        """id: ADR-0005"""
        part = Segment(
            messages=(ChatMessage(sent_at=START, sender="Anna", text="eins"),)
        )

        assert unit_message_id("Anna", part) == ""

    def test_two_conversations_do_not_share_a_unit_id(self):
        """id: ADR-0005"""
        part = Segment(messages=(chat(0, "Anna", "eins", ident="m1"),))

        assert unit_message_id("Anna", part) != unit_message_id("Ralf", part)

    def test_a_reply_inside_one_burst_does_not_make_it_its_own_parent(self):
        """id: ADR-0005"""
        part = Segment(
            messages=(
                chat(0, "Anna", "eins", ident="m1"),
                chat(1, "Ralf", "zwei", ident="m2", reply_to="m1"),
            )
        )
        owners = owners_by_message_id("Anna", [part])
        unit_id = unit_message_id("Anna", part)
        edges = [{"from": "m2", "to": "m1", "to_unit": owners["m1"]}]

        assert unit_parents(unit_id, edges) == []

    def test_an_edge_between_bursts_becomes_a_parent(self):
        """id: ADR-0005"""
        first = Segment(messages=(chat(0, "Anna", "eins", ident="m1"),))
        second = Segment(
            messages=(chat(600, "Ralf", "zwei", ident="m2", reply_to="m1"),)
        )
        owners = owners_by_message_id("Anna", [first, second])
        edges = [{"from": "m2", "to": "m1", "to_unit": owners["m1"]}]

        assert unit_parents(unit_message_id("Anna", second), edges) == [
            unit_message_id("Anna", first)
        ]


class TestRepeatedLines:
    def test_a_double_send_is_counted(self):
        """id: ADR-0005"""
        part = Segment(
            messages=(
                chat(0, "N", "Hab ich nicht bestellt", ident="m1"),
                chat(0, "N", "Hab ich nicht bestellt", ident="m2"),
            )
        )

        assert count_repeats(part) == 1

    def test_the_same_words_from_two_people_is_agreement_not_a_repeat(self):
        """id: ADR-0005"""
        part = Segment(
            messages=(
                chat(0, "R", "Hab ich nicht bestellt", ident="m1"),
                chat(3, "N", "Hab ich nicht bestellt", ident="m2"),
            )
        )

        assert count_repeats(part) == 0

    def test_the_same_words_much_later_is_not_a_repeat(self):
        """id: ADR-0005"""
        part = Segment(
            messages=(chat(0, "N", "ok", ident="m1"), chat(90, "N", "ok", ident="m2"))
        )

        assert count_repeats(part) == 0


# ---------------------------------------------------------------------------
# End to end: the edge reaches the reply graph mail already uses
# ---------------------------------------------------------------------------


def telegram_export(directory, *, reply=True):
    directory.mkdir(parents=True, exist_ok=True)
    bodies = [
        message(
            "12.03.2024 09:00:00",
            "Anna",
            "Kannst du die Rechnung schicken?",
            ident="message1",
        ),
        message("12.03.2024 09:02:00", "Anna", "Danke", ident="message2"),
        message(
            "14.03.2024 11:00:00",
            "Ralf",
            "Ist raus",
            ident="message3",
            reply_to="message1" if reply else "",
        ),
    ]
    (directory / "messages.html").write_text(page(*bodies), encoding="utf-8")
    return directory


def other_telegram_export(directory):
    """A different conversation, unpacked into a folder of the same name.

    The collision the guard exists for: `read_conversation` names a
    conversation after its folder, and a second export unzipped into the
    working directory used for the first arrives under a name the archive
    already knows. Different speakers, different subject, same folder.
    """
    directory.mkdir(parents=True, exist_ok=True)
    bodies = [
        message(
            "04.06.2024 08:15:00", "Bea", "Die Miete ist ueberwiesen", ident="message1"
        ),
        message("04.06.2024 08:16:00", "Bea", "Beleg kommt gleich", ident="message2"),
        message(
            "06.06.2024 10:30:00",
            "Timo",
            "Angekommen",
            ident="message3",
            reply_to="message1",
        ),
    ]
    (directory / "messages.html").write_text(page(*bodies), encoding="utf-8")
    return directory


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "box")


class TestImport:
    def test_the_metadata_carries_both_shapes_of_the_edge(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg"))
        storage = ArchiveStorage(tmp_path / "box")
        units = sorted(storage.list_unit_dirs())
        second = json.loads((units[-1] / UNIT_METADATA_FILENAME).read_text())

        assert second["reply_edges"] == [
            {"from": "message3", "to": "message1", "to_unit": second["in_reply_to"][0]}
        ]
        assert second["message_id"].startswith("chat:")

    def test_the_answer_becomes_a_child_of_the_burst_it_answers(
        self, tmp_path, settings
    ):
        """The point of the whole feature: chat joins feature 18's reply graph
        with no change to `threads.py` at all.

        id: ADR-0005
        """
        run_chat_import(settings, telegram_export(tmp_path / "tg"))
        storage = ArchiveStorage(tmp_path / "box")

        graph = build_thread_graph(load_thread_messages(storage))
        edges = [k for k, link in graph.parents.items() if link.parent_key]

        assert len(edges) == 1
        assert graph.parents[edges[0]].present is True

    def test_without_a_stated_edge_there_is_no_edge(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg", reply=False))
        storage = ArchiveStorage(tmp_path / "box")

        graph = build_thread_graph(load_thread_messages(storage))

        assert [k for k, link in graph.parents.items() if link.parent_key] == []

    def test_the_report_says_what_the_format_could_state(
        self, tmp_path, settings, capsys
    ):
        """id: ADR-0005"""
        report = run_chat_import(settings, telegram_export(tmp_path / "tg"))

        assert report.reply_edges == 1
        assert report.reply_edges_across_segments == 1
        assert "stated reply edge" in capsys.readouterr().out

    def test_a_format_that_cannot_state_replies_says_so(
        self, tmp_path, settings, capsys
    ):
        """id: ADR-0005"""
        directory = tmp_path / "wa"
        directory.mkdir()
        (directory / "_chat.txt").write_text(
            "[21.11.2018, 16:14:00] R: eins\n[21.11.2018, 16:15:00] N: zwei\n",
            encoding="utf-8",
        )

        run_chat_import(settings, directory)

        assert (
            "does not record which message a reply answers" in capsys.readouterr().out
        )


class TestRefreshBackfillsMetadata:
    """Bug 57: a burst is given its `message_id` only when its rendering changes.

    The target of a cross-segment reply usually contains no reply itself, so its
    body does not change, so it was skipped - and every edge pointing at it
    dangled. Measured on the owner's archive: 3 cross-segment edges, 3 dangling,
    **0** reply edges in the graph.
    """

    def strip_reply_fields(self, root):
        """What a chat unit imported before feature 33 looks like on disk."""
        for unit_dir in ArchiveStorage(root).list_unit_dirs():
            path = unit_dir / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            for key in ("message_id", "in_reply_to", "reply_edges"):
                data.pop(key, None)
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def test_an_unchanged_burst_gains_its_message_id(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg"))
        self.strip_reply_fields(tmp_path / "box")

        report = run_chat_import(
            settings, telegram_export(tmp_path / "tg"), refresh=True
        )

        assert report.metadata_refreshed == 2
        first = json.loads(
            (
                sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())[0]
                / UNIT_METADATA_FILENAME
            ).read_text()
        )
        assert first["message_id"].endswith(":message1")

    def test_and_the_edge_then_resolves_instead_of_dangling(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg"))
        self.strip_reply_fields(tmp_path / "box")
        storage = ArchiveStorage(tmp_path / "box")
        before = build_thread_graph(load_thread_messages(storage))
        assert [k for k, link in before.parents.items() if link.parent_key] == []

        run_chat_import(settings, telegram_export(tmp_path / "tg"), refresh=True)

        after = build_thread_graph(load_thread_messages(storage))
        assert len([k for k, link in after.parents.items() if link.parent_key]) == 1

    def test_a_metadata_refresh_does_not_touch_the_body(self, tmp_path, settings):
        """The whole point of separating the two: `unit_metadata.json` is not a
        source `--redo-changed-sources` reads, so this costs no inference.

        id: ADR-0005
        """
        run_chat_import(settings, telegram_export(tmp_path / "tg"))
        self.strip_reply_fields(tmp_path / "box")
        unit = sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())[0]
        before = (
            (unit / BODY_FILENAME).read_bytes(),
            (unit / BODY_FILENAME).stat().st_mtime_ns,
        )

        run_chat_import(settings, telegram_export(tmp_path / "tg"), refresh=True)

        assert (
            (unit / BODY_FILENAME).read_bytes(),
            (unit / BODY_FILENAME).stat().st_mtime_ns,
        ) == before

    def test_a_metadata_refresh_keeps_the_documents_already_there(
        self, tmp_path, settings
    ):
        """Regenerating the list from a segment that copied nothing would drop
        every attachment the first import brought in.

        id: ADR-0005
        """
        run_chat_import(settings, telegram_export(tmp_path / "tg"))
        unit = sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())[0]
        path = unit / UNIT_METADATA_FILENAME
        data = json.loads(path.read_text())
        data["documents"] = [BODY_FILENAME, "photos/one.jpg"]
        data.pop("message_id")
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        run_chat_import(settings, telegram_export(tmp_path / "tg"), refresh=True)

        assert json.loads(path.read_text())["documents"] == [
            BODY_FILENAME,
            "photos/one.jpg",
        ]

    def test_a_refresh_over_an_up_to_date_archive_writes_nothing(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg"))

        report = run_chat_import(
            settings, telegram_export(tmp_path / "tg"), refresh=True
        )

        assert report.metadata_refreshed == 0 and report.refreshed == 0
        assert report.already_present == 2

    def test_the_counts_describe_the_export_even_when_nothing_is_written(
        self, tmp_path, settings
    ):
        """A re-import that writes nothing still reports what the format stated.

        id: ADR-0005
        """
        run_chat_import(settings, telegram_export(tmp_path / "tg"))

        report = run_chat_import(settings, telegram_export(tmp_path / "tg"))

        assert report.imported == 0 and report.reply_edges == 1


class TestRefresh:
    def test_by_default_a_changed_rendering_is_counted_not_copied(
        self, tmp_path, settings, capsys
    ):
        """RC6. This test used to pin the duplicate: the body was the identity,
        so a burst whose rendering changed was imported a second time. A burst
        is now found by where it begins, and a plain import leaves a changed
        one alone and says that --refresh is what rewrites it.

        id: ADR-0005
        """
        run_chat_import(settings, telegram_export(tmp_path / "tg", reply=False))
        before = sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())
        bodies = [(unit / BODY_FILENAME).read_bytes() for unit in before]

        report = run_chat_import(settings, telegram_export(tmp_path / "tg", reply=True))

        after = sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())
        assert after == before
        assert [(unit / BODY_FILENAME).read_bytes() for unit in after] == bodies
        assert (report.imported, report.changed, report.already_present) == (0, 1, 1)
        assert "--refresh' rewrites them in place" in capsys.readouterr().out

    def test_refresh_rewrites_the_burst_in_place(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg", reply=False))
        before = sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())

        report = run_chat_import(
            settings, telegram_export(tmp_path / "tg", reply=True), refresh=True
        )
        after = sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())

        assert before == after
        assert report.refreshed == 1 and report.imported == 0
        assert "(reply to" in (after[-1] / BODY_FILENAME).read_text()

    def test_refresh_leaves_an_unchanged_burst_alone(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg"))

        report = run_chat_import(
            settings, telegram_export(tmp_path / "tg"), refresh=True
        )

        assert report.refreshed == 0 and report.already_present == 2

    def test_refresh_does_not_delete_an_analysis(self, tmp_path, settings):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg", reply=False))
        unit = sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())[-1]
        (unit / "analysis.json").write_text('{"kept": true}', encoding="utf-8")

        run_chat_import(
            settings, telegram_export(tmp_path / "tg", reply=True), refresh=True
        )

        assert json.loads((unit / "analysis.json").read_text()) == {"kept": True}

    # -- which conversation is being overwritten ---------------------------

    def bodies(self, tmp_path):
        return {
            unit.name: (unit / BODY_FILENAME).read_text()
            for unit in ArchiveStorage(tmp_path / "box").list_unit_dirs()
        }

    def test_a_first_import_records_which_conversation_a_unit_holds(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        run_chat_import(settings, telegram_export(tmp_path / "tg"))

        for unit in ArchiveStorage(tmp_path / "box").list_unit_dirs():
            metadata = json.loads((unit / UNIT_METADATA_FILENAME).read_text())
            assert metadata["conversation_fingerprint"] == conversation_fingerprint(
                read_conversation(tmp_path / "tg").messages
            )

    def test_the_fingerprint_ignores_the_rendering_it_exists_to_let_change(self):
        """If this fails, --refresh can no longer add reply markers: the
        fingerprint would differ from the one stored before they existed.

        id: ADR-0005
        """
        plain = [
            chat(0, "Anna", "eins", ident="m1"),
            chat(4, "Ralf", "zwei", ident="m2"),
        ]
        with_edge = [plain[0], chat(4, "Ralf", "zwei", ident="m2", reply_to="m1")]

        assert conversation_fingerprint(plain) == conversation_fingerprint(with_edge)

    def test_refresh_refuses_a_different_conversation_under_the_same_name(
        self, tmp_path, settings, capsys
    ):
        """A1-chat. Two exports unzipped into one working folder share a name,
        and --refresh keeps the analysis while replacing the body - so without
        this the archive holds Bea's text under Anna's analysis.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        units = sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs())
        (units[-1] / "analysis.json").write_text('{"about": "Anna"}', encoding="utf-8")
        before = self.bodies(tmp_path)
        other_telegram_export(export)

        report = run_chat_import(settings, export, refresh=True)

        assert sorted(ArchiveStorage(tmp_path / "box").list_unit_dirs()) == units
        assert self.bodies(tmp_path) == before
        assert json.loads((units[-1] / "analysis.json").read_text()) == {
            "about": "Anna"
        }
        assert report.imported == 0 and report.refreshed == 0
        assert report.metadata_refreshed == 0 and report.refresh_refused == 2
        assert "Refusing --refresh" in capsys.readouterr().out

    def test_a_refused_refresh_leaves_the_frozen_threshold_alone(
        self, tmp_path, settings
    ):
        """The threshold is keyed on the same basename, so re-freezing it here
        would segment the intruder's messages by the resident's silences.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        state_path = tmp_path / "box" / CHAT_STATE_FILENAME
        before = json.loads(state_path.read_text())
        other_telegram_export(export)

        run_chat_import(settings, export, refresh=True)

        assert json.loads(state_path.read_text()) == before

    def test_refresh_fails_closed_when_the_archive_states_no_conversation(
        self, tmp_path, settings, capsys
    ):
        """An archive written before the field existed can now prove sameness
        via reconstruction: same export + missing fingerprints succeeds,
        stamps fingerprints, and may refresh metadata.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg", reply=False)
        run_chat_import(settings, export)
        for unit in ArchiveStorage(tmp_path / "box").list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        state_path = tmp_path / "box" / CHAT_STATE_FILENAME
        state = json.loads(state_path.read_text())
        state["tg"].pop("conversation_fingerprint")
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

        report = run_chat_import(
            settings, telegram_export(tmp_path / "tg", reply=False), refresh=True
        )

        assert report.refresh_refused == 0
        for unit in ArchiveStorage(tmp_path / "box").list_unit_dirs():
            data = json.loads((unit / UNIT_METADATA_FILENAME).read_text())
            assert data["conversation_fingerprint"] == conversation_fingerprint(
                read_conversation(export).messages
            )

    def test_a_colliding_export_without_refresh_still_makes_new_units(
        self, tmp_path, settings
    ):
        """The guard is about overwriting, not about importing: identity is the
        body digest, so a second conversation is simply added.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        other_telegram_export(export)

        report = run_chat_import(settings, export)

        assert report.imported == 2 and report.refresh_refused == 0
        assert len(ArchiveStorage(tmp_path / "box").list_unit_dirs()) == 4


# ---------------------------------------------------------------------------
# Fingerprint backfill and reconstruction
# ---------------------------------------------------------------------------


class TestFingerprintBackfill:
    """Tests for the metadata-only fingerprint backfill and the
    reconstruction-as-proof refresh guard."""

    def test_fingerprint_equal_across_seconds(self):
        """Two messages differing only in seconds fingerprint equal.

        id: ADR-0005
        """
        m1 = ChatMessage(
            sent_at=datetime(2024, 3, 12, 9, 0, 11), sender="Anna", text="hallo"
        )
        m2 = ChatMessage(
            sent_at=datetime(2024, 3, 12, 9, 0, 59), sender="Anna", text="hallo"
        )
        msgs_a = [
            m1,
            ChatMessage(
                sent_at=datetime(2024, 3, 12, 9, 1, 0), sender="Ralf", text="hi"
            ),
        ]
        msgs_b = [
            m2,
            ChatMessage(
                sent_at=datetime(2024, 3, 12, 9, 1, 30), sender="Ralf", text="hi"
            ),
        ]

        assert conversation_fingerprint(msgs_a) == conversation_fingerprint(msgs_b)

    def test_messages_from_body_round_trips_fingerprint(self, tmp_path, settings):
        """Parsing a rendered body back and fingerprinting agrees with the
        conversation's original fingerprint.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        conversation = read_conversation(export)
        expected_fp = conversation_fingerprint(conversation.messages)

        storage = ArchiveStorage(tmp_path / "box")
        units = sorted(storage.list_unit_dirs())
        all_messages: list[ChatMessage] = []
        for unit in units:
            body = (unit / BODY_FILENAME).read_text(encoding="utf-8")
            all_messages.extend(messages_from_body(body))

        assert conversation_fingerprint(all_messages) == expected_fp

    def test_context_block_messages_not_in_messages_from_body(self):
        """Messages inside the context block are not returned.

        id: ADR-0005
        """
        body = (
            "# Conversation\n"
            "# Segment 2 of 3: 2024-03-14 11:00 to 2024-03-14 12:00\n"
            "\n"
            f"{CONTEXT_BEGIN}\n"
            "[2024-03-12 09:00] Anna: earlier message\n"
            f"{CONTEXT_END}\n"
            "[2024-03-14 11:00] Ralf: actual message\n"
        )

        messages = messages_from_body(body)

        assert len(messages) == 1
        assert messages[0].sender == "Ralf"
        assert messages[0].text == "actual message"

    def test_reply_markers_stripped_system_mapped(self):
        """Reply markers are removed; (system) maps to empty sender.

        id: ADR-0005
        """
        body = (
            "# Test\n"
            "# Segment 1 of 1: 2024-03-12 09:00 to 2024-03-12 09:05\n"
            "\n"
            "[2024-03-12 09:00] Anna (reply to 2024-03-12 08:50 Ralf): danke\n"
            "[2024-03-12 09:01] (system): joined\n"
            "[2024-03-12 09:02] Ralf (reply to a message not in this export): ok\n"
        )

        messages = messages_from_body(body)

        assert len(messages) == 3
        assert messages[0].sender == "Anna"
        assert messages[0].text == "danke"
        assert messages[1].sender == ""
        assert messages[1].text == "joined"
        assert messages[2].sender == "Ralf"
        assert messages[2].text == "ok"

    def test_multiline_text_recovered(self):
        """Continuation lines (WhatsApp multi-line) are joined with newlines.

        id: ADR-0005
        """
        body = (
            "# Chat\n"
            "# Segment 1 of 1: 2024-03-12 09:00 to 2024-03-12 09:01\n"
            "\n"
            "[2024-03-12 09:00] Anna: first line\n"
            "second line\n"
            "\n"
            "fourth line after blank\n"
            "[2024-03-12 09:01] Ralf: single\n"
        )

        messages = messages_from_body(body)

        assert len(messages) == 2
        assert messages[0].text == "first line\nsecond line\n\nfourth line after blank"
        assert messages[1].text == "single"

    def test_backfill_stamps_missing_fingerprints(self, tmp_path, settings):
        """Backfill writes fingerprint into units that lack it.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        for unit in storage.list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        report = run_fingerprint_backfill(settings)

        expected = conversation_fingerprint(read_conversation(export).messages)
        assert report.stamped == 2
        for unit in storage.list_unit_dirs():
            data = json.loads((unit / UNIT_METADATA_FILENAME).read_text())
            assert data["conversation_fingerprint"] == expected

    def test_backfill_leaves_body_and_analysis_identical(self, tmp_path, settings):
        """Backfill does not touch message_body.txt or analysis.json.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        unit = sorted(storage.list_unit_dirs())[0]
        (unit / "analysis.json").write_text('{"kept": true}', encoding="utf-8")
        body_before = (unit / BODY_FILENAME).read_bytes()
        path = unit / UNIT_METADATA_FILENAME
        data = json.loads(path.read_text())
        data.pop("conversation_fingerprint")
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        run_fingerprint_backfill(settings)

        assert (unit / BODY_FILENAME).read_bytes() == body_before
        assert json.loads((unit / "analysis.json").read_text()) == {"kept": True}

    def test_backfill_idempotent(self, tmp_path, settings):
        """Second backfill run stamps 0.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        for unit in storage.list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        run_fingerprint_backfill(settings)
        report = run_fingerprint_backfill(settings)

        assert report.stamped == 0
        assert report.already_had == 2

    def test_backfill_dry_run_writes_nothing(self, tmp_path, settings):
        """Dry run prints counts but touches no files.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        for unit in storage.list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        report = run_fingerprint_backfill(settings, dry_run=True)

        assert report.stamped == 2
        for unit in storage.list_unit_dirs():
            data = json.loads((unit / UNIT_METADATA_FILENAME).read_text())
            assert "conversation_fingerprint" not in data

    def test_backfill_refuses_collision(self, tmp_path, settings):
        """Two units claiming the same segment index → collision → refused.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        units = sorted(storage.list_unit_dirs())
        # Make both units claim segment 1
        for unit in units:
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data["segment"] = 1
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        report = run_fingerprint_backfill(settings)

        assert report.refused_collision > 0
        assert report.stamped == 0

    def test_backfill_refuses_disagreement(self, tmp_path, settings):
        """A stored non-empty fingerprint that disagrees with reconstruction.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        units = sorted(storage.list_unit_dirs())
        # Set one unit's fingerprint to something wrong, leave the other empty
        path = units[0] / UNIT_METADATA_FILENAME
        data = json.loads(path.read_text())
        data["conversation_fingerprint"] = "sha256:bogus_not_real"
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        path2 = units[1] / UNIT_METADATA_FILENAME
        data2 = json.loads(path2.read_text())
        data2.pop("conversation_fingerprint")
        path2.write_text(json.dumps(data2, indent=2), encoding="utf-8")

        report = run_fingerprint_backfill(settings)

        assert report.refused_disagreement == 2
        assert report.stamped == 0

    def test_backfill_does_not_create_chat_state_entry(self, tmp_path, settings):
        """Backfill never creates a new chat_state.json entry; only fills an
        existing one that is missing the fingerprint.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        state_path = tmp_path / "box" / CHAT_STATE_FILENAME
        # Remove the state entry entirely
        state_path.write_text("{}", encoding="utf-8")
        for unit in storage.list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        run_fingerprint_backfill(settings)

        state = json.loads(state_path.read_text())
        assert "tg" not in state

    def test_backfill_fills_existing_state_entry_fingerprint(self, tmp_path, settings):
        """When a state entry exists without fingerprint, backfill fills it.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        state_path = tmp_path / "box" / CHAT_STATE_FILENAME
        state = json.loads(state_path.read_text())
        state["tg"].pop("conversation_fingerprint")
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        for unit in storage.list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        run_fingerprint_backfill(settings)

        state = json.loads(state_path.read_text())
        assert state["tg"]["conversation_fingerprint"] != ""

    def test_refresh_of_pre_fingerprint_archive_different_conversation_refuses(
        self, tmp_path, settings, capsys
    ):
        """A different conversation under the same folder name still refuses.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        for unit in ArchiveStorage(tmp_path / "box").list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        state_path = tmp_path / "box" / CHAT_STATE_FILENAME
        state = json.loads(state_path.read_text())
        state["tg"].pop("conversation_fingerprint")
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        before_bodies = {
            unit.name: (unit / BODY_FILENAME).read_text()
            for unit in ArchiveStorage(tmp_path / "box").list_unit_dirs()
        }

        other_telegram_export(tmp_path / "tg")
        report = run_chat_import(settings, tmp_path / "tg", refresh=True)

        assert report.refresh_refused == 2 and report.refreshed == 0
        after_bodies = {
            unit.name: (unit / BODY_FILENAME).read_text()
            for unit in ArchiveStorage(tmp_path / "box").list_unit_dirs()
        }
        assert before_bodies == after_bodies

    def test_refresh_of_pre_fingerprint_archive_same_export_proceeds(
        self, tmp_path, settings
    ):
        """Same export + missing fingerprints: reconstruction matches → refresh proceeds.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg", reply=False)
        run_chat_import(settings, export)
        for unit in ArchiveStorage(tmp_path / "box").list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        state_path = tmp_path / "box" / CHAT_STATE_FILENAME
        state = json.loads(state_path.read_text())
        state["tg"].pop("conversation_fingerprint")
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

        report = run_chat_import(
            settings, telegram_export(tmp_path / "tg", reply=True), refresh=True
        )

        assert report.refresh_refused == 0
        # The body with reply markers is now different, so refreshed > 0
        assert report.refreshed >= 1

    def test_unreadable_body_no_fingerprint_refresh_refuses(
        self, tmp_path, settings, capsys
    ):
        """Unreadable/empty body + no fingerprint: --refresh still refuses.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        units = sorted(storage.list_unit_dirs())
        for unit in units:
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        state_path = tmp_path / "box" / CHAT_STATE_FILENAME
        state = json.loads(state_path.read_text())
        state["tg"].pop("conversation_fingerprint")
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        # Make the first segment's body empty/unreadable
        (units[0] / BODY_FILENAME).write_text("", encoding="utf-8")

        report = run_chat_import(
            settings, telegram_export(tmp_path / "tg"), refresh=True
        )

        assert report.refresh_refused == 2

    def test_a_hash_heading_in_the_text_is_not_dropped_as_a_header(self):
        """A continuation line starting with '#' is message text. Skipping it
        would stamp a fingerprint that a later export would not match.

        id: ADR-0005
        """
        body = (
            "# Chat\n"
            "# Segment 1 of 1: 2024-03-12 09:00 to 2024-03-12 09:00\n"
            "\n"
            "[2024-03-12 09:00] Anna: see below\n"
            "# heading in the paste\n"
        )

        [message] = messages_from_body(body)

        assert message.text == "see below\n# heading in the paste"

    def test_a_gap_in_segment_numbers_is_unreadable_not_a_partial_opening(
        self, tmp_path, settings
    ):
        """Segments 1 and 3 with 2 missing: concatenating them would invent an
        opening the export never had, and --refresh would then disagree.

        id: ADR-0005
        """
        export = telegram_export(tmp_path / "tg")
        run_chat_import(settings, export)
        storage = ArchiveStorage(tmp_path / "box")
        for unit in storage.list_unit_dirs():
            path = unit / UNIT_METADATA_FILENAME
            data = json.loads(path.read_text())
            if data["segment"] == 2:
                data["segment"] = 3
            data.pop("conversation_fingerprint")
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")

        dirs = {}
        for unit in storage.list_unit_dirs():
            data = json.loads((unit / UNIT_METADATA_FILENAME).read_text())
            dirs[data["segment"]] = unit

        assert opening_messages_from_units(dirs) is None
        report = run_fingerprint_backfill(settings)
        assert report.refused_unreadable == 2
        assert report.stamped == 0
