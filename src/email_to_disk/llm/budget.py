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

import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace

from email_to_disk.analysis.analyzers.structured import (
    context_overhead_tokens,
    system_prompt_for,
)
from email_to_disk.analysis.schema import (
    MAX_ACTION_ITEMS,
    MAX_EVENTS,
    MAX_PARTICIPANTS,
    TOKENS_PER_ACTION_ITEM,
    TOKENS_PER_ENVELOPE,
    TOKENS_PER_EVENT,
    TOKENS_PER_PARTICIPANT,
)
from email_to_disk.analysis.context_block import split_context
from email_to_disk.analysis.serde import (
    action_item_from_dict,
    action_item_to_dict,
    event_from_dict,
    event_to_dict,
)
from email_to_disk.archive.storage import ANALYSIS_FILENAME, iter_unit_dirs
from email_to_disk.llm import (
    compute_chunk_budget,
    create_provider,
    estimate_tokens,
    resolve_model,
)
from email_to_disk.llm.base import BaseLLMProvider
from email_to_disk.llm.capabilities import (
    can_think,
    constrained_decoding,
    ignored_settings,
)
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


#: Analyses read before the median is called good enough. A median does not
#: need the whole archive, and reading the whole archive is what made this
#: unusable: measured on a synced volume, one directory listing blocked for
#: over 20 seconds, so a preflight that enumerates every attachment never
#: finishes. Reported in the output, so the sample size is never implied.
MAX_SAMPLED_ANALYSES = 250

#: A few KB of carried context is ordinary for a chat unit — three previous
#: messages plus up to six pulled reply targets. The 22 August audit's B1
#: first overflowed at 1100 characters of that block under a tight window,
#: while ``budget`` stayed green because it only sized the bare wrapper.
REPRESENTATIVE_CONTEXT = "x" * 1100


def _analysis_paths(output_dir) -> "Iterator[str]":
    """Stored analyses, without descending into message folders.

    A unit's ``analysis.json`` sits in the unit folder, and every level below
    that is attachments. The folder itself is ``<period>/<unit>`` for chat and
    imports and ``<account>/<folder>/<period>/<unit>`` for mail, so the walk is
    ``iter_unit_dirs``'s, which stops at each unit: a fixed two-level scan
    found no mail at all once every stream had its own directory (wave 92).
    Globbing ``**`` enumerated every attachment - thousands of files, to read a
    few hundred - and did it before printing a single line.

    Tolerant of a tree that does not match: anything unreadable is skipped, and
    finding nothing leaves the caller on the schema's constants, which it
    already reports as such.
    """
    for unit_dir in iter_unit_dirs(output_dir):
        candidate = os.path.join(unit_dir, ANALYSIS_FILENAME)
        if os.path.isfile(candidate):
            yield candidate


def _record_tokens(record: dict) -> int:
    return estimate_tokens(json.dumps(record, ensure_ascii=False))


def measure_record_sizes(output_dir) -> tuple[int, int, int]:
    """``(event_tokens, action_tokens, sample_size)`` from stored analyses.

    Falls back to the schema's constants when the archive has nothing to
    measure - a fresh mailbox has no records, and a planner that refuses to
    plan until after the run it is planning would be useless.
    """
    events: list[int] = []
    actions: list[int] = []
    read = 0
    for path in _analysis_paths(output_dir):
        if read >= MAX_SAMPLED_ANALYSES:
            break
        try:
            data = json.loads(open(path, encoding="utf-8").read())
        except (OSError, json.JSONDecodeError):
            continue
        read += 1
        # Sized with every field: the file leaves empty ones out, the model writes them.
        for record in data.get("events", []):
            events.append(_record_tokens(event_to_dict(event_from_dict(record))))
        for record in data.get("action_items", []):
            actions.append(
                _record_tokens(action_item_to_dict(action_item_from_dict(record)))
            )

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


def _body_paths(output_dir) -> "Iterator[str]":
    """Each unit's ``message_body.txt``, the same walk as analyses."""
    for unit_dir in iter_unit_dirs(output_dir):
        candidate = os.path.join(unit_dir, "message_body.txt")
        if os.path.isfile(candidate):
            yield candidate


def measure_context_tokens(
    output_dir, prompt_dir: str | None = None
) -> tuple[int, int]:
    """Largest wrapped context block in the archive, and how many units had one.

    Falls back to a representative chat block when the archive has none — a
    planner that only sizes the mail path stays green on the configuration
    that overflows the first chat unit.
    """
    sizes: list[int] = []
    for path in _body_paths(output_dir):
        if len(sizes) >= MAX_SAMPLED_ANALYSES:
            break
        try:
            text = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        context, _ = split_context(text)
        if context.strip():
            sizes.append(context_overhead_tokens(context, prompt_dir))
    if sizes:
        return max(sizes), len(sizes)
    return context_overhead_tokens(REPRESENTATIVE_CONTEXT, prompt_dir), 0


def power_state() -> str:
    """How this machine is powered right now, or "" when it cannot be read.

    Not a curiosity. Every figure in this report is scaled from a throughput
    measured on the machine *as it currently is*, and the machine can be in a
    state that halves it. Measured here: 17.2 tokens/second earlier against 5.6
    on battery in Low Power Mode - and the report blamed server contention,
    because that was the only cause it knew how to name.

    macOS only, and silent everywhere else: a preflight that fails because it
    could not read a power setting would be worse than one that omits the line.
    """
    if sys.platform != "darwin":
        return ""

    def _pmset(*args: str) -> str:
        try:
            done = subprocess.run(
                ["pmset", *args], capture_output=True, text=True, timeout=5, check=False
            )
            return done.stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    notes: list[str] = []
    battery = _pmset("-g", "batt")
    if "Battery Power" in battery:
        percent = ""
        for token in battery.split():
            if token.endswith("%;"):
                percent = f" at {token.rstrip(';')}"
                break
        notes.append(f"on battery{percent}")
    elif "AC Power" in battery:
        notes.append("on AC power")

    for line in _pmset("-g").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == "lowpowermode" and parts[1] == "1":
            notes.append("Low Power Mode ON")
    return ", ".join(notes)


@dataclass(frozen=True)
class Throughput:
    """One timed probe: how fast tokens arrive, and how many were never shown.

    ``generated`` is what the backend charged for; ``visible`` is what came
    back as an answer. With deliberation enabled the two diverge sharply, and
    the gap is wall clock the run pays for every message - so it is measured
    here rather than assumed away.
    """

    tokens_per_second: float
    generated: int
    visible: int
    seconds: float

    @property
    def hidden(self) -> int:
        """Tokens generated that never reached the answer."""
        return max(0, self.generated - self.visible)

    @property
    def hidden_share(self) -> float:
        return self.hidden / self.generated if self.generated else 0.0


class _capped:
    """Cap a provider's output for a probe, then put its settings back.

    Thinking is off for the probe too. The rate is the same, and reasoning that
    fills the cap would make the provider ask a second time.

    The probe exists to be *timed*, not read, and it inherits
    ``llm.num_predict`` - 8192 here. With deliberation on that is not a short
    generation: measured on this archive's model, a two-sentence answer cost
    3202 tokens and 160 seconds. A preflight that costs more than the messages
    it is planning for will not be run, and an unrun preflight checks nothing.
    """

    def __init__(self, provider: BaseLLMProvider, max_tokens: int):
        self.provider = provider
        self.max_tokens = max_tokens
        self.original = getattr(provider, "num_predict", 0)
        self.thinks = getattr(provider, "enable_thinking", False)

    def __enter__(self) -> BaseLLMProvider:
        self.provider.enable_thinking = False
        if self.original:
            self.provider.num_predict = min(self.original, self.max_tokens)
        else:
            self.provider.num_predict = self.max_tokens
        return self.provider

    def __exit__(self, *exc) -> None:
        self.provider.num_predict = self.original
        self.provider.enable_thinking = self.thinks


@dataclass(frozen=True)
class Unmeasured:
    """Why the probe produced no rate - the provider's own words, not a guess.

    Falsy, so every caller that asks "did it measure?" reads the answer it
    always did. It exists because the report used to say "is the server
    reachable?" for four different failures, and the one the operator
    could act on - a model the server does not serve, with the list it
    does - was already composed by ``check_health`` and then dropped.
    """

    reason: str

    def __bool__(self) -> bool:
        return False


def measure_throughput(settings: PipelineSettings) -> Throughput | Unmeasured:
    """Decode rate from one short, capped generation, or why it could not run.

    Measured rather than assumed because this is the number that differs
    between an 8-bit and a 4-bit model, between one machine and another, and
    between a cold and a warm model - which is the whole reason the other
    numbers cannot be chosen once and written down.

    The rate is taken from the tokens the backend says it produced, not from
    the length of the answer. Those were the same thing until deliberation was
    enabled; now an answer of 55 tokens can cost 3202, and dividing the visible
    ones by the elapsed time reports a fast machine as a contended one.
    """
    try:
        provider = create_provider(settings.llm)
        provider.check_health()
    except RuntimeError as e:
        return Unmeasured(str(e))

    prompt = (
        "Count slowly from one to sixty in English words, one per line, "
        "and stop when you reach sixty."
    )
    provider.last_completion_tokens = 0
    provider.last_generation_seconds = 0.0
    with _capped(provider, PROBE_TOKENS):
        # perf_counter, not time(): this is a duration, and time() is both
        # non-monotonic and coarse enough that a fast call can measure as zero
        # elapsed - which this function then reports as "could not measure".
        started = time.perf_counter()
        try:
            text = provider.generate(prompt, system_prompt="Answer directly.")
        except Exception as e:
            return Unmeasured(
                f"The server answered the health check, but the probe call failed: {e}"
            )
        elapsed = time.perf_counter() - started

    # The backend's own figure when it reports one: a cold model spends seconds
    # loading weights before it decodes anything, and charging that to decoding
    # made this read 3.5 tokens/second on a machine measuring 8.3 warm - which
    # then failed the timeout check and advised raising a timeout that was fine.
    elapsed = provider.last_generation_seconds or elapsed
    if elapsed <= 0:
        return Unmeasured("The probe call returned in no measurable time.")
    visible = estimate_tokens(text)
    generated = provider.last_completion_tokens or visible
    if not generated:
        return Unmeasured("The probe call returned no text and reported no tokens.")
    return Throughput(
        tokens_per_second=generated / elapsed,
        generated=generated,
        visible=visible,
        seconds=elapsed,
    )


def build_checks(
    settings: PipelineSettings,
    *,
    event_tokens: int,
    action_tokens: int,
    tokens_per_second: float | None,
    context_tokens: int = 0,
) -> tuple[list[Check], int]:
    """``(checks, needed_tokens)`` for the current configuration."""
    needed = (
        MAX_EVENTS * event_tokens
        + MAX_ACTION_ITEMS * action_tokens
        # Declared rather than measured: schema 7 gave every participant a
        # quote, and no stored record has one yet to measure from.
        + MAX_PARTICIPANTS * TOKENS_PER_PARTICIPANT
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
            else f"set analysis.response_reserve_tokens to {budget} in config.json",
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

    try:
        with_context = compute_chunk_budget(
            settings.llm.num_ctx,
            system_prompt=system_prompt_for(settings),
            prompt_overhead_tokens=settings.analysis.prompt_overhead_tokens,
            response_reserve_tokens=reserve,
            extra_input_tokens=context_tokens,
        )
        checks.append(
            Check(
                "context leaves room for a carried block",
                with_context > 0,
                f"{with_context} tokens per chunk after a {context_tokens}-token "
                f"context block, out of num_ctx {settings.llm.num_ctx}",
                ""
                if with_context > 0
                else f"--num-ctx {_round_up(settings.llm.num_ctx * 2)}",
            )
        )
    except ValueError as e:
        checks.append(
            Check(
                "context leaves room for a carried block",
                False,
                str(e).splitlines()[0],
                f"--num-ctx {_round_up(settings.llm.num_ctx * 2)}",
            )
        )

    return checks, needed


def _round_up(tokens: int) -> int:
    """Next whole 1024, because that is how these are conventionally set."""
    return ((tokens // 1024) + 1) * 1024


def _thinks(settings: PipelineSettings) -> bool:
    """Whether the calls of a run ask the model for reasoning first."""
    return settings.llm.enable_thinking and can_think(settings.llm)


def _with_model_in_use(settings: PipelineSettings) -> PipelineSettings:
    """The settings with the model of the AI service, or as they are without one.

    Every check but the rate holds for any model, so a service that does not
    answer costs the report one line and not the report.
    """
    try:
        resolved = replace(settings, llm=resolve_model(settings.llm))
    except RuntimeError as e:
        print("Model       unknown:")
        for line in str(e).splitlines():
            print(f"            {line}")
        return settings
    llm = resolved.llm
    print(f"Model       {llm.model} ({llm.provider}) at {llm.host}")
    print(
        f"Backend     constrained decoding: {constrained_decoding(llm)}, "
        f"thinking: {'on' if _thinks(resolved) else 'off'}"
    )
    return resolved


def report_budget(settings: PipelineSettings, measure: bool = True) -> int:
    """Print the capacity report. Returns an exit code: 1 if any check failed."""
    prompt_tokens = estimate_tokens(system_prompt_for(settings))

    settings = _with_model_in_use(settings)
    print(
        f"Context     num_ctx {settings.llm.num_ctx}, system prompt {prompt_tokens} tokens"
    )
    print(
        f"Generation  num_predict {settings.llm.num_predict}, timeout {settings.llm.timeout}s"
    )
    power = power_state()
    if power:
        print(f"Machine     {power}", flush=True)
    else:
        print("", end="", flush=True)

    # Everything above is configuration and costs nothing. The archive scan is
    # the first thing that touches the disk, and on a synced volume that can
    # take a while - so the settings are on screen before it starts rather than
    # after, and the reader knows what is being waited for.
    event_tokens, action_tokens, sample = measure_record_sizes(settings.output_dir)
    source = (
        f"measured from {sample} stored records"
        if sample
        else "schema defaults, no archive to measure"
    )
    print(
        f"Records     event ~{event_tokens} tokens, action item ~{action_tokens} ({source})"
    )
    context_tokens, context_sample = measure_context_tokens(
        settings.output_dir, settings.analysis.prompt_dir or None
    )
    context_source = (
        f"largest of {context_sample} units with a carried block"
        if context_sample
        else "representative chat block, none in the archive"
    )
    print(f"Carried     context block {context_tokens} tokens ({context_source})")

    for note in ignored_settings(settings.llm):
        print(f"\n⚠️  {note}")

    throughput = None
    tokens_per_second = None
    if measure:
        print(
            f"\nMeasuring throughput with one short generation "
            f"(capped at {PROBE_TOKENS} tokens)...",
            flush=True,
        )
        throughput = measure_throughput(settings)
        if throughput:
            tokens_per_second = throughput.tokens_per_second
            print(
                f"Throughput  ~{tokens_per_second:.1f} tokens/second "
                f"({throughput.generated} tokens in {throughput.seconds:.1f}s)"
            )
            if throughput.hidden_share > 0.25:
                # Free-form generation deliberates; generation under a grammar
                # does not. Said here because the number below is a decode rate
                # either way, and a reader who saw only "120 tokens, 7s" would
                # not know the answer was empty.
                print(
                    f"            {throughput.hidden} of those "
                    f"({throughput.hidden_share:.0%}) never reached the answer - "
                    f"this probe is unconstrained, so the model deliberates in it"
                )
            if tokens_per_second < CONTENDED_TOKENS_PER_SECOND:
                cause = (
                    f"the machine is {power}"
                    if power and ("battery" in power or "Low Power" in power)
                    else "another run is probably holding the server"
                )
                print(
                    f"            ⚠️  unusually low - {cause}.\n"
                    "                Every figure below is scaled from this, so re-measure\n"
                    "                on AC, out of Low Power Mode and otherwise idle before\n"
                    "                acting on it."
                )
        else:
            reason = getattr(throughput, "reason", "")
            if reason:
                print("Throughput  could not be measured:")
                for line in reason.splitlines():
                    print(f"            {line}")
            else:
                print("Throughput  could not be measured (is the server reachable?)")
    else:
        print("\nThroughput  not measured (--no-measure)")

    checks, needed = build_checks(
        settings,
        event_tokens=event_tokens,
        action_tokens=action_tokens,
        tokens_per_second=tokens_per_second,
        context_tokens=context_tokens,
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

    if throughput:
        _print_estimate(settings, throughput, needed)

    return 1 if failed else 0


#: A typical answer, in tokens, before any deliberation is added to it.
TYPICAL_ANSWER_TOKENS = 600


def _print_estimate(
    settings: PipelineSettings, throughput: Throughput, needed: int
) -> None:
    """Wall clock for the archive, from the sizes actually seen in it.

    Deliberately bracketed rather than given as one number. Response length is
    the thing that varies most between messages, and a single figure would be
    read as a promise.

    With ``llm.enable_thinking`` on, reasoning is generated at the same rate and
    can fill ``num_predict``, so the upper figure is taken from there, and a line
    says that the lower one leaves it out.
    """
    from email_to_disk.archive.storage import ArchiveStorage

    count = len(
        ArchiveStorage(settings.output_dir, zone=settings.time_zone).list_unit_dirs()
    )
    if not count:
        return
    rate = throughput.tokens_per_second
    # The probe asks with thinking off. Tokens that still never reached the
    # answer are the reasoning of a server that cannot switch it off. A grammar
    # leaves no room for that, so the overhead counts only without one.
    constrained = constrained_decoding(settings.llm) == "grammar"
    overhead = 1.0
    if not constrained and throughput.hidden_share < 0.95:
        overhead = 1 / (1 - throughput.hidden_share)
    typical = TYPICAL_ANSWER_TOKENS * overhead / rate
    thinks = _thinks(settings)
    longest = settings.llm.num_predict if thinks else needed
    worst = min(settings.llm.num_predict, longest) / rate
    print(
        f"\n{count} message(s): roughly {count * typical / 3600:.1f}h at a typical "
        f"{TYPICAL_ANSWER_TOKENS}-token answer, {count * worst / 3600:.1f}h if every "
        f"message filled the budget. Real runs land between the two, nearer the first."
    )
    if thinks:
        print(
            "            llm.enable_thinking is on: the first figure leaves the "
            "reasoning out, which can take several times the tokens of the answer."
        )
    if overhead > 1.25:
        without = count * TYPICAL_ANSWER_TOKENS / rate / 3600
        print(
            f"            The first figure includes deliberation ({overhead:.1f}x); "
            f"it would be {without:.1f}h without it. Deliberation was measured to "
            f"raise recall, so this is a trade, not waste - see llm.enable_thinking."
        )
    elif throughput.hidden_share > 0.25:
        print(
            f"            The probe spent {throughput.hidden_share:.0%} of its tokens "
            f"deliberating, and this estimate does not include that: the run emits "
            f"under a grammar, which leaves no room for it. Measured, not assumed."
        )
