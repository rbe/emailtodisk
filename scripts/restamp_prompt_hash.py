#!/usr/bin/env python3
"""One-off: translate prose-only ``prompt_hash`` values to the pair digest.

Why this exists. Until `c682ec2` (bug 46) ``prompt_id`` digested the rendered
system prompt alone. It now digests the prompt *and* ``EXTRACTION_JSON_SCHEMA``,
because both decide what the model is asked. Every hash written before that
commit therefore mismatches, and ``summarize --redo-changed-prompt`` offers to
re-analyse the whole archive - correct, and expensive, and mostly unnecessary.

What it does, and the one thing it assumes. A stored hash equal to the
*prose-only* digest of the prompt now in force proves the analysis was produced
under this prompt. It says nothing about the schema in force at the time. So
restamping asserts one thing this script cannot check: **that
EXTRACTION_JSON_SCHEMA has not changed since those analyses were written.** That
is a judgement about your own history, which is why this is a script you run
deliberately rather than a migration in ``store.py`` - and why the pipeline's
own 4->5 migration leaves ``prompt_hash`` empty rather than guessing at it.

If the schema has changed since, do not run this: the re-run is the correct
outcome and this would suppress it.

What it will not do:

- **Never invent a hash.** Only the exact prose-only digest of the current
  prompt is translated. A different prompt, an empty hash, an already-current
  hash and an unreadable file are counted and left alone.
- **Never touch anything but ``prompt_hash``.** The record is loaded as JSON,
  one key is replaced, and it is written back atomically. No migration runs, no
  field is added, ``schema_version`` is untouched.

Dry run by default, like ``dedupe``: reading is free and reversible.

    uv run python scripts/restamp_prompt_hash.py            # report only
    uv run python scripts/restamp_prompt_hash.py --apply    # write
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from email_to_disk.analysis.analyzers.structured import system_prompt_for  # noqa: E402
from email_to_disk.analysis.prompts import extraction_schema_id, prompt_id  # noqa: E402
from email_to_disk.analysis.store import ANALYSIS_FILENAME  # noqa: E402
from email_to_disk.llm import resolve_model  # noqa: E402
from email_to_disk.settings import PipelineSettings  # noqa: E402
from email_to_disk.archive.storage import ArchiveStorage, atomic_write_text  # noqa: E402

#: Analyses older than this carry no prompt_hash at all (see feature 21).
FIRST_SCHEMA_WITH_PROMPT_HASH = 5


def legacy_prompt_id(text: str) -> str:
    """The digest ``prompt_id`` produced before bug 46 - the prompt text alone.

    Kept here rather than in the package: it exists to recognise old files, not
    to produce new ones, and a second hashing function in ``prompts.py`` is
    exactly the sort of thing that gets called by accident.
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


@dataclass
class Report:
    """What one pass found, whether or not it wrote anything."""

    restamped: list[Path]
    already_current: int
    other_prompt: list[tuple[Path, str]]
    no_hash: int
    unreadable: list[tuple[Path, str]]

    @property
    def total(self) -> int:
        return (
            len(self.restamped)
            + self.already_current
            + len(self.other_prompt)
            + self.no_hash
            + len(self.unreadable)
        )


def restamp(settings: PipelineSettings, apply: bool = False) -> Report:
    """Walk the mailbox and translate every prose-only hash of the live prompt."""
    prompt = system_prompt_for(settings)
    old = legacy_prompt_id(prompt)
    new = prompt_id(prompt, settings=settings)

    report = Report(
        restamped=[], already_current=0, other_prompt=[], no_hash=0, unreadable=[]
    )
    storage = ArchiveStorage(settings.output_dir)

    for unit_dir in storage.list_unit_dirs():
        path = unit_dir / ANALYSIS_FILENAME
        if not path.is_file():
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(record, dict):
                raise ValueError(f"top level is {type(record).__name__}, not an object")
        except (OSError, ValueError) as e:
            report.unreadable.append((path, str(e)))
            continue

        stored = str(record.get("prompt_hash", "") or "")
        if stored == new:
            report.already_current += 1
        elif stored == old:
            report.restamped.append(path)
            if apply:
                record["prompt_hash"] = new
                atomic_write_text(
                    path, json.dumps(record, indent=2, ensure_ascii=False) + "\n"
                )
        elif not stored:
            report.no_hash += 1
        else:
            report.other_prompt.append((path, stored))

    _print_report(report, settings, old, new, apply)
    return report


def _print_report(
    report: Report, settings: PipelineSettings, old: str, new: str, apply: bool
) -> None:
    verb = "Restamped" if apply else "Would restamp"
    print(f"\nMailbox     {settings.output_dir}")
    print(
        f"Prompt      {old} (prose only)  ->  {new} "
        f"(the whole question, incl. schema {extraction_schema_id()})"
    )
    print(f"Analyses    {report.total} found\n")

    print(
        f"  {verb:<15} {len(report.restamped):>4}  written under the prompt now in force"
    )
    print(f"  {'already current':<15} {report.already_current:>4}  nothing to do")
    print(
        f"  {'other prompt':<15} {len(report.other_prompt):>4}  genuinely stale, left alone"
    )
    print(
        f"  {'no hash':<15} {report.no_hash:>4}  pre-schema-{FIRST_SCHEMA_WITH_PROMPT_HASH}, "
        f"counts as stale"
    )
    print(f"  {'unreadable':<15} {len(report.unreadable):>4}  left untouched")

    for path, reason in report.unreadable:
        print(f"     ! {path}: {reason}")

    if not report.restamped and not report.already_current:
        print(
            "\nNothing here was written under the current prompt. If you expected otherwise, the "
            "prompt has changed since the run - and then the re-run is the right answer."
        )
    elif apply and report.restamped:
        stale = len(report.other_prompt) + report.no_hash
        print(
            f"\nWritten. `summarize --redo-changed-prompt` will now redo {stale}, not "
            f"{stale + len(report.restamped)}."
        )
    elif apply:
        stale = len(report.other_prompt) + report.no_hash
        print(
            f"\nNothing to restamp - every hash here is already current. "
            f"`summarize --redo-changed-prompt` would redo {stale}."
        )
    elif report.restamped:
        print(
            "\nDRY RUN - nothing was written. Re-run with --apply if, and only if, "
            "nothing the fingerprint now covers has changed since these analyses were "
            "made: EXTRACTION_JSON_SCHEMA, the extraction template, the earlier-context "
            "rule, and the chunking and decoding settings in force. This script cannot "
            "check any of that; a wrong yes silently keeps stale analyses."
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Dry run by default. --apply writes.",
    )
    parser.add_argument(
        "--archive-dir",
        "--dir",
        dest="dir",
        default=None,
        help="Archive directory (default: from config.json)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the translated hashes. Asserts the extraction schema has not "
        "changed since these analyses were produced.",
    )
    args = parser.parse_args()

    overrides = {"output_dir": args.dir} if args.dir else {}
    settings = PipelineSettings.resolve(overrides=overrides)
    # The hash names the kind of model, and only the AI service knows it.
    settings = replace(settings, llm=resolve_model(settings.llm))
    report = restamp(settings, apply=args.apply)
    return 0 if not report.unreadable else 1


if __name__ == "__main__":
    raise SystemExit(main())
