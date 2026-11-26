"""What makes two exported folders the same message (feature 5).

The two failure directions are not symmetric, and every test here turns on
that. Under-merging costs a duplicate `dedupe` can find later; over-merging
overwrites one message with another and the loss is silent. So the rules are
written to err towards distinct, and these pin that they do.
"""

from __future__ import annotations

import pytest

from email_to_disk.archive.identity import (
    digest_attachments,
    digest_text,
    identity_for,
    normalise_message_id,
    same_message,
)


class TestNormaliseMessageId:
    def test_angle_brackets_and_whitespace_are_stripped(self):
        """id: ADR-0012"""
        assert normalise_message_id("  <abc@example.test>  ") == "abc@example.test"

    def test_a_bare_id_is_accepted(self):
        """id: ADR-0012"""
        assert normalise_message_id("abc@example.test") == "abc@example.test"

    @pytest.mark.parametrize(
        "raw", [None, "", "   ", "<>", "<none>", "null", "unknown"]
    )
    def test_a_placeholder_carries_no_identity(self, raw):
        """Some mailers emit a placeholder rather than omitting the header, and
        treating it as an identity would merge every message that has one.

        id: ADR-0012
        """
        assert normalise_message_id(raw) == ""

    def test_an_id_containing_a_space_is_refused(self):
        """id: ADR-0012"""
        assert normalise_message_id("<not a message id>") == ""

    def test_case_is_preserved(self):
        """The domain half is case-insensitive but the local half is not, and
        lowercasing the whole thing would merge two distinct messages.

        id: ADR-0012
        """
        assert normalise_message_id("<AbC@Example.test>") == "AbC@Example.test"
        assert identity_for("<AbC@x.test>", "") != identity_for("<abc@x.test>", "")


class TestIdentityFor:
    def test_a_message_id_wins_over_the_content(self):
        """id: ADR-0012"""
        with_id = identity_for("<abc@x.test>", "one body")
        other_body = identity_for("<abc@x.test>", "a completely different body")
        assert with_id == other_body == "mid:abc@x.test"

    def test_the_prefix_says_which_signal_was_available(self):
        """id: ADR-0012"""
        assert identity_for("<abc@x.test>", "b").startswith("mid:")
        assert identity_for(None, "b").startswith("sha256:")

    def test_the_same_message_refetched_keeps_its_identity(self):
        """The whole point: re-export must recognise what it already has.

        id: ADR-0012
        """
        first = identity_for(
            None, "Guten Tag", subject="Rechnung", date_header="Mon, 1 Jan 2024"
        )
        again = identity_for(
            None, "Guten Tag", subject="Rechnung", date_header="Mon, 1 Jan 2024"
        )
        assert first == again

    def test_two_messages_sharing_a_body_are_not_one_message(self):
        """The near-miss the export tests caught. "Danke" is a whole message,
        sent by different people about different things on different days, and a
        body-only digest merged every one of them.

        id: ADR-0012
        """
        one = identity_for(
            None, "Danke", subject="Rechnung 1", date_header="Mon, 1 Jan 2024"
        )
        two = identity_for(
            None, "Danke", subject="Rechnung 2", date_header="Tue, 2 Jan 2024"
        )
        assert one != two

    def test_the_sender_separates_two_identical_notes(self):
        """id: ADR-0012"""
        one = identity_for(None, "OK", subject="Re: X", sender="a@x.test")
        two = identity_for(None, "OK", subject="Re: X", sender="b@x.test")
        assert one != two

    def test_whitespace_alone_does_not_change_identity(self):
        """A refetch can differ in wrapping without differing in what it says.

        id: ADR-0012
        """
        assert identity_for(None, "one  two\nthree") == identity_for(
            None, "one two three"
        )


class TestSameMessage:
    def test_both_signals_agreeing_is_a_match(self):
        """id: ADR-0012"""
        assert same_message("mid:a", "d1", "mid:a", "d1")

    def test_a_different_identity_is_never_a_match(self):
        """id: ADR-0012"""
        assert not same_message("mid:a", "d1", "mid:b", "d1")

    def test_a_reused_message_id_with_different_content_is_refused(self):
        """A Message-ID is trivially forgeable and some mailers reuse them. The
        disagreement is the interesting finding, not an obstacle to clear.

        id: ADR-0012
        """
        assert not same_message("mid:a", "d1", "mid:a", "d2")

    def test_an_unrecorded_digest_does_not_block_the_match(self):
        """Every folder exported before this feature has no digest. Refusing
        them would make the index useless on exactly the archives needing it.

        id: ADR-0012
        """
        assert same_message("mid:a", "d1", "mid:a", "")
        assert same_message("mid:a", "", "mid:a", "d2")

    def test_an_empty_identity_matches_nothing(self):
        """id: ADR-0012"""
        assert not same_message("", "d1", "", "d1")


def test_the_digest_ignores_only_whitespace():
    """id: ADR-0012"""
    assert digest_text("a b") == digest_text("  a   b  ")
    assert digest_text("a b") != digest_text("a c")


class TestDigestAttachments:
    """Audit ACQ-3: an additive digest, beside the content digest, never in it."""

    def test_order_does_not_matter(self):
        """id: ADR-0012"""
        assert digest_attachments(
            [("a.pdf", b"1"), ("b.pdf", b"2")]
        ) == digest_attachments([("b.pdf", b"2"), ("a.pdf", b"1")])

    def test_the_bytes_matter(self):
        """id: ADR-0012"""
        assert digest_attachments([("a.pdf", b"1")]) != digest_attachments(
            [("a.pdf", b"2")]
        )

    def test_the_name_matters(self):
        """id: ADR-0012"""
        assert digest_attachments([("a.pdf", b"1")]) != digest_attachments(
            [("b.pdf", b"1")]
        )

    def test_a_repeated_attachment_counts_twice(self):
        """id: ADR-0012"""
        assert digest_attachments([("a.pdf", b"1")]) != digest_attachments(
            [("a.pdf", b"1"), ("a.pdf", b"1")]
        )

    def test_no_attachments_is_a_value_not_an_unknown(self):
        """ "Recorded: none" must not read as "not recorded", or a message
        without attachments would merge with one that has them.

        id: ADR-0012
        """
        assert digest_attachments([])
        assert digest_attachments([]) != digest_attachments([("a.pdf", b"")])

    def test_a_name_and_bytes_cannot_be_shifted_into_each_other(self):
        """id: ADR-0012"""
        assert digest_attachments([("ab", b"c")]) != digest_attachments([("a", b"bc")])


class TestSameMessageWithAttachments:
    def test_differing_attachments_are_refused(self):
        """id: ADR-0012"""
        assert not same_message(
            "mid:a", "d1", "mid:a", "d1", attachments="x", other_attachments="y"
        )

    def test_agreeing_attachments_match(self):
        """id: ADR-0012"""
        assert same_message(
            "mid:a", "d1", "mid:a", "d1", attachments="x", other_attachments="x"
        )

    def test_an_unrecorded_attachments_digest_does_not_block_the_match(self):
        """The same rule as an unknown content digest: every export written
        before the field existed is still the message it was.

        id: ADR-0012
        """
        assert same_message(
            "mid:a", "d1", "mid:a", "d1", attachments="x", other_attachments=""
        )
        assert same_message(
            "mid:a", "d1", "mid:a", "d1", attachments="", other_attachments="y"
        )

    def test_agreeing_attachments_do_not_rescue_a_differing_body(self):
        """id: ADR-0012"""
        assert not same_message(
            "mid:a", "d1", "mid:a", "d2", attachments="x", other_attachments="x"
        )
