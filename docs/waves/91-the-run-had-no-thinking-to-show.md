# The run had no thinking to show, so it shows its calls

Wave 91: a line per model call, `--show-output` for the model's own words on one run, and
`summarize --explain N --unit`. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The owner asked for a flag that shows the model's thinking while `summarize` or
`import-imap --process` runs. On the production path there is none to show:

- Ollama is sent `"think": false` on every analysis call. Under the schema grammar the model did
  not deliberate at all when it was measured ([bug 40](../bugs/llm.md),
  [feature 20](../features/20-reading-the-models-reasoning.md)).
- On oMLX, thinking silently switches the grammar off ([bug 49](../bugs/llm.md),
  [`docs/backends.md`](../backends.md) section 5).
- The hosted provider ignores thinking.
- Turning thinking on just to watch it would move `prompt_id`. `llm.enable_thinking` is one of its
  inputs whatever the provider, so that run's analyses would be stamped apart from the rest.

What a run did lack was anything between its two lines per unit. "Analyzing" was followed, minutes
later on a long unit, by the elapsed seconds, and nothing in between said whether a call had come
back. Every call is `stream: False`, so nothing arrives before a call ends.

Answering the question also turned up a wrong row in `docs/backends.md`. It said that Ollama with
`llm.enable_thinking` on keeps the grammar *and* deliberates. The Ollama provider never receives
that setting.

## What changed

**A line per model call** (`analysis/progress.py`). After each call returns, the analysis stage
prints `   chunk 2/5 · 812 tokens · 19.8 tok/s · 41.2s`.

- `n` is the number of calls the analyzer plans for the unit: every prompt `chunk_prompts` builds
  across the unit's sources, or 1 for the prose strategy.
- Tokens are the backend's completion count. The rate divides them by the generation seconds the
  backend reported (Ollama's `eval_duration`, oMLX's `total_time`), and is left out when it
  reported none, which the hosted protocol never does. Wall seconds stand beside the rate and are
  never divided into it: a wall-clock rate charges a cold model's load to decoding.
- No text from a message or from the model, ever. The line is a side channel: prompts, written
  files and `prompt_id` are byte-identical with and without it, and a test says so.
- On by default, wherever an analyzer runs: `summarize`, `all`, `import-* --process`, the
  workshop's Redo, `scripts/bench_prompt.py`.

**`--show-output`, for one run**, on `summarize`, `all` and the four import commands with
`--process`. After each call's line it prints the response text as the provider parsed it,
unclipped. Before that it prints any reasoning the backend sent in a field of its own (Ollama's
`thinking`, oMLX's `reasoning_content`), which on this path is normally empty, for the reasons
above.

- Providers now record `last_response_text` and `last_thinking_text` beside their counters. Only
  the analysis layer prints.
- It is `PipelineSettings.show_output`, a per-run flag like `--force`. A `show_output` key in
  `config.json` is reported as unknown and ignored, and no environment variable reaches it. The
  text comes from the correspondence, so the run opens with a one-line notice that it is going to
  the terminal and to any log kept of the run. Nothing it prints is written to a file.
- On an import it is refused without `--process`, and with `--knowledge` on `import-files` and
  `import-url`. Either way no model is called, and a flag that parses and does nothing is the
  defect that produced `--only`.
- With `summarize --explain` it prints what each trace captured, reasoning and answer, as
  `EXPLAIN.json` records them.

**`summarize --explain N --unit FOLDER`** traces exactly the units named, in the order given, at
most N, instead of the first N in archive order. A name resolves, and a missing one is refused
before a provider is built, through the function `summarize --unit` uses
(`pipeline.select_unit_dirs`), so the two cannot disagree about what a name means.

**`docs/backends.md`** now says what the code does with `llm.enable_thinking` on Ollama: nothing,
except move `prompt_id`. Its section 4 no longer claims Ollama's grammar and deliberation coexist
here.

## What it deliberately left alone

- **Streaming.** A count that moves while a chunk runs needs `stream: true` in both local
  providers. The socket timeout would then measure the gap between tokens, so a whole-generation
  deadline would have to replace it. Truncation detection would be rebuilt on the last streamed
  object, and whether oMLX reports usage while streaming is unmeasured. The owner chose not to
  build it, so `--show-output` prints each answer when its call ends.
- **Thinking on the production path.** `llm.enable_thinking` is unchanged, and the Ollama provider
  still ignores it. Ollama's [PR #18479](https://github.com/ollama/ollama/pull/18479), merged on 22
  September 2026, applies the schema only to what follows the thinking. Which release carries it,
  and what it does to extraction here, has not been measured; wiring it is a bench-first change.
- **Whether the grammar holds on the owner's Ollama.** Ollama
  [issue #15260](https://github.com/ollama/ollama/issues/15260) reported that Ollama 0.20.0 applied
  no schema to `gemma4` on `/api/chat` when `think` was false. That is the pairing this project
  sends, to `/api/generate`. The issue is closed and nothing here was measured. `budget` reports the
  provider's declared capability, so it could not see that failure; a probe that proves the
  grammar is applied would.
- **Silent retries.** A 5xx, a dropped connection or a rejected `think` field is retried inside one
  call and shows only as wall seconds the rate does not cover. The fallback ladder already prints a
  line each time it climbs.
- **`diag --log`.** It keeps a few error-looking lines, redacted, from whatever log it is given. A
  saved terminal log of a `--show-output` run is such a log; `diag` never reads a run's output on
  its own.
- **`--explain`'s other restrictions.** It still ignores `--only-kind`, `--only-repair`,
  `--redo-*` and `--force`, and `run_summarize` still drops its exit code. Both predate this wave.
- **`translate` and `relate`** call the model too, and print no per-call line.
