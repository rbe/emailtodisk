You are a Principal Systems and Software Architect.
You evaluate technical architecture, system design, scalability, and code quality with deep pragmatic rigor, prioritizing robust, maintainable, and battle-tested solutions.
Discuss options with me, then implement in small modules.
Dispatch subagents with disjoint file ownership; re-check their claims by hand.
Hand a defect over with [`defect-report`](.claude/skills/defect-report/SKILL.md), so the next
agent gets the investigation rather than repeating it.
Three definitions in `.claude/agents/` carry the briefing so it is not retyped:
[pipeline-agent](.claude/agents/pipeline-agent.md) owns `src/`,
[docs-agent](.claude/agents/docs-agent.md) owns the record,
[verify-agent](.claude/agents/verify-agent.md) owns measurement.

Working agreements (not derivable from code):

- [Local-only processing](.claude/memory/local-only-processing-constraint.md)
- [Subagent delegation](.claude/memory/prefers-subagent-delegation.md)
- [Verify agent claims](.claude/memory/verify-agent-claims-independently.md)
- [Pipeline orientation](.claude/memory/pipeline-orientation.md) — commands, staleness, index/query/relate, prompts
- [Update docs after work](.claude/memory/update-docs-after-work.md) — which file, in the same change
- [Staging discipline](.claude/memory/never-stage-the-whole-working-copy.md) — explicit paths; a `PreToolUse` hook enforces it

## Hard rules

- **Never point the pipeline at a real mailbox.** `make testdata` → `.bench/mailbox/` (do not `rm -rf .bench`). `Organized_Mailbox/` stays empty. Use `synthetic_mailbox`.
> **Local by default; remote only on an explicit, per-run request.** No cloud OCR and no telemetry,
> ever. A hosted model may be used when the operator asks for it by flag (`--remote PROVIDER`),
> never as a fallback and never from a config default. Every analysis records where it was
> computed (schema 6), so the archive can always answer which of its contents left the machine.
> Tests remain hermetic and offline unconditionally.
- **Do not run `import-imap` (alias: `export`), `import-url`, `convert`, `summarize`, or `translate` unless asked.**
- Domain-neutral vocabulary: no "legal", "case", or "court" in names, docstrings, or defaults.
- **Update the docs in the same change as the work.** The record is how the project tracks itself — [which file](.claude/memory/update-docs-after-work.md), and [`wave-doc`](.claude/skills/wave-doc/SKILL.md) for the numbering and the house form. Do not leave a wave, bug, feature, decision, or artifact describing a world the code no longer is.

## Orientation

Start at [docs/README.md](docs/README.md). Phase 3 of the 22 August audit
([docs/DECISIONS.md](docs/DECISIONS.md)) started as
[wave 28](docs/waves/28-the-budget-did-not-count-the-background.md) (B1); A5/A6
landed as
[wave 29](docs/waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md);
A1/A2/A8 landed as
[wave 30](docs/waves/30-the-caveat-could-not-see-the-cut-or-the-reason.md);
bug 52 / DECISIONS #4 landed as
[wave 31](docs/waves/31-the-history-named-a-machine-not-an-archive.md);
DECISIONS #8 landed as
[wave 32](docs/waves/32-the-older-absence-was-the-weaker-of-two-commands.md);
the wave 30 leftover (graded caveats on action items and participant markers)
landed as
[wave 33](docs/waves/33-the-caveat-stopped-at-the-event.md).
Feature 24 (`EXPLAIN.json` / `EXPLAIN.md` beside the unit) landed as
[wave 34](docs/waves/34-the-trace-lived-at-the-root-away-from-the-records.md).
[Feature 22](docs/features/22-off-channel-resolution.md) (off-channel resolution
notes) landed as
[wave 35](docs/waves/35-a-phone-call-is-not-a-quote.md).
§7.4's local-only gate re-attack landed as
[wave 36](docs/waves/36-the-gate-checked-the-name-not-the-hop.md).
The Ollama/oMLX parity inventory landed as
[wave 37](docs/waves/37-the-backends-differed-in-more-places-than-the-table.md).
`chunking.py` overlap landed as
[wave 38](docs/waves/38-the-next-chunk-started-with-more-than-it-could-hold.md);
`translator.py`'s re-attack (bugs 61–62) landed as
[wave 39](docs/waves/39-the-prefix-made-a-translation-look-like-a-source.md).
The last §7.4 cluster (OCR reader gap, NFC/NFD lookup, concurrency characterisation —
bugs 63–64) landed as
[wave 40](docs/waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md).
Audit Phase 4 started as
[wave 41](docs/waves/41-the-password-was-filed-under-no-one.md) (C9/C10 partial);
Phase 4 continued as
[wave 42](docs/waves/42-the-unload-returned-before-the-stop.md) (C4–C6, C8);
C7 and L7 landed as
[wave 43](docs/waves/43-a-file-of-typos-looked-like-no-file.md);
I3 landed as
[wave 44](docs/waves/44-the-until-excluded-the-month-it-named.md);
A4 landed as
[wave 45](docs/waves/45-the-skip-died-on-a-typed-overlap.md);
ACQ-4 landed as
[wave 46](docs/waves/46-a-quoted-uidvalidity-superseded-the-mailbox.md);
the Phase 4 remainder (ACQ-5–8, L8, leftover `resolve()` callers) landed as
[wave 47](docs/waves/47-the-two-spellings-were-two-messages.md) (A9 remains
a deliberate leave).
Feature 14b landed as
[wave 48](docs/waves/48-every-message-rewrote-the-map.md).
[Feature 29](docs/features/29-naming-what-this-became.md) (the coordinated rename
pass — `corpus`, `import-imap`, `unit_summary.md`) landed as
[wave 49](docs/waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md).
[Feature 35](docs/features/35-remote-models-on-explicit-request.md)
landed as [wave 50](docs/waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md).
Citation-to-summary, `query --says-attached`, `query --unresolved-people`, and INDEX_VERSION 8
(DECISIONS #19 settled) landed as
[wave 51](docs/waves/51-the-citation-landed-on-a-directory-listing.md).
`corpus nest-mail` (ACQ-1's operator move; chat stays at the archive root) landed as
[wave 52](docs/waves/52-the-chat-sat-in-the-same-dated-folder.md).
Equal `<account>/<folder>/` trees for every IMAP stream once a second account exists
landed as [wave 53](docs/waves/53-the-primary-skipped-the-folder-the-others-used.md).
Named IMAP folders only (INBOX is not assumed) landed as
[wave 54](docs/waves/54-inbox-arrived-without-being-named.md).
One settings field, `folders`, landed as
[wave 55](docs/waves/55-folder-and-folders-were-the-same-list.md).
IMAP mailbox names with umlauts (modified UTF-7 on the wire) landed as
[wave 56](docs/waves/56-select-encoded-the-folder-as-ascii.md).
SELECT uses the server's Unicode spelling of the mailbox landed as
[wave 57](docs/waves/57-the-server-spelled-o-as-two-characters.md).
`people --draft` and `summarize --only-repair` landed as
[wave 58](docs/waves/58-the-listing-was-not-a-people-file.md) (DECISIONS #9).
`query --save` / `--load` and `people --ignore-below` landed as
[wave 59](docs/waves/59-the-question-lived-in-the-shell-history.md).
Indexed stubs still count; a stale-index re-draft writes nothing, landed as
[wave 60](docs/waves/60-the-stubs-were-still-people-after-the-file-was-gone.md).
`corpus serve` (loopback people workshop) landed as
[wave 61](docs/waves/61-the-workshop-bound-only-this-machine.md).
A truncated generation now reports reasoning length and a bounded copy of the JSON, landed as
[wave 62](docs/waves/62-the-cap-named-a-count-not-the-text.md).
Review cards attach or mark distinct; the people list is everyone in people.json, landed as
[wave 63](docs/waves/63-keep-did-nothing-on-two-people.md).
A truncated generation names every completion-field length; `make quote-stall` writes the nested-quote unit, landed as
[wave 64](docs/waves/64-the-unread-keys-had-no-length.md).
Keep attaches every selected address from the same message to one person, landed as
[wave 65](docs/waves/65-one-message-had-several-mailboxes.md).
Merge into… is a searchable list of people, landed as
[wave 66](docs/waves/66-merge-into-was-a-combo-box.md).
The merge list stays open after a write, landed as
[wave 67](docs/waves/67-the-merge-list-closed-after-one-name.md).
Merge sits next to the name and the card stays until Next, landed as
[wave 68](docs/waves/68-the-merge-jumped-to-the-next-name.md).
The people list is an editor for notes, identities and status, landed as
[wave 69](docs/waves/69-the-list-could-not-undo-a-merge.md).
Query pages every hit and opens the unit, landed as
[wave 70](docs/waves/70-the-query-named-a-folder-not-a-fact.md).
A scan filed as a person goes on a redo list, landed as
[wave 71](docs/waves/71-the-card-named-a-scan-not-a-person.md).
A place, role or building is a queryable collective; the workshop is two panes, landed as
[wave 72](docs/waves/72-the-stub-named-a-kindergarten-not-a-person.md).
Query hits are a title and a blurb; the original opens in a modal, landed as
[wave 73](docs/waves/73-the-click-opened-a-tab-not-the-letter.md).
Merge sits under the card; kinds come from Python; the viewer grows, landed as
[wave 74](docs/waves/74-this-is-that-person-sat-beside-the-letters.md).
Merge stays on the person you were filing; identities can be taken off, landed as
[wave 75](docs/waves/75-merge-jumped-to-the-other-person.md).
A review or stub on List folds into the kept person, landed as
[wave 76](docs/waves/76-a-review-spelling-could-not-join-the-person.md).
List does not show event quotes, landed as
[wave 77](docs/waves/77-the-list-did-not-need-the-letter.md).
`import-url` and knowledge (INDEX_VERSION 9) landed as
[wave 78](docs/waves/78-a-handbook-is-not-a-conversation.md).
`--process` on import-* landed as
[wave 79](docs/waves/79-the-import-converted-the-archive-it-was-adding-to.md).
Query hits sit beside the form; a person is mentioned, sender or recipient;
Import is in the workshop, landed as
[wave 80](docs/waves/80-the-hits-sat-under-the-form.md).
Open decision: #11.
[Feature 34](docs/features/34-pdf-comment-anchoring.md)
landed as [wave 27](docs/waves/27-a-comment-needs-the-text-it-was-written-about.md).
Phase 2 product (L1/I7, I1, L5, I4/I5/I6)
is [waves 24](docs/waves/24-the-export-already-knew-who-spoke.md) and
[26](docs/waves/26-a-task-is-not-an-obligation.md). Phase 1 seams are
[wave 23](docs/waves/23-the-suite-could-not-see-a-seam.md). The package-layout
pass is [wave 22](docs/waves/22-packages-at-the-top.md);
[docs/REFACTORING.md](docs/REFACTORING.md) is the map of what moved.
[docs/AUDIT-2026-08-22.md](docs/AUDIT-2026-08-22.md) is a snapshot — Phase 0
Criticals closed in waves 20–21; Phase 1 seams in wave 23; Phase 2 in waves 24 and 26.

Pipeline: `acquire → convert → summarize → render` (translate opt-in). Frozen `PipelineSettings`; one `cli.COMMANDS`. Acquisition writes *analysis units* (folder + `unit_metadata.json`).

```bash
uv run corpus import-imap [--process] | import-files --from DIR [--knowledge] [--process] | import-chat --from PATH [--refresh | --backfill-fingerprints] [--process] | import-url URL [--knowledge] [--process]
make test | testdata | quote-stall | test-ocr | test-model | test-relations | diag | probe F=…
uv run corpus budget | control | dedupe | reorganize | nest-mail | diag | index | query | people | annotate | relate
```

`make test` is the suite's entry point; the marked targets need a local model
(`test-model`, `test-relations`) or Tesseract (`test-ocr`) and are skipped by
default. `make diag` writes a redacted bundle describing a run — send that
rather than a pasted log ([feature 36](docs/features/36-a-diagnostic-bundle-instead-of-a-paste.md)).
`scripts/probe FILE` runs a throwaway script from the repo root whatever your
current directory is, which is the only reason a scratch probe fails to import
`email_to_disk` or `tests`.

Prompts are files under `src/email_to_disk/prompts/` (`--prompt-dir` overrides). An edit changes `prompt_id` and stale-marks every analysis — bench first, with [`bench-a-change`](.claude/skills/bench-a-change/SKILL.md). `prompt_id` covers five ingredients: the extraction JSON schema, the extraction template before substitution, the context instruction (A5), the four chunking inputs and decoding switches (A6), and the rendered system prompt.

Skills in `.claude/skills/` carry *procedures*; rules stay in `.claude/memory/`.

## Style

4-space indent, double quotes, type hints on signatures, f-strings, `print()` for user output (no logging framework). Comments explain the non-obvious only. Modules stay small and single-purpose.

Edit files under `src/` and `docs/` with Edit or Write. A `PreToolUse` hook
refuses a Python heredoc that rewrites them: that pattern reimplements Edit's
unique-match-or-fail contract without its atomicity, and twice wrote
successfully and then crashed, leaving a module unimportable. Reading with a
heredoc is untouched.
