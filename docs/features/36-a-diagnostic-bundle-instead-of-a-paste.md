# 36. `diag` — a bounded bundle instead of a pasted log

Built without a prior proposal, so this page was written after the fact — like [19](19-absence-queries.md) and [26](26-dedupe-exported-duplicates.md). Part of the set indexed in [`docs/features/README.md`](README.md).

---

## The problem

The pipeline had no way to say how a run was going, so the owner said it instead. Across the
sessions on this machine, **seven messages carried 330,432 characters** of pasted terminal output;
the largest was 152,850 characters on its own, and four of them landed on 2026-08-13 while chasing
a `max_tokens` failure that took eight days to close.

Reduced to line shapes, that paste was mostly one line repeated: `srv update_slots: id 0 | task N
| n_past = …, tg = … t/s, pp = … t/s`, **1,016 times**. It is the local model server's own log,
not this pipeline's output — the owner went to the backend because nothing here answered the
question. And the question was never any single line. It was the *distribution*: how fast tokens
were coming out, how far the context had grown, and what failed.

Pasting 1,016 samples is what reading a distribution looks like when you have no instrument for it.

## What shipped

`uv run email-pipeline diag` (or `make diag`) writes a redacted Markdown bundle to
`.bench/diag/diag-<timestamp>.md` and prints where it is. On the archive that produced the pastes,
a 1,021-line server log becomes twelve lines:

    tg:     n=1016 min=5.7    median=5.7     p90=6.9     max=11.86
    pp:     n=1016 min=170.09 median=210.35  p90=247.72  max=255
    n_past: n=1016 min=358    median=16384   p90=16384   max=16384

which states the failure the paste was carrying: throughput halved as `n_past` pinned at the
context window, and then a decode ran out of memory.

Four sections: **Machine** (platform, memory, power state, provider binary and its version), **Settings that
govern a run** (the five numbers `budget` checks, plus whether the local-only gate is armed),
**Archive** (months, units, how many lack `analysis.json`), and **Backend log** (distributions,
plus a bounded sample of errors and warnings).

The version is asked of the configured provider only (`ollama --version`, `omlx --version`).
A run is only reproducible against the engine that produced it, the two backends differ in
ways that change output rather than only speed ([`docs/backends.md`](../backends.md)), and
the archive cannot say which version that was after the fact. An answer that is not a version
is reported as such rather than printed as one — `ollama --version` says the server is idle,
not that the binary is missing. An unknown provider is omitted rather than guessed.

**Decided: it never calls the model.** `budget` probes throughput with a real generation, which is
right for a preflight and wrong for a diagnostic — a bundle that spends inference changes the
machine it is describing, and `CLAUDE.md` forbids spending it unasked. `diag` reads files,
settings, and local commands only. A test asserts it, by making `measure_throughput` raise.

**Decided: redaction is a filter, not a promise,** and the bundle says so in its own footer. It
collapses `$HOME`, and replaces addresses, account numbers, phone numbers and unit names — a unit
folder is named from the message it came from, so the name is content. The extension survives,
because *which artifact failed* is the diagnostic.

The first draft over-redacted and ate its own subject: `Analysed 1384 (0 without analysis.json)`
came out as `<unit>.json)`. Only path *segments* are eligible now, and the artifacts every archive
has — `analysis.json`, `unit_metadata.json`, `email.eml` — are named exempt. Two tests pin that,
one from each direction.

## Two backends that share a syntax and mean opposite things

The owner runs both Ollama and oMLX, and their logs have nothing in common but `key=value`.

| | Ollama / llama.cpp | oMLX |
|---|---|---|
| location | `~/.ollama/logs/server.log` | `~/.omlx/logs/server.log`, rotated daily |
| format | free text, `srv update_slots: …` | Python `logging`, with a level field |
| metrics | `tg = 11.2 t/s` — one **sample** per batch | `boundary_snapshot_save=10946.3ms/1553` — a **cumulative counter** |
| severity | inferred from wording | stated by the record |
| rotation | none seen | daily, live file unsuffixed |

Both paths were found empirically rather than assumed: the running `omlx-server` named its own at
`~/.omlx/logs/server.log` on fd 6, and the guessed `~/.cache/omlx/` was wrong.

Both differences changed the code, and the second one nearly shipped a lie. A counter only ever
rises, so summarising it as min/median/p90/max describes *how long the log is*, not how the server
behaved — and the first run against a real oMLX log reported `boundary_snapshot_save` as a
**median of 9,815 ms**, which reads as a ten-second operation. The trailing `/1553` is the
operation count, and the honest figure is **7.05 ms per operation**. Counters are now reported per
operation and samples as distributions, and the section header says which is which.

Severity is taken from the level field when the log states one. oMLX logs
`finish_reason=error_length` at INFO on a request that behaved exactly as configured; keyword
matching called that an error, and a digest that cries wolf on a healthy run is not worth reading.

The 7.05 ms figure is still the finding: every other cache phase on that archive runs between
0.01 ms and 0.13 ms per operation, so snapshot save is fifty to five hundred times the rest.

## What it deliberately does not do

- **No new telemetry.** It reads a log the backend already writes. If a run's story is not in
  there, the fix belongs in the stage, not here.
- **No log location guessing beyond the known paths.** `--log PATH` reaches a rotated file or a
  redirect; when nothing is found the bundle says so rather than implying the backend is silent.
- **It does not digest stdout.** A backend's stdout is startup noise rather than metrics, so it is
  not a digest candidate — but it is the *only* place a server that fails to bind says so, and in
  that case the structured log does not exist at all. When no log is found the bundle names the
  stdout paths rather than reporting silence.

  Deliberately *not* recorded here: which way the server is launched. Under `brew services` stdout
  goes to `/opt/homebrew/var/log/omlx.log`; hand-launched it goes wherever it was redirected,
  `~/.omlx/logs/stdout.log` by convention. Both are listed, because that is mutable machine state
  and a page asserting one of them is wrong the first time it changes — as this bullet was, twice,
  in the hour it took to write it.
- **It does not upload, and it does not offer to.** It writes a file and tells you to read it.
