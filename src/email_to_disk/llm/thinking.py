"""``llm.enable_thinking``: one behaviour for each local model server.

With the switch on, a model reasons first and answers under the schema after that.
Ollama and oMLX can do it, and both can fail to without an error: an Ollama
before 0.34.4 applies the schema to the reasoning too, and oMLX skips the
reasoning when the model has no reasoning parser. So a run asks one small question
before it starts, and stops when the reply does not show both.
"""

from __future__ import annotations

from collections.abc import Callable
import json
from typing import TYPE_CHECKING

from .base import BaseLLMProvider, SchemaFormatUnsupported

if TYPE_CHECKING:
    from .completion import Completion

PROBE_SCHEMA = {
    "type": "object",
    "properties": {"letters": {"type": "integer"}},
    "required": ["letters"],
}

#: Needs more than one step, so a model that can reason has a reason to.
PROBE_PROMPT = (
    "On Monday 3 letters arrived. On Tuesday twice as many arrived as on Monday, "
    "and on Wednesday 2 fewer than on Tuesday. How many letters arrived in all? "
    'Answer as JSON: {"letters": <number>}'
)

#: Enough to see that the model reasons. A probe that ends here is not a failure.
PROBE_TOKENS = 512


def hit_the_cap(done: "Completion", num_predict: int) -> bool:
    """Whether generation stopped at the token limit, not because it finished."""
    return done.done_reason == "length" or (
        bool(num_predict) and done.eval_count >= num_predict
    )


def _is_json_object(text: str) -> bool:
    try:
        return isinstance(json.loads(text), dict)
    except json.JSONDecodeError:
        return False


def ask_as_configured(
    provider: BaseLLMProvider, ask: Callable[[bool], "Completion"]
) -> "Completion":
    """``ask(think)`` with the switch of the run, and once without reasoning if needed.

    When the reasoning used up ``num_predict``, the question is asked again with
    thinking off. That is a different request and not a retry of the same one, so
    it is not the repeat that ADR-0011 forbids.
    """
    if not provider.enable_thinking:
        return ask(False)
    done = ask(True)
    complete = not hit_the_cap(done, provider.num_predict) or _is_json_object(done.text)
    if complete or not done.thinking:
        return done
    print(
        f"   the model used the {provider.num_predict} tokens of llm.num_predict before "
        f"its answer was complete, asking once more with thinking off",
        flush=True,
    )
    return ask(False)


def check_thinking(
    provider: BaseLLMProvider, ask: Callable[[str, dict], "Completion"], remedy: str
) -> None:
    """Ask the probe when thinking is on. Raise when it does not work here."""
    if not provider.enable_thinking:
        return
    configured, provider.num_predict = provider.num_predict, PROBE_TOKENS
    try:
        problem = _problem_with(ask(PROBE_PROMPT, PROBE_SCHEMA))
    except SchemaFormatUnsupported:
        problem = "the server refused the JSON schema"
    finally:
        provider.num_predict = configured
    if problem:
        raise RuntimeError(
            f"llm.enable_thinking is on, but {problem}.\n{remedy}\n"
            f"Or set llm.enable_thinking to false."
        )


def _problem_with(done: "Completion") -> str:
    if not done.thinking:
        return "the model returned no reasoning"
    if hit_the_cap(done, PROBE_TOKENS) or _is_json_object(done.text):
        return ""
    return "the model returned reasoning and no JSON answer after it"
