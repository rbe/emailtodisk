# The instructions disagreed about what an agent may run

Wave 101: what an agent must not run, what is free, and who owns which files are each said once;
a dated audit's status banner is now kept current by the change that closes a finding.
[The 2 November review](../AUDIT-2026-11-02.md)'s N1–N6 and N10 close here; N8 and N9 are filed as
[bug 94](../bugs/llm.md) and [bugs 95 and 96](../bugs/export.md). Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

The instructions were not wrong in one place but in five. `CLAUDE.md`, the pipeline-agent, the
verify-agent, the local-only memory and the `defect-report` skill each carried their own list of
commands not to run, and no two agreed. The kernel's omitted `relate` — the one command that
spends inference on real records without producing an analysis — and `all`, and `--process`. The
same copies called `reverify` read-only, and it rewrites `analysis.json`; the skill called `index`,
`render` and `budget` read-only too. The ownership the kernel asked to be disjoint was neither
disjoint nor complete: two agents claimed `tests/fixtures/`, a `chat/` package that does not exist
was owned, and `serve/`, `diag/` and `prompts/` were not. The `defect-report` skill's model
acceptance check named `threads --absence`, gone since wave 32. The staging memory said the repo
has no remote; it pushes to GitHub. And the instruction to read each audit's status banner first
pointed at two banners stopped at waves 21 and 89.

Every one of those is a copy that drifted from what it copied, which is the failure the project's
own write map exists to prevent. So the fix is mostly deletion: one list in the kernel, and
pointers to it.

## What changed

- **`CLAUDE.md`.** One do-not-run list, the union of the five: `all`, `import-imap` (`export`),
  `import-files` (`import`), `import-chat`, `import-url`, `convert`, `summarize`, `translate`,
  `relate`, and any import with `--process`. A second rule says what is free (no model call, no
  network) and, of that, what writes nothing — only `report`, `threads` and `query` without
  `--save` — and what each of the others writes. `budget` makes one model call. Ownership: each
  agent's **Scope** is the boundary, and `.claude/hooks/` and `.claude/settings.json` stay with the
  main session, because they are the guardrails the agents run under. The audits are listed with
  the banner rule.
- **Agents.** The pipeline-agent and verify-agent point at the kernel's list instead of carrying
  one. The pipeline-agent names four acquisition commands, owns everything under
  `src/email_to_disk/` (`serve/`, `diag/`, `prompts/` included), `tests/` but the measurement files,
  the `Makefile`, `pyproject.toml` and `scripts/` but `bench_prompt.py`, and makes a prompt edit
  between the verify-agent's two measurements. The verify-agent owns the fact corpus
  (`tests/fixtures/corpus.py`, `expectations.py`), the model-backed tests over it,
  `bench_prompt.py` and `test_bench.py`; it says `corpus`, not `email-pipeline`, and that `reverify`
  rewrites. The docs-agent owns `.claude/agents/` and `.claude/skills/` as well as the memory, and
  moves an audit's banner with the wave that closes a finding.
- **Memory.** The local-only constraint points at the list. The write map gains a row for audit
  findings (the page that closed it *and* the banner) and routes a role to `.claude/agents/` and a
  procedure to `.claude/skills/`. The orientation stops listing the audits and points at
  `docs/README.md`. The staging memory says the repo had no remote then and has one now, and what
  that changes about cleaning up a pushed slip.
- **Skills.** `defect-report`'s model acceptance check is a command that runs — `make testdata`,
  `corpus index`, `corpus query --unanswered --as-of` against `.bench/mailbox/`, run before it was
  written down — and the owner's historical `threads --absence` quote is marked as historical. Its
  guardrail quote is the kernel's list, marked to change with it. `wave-doc` moves a finding on
  the banner and checks for it before calling a change done.
- **`.gitignore`.** `Organized_Mailbox/`, the default `--archive-dir` the kernel keeps empty, and
  `annotations.json` and `corrections.json`, whose every entry carries a quote verbatim — the
  reason `relations.json` was already ignored.
- **The missing-path hook.** It answers only the tool's own complaint: an error result, stderr, or
  a stdout line in the shape a command prints when it misses (`cat: x: No such file or
  directory`). It strips the quotes `ls` puts round a name. Seven payloads were run through it: a
  `grep -n` hit and a `cat` of the hook's own source stay silent, as does a successful Read of a
  file that mentions the phrase; a miss on stderr, the same miss merged into stdout, an `ls` miss
  and a failed Read each list the right directory.
- **The banners.** The 22 August audit's is brought forward from wave 21 to a table of all 63 ids,
  each with the wave that closed it: 46 closed, 2 partly, 2 by decision, A7-chat and A8-chat open
  and filed, A2-chat restated as the review's RC12, I2 open, and nine no page cites. The 28
  September review's is brought forward from wave 89: RQ1 closed by wave 95's `--said-by`, RV4 and
  RQ9 partly, bugs 87 and 91 found after, and the 31 still open listed by id.
- **The record.** [The 2 November review](../AUDIT-2026-11-02.md) is filed as a dated audit with its
  own banner. Bugs 94–96 are filed; `export.md`'s scope names `import-files`, and the "In this
  file" lines of `export.md` and `llm.md` are recounted (they said 16 and 12 against 17 and 13).

## What it deliberately left alone

- **Bug 94's fix.** The owner decided to record provider and locality on relation verdicts and
  translations; that is code, a schema field on two records and `report`'s count, and it is the
  next module rather than part of a documentation change.
- **N7 and N11–N14** stay open on the review's banner: `artifacts.md`'s wrong values,
  `backends.md`'s two backends, `budget`'s misreport for the hosted provider, `README.md`'s
  `INDEX_VERSION` 11, `DECISIONS.md`'s settled rows, and the flaky test.
- **The suite-time claims** (~14 s, ~15 s). Six runs here took 89–99 s, on a machine that is not
  the owner's; nothing establishes the claim wrong where it was made.
- **Wave 95 and feature 40** say the review's banner was not edited. That was true and was the rule
  then; waves are history, so this page records the rule that replaced it rather than rewriting
  theirs.
- **The audits' findings.** Only the banners moved.
- **The nine August ids no page cites.** Their state is "not established", which is stated rather
  than investigated here.
- **A test for the hook.** The suite tests the pipeline, not `.claude/`; the hook was checked by
  hand with the seven payloads above.
