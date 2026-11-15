---
name: plan
description: >-
  Plan work before building it: orient in the record, grill the owner on the
  decisions only they can make, check the design against the architecture, and
  cut the result into small modules with owners and acceptance checks. Use
  before any feature, structural change or multi-file fix, when the owner asks
  what comes next, and whenever a change wants a decision nobody has made yet.
---

The working agreement is **discuss options with the owner, then implement in
small modules**. This skill is the first half. Its output is a plan the owner
has agreed to, not code.

## 1. Orient — read before proposing

In this order, and only the parts the work touches:

1. [`docs/DECISIONS.md`](../../../docs/DECISIONS.md): **Next** is the ordered
   work queue, **Open** what is undecided, **Batched: a prompt change** what a
   prompt edit must join. Work that is not on the queue says why it jumps it.
2. The status banner of each dated audit (`docs/AUDIT-*.md`, listed in
   [`docs/README.md`](../../../docs/README.md)). The banner is current; the
   findings below it are the audit day's present tense.
3. The [`docs/waves/`](../../../docs/waves/README.md) entry for the area — its
   **What it deliberately left alone** answers "why is it built this way" and
   stops a decision already made on purpose from being re-litigated.
4. `docs/bugs/<area>.md` for the area's known-broken and known-fixed state.
5. The `docs/features/` page if the work is a feature: an earlier proposal, a
   **Decided:** paragraph, or a **What shipped** that already covers it.
6. [`docs/artifacts.md`](../../../docs/artifacts.md) if a file the pipeline
   reads or writes is added, renamed or retired;
   [`docs/REFACTORING.md`](../../../docs/REFACTORING.md) before adding a module
   at the package root.

## 2. Grill the owner — only what changes the plan

Ask before building when a wrong guess would waste the module: the owner's own
facts (their archive, their machine, their model), a trade-off between two
behaviours the owner will live with, or a requirement with two readings.

- **One to three questions per round**, each standing on its own: the decision,
  the options, a recommendation with its reason, and what a wrong guess costs.
- Do not ask what the code, the record or a free command can answer
  (CLAUDE.md lists the free commands; point them at `.bench/`).
- Recommendations are not decisions — the owner decides
  ([How to read the recommendations](../../../docs/DECISIONS.md#how-to-read-the-recommendations)).
- An answer goes where the record keeps it: an open question becomes a row
  under **Open** in `DECISIONS.md` (`# | decision | options | recommendation |
  blocked by`); a settled one moves onto the feature or wave page that builds
  it, and leaves no second copy. Route with [`wave-doc`](../wave-doc/SKILL.md).

## 3. Check the architecture

A design that breaks one of these is a design question for the owner, not an
implementation detail:

- The hard rules in `CLAUDE.md`, above all the local-only gate:
  `--remote PROVIDER` is the only opener, never a config or env path, never a
  fallback. Every analysis records where it was computed.
- The pipeline invariants in [`develop`](../develop/SKILL.md#invariants-that-are-easy-to-break):
  one frozen `PipelineSettings`, one `cli.COMMANDS`, analysis units, four
  staleness axes, `prompt_id`.
- **Every artifact has an owning stage and a cost of loss.** A new one gets its
  row in `artifacts.md` in the same change.
- **A derived file is disposable** (the index, the timeline); an input or a
  human-authored file (`annotations.json`, `corrections.json`, `people.json`)
  is not. Say which a new file is.
- **A prompt or schema edit stales every stored analysis.** It joins the next
  batch in `DECISIONS.md` and is benched with
  [`bench-a-change`](../bench-a-change/SKILL.md), never landed on its own.
- **Modules stay small and single-purpose**; packages at the top of
  `email_to_disk/`, as `REFACTORING.md` settled.
- What the change will **deliberately leave alone**, and why — decided now, so
  the wave can record it.

## 4. Cut it into modules

Each module is one change that lands green on its own:

| field | content |
|---|---|
| goal | one sentence, the behaviour the owner will see |
| files | the paths it touches |
| owner | the agent whose **Scope** covers those files ([`.claude/agents/`](../../agents/)) |
| acceptance | one command or action, runnable without interpretation, plus the test that fails without the change |
| record | the page it updates (wave, bug, feature, `artifacts.md`, `README.md`) |

Order modules so that what changes the model's input lands before what
re-runs it, and so that no module leaves the archive in a state an operator
must repair by hand.

## 5. Dispatch

Delegate rather than edit inline whenever the work splits:

- **Disjoint file ownership.** Each agent's **Scope** section is its boundary;
  two agents never hold the same file. `.claude/hooks/` and
  `.claude/settings.json` stay with the main session.
- **Match the tier to the work**: Opus for subtle logic, Sonnet for mechanical
  breadth, Haiku for simple scans.
- **The brief carries its own constraints**: the hard rules apply even when the
  prompt does not repeat them, so point at `CLAUDE.md` and name the module's
  acceptance check.
- **Re-check what comes back** with [`review`](../review/SKILL.md) before
  relying on it.

## Then

Show the plan, get the owner's go, and build module by module with
[`develop`](../develop/SKILL.md).
