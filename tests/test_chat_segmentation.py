"""Where one analysis unit of a conversation ends (feature 13).

This is the feature, not the parsers. Every test here pins one of the three
things that decide a boundary - silence, size, span - or the property that makes
the whole scheme survive a second import: the threshold is the caller's to
freeze, and nothing here recomputes it.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from email_to_disk.acquire.chat.messages import ChatMessage
from email_to_disk.acquire.chat.segmentation import (
    DEFAULT_THRESHOLD,
    MAX_THRESHOLD,
    MIN_THRESHOLD,
    adaptive_threshold,
    segment,
)

START = datetime(2024, 3, 12, 9, 0, 0)


def chat(*offsets_minutes: float, text: str = "nachricht") -> list[ChatMessage]:
    return [
        ChatMessage(sent_at=START + timedelta(minutes=m), sender="Anna", text=text)
        for m in offsets_minutes
    ]


class TestSilenceIsTheBoundary:
    def test_messages_close_together_are_one_unit(self):
        """id: ADR-0005"""
        segments = segment(chat(0, 1, 2, 3), timedelta(hours=1))

        assert len(segments) == 1
        assert len(segments[0].messages) == 4

    def test_a_gap_at_the_threshold_starts_a_new_unit(self):
        """id: ADR-0005"""
        segments = segment(chat(0, 1, 61), timedelta(hours=1))

        assert [len(s.messages) for s in segments] == [2, 1]

    def test_a_gap_below_the_threshold_does_not(self):
        """id: ADR-0005"""
        segments = segment(chat(0, 1, 59), timedelta(hours=1))

        assert len(segments) == 1

    def test_midnight_is_not_a_boundary(self):
        """The whole objection to per-day segmentation: a conversation that runs
        past midnight is one conversation.

        id: ADR-0005
        """
        late = [
            ChatMessage(sent_at=datetime(2024, 3, 12, 23, 58), sender="A", text="x"),
            ChatMessage(sent_at=datetime(2024, 3, 13, 0, 3), sender="B", text="y"),
        ]

        assert len(segment(late, timedelta(hours=1))) == 1


class TestTheCaps:
    def test_a_very_busy_stretch_is_split_by_size(self):
        """One dense day must not produce a unit whose text fits no chunk
        budget, however continuously it was typed.

        id: ADR-0005
        """
        busy = chat(*range(40), text="x" * 500)

        segments = segment(busy, timedelta(hours=6), max_chars=4000)

        assert len(segments) > 1
        assert all(sum(len(m.text) for m in s.messages) <= 4500 for s in segments)

    def test_a_slow_trickle_is_split_by_span(self):
        """Under the threshold the whole way, so only the span cap can end it.

        id: ADR-0005
        """
        trickle = chat(*[i * 60 * 20 for i in range(8)])  # one message every 20h

        segments = segment(trickle, timedelta(hours=24), max_span=timedelta(days=3))

        assert len(segments) > 1

    def test_a_cap_still_produces_ordinary_units(self):
        """id: ADR-0005"""
        segments = segment(
            chat(*range(20), text="x" * 500), timedelta(hours=6), max_chars=2000
        )

        assert all(s.messages for s in segments)
        assert sum(len(s.messages) for s in segments) == 20


class TestOverlap:
    def test_a_unit_carries_the_tail_of_the_one_before(self):
        """For the reference that points backwards - "wie besprochen", answering
        a question asked yesterday.

        id: ADR-0005
        """
        segments = segment(chat(0, 1, 2, 300), timedelta(hours=1), overlap_messages=2)

        assert len(segments) == 2
        assert len(segments[1].context) == 2
        assert segments[1].context[-1] is segments[0].messages[-1]

    def test_the_first_unit_has_nothing_before_it(self):
        """id: ADR-0005"""
        segments = segment(chat(0, 1), timedelta(hours=1), overlap_messages=2)

        assert segments[0].context == ()

    def test_overlap_can_be_turned_off(self):
        """id: ADR-0005"""
        segments = segment(chat(0, 300), timedelta(hours=1), overlap_messages=0)

        assert segments[1].context == ()

    def test_context_is_not_counted_as_part_of_the_unit(self):
        """It is there to be read, not to be extracted from twice.

        id: ADR-0005
        """
        segments = segment(chat(0, 1, 2, 300), timedelta(hours=1), overlap_messages=2)

        assert len(segments[1].messages) == 1


class TestTheAdaptiveThreshold:
    def test_a_short_conversation_gets_the_default(self):
        """Three numbers are not a distribution, and a threshold derived from
        them would be a measurement in name only.

        id: ADR-0005
        """
        assert adaptive_threshold(chat(0, 5, 10)) == DEFAULT_THRESHOLD

    def test_a_chatty_conversation_gets_a_short_threshold(self):
        """A group that talks all day and a contact messaged twice a month have
        different natural silences; one constant is wrong for one of them.

        id: ADR-0005
        """
        chatty = chat(*[i * 2 for i in range(60)])

        assert adaptive_threshold(chatty) < DEFAULT_THRESHOLD

    def test_a_sparse_conversation_gets_a_longer_one(self):
        """id: ADR-0005"""
        sparse = chat(*[i * 60 * 30 for i in range(40)])  # every 30 hours

        assert adaptive_threshold(sparse) > DEFAULT_THRESHOLD

    def test_the_threshold_is_always_clamped_into_a_usable_range(self):
        """id: ADR-0005"""
        instant = chat(*[i * 0.01 for i in range(60)])
        glacial = chat(*[i * 60 * 24 * 30 for i in range(40)])

        assert adaptive_threshold(instant) >= MIN_THRESHOLD
        assert adaptive_threshold(glacial) <= MAX_THRESHOLD


def test_an_empty_conversation_produces_no_units():
    """id: ADR-0005"""
    assert segment([], DEFAULT_THRESHOLD) == []
