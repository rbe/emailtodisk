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
([feature 23](../docs/features/23-fixtures-covering-every-fact.md)), the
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

    uv run python scripts/bench_prompt.py                   # measure, save, diff vs latest
    uv run python scripts/bench_prompt.py --label after-fix
    uv run python scripts/bench_prompt.py --list
    uv run python scripts/bench_prompt.py --compare before after
    uv run python scripts/bench_prompt.py --compare before   # vs the newest record

Needs a local model and takes a few minutes: seven messages at whatever your
machine currently does. Run `email-pipeline budget` first if that number matters.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "src"))

from email_to_disk.analysis.analyzers import get_analyzer  # noqa: E402
from email_to_disk.analysis.analyzers.structured import system_prompt_for  # noqa: E402
from email_to_disk.analysis.prompts import extraction_schema_id, prompt_id  # noqa: E402
from email_to_disk.analysis.schema import precision_for  # noqa: E402
from email_to_disk.llm import create_provider  # noqa: E402
from email_to_disk.settings import PipelineSettings  # noqa: E402
from email_to_disk.archive.storage import ArchiveStorage  # noqa: E402
from tests.fixtures.corpus import group_for_folder, materialise_fact_corpus  # noqa: E402
from tests.fixtures.expectations import EXPECTATIONS_BY_GROUP, SUBJECT_FOR  # noqa: E402

#: Where records live. Untracked: these are measurements of a working tree, not
#: documentation, and committing every one would bury the few worth keeping.
#: The directory is shared with `make testdata`'s wipeable `.bench/mailbox/`;
#: this script only writes `corpus-{label}/` and `{label}.json`.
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


def stamp(settings: PipelineSettings) -> dict:
    """What produced a measurement, in enough detail to compare two of them."""
    prompt = system_prompt_for(settings)
    return {
        "prompt_id": prompt_id(prompt, settings.analysis.prompt_dir or None, settings=settings),
        "extraction_schema_id": extraction_schema_id(),
        "strategy": settings.analysis.strategy,
        "llm": {name: getattr(settings.llm, name, None) for name in STAMPED_SETTINGS},
    }


def group_for(folder_name: str) -> str | None:
    return group_for_folder(folder_name)


def verdict_for(
    group: str, kinds: dict, amounts: list, currencies: list, precisions: list | None = None
) -> list[str]:
    """What the corpus's own expectations say about one group's result.

    ``precisions`` was missing until [feature 30](../docs/features/30-time-of-day-on-records.md)
    needed it, and its absence was silent: `FactExpectation` has carried a
    ``precisions`` field since the corpus was built, the model-backed tests
    check it, and this - the instrument used to decide whether a prompt change
    helped - did not. A fixture asserting `minute` precision therefore came back
    "ok" without the precision having been looked at once.
    """
    expected = EXPECTATIONS_BY_GROUP[group]
    problems = []
    missing = expected.kinds - set(kinds)
    if missing:
        problems.append(f"missing {sorted(missing)}")
    missing_precisions = expected.precisions - set(precisions or ())
    if missing_precisions:
        problems.append(f"precision missing {sorted(missing_precisions)}")
    forbidden = expected.forbidden_kinds & set(kinds)
    if forbidden:
        problems.append(f"forbidden {sorted(forbidden)}")
    if expected.amounts - set(amounts):
        problems.append(f"amounts missing {sorted(expected.amounts - set(amounts))}")
    if expected.currencies - set(currencies):
        problems.append(f"currencies missing {sorted(expected.currencies - set(currencies))}")
    return problems or ["ok"]


def measure(settings: PipelineSettings, label: str) -> dict:
    """Analyse every fact fixture once and return a stamped record."""
    from dataclasses import replace

    archive = BENCH_DIR / f"corpus-{label}"
    sources = BENCH_DIR / f"sources-{label}"
    run_settings = replace(settings, output_dir=archive)
    materialise_fact_corpus(archive, sources, run_settings)
    provider = create_provider(settings.llm)
    provider.check_health()
    analyzer = get_analyzer(settings.analysis.strategy)
    storage = ArchiveStorage(archive)

    groups: dict[str, dict] = {}
    distribution: collections.Counter = collections.Counter()
    started = time.perf_counter()

    for unit_dir in storage.list_unit_dirs():
        group = group_for(unit_dir.name)
        if group is None:
            continue
        ctx = storage.load_unit(unit_dir)
        if ctx is None:
            continue
        began = time.perf_counter()
        analysis = analyzer.analyze(ctx, provider, settings)
        kinds = dict(sorted(collections.Counter(e.kind.value for e in analysis.events).items()))
        amounts = sorted({e.amount for e in analysis.events if e.amount is not None})
        precisions = sorted({precision_for(e.date) for e in analysis.events})
        currencies = sorted({e.currency for e in analysis.events if e.currency})
        distribution.update(kinds)
        groups[group] = {
            "seconds": round(time.perf_counter() - began, 1),
            "events": len(analysis.events),
            "kinds": kinds,
            "subtypes": sorted({e.subtype for e in analysis.events if e.subtype}),
            "precisions": precisions,
            "amounts": amounts,
            "currencies": currencies,
            "action_items": len(analysis.action_items),
            "verdict": verdict_for(group, kinds, amounts, currencies, precisions),
        }
        print(f"  {group:<26} {groups[group]['seconds']:>5}s  {kinds}", flush=True)

    total = sum(distribution.values())
    return {
        "label": label,
        "taken_at": dt.datetime.now().isoformat(timespec="seconds"),
        "seconds": round(time.perf_counter() - started, 1),
        "stamp": stamp(settings),
        "groups": groups,
        "distribution": dict(distribution.most_common()),
        "totals": {
            "events": total,
            # The two shares bug 39 is about, so a later pass can check them
            # without recomputing what "the catch-all" means.
            "other_share": round(distribution.get("other", 0) / total, 3) if total else 0.0,
            "statement_share": round(distribution.get("statement", 0) / total, 3) if total else 0.0,
            "failing": sorted(g for g, d in groups.items() if d["verdict"] != ["ok"]),
        },
    }


def record_path(label: str) -> Path:
    return BENCH_DIR / f"{label}.json"


def save(record: dict) -> Path:
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    path = record_path(record["label"])
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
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
        found.append((str(data.get("label", path.stem)), str(data.get("taken_at", ""))))
    return sorted(found, key=lambda pair: pair[1], reverse=True)


def _stamp_differences(before: dict, after: dict) -> list[str]:
    lines = []
    for key in ("prompt_id", "extraction_schema_id", "strategy"):
        was, now = before["stamp"].get(key), after["stamp"].get(key)
        if was != now:
            lines.append(f"  {key}: {was} -> {now}")
    for key in STAMPED_SETTINGS:
        was = before["stamp"]["llm"].get(key)
        now = after["stamp"]["llm"].get(key)
        if was != now:
            lines.append(f"  llm.{key}: {was} -> {now}")
    return lines


def diff(before: dict, after: dict) -> str:
    """What changed between two records, and whether anything could have."""
    out = [f"\n{before['label']} ({before['taken_at']})  ->  {after['label']} ({after['taken_at']})\n"]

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

    for group in SUBJECT_FOR:
        was = before["groups"].get(group)
        now = after["groups"].get(group)
        if was is None or now is None:
            out.append(f"  {group:<26} {'(only in one record)'}")
            continue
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

    out.append("")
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
    return "\n".join(out)


def summary(record: dict) -> str:
    out = [
        f"\n{record['label']}  {record['taken_at']}  {record['seconds']}s",
        f"  prompt {record['stamp']['prompt_id']} + schema {record['stamp']['extraction_schema_id']}",
        f"  {record['stamp']['llm']}",
        "",
    ]
    for group, data in record["groups"].items():
        mark = "ok  " if data["verdict"] == ["ok"] else "FAIL"
        out.append(f"  {mark} {group:<26} {data['events']} ev  {data['kinds']}")
        if data["verdict"] != ["ok"]:
            out.append(f"{'':<38}{'; '.join(data['verdict'])}")
    out.append("")
    out.append(f"  distribution   {record['distribution']}")
    out.append(
        f"  other {record['totals']['other_share']:.1%}, "
        f"statement {record['totals']['statement_share']:.1%}, "
        f"{record['totals']['events']} events"
    )
    out.append(f"  failing        {record['totals']['failing'] or 'none'}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--label", default=None, help="Name for this record (default: a timestamp)")
    parser.add_argument("--list", action="store_true", help="List stored records and exit")
    parser.add_argument(
        "--compare",
        nargs="+",
        metavar="LABEL",
        help="Diff two stored records and exit. One label compares it to the newest record.",
    )
    args = parser.parse_args(argv)

    if args.list:
        for label, taken in records():
            print(f"{taken}  {label}")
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
    settings = PipelineSettings.resolve(overrides={"output_dir": str(BENCH_DIR / f"corpus-{label}")})

    previous = [name for name, _ in records()]
    print(f"Measuring {len(SUBJECT_FOR)} fixtures as '{label}'...", flush=True)
    record = measure(settings, label)
    path = save(record)
    print(summary(record))
    print(f"\nSaved {path.relative_to(REPO)}")

    if previous:
        print(diff(load(previous[0]), record))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
