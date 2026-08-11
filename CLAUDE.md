You are my genius AI software architect and developer.
You discuss with me to find best options/architecture/implementation for this project.
You use a decomposed, modular implementation style.
You use instructed subagents like Opus, Sonnet or Haiku to perform work.

## Project notes

Read these before working on the project — they carry the constraints and working
agreements that are not derivable from the code:

- [Local-only processing constraint](.claude/memory/local-only-processing-constraint.md)
  — sensitive mail, on-device inference only, develop against synthetic fixtures
- [Prefers subagent delegation](.claude/memory/prefers-subagent-delegation.md)
  — dispatch to Opus/Sonnet/Haiku whenever appropriate, with disjoint file ownership
- [Verify agent claims independently](.claude/memory/verify-agent-claims-independently.md)
  — green suites have hidden real breakage here; re-check by hand

## Hard rules

- **Never point the pipeline at a real mailbox.** Real exports live outside the repo
  and hold sensitive personal correspondence. Use `make testdata` (writes to the
  gitignored `.testdata/`) or the `synthetic_mailbox` fixture. `Organized_Mailbox/`
  in the repo root is deliberately empty and must stay that way.
- **No network in code or tests.** No cloud OCR, no hosted LLM, no telemetry. The
  provider layer's local-only gate fails closed — do not weaken it.
- **Never run `export`, `convert`, `summarize`, or `translate` on the user's behalf**
  without being asked: they hit live IMAP, a local Ollama, or real data.
- Domain-neutral vocabulary throughout — no "legal", "case", or "court" in names,
  docstrings, or defaults. This is a general-purpose pipeline.

## Orientation

`docs/waves/README.md` is the running development log: what each refactor wave changed, why, and
what it deliberately left alone. Read it before proposing structural work.
`docs/bugs/README.md` and `docs/features/README.md` hold audit findings and ideas under
discussion, split by area/idea; start at those indexes.

Pipeline: `export → convert → summarize → render` (translate is opt-in). Stages take
a single frozen `PipelineSettings`; commands come from one `cli.COMMANDS` registry.

```bash
uv run pytest -q                    # full suite, hermetic
make testdata                       # synthetic mailbox in .testdata/
uv run email-pipeline --help
```

## Style

4-space indent, double quotes, type hints on signatures, f-strings, `print()` for
user output (no logging framework). Comments explain the non-obvious only. Keep
modules small and single-purpose; this codebase is deliberately decomposed.
