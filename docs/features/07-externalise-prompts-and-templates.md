# 7. Externalise prompts and output templates

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**What it is.** Move every prompt and every reader-facing layout out of Python and into a
config directory, one file per prompt:

```
config/<STAGE>/<TASK>/system_prompt.md
config/<STAGE>/<TASK>/<PROMPT_NAME>.md
```

Variables are resolved in the prompt file rather than assembled around it. Three use cases,
in increasing order of who benefits: maintaining the email-analysis prompts; maintaining any
other LLM task the project grows; and templating `MASTER_TIMELINE.md` and `email_summary.md`
so a reader can change what the artifact looks like without reading Python.

Today the prompts are Python string constants in four places — `SYSTEM_PROMPT` and
`build_extraction_prompt` in `analysis/analyzers/structured.py`, `get_system_prompt` and
`build_analysis_prompt` in `analysis/analyzers/prose.py`, and an inline system/user pair in
`translator.py` — and the two Markdown artifacts are built by line-list concatenation in
`analysis/render.py`. Nothing about either is configurable.

**Problem it solves.** The artifacts are the product. Their wording and layout are exactly the
part a non-programmer wants to change, and they are the part that currently requires a source
edit. The same is true of prompt wording, which is the single highest-leverage knob on output
quality and is currently only reachable by editing a module.

**Two requirements that are easy to miss.**

- **Prompt versioning.** Once prompts are editable, `analysis.json` stops being reproducible
  unless it records which prompt produced it. It already carries `model`, `strategy` and
  `generated_at` for exactly this reason; a `prompt_version` fingerprint belongs next to them
  (what it covers is **decided** below). With it, `summarize` can say "142 analyses used an
  older prompt" and re-run only
  those, which makes prompt iteration incremental instead of all-or-nothing against hours of
  local inference. Without it, the project's "`analysis.json` is a versioned artifact, not a
  cache" premise breaks silently — the file still looks authoritative and nothing reports that
  the prompt behind it no longer exists.
- **Escaping must survive templating.** [Bug 32](../bugs/analysis.md) — model-authored text
  reshaping the Markdown, injecting headings and detaching a record from its provenance — was
  fixed by routing *every* model-authored value through `_escaped` or `_code_span` at the point
  of interpolation. Routing those values through a template engine reintroduces the hole unless
  escaping lives in the template layer and is on by default. A template author must not be able
  to forget it, and must not be given a documented way to opt out.

**Recommended mechanism: `string.Template` (`$var`), not Jinja.** No dependency, no expression
evaluation, no sandboxing question to answer. Prompts and templates are data; data should not
be able to execute anything. This is the same argument the project already made against taking
an HTML parser and a JSON Schema validator as dependencies.

**Cost.** Moderate, and mostly mechanical: a small loader with a layered
defaults-then-user-overrides resolution (the shape `PipelineSettings.resolve` already uses), an
auto-escaping substitution wrapper, four prompt call sites, two renderers, and a schema 3 field
for the prompt hash.

**Decided: the hash covers the template before substitution, plus the variable names, plus the
JSON schema.** Three inputs, one fingerprint, stored on `analysis.json` as `prompt_version`:

- the **template text as authored**, before any `$var` is substituted;
- the **names** of the variables it consumed — so adding or dropping a variable is a version
  change even when the surrounding wording is untouched;
- the **JSON schema** handed to the model, because constrained decoding makes the schema part of
  the prompt in everything but name. A changed enum or a changed field description changes the
  output; entry 38 in [`docs/bugs/analysis.md`](../bugs/analysis.md) is exactly a case where the
  schema, not the prose, is the thing that needs editing.

Both alternatives lose, for different reasons:

- **Hashing the file's bytes** makes a reflow, a trailing newline, or a comment edit invalidate
  every stored analysis in the mailbox. Re-running hours of local inference because whitespace
  moved would train the user to ignore the signal, which is worse than not having it.
- **Hashing the resolved prompt** is useless here. Every message substitutes different content
  into the same template, so the hash would differ for every message in a single run. It could
  never distinguish "the prompt changed" from "the content changed" — which is the only question
  the field exists to answer.

With `prompt_version` on the record, `summarize` can report "142 analyses were produced by a
different prompt fingerprint" and re-run **only** those, which makes prompt iteration incremental
instead of all-or-nothing against hours of local inference.

**Decided: bundled defaults are overridden whole-file, not per key**, paired with a
`prompts init` command that writes the current bundled defaults to disk. The user starts *from*
the shipped prompt rather than from an empty file, and keeps the original around to diff against
later. Once a file exists on disk it wins entirely; there is no per-key merge of a user's prompt
with a bundled one, because a prompt is prose — a half-overridden prompt is not a prompt, and
"which sentence came from where" is not a question anyone should have to answer while debugging
model output.

This is the same tradeoff as `--print-config` (see "Smaller items considered" in
[`README.md`](README.md)), and it should be recorded as the same one rather than rediscovered:
whole-file override means **improvements to the bundled defaults are not inherited** by a user
who has customised. The mitigation is not partial merging, it is making regeneration cheap —
`prompts init` can be re-run into a fresh location, and the diff against the customised file
shows exactly what upstream changed and what the user chose to change. `prompt_version` above is
what makes the consequence visible on the record instead of invisible.

---

## What shipped, and where it diverged

**Partly delivered** by [feature 21](21-prompts-as-files.md) (`b978040`, `bf9609f`). The prompt
half is done; the output-template half is not.

| this page proposed | what shipped |
|---|---|
| prompts as editable files | ✅ all seven, `src/email_to_disk/prompts/*.md` |
| `string.Template`, not a template engine | ✅ and for the reason argued here — the JSON body needs no brace-doubling |
| a prompt hash on `analysis.json` | ✅ `prompt_hash`, schema 5 — covering the JSON schema too, after [bug 46](../bugs/analysis.md) |
| override the bundled defaults | ✅ `analysis.prompt_dir`, per prompt name, falling back for anything the directory lacks |
| files under `config/` | ❌ they ship **inside the package**, so an install has them |
| a `prompts init` that writes the defaults out | ❌ `cp` from the package does the same job |
| Markdown output templates as files | ❌ untouched; rendering is still Python |

**One divergence was a real gap, not a preference — now closed.** This page decided the
fingerprint should cover "the template before substitution, the variable names, **and the JSON
schema**". What shipped hashed the *rendered* system prompt — which does capture the template, the
kind vocabulary and the capacity limits, since all three are substituted into it, but **not**
`EXTRACTION_JSON_SCHEMA`.

So a change to the extraction schema that did not touch the vocabulary — adding a field, changing
a `maxItems`, loosening a `required` — left `prompt_hash` identical, and `--redo-changed-prompt`
would not offer to redo anything. `SCHEMA_VERSION` exists but governs *migration* of stored files,
not re-analysis. Nothing detected that the model had been asked a different question.

Filed as [bug 46](../bugs/analysis.md) and fixed as this page prescribed: `prompt_id` digests the
pair — the schema, serialised in declaration order because under constrained decoding that order
is the emission order, and the rendered prompt. The two halves are combined *inside* `prompt_id`
rather than at its three call sites, since a forgotten ingredient is exactly what this was.

**That class of gap is now closed.** [Bug 55](../bugs/analysis.md) folded the
extraction template in, still before substitution. The instruction that filled
`${context}`, the four chunking inputs and the decoding switches were still
outside `prompt_id` ([A5](../AUDIT-2026-08-22.md#a5)/[A6](../AUDIT-2026-08-22.md#a6)).
Left alone by [wave 28](../waves/28-the-budget-did-not-count-the-background.md),
they landed as [wave 29](../waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md):
`prompt_id` now digests all five ingredients in one place.

**Worth keeping for the next reader of this page:** the gap was found by reading this
specification against the shipped code, not by running anything. No run could have found it — the
symptom of a staleness axis that cannot see a change is a re-run that silently does not happen,
and the test suite was green before the fix because nothing tested the half that was missing. A
proposal page is worth auditing against its implementation for exactly this class of divergence.
