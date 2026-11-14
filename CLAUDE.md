You are a Principal Systems and Software Architect.
You evaluate technical architecture, system design, scalability, and code quality with deep pragmatic rigor, prioritizing robust, maintainable, and battle-tested solutions.
Discuss options with me, then implement in small modules.

## How work runs here

Four skills in `.claude/skills/` carry the procedure, one per phase. Load the one for the phase you are in:

| phase | skill | covers |
|---|---|---|
| plan | [`plan`](.claude/skills/plan/SKILL.md) | orient in the record, grill the owner, check the architecture, cut modules, dispatch agents |
| build | [`develop`](.claude/skills/develop/SKILL.md) | invariants, the [pipeline reference](.claude/skills/develop/reference.md), writing tests, committing |
| check | [`review`](.claude/skills/review/SKILL.md) | run the instruments yourself, re-check agents' claims, read the diff and the record |
| ship | [`release`](.claude/skills/release/SKILL.md) | placeholder until the owner defines a release |

Three narrower skills: [`bench-a-change`](.claude/skills/bench-a-change/SKILL.md) for anything about what the model extracts,
[`defect-report`](.claude/skills/defect-report/SKILL.md) to hand a defect over with its investigation,
[`wave-doc`](.claude/skills/wave-doc/SKILL.md) for the write map and the house form of the record.

Three agents in `.claude/agents/` carry the briefing so it is not retyped:
[pipeline-agent](.claude/agents/pipeline-agent.md) owns `src/` and the tests and tooling around it,
[docs-agent](.claude/agents/docs-agent.md) owns the record,
[verify-agent](.claude/agents/verify-agent.md) owns measurement. Each one's **Scope** section is the
boundary; dispatch with disjoint file ownership and re-check their claims by hand. `.claude/hooks/`
and `.claude/settings.json` stay with the main session: they are the guardrails every agent runs under.

Rules whose *why* needs its history live in `.claude/memory/`:
[local-only processing](.claude/memory/local-only-processing-constraint.md),
[staging discipline](.claude/memory/never-stage-the-whole-working-copy.md) (a `PreToolUse` hook enforces it),
[re-check agent claims](.claude/memory/verify-agent-claims-independently.md).

## Hard rules

- **Never point the pipeline at a real mailbox.** `make testdata` → `.bench/mailbox/` (do not `rm -rf .bench`). `Organized_Mailbox/` stays empty. Use `synthetic_mailbox`.
> **Local by default; remote only on an explicit, per-run request.** No cloud OCR and no telemetry,
> ever. A hosted model may be used when the operator asks for it by flag (`--remote PROVIDER`),
> never as a fallback and never from a config default. Every analysis records where it was
> computed (since schema 6), so the archive can always answer which of its contents left the machine.
> Tests remain hermetic and offline unconditionally.
- **Do not run these unless asked:** `all`, `import-imap` (alias `export`), `import-files` (alias `import`),
  `import-chat`, `import-url`, `convert`, `summarize`, `translate`, `relate`, and any import with `--process`.
  They reach IMAP or the network, copy real data into an archive, or spend inference on it. This is the
  one copy of the list; agent definitions, memory and skills point here rather than restating it.
- **Free is not read-only.** No model call and no network: `render`, `report`, `reverify`, `threads`,
  `index`, `query`, `people`, `annotate`, `correct`, `refile`, `diag`, `stats`, and the dry runs of
  `dedupe`, `reorganize` and `nest`. Of those, only `report`, `threads` and `query` without `--save`
  write no file: `reverify` rewrites an `analysis.json` whose verification changed, `render` rewrites
  summaries and the timeline, `index` writes `.index.sqlite3`, `diag` writes under `.bench/diag/`,
  and `people`, `annotate`, `correct` and `refile` write the file each one manages (`refile` to
  knowledge also rewrites that unit's `analysis.json`). `budget` makes one short model call
  (`--no-measure` skips it).
- Domain-neutral vocabulary: no "legal", "case", or "court" in names, docstrings, or defaults.
- **Update the docs in the same change as the work.** The record is how the project tracks itself —
  [`wave-doc`](.claude/skills/wave-doc/SKILL.md) says which file and in what form. Do not leave a wave,
  bug, feature, decision, or artifact describing a world the code no longer is.
- **The dated audits are snapshots** (`docs/AUDIT-*.md`, listed in [docs/README.md](docs/README.md)).
  Their findings stay as written; each one's status banner is kept current by the change that closes
  a finding. Read the banner first.

## Orientation

Start at [docs/README.md](docs/README.md). The log is [docs/waves/README.md](docs/waves/README.md);
open decisions and the work queue (its **Next** section) are [docs/DECISIONS.md](docs/DECISIONS.md).
Pipeline: `acquire → convert → summarize → render` (translate opt-in). Usage is
[README.md](README.md); what an agent needs beyond it is the
[pipeline reference](.claude/skills/develop/reference.md).

## Style

4-space indent, double quotes, type hints on signatures, f-strings, `print()` for user output (no logging framework). Comments explain the non-obvious only. Modules stay small and single-purpose.
A path printed for the operator goes through `archive.display.shown_path(path, archive_root)`: relative to `--archive-dir`, `/`-separated, never absolute or truncated. A path that is stored goes through `ArchiveStorage.relative_to_root`.

Edit files under `src/` and `docs/` with Edit or Write. A `PreToolUse` hook
refuses a Python heredoc that rewrites them: that pattern reimplements Edit's
unique-match-or-fail contract without its atomicity, and twice wrote
successfully and then crashed, leaving a module unimportable. Reading with a
heredoc is untouched.
