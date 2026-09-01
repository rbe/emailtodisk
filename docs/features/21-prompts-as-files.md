# 21. Prompts as files — `analysis.prompt_dir`, `prompt_hash`, `--redo-changed-prompt`

**Status:** Built · **Flags:** `--prompt-dir DIR`, `--redo-changed-prompt` ·
**Schema:** 5 (adds `prompt_hash`)

## The problem it solves

The structured analyzer's prompt reached a working form over **twelve recorded
`--explain` iterations** (`.testdata/improve-structured-system-prompt/EXPLAIN_1..12.md`),
taking the stage from failing analysis to working. Every one of those iterations cost more than it
should have:

- The prompt was a triple-quoted **f-string whose body is JSON**, so every brace in the output
  example had to be doubled. A stray single brace was a `KeyError` at import, not a bad prompt.
- Changing it meant editing Python and committing, so trying a variant against a real archive
  was not a thing you did lightly.
- Nothing recorded which prompt produced which `analysis.json`, so "the prompt changed" meant
  re-running all 434 messages or trusting memory.

## What changed

**All seven prompts are files**, shipped inside the
package (verified present in the built wheel, because a prompt that lives outside the package is
a prompt that is missing from an install):

| file | used by |
|---|---|
| `structured_system.md` | structured analyzer, system message |
| `structured_extraction.md` | structured analyzer, per-chunk user message |
| `prose_system.md` | prose analyzer, system message |
| `prose_analysis.md` | prose analyzer, per-message user message |
| `translation_system.md` | translator, system message |
| `translation_chunk.md` | translator, whole document |
| `translation_chunk_part.md` | translator, one excerpt of several |

The translator's two chunk prompts are two files rather than one file with a conditional: a prompt
file is prose, and a branch is not. The prose analyzer's attachment section is assembled in Python
and passed in as one `${attachments}` value for the same reason — "repeat this block per
attachment" is control flow.

Every template was generated **from** the live output of the function it replaced and asserted to
render back byte-for-byte across varied inputs before being written. That check earned its keep:
a first pass built the templates by replacing short sample values in rendered text, and `"TS"`
matched inside `"ITS"`, producing `ANALYZE ... IN Id ORIGINAL LANGUAGE`. Worse, verifying with the
same value that was substituted hides it perfectly — the corruption round-trips. The templates were
regenerated with sentinels that cannot occur in prose, re-verified against inputs that deliberately
collide (a language pair named `part`/`of`, a subject reading `ITS TS SUBJ`), and every prompt now
has a test asserting one placeholder-free phrase survived intact.

**`string.Template`, not `str.format`.** `$name` is the placeholder and `{` means nothing, so the
JSON example is written exactly as it will be read. That was the single biggest source of friction
and it is now gone. A literal `$` must be written `$$`, and the loader says so by name when it
meets one it cannot resolve.

**The schema-derived parts are still substituted.** `${kind_vocabulary}`, `${max_events}` and
`${max_action_items}` come from `EVENT_KIND_DEFINITIONS`, `MAX_EVENTS` and `MAX_ACTION_ITEMS`, so a
kind added or reworded in the schema still reaches the prompt automatically. This was the property
worth protecting through the move, and a test asserts both halves: that every definition reaches
the rendered prompt, and that none of them appears in the file.

The template was generated *from* the live prompt and asserted to render back byte-for-byte before
it was written, so nothing about the measured prompt changed in the move.

**`analysis.prompt_dir` overrides it.** A directory of prompt files that wins over the packaged
ones, per prompt name, falling back for anything it does not contain. Reachable as `--prompt-dir`.

**`prompt_hash` in `analysis.json`** (schema 5) records which prompt produced each analysis, and
`--redo-changed-prompt` re-analyses only the messages whose hash is not the hash now in force. That
is the flag that turns a prompt edit from "re-run everything" into "re-run what is stale" — the
third staleness axis alongside `--redo-before` (made before an instant) and
`--redo-changed-sources` (built from inputs that have moved).

The hash covers two halves of what was specified as the question: the rendered
prompt **and** `EXTRACTION_JSON_SCHEMA`. Shipping it over the prose alone was [bug 46](../bugs/analysis.md) — a
schema edit that left the vocabulary alone changed what the model was asked while leaving every
stored hash identical. The schema is digested in declaration order rather than sorted, because
under constrained decoding the order of properties is the order of emission.

The remaining ingredients are now in the hash. The extraction template is hashed before substitution
([bug 55](../bugs/analysis.md)), so the instruction that filled `${context}` —
previously `_context_section` in `structured.py` — was invisible to
`--redo-changed-prompt`. The four chunking inputs and the decoding switches sat
on no staleness axis at all. [A5](../AUDIT-2026-08-22.md#a5)/[A6](../AUDIT-2026-08-22.md#a6),
left alone by [wave 28](../waves/28-the-budget-did-not-count-the-background.md),
landed as [wave 29](../waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md):
`prompt_id` now digests five ingredients, and folding them in marked every
stored analysis stale.

The 4→5 migration leaves `prompt_hash` **empty rather than stamping the current hash**. Empty reads
as unknown and counts as stale. Guessing "current" would be the one wrong answer available: it
would skip precisely the messages most likely to need redoing, since they were analysed under
whatever prompt was in force at the time. Unknown costs a re-run; a guess costs a silent lie.

**`--explain` names the prompt it explains** — file path, hash, and the schema half of that hash
in the report header. A trace
that does not say which prompt it came from is unfalsifiable a week later, and after twelve
iterations a week later is exactly when it gets read.

## Trying a variant

```bash
cp src/email_to_disk/prompts/structured_system.md /tmp/variant/
# edit /tmp/variant/structured_system.md - braces are just braces
uv run email-pipeline summarize --explain 1 --prompt-dir /tmp/variant --num-predict 2048 --timeout 900
uv run email-pipeline summarize --prompt-dir /tmp/variant --redo-changed-prompt
```
