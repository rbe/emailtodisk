# The procedure was in six places and loaded in none

Wave 104: the agent instructions are four phase skills — `plan`, `develop`, `review`, `release` —
and the rules they point at are said once. The 2 November review's [N7](../AUDIT-2026-11-02.md#n7)
closes. Part of the development log split described in [`docs/waves/README.md`](README.md).

---

[Wave 101](101-the-instructions-disagreed-about-what-an-agent-may-run.md) made the do-not-run list
one copy. The rest of what an agent was told still lived in six memory files, three agent
definitions and three skills, with no file for the phase of work an agent was in. How to plan sat in
one line of `CLAUDE.md` and a fourteen-line memory; how to write a test was nowhere; how to review
was the verify-agent's briefing, which only a dispatched verify-agent read. And the same facts were
copied between them: the list of test commands four times (`README.md`, the orientation memory, the
verify-agent and `bench-a-change`) with the suite's time given as both ~14 s and ~15 s; the write
map once in its memory and again, partly, in `wave-doc`, which said not to restate it; the `.bench`
rule in five files, the banner rule in five, "in the same change" in five. A `pipeline-orientation`
of 254 lines carried, beside what an agent needs, 42 command lines of which about half were
`README.md`'s word for word, and every command in it was documented there.

The owner chose the four skills and their names, a release that stays a placeholder until they
define one, no `AGENTS.md`, and to keep in `.claude/memory/` only the rules whose *why* needs its
history.

## What changed

- **`plan`** (new): the reading order through the record, how to grill the owner (one to three
  questions with options and a recommendation; nothing a free command can answer), the
  architecture checks, modules with an owner and an acceptance check, and dispatch — the content of
  the delegation memory.
- **`develop`** (new): the invariants that were the pipeline-agent's, the local-only "how to apply",
  **writing the tests** (hermetic by `settings_for` and the fixtures, seen failing first, no machine
  zone, opt-in markers), editing and staging, and what "done" means. The orientation memory moved
  under it as [`reference.md`](../../.claude/skills/develop/reference.md), without its command
  catalogues: usage is `README.md`'s.
- **`review`** (new): run it yourself, the instruments table that was the verify-agent's, how to
  measure, how to re-check an agent, what to read in a diff, and the record check by pointer to
  `wave-doc`.
- **`release`** (new, a placeholder): what is true today (version 0.1.0, no tags, no CI, aliases
  "kept for one release" with no release to end them) and what the owner has to decide. It stops
  before any tag, bump or push.
- **`wave-doc`** now holds the write map and its "do not" list — one copy — and no longer restates
  part of it. It cites features 26 and 36 as pages written after the fact; 19's first line does not
  say so.
- **`bench-a-change`** points at `review` for the fact tests instead of re-listing them.
- **Agents**: each keeps its role, stance and **Scope**, and loads its skill at startup instead of
  carrying copies of the rules.
- **Memory**: `pipeline-orientation.md` moved into `develop`; `prefers-subagent-delegation.md` into
  `plan`; `update-docs-after-work.md` into `wave-doc`. Three rules stay. The local-only memory
  points at the `.bench` rule instead of restating it.
- **`CLAUDE.md`**: a phase table of the skills, the agents and the three rules, then the hard rules
  and style as they were. The audit rule is a hard rule. "(schema 6)" reads "(since schema 6)":
  `SCHEMA_VERSION` is 7.
- **Links**: wave 81's two links to the orientation memory point at its new path; their text and
  the page are unchanged. Feature 42's plan names the new path for the two doc updates it schedules,
  and `README.md`'s Development section for `make test-asr`.
- **N7** closes: the suite time is now said nowhere in the instructions (the full suite took 92 s
  on this four-core container, so a number would only be true of one machine); the write map is
  not restated; the feature-19 citation and the schema phrase are corrected; bug 49 already sat
  under **Fixed** in `docs/bugs/llm.md`.

## What it deliberately left alone

- **The hard rules' wording.** The do-not-run list and the free-is-not-read-only rule are wave 101's
  and are unchanged; `defect-report` still quotes the list on purpose, marked to change with it.
- **`docs/`.** The record's own duplication — `DECISIONS.md`'s settled table, `features/README.md`'s
  second queue, the narrative in `bugs/README.md`, the audit rows of `docs/README.md` — is the next
  change, not this one.
- **`pyproject.toml`'s "~14 seconds" comment.** It is code, the pipeline-agent's, and not an
  instruction an agent acts on.
- **Hooks and `settings.json`.** Unchanged; the staging hook still cites the memory that stayed.
- **A release procedure.** Not invented; the owner will write it into the placeholder.
