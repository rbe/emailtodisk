# 15. A `report` command over the stored analyses

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**What it is.** A command that reads the `analysis.json` files already on disk and reports on
them, with **no LLM calls** — the same shape as the existing `stats` command for attachment
extraction, and the same purity as `render`. Its central output is the **distribution** of the
verification drop rate, not a single aggregate.

**Why a single number is the wrong summary.** Two `summarize` runs now say the same thing. All
figures computed from the run logs:

| | most recent run (419 analysed messages) | previous run (360 messages) |
|---|---|---|
| records | 1025 events, of which 824 verified | 1320 records, of which 1070 verified |
| aggregate drop rate | 19.6% (events) | 18.9% (all records) |
| mean per-message drop rate | 11.4% | 12.0% |
| median per-message drop rate | **0%** | **0%** |
| messages at 0% | **306 of 419** | 260 of 360 |
| messages at 100% | not tabulated | 12 |

The mean and the median tell opposite stories, and do so consistently across both runs. "About
20% of records failed verification" reads as a model that is unreliable everywhere; the median
says the model is exactly right on roughly three quarters of the corpus and the loss is
concentrated in a tail. Those two readings lead to different actions — the first says change the
prompt or the model, the second says go look at the specific handful of messages that failed
outright. A single aggregate cannot distinguish them, which is precisely the argument
`verify.py`'s own docstring makes for reporting drop rate per email in the first place. The
second run also makes the point that the *distribution is stable*: a report that only prints one
aggregate could not have shown that either.

**Run errors are a separate axis, and must not be pooled with them.** In that same run, all 10
failures were `timed out` — not the model producing bad records, but the call never completing.
That is [bug 31](../bugs/llm.md): read-phase timeouts and connection resets escape `_call`'s
retry ladder as bare exceptions. A report that folds those 10 into a quality number reports a
model problem that does not exist, and hides a retry bug that does. "The model answered and the
quote did not check out" and "the call never returned" are different diagnoses and want different
lines in the output.

**Relation to [feature 4](04-extraction-coverage-reporting.md).** Complementary, not overlapping.
Feature 4 instruments the *run* — counters threaded through export and chunking so a silent loss
is visible as it happens. This reads the *artifacts* afterwards, needs no changes to any stage,
and works on data already collected. Feature 4 is the better long-term instrument; this is the
one that can be written today and answers a question about the mailbox that already exists.

**Cost.** Small. A pure function over stored `EmailAnalysis` objects plus a terminal summary;
`VerificationSummary` already carries `total`, `verified`, `unverified`, `low_confidence`,
`missing_sources` and `legacy`, and a `drop_rate` property. Adding a command is one entry in
`cli.COMMANDS`, which generates both the subparser and the interactive menu entry.

**Decided: `report` is its own command, not a flag on `render`.** The two share "no LLM calls"
and they read the same files, but that is where the similarity ends: **`render` writes artifacts;
`report` only reads and summarises.** Different side effects, so different commands. Folding a
read-only summary into the command that rewrites `MASTER_TIMELINE.md` and every
`email_summary.md` means a user who wants to know how the last run went has to invoke a writer to
find out — and has to know that `--report` is safe while the rest of `render` is not. A separate
name keeps "does this touch my mailbox?" answerable from the command itself, and costs one entry
in `cli.COMMANDS`.

**Observed use: a repeatable benchmark.** [Bug 38](../bugs/analysis.md) used `report --json` over a
fixed single month (40 messages) to measure the effect of one change — per-value definitions for
the `kind` vocabulary — against a baseline from the same corpus and the same model (`gemma4:12b`,
temperature 0, seed 0, `num_ctx` 32768), compared on `other` share, verification rate, and (via a
separate quote-overlap pass) fabrication rate. The discipline that made the result trustworthy:
change one variable at a time, keep a baseline copy of `analysis.json` before re-running, and state
predictions before measuring — both of bug 38's predictions turned out wrong, which is only
informative because they were written down first. The same discipline is how a model swap, not
just a prompt change, should be evaluated: fix the corpus and the prompt, change only the model,
and diff the same axes.

**Open question.** Terminal-only, or does it write a Markdown report into the mailbox? A written
report is diffable across runs — genuinely useful for "did the prompt change help?" — but it is
another generated `.md` inside the tree, which is the exact ambiguity
[feature 2](02-sidecar-provenance-tracking.md) exists to remove and
[feature 12](12-text-and-markdown-as-input.md) is blocked on. Note that writing one would also
undercut the distinction just decided above, which is an argument for terminal-only unless the
diffability turns out to matter more.
