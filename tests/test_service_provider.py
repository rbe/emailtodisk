"""The provider that asks the AI service: the request, the ladder, and the retries."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from email_to_disk.llm.ai_service import AiServiceTimeout, AiServiceUnreachable
from email_to_disk.llm.completion import TRUNCATION_SNIPPET_LIMIT, ResponseTruncated
from email_to_disk.llm.service_provider import ModelChanged, _backoff_delay
from tests.fixtures.ai_service import (
    CLOUD_OPENAI,
    LOCAL_OLLAMA,
    LOCAL_OMLX,
    answer,
    provider_with,
    refusal,
)

SCHEMA = {"type": "object", "properties": {"x": {"type": "string"}}}


@pytest.fixture(autouse=True)
def pauses():
    """The pauses between two attempts, without waiting for them."""
    with patch("email_to_disk.llm.service_provider.time.sleep") as sleep:
        yield sleep


def formats(provider) -> list[str | None]:
    """The format that each question asked for."""
    return [
        (question.get("response_format") or {}).get("type")
        for question in provider.service.questions
    ]


# ---------------------------------------------------------------------------
# The request
# ---------------------------------------------------------------------------


def test_the_answer_comes_back_without_the_space_around_it():
    """id: ADR-0011"""
    assert provider_with(answer("  hello world \n")).generate("p") == "hello world"


def test_a_question_states_every_sampling_value():
    """Anything left out is filled in from the model's own file, and penalties
    tuned for chat prose wreck JSON, which repeats the same keys.

    id: ADR-0011
    """
    provider = provider_with(
        answer("ok"),
        temperature=0.3,
        top_p=0.9,
        top_k=40,
        seed=42,
        num_ctx=4096,
        num_predict=2048,
    )
    provider.generate("the prompt", system_prompt="the system")

    assert provider.service.questions == [
        {
            "model": "qwen3:8b",
            "messages": [
                {"role": "system", "content": "the system"},
                {"role": "user", "content": "the prompt"},
            ],
            "stream": False,
            "num_ctx": 4096,
            "temperature": 0.3,
            "top_p": 0.9,
            "top_k": 40,
            "seed": 42,
            "max_tokens": 2048,
            "repeat_penalty": 1.0,
            "presence_penalty": 0.0,
            "frequency_penalty": 0.0,
            "think": False,
        }
    ]


def test_the_defaults_give_the_same_answer_twice():
    """id: ADR-0011"""
    provider = provider_with(answer("ok"))
    provider.generate("p")

    sent = provider.service.questions[0]
    assert [sent[k] for k in ("temperature", "top_p", "top_k", "seed")] == [0, 1, 0, 0]


@pytest.mark.parametrize(
    "setting, field", [({"seed": None}, "seed"), ({"num_predict": 0}, "max_tokens")]
)
def test_a_value_that_is_switched_off_is_not_sent(setting, field):
    """id: ADR-0011"""
    provider = provider_with(answer("ok"), **setting)
    provider.generate("p")

    assert field not in provider.service.questions[0]


@pytest.mark.parametrize(
    "in_use, by_owner", [(LOCAL_OLLAMA, False), (CLOUD_OPENAI, True)]
)
def test_only_a_run_with_a_cloud_ai_says_that_a_person_started_it(in_use, by_owner):
    """The service refuses a cloud AI without it, so a local run cannot reach one.

    id: ADR-0001
    """
    provider = provider_with(answer("ok", model=in_use.model), in_use=in_use)
    provider.generate("p")

    assert provider.service.owner_actions == [by_owner]


def test_the_counters_of_the_answer_are_kept():
    """id: ADR-0007"""
    provider = provider_with(answer('{"a": 1}', "hm", tokens=9, generation_seconds=0.5))
    provider.generate_structured("p", schema=SCHEMA)

    assert provider.last_response_text == '{"a": 1}'
    assert provider.last_thinking_text == "hm"
    assert provider.last_completion_tokens == 9
    assert provider.last_generation_seconds == 0.5


# ---------------------------------------------------------------------------
# Which failure is asked again
# ---------------------------------------------------------------------------


def test_a_failure_that_can_pass_is_asked_again(pauses):
    """id: ADR-0011"""
    provider = provider_with(
        refusal(500),
        refusal(None, "unreachable"),
        AiServiceUnreachable("reset by peer"),
        answer("recovered"),
    )

    assert provider.generate("p") == "recovered"
    assert pauses.call_count == 3


@pytest.mark.parametrize(
    "failure", [refusal(503), AiServiceUnreachable("connection refused")]
)
def test_the_attempts_end(failure, pauses):
    """id: ADR-0011"""
    provider = provider_with(failure, max_retries=2)

    with pytest.raises(type(failure)):
        provider.generate("p")

    assert len(provider.service.questions) == 3
    assert pauses.call_count == 2


@pytest.mark.parametrize(
    "failure",
    [
        refusal(404, "not-found"),
        refusal(401, "rejected-key"),
        refusal(None, "not-set-up"),
    ],
)
def test_a_failure_that_stays_is_asked_once(failure, pauses):
    """id: ADR-0011"""
    provider = provider_with(failure)

    with pytest.raises(type(failure)):
        provider.generate("p")

    assert len(provider.service.questions) == 1
    pauses.assert_not_called()


def test_a_timeout_costs_one_attempt(pauses):
    """The same work would use up the same time once more. A two-page document
    once held a run for hours.

    id: ADR-0011
    """
    provider = provider_with(AiServiceTimeout("too slow"))

    with pytest.raises(RuntimeError, match="did not answer within 5s"):
        provider.generate("p")

    assert len(provider.service.questions) == 1
    pauses.assert_not_called()


def test_the_pause_grows_and_is_bounded():
    """id: ADR-0011"""
    for attempt in range(6):
        delay = _backoff_delay(attempt, base=0.5, cap=20.0)
        assert 0 <= delay <= min(20.0, 0.5 * (2**attempt))


# ---------------------------------------------------------------------------
# The three formats
# ---------------------------------------------------------------------------


def test_the_schema_travels_with_the_question():
    """id: ADR-0011"""
    provider = provider_with(answer('{"x": "y"}'))

    assert provider.generate_structured("p", schema=SCHEMA) == {"x": "y"}
    assert provider.service.questions[0]["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "extraction", "strict": True, "schema": SCHEMA},
    }


def test_a_refused_schema_is_remembered_for_the_run():
    """id: ADR-0011"""
    provider = provider_with(
        refusal(400), refusal(400), answer('{"a": 1}'), answer('{"a": 2}')
    )

    assert provider.generate_structured("p", schema=SCHEMA) == {"a": 1}
    assert provider.generate_structured("p", schema=SCHEMA) == {"a": 2}

    # The second question leaves out `think`, to see which field was refused.
    assert formats(provider) == ["json_schema"] * 2 + ["json_object"] * 2


def test_a_refused_think_does_not_read_as_a_refused_schema():
    """The other order would send the ladder after a schema that was accepted.

    id: ADR-0011
    """
    provider = provider_with(refusal(400), answer('{"a": 1}'), answer('{"a": 2}'))

    assert provider.generate_structured("p", schema=SCHEMA) == {"a": 1}
    assert provider.generate_structured("p", schema=SCHEMA) == {"a": 2}

    sent = provider.service.questions
    assert formats(provider) == ["json_schema"] * 3
    assert ["think" in question for question in sent] == [True, False, False]


def test_a_refusal_with_no_field_to_leave_out_is_raised():
    """id: ADR-0011"""
    provider = provider_with(refusal(400))

    with pytest.raises(RuntimeError, match="HTTP status is 400"):
        provider.generate("p")

    assert len(provider.service.questions) == 2


def test_complete_text_that_is_no_json_climbs_to_free_form():
    """id: ADR-0011"""
    provider = provider_with(
        answer("not json"), answer("still not"), answer('```json\n{"a": 1}\n```')
    )

    assert provider.generate_structured("p", schema=SCHEMA) == {"a": 1}
    assert formats(provider) == ["json_schema", "json_object", None]


def test_no_json_in_any_format_is_an_error():
    """id: ADR-0011"""
    with pytest.raises(RuntimeError, match="Could not parse"):
        provider_with(answer("never json")).generate_structured("p", schema=SCHEMA)


def test_json_of_the_wrong_shape_names_the_model_that_sent_it():
    """id: ADR-0011"""
    provider = provider_with(answer("[1, 2]", model="qwen"), in_use=LOCAL_OMLX)

    with pytest.raises(TypeError, match="qwen .openai-compat at 127.0.0.1:8000"):
        provider.generate_structured("p", schema=SCHEMA)


# ---------------------------------------------------------------------------
# An answer that was cut off
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("finish, tokens", [("length", 5), ("stop", 4096)])
def test_a_cut_off_answer_costs_one_generation(finish, tokens):
    """The same prompt under a looser format runs away the same way. Measured at
    22 minutes for each attempt, three attempts for one chunk.

    id: ADR-0011
    """
    provider = provider_with(
        answer('{"events": [', finish=finish, tokens=tokens), num_predict=4096
    )

    with pytest.raises(ResponseTruncated) as raised:
        provider.generate_structured("p", schema=SCHEMA)

    assert len(provider.service.questions) == 1
    message = str(raised.value)
    # The two causes have opposite remedies, so the message names both.
    assert "lowering llm.num_predict" in message
    assert "RAISING llm.num_predict" in message
    assert '{"events": [' in message


@pytest.mark.parametrize("tokens, finish", [(4095, "stop"), (4096, "length")])
def test_complete_json_is_kept_at_the_limit_too(tokens, finish):
    """A model can close its JSON and then fill up with space. Refusing that once
    threw away 37 minutes.

    id: ADR-0011
    """
    provider = provider_with(
        answer('{"events": []}', tokens=tokens, finish=finish), num_predict=4096
    )

    assert provider.generate_structured("p", schema=SCHEMA) == {"events": []}
    assert len(provider.service.questions) == 1


def test_prose_that_was_cut_off_is_kept():
    """id: ADR-0011"""
    provider = provider_with(answer("Eine abgeschnittene", finish="length"))

    assert provider.generate("p") == "Eine abgeschnittene"


def test_an_empty_answer_at_the_limit_shows_the_reasoning():
    """id: ADR-0011"""
    provider = provider_with(answer("", "Analyze the request", finish="length"))

    with pytest.raises(ResponseTruncated) as raised:
        provider.generate_structured("p", schema=SCHEMA)

    message = str(raised.value)
    assert "EMPTY" in message
    assert "19 characters of reasoning" in message
    assert "Analyze the request" in message


def test_a_long_cut_off_answer_is_clipped_in_the_message():
    """id: ADR-0011"""
    partial = '{"quote": "' + "x" * (TRUNCATION_SNIPPET_LIMIT + 4000)

    with pytest.raises(ResponseTruncated, match="characters omitted") as raised:
        provider_with(answer(partial, finish="length")).generate_structured("p")

    assert partial not in str(raised.value)


# ---------------------------------------------------------------------------
# One run, one model
# ---------------------------------------------------------------------------


def test_a_run_stops_when_the_owner_chooses_another_model():
    """A unit records one model, so no second one may answer for it.

    id: ADR-0001
    """
    provider = provider_with(answer("ok"))
    provider.service.in_use = CLOUD_OPENAI

    with pytest.raises(ModelChanged, match="settings changed during this run"):
        provider.generate("p")

    assert provider.service.questions == [], "the text went to the other model"


def test_a_slow_status_is_no_slow_answer(monkeypatch):
    """No question was sent, so the run asks again.

    id: ADR-0011
    """
    provider = provider_with(answer("ok"))
    in_use = provider.in_use
    replies = iter([AiServiceTimeout("slow"), in_use])

    def status():
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(provider.service, "model_in_use", status)

    assert provider.generate("p") == "ok"


def test_an_answer_of_another_model_is_refused():
    """id: ADR-0001"""
    with pytest.raises(ModelChanged):
        provider_with(answer("ok", model="another")).generate("p")


# ---------------------------------------------------------------------------
# --explain, the check before a run, and --unload
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reply, text, thinking",
    [
        (answer("Because.", "Consider"), "Because.", "Consider"),
        # Without a reasoning parser the deliberation arrives as the answer.
        (answer("Thinking Process: 1."), "", "Thinking Process: 1."),
    ],
)
def test_explain_thinks_and_asks_for_no_format(reply, text, thinking):
    """id: ADR-0011"""
    provider = provider_with(reply)
    done = provider.generate_explained("p")

    assert (done.text, done.thinking) == (text, thinking)
    assert provider.service.questions[0]["think"] is True
    assert formats(provider) == [None]


def test_the_check_before_a_run_is_one_small_question():
    """id: ADR-0011"""
    provider = provider_with(answer("OK"), num_predict=4096)
    provider.check_health()

    assert [q["max_tokens"] for q in provider.service.questions] == [16]
    assert provider.num_predict == 4096


def test_unload_names_the_model_that_left():
    """id: ADR-0007"""
    assert "release qwen3:8b" in provider_with(answer("")).unload()


def test_a_cloud_ai_has_nothing_to_unload():
    """id: ADR-0007"""
    with pytest.raises(NotImplementedError, match="cloud AI"):
        provider_with(answer(""), in_use=CLOUD_OPENAI).unload()
