"""Why a finding may be a gap in the archive, and when a dated period is over.

Moved with ``gap_reason`` and ``period_over`` from ``analysis/conversations.py``,
whose other functions had no caller. Pure functions: no archive, no model.
"""

from __future__ import annotations

import pytest

from email_to_disk.index.dates import period_over
from email_to_disk.index.thread_gaps import (
    UNCERTAIN_DANGLING_PARENT,
    UNCERTAIN_MISSING_ANCESTORS,
    gap_reason,
)


def test_the_message_level_reason_wins_over_the_thread_level_one():
    """A dangling parent is also a missing ancestor of its thread, so the
    specific reason must be checked first or it is unreachable.

    id: ADR-0007
    """
    assert (
        gap_reason(dangling_parent=True, thread_incomplete=True)
        == UNCERTAIN_DANGLING_PARENT
    )
    assert (
        gap_reason(dangling_parent=False, thread_incomplete=True)
        == UNCERTAIN_MISSING_ANCESTORS
    )
    assert gap_reason(dangling_parent=False, thread_incomplete=False) == ""


@pytest.mark.parametrize(
    "date, today, over",
    [
        # Bug 108: a partial date is over only once its whole period has ended.
        ("2024-07", (2024, 7, 2), False),
        ("2024-07", (2024, 7, 31), False),
        ("2024-07", (2024, 8, 1), True),
        ("2024-12", (2025, 1, 1), True),
        ("2024", (2024, 7, 2), False),
        ("2024", (2024, 12, 31), False),
        ("2024", (2025, 1, 1), True),
        # A day is over the day after, with or without a time.
        ("2024-07-12", (2024, 7, 12), False),
        ("2024-07-12", (2024, 7, 13), True),
        ("2024-07-12T09:30", (2024, 7, 12), False),
        ("2024-07-12T09:30", (2024, 7, 13), True),
        # Cannot-tell is not over.
        ("irgendwann", (2030, 1, 1), False),
        ("", (2030, 1, 1), False),
        (None, (2030, 1, 1), False),
    ],
)
def test_a_period_is_over_only_after_the_whole_period_it_names(date, today, over):
    """id: ADR-0007"""
    assert period_over(date, today) is over
