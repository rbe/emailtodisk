# 27. `budget` — making the numbers that govern a run check each other

Built without a prior proposal, so this page was written after the fact — like [19](19-absence-queries.md), because it made decisions of its own. Part of the set indexed in [`docs/features/README.md`](README.md).

---

## The problem

Five settings decide whether a run completes, and **every one of them was chosen in isolation**:

- `MAX_EVENTS` / `MAX_ACTION_ITEMS` — how large a response the schema *permits*;
- `llm.num_predict` — how large one is *allowed to be*;
- `llm.num_ctx` — how much document fits in a chunk;
- `llm.timeout` — how long one generation may take;
- the model and the machine — how fast tokens actually arrive.

Nothing related them, and each mismatch was paid for on a real archive before it was noticed.

## What it found, in order

**The schema permitted responses the budget could not hold.** Measured over 38 real events, an
event serialises to ~113 tokens and an action item to ~87, so a response filling the schema's own
limits of 25 and 15 needs about **4330 tokens** — against a `num_predict` of 4096. Truncation was
therefore a *design outcome* for any message rich enough to approach the caps. Worse, the
truncation error told the user to **lower** `num_predict`, which is right for a repeating model and
exactly backwards here.

**Raising the cap without the clock converts truncation into timeout.** 8192 tokens at ~11 tok/s
needs ~745s against a 600s default, and a read-phase timeout is deliberately never retried — so
the full wall clock is spent either way, in a different way.

**And then it found one nobody had looked for.** Within a minute of existing:
`analysis.response_reserve_tokens` was 1024 while `num_predict` was 8192, so chunks were sized on
the assumption that an answer fits in 1024 tokens. On oMLX that was harmless — the OpenAI protocol
carries no context length, so the server used its own window — but the chunks were sized on a false
premise, and on Ollama the same settings would overflow.

## Decisions worth keeping

**Measured, not assumed, wherever measuring is possible.** Record sizes come from the archive's own
analyses; throughput from one short generation. Constants are the fallback, not the basis — a
planner that will not plan until after the run it is planning is useless, so a fresh mailbox falls
back to the schema's own numbers.

**A contended reading is flagged rather than reported flat.** The first live measurement read
3.6 tok/s because a `summarize` run held the server. Every figure below it is scaled from that, so
presenting it as the machine's speed would have inflated the wall-clock estimate sixfold. Anything
under 6 tok/s now says so and says to re-measure when idle.

**The wall-clock estimate is a bracket, not a number.** Response length varies more between
messages than anything else here, and a single figure would be read as a promise.

**`worst_case_response_tokens()` uses median record sizes, not maxima.** It exists to answer "can a
full response fit", and answering that with worst-case sizes would warn about budgets that are fine.

**The same check runs at the start of `summarize`**, so the arithmetic is stated before the first
model call rather than discovered hours in.

## What it does not check

- **Whether `num_ctx` reaches the server at all.** It does not on oMLX — the OpenAI protocol has no
  such field — so the number governs our chunking and nothing else. `budget` reports the chunk
  budget without saying that the window it is dividing may be fictional.
- **Whether the grammar is real.** `constrained_decoding` is now declared per provider and printed,
  but a `best_effort` backend gives no malformed-output guarantee at all, and that is a more
  important line than any token count on the page. [Feature 25](25-provider-capabilities-and-inference-provenance.md)
  carries this.
- **Memory.** It cannot say whether the model will fit, which is the constraint that actually
  stopped the first oMLX attempt.

It **does** now count the carried-context block. The 22 August audit found it green on a
configuration that overflowed as soon as a chat unit attached its earlier-context section
([B1](../AUDIT-2026-08-22.md)): the body filled the window, the block was attached after the
split, and Ollama shifted rather than refused. [Wave 28](../waves/28-the-budget-did-not-count-the-background.md)
subtracts the wrapped block from the chunk budget and adds a check that exercises one — the
largest in the archive, or a representative chat block when the archive has none.

## Open questions

- **Should it refuse rather than report?** It returns a non-zero exit code when anything is
  misaligned, which is enough for a script and easy to ignore interactively.
- **Should `summarize` refuse to start?** It warns. Given that the schema-versus-budget mismatch
  guarantees failure on rich messages, an opt-in `--strict` that declines to begin is defensible.

## Shipped in

`c84ebfc`, with the startup warning in `228182f`.

**What shipped, later.** The mismatch this page opens with came back in the built-in defaults, not
the code: with no `config.json` the first two checks failed ([bug 99](../bugs/config-cli.md)).
[Wave 143](../waves/143-the-default-answer-was-smaller-than-the-longest-real-one.md) raised
`llm.num_predict` and `analysis.response_reserve_tokens` to 8192 each, chosen from the response
sizes of the owner's archive run, and both checks pass on the defaults.
