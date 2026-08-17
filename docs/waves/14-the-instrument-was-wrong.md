# The instrument was wrong

Twenty-odd commits that move the pipeline from Ollama to a second local backend, take the prompts out of Python, and build three instruments the project did not have — and which spend most of their time finding that the thing being measured was fine and the measuring was broken. Part of the development log split described in [`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## The shape of almost everything here

A run over the owner's archive was slow and lossy, and every fix in this episode began as a
hypothesis about the model and ended somewhere else:

| symptom | blamed on | actually |
|---|---|---|
| 4096 tokens, zero characters returned | the model repeating itself | deliberation in a field we never read |
| grammar-constrained output arriving as prose | the model ignoring instructions | a schema the server accepted and did not apply |
| a complete answer discarded after 37 minutes | a runaway generation | our own guard, checked before parsing |
| a setting that tripled recall doing nothing | — | never wired into that provider |
| a fixture regressing after a fix | the fix | `temperature: 0.1` |
| a record vanishing under the grammar | the grammar | thinking, the other variable in the same comparison |

Six findings, and not one of them is the model behaving badly. That is the thread worth carrying
out of this episode: when a local pipeline looks slow or lossy, the instrument is the first
suspect, and this project's instruments had never been checked against each other.

## Two bugs from one server log

[Bugs 40 and 41](../bugs/llm.md) came out of a single Ollama log the owner pasted, and share one
cause: **we let the model's defaults decide things we thought we controlled.**

`qwen3.5` is a thinking model, and Ollama splits such a model's output into a `thinking` field and
a `response` field. `_post` read `response` and nothing else, so a call could spend its whole
budget deliberating and return an empty string — reported as "0 characters of partial JSON", which
is the tell that distinguishes it from a runaway. Worse, that silent failure then climbed the
fallback ladder into its free-form tier, the one place the model is *free* to deliberate: one short
email cost three generations and about seven minutes. Sending `"think": false` fixed it, with the
rejection path checked **before** the schema branch — otherwise a rejected `think` reads as a
rejected schema and sends the ladder after a problem that does not exist. The same ordering trap as
the `TimeoutError`/`OSError` clauses, and it has the same kind of test.

The quieter one: `options` never set the repetition penalties, so `qwen3.5`'s
`presence_penalty = 1.5` applied to grammar-constrained JSON — where repeated keys and closing
braces are the format rather than a flaw, and penalising them penalises finishing. Pinned neutral
and always sent, so a future model's Modelfile cannot leak in either.

## A second backend, and what it took to trust it

The owner wanted oMLX alongside Ollama. Preflight failed because `provider` was still `ollama`
while `host` pointed at an OpenAI-compatible path, so `check_health` asked for Ollama's
`/api/tags` and got a 404.

The interesting part is what switching to `provider: openai` would have done. That class is
`is_local = False`, carries no base URL, and talks to api.openai.com — reaching a server *more*
local than Ollama would have required `allow_remote_providers=true`, the same flag that permits a
hosted API, on a pipeline whose hard requirement is that correspondence never leaves the machine.
The gate was right to refuse; there was simply no honest path. `OMLXProvider` is that path, and it
satisfies the gate the way Ollama does — from the host — so loopback is allowed and `192.168.x` is
still refused with the flag untouched.

Then the schema turned out not to be enforced. oMLX **accepted** `response_format: json_schema`
and silently ignored it, falling back to prompt injection; the server said so in a log line the
owner found. The repair was two upstream packaging defects in the `xgrammar` wheel — a dist-info
with no `RECORD`, so the loader could not find the native library sitting in its own package, and
a dylib linking `@rpath/libtvm_ffi.dylib` with no `LC_RPATH` at all. `scripts/fix-omlx-xgrammar.sh`
repairs both, idempotently.

**The test that proved it is the one worth remembering.** Well-formed output under thinking-off
proves nothing — the model may simply have complied. The discriminating test is to leave thinking
**on**, which previously produced pure prose, and check the first character. Under a real grammar
the model *cannot* emit prose. It returned JSON.

## Prompts become files, and a way to read the model's mind

The structured prompt reached a working form over **twelve** recorded `--explain` iterations,
which is the feature that made this episode's prompt work possible at all.

`summarize --explain N` runs the pipeline's own prompts with the thinking channel open and writes
what the model says it is doing. Its design rests on a measurement: under the schema grammar the
model emits *no deliberation at all* — the answer is its entire output — so a trace on the
production path returns nothing worth reading. `--explain` therefore runs with the grammar off, and
explains **the prompt, not a run**. That limit is printed in the report header, because a
diagnostic whose caveats live only in its source will be over-read.

It paid for itself on its first message, finding two prompt gaps no statistic could show: the
`language` field was underspecified enough that the model reasoned its way from `de` to `German` to
`Deutsch` at real token cost, and whether the subject line may be quoted was left to a guess.

Prompts then left Python entirely ([feature 21](../features/21-prompts-as-files.md)). All seven
live in `src/email_to_disk/prompts/*.md` with `string.Template`, so `$name` is the placeholder and
`{` means nothing — the JSON body is written the way it will be read, rather than with every brace
doubled. `analysis.prompt_dir` tries a variant without touching the repo, and schema 5's
`prompt_hash` plus `--redo-changed-prompt` turn a prompt edit from "re-run 434 messages" into
"re-run the stale ones".

Each template was generated **from** the live output of the function it replaced and asserted to
render back byte-for-byte. That check earned its keep immediately: a first pass replaced short
sample values in rendered text, `"TS"` matched inside `"ITS"`, and the prose prompt became
`ANALYZE ... IN Id ORIGINAL LANGUAGE`. The trap is that verifying with the same value you
substituted hides it perfectly — the corruption round-trips. Every prompt now has a test asserting
one *placeholder-free* phrase survived, which is a check that structurally cannot.

## Three instruments the project did not have

**`dedupe`.** Export walks the UIDs of one IMAP folder and never compared `message_id` to
anything, so a message present under two UIDs became two complete exports: 13 of the owner's 434,
each analysed twice and each event landing in the timeline twice. Two refusals carry the command —
a matching Message-ID is not enough to act on, so bodies must agree too, and nothing is deleted,
only moved into the hidden `.superseded-` area. The archive went to 422.

**`budget`.** Five numbers govern whether a run completes — the schema's own limits,
`num_predict`, `num_ctx`, `timeout`, and how fast the machine actually is — and every one was
chosen in isolation. Measured over 38 real events, a response filling the schema's limits needs
~4330 tokens against a `num_predict` of 4096, so **truncation was a design outcome** for any rich
message. It found a third misalignment within a minute of existing: `response_reserve_tokens` was
1024 while `num_predict` was 8192, so chunks were sized on the assumption an answer fits in 1024.
A contended reading is flagged rather than reported flat — the first live measurement read
3.6 tok/s because a run held the server, and planning against that would have inflated every
estimate sixfold.

**`control`.** Long runs collide with wanting the machine back. A control file, not a daemon: this
needs one bit of state shared between a process and a terminal, and a daemon adds a lifecycle, a
pidfile, an orphan and a log for the same one bit. Checked between messages, which is the only
place it can be — a model call is a blocking HTTP request that cannot be suspended part-way. The
pause message says the thing most likely to disappoint: **pausing frees the GPU, not its memory.**
`Ctrl-C` became graceful in the same change, and that fixed a real silent fault — an interrupted
run skipped the timeline write, so `MASTER_TIMELINE.md` described the run *before* the one just
interrupted.

## Fixtures that test facts, and the bug they found immediately

All 21 existing fixture groups tested **transport** — encodings, charsets, malformed headers.
None tested what the model should get *out* of a message, and measuring showed the cost: `request`
and `other` were produced zero times, and so were month- and year-precision dates. Bug 39 is
entirely about `other`, so the signal the prompt work most needed was the one no local test could
see. Forwarded messages had no fixture at all, though `forwarded_text` exists because "forwarded
mail is often where the substance is".

Seven groups closed those gaps, with expectations that assert **facts, never prose** — a golden
`analysis.json` would pin the model's wording, so every prompt change would rewrite every golden
file. They found [bug 42](../bugs/analysis.md) on their first run.

That bug's `payment` half is closed, and how is the point: the `--explain` trace caught the model
paraphrasing the definition aloud as *"payment is money transferred/demanded"* — reading the first
clause and dropping the rest, which is where "an invoice" and "falling due" lived. **The words did
not need changing, their order did.**

## What the fixtures cost to trust

Two process failures, both more expensive than the bug they obscured.

`config.json` carried `temperature: 0.1` against a documented default of `0.0` whose comment says,
in as many words, that any non-zero temperature loses the property that a diff between two runs
means the data or the code changed. A fixture appeared to regress after the `payment` fix — a
reasonable argument for reverting a fix that works. At temperature 0 it passes, and the three real
failures reproduce exactly. **No measurement taken before that was attributable**, including four
in this episode.

And the dropped record was blamed on the grammar for a day. The `--explain` trace differs from a
production run in *two* ways — grammar **and** thinking — and only one was ever varied. Holding
the grammar constant:

```
grammar ON, think OFF (production)   302 tokens   1 event
grammar ON, think ON                 444 tokens   3 events
```

Without deliberation the model reads the first sentence and stops. The `enable_thinking: false`
that caused it was added in this same episode, correctly, back when oMLX was ignoring the schema —
and became expensive the moment xgrammar was repaired, which was noted at the time as
"belt-and-braces" and not tested.

## Providers now say what they can do

That setting was never wired into the Ollama provider at all, where it must stay off (bug 40) and
where it would have done nothing, silently. A knob meaning *much better*, *actively harmful* and
*no effect* depending on a provider the user did not change is worse than no knob. Providers now
declare `constrained_decoding` and `thinking_channel`, `summarize` prints what the configured
provider will ignore before the first model call, and `budget` prints the backend's capabilities
beside the numbers that depend on them.

[Feature 25](../features/25-provider-capabilities-and-inference-provenance.md) carries the rest,
including the half that is not an API question: `analysis.json` records `model` and `prompt_hash`
but not **where the inference happened**, and the question asked afterwards is not "which model
wrote this" but "which of my correspondence left this machine".

## Afterwards

Four commits landed after this episode was first written up, and they belong to it.

`control` grew to cover every long stage — `convert`, `export` and `translate`, not just
`summarize` (`847f697`). Doing `convert` forced two changes worth knowing: the wait needed a lock,
so four workers announce one pause rather than four, and the memory caveat had to become
stage-specific, because "the model stays loaded" is true of `summarize` and false of `convert`,
which runs OCR and genuinely does return the whole machine.

`control --unload` released the weights (`d017dbe`), which is what "I need computing power for
other things" usually means. Measured on oMLX: `loaded=2 mem=6.25GB` before, `loaded=1 mem=0.00GB`
after. The endpoint was found by reading the server's own `openapi.json` rather than guessing —
which also produced `/v1/models/status`, and so produced the measurement.

And a documentation audit found the tracker still carrying **a diagnosis this episode disproved**:
[bug 42](../bugs/analysis.md) said the dropped record was lost "between the reasoning and the
constrained emission" long after that had been shown to be thinking, not the grammar. Corrected,
and worth noting as its own instance of the pattern above — the write-up was an instrument too, and
it was wrong.

That audit also found the fifth instrument fault of this episode, and the only one **no run could
have exposed**: `prompt_hash` covered the rendered prompt but not `EXTRACTION_JSON_SCHEMA`, so a
schema edit changed the question while leaving every stored hash identical — and
`--redo-changed-prompt` answered "nothing is stale", correctly, to the wrong question. Filed as
[bug 46](../bugs/analysis.md) and fixed by digesting both halves. The pattern holds to the end:
the faults above were caught because some output looked wrong, and this one produces no output at
all. Its symptom is a re-run that does not happen, and the suite was green before the fix as well
as after — five tests had to be written that hold the prompt text constant and edit only the
schema. The cost was one forced re-analysis of the archive, since every hash written before it
mismatches.

## What was deliberately not done

- **No daemon**, for `control`. A file carries one bit; a daemon carries a lifecycle.
- **No prompt revert.** The owner's twelve-iteration rewrite dropped four rules that had been
  added against measurement, and four tests pinned their exact phrasing. The tests were re-pointed
  at the guarantees rather than the wording, because the replacement was derived empirically and
  the earlier phrasing was not.
- **No `MAX_EVENTS` reduction**, though it would make the schema fit a 4096 budget. It would cap
  genuine extraction from the longest threads; raising `num_predict` costs nothing for a typical
  message, since it is a ceiling and not a target.
- **The `request`/`deadline` dispute is left open.** "Send me X by the 12th" is both, the
  vocabulary does not say which wins, and the fixture expectation may be the thing that is wrong.
