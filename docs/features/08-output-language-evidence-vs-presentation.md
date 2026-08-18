# 8. Output language: source language throughout

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

**Decided.** Extraction stays in the source language for every field. No translated variant is
stored.

---

**The rule.** Every field of a record — `gist`, `description`, `subtype`, quotes, everything —
stays in the language of the source text. Nothing is translated during analysis. Both analyzers
already implement this; the only work left is wording (below).

**The consequence the owner has accepted.** `MASTER_TIMELINE.md` aggregates every event across
every message into one date-ordered document (`analysis/render.py`). A mailbox with German and
English messages produces a timeline where entries switch language row to row. That is accepted,
not a bug to fix later.

**Why `TARGET_LANGUAGE` does not touch this.** In `settings.py`, `TARGET_LANGUAGE` resolves to
exactly one setting: `translation.target_language`. The only reader of that setting is
`translator.py`. Analysis never consults it — `timeline_summarizer.py` accepts a
`target_language` parameter and ignores it, and `analysis/analyzers/prose.get_system_prompt`
accepts one and ignores it too, each keeping the old call signature working while doing nothing
with the value. This decision means the analysis stage keeps that behavior rather than changing
it: `TARGET_LANGUAGE` stays scoped to `translator.py`, and translation of presentation fields
remains a separate, user-owned step that runs after `translator.py` is modernised
([feature 1](01-modernise-translator.md)).

**Remaining work: unify the prompt wording.** The two analyzer strategies state the same rule in
different words:

- `structured.SYSTEM_PROMPT`, rule 1: *"Work ENTIRELY in the source language of the text. Never
  translate anything, least of all quotes."*
- `prose.get_system_prompt`: *"CRITICAL MANDATE: Write your ENTIRE response in the same language
  as the input. Do not translate anything."*

Both mean the same thing and should say the same thing. Pick one phrasing and use it in both
prompts, so the rule is stated once and identically rather than reconstructed independently in
two files.

**Considered and rejected: dual-store, language chosen at render time.** The earlier version of
this document proposed storing presentation fields in the source language *and* an optional
translated set (a schema 3 addition), with `render` choosing which to emit — the same way it
already chooses `--kinds` and `--include-unverified`. Rejected: it is more machinery than the
owner wants for this, and translation is being handled separately, as its own pass once
`translator.py` is modernised, rather than folded into the extraction schema.

---

## What shipped, and the two things this page had wrong

**This page said the remaining work was wording. It was not.** Commit `41581bf` ("Hardly improved
prompt") had already replaced the structured analyzer's rule — the one quoted above — with an
inline hint on `gist` alone. So at the time this section was written, `description` and `subtype`
carried **no language instruction at all**, against this page's own decided rule that every field
stays in the source language. The page was describing two prompts that disagreed; the code had one
prompt that had stopped saying it.

**The fix is stronger than "pick one phrasing".** The rule is one file,
`prompts/shared_language_rule.md`, substituted into both analyzer system prompts as
`${language_rule}` — the same mechanism `${kind_vocabulary}` already uses, and for the same reason.
Two files stating a rule in the same words today are two files that can be reworded apart
tomorrow, which is exactly what happened here. It honours `--prompt-dir` like any other prompt, so
a variant can be tried without touching the repo.

The `language` field keeps a carve-out, restored from the rule that was lost: it is a tag, not
prose, and a model obeying "never translate anything" without the exception writes `Deutsch` where
the schema wants `de`.

**Placement turned out to matter more than wording, and only a measurement could show it.** Stated
as the *first* rule of `<critical_rules>`, ahead of ZERO INFERENCE, the fact corpus **lost the
`request` event that [bug 42](../bugs/analysis.md)'s fix had won hours earlier** — 17 events down
to 16, `explicit_request` back to failing. Moved to the *end* of the same block with nothing else
changed, the event returned. Measured with [`scripts/bench_prompt.py`](../../scripts/bench_prompt.py):

| | baseline | rule first | rule last |
|---|---|---|---|
| `prompt_id` | `143a175d37fb` | `7c3aea9d83fb` | `46a5ff660053` |
| events | 17 | **16** | 17 |
| `statement` share | 17.6% | 12.5% | **11.8%** |
| failing groups | `forwarded_message` | **+`explicit_request`** | `forwarded_message` |

Against the baseline the shipped version costs nothing and gains twice: the same 17 events and the
same single pre-existing failure, with the `statement` share down from 17.6% to 11.8% — which is
[bug 39](../bugs/analysis.md)'s direction — and one more `payment` correctly typed in
`amounts_and_currencies`.

**One side effect is unexplained and is recorded rather than smoothed over.** `partial_dates` moved
from `{appointment: 1, commitment: 2}` to `{appointment: 3}`. Its expectations pass either way, so
no test notices, and on a seven-message corpus one group's reclassification is not evidence of a
trend in either direction. It is written down here so that if the same shift appears in the owner's
own run it is already a known observation rather than a new mystery.

**What made all of this legible:** two runs an hour apart under an identical stamp came back
byte-identical, so the harness could report the differences above as effects rather than as the
model wobbling. Wave 14 lost a day to the opposite mistake.
