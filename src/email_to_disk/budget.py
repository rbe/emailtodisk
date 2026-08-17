"""``budget``: check that the schema, the context window, the token cap, the
timeout and the machine actually agree with one another.

Why this exists. Five numbers govern whether a run completes, and every one of
them was configured in isolation:

- ``MAX_EVENTS`` / ``MAX_ACTION_ITEMS`` decide how large a response the schema
  *permits*;
- ``llm.num_predict`` decides how large a response is *allowed to be*;
- ``llm.num_ctx`` decides how much of a document fits in one chunk;
- ``llm.timeout`` decides how long one generation may take;
- the model and the machine decide how fast tokens actually arrive.

Nothing related them, and each mismatch has been paid for on a real archive: a
schema permitting 4330 tokens against a 4096 cap truncated rich messages by
design, and raising the cap without raising the timeout converted truncation
into a timeout that is deliberately never retried - the full wall clock spent
for nothing, either way, hours into a run.

Everything here is measured rather than assumed where measuring is possible.
Record sizes come from the archive's own analyses when it has any; throughput
comes from one short generation against the configured server. Constants are
the fallback, not the basis.
"""

from __future__ import annotations

import glob
import json
import os
import time
from dataclasses import dataclass

from email_to_disk.analysis.analyzers.structured import system_prompt_for
from email_to_disk.analysis.schema import (
    MAX_ACTION_ITEMS,
    MAX_EVENTS,
    TOKENS_PER_ACTION_ITEM,
    TOKENS_PER_ENVELOPE,
    TOKENS_PER_EVENT,
)
from email_to_disk.llm import compute_chunk_budget, create_provider, estimate_tokens
from email_to_disk.llm.base import BaseLLMProvider
from email_to_disk.llm.factory import PROVIDER_REGISTRY
from email_to_disk.settings import PipelineSettings

#: Tokens asked for when measuring throughput. Long enough to get past the
#: prompt-eval phase and into steady-state decoding, short enough to be free.
PROBE_TOKENS = 120

#: Below this, the reading almost certainly reflects contention rather than the
#: machine. A local 9B on Apple silicon decodes in the low tens of tokens per
#: second; 3.6 was measured while a summarize run held the server, and planning
#: a solo run against that number would have inflated every estimate sixfold.
CONTENDED_TOKENS_PER_SECOND = 6.0


@dataclass(frozen=True)
class Check:
    """One constraint, and whether the current settings satisfy it."""

    name: str
    ok: bool
    detail: str
    remedy: str = ""


def measure_record_sizes(output_dir) -> tuple[int, int, int]:
    """``(event_tokens, action_tokens, sample_size)`` from stored analyses.

    Falls back to the schema's constants when the archive has nothing to
    measure - a fresh mailbox has no records, and a planner that refuses to
    plan until after the run it is planning would be useless.
    """
    events: list[int] = []
    actions: list[int] = []
    pattern = os.path.join(str(output_dir), "**", "analysis.json")
    for path in glob.glob(pattern, recursive=True):
        if os.sep + "." in path:  # skip .superseded- and friends
            continue
        try:
            data = json.loads(open(path, encoding="utf-8").read())
        except (OSError, json.JSONDecodeError):
            continue
        for record in data.get("events", []):
            events.append(estimate_tokens(json.dumps(record, ensure_ascii=False)))
        for record in data.get("action_items", []):
            actions.append(estimate_tokens(json.dumps(record, ensure_ascii=False)))

    def median(values: list[int], fallback: int) -> int:
        if not values:
            return fallback
        values = sorted(values)
        return values[len(values) // 2]

    return (
        median(events, TOKENS_PER_EVENT),
        median(actions, TOKENS_PER_ACTION_ITEM),
        len(events) + len(actions),
    )


def measure_throughput(settings: PipelineSettings) -> float | None:
    """Tokens per second, from one short generation. None if it could not run.

    Measured rather than assumed because this is the number that differs
    between an 8-bit and a 4-bit model, between one machine and another, and
    between a cold and a warm model - which is the whole reason the other
    numbers cannot be chosen once and written down.
    """
    provider = create_provider(settings.llm)
    try:
        provider.check_health()
    except RuntimeError:
        return None

    prompt = (
        "Count slowly from one to sixty in English words, one per line, "
        "and stop when you reach sixty."
    )
    started = time.time()
    try:
        text = provider.generate(prompt, system_prompt="Answer directly.")
    except Exception:
        return None
    elapsed = time.time() - started
    if elapsed <= 0:
        return None
    produced = estimate_tokens(text)
    return produced / elapsed if produced else None


def build_checks(
    settings: PipelineSettings,
    *,
    event_tokens: int,
    action_tokens: int,
    tokens_per_second: float | None,
) -> tuple[list[Check], int]:
    """``(checks, needed_tokens)`` for the current configuration."""
    needed = (
        MAX_EVENTS * event_tokens
        + MAX_ACTION_ITEMS * action_tokens
        + TOKENS_PER_ENVELOPE
    )
    budget = settings.llm.num_predict
    checks: list[Check] = []

    fits = bool(budget) and budget >= needed
    checks.append(
        Check(
            "schema fits num_predict",
            fits,
            f"schema may produce ~{needed} tokens, num_predict is {budget}",
            "" if fits else f"--num-predict {_round_up(needed)}",
        )
    )

    if tokens_per_second:
        seconds = budget / tokens_per_second
        covered = settings.llm.timeout >= seconds
        checks.append(
            Check(
                "timeout covers num_predict",
                covered,
                f"{budget} tokens at {tokens_per_second:.1f} tok/s needs ~{seconds:.0f}s, "
                f"timeout is {settings.llm.timeout}s",
                "" if covered else f"--timeout {int(seconds) + 120}",
            )
        )

    # The context window has to hold the system prompt, the wrapper, a chunk and
    # the response. If num_predict exceeds what was reserved for the response,
    # a full answer collides with the input that is already in the window.
    reserve = settings.analysis.response_reserve_tokens
    reserved_enough = reserve >= budget
    checks.append(
        Check(
            "context reserves room for the answer",
            reserved_enough,
            f"analysis.response_reserve_tokens is {reserve}, num_predict is {budget}",
            ""
            if reserved_enough
            else f'set analysis.response_reserve_tokens to {budget} in config.json',
        )
    )

    try:
        chunk = compute_chunk_budget(
            settings.llm.num_ctx,
            system_prompt=system_prompt_for(settings),
            prompt_overhead_tokens=settings.analysis.prompt_overhead_tokens,
            response_reserve_tokens=reserve,
        )
        checks.append(
            Check(
                "context leaves room for a document",
                chunk > 0,
                f"{chunk} tokens per chunk out of num_ctx {settings.llm.num_ctx}",
                "" if chunk > 0 else f"--num-ctx {_round_up(settings.llm.num_ctx * 2)}",
            )
        )
    except ValueError as e:
        checks.append(
            Check(
                "context leaves room for a document",
                False,
                str(e).splitlines()[0],
                f"--num-ctx {_round_up(settings.llm.num_ctx * 2)}",
            )
        )

    return checks, needed


def _round_up(tokens: int) -> int:
    """Next whole 1024, because that is how these are conventionally set."""
    return ((tokens // 1024) + 1) * 1024


def report_budget(settings: PipelineSettings, measure: bool = True) -> int:
    """Print the capacity report. Returns an exit code: 1 if any check failed."""
    event_tokens, action_tokens, sample = measure_record_sizes(settings.output_dir)
    prompt_tokens = estimate_tokens(system_prompt_for(settings))

    provider_cls = PROVIDER_REGISTRY.get(settings.llm.provider, BaseLLMProvider)
    print(f"Provider    {settings.llm.provider} ({settings.llm.model})")
    print(
        f"Backend     constrained decoding: {provider_cls.constrained_decoding}, "
        f"thinking channel: {provider_cls.thinking_channel}"
    )
    print(f"Context     num_ctx {settings.llm.num_ctx}, system prompt {prompt_tokens} tokens")
    print(f"Generation  num_predict {settings.llm.num_predict}, timeout {settings.llm.timeout}s")
    source = f"measured from {sample} stored records" if sample else "schema defaults, no archive to measure"
    print(f"Records     event ~{event_tokens} tokens, action item ~{action_tokens} ({source})")

    for note in provider_cls.unsupported_settings(settings.llm):
        print(f"\n⚠️  {note}")

    tokens_per_second = None
    if measure:
        print("\nMeasuring throughput with one short generation...", flush=True)
        tokens_per_second = measure_throughput(settings)
        if tokens_per_second:
            print(f"Throughput  ~{tokens_per_second:.1f} tokens/second")
            if tokens_per_second < CONTENDED_TOKENS_PER_SECOND:
                print(
                    "            ⚠️  unusually low - another run is probably holding the\n"
                    "                server. Every figure below is scaled from this, so\n"
                    "                re-measure when the machine is idle before acting on it."
                )
        else:
            print("Throughput  could not be measured (is the server reachable?)")
    else:
        print("\nThroughput  not measured (--no-measure)")

    checks, needed = build_checks(
        settings,
        event_tokens=event_tokens,
        action_tokens=action_tokens,
        tokens_per_second=tokens_per_second,
    )

    print()
    failed = [c for c in checks if not c.ok]
    for check in checks:
        print(f"  {'✅' if check.ok else '❌'} {check.name}: {check.detail}")

    if failed:
        print("\nTo align them:")
        for check in failed:
            if check.remedy:
                print(f"    {check.remedy}")

    if tokens_per_second:
        _print_estimate(settings, tokens_per_second, needed)

    return 1 if failed else 0


def _print_estimate(settings: PipelineSettings, tokens_per_second: float, needed: int) -> None:
    """Wall clock for the archive, from the sizes actually seen in it.

    Deliberately bracketed rather than given as one number. Response length is
    the thing that varies most between messages, and a single figure would be
    read as a promise.
    """
    from email_to_disk.storage import MailboxStorage

    count = len(MailboxStorage(settings.output_dir).list_email_dirs())
    if not count:
        return
    typical = 600 / tokens_per_second
    worst = min(settings.llm.num_predict, needed) / tokens_per_second
    print(
        f"\n{count} message(s): roughly {count * typical / 3600:.1f}h at a typical "
        f"600-token response, {count * worst / 3600:.1f}h if every message filled the "
        f"budget. Real runs land between the two, nearer the first."
    )
