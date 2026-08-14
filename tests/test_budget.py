"""Tests for `budget`.

The command exists because five numbers govern whether a run completes and
nothing related them. Each test below is one of those relationships, and each
one has been paid for on a real archive.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from email_to_disk.budget import (
    build_checks,
    measure_record_sizes,
    report_budget,
)
from email_to_disk.analysis.schema import (
    MAX_ACTION_ITEMS,
    MAX_EVENTS,
    TOKENS_PER_ACTION_ITEM,
    TOKENS_PER_EVENT,
)


def _failing(checks):
    return {c.name for c in checks if not c.ok}


def test_a_schema_larger_than_the_budget_is_reported(tmp_path, settings_for):
    """Measured on a real run: 25 events plus 15 action items needs ~4330
    tokens and num_predict defaulted to 4096, so rich messages truncated by
    design and the error advised lowering the budget."""
    settings = settings_for(tmp_path, **{"llm.num_predict": 4096})
    checks, needed = build_checks(
        settings, event_tokens=TOKENS_PER_EVENT,
        action_tokens=TOKENS_PER_ACTION_ITEM, tokens_per_second=None,
    )
    assert needed == MAX_EVENTS * TOKENS_PER_EVENT + MAX_ACTION_ITEMS * TOKENS_PER_ACTION_ITEM + 200
    assert "schema fits num_predict" in _failing(checks)

    generous = settings_for(tmp_path, **{"llm.num_predict": needed + 1})
    checks, _ = build_checks(
        generous, event_tokens=TOKENS_PER_EVENT,
        action_tokens=TOKENS_PER_ACTION_ITEM, tokens_per_second=None,
    )
    assert "schema fits num_predict" not in _failing(checks)


def test_a_timeout_that_cannot_cover_the_budget_is_reported(tmp_path, settings_for):
    """Raising num_predict without the timeout converts truncation into a
    timeout, which is deliberately never retried - the same wall clock spent
    for nothing, in a different way."""
    settings = settings_for(tmp_path, **{"llm.num_predict": 8192, "llm.timeout": 600})
    checks, _ = build_checks(
        settings, event_tokens=100, action_tokens=80, tokens_per_second=10.0
    )
    assert "timeout covers num_predict" in _failing(checks)

    ok = settings_for(tmp_path, **{"llm.num_predict": 8192, "llm.timeout": 1200})
    checks, _ = build_checks(ok, event_tokens=100, action_tokens=80, tokens_per_second=10.0)
    assert "timeout covers num_predict" not in _failing(checks)


def test_the_timeout_check_is_skipped_without_a_measurement(tmp_path, settings_for):
    """It is a claim about the machine; with no measurement there is no claim."""
    settings = settings_for(tmp_path, **{"llm.num_predict": 8192, "llm.timeout": 1})
    checks, _ = build_checks(
        settings, event_tokens=100, action_tokens=80, tokens_per_second=None
    )
    assert not any(c.name == "timeout covers num_predict" for c in checks)


def test_a_response_reserve_smaller_than_the_budget_is_reported(tmp_path, settings_for):
    """Chunks are sized assuming the answer fits in response_reserve_tokens. If
    num_predict exceeds it, a full answer collides with the input already in
    the window - found by this command on the author's own settings."""
    settings = settings_for(
        tmp_path,
        **{"llm.num_predict": 8192, "analysis.response_reserve_tokens": 1024},
    )
    checks, _ = build_checks(
        settings, event_tokens=100, action_tokens=80, tokens_per_second=None
    )
    assert "context reserves room for the answer" in _failing(checks)


def test_every_failed_check_offers_a_concrete_remedy(tmp_path, settings_for):
    settings = settings_for(
        tmp_path,
        **{"llm.num_predict": 8192, "llm.timeout": 60,
           "analysis.response_reserve_tokens": 1024},
    )
    checks, _ = build_checks(
        settings, event_tokens=100, action_tokens=80, tokens_per_second=10.0
    )
    failed = [c for c in checks if not c.ok]
    assert failed
    for check in failed:
        assert check.remedy, f"{check.name} reports a problem with no remedy"


def test_record_sizes_come_from_the_archive_when_it_has_any(tmp_path):
    folder = tmp_path / "2024-01" / "msg_1"
    folder.mkdir(parents=True)
    big = {"description": "x" * 4000, "source": {"quote": "y" * 4000}}
    (folder / "analysis.json").write_text(
        json.dumps({"events": [big], "action_items": []}), encoding="utf-8"
    )

    event_tokens, _, sample = measure_record_sizes(tmp_path)

    assert sample == 1
    assert event_tokens > TOKENS_PER_EVENT * 4, "the archive's own sizes should win"


def test_record_sizes_fall_back_to_the_schema_constants(tmp_path):
    """A fresh mailbox has nothing to measure, and a planner that will not plan
    until after the run it is planning is useless."""
    event_tokens, action_tokens, sample = measure_record_sizes(tmp_path)
    assert (event_tokens, action_tokens, sample) == (
        TOKENS_PER_EVENT, TOKENS_PER_ACTION_ITEM, 0
    )


def test_superseded_folders_are_not_measured(tmp_path):
    hidden = tmp_path / ".superseded-duplicate-message-ids" / "2024-01" / "msg_1"
    hidden.mkdir(parents=True)
    (hidden / "analysis.json").write_text(
        json.dumps({"events": [{"a": "x" * 9000}], "action_items": []}), encoding="utf-8"
    )
    assert measure_record_sizes(tmp_path)[2] == 0


def test_no_measure_makes_no_model_call(tmp_path, settings_for, capsys):
    with patch("email_to_disk.budget.create_provider") as create:
        create.side_effect = AssertionError("--no-measure must not reach a provider")
        report_budget(settings_for(tmp_path), measure=False)
    assert "not measured" in capsys.readouterr().out


def test_a_contended_measurement_is_flagged(tmp_path, settings_for, capsys):
    """3.6 tok/s was measured while a summarize run held the server. Planning a
    solo run against that number would have inflated every estimate sixfold."""
    with patch("email_to_disk.budget.measure_throughput", return_value=3.6):
        report_budget(settings_for(tmp_path), measure=True)

    out = capsys.readouterr().out
    assert "unusually low" in out
    assert "re-measure" in out


def test_a_healthy_measurement_is_not_flagged(tmp_path, settings_for, capsys):
    with patch("email_to_disk.budget.measure_throughput", return_value=17.0):
        report_budget(settings_for(tmp_path), measure=True)
    assert "unusually low" not in capsys.readouterr().out


def test_the_exit_code_reports_whether_anything_is_misaligned(tmp_path, settings_for):
    with patch("email_to_disk.budget.measure_throughput", return_value=None):
        bad = report_budget(
            settings_for(tmp_path, **{"llm.num_predict": 128}), measure=False
        )
        good = report_budget(
            settings_for(
                tmp_path,
                **{"llm.num_predict": 8192, "analysis.response_reserve_tokens": 8192},
            ),
            measure=False,
        )
    assert bad == 1
    assert good == 0
