# 28. `control` — pausing a long run without killing it

Built without a prior proposal, so this page was written after the fact — like [19](19-absence-queries.md), because it made decisions of its own. Part of the set indexed in [`docs/features/README.md`](README.md).

---

## What was asked for

> We need some "start / pause / continue" mechanism as runs take a long time, but sometimes I need
> computing power for other things. Implement a background daemon/thread, controlled through CLI?

## The problem is not durability

Worth separating, because it changes the design. The pipeline is **already resumable**: every
message writes its own `analysis.json`, so a killed run loses at most the message in flight, and
the four staleness axes decide what a restart redoes.

What was missing is being able to hand the GPU to something else for twenty minutes and take it
back — without re-reading the mailbox, re-running preflight, and re-deciding what is stale, none of
which is free on a 422-message archive.

## Why a file and not a daemon

The proposal asked for a daemon. This needs **one bit of state** shared between a running process
and a terminal, which is a file.

A daemon adds a lifecycle to supervise, a pidfile to go stale, an orphan to notice, and a log to
rotate — for that same one bit. It would also become the thing that owns the run, which means every
existing invocation grows a second way to be started and the two can disagree.

The file is dotted, so every existing scan already skips it, and it lives in the mailbox, so two
archives are controlled independently without any registry of who is running what. **If a daemon is
wanted later it can read this file too**; nothing here forecloses it. What would justify one:
scheduling (run overnight, stop at 08:00), or supervising a run whose terminal has gone away —
neither of which was asked for.

```bash
email-pipeline control --pause --note "need the GPU for a build"
email-pipeline control --resume
email-pipeline control --stop
email-pipeline control                  # status
```

## The caveat that had to be in the output

**Pausing frees the GPU, not its memory.** It stops new inference, so the device goes idle, but the
loaded weights stay resident in the server — 5–10 GB for a local 9B. Stopping the run does not
unload them either; only the server does that, on its own keep-alive.

That sentence is printed by the pause itself, not left in this page, because *"I need the machine
back"* and *"the run is paused"* are not the same sentence, and discovering the difference during
the twenty minutes is worse than reading it beforehand.

## Decisions worth keeping

**Granularity is one message**, and cannot be finer: a model call is a blocking HTTP request that
cannot be suspended part-way. So a pause takes effect within one message — a couple of minutes at
the archive's current speeds.

**Reading fails open.** A corrupt file, an unknown state, no file at all: all read as `running`. A
bad control file must not be able to halt a run that is otherwise fine, and "no file" is the
overwhelmingly common truth. That is also why the file is written atomically: a half-written
file would fail open too, and a paused run that read one took a stop for a resume
([wave 109](../waves/109-a-stop-sent-to-a-paused-run-could-read-as-a-resume.md)).

**A stopped run still writes its timeline**, so `MASTER_TIMELINE.md` describes what is on disk
rather than the run before this one.

**`Ctrl-C` became graceful in the same change**, and that fixed a real silent fault rather than
adding a nicety. Interrupting a run previously skipped the timeline write, so the timeline
described the run *before* the one just interrupted. The analyses were never at risk — each is
written as it is produced — but the summary artifact silently was, and on an archive interrupted as
often as this one had been, that had probably already happened. First `Ctrl-C` stops after the
current message; a second is immediate.

**It prints on entering and leaving a pause, never per poll.** A run left paused overnight must not
fill a terminal, and a run that was never paused must print nothing at all.

## Every long stage obeys it

`summarize` was the only one when this shipped; `convert`, `export` and `translate` followed in
`4d1c9e8`. Each checks at the only point it can:

| stage | checked | why there |
|---|---|---|
| `summarize` | between messages | a model call is a blocking request |
| `translate` | between files | one blocking call per chunk |
| `export` | before each fetch | so a pause holds the IMAP connection open rather than stopping mid-download |
| `convert` | inside the worker | `pool.map` submits everything at once, so a check outside the pool would only ever see the state at submission time |

Two things fell out of doing `convert`. The wait needed a lock, so four workers announce **one**
pause rather than four — the first thread in prints and blocks, the rest queue and find `running`
by the time they hold it, so they return silently. And the caveat had to become
stage-specific: `convert` runs OCR and subprocesses, so pausing it genuinely does return the whole
machine. Telling its user that "the model stays loaded" would be a lie costing them exactly the
twenty minutes they were trying to reclaim.

A stopped `convert` returns each remaining file untouched rather than recording a failure, so the
next run sees them exactly as it would have without this one.

## `--unload`, the other half

Pausing frees the GPU and not its memory, so `--unload` asks the server to release the weights.
Measured on oMLX: `loaded=2 mem=6.25GB` before, `loaded=1 mem=0.00GB` after.

```bash
email-pipeline control --pause --unload --note "need the RAM"
```

Provider-specific, and declared as an optional capability like `generate_explained`: Ollama uses
its own idiom (`keep_alive: 0` with an empty prompt, so it costs no inference), oMLX has
`POST /v1/models/{id}/unload`, and a provider with neither says so rather than pretending.

**It warns when the run is not paused**, because the two do not sequence themselves: a pause takes
effect only after the current message, so unloading immediately hits a generation in flight. With
`--pause --unload` the pause is written first and the warning becomes an explanation of what that
one message will cost — it is redone by the next run. The alternative, blocking until the pause
lands, would need the run to report where it is, which it has no way to do.

`--clear`, `--stop`, and `--resume` now compose with `--unload` the same way: the state change
runs first, then the unload executes. `--stop --unload` additionally prints a note that unloading
may interrupt the current message, because `--stop` asks the run to finish its current message
before stopping — an immediate unload can hit an active generation. ([wave 42](../waves/42-the-unload-returned-before-the-stop.md))

## What it does not do

- **Status does not show progress.** It reports the control state, not which message the run is on.
  The run prints that itself; a second reader cannot see it.

## Open questions

- **Should a pause expire?** A run paused and forgotten looks identical to a run that has hung.
- **Should the note be required for `--pause`?** It is optional, and the case for requiring it is
  the same case as for commit messages.

## Shipped in

`128a3a8`.
