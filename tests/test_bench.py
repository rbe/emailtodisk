"""Tests for the prompt benchmark (scripts/bench_prompt.py).

The measuring half needs a model and is exercised by running it. Everything
here is the half that decides what a measurement *means* - the stamp, the
verdict and the diff - because that is where this tool can mislead. A diff that
calls nondeterminism a fix is worse than no diff: this project has already spent
a day on a fixture "regression" that was a temperature setting.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest


def _load_script():
    path = Path(__file__).resolve().parent.parent / "scripts" / "bench_prompt.py"
    spec = importlib.util.spec_from_file_location("bench_prompt", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bench = _load_script()


def _record(label: str, **overrides) -> dict:
    record = {
        "label": label,
        "taken_at": f"2026-08-17T1{len(label)}:00:00",
        "seconds": 200.0,
        "stamp": {
            "prompt_id": "aaaaaaaaaaaa",
            "extraction_schema_id": "bbbbbbbbbbbb",
            "strategy": "structured",
            "llm": {
                "provider": "omlx",
                "model": "m",
                "temperature": 0.0,
                "top_p": 0.9,
                "enable_thinking": True,
                "num_predict": 8192,
                "num_ctx": 16384,
                "seed": None,
            },
        },
        "groups": {
            "explicit_request": {
                "seconds": 40.0,
                "events": 2,
                "kinds": {"deadline": 2},
                "subtypes": [],
                "amounts": [],
                "currencies": [],
                "action_items": 1,
                "verdict": ["missing ['request']"],
            },
            "genuine_other": {
                "seconds": 20.0,
                "events": 1,
                "kinds": {"other": 1},
                "subtypes": [],
                "amounts": [],
                "currencies": [],
                "action_items": 0,
                "verdict": ["ok"],
            },
        },
        "distribution": {"deadline": 2, "other": 1},
        "totals": {
            "events": 3,
            "other_share": 0.333,
            "statement_share": 0.0,
            "failing": ["explicit_request"],
        },
    }
    record.update(overrides)
    return record


# ---------------------------------------------------------------------------
# The stamp: what makes two measurements comparable at all
# ---------------------------------------------------------------------------


def test_the_stamp_carries_every_setting_that_moves_the_result(tmp_path, settings_for):
    """A record without these cannot be compared to another. bug 42 lost a day
    to a temperature: 0.1 run being read against a temperature: 0.0 one.

    id: ADR-0007
    """
    recorded = bench.stamp(settings_for(tmp_path))

    assert recorded["prompt_id"] and recorded["extraction_schema_id"]
    for name in (
        "temperature",
        "enable_thinking",
        "model",
        "num_predict",
        "num_ctx",
        "top_p",
    ):
        assert name in recorded["llm"], f"{name} changes the result and must be stamped"


def test_the_stamp_notices_a_prompt_change(tmp_path, settings_for):
    """id: ADR-0007"""
    (tmp_path / "structured_system.md").write_text("a variant prompt", encoding="utf-8")
    plain = bench.stamp(settings_for(tmp_path))
    variant = bench.stamp(
        settings_for(tmp_path, **{"analysis.prompt_dir": str(tmp_path)})
    )

    assert plain["prompt_id"] != variant["prompt_id"]


@pytest.mark.parametrize(
    ("given", "commit", "dirty"),
    [("0db8c44", "0db8c44", False), ("0db8c44-dirty", "0db8c44", True)],
)
def test_the_stamp_names_the_commit_that_make_bench_passes(
    monkeypatch, given, commit, dirty
):
    """The tool image has no Git, so the record would name no commit.

    id: ADR-0007
    """
    monkeypatch.setenv("BENCH_CODE", given)

    recorded = bench.code_stamp()

    assert (recorded["commit"], recorded["dirty"]) == (commit, dirty)


# ---------------------------------------------------------------------------
# The diff: what changed, and whether anything could have
# ---------------------------------------------------------------------------


def test_an_identical_stamp_is_reported_as_nondeterminism(tmp_path):
    """Same prompt and settings: a difference is the model wobbling, not an
    effect. Reading it as an effect is how a working fix gets reverted.

    id: ADR-0007
    """
    before = _record("before")
    after = _record("after")
    after["groups"]["genuine_other"]["kinds"] = {"statement": 1}

    text = bench.diff(before, after)

    assert "nondeterminism, not an effect" in text
    assert "What was different:" not in text


def test_a_changed_setting_is_named(tmp_path):
    """id: ADR-0007"""
    before = _record("before")
    after = _record("after")
    after["stamp"]["llm"]["enable_thinking"] = False

    text = bench.diff(before, after)

    assert "llm.enable_thinking: True -> False" in text
    assert "nondeterminism" not in text


def test_a_changed_prompt_is_named(tmp_path):
    """id: ADR-0007"""
    before = _record("before")
    after = _record("after")
    after["stamp"]["prompt_id"] = "cccccccccccc"

    assert "prompt_id: aaaaaaaaaaaa -> cccccccccccc" in bench.diff(before, after)


def test_a_group_that_starts_passing_is_marked_fixed():
    """id: ADR-0007"""
    before = _record("before")
    after = _record("after")
    after["stamp"]["prompt_id"] = "cccccccccccc"
    after["groups"]["explicit_request"]["kinds"] = {"deadline": 1, "request": 1}
    after["groups"]["explicit_request"]["verdict"] = ["ok"]
    after["totals"]["failing"] = []

    text = bench.diff(before, after)

    assert "FIXED" in text
    assert "REGRESSED" not in text


def test_a_group_that_starts_failing_is_marked_regressed():
    """id: ADR-0007"""
    before = _record("before")
    after = _record("after")
    after["stamp"]["prompt_id"] = "cccccccccccc"
    after["groups"]["genuine_other"]["kinds"] = {"statement": 1}
    after["groups"]["genuine_other"]["verdict"] = ["missing ['other']"]

    text = bench.diff(before, after)

    assert "REGRESSED" in text
    assert "missing ['other']" in text


def test_a_kind_change_that_does_not_flip_the_verdict_is_still_shown():
    """The distribution is the subject of bug 39, and it moves without any
    expectation changing - that is exactly what pass/fail could not show.

    id: ADR-0007
    """
    before = _record("before")
    after = _record("after")
    after["stamp"]["prompt_id"] = "cccccccccccc"
    after["groups"]["genuine_other"]["kinds"] = {"other": 2}

    text = bench.diff(before, after)

    assert "changed" in text
    assert "{'other': 2}" in text


def test_the_shares_bug_39_is_about_are_carried_in_the_diff():
    """id: ADR-0007"""
    before = _record("before")
    after = _record("after")
    after["stamp"]["prompt_id"] = "cccccccccccc"
    after["totals"]["statement_share"] = 0.47

    text = bench.diff(before, after)

    assert "statement_share" in text
    assert "0.47" in text


# ---------------------------------------------------------------------------
# Records on disk
# ---------------------------------------------------------------------------


def test_records_are_listed_newest_first(tmp_path, monkeypatch):
    """id: ADR-0007"""
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path)
    for label, taken in (
        ("old", "2026-08-01T10:00:00"),
        ("new", "2026-08-17T10:00:00"),
    ):
        record = _record(label)
        record["taken_at"] = taken
        (tmp_path / f"{label}.json").write_text(json.dumps(record), encoding="utf-8")

    assert [label for label, _ in bench.records()] == ["new", "old"]


def test_an_unreadable_record_does_not_break_the_listing(tmp_path, monkeypatch):
    """id: ADR-0007"""
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path)
    (tmp_path / "good.json").write_text(json.dumps(_record("good")), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")

    assert [label for label, _ in bench.records()] == ["good"]


def test_a_record_round_trips(tmp_path, monkeypatch):
    """id: ADR-0007"""
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path)
    original = _record("round-trip")

    bench.save(original)

    assert bench.load("round-trip") == original


def test_a_missing_record_names_the_way_to_find_one(tmp_path, monkeypatch):
    """id: ADR-0007"""
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path)
    with pytest.raises(SystemExit) as excinfo:
        bench.load("never-taken")
    assert "--list" in str(excinfo.value)


# ---------------------------------------------------------------------------
# The join to the corpus
# ---------------------------------------------------------------------------


def test_every_expectation_group_has_a_folder_to_find_it_by():
    """The join is by subject substring; a group missing from it is measured by
    nothing and would silently vanish from every record.

    id: ADR-0007
    """
    from tests.fixtures.expectations import EXPECTATIONS_BY_GROUP

    assert set(bench.SUBJECT_FOR) == set(EXPECTATIONS_BY_GROUP)


def test_the_verdict_matches_what_the_corpus_expects():
    """Same rule the fact tests apply, so a record cannot disagree with them.

    id: ADR-0007
    """
    verdict = bench.verdict_for("genuine_other", {"statement": 1}, [], [])
    assert verdict == ["missing ['other']"]

    assert bench.verdict_for("genuine_other", {"other": 1}, [], []) == ["ok"]


def test_a_forbidden_kind_is_reported():
    """tempting_other is the guard that a prompt tightened against `other` has
    not gone too far; it fails by finding something, not by missing it.

    id: ADR-0007
    """
    verdict = bench.verdict_for(
        "tempting_other", {"appointment": 3, "other": 1}, [], []
    )
    assert verdict == ["forbidden ['other']"]


def test_a_missing_amount_is_reported_even_when_the_kind_is_right():
    """bug 49's shape: the kind can be present while the amount it should carry
    is not, and a check on kinds alone would call that fine.

    id: ADR-0007
    """
    verdict = bench.verdict_for(
        "amounts_and_currencies", {"payment": 1}, [12480.75], ["EUR"]
    )
    assert any("amounts missing" in problem for problem in verdict)
    assert any("950.0" in problem for problem in verdict)


def test_the_group_join_ignores_unrelated_folders():
    """id: ADR-0007"""
    assert (
        bench.group_for("2024-02-05_1015_Unterlagen_zur_Pruefung_1001")
        == "explicit_request"
    )
    assert bench.group_for("2024-01-01_0900_Something_Else_99") is None


def test_a_record_of_a_clean_run_reports_no_failures():
    """id: ADR-0007"""
    record = _record("clean")
    record["groups"]["explicit_request"]["verdict"] = ["ok"]
    record["totals"]["failing"] = []

    assert "failing        none" in bench.summary(record)


def test_the_summary_names_the_prompt_that_produced_it():
    """A measurement that does not say which prompt produced it is unfalsifiable
    a week later - the same argument --explain's header makes.

    id: ADR-0007
    """
    text = bench.summary(_record("stamped"))
    assert "aaaaaaaaaaaa" in text
    assert "bbbbbbbbbbbb" in text


def test_diffing_a_record_against_a_copy_of_itself_shows_nothing_moved():
    """id: ADR-0007"""
    record = _record("same")
    text = bench.diff(record, copy.deepcopy(record))

    assert "FIXED" not in text
    assert "REGRESSED" not in text
    assert "nondeterminism" in text


def test_label_with_compare_is_refused_rather_than_silently_ignored(
    tmp_path, monkeypatch
):
    """--compare reads records that exist and runs nothing. With --label the
    obvious reading is "measure, then compare against that" - and the silent one
    is what happened twice in one afternoon: a four-minute run was believed to
    have happened, and a backwards diff of two old records was read as its
    result. Two plausible meanings, so refuse instead of picking one.

    id: ADR-0007
    """
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path)
    bench.save(_record("before"))
    bench.save(_record("after"))

    with pytest.raises(SystemExit) as excinfo:
        bench.main(["--label", "new", "--compare", "before"])

    assert "never measures" in str(excinfo.value)
