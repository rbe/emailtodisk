# Features

Design ideas, one file per idea. Two sources: the three audits behind
[`docs/bugs/`](../bugs/README.md), and capability proposals from the project owner. These are
things worth a conversation, not a backlog. None of them proposes a new runtime dependency;
[feature 42](42-voice-messages-and-every-sentence-findable.md)'s later engines would be the first
optional ones, at the owner's call. Its first engine, whisper.cpp, is a program the owner
installs, as Tesseract is.
The local-only guarantee is the default; [feature 35](35-remote-models-on-explicit-request.md)
opens it only on `--remote PROVIDER` for one run.

Ideas 1–6 were originally one document, split here into one file per idea so a reader chasing a
single idea (or a single cross-reference from `docs/bugs/`) doesn't have to page through the
rest. File numbers are stable identifiers and are referenced from `docs/bugs/` and from each
other; they are not a priority order on their own — which is why a built idea keeps its number
and its file rather than being removed.

## Built

The numbered ideas below have shipped, in whole or in part. Each page keeps its original proposal
untouched and carries a **What shipped** section at the end recording what was actually built,
where it diverges from the proposal, and how the page's open questions were answered — including
the places the proposal was wrong. They stay in the lists below at their own numbers, marked,
because everything that referenced them still does. [19](19-absence-queries.md) and
[26–28](26-dedupe-exported-duplicates.md) are the exceptions to the shape: they were never
proposed separately, so their pages were written after they shipped.

**Next is not another idea on this list.** The package-layout pass landed as
[wave 22](../waves/22-packages-at-the-top.md). Audit Phase 1 seams landed as
[wave 23](../waves/23-the-suite-could-not-see-a-seam.md). Phase 2 product
landed as [wave 24](../waves/24-the-export-already-knew-who-spoke.md) and
[wave 26](../waves/26-a-task-is-not-an-obligation.md). PDF comment anchors
([feature 34](34-pdf-comment-anchoring.md)) landed as
[wave 27](../waves/27-a-comment-needs-the-text-it-was-written-about.md).
Phase 3 started as [wave 28](../waves/28-the-budget-did-not-count-the-background.md)
(B1); A5/A6 landed as
[wave 29](../waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md);
A1/A2/A8 landed as
[wave 30](../waves/30-the-caveat-could-not-see-the-cut-or-the-reason.md);
bug 52 / DECISIONS #4 landed as
[wave 31](../waves/31-the-history-named-a-machine-not-an-archive.md);
DECISIONS #8 landed as
[wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md);
the wave 30 leftover (graded caveats on action items and participant markers)
landed as
[wave 33](../waves/33-the-caveat-stopped-at-the-event.md); feature 24
(`EXPLAIN.json` / `EXPLAIN.md` beside the unit) landed as
[wave 34](../waves/34-the-trace-lived-at-the-root-away-from-the-records.md);
[feature 22](22-off-channel-resolution.md) (off-channel resolution notes)
landed as
[wave 35](../waves/35-a-phone-call-is-not-a-quote.md).
§7.4's local-only gate re-attack landed as
[wave 36](../waves/36-the-gate-checked-the-name-not-the-hop.md).
The Ollama/oMLX parity inventory landed as
[wave 37](../waves/37-the-backends-differed-in-more-places-than-the-table.md).
`chunking.py` overlap landed as
[wave 38](../waves/38-the-next-chunk-started-with-more-than-it-could-hold.md);
`translator.py`'s re-attack (bugs 61–62) landed as
[wave 39](../waves/39-the-prefix-made-a-translation-look-like-a-source.md).
The last §7.4 cluster (OCR reader gap, NFC/NFD lookup, concurrency characterisation —
bugs 63–64) landed as
[wave 40](../waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md).
Audit Phase 4 started as
[wave 41](../waves/41-the-password-was-filed-under-no-one.md) (C9/C10 partial);
Phase 4 continued as
[wave 42](../waves/42-the-unload-returned-before-the-stop.md) (C4–C6, C8);
C7 and L7 landed as
[wave 43](../waves/43-a-file-of-typos-looked-like-no-file.md);
I3 landed as
[wave 44](../waves/44-the-until-excluded-the-month-it-named.md);
A4 landed as
[wave 45](../waves/45-the-skip-died-on-a-typed-overlap.md);
ACQ-4 landed as
[wave 46](../waves/46-a-quoted-uidvalidity-superseded-the-mailbox.md);
the Phase 4 remainder (ACQ-5–8, L8, leftover `resolve()` callers) landed as
[wave 47](../waves/47-the-two-spellings-were-two-messages.md).
14b landed as [wave 48](../waves/48-every-message-rewrote-the-map.md); feature 29
(the coordinated rename pass — `corpus`, `import-imap`, `unit_summary.md`) landed as
[wave 49](../waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md).
[Feature 35](35-remote-models-on-explicit-request.md) landed as
[wave 50](../waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md).
Citation-to-summary, `query --says-attached`, and `query --unresolved-people` landed as
[wave 51](../waves/51-the-citation-landed-on-a-directory-listing.md) (INDEX_VERSION 8).
`corpus nest-mail` landed as
[wave 52](../waves/52-the-chat-sat-in-the-same-dated-folder.md).
Equal `<account>/<folder>/` trees landed as
[wave 53](../waves/53-the-primary-skipped-the-folder-the-others-used.md).
Named IMAP folders only (INBOX is not assumed) landed as
[wave 54](../waves/54-inbox-arrived-without-being-named.md).
One settings field, `folders`, landed as
[wave 55](../waves/55-folder-and-folders-were-the-same-list.md).
IMAP mailbox names with umlauts (modified UTF-7 on the wire) landed as
[wave 56](../waves/56-select-encoded-the-folder-as-ascii.md).
SELECT uses the server's Unicode spelling of the mailbox landed as
[wave 57](../waves/57-the-server-spelled-o-as-two-characters.md).
`people --draft` and `summarize --only-repair` landed as
[wave 58](../waves/58-the-listing-was-not-a-people-file.md) (DECISIONS #9).
`query --save` / `--load` and `people --ignore-below` landed as
[wave 59](../waves/59-the-question-lived-in-the-shell-history.md).
Indexed stubs still count; a stale-index re-draft writes nothing, landed as
[wave 60](../waves/60-the-stubs-were-still-people-after-the-file-was-gone.md).
`corpus serve` (loopback people workshop and clickable QuerySpec) landed as
[wave 61](../waves/61-the-workshop-bound-only-this-machine.md).
A truncated generation now reports reasoning length and a bounded copy of the JSON, landed as
[wave 62](../waves/62-the-cap-named-a-count-not-the-text.md).
Review cards attach or mark distinct; the people list is everyone in people.json, landed as
[wave 63](../waves/63-keep-did-nothing-on-two-people.md).
A truncated generation names every completion-field length; `make quote-stall` writes the nested-quote unit, landed as
[wave 64](../waves/64-the-unread-keys-had-no-length.md).
Keep attaches every selected address from the same message to one person, landed as
[wave 65](../waves/65-one-message-had-several-mailboxes.md).
Merge into… is a searchable list of people, landed as
[wave 66](../waves/66-merge-into-was-a-combo-box.md).
The merge list stays open after a write, landed as
[wave 67](../waves/67-the-merge-list-closed-after-one-name.md).
Merge sits next to the name and the card stays until Next, landed as
[wave 68](../waves/68-the-merge-jumped-to-the-next-name.md).
The people list is an editor for notes, identities and status, landed as
[wave 69](../waves/69-the-list-could-not-undo-a-merge.md).
Query pages every hit and opens the unit, landed as
[wave 70](../waves/70-the-query-named-a-folder-not-a-fact.md).
A scan filed as a person goes on a redo list, landed as
[wave 71](../waves/71-the-card-named-a-scan-not-a-person.md).
A place, role or building is a queryable collective; the workshop is two panes, landed as
[wave 72](../waves/72-the-stub-named-a-kindergarten-not-a-person.md).
Query hits are a title and a blurb; the original opens in a modal, landed as
[wave 73](../waves/73-the-click-opened-a-tab-not-the-letter.md).
Merge sits under the card; kinds come from Python; the viewer grows, landed as
[wave 74](../waves/74-this-is-that-person-sat-beside-the-letters.md).
Merge stays on the person you were filing; identities can be taken off, landed as
[wave 75](../waves/75-merge-jumped-to-the-other-person.md).
A review or stub on List folds into the kept person, landed as
[wave 76](../waves/76-a-review-spelling-could-not-join-the-person.md).
List does not show event quotes, landed as
[wave 77](../waves/77-the-list-did-not-need-the-letter.md).
`import-url` and knowledge (INDEX_VERSION 9) landed as
[wave 78](../waves/78-a-handbook-is-not-a-conversation.md).
`--process` on import-* landed as
[wave 79](../waves/79-the-import-converted-the-archive-it-was-adding-to.md).
Query hits sit beside the form; Import is in the workshop, landed as
[wave 80](../waves/80-the-hits-sat-under-the-form.md).
Open decision is #11 (input/output split inside unit folders).

| idea | shipped in | in one line |
|---|---|---|
| [1. Modernise `translator.py`](01-modernise-translator.md) | `75ef5fb` | All four items, plus provenance front matter the proposal did not ask for; closed [bugs 1, 2 and 4](../bugs/translator.md) together, as the page argued they would be. |
| [3. Verification as a graded outcome](03-graded-verification-outcome.md) | `8e8f351` (schema 3), `79f886f` | A measured `overlap` per record, a grade *derived* from it at render time, and a `reverify` command that re-measures with no model calls. Offsets were not built. |
| Schema 7: participants say where they came from | this pass | A directory has no envelope, but its documents name people. The model may name a participant only by quoting the text that does, enforced by the extraction schema and verified like any event. Headers stay ground truth; `unrecorded` is the third state. |
| [10. Multiple accounts and folders](10-multiple-accounts-and-folders.md) | this pass | `imap.accounts` and `imap.folders`, each stream in its own tree with its own export state — so two accounts cannot collide on UID 4711 without `ExportState` learning about accounts. Every stream uses `<account>/<folder>/` from its first export, one account with one folder included ([wave 92](../waves/92-every-stream-gets-its-own-directory-from-the-start.md); before it, only once a second account existed, [wave 53](../waves/53-the-primary-skipped-the-folder-the-others-used.md)). INBOX is exported only when named ([wave 54](../waves/54-inbox-arrived-without-being-named.md)); the settings object has one list, `folders` ([wave 55](../waves/55-folder-and-folders-were-the-same-list.md)). The merged-timeline question answered itself: `output_dir` was always above the per-account trees. `corpus nest-mail` ([wave 52](../waves/52-the-chat-sat-in-the-same-dated-folder.md)) is the one-time migration for mail an older archive keeps anywhere else, next to chat; since [wave 99](../waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md) it is `nest` and moves chat, files and web units into their own trees too. |
| [13. Chat exports](13-chat-exports-as-a-source.md) | this pass | `import-chat` for WhatsApp and Telegram, recognised by structure. Bursts, not days; the threshold is frozen on first import — measured, re-deriving would have collapsed it 3h → 20min and re-cut every earlier segment. Its one open gap is **closed**: carried context now sits outside the extraction markers, split before chunking so a boundary cannot promote it. |
| [9. A `Source` abstraction](09-source-abstraction.md) | this pass | The unit record, the vocabulary and three acquisition stages. The analysis stage never sees a `Source` — `list_unit_dirs` + `load_unit` already was the universal reader — so what had to generalise is the record the page does not name. The formal interface is deliberately still open: with three implementations built, enumeration turns out to have nothing in common between them. |
| [11. A directory as input](11-directory-as-input-source.md) | this pass | `import --from DIR`, with the unit rules exactly as decided and the size guard refusing rather than reinterpreting. Re-import identity is feature 5's mechanism, as the page predicted. Found two write-on-top-of-something bugs. |
| [12. `.txt` and `.md` as input](12-text-and-markdown-as-input.md) | this pass | `import` records the files it brought in, so a `.md` is an input whatever its name looks like — including `Angebot_final.md` beside `Angebot.md`, bug 19's exact shape. No `report.md.md`: an imported `.md` needs no conversion. |
| [8. Output language](08-output-language-evidence-vs-presentation.md) | this pass | One rule, one file, substituted into both analyzer prompts so they cannot be reworded apart — which is what had happened. Placement inside `<critical_rules>` was measured, not chosen: stated first it cost an event, stated last it gained a lower `statement` share. |
| [2. Sidecar provenance](02-sidecar-provenance-tracking.md) | this pass | Extraction records what it wrote, in a merged per-folder `.sidecars.json` — not front matter, because a sidecar's bytes are the model's input and its mtime is what `--redo-changed-sources` runs on. Recording skips too means one `convert` backfills an existing archive without re-extracting anything. Closes feature 17's OCR-trust gap. |
| [4. Per-document extraction coverage](04-extraction-coverage-reporting.md) | this pass | Half (a): five outcomes rather than one count, because "no body" is four findings and only one is a defect — an HTML body that yields no text has a floor of zero, so it can be stated as a fault. `report` derives the same verdict for mail exported before the field existed, so the archive already on disk is auditable without re-exporting it. Half (b), per-chunk counters, is still open. |
| [5. Content-addressed message identity](05-content-addressed-message-identity.md) | this pass | Identity recorded and consulted, folder names untouched. Closes bugs 7 and 26 at the root — a re-export finds the folder it already has instead of forking the mailbox. Two signals, because a `Message-ID` alone is forgeable; the fallback digest nearly shipped over the body alone, which merged every message sharing one. |
| [14a. The derived read index](14-scale-sqlite-state-and-sharding.md) | this pass | `index`: a SQLite view *of* the archive, built by reading it. Splits 14 in two — everything [17](17-query-and-navigation-ui.md) needs is the read index, everything that risks a live archive is the write-path migration, so a wrong schema costs a rebuild in seconds rather than a migration. Read-only is enforced rather than intended: the ordinary read path upgrades an older `analysis.json` in place, and a test asserts the mailbox is byte-identical after an index run. Phase B adds [17](17-query-and-navigation-ui.md)'s person model — `people`, `aliases`, `mentions`, with `people.json` as the hand-written merge path — designed as a list of refusals: no fuzzy matching, a shared name is `ambiguous` rather than a guess, and what cannot be resolved stays a counted row. |
| [14b. Export state, day sharding, `reorganize`](14-scale-sqlite-state-and-sharding.md) | [wave 48](../waves/48-every-message-rewrote-the-map.md) | `.acquisition.sqlite3` replaces the quadratically-rewritten `export_state.json` — one `INSERT` per message in a single transaction. New units land under `YYYY-MM-DD/`; older archives keep working. `reorganize` migrates month folders to day folders, rebuilds the acquisition store from `unit_metadata.json`, and re-renders the timeline. `--dry-run` and `--keep-layout` flags. DECISIONS #5 settled; DECISIONS #3 unblocked. |
| [17. Query and navigation](17-query-and-navigation-ui.md) | this pass | `query`: all four example queries, from the index, **with no socket**. The page argued for a UI and then proved the search is the small part — three of four queries are structured joins — so taking its own finding seriously produced a command, and `corpus serve` is the first network-facing surface, loopback-only. Every person query prints how much of the corpus it cannot reach; unverified records are shown and marked rather than hidden, the opposite of [19](19-absence-queries.md) and for the stated reason. All three relation tiers shipped: reply-edge pairing, structural candidates, and `relate` (model adjudication). Chat speakers enter as headers and a verdict stores kind and quote beside the ordinal ([wave 24](../waves/24-the-export-already-knew-who-spoke.md)). An `ActionItem` is the per-unit task list, not a graph node; `people.json` overrides a demotion ([wave 26](../waves/26-a-task-is-not-an-obligation.md)). Early measurement: 911 obligations, 166 by a header fact, 574 only by a guess; a later index over the same archive reported 1,673 / 168 / 386 — dated counts, not a contradiction. The remaining gap on this page is embeddings and unit pages, not a missing query command. `corpus people --draft` ([wave 58](../waves/58-the-listing-was-not-a-people-file.md)) writes `people.json` stubs from unresolved mentions (DECISIONS #9). `query --save` / `--load` and `people --ignore-below` ([wave 59](../waves/59-the-question-lived-in-the-shell-history.md)) are the files the UI persists. Indexed stubs still count after `index`; a re-draft against a stale index writes nothing ([wave 60](../waves/60-the-stubs-were-still-people-after-the-file-was-gone.md)). `corpus serve` ([wave 61](../waves/61-the-workshop-bound-only-this-machine.md)) is loopback-only: a people queue and a QuerySpec form. Review cards attach a spelling to one mailbox or record two different people; `/list` is everyone in `people.json` ([wave 63](../waves/63-keep-did-nothing-on-two-people.md)). Keep takes every selected address from the same message ([wave 65](../waves/65-one-message-had-several-mailboxes.md)). Merge into… is a searchable list ([wave 66](../waves/66-merge-into-was-a-combo-box.md)). The picker stays open after a write ([wave 67](../waves/67-the-merge-list-closed-after-one-name.md)). Merge sits next to the name; the card stays on that person until Next ([wave 68](../waves/68-the-merge-jumped-to-the-next-name.md)). The list editor holds notes, identities and status ([wave 69](../waves/69-the-list-could-not-undo-a-merge.md)). Query pages hits, opens the unit, and picks a person from a list ([wave 70](../waves/70-the-query-named-a-folder-not-a-fact.md)). A scan that is scrambled OCR goes on a redo list ([wave 71](../waves/71-the-card-named-a-scan-not-a-person.md)). A place, role or building is a queryable collective; the workshop is two panes and an open unit lists its files ([wave 72](../waves/72-the-stub-named-a-kindergarten-not-a-person.md)). Query hits are a title and a blurb; the original opens in a modal, not a new tab ([wave 73](../waves/73-the-click-opened-a-tab-not-the-letter.md)). Merge sits under the card; kinds come from Python; the viewer grows with the letter ([wave 74](../waves/74-this-is-that-person-sat-beside-the-letters.md)). Merge stays on the person you were filing; identities can be taken off ([wave 75](../waves/75-merge-jumped-to-the-other-person.md)). A review or stub on List folds into the kept person ([wave 76](../waves/76-a-review-spelling-could-not-join-the-person.md)). List does not show event quotes ([wave 77](../waves/77-the-list-did-not-need-the-letter.md)). |
| [30. Time of day on a record](30-time-of-day-on-records.md) | this pass | `DatePrecision.MINUTE`, so a chat burst's minute-stamped facts stop collapsing to a date. Most of the parsing already existed; what was missing was a precision able to describe it, and an instrument repair — `report` re-derived date rules with `date.fromisoformat`, which rejects `2024-07-15T14:30` outright. The wording turned out to be the whole feature: phrased permissively the model ignored it, phrased imperatively it made **every fixture pass for the first time** and took `other` from 6.2% to 4.8%. |
| [32. OpenDocument extraction](32-opendocument-extraction.md) | this pass | `.odt`/`.ods`/`.odp` and the flat variants, `zipfile` + `ElementTree`, nothing installed. An unregistered format failed *invisibly* — not converted, not reported, not even a failure — which is the argument against waiting for MarkItDown to grow it. |
| [15. A `report` command](15-report-command.md) | `75ef5fb`, `0ba9373` | Terminal-only plus `--json`; distribution rather than one number, aggregate-only by test, and which facts rest on OCR text. |
| [16. PDF review comments](16-pdf-comment-annotations-not-extracted.md) | `b3015db` | Recovered via `pdfplumber` (already present transitively) under a provenance heading; the separate-section shape won over inline placement. |
| [18. A conversation graph from threading headers](18-conversation-graph-from-threading-headers.md) | `422ad17` | A `threads` command: grouping that survives subject drift, reply latency, and who went quiet — all deterministic. Backfills from the stored `.eml`, so no re-export. |
| [19. Absence queries](19-absence-queries.md) | `b197c17`, [wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md) | `query --unanswered`: an obligation with nothing after it is a row. Two refusals carry it — a finding may not rest on an unverified quote (`--grade` defaults to `verified`), and a gap in the archive is not silence. `threads --absence` was the weaker message-level join and is gone. |
| [20. Reading the model's reasoning](20-reading-the-models-reasoning.md) | `052b376`, `48976d8` | `summarize --explain N`: stop inferring why a prompt rule misfires and read the model's own deliberation. Explains the *prompt*, not a run — under the schema grammar there is no deliberation to read. Found two prompt gaps in its first message that no statistic could show. |
| [21. Prompts as files](21-prompts-as-files.md) | `b978040`, `bf9609f`, [wave 29](../waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md) | All seven prompts leave Python for `prompts/*.md`, with `string.Template` so their JSON bodies need no brace-doubling. `analysis.prompt_dir` tries a variant without touching the repo; `prompt_hash` in schema 5 plus `--redo-changed-prompt` turn a prompt edit from re-running 434 messages into re-running the stale ones. The hash covers the schema, the extraction template, the context instruction, the chunking and decoding settings, and the rendered prompt. |
| [23. Fixtures covering every fact](23-fixtures-covering-every-fact.md) | `70ad2c7` | Seven groups closing measured gaps — `request` and `other` were produced by no fixture, nor were partial dates, nor forwarded messages. Expectations assert facts rather than golden files, so a prompt change does not rewrite them. Found [bug 42](../bugs/analysis.md) on their first run. |
| [26. `dedupe`](26-dedupe-exported-duplicates.md) | `c1d6674` | Export never compared `message_id` to anything, so 13 of 434 messages were exported, analysed and timelined twice. Two refusals carry it — a Message-ID alone is not enough to act on, and nothing is deleted. Does not stop new duplicates; [feature 5](05-content-addressed-message-identity.md) is the root fix. |
| [27. `budget`](27-budget-do-the-numbers-agree.md) | `c84ebfc`, `228182f`, [wave 28](../waves/28-the-budget-did-not-count-the-background.md) | Five numbers govern whether a run completes and all five were chosen in isolation: the schema permitted ~4330-token responses against a 4096 cap, so truncation was a *design outcome*. Measures rather than assumes, and flags a reading taken while another run held the server. The chunk budget now subtracts the carried-context block a chat unit attaches after the split; the check that stayed green on that overflow is the one that was only sizing the bare wrapper. |
| [25. Provider capabilities and inference provenance](25-provider-capabilities-and-inference-provenance.md) | `c9c0825`, schema 6, [wave 37](../waves/37-the-backends-differed-in-more-places-than-the-table.md) | Ollama and oMLX do not work the same, and the declarations say so. Schema 6 records *where* each analysis was computed. The §7.4 inventory is on the page; three accidental silences closed (a `top_k` only one backend heard, a fence-stripper that named the other provider, a rejected schema Ollama re-probed every chunk). |
| [28. `control`](28-pausing-a-long-run.md) | `128a3a8` | Pause and resume from another terminal. A file, not the daemon that was asked for — this needs one bit of state, and a daemon carries a lifecycle for the same bit. Says the thing most likely to disappoint: pausing frees the GPU, not its memory. |
| [31. Linked citations](31-linked-citations-in-the-timeline.md) | this pass | Timeline citations resolve to archive-relative paths at `render` time. No schema change; two units sharing a folder name get no link rather than a guessed one. |
| [33. Chat reply edges](33-chat-replies-and-repeated-messages.md) | this pass | Telegram `reply_to` enters the same graph as mail `In-Reply-To`. WhatsApp quotes are not reconstructed. `--refresh` rewrites bursts in place; `--backfill-fingerprints` stamps identity on a pre-fingerprint archive. |
| [36. `diag`](36-a-diagnostic-bundle-instead-of-a-paste.md) | [wave 25](../waves/25-the-owner-was-the-instrument.md) | Seven messages had carried 330,432 characters of pasted server log — 1,016 repetitions of one `srv update_slots` line — because nothing here reported on a run in progress. Reduces that log to distributions, states the five numbers `budget` checks, counts the archive, and redacts. Calls no model, and a test asserts it. Its first draft over-redacted and ate its own subject; only path segments are eligible now. The bundle records the configured provider's version, which the archive cannot recover after the fact. |
| [37. A page is not a conversation](37-a-page-is-not-a-conversation.md) | [wave 78](../waves/78-a-handbook-is-not-a-conversation.md) | `import-url` copies one `https://` page and its document links as one unit. `--knowledge` files the unit so `summarize` skips the model and obligation extraction. INDEX_VERSION 9 (`units.register`); knowledge text is in FTS. Inbound GET is not `--remote`. `--process` on import-* ([wave 79](../waves/79-the-import-converted-the-archive-it-was-adding-to.md)) converts and summarises only the units this run wrote. `refile` files an already-imported unit ([wave 83](../waves/83-the-page-sat-among-the-letters.md)). |
| [34. PDF comment anchors](34-pdf-comment-anchoring.md) | [wave 27](../waves/27-a-comment-needs-the-text-it-was-written-about.md) | A review comment quotes the sentence it marks. Text-markup `QuadPoints` intersect word boxes in PDF user space; a sticky note and a scan keep a page and no guessed span. Inline placement is still declined. Recovering it is `convert --force --only pdf`. |
| [24. Explain traces beside the message, and machine-readable](24-explain-artifacts-per-message.md) | [wave 34](../waves/34-the-trace-lived-at-the-root-away-from-the-records.md) | `EXPLAIN.json` (the structured record, prompt embedded) and `EXPLAIN.md` (rendered from it) beside each traced unit; `EXPLAIN.md` at the archive root as the run index. Stale banner when `analysis.json` carries a different `prompt_hash`. History keyed on prompt id and `report` reading traces are deliberately deferred. |
| [22. Recording what happened away from the archive](22-off-channel-resolution.md) | [wave 35](../waves/35-a-phone-call-is-not-a-quote.md) | `annotate` writes sibling `annotations.json` against `(source_file, quote)`; `index` (v7) reads it; `query --unanswered` excludes a matching span. Captioned on `unit_summary.md`, not the timeline. Does not create events. |
| **[29. Naming what this became](29-naming-what-this-became.md)** | [wave 49](../waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md) | `corpus` replaces `email-pipeline` as the console script (`email-pipeline` kept as alias); `import-imap` / `import-files` / `import-chat` replace `export` / `import` / `import-chat` (`export` and `import` kept as aliases); `--archive-dir` is the primary flag (`--dir` alias, `dest` unchanged); `unit_summary.md` replaces `email_summary.md` (old name kept in `ANALYSIS_OUTPUT_NAMES`, read never written). Python package `email_to_disk` and git history untouched. DECISIONS #1 closed: `unit_summary.md`. |
| **[35. Remote models on explicit request](35-remote-models-on-explicit-request.md)** | [wave 50](../waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md) | `--remote PROVIDER` opens the gate for one invocation; config.json and env cannot. Loud, naming the host. No fallback. `OpenAIProvider` speaks chat-completions. Schema 6 already records where each analysis was computed. Tests stay hermetic. `CLAUDE.md` replaced in the same change. |
| [39. `.doc`, `.ics` and `.zip`](39-reading-doc-ics-and-zip-attachments.md) | [wave 93](../waves/93-a-doc-is-whatever-the-sender-called-one.md) | Three of the formats the RC8 count named, stdlib only. `.doc`: the compound file and piece table by `struct`, table rows from paragraph properties, notes as Markdown footnotes; Word 6.0/95 in its fonts' code page; read by content, so RTF, HTML or a renamed `.docx` under the name is read too. `.ics`: times on the archive's clock, Windows zone names as written, a series described rather than expanded. `.zip`: members through the registry into one sidecar, nothing unpacked into the folder, bounded against bombs. Checked against Apache POI's 160 Word files. |
| [40. Who said it, to whom, about whom, and when](40-who-said-it-and-when.md) | [wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md) | Every source is cut into spans with one envelope — who wrote it, to whom, who passed it on, when, each with how it was known — and a record takes its span's. Derived at `index` time (`INDEX_VERSION` 11: `statements` and `record_roles`), with no model and no re-analysis. A reply's quoted history is its own author's, and a copy whose original is in the archive is hidden; a chat forward is its author's, passed on by the forwarder; a letter's author, addressee and date come from its closing, salutation and date line, a page's from its metadata. `query --said-by`, `--said-to`, `--about`, `--said-since` and `--said-until` select records, each with its denominator, and `index` prints the coverage that is the owner's first measurement. `render` writes a `said:` line under each record of `unit_summary.md` and the timeline shards, and the workshop shows the same line and asks by the same roles. The model's half (RV4's context block, RV2, `actors` as "about", plain document roles) is not built. |
| [41. A correction a re-run cannot erase](41-a-correction-a-re-run-cannot-erase.md) | [wave 97](../waves/97-a-correction-lives-beside-the-analysis-it-corrects.md) | A hand-corrected sidecar is kept by `convert --force` and by Redo, protected by a digest in `.sidecars.json`; `--discard-edits` replaces it after setting it aside, `--mark-edited` protects one edited before digests existed. Records are corrected in a per-unit `corrections.json` (`corpus correct`, or Correct, Hide and Restore in the workshop), never in `analysis.json`, which `store.save` now refuses to write with a correction in it. Everything that shows records applies the corrections; nothing that writes `analysis.json` reads them, and a test lists each reader. `INDEX_VERSION` 12 keeps hidden records flagged behind views, counts each correction's state and names the ones to re-check; `query --include-hidden` and `--corrections`. `said_by` / `said_to` overrides carry the evidence `review`; an added record's quote is checked as the model's are. |

Three are **partly delivered**. [Feature 17](17-query-and-navigation-ui.md) has its store, its
person model, its query surface, all three relation tiers, and a loopback UI.
Embeddings and unit pages did not ship.
[Feature 7](07-externalise-prompts-and-templates.md) got its prompt half from
[21](21-prompts-as-files.md) — files, `string.Template`, a prompt hash, an override directory —
while its output-template half is untouched. Its page recorded one divergence that was a real gap
rather than a preference: the fingerprint it specified covers the JSON schema and what shipped did
not, so a schema change was invisible to every `--redo-` flag. Filed as
[bug 46](../bugs/analysis.md) and now fixed as the page prescribed — found by reading the
specification against the code, since no run can show a re-run that fails to happen.
[Feature 4](04-extraction-coverage-reporting.md) is the other: its export half shipped and its
per-chunk half did not, because `map_reduce`'s deliberate genericity makes that a design question
rather than a detail.

[Feature 14](14-scale-sqlite-state-and-sharding.md) is now **fully built**: 14a (derived read
index, timeline shards) and 14b (`.acquisition.sqlite3`, day-sharded folders, `reorganize`) both
shipped. [Wave 48](../waves/48-every-message-rewrote-the-map.md) is the 14b record.

[Feature 2](02-sidecar-provenance-tracking.md) is **now built on both
sides**: the translator's front matter was the narrow first slice, and extraction now records what
it writes in a per-folder manifest — deliberately beside the sidecars rather than inside them,
because a sidecar's bytes are the model's input and its mtime is the signal
`--redo-changed-sources` runs on.
[Feature 6](06-disambiguate-german-dates.md) is **unmotivated** rather than pending: the risk it
repairs was measured and refuted.

## From the audits, in order of value

1. **[BUILT]** [Modernise `translator.py`](01-modernise-translator.md) — the one pipeline stage that
   never went through the refactor waves: no exclusion filter, no chunking, no structured result
   type, its own hand-rolled argparse. Fixed [bugs 1, 2, and 4](../bugs/translator.md) at the root
   instead of patching each symptom, which is what it predicted it would do.
2. **[BUILT]**
   [Record sidecar provenance instead of inferring it from filenames](02-sidecar-provenance-tracking.md) —
   the structural root of the "guess a file's role from its name" bug family
   ([bug 19](../bugs/extraction.md), [bugs 1 and 2](../bugs/translator.md)): nothing on disk
   records *why* a `.md` file exists, so every heuristic trades one silent-loss direction for
   the other. **Was a prerequisite** for [feature 12](12-text-and-markdown-as-input.md); the
   extraction side is now recorded, so what remains for 12 is the argument that a folder's manifest
   is *complete* — the step from "this file is ours" to "this file is not".
3. **[BUILT]** [Verification as a graded outcome, not a boolean](03-graded-verification-outcome.md) —
   replace `verified: bool` with a match-quality value and source offsets, so a mailbox's
   verification can be re-thresholded without re-running local inference. Targeted the same
   production risk as [bugs 20 and 28](../bugs/analysis.md). Shipped as schema 3 with the
   boolean/derived relationship inverted from the proposal, and without the offsets.
4. **[PARTLY DELIVERED]**
   [Surface per-document extraction coverage, not just per-email verification counts](04-extraction-coverage-reporting.md) —
   the same instrument that already caught the 4000-char truncation bug, applied one level up
   (export) and one level deeper (per-chunk, during analysis). The export half shipped, and its
   open question is answered: classify, don't count — four of the five outcomes have a legitimate
   non-zero count, one has a floor of zero, and only that one is stated as a fault. The per-chunk
   half is untouched, and `map_reduce`'s deliberate genericity is still the reason.
5. **[BUILT]** [Content-addressed message identity, so re-export cannot duplicate a mailbox](05-content-addressed-message-identity.md) —
   key the on-disk folder on something stable about the message itself, closing the shape of bug
   that [bugs 7 and 26](../bugs/export.md) are two angles on. Becomes more necessary, not less,
   under [feature 10](10-multiple-accounts-and-folders.md).
6. [Disambiguate `dd.mm.yyyy` dates using the analysis's own detected `language`](06-disambiguate-german-dates.md) —
   a small, safe carve-out from [entry 33](../bugs/analysis.md)'s strict-ISO-only rule, licensed
   by data already on the record. **No longer motivated:** the risk it repairs
   ([entry 36](../bugs/analysis.md)) was measured and refuted — 1014 of 1025 dates in the owner's
   419-message run are parseable ISO, 1 unparseable, 10 missing. Kept for the reasoning; revisit
   only if a measurement changes.

## Proposed capabilities

The owner's proposals — originally 7, 8, 10–14, 16, 17 and 22–25, then 29–35 and 38–42 — plus
the documents they forced out. Most are marked **[BUILT]** or **[PARTLY DELIVERED]** in the list;
the remaining unbuilt pages are the partly-delivered leftovers on
[7](07-externalise-prompts-and-templates.md) (output templates),
[4](04-extraction-coverage-reporting.md) (per-chunk counters),
[9](09-source-abstraction.md) (formal `Source` interface, deliberately open),
and [17](17-query-and-navigation-ui.md) (the UI), plus two proposals not yet built,
[38](38-the-same-person-saying-the-opposite-later.md) and
[42](42-voice-messages-and-every-sentence-findable.md). Feature 35 (remote models)
landed as
[wave 50](../waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md).
Feature 29 (CLI/artifact names) landed as
[wave 49](../waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md). Four of them ([10](10-multiple-accounts-and-folders.md),
[11](11-directory-as-input-source.md), [12](12-text-and-markdown-as-input.md),
[13](13-chat-exports-as-a-source.md)) turned out to be one feature wearing four hats, so the
shared abstraction they all need is written up separately as [9](09-source-abstraction.md) and
they reference it. [15](15-report-command.md) was raised as a smaller item and earned its own
page. [18](18-conversation-graph-from-threading-headers.md) is the third document forced out by
another: it is the capability the threading-header capture unlocks, written up separately because
[17](17-query-and-navigation-ui.md) depends on it and it is worth building on its own.
[19](19-absence-queries.md) is the fourth, and the only one written after the fact rather than
before: it is 17's absence section, restricted to what 18's edges make deterministic, and it is a
page because it made decisions of its own.

7. **[PARTLY DELIVERED]** [Externalise prompts and output templates](07-externalise-prompts-and-templates.md) — prompts
   and the Markdown artifacts as editable files under `config/`, resolved with `string.Template`
   rather than a template engine. Carries two requirements that are easy to miss: a prompt hash
   on `analysis.json`, and escaping built into the template layer so
   [bug 32](../bugs/analysis.md) cannot come back. **Decided:** the `prompt_version` fingerprint
   covers the template *before* substitution, the variable names, and the JSON schema — not the
   file's bytes (whitespace would invalidate everything) and not the resolved prompt (it differs
   per message and so answers nothing). **Also decided:** bundled defaults are overridden
   whole-file, with a `prompts init` that writes the current defaults out to start from and diff
   against — same inherit-nothing tradeoff as `--print-config`. Made more urgent by
   [entry 38](../bugs/analysis.md), where improving prompt and schema wording is the fix and
   currently means editing Python.
8. **[BUILT]** [Output language: source language throughout](08-output-language-evidence-vs-presentation.md) —
   **Decided:** every field stays in the source language; nothing is translated during analysis.
   The dual-store, render-time-language alternative was considered and rejected. The remaining work
   was **not** wording only, as the page assumed: the structured prompt had lost the rule entirely
   in an earlier rewrite, leaving `description` and `subtype` unconstrained. Now one file,
   `prompts/shared_language_rule.md`, substituted into both — and its *placement* within
   `<critical_rules>` is pinned by a measurement, because stating it first cost the corpus the
   `request` event [bug 42](../bugs/analysis.md) had just won.
9. **[PARTLY DELIVERED]** [A `Source` abstraction: where documents come from](09-source-abstraction.md) — **the
   keystone.** A `Source` yields analysis units (related documents plus identity, timestamp and
   participants). A mailbox, a directory, a chat export and a second account are four
   implementations of one interface. Also records three settled decisions — merged timeline (and
   therefore globally unique message identity), that every Source operates on a tree the pipeline
   owns (see 11), which keeps write placement out of the abstraction entirely, and that a `Source`
   is thin: it enumerates, segments, identifies and materialises, and does not own extraction —
   the format registry does, for every Source alike.
10. **[BUILT]** [Multiple mail accounts and multiple folders](10-multiple-accounts-and-folders.md) — falls
    out of 9. Forces the `(source, account, uidvalidity, uid)` key, because two accounts collide
    on UID 4711 immediately. **Decided:** one output tree per account. New open question this
    creates: where the merged, cross-account `MASTER_TIMELINE.md` lives, since it can no longer
    live inside either account's tree — interacts with 14's sharding decision.
11. **[BUILT]** [Any directory on disk as an input source](11-directory-as-input-source.md) — **Decided:**
    `import` copies input into a pipeline-owned tree first, the same relationship `export` has to
    IMAP, so no stage ever writes into a folder it does not own. **Also decided:** the unit is
    the *subdirectory* — one subdirectory of the import root is one unit however many files it
    holds, a loose file at the root is its own unit, and a subdirectory with an unreasonable file
    count gets a size guard rather than silently becoming one enormous unit. Open: re-import
    behavior (content hash, provenance) — overlaps
    [feature 5](05-content-addressed-message-identity.md).
12. **[BUILT]** [`.txt` and `.md` as input documents](12-text-and-markdown-as-input.md) — `.txt` already
    worked. `.md` is excluded from discovery by construction, and unblocking it *is*
    [feature 2](02-sidecar-provenance-tracking.md).
13. **[BUILT]** [Chat exports as a source, and how to segment them](13-chat-exports-as-a-source.md) — the
    parser is the easy part; the feature is a segmentation policy. Burst-based grouping with
    overlap, using the mechanism `llm/chunking.py` already implements for documents. **Decided:**
    burst (not day) is the unit, and the threshold is computed adaptively per conversation on
    first import, then frozen in the state store — later imports reuse it rather than
    re-segmenting and invalidating history already analysed.
14. **[BUILT]** [Prepare for a large dataset: SQLite state, day sharding, `reorganize`](14-scale-sqlite-state-and-sharding.md) —
    state in a stdlib `sqlite3` database, content in files. Not urgent: the corpus is a few
    hundred messages and nothing is breaking. Sequenced deliberately after 9. **Decided:** the
    database is derived, not authoritative — verified feasible from `export_metadata.json`'s
    existing fields — so a rebuild path is a hard requirement; and the timeline shards into
    per-period files plus an index rather than one file with a ceiling. **Also decided:** the
    timeline stays **pre-rendered**. Querying it at read time is an additional view added later
    if a real need appears, never a replacement — the database is derived and the files are the
    source of truth, so making the primary deliverable a view over a rebuildable cache inverts
    that. Built in two halves: **14a** (`index`, derived read index, timeline shards — everything
    [17](17-query-and-navigation-ui.md) needs, wrong schema costs a rebuild in seconds); **14b**
    (`.acquisition.sqlite3`, day-sharded folders, `reorganize` — [wave 48](../waves/48-every-message-rewrote-the-map.md)).
    DECISIONS #5 settled by 14b; DECISIONS #11 (input/output split) deliberately not done here.
15. **[BUILT]** [A `report` command over the stored analyses](15-report-command.md) — no LLM calls;
    reports the *distribution* of the verification drop rate rather than one number, and separates
    run errors from quality failures. **Decided:** a separate command, not a flag on `render` —
    `render` writes artifacts, `report` only reads and summarises, and different side effects
    should not share a name. **Also decided, by shipping:** terminal-only plus `--json`, so
    nothing is written into the mailbox.
16. **[BUILT]** [PDF review comments are never extracted](16-pdf-comment-annotations-not-extracted.md) —
    a genuine capability gap, not an implementation bug: comment text lives in annotation objects
    outside the content stream, so neither the MarkItDown text-layer pass nor the OCR fallback
    can ever see it. **Decided, by shipping:** a separate section under a provenance heading, not
    inline at position — the coordinate mapping inline would need is a larger problem than the
    text recovery it was blocking.
17. **[PARTLY DELIVERED]** [A UI to query and navigate content, facts, links and people](17-query-and-navigation-ui.md) —
    three of the owner's four example queries are structured joins, not semantic search. SQLite
    FTS5 first (stdlib, and lexically *better* for names, reference numbers and amounts than
    embeddings competing for memory with a 12B model); embeddings only if a real query defeats
    it. The hard part is **entity resolution** — `Event.actors` is model-authored free text while
    participants come from headers, so one person is several strings and a person query silently
    returns part of the truth. Also the project's first network-facing surface: loopback-only,
    fail-closed, modelled on the provider gate in `llm/factory.py`. Sequenced after
    [14](14-scale-sqlite-state-and-sharding.md), but informs it now.
    **Now much larger**, and the reason is one section: **questions about what is *not* there** —
    what was asked and never answered, which commitments went unfulfilled, who went quiet. No
    search engine can answer those, at any size; only a structured model can, and that is the
    return on the typed-record investment. The document now carries a taxonomy of question classes
    by what each costs, a short list of what genuinely earns a vector index (chiefly *the same
    thing asked again in different words*), and the conclusion that this is **two** stacks:
    tiered search, and **typed relations** — request→response, commitment→fulfilment — computed
    once offline and stored, in the same artifact model as `analysis.json`. Records four schema
    gaps, of which **three have since been closed**: threading headers (18 — now
    captured *and* consumed by the `threads` command, **closed**); untyped amounts — **closed**, schema 4 gave
    `Event` an `amount: float | None` and a `currency`, so a quantitative question no longer dies
    at the first `SUM`; OCR trust — **closed**, [feature 2](02-sidecar-provenance-tracking.md)'s
    manifest records `used_ocr` at extraction time and `report` reads it, with the marker scan kept
    as the fallback for sidecars written before it;     and the relation concept — **all three tiers
    shipped** (`query --unanswered`, structural candidates, `relate`). `query --says-attached`
    ([wave 51](../waves/51-the-citation-landed-on-a-directory-listing.md)) also shipped. What
    remains on the page is the UI, embeddings, and per-person absence.
18. [A conversation graph from threading headers](18-conversation-graph-from-threading-headers.md) —
    **Built** (`422ad17`), see the Built table above and the page's *What shipped* section. Buys real
    conversation reconstruction, request/response pairing, reply latency, "who went quiet", and
    thread grouping that survives a subject change — **deterministically, with no inference**.
    Reconstruction must degrade gracefully (headers are often absent or rewritten in real mail), a
    missing `Message-ID` is never fabricated because
    [5](05-content-addressed-message-identity.md) owns that decision, and an existing export
    backfills from the stored `email.eml` without touching IMAP.
19. **[BUILT]** [Absence queries: joining the conversation graph to the facts](19-absence-queries.md) —
    **Built** (`b197c17`), and written up after the fact rather than proposed: it is
    [17](17-query-and-navigation-ui.md)'s absence section restricted to what 18's edges make
    deterministic. `query --unanswered` reports obligations with nothing after them
    in the relation graph — a record-level fact, not a judgement about intent.
    The design is two refusals: a finding may not rest
    on a record whose quote was never confirmed (`--grade` defaults to `verified`; **1 finding
    versus 41** on the fixture mailbox at the lowest grade), and a gap in the archive is not
    silence (a thread the archive knows is incomplete yields findings marked uncertain and counted
    separately, never dropped and never asserted). Only kinds that create an expectation count, an
    unreadable date is never overdue, and an unrecognised `--grade` coerces to the *strictest*
    value so a typo cannot widen an alarm. `threads --absence` was the earlier, coarser surface
    and folded here in [wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md).

22. **[BUILT]** [Recording what happened away from the archive](22-off-channel-resolution.md) —
    questions raised in an email and settled in a phone call, noted against the records they
    answer. Not an annotation box: it admits a **second class of evidence**, with no verbatim
    quote behind it, and the design problem is keeping it from laundering itself into the
    verified set. It is also the missing half of [19](19-absence-queries.md). Shipped as
    [wave 35](../waves/35-a-phone-call-is-not-a-quote.md): CLI `annotate` writes sibling
    `annotations.json`; after `index`, `query --unanswered` excludes a matching
    `(source_file, quote)`.
23. **[BUILT]** [Test data covering every fact we claim to extract](23-fixtures-covering-every-fact.md) —
    measured: two of eight `EventKind` values and two of four `DatePrecision` values are never
    produced by any fixture, `other` among them. [Bug 39](../bugs/analysis.md) is entirely about
    `other`, so the signal the prompt work most needs is the one no local test can see. Forwarded
    messages have no fixture at all. Buildable now, and a prerequisite for measuring a prompt
    change anywhere but the owner's real archive. **Shipped** as seven fixture groups; see the
    Built table.
24. **[BUILT]** [Explain traces beside the message, and machine-readable](24-explain-artifacts-per-message.md)
    — `EXPLAIN.json` as the record with the Markdown rendered from it, per message folder, prompt
    text embedded rather than referenced. Turns twelve hand-kept `EXPLAIN_N.md` files into a
    dataset that can answer "is this rule being read" per prompt version. Shipped as
    [wave 34](../waves/34-the-trace-lived-at-the-root-away-from-the-records.md).

25. **[BUILT]** [Provider capabilities, and recording where each fact was computed](25-provider-capabilities-and-inference-provenance.md)
    — Ollama and oMLX do **not** work the same, and `llm.enable_thinking` means "much better",
    "actively harmful" and "no effect" depending on which one is configured. The declarations in
    `c9c0825` stop that being silent; this page is the rest. Its larger half is not an API
    question: `analysis.json` records `model` and `prompt_hash` but not **where the inference
    happened**, so if a hosted provider is ever enabled — even once, even by accident — nothing on
    disk can answer "which of my correspondence left this machine". That question is asked once,
    afterwards, and only a field written at the time can answer it. **Shipped** as provider
    declarations plus schema 6.

29. **[BUILT]** [Naming what this became](29-naming-what-this-became.md) — the pipeline stopped
    being about email and its vocabulary did not: a WhatsApp conversation is summarised into
    `email_summary.md`, and `--dir` tells someone importing a chat export that it is the "output
    mailbox directory". Answers the owner's rename proposals, and disagrees with one of them:
    **`fact-pipeline` names the thing this project is built to withhold** — it produces claims with
    quotes and grades, and schema 2, schema 3 and [19](19-absence-queries.md) are all machinery for
    not calling them facts. Also finds that `summary.md` is unusable as a replacement name (it is a
    legacy output name, kept in the exclusion list so the summarizer cannot read its own output back
    in), that `import` must not become `import-mail` since it imports any directory, and that three
    of the eight artifact names are already right — the drift is where the pipeline grew past mail,
    not everywhere. The *Python* half of the same problem — `extractors/` vs `convert`, packages
    at the top of `email_to_disk/`, split the gravity wells — landed as
    [wave 22](../waves/22-packages-at-the-top.md). Artifact and CLI names landed as
    [wave 49](../waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md).

30. **[BUILT]** [A record should be able to say *when* on the day it happened](30-time-of-day-on-records.md) —
    `DatePrecision` stops at `day`, so every fact extracted from a minute-stamped WhatsApp burst is
    rounded to its date and several bursts from one afternoon become simultaneous. The envelope has
    had the exact time all along; only the records do not. Cheap in code, and its real cost is a
    schema version plus a prompt change — so it should ride with the next prompt change and take a
    benchmark either side. Two refusals carry it: a time is recorded only when the text names one,
    and the migration never scrapes one out of an older record's prose.

31. **[BUILT]** [A citation should be a link you can follow](31-linked-citations-in-the-timeline.md) — the
    timeline prints the cited filename as code, so the audit trail this pipeline exists to build
    stops one step short of being walkable. Cheap, and it needs no schema change: `render` already
    enumerates every unit, so it can resolve folder names to archive-relative paths at render time.
    Records the obstacle it found — `EmailAnalysis.folder` holds only the directory name, despite a
    docstring promising a mailbox-relative one — and the rule for the ambiguous case: two units
    sharing a folder name get no link rather than a guessed one.
32. **[BUILT]** [Read OpenDocument without a new dependency](32-opendocument-extraction.md) — an `.odt` is
    invisible to analysis, and *quietly*: with no extractor registered it is not even a failure to
    report. An OpenDocument file is a ZIP holding `content.xml`, so `zipfile` plus
    `xml.etree.ElementTree` covers it with nothing new installed. Argues against waiting for
    MarkItDown to grow the format, because that makes a silent capability depend on an upstream
    release.
33. **[BUILT]** [Chat has a reply structure, and one of the two formats records it](33-chat-replies-and-repeated-messages.md)
    — Telegram exports carry `reply_to`, which is the same class of fact as `In-Reply-To` and joins
    the same graph; WhatsApp's `_chat.txt` flattens a quoted reply into an ordinary line and records
    nothing. So: capture Telegram's edges, and refuse to reconstruct WhatsApp's, because "this line
    repeats an earlier one, therefore it quotes it" is right in the motivating example and wrong
    every time someone agrees by repeating a phrase. Repeated messages are reported, never removed —
    the rule [26](26-dedupe-exported-duplicates.md) already set. Built as stated, and `threads.py`
    did not change: a chat segment gets a namespaced `chat:<conversation>:<stated id>` unit id and
    an `in_reply_to`, so it enters feature 18's reply graph as an ordinary node. Recorded the cost
    it could not avoid then — the body *was* the unit identity, so an archive imported before this
    gained duplicates unless `import-chat --refresh` was used. Since
    [wave 88](../waves/88-a-re-import-copied-the-history-it-meant-to-correct.md) a burst is found by
    where it begins, and a plain re-import makes no second copies.

34. **[BUILT]** [A PDF comment needs the text it was written about](34-pdf-comment-anchoring.md) —
    [16](16-pdf-comment-annotations-not-extracted.md) recovered the comment text and deferred
    placement, correctly. But a page number is not enough: a comment saying "das ist so nicht
    vereinbart" is meaningless without the sentence it points at. Naming the *marked* text is a much
    smaller problem than inline placement — text-markup annotations carry `QuadPoints`, `pdfplumber`
    already gives per-word boxes, and the anchor is their intersection. Records what it cannot do:
    a sticky note has a point and no span, and an annotation over a scanned page has no words to
    intersect with. **Shipped as stated** ([wave 27](../waves/27-a-comment-needs-the-text-it-was-written-about.md)):
    the quote sits in the existing comments section; inline reflow was not built.
35. **[BUILT]** [Remote models, when the user asks for one](35-remote-models-on-explicit-request.md) — the owner
    amends the local-only hard rule. Most of the machinery is already there and not by accident:
    `allow_remote_providers` exists and fails closed, and schema 6 already records where each
    analysis was computed, which [25](25-provider-capabilities-and-inference-provenance.md) built
    for exactly this moment. The design is five refusals — never a default, **never a fallback**,
    loud and naming the host, scoped in practice, and a test suite that stays hermetic
    unconditionally. Also records the cost nobody expects: `--redo-changed-model` compares a model
    *name*, and a hosted model's name outlives its weights.
    **Shipped as stated** ([wave 50](../waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md)):
    `--remote` is the only opener; config.json and env cannot.
38. **[PROPOSED]** [The same person, saying the opposite later](38-the-same-person-saying-the-opposite-later.md) —
    the first half of [17](17-query-and-navigation-ui.md)'s *contradiction and consistency*, which
    that page left unanswerable. A `reversal` relation between two records by the **same resolved
    speaker**, keyed deterministically (same occasion, shared topic, shared rare terms), ranked by
    a polarity difference, shown as two verified quotes with `said_at` and sources, and never
    called a lie. Optional local adjudication follows `relate`'s rules. Its prerequisites,
    record-level attribution ([feature 40](40-who-said-it-and-when.md)) and the time frame
    (audit L4), are built. The sibling view — two people's accounts of one occasion — reuses it
    and comes second.
39. **[BUILT]** [Read `.doc`, `.ics` and `.zip` attachments without a new dependency](39-reading-doc-ics-and-zip-attachments.md)
    — the owner's three from the count [wave 89](../waves/89-the-model-read-its-own-translation.md)
    made visible: 38 invitations, 7 letters and 2 archives on the owner's archive. Each with the
    standard library, and each page section is the shortcut not taken: LibreOffice can fetch
    linked content while opening a file, and MarkItDown's ZIP converter drops what it cannot read
    without a word. **Shipped as stated** ([wave 93](../waves/93-a-doc-is-whatever-the-sender-called-one.md)).
40. **[BUILT]** [Who said it, to whom, about whom, and when](40-who-said-it-and-when.md) —
    review Phase 1, for every source kind. Each source is cut into spans with one envelope:
    author, addressees, who passed it on, and when, each with its evidence. A record takes its
    span's envelope and gains a speaker, addressees, who passed it on, `said_at`, the unit its
    quote was copied from and `about`, derived from the files with no model call. A document's
    author and addressee are its own, read from its salutation, closing and date line and from the
    participants the model already names with verified quotes; the mail's sender is who passed it
    on. `about` is the exact names in the quote and a document's `mentioned` people. Then
    `query --said-by`, `--said-to`, `--about` and `--said-since/--said-until`. The owner accepted
    all seven recommendations (6 October): derived at `index` time, quoted-history records
    attributed and shown once, a document's author and addressee from the document, addressees
    nobody states (a chat's members, else unknown), about whom (exact names plus named
    participants), HTML-only mail (measure first), and times that state no zone (the declared
    zone). **Shipped** ([wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)):
    steps 1–7 as decided, in `INDEX_VERSION` 11 with two tables where the page proposed one, and
    eleven choices the decisions did not reach recorded on the page. `render` and the workshop
    show who said each record, to whom and when. The model-side half — RV4's context block, RV2,
    `actors` as "about", the document roles stated plainly — is not built; it is in the next
    prompt batch.
41. **[BUILT]** [A correction a re-run cannot erase](41-a-correction-a-re-run-cannot-erase.md) —
    the owner asked whether they can fix what they see wrong in the workshop. People, off-channel
    notes and the register already have durable homes; converted text, records and the gist do
    not. A hand-corrected sidecar is overwritten by `convert --force` and by Redo → convert, and
    an edit to `analysis.json` by any re-summarise. Two fixes, split by what the text is:
    - a *reading* (a sidecar) is edited in place, and `convert` keeps it, protected by a digest
      in `.sidecars.json`;
    - a *record* is corrected by a per-unit `corrections.json` overlay, keyed like annotations on
      `(file, quote)`, applied by everything that shows records and by nothing that writes
      `analysis.json`.

    A correction never makes a record verified, never deletes one, and is reported when a
    re-analysis leaves it with nothing to match. Received text is never edited. The owner
    accepted all seven recommendations (17 October). **Shipped**
    ([wave 97](../waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)): all six steps,
    with `INDEX_VERSION` 12 keeping hidden records behind views, and the places the build differs
    recorded on the page.
42. **[PROPOSED]** [A voice message is read on this machine, and every sentence the archive holds can be found](42-voice-messages-and-every-sentence-findable.md) —
    the owner asked for an audio converter whose text can be queried, and then for search over
    the other kinds of source text too. Three parts:
    - a local transcriber behind a plug-in boundary: whisper.cpp first (Metal), others chosen per
      run, a non-local engine refused;
    - a chat voice note attributed to the line that carried it, through a file-to-line map
      written at import and reconstructed only where nothing contradicts it;
    - *passages*: every body, attachment, transcript and page cut by feature 40's spans, indexed
      with who said it and when, quoted copies hidden. It adds prefix matching and `ß → ss`, and
      closes both parts of RQ12 except stemming, since the passages are the message bodies RQ12
      found missing.

    The owner decided the engine, the search scope and locality (20 October). Seven choices are
    raised as DECISIONS #35. MarkItDown's audio path would call a Google web service if its audio
    extra were installed, and it routes by content as well as by name, so the engine is built
    without it.

## Suggested sequencing

A recommendation, with the reasoning, not a decided plan.

**Current queue:** Phase 3 of the 22 August audit, started as
[wave 28](../waves/28-the-budget-did-not-count-the-background.md) (B1). A5/A6
landed as
[wave 29](../waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md).
A1/A2/A8 landed as
[wave 30](../waves/30-the-caveat-could-not-see-the-cut-or-the-reason.md).
Bug 52 / DECISIONS #4 landed as
[wave 31](../waves/31-the-history-named-a-machine-not-an-archive.md).
DECISIONS #8 landed as
[wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md).
The wave 30 leftover (graded caveats on action items and participant markers)
landed as
[wave 33](../waves/33-the-caveat-stopped-at-the-event.md).
[Feature 24](24-explain-artifacts-per-message.md)
landed as
[wave 34](../waves/34-the-trace-lived-at-the-root-away-from-the-records.md).
[Feature 22](22-off-channel-resolution.md) (off-channel resolution notes)
landed as
[wave 35](../waves/35-a-phone-call-is-not-a-quote.md).
§7.4's local-only gate re-attack landed as
[wave 36](../waves/36-the-gate-checked-the-name-not-the-hop.md).
The Ollama/oMLX parity inventory landed as
[wave 37](../waves/37-the-backends-differed-in-more-places-than-the-table.md).
`chunking.py` overlap landed as
[wave 38](../waves/38-the-next-chunk-started-with-more-than-it-could-hold.md);
`translator.py`'s re-attack (bugs 61–62) landed as
[wave 39](../waves/39-the-prefix-made-a-translation-look-like-a-source.md).
The last §7.4 cluster (OCR reader gap, NFC/NFD lookup, concurrency characterisation —
bugs 63–64) landed as
[wave 40](../waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md).
Audit Phase 4 started as
[wave 41](../waves/41-the-password-was-filed-under-no-one.md) (C9/C10 partial);
Phase 4 continued as
[wave 42](../waves/42-the-unload-returned-before-the-stop.md) (C4–C6, C8);
C7 and L7 landed as
[wave 43](../waves/43-a-file-of-typos-looked-like-no-file.md);
I3 landed as
[wave 44](../waves/44-the-until-excluded-the-month-it-named.md);
A4 landed as
[wave 45](../waves/45-the-skip-died-on-a-typed-overlap.md);
ACQ-4 landed as
[wave 46](../waves/46-a-quoted-uidvalidity-superseded-the-mailbox.md);
the Phase 4 remainder (ACQ-5–8, L8, leftover `resolve()` callers) landed as
[wave 47](../waves/47-the-two-spellings-were-two-messages.md);
feature 14b landed as
[wave 48](../waves/48-every-message-rewrote-the-map.md);
feature 29 (the coordinated rename pass) landed as
[wave 49](../waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md).
[Feature 35](35-remote-models-on-explicit-request.md) landed as
[wave 50](../waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md).
Citation-to-summary, `query --says-attached`, and `query --unresolved-people` landed as
[wave 51](../waves/51-the-citation-landed-on-a-directory-listing.md) (INDEX_VERSION 8;
DECISIONS #19 settled).
`corpus nest-mail` landed as
[wave 52](../waves/52-the-chat-sat-in-the-same-dated-folder.md).
Equal `<account>/<folder>/` trees (wave 53) landed as
[wave 53](../waves/53-the-primary-skipped-the-folder-the-others-used.md).
Named IMAP folders only (INBOX is not assumed) landed as
[wave 54](../waves/54-inbox-arrived-without-being-named.md).
One settings field, `folders`, landed as
[wave 55](../waves/55-folder-and-folders-were-the-same-list.md).
IMAP mailbox names with umlauts (modified UTF-7 on the wire) landed as
[wave 56](../waves/56-select-encoded-the-folder-as-ascii.md).
SELECT uses the server's Unicode spelling of the mailbox landed as
[wave 57](../waves/57-the-server-spelled-o-as-two-characters.md).
[Feature 34](34-pdf-comment-anchoring.md) landed as
[wave 27](../waves/27-a-comment-needs-the-text-it-was-written-about.md). Phase 2
product landed as
[wave 24](../waves/24-the-export-already-knew-who-spoke.md) and
[wave 26](../waves/26-a-task-is-not-an-obligation.md). Phase 1 seams
landed as [wave 23](../waves/23-the-suite-could-not-see-a-seam.md). The
package-layout pass landed as [wave 22](../waves/22-packages-at-the-top.md). The
numbered list below is the order these ideas were recommended *while they were
still unbuilt*. Most of it has shipped; do not read it as what to do next.

**Changed this pass:** the item that was recommended first has been built.
[18](18-conversation-graph-from-threading-headers.md) went to the front last pass because it was
small, deterministic, the substrate every relation query in
[17](17-query-and-navigation-ui.md) runs on, and half done already — and it landed (`422ad17`)
along with [19](19-absence-queries.md) (`b197c17`), which took the first absence query off 17 and
made it a command. The reasoning held: the cheap deterministic tier was worth shipping well ahead
of the database and the UI it was drawn for. Nothing below had to move for either.

1. ~~**Threading headers** ([18](18-conversation-graph-from-threading-headers.md)).~~ **Built**, and
   with it [19](19-absence-queries.md). Reply latency, "who went quiet", and unanswered obligations
   are answerable now, with no UI. The typed relation tiers that sat on top of this pair also
   shipped (feature 17: reply-edge pairing, structural candidates, `relate`).
2. ~~**Prompts, templates, and the language rule** ([7](07-externalise-prompts-and-templates.md),
   [8](08-output-language-evidence-vs-presentation.md)).~~ **Mostly built.** Prompts are files;
   the language rule is one substituted file. Output templates are still Python.
3. ~~**The `Source` abstraction** ([9](09-source-abstraction.md)).~~ **Built as the unit
   record**, not as a formal interface. Three acquisition commands write the same tree.
4. ~~**Multiple accounts** ([10](10-multiple-accounts-and-folders.md)).~~ **Built.**
5. ~~**Scale** ([14](14-scale-sqlite-state-and-sharding.md)).~~ **Fully built.** 14a (derived
   read index, timeline shards) landed first; 14b (`.acquisition.sqlite3`, day-sharded
   folders, `reorganize`) landed as [wave 48](../waves/48-every-message-rewrote-the-map.md).
6. ~~**Chats** ([13](13-chat-exports-as-a-source.md)).~~ **Built** (WhatsApp and Telegram;
   Signal was never claimed). Burst segmentation, frozen threshold, `--refresh`, fingerprint
   backfill, `--reparse` for a parser fix, and `--zone` for a phone abroad
   ([wave 88](../waves/88-a-re-import-copied-the-history-it-meant-to-correct.md)).

[11](11-directory-as-input-source.md) and [12](12-text-and-markdown-as-input.md) fell out of 9
and shipped. [17](17-query-and-navigation-ui.md) was sequenced last — it needed 14's database
and an entity model — and then shipped as a command rather than a UI: store, person model,
query surface, and all three relation tiers. What it still does not have is a UI.
Of the two cheap prerequisites it named, [18](18-conversation-graph-from-threading-headers.md)
is **done** (and consumed, by [19](19-absence-queries.md)), and **propagating the extractor's
OCR provenance into the analysis is answered**: `report` first read it per record from the
sidecar's own `<!-- Page N (OCR) -->` markers ([feature 15](15-report-command.md)), which
settled that the signal was worth carrying without settling where it should live;
[feature 2](02-sidecar-provenance-tracking.md)'s manifest then gave it a place, recorded by
the extractor that knew.

## Smaller items considered, not written up in full

- **~~`--print-config`, regenerating a complete `config.json` from the dataclass defaults.~~
  Built** (commit `c25c0da`), as `email-pipeline config` rather than a flag, with `make config`
  now calling it. The idea was that a hand-maintained template pins today's defaults and cannot
  inherit improvements to them; the drift had already happened, since two settings added after the
  rule was set (`llm.num_predict`, `analysis.near_miss_threshold`) were missing from the template
  and it named five of the twenty-nine settings that exist. `settings.default_config_document()`
  now renders it from `_default_layer()`, so a setting added to the resolver appears in the file
  automatically, and a test asserts the two agree — the *class* of drift is closed, not the
  instance. Both constraints held: it emits the nested shape rather than the legacy flat keys, and
  it emits no `PASSWORD` field at all, on the grounds that a slot for a secret is what invites one
  to be typed in plaintext. It also refuses to overwrite an existing file without `--force`,
  printing the defaults instead.
- **Give the chunker a hard budget contract, verified by an assertion**, converting
  [bug 21](../bugs/llm.md)'s overflow from silent to loud even where the underlying split logic
  isn't perfect. Worth doing regardless of which larger idea above gets picked up — it's a
  small, mostly mechanical addition on top of code (`_split_oversized_block`) that already
  exists.
- **Skip-reason channel for filesystem entries that never make it into extraction stats** (broken
  symlinks, permission-denied files) — closes the same "invisible to every counter" gap as idea 4,
  scoped to discovery rather than extraction.
- **Scope CLI flags to the subcommands they actually affect** (e.g. `--to-lang` currently parses
  silently on `export`). A discoverability fix, not a correctness one — lower priority than
  anything above.

**Explicitly not proposed by any of the three audits:** an HTML parsing library
(`lxml`/`BeautifulSoup`) to replace `html_text.py`'s stdlib `HTMLParser` use.
[Bug 18](../bugs/export.md) is a missing implicit-close rule — on the order of ten lines — not a
reason to take a C-extension dependency into a project whose whole premise is local, auditable
processing.
