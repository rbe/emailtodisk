"""Classifying what one message's body extraction produced (feature 4).

The point of this classification is that "no body" is four different findings
and only one of them is a defect. Every test here pins that separation, because
a count that lumps them together has a non-zero floor in any real mailbox and a
number that is never zero is a number a reader learns to skip.
"""

from __future__ import annotations

import pytest

from email_to_disk.archive.body_outcome import (
    ALARMING,
    NO_BODY_TEXT,
    BodyOutcome,
    classify_body,
    parse_outcome,
)


def classify(**kwargs) -> BodyOutcome:
    return classify_body(
        **{
            "body_chars": 0,
            "has_html_body": False,
            "body_from_html": False,
            "attachment_count": 0,
            **kwargs,
        }
    )


class TestClassification:
    def test_a_plain_body_is_plain_text(self):
        """id: ADR-0012"""
        assert classify(body_chars=120) == BodyOutcome.TEXT

    def test_a_body_taken_from_html_says_so(self):
        """id: ADR-0012"""
        assert classify(body_chars=120, has_html_body=True, body_from_html=True) == (
            BodyOutcome.FROM_HTML
        )

    def test_html_that_produced_no_text_is_the_defect(self):
        """The shape of the <meta> regression and of bug 18: an HTML body went
        in, nothing came out, and the export looked successful.

        id: ADR-0012
        """
        assert classify(has_html_body=True) == BodyOutcome.HTML_UNREADABLE

    def test_a_conversion_failure_is_not_filed_under_its_attachments(self):
        """Otherwise a broken conversion hides inside the benign class - which
        is the whole failure mode this classification exists to end.

        id: ADR-0012
        """
        assert classify(has_html_body=True, attachment_count=3) == (
            BodyOutcome.HTML_UNREADABLE
        )

    def test_attachments_with_no_body_are_ordinary(self):
        """id: ADR-0012"""
        assert classify(attachment_count=1) == BodyOutcome.ATTACHMENTS_ONLY

    def test_a_message_with_nothing_in_it_is_empty(self):
        """id: ADR-0012"""
        assert classify() == BodyOutcome.EMPTY

    def test_a_body_that_exists_settles_it_whatever_else_is_there(self):
        """A message can have HTML and attachments and still have a real plain
        body; the body is what later stages read, so it decides.

        id: ADR-0012
        """
        assert classify(body_chars=5, has_html_body=True, attachment_count=2) == (
            BodyOutcome.TEXT
        )


class TestTheAlarmingSet:
    def test_only_the_conversion_failure_is_alarming(self):
        """Every other outcome has a legitimate non-zero count in real mail, so
        raising an alarm on one would train the reader to ignore all of them.

        id: ADR-0012
        """
        assert ALARMING == {BodyOutcome.HTML_UNREADABLE}

    def test_every_outcome_with_no_body_text_is_listed_as_such(self):
        """id: ADR-0012"""
        assert NO_BODY_TEXT == {
            BodyOutcome.HTML_UNREADABLE,
            BodyOutcome.ATTACHMENTS_ONLY,
            BodyOutcome.EMPTY,
        }

    def test_the_alarming_outcomes_are_a_subset_of_the_bodyless_ones(self):
        """id: ADR-0012"""
        assert ALARMING < NO_BODY_TEXT


class TestParsingARecordedOutcome:
    @pytest.mark.parametrize("outcome", list(BodyOutcome))
    def test_every_outcome_round_trips_through_its_recorded_value(self, outcome):
        """id: ADR-0012"""
        assert parse_outcome(outcome.value) is outcome

    @pytest.mark.parametrize("raw", [None, "", 3, {}, "no_body"])
    def test_anything_unrecognised_reads_as_no_record(self, raw):
        """Including a value written by a later version: the honest answer for
        an outcome this code has never heard of is to derive it from the files,
        not to guess which known class it resembles.

        id: ADR-0012
        """
        assert parse_outcome(raw) is None
