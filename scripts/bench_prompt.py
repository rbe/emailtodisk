#!/usr/bin/env python3
"""Measure what a prompt actually extracts, and diff it against the last time.

Why this exists. Every vocabulary finding in this project was measured by hand
and most of them cost a wrong turn: entry 38 by a 40-message sample whose size
was never justified, bug 39 by a partial production run, bug 42 by fixtures -
with a false alarm caused by a `temperature: 0.1` nobody noticed - and bug 49 by
a two-message probe written in a scratch directory. Fixing bugs 39 and 42 took
five rounds of "change the prompt, re-run the corpus, squint at pass/fail",
because pass/fail is what the fact tests report and *distribution* is what the
question is about.

The pieces to answer it already existed and nothing joined them: the fact corpus
(feature 23), the
expectations beside it, and `report`'s aggregation over stored analyses. This
joins them and adds the two things that were missing - a record stamped with the
prompt and the settings that produced it, and a diff.

**The stamp is the point, not a nicety.** A measurement whose prompt and
temperature are unknown cannot be compared to anything, and this project has
already lost a day to exactly that. Two records taken under an identical stamp
that disagree are reporting nondeterminism, and this says so rather than letting
it read as a change.

**Measured noise floor, and it is not zero.** Two runs taken *two days apart*
under an identical stamp - same prompt id, same extraction schema id,
temperature 0.0, seed 0, same model - disagreed on one fixture:
`explicit_request` gave `{'deadline': 2}` once and `{'deadline': 1}` the other
time. Two runs taken minutes apart, same day, same server process, agreed
**exactly**.

So: within a session the corpus behaves deterministically, and across sessions
it does not. Something outside the stamp moves - a reloaded model, a different
KV cache state, a runtime upgrade - and the stamp cannot see it. The practical
rule is therefore about *when* the arms were run, not just how many times:
**compare arms taken in the same session**, and treat a one-event difference
against an older record as noise until a same-session pair confirms it.

(An earlier note in this project's history asserted determinism outright and
licensed single-run diffs against any record. That was wrong, and this
instrument is what caught it - which is the argument for the stamp restated in a
way nobody can wave away.)

Lives in `scripts/` because it imports the test corpus, and the package must not
depend on `tests/`. If it ever earns promotion to a command, the corpus moves
into the package first.

    make bench                                    # measure, save, diff vs latest
    make bench ARGS="--label after-fix"
    make bench ARGS="--list"
    make bench ARGS="--compare before after"
    make bench ARGS="--compare before"   # vs the newest record

**Two arms, one instrument (`--src`).** ``--src DIR`` measures the package in
another checkout's ``src/`` - a ``git worktree`` of the commit before the change
- with *this* checkout's corpus and *this* script. Both arms then see the same
fixtures, including ones added with the change, and both record the same
things. Without it the before arm is the old commit's own script over the old
corpus, and the diff can compare only the fixtures both records share; it does
that, and lists the rest apart, but a fixture written for the change then has no
before at all.

    make bench BASE=COMMIT ARGS="--label before-x"
    make bench ARGS="--label after-x"

**What a diff calls shared.** A group both records measured, from fixture
inputs that are byte-identical where both records say what they were
(``fingerprints``; a record from before they existed is matched by name, and
the diff says so). The distribution and the shares bug 39 is about are printed
twice: over each whole record, and over the shared fixtures only. Only the
second is a before/after.

**Response sizes (bug 99).** Every model call's completion tokens, read off the
provider after the call, and its generation seconds are recorded, and the summary prints max and
p95 against ``num_predict``. When the fallback ladder retries inside one call,
the count is the last attempt's. A synthetic corpus is short mail: these are a
floor for the default, not the default; the archive run's ``summarize`` prints
the same count per call over the whole archive.

**`relate` (wave 114).** ``--relate fixtures`` puts the pairs in
``tests/fixtures/relations.py``, whose verdicts are known, to the adjudicator
alone, and records recall and outcomes. ``--dump-reply-edges ARCHIVE`` writes a
sample of an archive's reply-edge pairs (tier 1: a header edge, paired by kind)
to ``.bench/``, reading the index only; ``--relate THAT_FILE`` then asks the
adjudicator about each, without writing ``relations.json``. With ``--src`` the
same pairs go to an older adjudicator, so only the judge differs between arms.

Needs a local model. The extraction corpus is 22 analysed units; at the 20-40 s
a unit earlier records show, 10-15 minutes a run. Run `corpus budget` first if
that number matters.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import os
import sqlite3
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _source_tree(argv: list[str]) -> Path:
    """The ``src/`` to import the package from: ``--src``, else this checkout's.

    Read before argparse because it has to be on ``sys.path`` before the first
    package import below.
    """
    for index, arg in enumerate(argv):
        if arg == "--src" and index + 1 < len(argv):
            return Path(argv[index + 1]).expanduser().resolve()
        if arg.startswith("--src="):
            return Path(arg.split("=", 1)[1]).expanduser().resolve()
    return REPO / "src"


SRC = _source_tree(sys.argv[1:])
if not (SRC / "email_to_disk" / "__init__.py").is_file():
    raise SystemExit(
        f"--src {SRC}: no email_to_disk package there. Point it at a checkout's src/."
    )
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(SRC))

from email_to_disk.analysis.analyzers import StructuredAnalyzer  # noqa: E402
from email_to_disk.analysis.analyzers.structured import system_prompt_for  # noqa: E402
from email_to_disk.analysis.prompts import extraction_schema_id, prompt_id  # noqa: E402
from email_to_disk.analysis.schema import precision_for  # noqa: E402
from email_to_disk.llm import create_provider  # noqa: E402
from email_to_disk.settings import PipelineSettings  # noqa: E402
from email_to_disk.archive.storage import ArchiveStorage  # noqa: E402
from tests.fixtures.corpus import (  # noqa: E402
    as_summarize_asks,
    fixture_fingerprints,
    group_for_folder,
    materialise_fact_corpus,
)
from tests.fixtures.expectations import (  # noqa: E402
    EXPECTATIONS_BY_GROUP,
    SUBJECT_FOR,
    Observed,
    observe,
    problems,
)

#: Where records live. Untracked: these are measurements of a working tree, not
#: documentation, and committing every one would bury the few worth keeping.
#: The directory is shared with `make testdata`'s wipeable `.bench/mailbox/`;
#: this script only writes `corpus-{label}/`, `sources-{label}/`,
#: `reply-edges-{label}.json` and `{label}.json`.
BENCH_DIR = REPO / ".bench"

#: Settings that change what comes back. A record carrying these can be compared
#: to another; one without them cannot, which is how a `temperature: 0.1` run got
#: compared against a `temperature: 0.0` one and read as a regression (bug 42).
STAMPED_SETTINGS = (
    "provider",
    "model",
    "temperature",
    "top_p",
    "enable_thinking",
    "num_predict",
    "num_ctx",
    "seed",
)


def code_stamp(src: Path = SRC) -> dict:
    """Which code was measured: the ``src`` tree and the commit it is checked out at."""

    def git(*args: str) -> str:
        try:
            done = subprocess.run(
                ["git", "-C", str(src), *args],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    # The tool image has no Git, so make bench passes the commit of the src/
    # that it measures, with -dirty when src/ has changes.
    given = os.environ.get("BENCH_CODE", "")
    commit = given.removesuffix("-dirty") or git("rev-parse", "--short", "HEAD")
    dirty = (
        given.endswith("-dirty")
        if given
        else bool(git("status", "--porcelain", "--", "."))
    )
    return {
        "src": "this checkout" if src == REPO / "src" else str(src),
        "commit": commit,
        "dirty": dirty,
    }


def stamp(settings: PipelineSettings) -> dict:
    """What produced a measurement, in enough detail to compare two of them."""
    prompt = system_prompt_for(settings)
    return {
        "prompt_id": prompt_id(
            prompt, settings.analysis.prompt_dir or None, settings=settings
        ),
        "extraction_schema_id": extraction_schema_id(),
        "strategy": StructuredAnalyzer.name,
        "llm": {name: getattr(settings.llm, name, None) for name in STAMPED_SETTINGS},
        "code": code_stamp(),
    }


def group_for(folder_name: str) -> str | None:
    return group_for_folder(folder_name)


def verdict_for(
    group: str,
    kinds: dict,
    amounts: list,
    currencies: list,
    precisions: list | None = None,
    observed: Observed | None = None,
) -> list[str]:
    """What the corpus's own expectations say about one group's result.

    The rule itself is ``expectations.problems``, shared with the fact tests:
    a second copy here is how ``precisions`` went unchecked until
    feature 30 - the fact
    tests checked it and this, the instrument used to decide whether a prompt
    change helped, did not. ``observed`` carries the rest (quotes, action
    items, the module 9 fields, participants); without it only what the
    positional arguments describe is checked, as before ``observed`` existed.
    """
    seen = replace(
        observed or Observed(),
        kinds=frozenset(kinds),
        amounts=frozenset(amounts),
        currencies=frozenset(currencies),
        precisions=frozenset(precisions or ()),
    )
    expected = EXPECTATIONS_BY_GROUP[group]
    if observed is None:
        # The old signature: no observation of quotes, counts or the new
        # fields, so asserting on them would fail every group for nothing.
        expected = replace(
            expected,
            quoted=frozenset(),
            not_quoted=frozenset(),
            min_action_items=0,
            max_action_items=None,
            payment_direction="",
            payment_state="",
            decision_outcome="",
            mentioned=frozenset(),
            never_sender=frozenset(),
        )
    return problems(expected, seen) or ["ok"]


class RecordingProvider:
    """A provider that remembers each call's completion tokens and seconds.

    Delegates everything, attribute writes included, so the analyzer cannot
    tell it from the provider it wraps. The counts are the provider's own
    ``last_completion_tokens`` and ``last_generation_seconds``, reset before
    each call so a call that reports nothing reads 0 rather than the previous
    call's number.
    """

    def __init__(self, inner) -> None:
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "calls", [])

    def __getattr__(self, name: str):
        return getattr(self._inner, name)

    def __setattr__(self, name: str, value) -> None:
        setattr(self._inner, name, value)

    def _timed(self, method, *args, **kwargs):
        inner = self._inner
        for counter, zero in (
            ("last_completion_tokens", 0),
            ("last_generation_seconds", 0.0),
        ):
            if hasattr(inner, counter):
                setattr(inner, counter, zero)
        began = time.perf_counter()
        outcome = "ok"
        try:
            return method(*args, **kwargs)
        except Exception as exc:
            outcome = type(exc).__name__
            raise
        finally:
            self.calls.append(
                {
                    "tokens": _count(getattr(inner, "last_completion_tokens", 0)),
                    "generation_seconds": round(
                        float(_count(getattr(inner, "last_generation_seconds", 0.0))), 2
                    ),
                    "wall_seconds": round(time.perf_counter() - began, 2),
                    "outcome": outcome,
                }
            )

    def generate_structured(self, *args, **kwargs):
        return self._timed(self._inner.generate_structured, *args, **kwargs)

    def generate(self, *args, **kwargs):
        return self._timed(self._inner.generate, *args, **kwargs)

    def take_calls(self) -> list[dict]:
        taken = list(self.calls)
        self.calls.clear()
        return taken


def _count(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return value


def percentile(values: list[float], share: float) -> float:
    """Nearest-rank percentile; 0 for no values. p95 of 20 calls is the 19th largest."""
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def response_sizes(calls: list[dict], num_predict, timeout=None) -> dict:
    """Max and p95 completion tokens over every call, and the rate behind them."""
    tokens = [c["tokens"] for c in calls if c.get("tokens")]
    rates = [
        c["tokens"] / c["generation_seconds"]
        for c in calls
        if c.get("tokens") and c.get("generation_seconds")
    ]
    median_rate = round(percentile(rates, 0.5), 1) if rates else 0.0
    return {
        "calls": len(calls),
        "counted": len(tokens),
        "max_tokens": max(tokens) if tokens else 0,
        "p95_tokens": percentile(tokens, 0.95),
        "median_tokens": percentile(tokens, 0.5),
        "truncated": sum(1 for c in calls if c.get("outcome") == "ResponseTruncated"),
        "failed": sum(
            1 for c in calls if c.get("outcome") not in ("ok", "ResponseTruncated")
        ),
        "median_tokens_per_second": median_rate,
        "num_predict": num_predict,
        # How long num_predict tokens take at the median rate: what `timeout
        # covers num_predict` is asking, from measured rather than assumed speed.
        "seconds_for_num_predict": round(num_predict / median_rate)
        if num_predict and median_rate
        else None,
        "timeout": timeout,
    }


def _payload(analysis, group: str, seconds: float, calls: list[dict]) -> dict:
    seen = observe(analysis)
    kinds = dict(
        sorted(collections.Counter(str(e.kind.value) for e in analysis.events).items())
    )
    amounts = sorted(seen.amounts)
    precisions = sorted({precision_for(e.date) for e in analysis.events})
    currencies = sorted(seen.currencies)
    seen = replace(seen, precisions=frozenset(precisions))
    return {
        "seconds": seconds,
        "events": len(analysis.events),
        "kinds": kinds,
        "subtypes": sorted({e.subtype for e in analysis.events if e.subtype}),
        "precisions": precisions,
        "amounts": amounts,
        "currencies": currencies,
        "action_items": len(analysis.action_items),
        "payment_directions": list(seen.payment_directions),
        "payment_states": list(seen.payment_states),
        "decision_outcomes": list(seen.decision_outcomes),
        "participants": [list(p) for p in seen.participants],
        "calls": calls,
        "verdict": verdict_for(
            group, kinds, amounts, currencies, precisions, observed=seen
        ),
        "records": _record_lines(analysis),
        # Requests the analyzer added because the model wrote them only as an
        # action item (wave 123). A group can pass on them, so the count is what
        # still says how often the model itself skipped rule 5. getattr: a
        # package from before wave 123 (--src) has no such field.
        "added_requests": sum(
            1 for e in analysis.events if getattr(e, "added_from", "") == "action_item"
        ),
    }


def _record_lines(analysis) -> list[str]:
    """Each event and action item as one line: kind, stated fields, description, quote."""
    lines = []
    for event in analysis.events:
        stated = [
            str(
                getattr(getattr(event, name, ""), "value", getattr(event, name, ""))
                or ""
            )
            for name in ("payment_direction", "payment_state", "decision_outcome")
        ]
        stated = [value for value in stated if value and value != "unstated"]
        extra = f" ({', '.join(stated)})" if stated else ""
        quote = getattr(getattr(event, "source", None), "quote", "") or ""
        lines.append(
            f'event {event.kind.value}{extra}: {event.description} | "{quote[:80]}"'
        )
    for item in analysis.action_items:
        quote = getattr(getattr(item, "source", None), "quote", "") or ""
        lines.append(f'action item: {item.description} | "{quote[:80]}"')
    return lines


def with_model_of(provider, settings: PipelineSettings) -> PipelineSettings:
    """The settings with the model that the AI service named, for the stamp.

    Not `llm.settings_of`: a package from before the AI service (--src) has none,
    and its settings name the model themselves.
    """
    resolved = getattr(provider, "settings", None)
    return settings if resolved is None else replace(settings, llm=resolved)


def measure(settings: PipelineSettings, label: str) -> dict:
    """Analyse every fact fixture once and return a stamped record."""
    archive = BENCH_DIR / f"corpus-{label}"
    sources = BENCH_DIR / f"sources-{label}"
    run_settings = replace(settings, output_dir=archive)
    materialise_fact_corpus(archive, sources, run_settings)
    provider = RecordingProvider(create_provider(settings.llm))
    settings = with_model_of(provider, settings)
    provider.check_health()
    provider.take_calls()
    analyzer = StructuredAnalyzer()
    storage = ArchiveStorage(archive)
    asked = as_summarize_asks(storage, analyzer)

    groups: dict[str, dict] = {}
    distribution: collections.Counter = collections.Counter()
    started = time.perf_counter()

    for unit_dir in storage.list_unit_dirs():
        group = group_for(unit_dir.name)
        if group is None or group in groups:
            # The first unit of a group is the one measured, as the fact test's
            # `_for` reads it: `answered_request`'s request, not its reply.
            # Until 18 November the bench kept the last one, so a record from
            # before then measured that group on the reply.
            continue
        ctx = storage.load_unit(unit_dir)
        if ctx is None:
            continue
        began = time.perf_counter()
        analysis = analyzer.analyze(asked(ctx), provider, settings)
        groups[group] = _payload(
            analysis,
            group,
            round(time.perf_counter() - began, 1),
            provider.take_calls(),
        )
        print(
            f"  {group:<26} {groups[group]['seconds']:>5}s  {groups[group]['kinds']}",
            flush=True,
        )

    for data in groups.values():
        distribution.update(data["kinds"])
    total = sum(distribution.values())
    every_call = [c for data in groups.values() for c in data["calls"]]
    return {
        "label": label,
        "taken_at": dt.datetime.now().isoformat(timespec="seconds"),
        "seconds": round(time.perf_counter() - started, 1),
        "stamp": stamp(settings),
        "fingerprints": fixture_fingerprints(),
        "groups": groups,
        "distribution": dict(distribution.most_common()),
        "responses": response_sizes(
            every_call,
            getattr(settings.llm, "num_predict", None),
            getattr(settings.llm, "timeout", None),
        ),
        "totals": {
            "events": total,
            # The two shares bug 39 is about, so a later pass can check them
            # without recomputing what "the catch-all" means.
            "other_share": round(distribution.get("other", 0) / total, 3)
            if total
            else 0.0,
            "statement_share": round(distribution.get("statement", 0) / total, 3)
            if total
            else 0.0,
            "failing": sorted(g for g, d in groups.items() if d["verdict"] != ["ok"]),
        },
    }


def record_path(label: str) -> Path:
    return BENCH_DIR / f"{label}.json"


def save(record: dict) -> Path:
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    path = record_path(record["label"])
    path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path


def load(label: str) -> dict:
    path = record_path(label)
    if not path.is_file():
        raise SystemExit(f"No record named '{label}'. Try --list.")
    return json.loads(path.read_text(encoding="utf-8"))


def records() -> list[tuple[str, str]]:
    """``(label, taken_at)`` for every stored record, newest first."""
    if not BENCH_DIR.is_dir():
        return []
    found = []
    for path in BENCH_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or "taken_at" not in data:
            continue  # a dumped pair file, not a record
        found.append((str(data.get("label", path.stem)), str(data.get("taken_at", ""))))
    return sorted(found, key=lambda pair: pair[1], reverse=True)


def _mode(record: dict) -> str:
    return str(record.get("mode") or "extraction")


def _stamp_differences(before: dict, after: dict) -> list[str]:
    lines = []
    for key in (
        "prompt_id",
        "extraction_schema_id",
        "strategy",
        "prompts_id",
        "schema_id",
        "pairs_id",
    ):
        was, now = before["stamp"].get(key), after["stamp"].get(key)
        if was != now:
            lines.append(f"  {key}: {was} -> {now}")
    for key in STAMPED_SETTINGS:
        was = before["stamp"]["llm"].get(key)
        now = after["stamp"]["llm"].get(key)
        if was != now:
            lines.append(f"  llm.{key}: {was} -> {now}")
    was_code, now_code = (
        before["stamp"].get("code") or {},
        after["stamp"].get("code") or {},
    )
    if was_code.get("commit") != now_code.get("commit"):
        lines.append(
            f"  code: {was_code.get('commit') or 'unrecorded'} -> {now_code.get('commit') or 'unrecorded'}"
        )
    return lines


def _ordered_groups(before: dict, after: dict) -> list[str]:
    """Every group either record has: the corpus's order first, then the rest."""
    present = set(before["groups"]) | set(after["groups"])
    known = [g for g in SUBJECT_FOR if g in present]
    return known + sorted(present - set(known))


def shared_groups(before: dict, after: dict) -> tuple[list[str], list[str], bool]:
    """``(shared, differing, by_name_only)``.

    Shared: both records measured the group, from the same input where both
    recorded it. Differing: both measured it, and the inputs differ, so it is
    not a before and after of one fixture. ``by_name_only`` says that at least
    one record carries no fingerprints - a record from before they existed -
    and names alone were trusted.
    """
    was_prints, now_prints = before.get("fingerprints"), after.get("fingerprints")
    by_name_only = not (was_prints and now_prints)
    shared, differing = [], []
    for group in _ordered_groups(before, after):
        if group not in before["groups"] or group not in after["groups"]:
            continue
        if not by_name_only and was_prints.get(group) != now_prints.get(group):
            differing.append(group)
        else:
            shared.append(group)
    return shared, differing, by_name_only


def _distribution(record: dict, groups: list[str]) -> collections.Counter:
    counted: collections.Counter = collections.Counter()
    for group in groups:
        counted.update(record["groups"][group]["kinds"])
    return counted


def _shares(counted: collections.Counter) -> tuple[int, float, float]:
    total = sum(counted.values())
    if not total:
        return 0, 0.0, 0.0
    return (
        total,
        round(counted.get("other", 0) / total, 3),
        round(counted.get("statement", 0) / total, 3),
    )


def diff(before: dict, after: dict) -> str:
    """What changed between two records, and whether anything could have."""
    if _mode(before) != _mode(after):
        raise SystemExit(
            f"'{before['label']}' is a {_mode(before)} record and '{after['label']}' a "
            f"{_mode(after)} one; they measure different things."
        )
    if _mode(after) == "relate":
        return relate_diff(before, after)
    out = [
        f"\n{before['label']} ({before['taken_at']})  ->  {after['label']} ({after['taken_at']})\n"
    ]

    changes = _stamp_differences(before, after)
    if changes:
        out.append("What was different:")
        out.extend(changes)
    else:
        # Same prompt, same settings. Any difference below is the model not
        # being deterministic, not an effect - and reading it as an effect is
        # how a fixture "regression" got blamed on a fix that was working.
        out.append(
            "Nothing in the stamp differs: same prompt, same schema, same settings.\n"
            "Any difference below is nondeterminism, not an effect of a change."
        )
    out.append("")

    shared, differing, by_name_only = shared_groups(before, after)
    out.append(f"Fixtures both records measured ({len(shared)}):")
    if by_name_only:
        out.append(
            "  (matched by name: a record without fingerprints cannot say its inputs\n"
            "   were the same; the older fixtures are unchanged since they were added)"
        )
    for group in shared:
        was, now = before["groups"][group], after["groups"][group]
        moved = was["kinds"] != now["kinds"]
        verdict_was = was["verdict"] == ["ok"]
        verdict_now = now["verdict"] == ["ok"]
        if verdict_was and not verdict_now:
            mark = "REGRESSED"
        elif verdict_now and not verdict_was:
            mark = "FIXED    "
        elif moved:
            mark = "changed  "
        else:
            mark = "         "
        out.append(f"  {mark} {group:<26} {was['kinds']}")
        if moved:
            out.append(f"{'':<38} -> {now['kinds']}")
        if not verdict_now:
            out.append(f"{'':<38}    {'; '.join(now['verdict'])}")

    if differing:
        out.append("")
        out.append("Same name, different input - not compared:")
        for group in differing:
            out.append(f"  {group:<26} {after['groups'][group]['verdict']}")

    for record, other in ((before, after), (after, before)):
        alone = [
            g
            for g in _ordered_groups(before, after)
            if g in record["groups"] and g not in other["groups"]
        ]
        if not alone:
            continue
        out.append("")
        out.append(f"Only in {record['label']} - not compared ({len(alone)}):")
        for group in alone:
            data = record["groups"][group]
            mark = "ok  " if data["verdict"] == ["ok"] else "FAIL"
            out.append(f"  {mark} {group:<26} {data['kinds']}")
            if data["verdict"] != ["ok"]:
                out.append(f"{'':<38}{'; '.join(data['verdict'])}")

    out.append("")
    out.append("Whole records (not a before/after when the fixture sets differ):")
    out.append(f"  distribution   {before['distribution']}")
    out.append(f"              -> {after['distribution']}")
    for key in ("events", "other_share", "statement_share"):
        was, now = before["totals"][key], after["totals"][key]
        arrow = "" if was == now else f"   ({was} -> {now})"
        out.append(f"  {key:<15}{now}{arrow}")
    out.append(
        f"  failing        {after['totals']['failing'] or 'none'}"
        f"   (was {before['totals']['failing'] or 'none'})"
    )

    was_counted, now_counted = (
        _distribution(before, shared),
        _distribution(after, shared),
    )
    out.append("")
    out.append(f"On the {len(shared)} shared fixtures only:")
    out.append(f"  distribution   {dict(was_counted.most_common())}")
    out.append(f"              -> {dict(now_counted.most_common())}")
    for name, was, now in zip(
        ("events", "other_share", "statement_share"),
        _shares(was_counted),
        _shares(now_counted),
    ):
        arrow = "" if was == now else f"   ({was} -> {now})"
        out.append(f"  {name:<15}{now}{arrow}")
    failing_was = [g for g in shared if before["groups"][g]["verdict"] != ["ok"]]
    failing_now = [g for g in shared if after["groups"][g]["verdict"] != ["ok"]]
    out.append(
        f"  failing        {failing_now or 'none'}   (was {failing_was or 'none'})"
    )

    for record in (before, after):
        sizes = record.get("responses")
        if sizes:
            out.append(f"  responses {record['label']}: {_sizes_line(sizes)}")
    return "\n".join(out)


def _sizes_line(sizes: dict) -> str:
    line = (
        f"{sizes['calls']} calls, max {sizes['max_tokens']}, p95 {sizes['p95_tokens']}, "
        f"median {sizes['median_tokens']} tokens (num_predict {sizes['num_predict']})"
    )
    if sizes.get("truncated"):
        line += f", {sizes['truncated']} cut off at the cap"
    if sizes.get("median_tokens_per_second"):
        line += (
            f"; {sizes['median_tokens_per_second']} tok/s median, so num_predict takes "
            f"~{sizes['seconds_for_num_predict']}s (timeout {sizes['timeout']})"
        )
    return line


def summary(record: dict) -> str:
    if _mode(record) == "relate":
        return relate_summary(record)
    out = [
        f"\n{record['label']}  {record['taken_at']}  {record['seconds']}s",
        f"  prompt {record['stamp']['prompt_id']} + schema {record['stamp']['extraction_schema_id']}",
        f"  {record['stamp']['llm']}",
    ]
    code = record["stamp"].get("code")
    if code:
        out.append(
            f"  code {code.get('commit') or '?'}{' (dirty)' if code.get('dirty') else ''} from {code.get('src')}"
        )
    out.append("")
    for group, data in record["groups"].items():
        mark = "ok  " if data["verdict"] == ["ok"] else "FAIL"
        out.append(f"  {mark} {group:<26} {data['events']} ev  {data['kinds']}")
        added = data.get("added_requests", 0)
        if added:
            out.append(
                f"{'':<38}{added} request(s) added from action items, not written by the model"
            )
        if data["verdict"] != ["ok"] or added:
            if data["verdict"] != ["ok"]:
                out.append(f"{'':<38}{'; '.join(data['verdict'])}")
            # What the model wrote, so a failure can be read from the record
            # alone. Fixture text only: no record carries archive content.
            for line in data.get("records", []):
                out.append(f"{'':<38}{line}")
    out.append("")
    out.append(f"  distribution   {record['distribution']}")
    out.append(
        f"  other {record['totals']['other_share']:.1%}, "
        f"statement {record['totals']['statement_share']:.1%}, "
        f"{record['totals']['events']} events"
    )
    out.append(f"  failing        {record['totals']['failing'] or 'none'}")
    if record.get("responses"):
        out.append(f"  responses      {_sizes_line(record['responses'])}")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# relate: the adjudicator alone, on pairs held fixed
# ---------------------------------------------------------------------------

#: The columns `adjudicate.CANDIDATE_SQL` hands ``build_prompt``, as the index
#: names them. ``date_filed`` and ``date_check`` arrived in wave 113; an index
#: from before them is read without them, and ``build_prompt`` falls back.
_PAIR_COLUMNS = (
    ("from_path", "fu.path"),
    ("from_unit_date", "fu.date"),
    ("from_ordinal", "fe.ordinal"),
    ("from_kind", "fe.kind"),
    ("from_date", "fe.date"),
    ("from_date_filed", "fe.date_filed"),
    ("from_date_check", "fe.date_check"),
    ("from_description", "fe.description"),
    ("from_quote", "fe.quote"),
    ("to_path", "tu.path"),
    ("to_ordinal", "te.ordinal"),
    ("to_kind", "te.kind"),
    ("to_date", "te.date"),
    ("to_date_filed", "te.date_filed"),
    ("to_date_check", "te.date_check"),
    ("to_description", "te.description"),
    ("to_quote", "te.quote"),
    ("detail", "r.detail"),
)


def dump_reply_edges(archive: Path, limit: int) -> list[dict]:
    """A sample of an archive's reply-edge pairs, read from its index, read-only.

    Tier 1 - a header edge, paired by kind - is the calibration set feature 17
    first put to the adjudicator (20 of 20 rejected). It is not ground truth:
    the edge is a header fact, the pairing a kind rule. So it measures how
    often the judge agrees with the kind rule, and a change in that between two
    adjudicators, not recall. Sampled by a digest of the pair, as `relate`
    samples, so the same archive gives the same pairs every time.
    """
    from email_to_disk.index.schema import index_path

    path = index_path(archive)
    if not path.is_file():
        raise SystemExit(
            f"No index at {path}. Run 'corpus index --archive-dir {archive}' first."
        )
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(all_events)")
        } or {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
        selected = [
            f"{expr} AS {name}"
            for name, expr in _PAIR_COLUMNS
            if not expr.startswith(("fe.", "te.")) or expr.split(".", 1)[1] in columns
        ]
        rows = [
            dict(row)
            for row in conn.execute(
                f"""
                SELECT {", ".join(selected)}
                FROM relations r
                JOIN events fe ON fe.id = r.from_event
                JOIN events te ON te.id = r.to_event
                JOIN units  fu ON fu.id = fe.unit_id
                JOIN units  tu ON tu.id = te.unit_id
                WHERE r.derivation = 'reply-edge'
                """
            )
        ]
    finally:
        conn.close()
    rows.sort(
        key=lambda row: hashlib.blake2b(
            _pair_key(row).encode("utf-8"), digest_size=8
        ).digest()
    )
    return rows[:limit] if limit else rows


def _pair_key(row: dict) -> str:
    return f"{row.get('from_path')}#{row.get('from_ordinal')}|{row.get('to_path')}#{row.get('to_ordinal')}"


def relation_pairs(source: str) -> list[dict]:
    """``[{id, row, answers, outcomes}]`` from the fixture set or a dumped file.

    A dumped file's pairs have no known verdict (``answers`` None).
    """
    if source == "fixtures":
        from tests.fixtures.relations import RELATION_PAIRS

        return [
            {
                "id": pair_id,
                "row": row,
                "answers": answers,
                "outcomes": sorted(outcomes),
            }
            for pair_id, row, answers, outcomes in RELATION_PAIRS
        ]
    path = Path(source)
    if not path.is_file():
        raise SystemExit(
            f"--relate {source}: no such file, and not 'fixtures'. Write it first with "
            "'--dump-reply-edges ARCHIVE --label NAME', which writes .bench/reply-edges-NAME.json "
            "and says how many pairs it wrote."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        {"id": _pair_key(row), "row": row, "answers": None, "outcomes": []}
        for row in data.get("pairs", [])
    ]


def measure_relate(settings: PipelineSettings, label: str, source: str) -> dict:
    """Ask the adjudicator of the package under test about every pair once."""
    from email_to_disk.index import adjudicate

    pairs = relation_pairs(source)
    provider = RecordingProvider(create_provider(settings.llm))
    settings = with_model_of(provider, settings)
    provider.check_health()
    provider.take_calls()
    prompt_dir = settings.analysis.prompt_dir or None
    rendered = [adjudicate.build_prompt(pair["row"], prompt_dir) for pair in pairs]
    started = time.perf_counter()
    results: dict[str, dict] = {}
    every_call: list[dict] = []
    for pair, prompt in zip(pairs, rendered):
        try:
            answer = provider.generate_structured(
                prompt, schema=adjudicate.ADJUDICATION_SCHEMA
            )
            error = ""
        except Exception as exc:  # one failed pair must not cost the run
            answer, error = {}, f"{type(exc).__name__}: {exc}"[:300]
        answer = answer if isinstance(answer, dict) else {}
        calls = provider.take_calls()
        every_call += calls
        results[pair["id"]] = {
            "answers": answer.get("answers") is True,
            "outcome": str(answer.get("outcome") or ""),
            "reason": str(answer.get("reason") or "")[:300],
            "error": error,
            "expected": pair["answers"],
            "expected_outcomes": pair["outcomes"],
            "tokens": calls[-1]["tokens"] if calls else 0,
            "seconds": calls[-1]["wall_seconds"] if calls else 0.0,
        }
        print(
            f"  {pair['id'][:60]:<60} {'yes' if results[pair['id']]['answers'] else 'no '} "
            f"{results[pair['id']]['outcome']}",
            flush=True,
        )
    return {
        "label": label,
        "mode": "relate",
        "source": source,
        "taken_at": dt.datetime.now().isoformat(timespec="seconds"),
        "seconds": round(time.perf_counter() - started, 1),
        "stamp": {
            "prompts_id": hashlib.sha256(
                "\n\0".join(rendered).encode("utf-8")
            ).hexdigest()[:12],
            "schema_id": hashlib.sha256(
                json.dumps(adjudicate.ADJUDICATION_SCHEMA, sort_keys=True).encode(
                    "utf-8"
                )
            ).hexdigest()[:12],
            "pairs_id": hashlib.sha256(
                json.dumps(
                    [p["row"] for p in pairs], sort_keys=True, default=str
                ).encode("utf-8")
            ).hexdigest()[:12],
            "llm": {
                name: getattr(settings.llm, name, None) for name in STAMPED_SETTINGS
            },
            "code": code_stamp(),
        },
        "pairs": results,
        # Before wave 114 the adjudicator was not asked how an answer ended,
        # so "outcome right" means nothing for that arm and is not printed.
        "outcome_asked": "outcome"
        in adjudicate.ADJUDICATION_SCHEMA.get("properties", {}),
        "responses": response_sizes(
            every_call, getattr(settings.llm, "num_predict", None)
        ),
        "totals": relate_totals(results),
    }


def relate_totals(results: dict[str, dict]) -> dict:
    """Confirmed, and - where the verdict is known - recall, false yeses, outcomes."""
    known = {k: r for k, r in results.items() if r.get("expected") is not None}
    positives = [r for r in known.values() if r["expected"]]
    negatives = [r for r in known.values() if not r["expected"]]
    found = [r for r in positives if r["answers"]]
    return {
        "pairs": len(results),
        "confirmed": sum(1 for r in results.values() if r["answers"]),
        "refused": sum(
            1 for r in results.values() if r["answers"] and r["outcome"] == "refused"
        ),
        "failed": sum(1 for r in results.values() if r.get("error")),
        "positives": len(positives),
        "recalled": len(found),
        "false_yes": sum(1 for r in negatives if r["answers"]),
        "negatives": len(negatives),
        "outcome_right": sum(
            1 for r in found if r["outcome"] in r["expected_outcomes"]
        ),
    }


def _relate_totals_line(totals: dict, outcome_asked: bool = True) -> str:
    line = f"{totals['confirmed']}/{totals['pairs']} confirmed"
    if outcome_asked:
        line += f" ({totals['refused']} as refused)"
    if totals["positives"] or totals["negatives"]:
        line += (
            f"; recall {totals['recalled']}/{totals['positives']}, "
            f"false yes {totals['false_yes']}/{totals['negatives']}"
        )
        if outcome_asked:
            line += f", outcome right {totals['outcome_right']}/{totals['recalled']}"
        else:
            line += ", outcome not asked by this adjudicator"

    if totals["failed"]:
        line += f"; {totals['failed']} failed"
    return line


def relate_summary(record: dict) -> str:
    stamp_ = record["stamp"]
    code = stamp_.get("code") or {}
    out = [
        f"\n{record['label']}  {record['taken_at']}  {record['seconds']}s  relate on {record['source']}",
        f"  prompts {stamp_['prompts_id']} + schema {stamp_['schema_id']} over pairs {stamp_['pairs_id']}",
        f"  {stamp_['llm']}",
        f"  code {code.get('commit') or '?'} from {code.get('src')}",
        "",
    ]
    for pair_id, result in record["pairs"].items():
        expected = result.get("expected")
        right = (
            "    "
            if expected is None
            else ("ok  " if result["answers"] == expected else "WRONG")
        )
        out.append(
            f"  {right} {'yes' if result['answers'] else 'no '} {result['outcome']:<10} {pair_id[:70]}"
        )
        if result.get("error"):
            out.append(f"{'':<8}{result['error']}")
    out.append("")
    out.append(
        f"  {_relate_totals_line(record['totals'], record.get('outcome_asked', True))}"
    )
    return "\n".join(out)


def relate_diff(before: dict, after: dict) -> str:
    out = [
        f"\n{before['label']} ({before['taken_at']})  ->  {after['label']} ({after['taken_at']})  relate\n"
    ]
    changes = _stamp_differences(before, after)
    if before["stamp"].get("pairs_id") != after["stamp"].get("pairs_id"):
        out.append(
            "The pairs differ between the two records: this is not one judge against another."
        )
    out.append(
        "What was different:"
        if changes
        else "Nothing in the stamp differs: any flip below is nondeterminism."
    )
    out.extend(changes)
    out.append("")
    shared = [k for k in after["pairs"] if k in before["pairs"]]
    for key in shared:
        was, now = before["pairs"][key], after["pairs"][key]
        if (was["answers"], was["outcome"]) == (now["answers"], now["outcome"]):
            continue
        out.append(
            f"  {'yes' if was['answers'] else 'no '} {was['outcome'] or '-':<10} -> "
            f"{'yes' if now['answers'] else 'no '} {now['outcome'] or '-':<10} {key[:60]}"
        )
    out.append("")
    for name, record in (("before", before), ("after ", after)):
        totals = relate_totals({k: record["pairs"][k] for k in shared})
        out.append(
            f"  {name}  {_relate_totals_line(totals, record.get('outcome_asked', True))}"
        )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--label", default=None, help="Name for this record (default: a timestamp)"
    )
    parser.add_argument(
        "--list", action="store_true", help="List stored records and exit"
    )
    parser.add_argument(
        "--compare",
        nargs="+",
        metavar="LABEL",
        help="Diff two stored records and exit. One label compares it to the newest record.",
    )
    parser.add_argument(
        "--src",
        metavar="DIR",
        help="Measure the package in another checkout's src/ (e.g. a git worktree of the "
        "commit before the change) with this checkout's corpus and this script",
    )
    parser.add_argument(
        "--relate",
        metavar="PAIRS",
        help="Measure relate's adjudicator alone: 'fixtures' for the pairs with known "
        "verdicts in tests/fixtures/relations.py, or a file --dump-reply-edges wrote",
    )
    parser.add_argument(
        "--dump-reply-edges",
        metavar="ARCHIVE",
        help="Write a sample of ARCHIVE's reply-edge pairs to .bench/reply-edges-LABEL.json, "
        "reading its index only, and exit. No model call",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="With --dump-reply-edges: how many pairs (default 100; 0 for all)",
    )
    args = parser.parse_args(argv)

    if args.list:
        for label, taken in records():
            print(f"{taken}  {label}")
        return 0

    if args.dump_reply_edges is not None:
        # Tested for None, not truth: an unset shell variable makes this ""
        # (`--dump-reply-edges "$ARCHIVE"` in a new terminal), and a falsy
        # test then ran an extraction bench under the label and wrote no dump.
        if not args.dump_reply_edges.strip():
            raise SystemExit(
                "--dump-reply-edges needs the archive's path, and it was given an empty one. "
                "Is ARCHIVE set in this shell? Nothing was measured or written."
            )
        name = args.label or "sample"
        rows = dump_reply_edges(Path(args.dump_reply_edges).expanduser(), args.limit)
        BENCH_DIR.mkdir(parents=True, exist_ok=True)
        path = BENCH_DIR / f"reply-edges-{name}.json"
        path.write_text(
            json.dumps(
                {"archive": str(args.dump_reply_edges), "pairs": rows},
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        print(
            f"Wrote {len(rows)} reply-edge pair(s) to {path.relative_to(REPO)}. They hold text from the archive; .bench/ is untracked."
        )
        return 0

    if args.compare:
        # --compare reads two records that already exist; it runs nothing. Given
        # --label as well, the obvious reading is "measure, then compare against
        # that one" - and the silent one is what actually happened, twice in one
        # afternoon: a four-minute run was believed to have happened, and a
        # backwards diff of two old records was read as its result. Refuse
        # rather than pick one of the two meanings.
        if args.label:
            raise SystemExit(
                "--compare only reads records that exist; it never measures. "
                "Run 'bench_prompt.py --label NAME' first (it diffs against the "
                "newest record on its own), or drop --label to compare two "
                "stored records."
            )
        stored = [label for label, _ in records()]
        if len(args.compare) == 1:
            others = [label for label in stored if label != args.compare[0]]
            if not others:
                raise SystemExit("Only one record stored; nothing to compare it to.")
            print(diff(load(args.compare[0]), load(others[0])))
        else:
            print(diff(load(args.compare[0]), load(args.compare[1])))
        return 0

    label = args.label or dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    settings = PipelineSettings.resolve(
        overrides={"output_dir": str(BENCH_DIR / f"corpus-{label}")}
    )

    # Diffed against the newest record of the same kind: a relate record and
    # an extraction record measure different things, and two relate records
    # over different pairs are not one judge against another.
    mode = "relate" if args.relate else "extraction"
    previous = [
        name
        for name, _ in records()
        if _mode(load(name)) == mode
        and load(name).get("source") == (args.relate or None)
    ]
    if args.relate:
        print(
            f"Asking the adjudicator from {SRC} about '{args.relate}' as '{label}'...",
            flush=True,
        )
        record = measure_relate(settings, label, args.relate)
    else:
        print(
            f"Measuring {len(SUBJECT_FOR)} fixtures with {SRC} as '{label}'...",
            flush=True,
        )
        record = measure(settings, label)
    path = save(record)
    print(summary(record))
    print(f"\nSaved {path.relative_to(REPO)}")

    if previous:
        print(diff(load(previous[0]), record))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
