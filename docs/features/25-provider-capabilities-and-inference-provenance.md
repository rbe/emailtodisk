# 25. Provider capabilities, and recording where each fact was computed

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

## What was asked for

> Do Ollama and oMLX work the same now? I'd like to have the same functionality abstracted from
> provider — and later frontier models too.

They do not work the same, and the way they differ is the argument for this page.

## What the differences actually are

| | Ollama | oMLX | OpenAI (stub) |
|---|---|---|---|
| constrained decoding | GBNF compiled from `format` | `response_format: json_schema` via xgrammar | none |
| where deliberation goes | a separate `thinking` field | inside `content` | — |
| `llm.enable_thinking` | **must stay off** — bug 40, an empty answer | **measured to triple recall** | — |
| truncation signals | `done_reason`, `eval_count` | `finish_reason`, `usage.completion_tokens` | none |
| `num_ctx` honoured | yes | no; the server uses its own window | — |
| `--explain` | yes | yes, re-filing `content` as reasoning | no |

The entry that matters is `enable_thinking`. One setting, three meanings — *much better*, *actively
harmful*, *no effect* — selected by a provider the user did not change, and until `c9c0825` nothing
said which you had.

## What has been built already

Two class-level declarations and one classmethod: `constrained_decoding`
(`grammar` / `best_effort` / `none`) and `thinking_channel`
(`in_content` / `separate_channel` / `none`), with `unsupported_settings()` turning them into a
message. `summarize` prints what the configured provider will ignore before the first model call;
`budget` prints the backend's capabilities beside the numbers that depend on them.

That is deliberately the *minimum*: it stops a dead setting being silent. It does not yet let
capabilities decide anything.

## The rest of the capability work

Three things follow directly, and each replaces a hardcoded assumption with a declared fact:

- **`--explain` should refuse on `thinking_channel: none`** rather than producing empty
  `Reasoning` blocks, which is what it did on oMLX before that backend was understood.
- **`budget` should report the guarantee, not just the settings.** A `best_effort` backend gives
  no malformed-output guarantee at all, and that is a more important line than any token count on
  the page. oMLX was `best_effort` in practice — accepting a schema and silently not applying it —
  for the whole first day it was used here.
- **`enable_thinking` should probably default *on* where `constrained_decoding == "grammar"` and
  `thinking_channel == "in_content"`**, because that combination is measured better and the
  current default is off only to protect the backends where it is unsafe. A default that is wrong
  for the configured provider is the same silence in a different place.

## Frontier models: the part that is not an API question

Adding Anthropic or OpenAI properly is not blocked by the interface. It is blocked by a rule.
`create_provider` refuses any non-loopback host, and says why: this pipeline "processes sensitive
personal correspondence", and content "must never leave the machine". `OpenAIProvider` exists but
implements three of the eight methods the local providers do — it is a stub, and the gate has kept
it one.

So the first decision is whether that constraint relaxes at all, and for what. Plausible middle
positions, none of which the code can currently express:

- a hosted model for **synthetic fixtures only**, never for an archive;
- a hosted model for **one stage** (translation, say) and never for extraction;
- a hosted model for an archive the owner has explicitly marked non-sensitive.

Each of those is a policy, and policies belong next to the gate rather than in a user's memory.

## The part worth building even if the answer is "never"

**An `analysis.json` records `model` and `prompt_hash` but not where the inference happened.**

If a hosted provider is ever enabled — even once, even by accident, even for a single message that
failed locally and was retried — nothing on disk distinguishes the records it produced from the
rest. And the question that gets asked afterwards is not "which model wrote this", it is **"which
of my correspondence has left this machine"**. That question is asked exactly once, after the
fact, and it is unanswerable from an artifact that did not record the answer at the time.

This is the same argument as `prompt_hash` in [feature 21](21-prompts-as-files.md), and the same
as [feature 2](02-sidecar-provenance-tracking.md): record *why* and *where* a thing came from at
the moment it is produced, because it cannot be reconstructed later. The difference is that
getting `prompt_hash` wrong costs a re-run, and getting this wrong costs a disclosure the owner
cannot even enumerate.

Concretely, on every record or at least every analysis:

- `provider` and whether it was local, as the gate judged it at the time — not as configuration
  claims now, since configuration changes and the artifact does not;
- enough to answer "list every message whose facts were computed off this machine" as a `report`
  query rather than a forensic exercise.

Note this also makes the local-only guarantee *auditable* rather than merely enforced. Today the
guarantee rests on a gate that has never been wrong; with this, an archive can be asked to prove
it, which is a different and stronger claim.

## Open questions

- **Does the gate's verdict belong on every record, or once per analysis?** Once per analysis is
  cheaper and almost always right; per record matters only if a single message can be split across
  providers, which is exactly what a "retry remotely on local failure" feature would introduce.
  That feature does not exist, and this field is one of the reasons to think carefully before it
  does.
- **What about the translator?** It already writes provenance front matter naming the stage and
  the language pair. It does not name the provider. Same argument, smaller blast radius.
- **Is `is_local_for` the right thing to record?** It answers "was the host loopback", which is
  not quite "did the content stay on this machine" — a loopback proxy forwarding to a hosted API
  would satisfy it. Worth deciding whether the recorded value is the gate's verdict or something
  stronger.

## Depends on

- `c9c0825` for the capability declarations this builds on.
- [2](02-sidecar-provenance-tracking.md) and [21](21-prompts-as-files.md) for the provenance
  argument, of which this is the highest-stakes instance.

---

## What shipped

**The provenance half, in schema 6.** The capability half shipped earlier (`c9c0825`); the
question this page called "worth building even if the answer is never" is now answered on every
analysis.

`EmailAnalysis` gains three fields: `inference_provider`, `inference_host`, and `inference_local`.
`report` folds them into an `Inference:` section and `--json` carries them under `provenance`, so
"list every message whose facts were computed off this machine" is a query rather than a forensic
exercise — the thing this page asked for.

Four decisions, three of them the page's own open questions:

- **Per analysis, not per record**, as the page argued. Per record only matters if one message can
  be split across providers, and nothing does that. The page is right that this field is a reason
  to think carefully before anything does.
- **The gate's verdict, stamped by the gate.** `create_provider` records the verdict it just
  reached onto the provider it returns, and the analyzer copies it off the provider rather than
  recomputing it from settings. Configuration changes and an artifact does not; recomputing would
  let a later config edit change the answer an artifact already gave.
- **It records what it means, and not more.** The page asks whether `is_local_for` is the right
  thing to record, since it answers "was the host loopback" rather than "did the content stay
  here" — a loopback proxy forwarding to a hosted API satisfies it. Nothing stronger is available
  without heroics, so the verdict is stored *with* `inference_host` beside it and named for what
  it is, letting a reader judge instead of trust.
- **Unknown is a third state, not False.** `inference_local` is `bool | None`, the 5→6 migration
  leaves it `None`, and `report` counts "unrecorded" separately from "on this machine". Folding
  the two would let an archive claim a guarantee it has no evidence for — which is the failure
  this page exists to prevent, pointed at ourselves.

**No re-run.** These fields are in `ANALYSIS_JSON_SCHEMA`, the storage contract, not in
`EXTRACTION_JSON_SCHEMA`, so `prompt_id` is unchanged and nothing became stale.

**Still open from this page:** the policy question at the top — whether the local-only constraint
should relax for fixtures, for one stage, or for an archive marked non-sensitive. Nothing here
relaxes it. And the translator still names the stage and the language pair in its front matter
without naming the provider; same argument, smaller blast radius.

