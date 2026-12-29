"""Tests for `budget`.

The command exists because five numbers govern whether a run completes and
nothing related them. Each test below is one of those relationships, and each
one has been paid for on a real archive.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from email_to_disk.analysis.serde import event_from_dict, event_to_dict
from email_to_disk.llm import estimate_tokens
from email_to_disk.llm.ai_service import AiService
from email_to_disk.llm.budget import (
    PROBE_TOKENS,
    REPRESENTATIVE_CONTEXT,
    Throughput,
    build_checks,
    measure_context_tokens,
    measure_record_sizes,
    measure_throughput,
    report_budget,
)
from email_to_disk.analysis.schema import (
    MAX_PARTICIPANTS,
    TOKENS_PER_ENVELOPE,
    TOKENS_PER_PARTICIPANT,
    MAX_ACTION_ITEMS,
    MAX_EVENTS,
    TOKENS_PER_ACTION_ITEM,
    TOKENS_PER_EVENT,
)
from tests.fixtures.ai_service import LOCAL_OLLAMA, FakeAiService


def _failing(checks):
    return {c.name for c in checks if not c.ok}


def _measured(
    rate: float, generated: int = 120, visible: int | None = None
) -> Throughput:
    """A probe result at a given decode rate; visible defaults to all of it."""
    visible = generated if visible is None else visible
    return Throughput(
        tokens_per_second=rate,
        generated=generated,
        visible=visible,
        seconds=generated / rate,
    )


def test_a_schema_larger_than_the_budget_is_reported(tmp_path, settings_for):
    """Measured on a real run: 25 events plus 15 action items needs ~4330
    tokens and num_predict defaulted to 4096, so rich messages truncated by
    design and the error advised lowering the budget.

    Participants joined the sum in schema 7, when each of them gained a quote.
    Twenty short strings fitted inside the flat envelope allowance; twenty
    quotes do not, and leaving them there would have made this check
    under-report the exact thing it was written to catch.

    id: ADR-0011
    """
    settings = settings_for(tmp_path, **{"llm.num_predict": 4096})
    checks, needed = build_checks(
        settings,
        event_tokens=TOKENS_PER_EVENT,
        action_tokens=TOKENS_PER_ACTION_ITEM,
        tokens_per_second=None,
    )
    assert needed == (
        MAX_EVENTS * TOKENS_PER_EVENT
        + MAX_ACTION_ITEMS * TOKENS_PER_ACTION_ITEM
        + MAX_PARTICIPANTS * TOKENS_PER_PARTICIPANT
        + TOKENS_PER_ENVELOPE
    )
    assert "schema fits num_predict" in _failing(checks)

    generous = settings_for(tmp_path, **{"llm.num_predict": needed + 1})
    checks, _ = build_checks(
        generous,
        event_tokens=TOKENS_PER_EVENT,
        action_tokens=TOKENS_PER_ACTION_ITEM,
        tokens_per_second=None,
    )
    assert "schema fits num_predict" not in _failing(checks)


def test_a_timeout_that_cannot_cover_the_budget_is_reported(tmp_path, settings_for):
    """Raising num_predict without the timeout converts truncation into a
    timeout, which is deliberately never retried - the same wall clock spent
    for nothing, in a different way.

    id: ADR-0011
    """
    settings = settings_for(tmp_path, **{"llm.num_predict": 8192, "llm.timeout": 600})
    checks, _ = build_checks(
        settings, event_tokens=100, action_tokens=80, tokens_per_second=10.0
    )
    assert "timeout covers num_predict" in _failing(checks)

    ok = settings_for(tmp_path, **{"llm.num_predict": 8192, "llm.timeout": 1200})
    checks, _ = build_checks(
        ok, event_tokens=100, action_tokens=80, tokens_per_second=10.0
    )
    assert "timeout covers num_predict" not in _failing(checks)


def test_the_timeout_check_is_skipped_without_a_measurement(tmp_path, settings_for):
    """It is a claim about the machine; with no measurement there is no claim.

    id: ADR-0011
    """
    settings = settings_for(tmp_path, **{"llm.num_predict": 8192, "llm.timeout": 1})
    checks, _ = build_checks(
        settings, event_tokens=100, action_tokens=80, tokens_per_second=None
    )
    assert not any(c.name == "timeout covers num_predict" for c in checks)


def test_a_response_reserve_smaller_than_the_budget_is_reported(tmp_path, settings_for):
    """Chunks are sized assuming the answer fits in response_reserve_tokens. If
    num_predict exceeds it, a full answer collides with the input already in
    the window - found by this command on the author's own settings.

    id: ADR-0011
    """
    settings = settings_for(
        tmp_path,
        **{"llm.num_predict": 8192, "analysis.response_reserve_tokens": 1024},
    )
    checks, _ = build_checks(
        settings, event_tokens=100, action_tokens=80, tokens_per_second=None
    )
    assert "context reserves room for the answer" in _failing(checks)


def test_every_failed_check_offers_a_concrete_remedy(tmp_path, settings_for):
    """id: ADR-0011"""
    settings = settings_for(
        tmp_path,
        **{
            "llm.num_predict": 8192,
            "llm.timeout": 60,
            "analysis.response_reserve_tokens": 1024,
        },
    )
    checks, _ = build_checks(
        settings, event_tokens=100, action_tokens=80, tokens_per_second=10.0
    )
    failed = [c for c in checks if not c.ok]
    assert failed
    for check in failed:
        assert check.remedy, f"{check.name} reports a problem with no remedy"


def test_record_sizes_come_from_the_archive_when_it_has_any(tmp_path):
    """id: ADR-0011"""
    folder = tmp_path / "2024-01" / "msg_1"
    folder.mkdir(parents=True)
    big = {"description": "x" * 4000, "source": {"quote": "y" * 4000}}
    (folder / "analysis.json").write_text(
        json.dumps({"events": [big], "action_items": []}), encoding="utf-8"
    )

    event_tokens, _, sample = measure_record_sizes(tmp_path)

    assert sample == 1
    assert event_tokens > TOKENS_PER_EVENT * 4, "the archive's own sizes should win"


def test_record_sizes_count_the_empty_fields_the_model_writes(tmp_path):
    """The stored file leaves them out, and the model still has to write them.

    id: ADR-0011
    """
    folder = tmp_path / "2024-01" / "msg_1"
    folder.mkdir(parents=True)
    lean = {"kind": "statement", "description": "x", "verified": True}
    (folder / "analysis.json").write_text(
        json.dumps({"events": [lean], "action_items": []}), encoding="utf-8"
    )

    event_tokens, _, _ = measure_record_sizes(tmp_path)

    full = event_to_dict(event_from_dict(lean))
    assert "payment_state" in full
    assert event_tokens == estimate_tokens(json.dumps(full, ensure_ascii=False))


def test_record_sizes_fall_back_to_the_schema_constants(tmp_path):
    """A fresh mailbox has nothing to measure, and a planner that will not plan
    until after the run it is planning is useless.

    id: ADR-0011
    """
    event_tokens, action_tokens, sample = measure_record_sizes(tmp_path)
    assert (event_tokens, action_tokens, sample) == (
        TOKENS_PER_EVENT,
        TOKENS_PER_ACTION_ITEM,
        0,
    )


def test_a_carried_context_that_eats_the_window_is_reported(tmp_path, settings_for):
    """budget was green on a configuration that overflowed as soon as a chat
    unit attached its earlier-context block. The check has to exercise that
    block, not only the bare wrapper.

    id: ADR-0011
    """
    settings = settings_for(
        tmp_path,
        **{
            "llm.num_ctx": 4096,
            "llm.num_predict": 1024,
            "analysis.response_reserve_tokens": 1024,
            "analysis.prompt_overhead_tokens": 200,
        },
    )
    checks, _ = build_checks(
        settings,
        event_tokens=100,
        action_tokens=80,
        tokens_per_second=None,
        context_tokens=2000,
    )
    assert "context leaves room for a carried block" in _failing(checks)
    bare = build_checks(
        settings,
        event_tokens=100,
        action_tokens=80,
        tokens_per_second=None,
        context_tokens=0,
    )[0]
    assert "context leaves room for a document" not in _failing(bare)


def test_context_tokens_come_from_the_archive_when_a_unit_carries_a_block(tmp_path):
    """id: ADR-0011"""
    from email_to_disk.analysis.context_block import CONTEXT_BEGIN, CONTEXT_END
    from email_to_disk.analysis.analyzers.structured import context_overhead_tokens

    folder = tmp_path / "2024-01" / "chat_1"
    folder.mkdir(parents=True)
    context = "earlier line that a later message refers to"
    (folder / "message_body.txt").write_text(
        f"{CONTEXT_BEGIN}\n{context}\n{CONTEXT_END}\nlater line\n",
        encoding="utf-8",
    )

    tokens, sample = measure_context_tokens(tmp_path)
    assert sample == 1
    assert tokens == context_overhead_tokens(context)


def test_context_tokens_fall_back_to_a_representative_chat_block(tmp_path):
    """id: ADR-0011"""
    from email_to_disk.analysis.analyzers.structured import context_overhead_tokens

    tokens, sample = measure_context_tokens(tmp_path)
    assert sample == 0
    assert tokens == context_overhead_tokens(REPRESENTATIVE_CONTEXT)


def test_superseded_folders_are_not_measured(tmp_path):
    """id: ADR-0011"""
    hidden = tmp_path / ".superseded-duplicate-message-ids" / "2024-01" / "msg_1"
    hidden.mkdir(parents=True)
    (hidden / "analysis.json").write_text(
        json.dumps({"events": [{"a": "x" * 9000}], "action_items": []}),
        encoding="utf-8",
    )
    assert measure_record_sizes(tmp_path)[2] == 0


def test_no_measure_makes_no_model_call(tmp_path, settings_for, capsys):
    """id: ADR-0011"""
    with patch("email_to_disk.llm.budget.create_provider") as create:
        create.side_effect = AssertionError("--no-measure must not reach a provider")
        report_budget(settings_for(tmp_path), measure=False)
    assert "not measured" in capsys.readouterr().out


def test_a_contended_measurement_is_flagged(tmp_path, settings_for, capsys):
    """3.6 tok/s was measured while a summarize run held the server. Planning a
    solo run against that number would have inflated every estimate sixfold.

    id: ADR-0011
    """
    with patch(
        "email_to_disk.llm.budget.measure_throughput", return_value=_measured(3.6)
    ):
        report_budget(settings_for(tmp_path), measure=True)

    out = capsys.readouterr().out
    assert "unusually low" in out
    assert "re-measure" in out


def test_a_healthy_measurement_is_not_flagged(tmp_path, settings_for, capsys):
    """id: ADR-0011"""
    with patch(
        "email_to_disk.llm.budget.measure_throughput", return_value=_measured(17.0)
    ):
        report_budget(settings_for(tmp_path), measure=True)
    assert "unusually low" not in capsys.readouterr().out


def test_the_exit_code_reports_whether_anything_is_misaligned(tmp_path, settings_for):
    """id: ADR-0011"""
    with patch("email_to_disk.llm.budget.measure_throughput", return_value=None):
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


def test_the_shipped_defaults_pass_the_schema_and_context_checks(
    tmp_path, settings_for
):
    """With no config.json, `budget --no-measure` must not open with a failure:
    the answer cap covers the schema and the context reserves room for it.

    id: ADR-0011
    """
    checks, _ = build_checks(
        settings_for(tmp_path),
        event_tokens=TOKENS_PER_EVENT,
        action_tokens=TOKENS_PER_ACTION_ITEM,
        tokens_per_second=None,
    )
    by_name = {c.name: c for c in checks}
    assert by_name["schema fits num_predict"].ok
    assert by_name["context reserves room for the answer"].ok


# --------------------------------------------------------------------------
# The probe must cost less than the run it is planning
# --------------------------------------------------------------------------


class _Recorder:
    """A provider stand-in that records the cap it was called under."""

    num_predict = 8192
    last_completion_tokens = 0
    last_generation_seconds = 0.0
    constrained_decoding = "grammar"

    def __init__(self):
        self.cap_during_call = None

    def check_health(self):
        return None

    def generate(self, prompt, system_prompt=""):
        self.cap_during_call = self.num_predict
        self.last_completion_tokens = 120
        return "one two three"


@pytest.fixture
def ollama_in_use(monkeypatch):
    """The AI service says that a model of Ollama answers."""
    service = FakeAiService(in_use=LOCAL_OLLAMA)
    monkeypatch.setattr(AiService, "from_environment", lambda: service)


def test_a_model_that_does_not_answer_is_named_not_guessed(
    tmp_path, settings_for, capsys, ollama_in_use
):
    """The report said "is the server reachable?" for every failure, and dropped
    the answer that the check had already composed.

    id: ADR-0011
    """
    provider = _Recorder()

    def not_there():
        raise RuntimeError("Ollama does not have this model.\nLoad it first.")

    provider.check_health = not_there
    settings = settings_for(tmp_path)
    with patch("email_to_disk.llm.budget.create_provider", return_value=provider):
        measured = measure_throughput(settings)
        report_budget(settings, measure=True)

    assert not measured
    assert "does not have this model" in measured.reason
    out = capsys.readouterr().out
    assert "Throughput  could not be measured:" in out
    assert "            Ollama does not have this model.\n" in out
    assert "            Load it first." in out
    assert "is the server reachable" not in out
    assert "Model       qwen3:8b (ollama) at 127.0.0.1:11434" in out


def test_without_the_ai_service_the_report_still_shows_the_checks(
    tmp_path, settings_for, capsys
):
    """id: ADR-0011"""
    report_budget(settings_for(tmp_path), measure=True)

    out = capsys.readouterr().out
    assert "Model       unknown:" in out
    assert "corpus has no access to the AI service" in out
    assert "Context     num_ctx" in out


def test_a_probe_call_that_fails_after_the_health_check_says_so(tmp_path, settings_for):
    """id: ADR-0011"""
    provider = _Recorder()

    def refused(prompt, system_prompt=""):
        raise RuntimeError("Ollama HTTP 500 Error: model failed to load")

    provider.generate = refused
    with patch("email_to_disk.llm.budget.create_provider", return_value=provider):
        measured = measure_throughput(settings_for(tmp_path))

    assert not measured
    assert "health check" in measured.reason
    assert "model failed to load" in measured.reason


def test_the_probe_is_capped_and_the_setting_is_put_back(tmp_path, settings_for):
    """PROBE_TOKENS was declared and never wired, so the probe inherited
    num_predict. With deliberation on that made the preflight cost minutes -
    more than the messages it was planning for, so it would not be run.

    id: ADR-0011
    """
    provider = _Recorder()
    with patch("email_to_disk.llm.budget.create_provider", return_value=provider):
        measure_throughput(settings_for(tmp_path, **{"llm.num_predict": 8192}))

    assert provider.cap_during_call == PROBE_TOKENS
    assert provider.num_predict == 8192, (
        "the provider's own setting must survive the probe"
    )


def test_the_rate_comes_from_generated_tokens_not_the_visible_answer(
    tmp_path, settings_for
):
    """With deliberation on, an answer of a few tokens can cost thousands.
    Dividing the visible ones by the elapsed time reports a fast machine as a
    contended one, and every estimate below is scaled from this number.

    id: ADR-0011
    """
    provider = _Recorder()

    def deliberate(prompt, system_prompt=""):
        provider.last_completion_tokens = 3202
        return "Due dates exist so payment has a deadline."

    provider.generate = deliberate
    with patch("email_to_disk.llm.budget.create_provider", return_value=provider):
        measured = measure_throughput(settings_for(tmp_path))

    assert measured.generated == 3202
    assert measured.hidden > 3000, "the deliberation is what the answer does not show"
    naive = measured.visible / measured.seconds
    assert measured.tokens_per_second == pytest.approx(
        measured.generated / measured.seconds
    )
    assert measured.tokens_per_second > 100 * naive, (
        "reading the answer alone understates it"
    )


def test_a_grammar_backend_is_not_charged_for_the_probes_deliberation(
    tmp_path, settings_for, capsys
):
    """Measured: unconstrained, one short answer cost 3202 tokens; the same
    message under the extraction schema cost 705 with thinking on and 782 with
    it off. The grammar leaves no room to deliberate, so applying the probe's
    overhead to the archive estimate would inflate it fourfold.

    id: ADR-0011
    """
    (tmp_path / "2026-01-01_msg_1").mkdir(parents=True)
    settings = settings_for(tmp_path, **{"llm.provider": "ollama"})
    with patch(
        "email_to_disk.llm.budget.measure_throughput",
        return_value=_measured(17.0, generated=1000, visible=100),
    ):
        report_budget(settings, measure=True)

    out = capsys.readouterr().out
    assert "leaves no room for it" in out
    assert "includes deliberation" not in out


def test_the_archive_scan_is_bounded_and_shallow(tmp_path, settings_for):
    """Reading every analysis in the archive is what made this unusable: the
    scan globbed ** and enumerated every attachment, before printing a line.

    id: ADR-0011
    """
    from email_to_disk.llm.budget import MAX_SAMPLED_ANALYSES, _analysis_paths

    root = tmp_path / "mailbox"
    for i in range(3):
        message = root / "2026-01" / f"2026-01-0{i + 1}_1200_Msg_{i}"
        message.mkdir(parents=True)
        (message / "analysis.json").write_text(
            json.dumps({"events": [{"description": "x" * 40}], "action_items": []}),
            encoding="utf-8",
        )
        # Attachments live below the message and must never be enumerated.
        deep = message / "attachments"
        deep.mkdir()
        (deep / "analysis.json").write_text("{}", encoding="utf-8")

    found = list(_analysis_paths(root))

    assert len(found) == 3
    assert all(p.count("attachments") == 0 for p in found)
    assert MAX_SAMPLED_ANALYSES > 0

    events, actions, sample = measure_record_sizes(root)
    assert sample == 3, "three events, no action items"


def test_the_archive_scan_reaches_mail_under_its_account_and_folder(tmp_path):
    """Every stream has its own <account>/<folder>/ directory, two levels
    deeper than chat; a fixed two-level scan found none of its mail.

    id: ADR-0011
    """
    from email_to_disk.llm.budget import _analysis_paths, _body_paths

    root = tmp_path / "mailbox"
    mail = (
        root / "user-example.invalid" / "INBOX" / "2026-01-02" / "2026-01-02_1200_Msg_1"
    )
    chat = root / "2026-01-03" / "2026-01-03_1200_Chat_1"
    for unit in (mail, chat):
        unit.mkdir(parents=True)
        (unit / "analysis.json").write_text("{}", encoding="utf-8")
        (unit / "message_body.txt").write_text("body", encoding="utf-8")

    assert sorted(_analysis_paths(root)) == sorted(
        str(unit / "analysis.json") for unit in (mail, chat)
    )
    assert len(list(_body_paths(root))) == 2
    assert list(_analysis_paths(tmp_path / "absent")) == []
    assert not (tmp_path / "absent").exists(), "a scan must not create the archive"


def test_the_probe_does_not_charge_weight_loading_to_decoding(tmp_path, settings_for):
    """A cold model costs ~5s to load. Timed by the wall clock, a 120-token
    probe then reads 3.5 tokens/second on a machine doing 8.3 - and the timeout
    check fails, advising a timeout increase that was never the problem.

    id: ADR-0011
    """
    provider = _Recorder()

    def cold(prompt, system_prompt=""):
        provider.last_completion_tokens = 120
        # What the backend reports: it decoded for 7s and spent the rest loading.
        provider.last_generation_seconds = 7.0
        return "one two three"

    provider.generate = cold
    with patch("email_to_disk.llm.budget.create_provider", return_value=provider):
        measured = measure_throughput(settings_for(tmp_path))

    assert measured.seconds == 7.0, "the backend's own timing must win"
    assert measured.tokens_per_second == pytest.approx(120 / 7.0)


def test_the_wall_clock_is_used_when_the_backend_reports_nothing(
    tmp_path, settings_for
):
    """Not every backend reports a generation time; the probe must still work.

    id: ADR-0011
    """
    provider = _Recorder()
    with patch("email_to_disk.llm.budget.create_provider", return_value=provider):
        measured = measure_throughput(settings_for(tmp_path))

    assert measured.seconds > 0
    assert measured.tokens_per_second > 0


def test_a_low_reading_on_battery_blames_the_battery_not_the_server(
    tmp_path, settings_for, capsys
):
    """The warning used to say "another run is probably holding the server",
    which was the only cause it knew how to name - and it was wrong here: the
    machine was on battery in Low Power Mode, measuring 5.6 tokens/second
    against 17.2 on the same machine earlier.

    id: ADR-0011
    """
    with (
        patch(
            "email_to_disk.llm.budget.power_state",
            return_value="on battery at 70%, Low Power Mode ON",
        ),
        patch(
            "email_to_disk.llm.budget.measure_throughput", return_value=_measured(3.6)
        ),
    ):
        report_budget(settings_for(tmp_path), measure=True)

    out = capsys.readouterr().out
    assert "on battery at 70%" in out
    assert "holding the server" not in out
    assert "Low Power Mode" in out


def test_a_low_reading_on_ac_still_blames_contention(tmp_path, settings_for, capsys):
    """id: ADR-0011"""
    with (
        patch("email_to_disk.llm.budget.power_state", return_value="on AC power"),
        patch(
            "email_to_disk.llm.budget.measure_throughput", return_value=_measured(3.6)
        ),
    ):
        report_budget(settings_for(tmp_path), measure=True)

    assert "holding the server" in capsys.readouterr().out


def test_the_power_line_is_silent_where_it_cannot_be_read(
    tmp_path, settings_for, capsys
):
    """A preflight that fails because it could not read a power setting would
    be worse than one that omits the line.

    id: ADR-0011
    """
    with (
        patch("email_to_disk.llm.budget.power_state", return_value=""),
        patch(
            "email_to_disk.llm.budget.measure_throughput", return_value=_measured(17.0)
        ),
    ):
        report_budget(settings_for(tmp_path), measure=True)

    assert "Machine" not in capsys.readouterr().out


def test_budget_says_what_thinking_does_to_the_estimate(
    tmp_path, settings_for, capsys, ollama_in_use
):
    """id: ADR-0011"""
    (tmp_path / "2026-01-01_msg_1").mkdir(parents=True)
    settings = settings_for(tmp_path, **{"llm.enable_thinking": True})
    with patch(
        "email_to_disk.llm.budget.measure_throughput", return_value=_measured(17.0)
    ):
        report_budget(settings, measure=True)

    out = capsys.readouterr().out
    assert "thinking: on" in out
    assert "the first figure leaves the reasoning out" in out


def test_the_rate_is_measured_with_thinking_off_and_the_switch_is_put_back():
    """id: ADR-0011"""
    from types import SimpleNamespace

    from email_to_disk.llm.budget import _capped

    provider = SimpleNamespace(num_predict=8192, enable_thinking=True)
    with _capped(provider, PROBE_TOKENS) as probe:
        assert (probe.num_predict, probe.enable_thinking) == (PROBE_TOKENS, False)

    assert (provider.num_predict, provider.enable_thinking) == (8192, True)
