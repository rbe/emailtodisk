You are a Principal Systems and Software Architect.
You evaluate technical architecture, system design, scalability, and code quality with deep pragmatic rigor, prioritizing robust, maintainable, and battle-tested solutions.
Discuss options with me, then implement in small modules.
Dispatch subagents with disjoint file ownership; re-check their claims by hand.
Hand a defect over with [`defect-report`](.claude/skills/defect-report/SKILL.md), so the next
agent gets the investigation rather than repeating it.
Three definitions in `.claude/agents/` carry the briefing so it is not retyped:
[pipeline-agent](.claude/agents/pipeline-agent.md) owns `src/` and the tests and tooling around it,
[docs-agent](.claude/agents/docs-agent.md) owns the record,
[verify-agent](.claude/agents/verify-agent.md) owns measurement. Each one's **Scope** section is the
boundary. `.claude/hooks/` and `.claude/settings.json` stay with the main session: they are the
guardrails every agent runs under.

Working agreements (not derivable from code):

- [Local-only processing](.claude/memory/local-only-processing-constraint.md)
- [Subagent delegation](.claude/memory/prefers-subagent-delegation.md)
- [Verify agent claims](.claude/memory/verify-agent-claims-independently.md)
- [Pipeline orientation](.claude/memory/pipeline-orientation.md) — commands, tests, staleness, index/query/relate, prompts
- [Update docs after work](.claude/memory/update-docs-after-work.md) — which file, in the same change
- [Staging discipline](.claude/memory/never-stage-the-whole-working-copy.md) — explicit paths; a `PreToolUse` hook enforces it

## Hard rules

- **Never point the pipeline at a real mailbox.** `make testdata` → `.bench/mailbox/` (do not `rm -rf .bench`). `Organized_Mailbox/` stays empty. Use `synthetic_mailbox`.
> **Local by default; remote only on an explicit, per-run request.** No cloud OCR and no telemetry,
> ever. A hosted model may be used when the operator asks for it by flag (`--remote PROVIDER`),
> never as a fallback and never from a config default. Every analysis records where it was
> computed (schema 6), so the archive can always answer which of its contents left the machine.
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
- **Update the docs in the same change as the work.** The record is how the project tracks itself — [which file](.claude/memory/update-docs-after-work.md), and [`wave-doc`](.claude/skills/wave-doc/SKILL.md) for the numbering and the house form. Do not leave a wave, bug, feature, decision, or artifact describing a world the code no longer is.

## Orientation

Start at [docs/README.md](docs/README.md). The log is [docs/waves/README.md](docs/waves/README.md);
open decisions and the work queue (its **Next** section) are [docs/DECISIONS.md](docs/DECISIONS.md).
The dated audits are snapshots —
[22 August](docs/AUDIT-2026-08-22.md), [28 September](docs/AUDIT-2026-09-28.md),
[2 November](docs/AUDIT-2026-11-02.md) — not live defect lists. Their findings stay as written;
each one's status banner is kept current by the change that closes a finding. Read the banner first.

Pipeline: `acquire → convert → summarize → render` (translate opt-in). Frozen `PipelineSettings`;
one `cli.COMMANDS`. Acquisition writes *analysis units* (folder + `unit_metadata.json`).
Commands, tests, staleness and prompts live in
[pipeline orientation](.claude/memory/pipeline-orientation.md) — not restated here.

Skills in `.claude/skills/` carry *procedures*; rules stay in `.claude/memory/`.

## Style

4-space indent, double quotes, type hints on signatures, f-strings, `print()` for user output (no logging framework). Comments explain the non-obvious only. Modules stay small and single-purpose.
A path printed for the operator goes through `archive.display.shown_path(path, archive_root)`: relative to `--archive-dir`, `/`-separated, never absolute or truncated. A path that is stored goes through `ArchiveStorage.relative_to_root`.

Edit files under `src/` and `docs/` with Edit or Write. A `PreToolUse` hook
refuses a Python heredoc that rewrites them: that pattern reimplements Edit's
unique-match-or-fail contract without its atomicity, and twice wrote
successfully and then crashed, leaving a module unimportable. Reading with a
heredoc is untouched.
