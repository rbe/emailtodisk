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
  and hold sensitive personal correspondence. Use `make testdata` (writes a wipeable
  tree to gitignored `.bench/mailbox/`; do not `rm -rf .bench`, which holds prompt-
  benchmark records) or the `synthetic_mailbox` fixture. `Organized_Mailbox/`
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
`docs/REFACTORING.md` is the steering document for the package-layout pass (packages at
the top of `email_to_disk/`, `convert/` not `extractors/`, split the gravity wells). Read it
before moving modules. That pass is the next wave.
`docs/bugs/README.md` and `docs/features/README.md` hold audit findings and ideas under
discussion, split by area/idea; start at those indexes.
`docs/DECISIONS.md` is the open decisions register — what has not been settled, and the
recommendation for each. `docs/artifacts.md` names every file the pipeline reads or writes.
`docs/backends.md` is the one document written for running the pipeline rather than changing
it — what constrained decoding is and why `llm.enable_thinking` silently defeats it on oMLX.
`docs/AUDIT-2026-08-22.md` is a dated snapshot. Phase 0 data-loss Criticals were closed in
waves 20–21; treat the register's present tense as the audit-day state, not as live defects.

Pipeline: `acquire → convert → summarize → render` (translate is opt-in). Stages take
a single frozen `PipelineSettings`; commands come from one `cli.COMMANDS` registry.

Acquisition is three commands writing the same thing — a tree of *analysis units*, each a
folder of related documents plus a `unit_metadata.json` naming its `kind`. Everything after
it is identical whichever ran:

```bash
uv run email-pipeline export                      # IMAP, one or more accounts and folders
uv run email-pipeline import --from DIR           # a directory: a subdirectory is one unit
uv run email-pipeline import-chat --from PATH     # WhatsApp _chat.txt or a Telegram export
uv run email-pipeline import-chat --from PATH --refresh   # rewrite bursts already imported, in place
uv run email-pipeline import-chat --backfill-fingerprints # metadata-only; run before --refresh on a pre-fingerprint archive
```

```bash
make test                           # hermetic suite, ~15s (also: uv run pytest -q)
make testdata                       # synthetic mailbox in .bench/mailbox/
uv run email-pipeline --help
```

Model-backed and OCR tests are marked and skipped by default; they need a local
server or Tesseract and take minutes, so they are opt-in rather than auto-detected:

```bash
make test-ocr                       # real Tesseract over a rendered page
make test-model                     # what the local model extracts from the fact fixtures
make test-relations                 # whether tier 3 confirms a known answer relation
```

Three commands exist for operating a long run rather than for producing artifacts:

`summarize --only-kind statement` is a *restriction* rather than a fifth staleness axis: it narrows
what `--force` applies to, so a prompt change aimed at one kind costs those units instead of the
archive. It reuses rather than skips, so the timeline is not rewritten missing what it left alone.

```bash
uv run email-pipeline budget        # do the schema, context, token cap, timeout and machine agree?
uv run email-pipeline control --pause / --resume / --stop     # from another terminal, mid-run
uv run email-pipeline dedupe        # messages exported twice under different UIDs (dry run)
```

`index` builds a derived SQLite view of the archive — units, documents, events, actors,
participants, reply edges, plus FTS5 over subjects, gists, descriptions and quotes. It reads and
never writes into the mailbox (asserted, not merely intended), and it is disposable: delete it and
rebuild. It also resolves people: an address is an anchor, a name resolves only on a unique exact
match, and anything else stays an unresolved row that gets counted rather than dropped.
`people.json` at the archive root is the hand-written merge path and the one thing a rebuild
reads back instead of regenerating. See
[feature 14](docs/features/14-scale-sqlite-state-and-sharding.md) for why the read index shipped
ahead of the state store it was proposed with, and
[feature 17](docs/features/17-query-and-navigation-ui.md) for what the person model refuses to do.

```bash
uv run email-pipeline index         # rebuild .index.sqlite3 from the tree (no model calls)
uv run email-pipeline query --person "..." --kind payment --since 2021-01
```

`relate` is the one command that costs model calls without producing an analysis: it asks whether
a candidate record answers an obligation, stores the verdict in `relations.json`, and is resumable
because a decided pair is never re-asked. Unsure is recorded as a no.

`query` answers feature 17's four example queries from that index and opens **no socket** — the
project still has no network-facing surface. Filters intersect, unverified records are shown and
marked rather than hidden (a search reports what is present; only absence claims may be strict),
and any query going through the person model prints how many mentions it cannot reach.

Prompt work is measured, not eyeballed: `scripts/bench_prompt.py` runs the fact corpus,
reports the *distribution* of `kind` rather than pass/fail, and stamps every record with the
prompt id, schema id and the settings that move a result — so two records under an identical
stamp that disagree are reported as nondeterminism rather than as an effect. Take a baseline
before changing a prompt.

```bash
uv run python scripts/bench_prompt.py --label before-my-change   # needs a local model, ~4 min
uv run python scripts/bench_prompt.py --label after-my-change    # measures, saves, diffs
```

`summarize` has four staleness axes besides `--force`, so a change re-runs only what it
invalidated: `--redo-before`, `--redo-changed-sources`, `--redo-changed-prompt`,
`--redo-changed-model`. `summarize --explain N` reads the model's own reasoning about the
prompt (grammar off, so it explains the *prompt*, not a run).

Prompts are files under `src/email_to_disk/prompts/`, not Python strings; `--prompt-dir`
overrides them without touching the repo.

## Style

4-space indent, double quotes, type hints on signatures, f-strings, `print()` for
user output (no logging framework). Comments explain the non-obvious only. Keep
modules small and single-purpose; this codebase is deliberately decomposed.
