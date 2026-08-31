# The owner was the instrument

Wave 25: a diagnostic command, and two harness rules that stopped being advisory.
The pipeline gains `diag`; the repository gains hooks and agent definitions that
carry rules the owner had been re-typing. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

This wave came out of an audit of the Claude Code transcripts on this machine
rather than of the code: 83 transcripts, 9,785 assistant turns, 223 messages
from the owner, deduplicated by message UUID because resuming a session forks
its history and the raw counts run about 3× high.

The largest finding was not a defect. It was that **the owner was the
observability layer.** Seven messages carried 330,432 characters of pasted
terminal output, and the shape of that output says why: 1,016 repetitions of one
`srv update_slots` line from the local model server. The pipeline could not
report on a run in progress, so the owner pasted the backend's log, and the
answer being sought — a distribution — was spread one sample at a time across
all of it. [Feature 36](../features/36-a-diagnostic-bundle-instead-of-a-paste.md)
is the instrument that was missing.

## What changed

**`diag`.** A new package, `email_to_disk/diag/`, and a registry entry beside
`budget`. Four small modules: `redact` (the part that matters), `machine`,
`backend_log`, `bundle`. It reduces a server log, states the five numbers that
govern a run, counts the archive, and writes the result to `.bench/diag/`. It
calls no model — asserted by a test, not by intent.

Reading a *second* backend is what made the digester honest. The owner runs both
Ollama and oMLX; their logs share `key=value` and agree on nothing else. oMLX
writes `boundary_snapshot_save=10946.3ms/1553`, a cumulative counter, and the
first run against a real one reported a median of 9,815 ms — a ten-second
operation that is really 7.05 ms, because the summary was describing the length
of the log. Counters are now reported per operation and samples as
distributions. Severity likewise comes from the level field where the log states
one: oMLX logs `finish_reason=error_length` at INFO on a request that behaved as
configured, and a digest that cries wolf on a healthy run is not worth reading.

**Two `PreToolUse` hooks, in a committed `.claude/settings.json`.** A bare
`git add -A` ran 78 times before 2026-08-18, when one swept a real exported
message into a commit. The rule written that afternoon held, but it lived in
machine-local memory that worktree sessions never load — all three EmailToDisk
worktrees had none. It now lives in `.claude/memory/`, and a hook refuses the
bare forms. The second hook redirects Python heredocs that rewrite `src/` or
`docs/` to `Edit`; that pattern reimplements `Edit`'s unique-match-or-fail
contract without its atomicity, and twice wrote successfully and then crashed on
the verification import, leaving a module unimportable.

**Three agent definitions** in `.claude/agents/`. Of 118 agent dispatches in this
repository, none used a purpose-built definition; the sibling project used one
for 32 of its 35. That is why the local-only rule had to be re-typed into task
prompts — with nothing to carry it, the briefing is rebuilt every time.

## What it deliberately left alone

- **The backend's logging.** `diag` reads what the server already writes. Adding
  telemetry to the stages to feed a diagnostic would be the wrong direction.
- **`budget`'s probe.** The two commands answer different questions: `budget`
  asks whether a run *can* complete and pays a generation to find out; `diag`
  asks what the machine and archive *are* and pays nothing.
- **The four remaining friction clusters.** Turn death and manual resume
  (`Erneut versuchen`, 13 times) is a platform matter, not a repository one.
  The docs-in-the-same-change nag, the measure-don't-claim demands, and the
  commit-per-unit cadence are now carried by the agent definitions and the
  global working agreements rather than by new code.
- **A skills directory for *rules*.** The sibling project's 25 skills are loaded
  by its agents as files. This repository's equivalent is `.claude/memory/` plus
  the docs map, and the agent definitions point at those. A second mechanism for
  the same prose would be the duplication `update-docs-after-work` forbids.

  **Superseded in part, on the owner's instruction:** `.claude/skills/` now
  exists. The distinction that survives is what a skill is *for*, so this bullet
  states the rule rather than listing the directory — a list is wrong the first
  time one is added. A skill that restated the local-only rule would be the
  duplication this bullet refuses. A skill that carries a **procedure** is not
  prose that lives anywhere else: an ordering (baseline before the edit, both
  arms in one session), or a mechanism (which number comes next, and what a test
  will reject). The rules stay in `.claude/memory/`; the procedures go here.

Later on the same command, the bundle records the configured provider's version.
Provider and model are already on the analysis; the version is the one of the
three the archive cannot recover after the fact. `omlx --version` prints a bare
version and does not contact the server, so it joins `ollama` in the provider
map. An answer that is not a version is still not dressed up as one.
