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
