"""One line per model call while a unit is analysed; the model's words only on request.

Why a line per call. A unit with several chunks can hold the terminal for ten
minutes, and the per-unit lines say only that it started and, at the end, how
long it took in all. Every call is ``stream: False``, and under the schema
grammar the model does not deliberate at all (bug 40, feature 20), so on the
production path there is no thinking to stream. What a run can show is that
each call came back, how many tokens it was charged and how fast they came.

Why the line carries no text. Model output is derived from the
correspondence, and a terminal is a log somebody keeps. The rule
``llm.base.describe_shape``, ``llm.debug`` and ``report``'s rule 2 hold to
applies here too: counts and seconds, never words. The model's own text
reaches the terminal only under ``--show-output``, a flag for one run that
config.json and the environment cannot set.

Why it cannot change a result. The reporter is a side channel. It keeps its
own tally and reads the provider's counters after a call has returned; the
prompts are built before it exists and the records are parsed without it, so
what is sent, what is stored and ``prompt_id`` are the same with or without it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import time

#: Printed once when a run starts with ``--show-output`` on.
SHOW_OUTPUT_NOTICE = (
    "⚠️  --show-output: the model's answers are text derived from your correspondence, "
    "printed to this terminal and into any log kept of this run."
)


def _counter(value: object) -> float:
    """A provider's counter, or 0 when it keeps none.

    Duck-typed providers (the test fakes, a future adapter) need not declare
    the counters, and something that is not a number reports nothing rather
    than a wrong number.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return value


def progress_line(
    index: int,
    planned: int,
    *,
    tokens: int,
    generation_seconds: float,
    wall_seconds: float,
) -> str:
    """``   chunk 2/5 · 812 tokens · 19.8 tok/s · 41.2s`` - counts and seconds only.

    The rate is the backend's own figure: tokens over the generation seconds it
    reported, and absent when it reported none (or no tokens). A rate taken off
    the wall clock charges a cold model's load to decoding - see
    ``last_generation_seconds`` on ``BaseLLMProvider`` - so the wall seconds
    stand beside the rate and are never divided into it.
    """
    parts = [f"chunk {index}/{planned}"]
    if tokens > 0:
        parts.append(f"{tokens} tokens")
        if generation_seconds > 0:
            parts.append(f"{tokens / generation_seconds:.1f} tok/s")
    parts.append(f"{wall_seconds:.1f}s")
    return "   " + " · ".join(parts)


def output_block(
    index: int, planned: int, *, response: str | None, thinking: str = ""
) -> str:
    """One call's text as the model returned it, between labels and unclipped.

    Reasoning first, when the backend sent it in a field of its own, because
    that is the order the model produced it in. ``response`` is None when the
    provider keeps no copy of what it parsed, which is said rather than shown
    as an empty answer.
    """
    where = f"chunk {index}/{planned}"
    if response is None and not thinking:
        return f"   --- {where}: this provider keeps no copy of what the model returned ---"
    lines: list[str] = []
    if thinking:
        lines += [
            f"   --- model reasoning, {where} ({len(thinking)} characters) ---",
            thinking,
        ]
    if response is not None:
        lines += [
            f"   --- model response, {where} ({len(response)} characters) ---",
            response,
        ]
    lines.append(f"   --- end of model output, {where} ---")
    return "\n".join(lines)


class CallProgress:
    """Counts one unit's model calls and reports each one as it returns."""

    def __init__(self, planned: int, *, show_output: bool = False) -> None:
        self.planned = planned
        self.show_output = show_output
        self.done = 0

    @contextmanager
    def call(self, llm: object) -> Iterator[None]:
        """Time the one model call made inside the block, then report it.

        A call that raised prints nothing here: the unit's error line already
        says what happened, and the counters may still describe an earlier
        call. When the provider retried inside this one call, the counters
        describe the last attempt while the wall time covers every attempt.
        The fallback ladder prints a line of its own each time it climbs, so
        that gap is explained on screen; a transport retry (a 5xx, a dropped
        connection, a rejected ``think`` field) is silent, and shows only as
        wall seconds the rate does not account for.
        """
        started = time.perf_counter()
        yield
        wall_seconds = time.perf_counter() - started
        self.done += 1
        print(
            progress_line(
                self.done,
                self.planned,
                tokens=int(_counter(getattr(llm, "last_completion_tokens", 0))),
                generation_seconds=float(
                    _counter(getattr(llm, "last_generation_seconds", 0.0))
                ),
                wall_seconds=wall_seconds,
            ),
            flush=True,
        )
        if not self.show_output:
            return
        response = getattr(llm, "last_response_text", None)
        thinking = getattr(llm, "last_thinking_text", "")
        print(
            output_block(
                self.done,
                self.planned,
                response=response if isinstance(response, str) else None,
                thinking=thinking if isinstance(thinking, str) else "",
            ),
            flush=True,
        )
