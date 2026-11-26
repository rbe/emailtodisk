# Waves

The running development log: what each refactor wave changed, why, and what it deliberately
left alone. Read the relevant file before proposing structural work in that area — a lot of
"why is it built this way" is answered here, not in the code.

Originally one document; split here into one file per episode, in chronological order, because
several episodes (a design proposal, an incident, a plain status update) aren't "a wave" in the
project's own numbering but are still load-bearing context for the waves around them. File
numbering is chronological order of the episodes, not the project's own Wave-N labels — those
labels appear in the titles instead, so `grep -rl "Wave 2c"` still finds the right file.

## Timeline

1. [`00-initial-assessment-and-sequencing.md`](00-initial-assessment-and-sequencing.md) —
   first codebase read, four issues found, the generalise-and-add-structured-extraction goals,
   three-wave sequencing plan.
2. [`01-wave1-settings-secrets-cli.md`](01-wave1-settings-secrets-cli.md) — Wave 1: a frozen
   `PipelineSettings`, Keychain-backed `secrets.py`, one `cli.COMMANDS` registry; plus the
   fact-extraction schema proposal raised while Wave 1 ran.
3. [`02-organized-mailbox-incident.md`](02-organized-mailbox-incident.md) — `Organized_Mailbox/`
   turns up empty, the investigation, and the local-only-processing constraint that came out of
   it. Three design answers locked in here feed directly into Wave 2c.
4. [`03-wave0-fixtures-and-wave2a-llm-layer.md`](03-wave0-fixtures-and-wave2a-llm-layer.md) —
   Wave 0 (synthetic fixtures) and Wave 2a (LLM provider layer: factory, local-only gate,
   retry, chunking) dispatched in parallel; Wave 2a verified.
5. [`04-session2-kickoff-and-remaining-plan.md`](04-session2-kickoff-and-remaining-plan.md) —
   a new session re-verifies the starting state and lays out Waves 0b, 3, 2b, 2c, sequenced by
   file ownership.
6. [`05-wave3-export-correctness.md`](05-wave3-export-correctness.md) — Wave 3: UID-based
   incremental IMAP export, HTML-only bodies, and a batch of export-layer correctness fixes.
7. [`06-wave0b-synthetic-fixtures-landed.md`](06-wave0b-synthetic-fixtures-landed.md) — Wave 0b:
   the synthetic mailbox generator finished, `make testdata` wired in.
8. [`07-wave2b-extractor-registry.md`](07-wave2b-extractor-registry.md) — Wave 2b: the
   `extractors/` registry, the sidecar-collision fix, and the `<meta>`/`<link>` bug in
   `html_text.py` caught by cross-checking two agents' reports.
9. [`08-wave2c-typed-fact-extraction.md`](08-wave2c-typed-fact-extraction.md) — Wave 2c: the
   `analysis/` package, quote verification, deterministic dedupe, the new `render` command.
10. [`09-independent-verification-and-status.md`](09-independent-verification-and-status.md) —
    a full export→convert→analyse→render integration check with a stub provider; development
    declared complete, `translator.py` flagged as the one gap left.
11. [`10-model-default-and-token-shorthand.md`](10-model-default-and-token-shorthand.md) —
    default model moves to `gemma4:12b`, `16k`/`256k`/`1m` token-count shorthand added.
12. [`11-schema-v2-verification-recorded.md`](11-schema-v2-verification-recorded.md) — schema
    version 2: verification results are stored, not discarded; dropping unverified records
    becomes a rendering choice.
13. [`12-graded-verification-and-the-schema-4-batch.md`](12-graded-verification-and-the-schema-4-batch.md) —
    schema 3 grades a failing record by measured overlap and adds `reverify`; a real run stalls
    for hours and turns out to be broken twice over by this project's own changes; schema 4 adds
    PDF comments, typed payment amounts, and `--redo-before`.
14. [`13-closing-the-tracker-and-the-absence-join.md`](13-closing-the-tracker-and-the-absence-join.md) —
    fourteen commits take the tracker down to one open entry (atomic writes, derived date
    precision, a generated `config.json`, 8-bit filenames), build the conversation graph and join
    it to the facts (`threads --absence`), and make re-extraction selective and concurrent —
    with the measurement showing concurrency helps OCR by 1.8x and *hurts* text-layer work. It ends
    by finding, in a production Ollama log, an unbounded output schema and a retry ladder that
    tripled the cost of every runaway. Five of its findings are about the project's own
    verification habits rather than its code.
15. [`14-the-instrument-was-wrong.md`](14-the-instrument-was-wrong.md) — a second local backend
    (oMLX), prompts out of Python, and three new instruments (`dedupe`, `budget`, `control`) —
    which spend most of their time finding that the thing being measured was fine and the
    measuring was broken. Six findings in a row where the model was blamed and the instrument was
    at fault: deliberation in a field never read, a schema accepted and not applied, a complete
    answer discarded by our own guard, a setting never wired into one provider, a fixture
    "regression" that was `temperature: 0.1`, and a dropped record blamed on the grammar when only
    one of two variables had been changed. Ends with providers declaring what they can actually do,
    and — in its afterword — with a seventh of the same kind that no run could have surfaced: a
    staleness check blind to the JSON schema, answering "nothing to redo" to the wrong question.

16. [`15-writing-down-what-we-already-knew.md`](15-writing-down-what-we-already-knew.md) —
    fifteen commits that nearly all do one thing: record, at the moment it is known, a fact a later
    reader was previously left to reconstruct from names, mtimes and file contents. `prompt_id`
    learns about the JSON schema (the wave-14 afterword's finding, fixed); schema 6 records *where*
    each analysis was computed; messages gain an identity, exports gain a verdict on what text
    survived, and sidecars gain a record of why they exist. Three instruments are corrected — one
    of them only after the owner mentioned the machine was in energy-save mode — and a prompt
    benchmark is built so the next vocabulary fix costs less than the five squinting rounds this
    one did. It also finds a rule that had gone missing: the structured prompt had quietly lost its
    source-language mandate in an earlier rewrite.

17. [`16-anything-can-be-a-unit.md`](16-anything-can-be-a-unit.md) — eleven commits that stop this
    being a mail pipeline: a directory, a Markdown note and a WhatsApp conversation become units
    like any other, and `export_metadata.json` — the one genuinely mail-shaped thing, which
    feature 9's page never names — becomes `unit_metadata.json` with a kind. Underneath runs the
    first sustained contact with the owner's real archive, which finds that deliberation had been
    silently disabling the grammar for a whole run, that `budget` was vouching for it, and that an
    error message was printing correspondence to the terminal. Its own theme is less comfortable:
    **the fixes were the largest source of new defects** — four of eleven commits broke something,
    one of them dropping every converted attachment from analysis while the suite stayed green.

18. [`17-a-read-layer-and-the-numbers-it-made-askable.md`](17-a-read-layer-and-the-numbers-it-made-askable.md)
    — nine commits giving the archive a derived SQLite view, a person model, a `query` command,
    typed relations and a sharded timeline. Feature 14 turns out to be two features that share a
    database and nothing else, and building the *read* half first is what makes "the database is
    derived" true by construction — a wrong schema costs 1.2 seconds. The theme is what the store
    made countable: 7 of 11 sidecars mislabelled as text-layer ([bug 53](../bugs/extraction.md), an
    unknown written down as a negative that then *suppressed* the evidence contradicting it), 45%
    of name mentions reaching a person, one display name carried by 26 addresses, and 911
    obligations of which 166 rest on a header fact and 574 on a guess. It also records a green
    suite through a change that should have broken it, for the second wave running.

19. [`18-the-batch-and-the-judge.md`](18-the-batch-and-the-judge.md) — fourteen commits that spend
    the local model deliberately: four queued prompt and schema changes landed together, a third
    relation tier built on them, and a long argument with an instrument. Its theme is what happens
    when you act on counts — **three conclusions were drawn, published and withdrawn**, each because
    the instrument was pointed at something other than what it appeared to measure. Bug 54 finds
    that constrained decoding bounded structure and never bounded a string; bug 55 finds the prompt
    fingerprint missing the template between the system prompt and the schema, one file over from
    bug 46; feature 30's *wording* makes every fixture pass for the first time; and a fixture with a
    known verdict finally separates "the machinery cannot see answers" from "there are few here",
    catching a bug in a fix made an hour earlier on the way.

20. [`19-the-edge-the-export-already-knew.md`](19-the-edge-the-export-already-knew.md) — one feature,
    and the first response to wave 18's finding that the *candidates* rather than the judge were the
    problem. The response is not a better heuristic: it is reading a fact that was already on disk.
    Telegram states which message a reply answers; the importer had been dropping it, so two thirds
    of the corpus had no reply edge and every obligation raised in a conversation could only be
    closed by a guess. The theme is what a stated fact lets you refuse — WhatsApp's flattened quotes
    are left unreconstructed, no boundary moves, and no id is invented. `threads.py` did not change
    at all. Also records a cost it could not avoid, and an older one it found on the way: the body
    *is* the unit identity, and `segments_total` lives in the body, so every append to a conversation
    has always re-imported the whole thing.

21. [`20-the-repair-paths-were-the-destructive-ones.md`](20-the-repair-paths-were-the-destructive-ones.md)
    — Phase 0 of the 22 August 2026 audit: the documented repair paths (`convert
    --force`, `import-chat --refresh`, `control --stop` then re-run, adding a
    second account) no longer destroy data, and identity / HTML skip-region
    recovery stop overwriting a message with another. The suite stays hermetic;
    `make test` is the entry. What it leaves: `--refresh` of a pre-fingerprint
    chat archive refused when the unit had no fingerprint; the metadata-only
    backfill that lets such an archive prove itself is wave 21. After wave 21,
    the next engineering wave was the package-layout pass
    ([wave 22](22-packages-at-the-top.md)).

22. [`21-the-archive-could-not-prove-it-was-itself.md`](21-the-archive-could-not-prove-it-was-itself.md)
    — Wave 21: the fingerprint backfill. An archive imported before fingerprints
    existed had nothing `--refresh` could check. `import-chat
    --backfill-fingerprints` reconstructs the digest from the body already on
    disk and writes only `conversation_fingerprint`; `--refresh` will also
    reconstruct when the field is empty, and still refuses a different
    conversation under the same folder name. No analysis, body or timeline is
    touched.

23. [`22-packages-at-the-top.md`](22-packages-at-the-top.md)
    — Wave 22: the package-layout pass. `extractors/` is `convert/`; packages
    sit at the top of `email_to_disk/`; the gravity wells (`mail_exporter`,
    `storage`, `schema`, `driver`) split along seams they already had;
    four homonyms renamed locally; compatibility shims retired. No schema bump,
    no mailbox migration. Audit Phase 1 seams are [wave 23](23-the-suite-could-not-see-a-seam.md).

24. [`23-the-suite-could-not-see-a-seam.md`](23-the-suite-could-not-see-a-seam.md)
    — Wave 23: audit Phase 1. One end-to-end test per source kind (export /
    import / import-chat) with a stub analyzer; synthetic chat and directory
    generators so the fact corpus and `bench_prompt.py` are not mail-only;
    people tests that go through the real chat importer; `all --only` actually
    reaches convert; a test that the bugs-README tally matches the area files.
    Phase 2 landed as [wave 24](24-the-export-already-knew-who-spoke.md). The
    22 August audit snapshot is not rewritten.

25. [`24-the-export-already-knew-who-spoke.md`](24-the-export-already-knew-who-spoke.md)
    — Wave 24: audit Phase 2. Chat speakers enter the person model from the
    acquisition record; a verified chat quote is attributed to the speaker on
    that line; `relations.json` stores kind and quote beside the ordinal and
    refuses a mismatch. L5 and I4/I5/I6 landed as
    [wave 26](26-a-task-is-not-an-obligation.md). The 22 August audit snapshot
    is not rewritten.

26. [`25-the-owner-was-the-instrument.md`](25-the-owner-was-the-instrument.md)
    — Wave 25: `diag`, from an audit of this machine's Claude Code transcripts
    rather than of the code. Seven messages had carried 330,432 characters of
    pasted server log because nothing here reported on a run in progress;
    `diag` reduces that log to distributions and calls no model. Two
    `PreToolUse` hooks and three agent definitions carry rules that had been
    advisory. Backend logging, `budget`'s probe, and a skills directory are
    deliberately left alone.

27. [`26-a-task-is-not-an-obligation.md`](26-a-task-is-not-an-obligation.md)
    — Wave 26: rest of audit Phase 2. `ActionItem` stays a per-unit summary
    projection; a dual-written request is one graph obligation. `people.json`
    overrides a demotion, domain demotion counts addresses, and `index`
    reports unique names a hand edit cost. The 22 August audit snapshot is
    not rewritten.

28. [`27-a-comment-needs-the-text-it-was-written-about.md`](27-a-comment-needs-the-text-it-was-written-about.md)
    — Wave 27: a PDF review comment quotes the sentence it marks. Text-markup
    annotations intersect `QuadPoints` with word boxes in PDF user space; a
    sticky note and a scan still have a page and no guessed span. Inline
    placement is still declined. The 22 August audit snapshot is not rewritten.

29. [`28-the-budget-did-not-count-the-background.md`](28-the-budget-did-not-count-the-background.md)
    — Wave 28: start of audit Phase 3. The chunk budget subtracts the
    carried-context block a chat unit attaches after the split, and `budget`
    checks a window that includes one. A5/A6 landed as
    [wave 29](29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md).
    The 22 August audit snapshot is not rewritten.

30. [`29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md`](29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md)
    — Wave 29: audit Phase 3, A5/A6. `prompt_id` now digests five ingredients:
    the JSON schema, the extraction template before substitution, the context
    instruction (A5 — inverting "Extract NOTHING" previously left the hash
    identical), the four chunking inputs and decoding switches (A6 — raising
    `num_ctx` previously re-chunked every document while nothing was marked
    stale), and the rendered system prompt. Fingerprint-only; prompt wording
    unchanged. Marks every stored analysis stale. A1/A2/A8 landed as
    [wave 30](30-the-caveat-could-not-see-the-cut-or-the-reason.md).

31. [`30-the-caveat-could-not-see-the-cut-or-the-reason.md`](30-the-caveat-could-not-see-the-cut-or-the-reason.md)
    — Wave 30: audit Phase 3, A1/A2/A8. `near_miss_threshold` is now wired
    through `_write_rendered`, `format_event`, and the full timeline path so
    rendering at a different threshold is no longer byte-identical. `_grade_caveat`
    reads `verification_reason`: a verbatim quote rejected for low confidence
    shows `"— ⚠️ low confidence"` rather than "paraphrased". `grade_for` is
    unchanged; no prompt or schema moved; no stored analysis is stale. Bug 52
    landed as [wave 31](31-the-history-named-a-machine-not-an-archive.md);
    product next is DECISIONS #8.

32. [`31-the-history-named-a-machine-not-an-archive.md`](31-the-history-named-a-machine-not-an-archive.md)
    — Wave 31: `conversion_history.json` retired (DECISIONS #4 / bug 52).
    `SidecarRecord` gains `status`, `error_message`, and `page_count`; failed
    attempts are now recorded under the intended sidecar name; `written_sidecars()`
    is the classifier. `ArchiveStorage.load_history` reconstructs from
    attachments + manifests, paths archive-relative. Both old names remain in
    `PIPELINE_OUTPUT_NAMES` so a leftover is not an attachment. `stats` now
    walks the archive rather than reading one file. Absence folded onto
    `query --unanswered` as
    [wave 32](32-the-older-absence-was-the-weaker-of-two-commands.md).

33. [`32-the-older-absence-was-the-weaker-of-two-commands.md`](32-the-older-absence-was-the-weaker-of-two-commands.md)
    — Wave 32: DECISIONS #8. `query --unanswered` is the absence surface and
    carries `--grade` (default `verified`) and `--as-of`. A thread gap is stored
    on the index (`threads.uncertain_because`, schema 6) so a finding can be
    marked uncertain without rebuilding the graph. `threads` is a header scan
    again. The wave 30 leftover (graded caveats on action items and participant
    markers) landed as [wave 33](33-the-caveat-stopped-at-the-event.md).

34. [`33-the-caveat-stopped-at-the-event.md`](33-the-caveat-stopped-at-the-event.md)
    — Wave 33: the wave 30 leftover. `format_action_item` now calls
    `_grade_caveat` instead of testing `item.verified` directly; the same cut
    `shown()` uses now captions action items. `_document_participant_marker`
    applies the same pattern: document participants keep `_(named in the text)_`
    and gain a separate `_grade_caveat` suffix, so a near-miss is labelled
    "paraphrased" or "low confidence" rather than "unverified". No schema,
    prompt, or `prompt_id` change; no stored analysis is stale. Feature 24
    (`EXPLAIN.json` / `EXPLAIN.md` beside the unit) landed as
    [wave 34](34-the-trace-lived-at-the-root-away-from-the-records.md).

35. [`34-the-trace-lived-at-the-root-away-from-the-records.md`](34-the-trace-lived-at-the-root-away-from-the-records.md)
    — Wave 34: feature 24. `summarize --explain N` now writes `EXPLAIN.json`
    and `EXPLAIN.md` beside each traced unit as well as `EXPLAIN.md` at the
    archive root. The per-unit JSON is the structured record (prompt embedded,
    per-chunk traces, timings); the Markdown is rendered from it. A stale
    banner appears when `analysis.json` carries a different `prompt_hash`.
    History keyed on prompt id, `report` reading traces, and `render`
    rebuilding `EXPLAIN.md` are deliberately deferred. Next product slice was
    [feature 22](../features/22-off-channel-resolution.md) — off-channel
    resolution notes — which then landed as
    [wave 35](35-a-phone-call-is-not-a-quote.md).

36. [`35-a-phone-call-is-not-a-quote.md`](35-a-phone-call-is-not-a-quote.md)
    — Wave 35: feature 22. `annotate` writes `annotations.json` beside the
    unit, keyed on `(source_file, quote)`, so a phone-call note is a second
    class of evidence and never a verified quote. `query --unanswered`
    excludes a matching span after `index` (`INDEX_VERSION` 7). The
    timeline, action items as obligations, and event creation are left
    alone.
37. [`36-the-gate-checked-the-name-not-the-hop.md`](36-the-gate-checked-the-name-not-the-hop.md)
    — Wave 36: §7.4's local-only gate re-attack. The hostname check was
    already fail-closed; urllib still forwarded a loopback POST through
    `HTTP_PROXY` and would follow a 302 off the machine. `transport.urlopen`
    ignores env proxies and refuses an off-machine redirect. The rest of
    §7.4 stays unknown.
38. [`37-the-backends-differed-in-more-places-than-the-table.md`](37-the-backends-differed-in-more-places-than-the-table.md)
    — Wave 37: §7.4's Ollama/oMLX parity inventory. Protocol differences
    stay on feature 25. Three accidental ones closed: oMLX now reports a
    non-zero `top_k` it cannot send, the shared fence-stripper names the
    backend that called it, and Ollama remembers a rejected schema for the
    session the way oMLX already did.
39. [`38-the-next-chunk-started-with-more-than-it-could-hold.md`](38-the-next-chunk-started-with-more-than-it-could-hold.md)
    — Wave 38: §7.4's `chunking.py` overlap. A flush seeded the previous tail
    into the next chunk without measuring the two together. Packing now drops
    the overlap when it will not fit; `_enforce_budget` stays the backstop.
    The suspected item moves to Cleared.
40. [`39-the-prefix-made-a-translation-look-like-a-source.md`](39-the-prefix-made-a-translation-look-like-a-source.md)
    — Wave 39: §7.4's `translator.py` re-attack. Two false-negatives found by
    probe: `_looks_like_translation` inverted `_is_analysis_output` so a
    pre-provenance `summary_German.md` was a source (bug 61, High); a UTF-8
    BOM before the front-matter dashes hid the provenance block (bug 62, Medium).
    Priority order in `_looks_like_translation` rewritten; `refusal_reason`
    reordered; `parse_front_matter` strips the BOM. 19 tests added (56 total).
    The superseded-legacy-sidecar edge case is now a source, as feature 1
    intended. Remaining §7.4: OCR/sidecars/NFC-NFD only.

41. [`40-a-recorded-no-hid-the-page-that-said-otherwise.md`](40-a-recorded-no-hid-the-page-that-said-otherwise.md)
    — Wave 40: last of §7.4. Bug 63 (High): `_ocr_derived_sources` in `report.py`
    trusted a manifest `used_ocr: false` as grounds to skip the marker scan; the
    fix is a union — markers count regardless of what the record says, so a lying
    False in an old archive no longer suppresses the OCR evidence in the sidecar's
    own text. Bug 64 (Medium): on APFS, NFC and NFD spellings of one filename
    resolve to the same inode but compared unequal as manifest keys; `normalise_filename`
    → NFC at every key boundary closes the hole without renaming anything on disk
    or casefolding. The two-process `merged_manifest` race is characterised and
    pinned, not locked. After this wave §7.4 has no remaining unknown items.

42. [`41-the-password-was-filed-under-no-one.md`](41-the-password-was-filed-under-no-one.md)
    — Wave 41: start of audit Phase 4. `migrate_plaintext_password` read only the
    legacy flat keys (`PASSWORD` / `USERNAME`), so a user whose `config.json` used
    the nested shape `email-pipeline config` generates had the plaintext filed under
    Keychain account `""` and then erased — unretrievable. Bug 65 (High, C9): the
    migration now collects plaintext from top-level `PASSWORD`, `imap.password`, and
    `imap.accounts[].password`; Keychain account is the username the later lookup
    uses; a password with no username is left in place, not filed under `""`. Bug 66
    (Low, C10 partial): `EnvSecretProvider.get` now checks `account` when `IMAP_USER`
    is set; `IMAP_PASS` without `IMAP_USER` still answers any account (single-account
    scripts). The rest of Phase 4 (C4–C8, ACQ-4–ACQ-8, I3, A4, A9, L7) not started.

43. [`42-the-unload-returned-before-the-stop.md`](42-the-unload-returned-before-the-stop.md)
    — Wave 42: Phase 4 CLI and settings (C4–C6, C8). `--unload` returned before
    `--clear` could run, and `--stop`/`--resume` returned before `--unload` could,
    so combined flags silently dropped one of the two verbs (bug 67, Medium). `main()`
    did not catch `ValueError` from `PipelineSettings.resolve`, so a bad parsed value
    printed a traceback (bug 68, Medium). `llm.timeout`, `llm.max_retries`, and
    `imap.port` were not coerced to integers, so string values reached the LLM
    clients (bug 69, Medium). `_apply` dropped JSON `"seed": null` because it treated
    it identically to an unset flag, leaving the default of `0` (bug 70, Low).
    Phase 4 is not finished.

44. [`43-a-file-of-typos-looked-like-no-file.md`](43-a-file-of-typos-looked-like-no-file.md)
    — Wave 43: Phase 4 settings and layout (C7, L7). A misspelt key in `config.json`
    or `EMAIL_TO_DISK_*` was dropped with no message, so a file or environment of
    typos resolved identically to a missing setting (bug 71, Medium). Unknown
    keys now warn and are still ignored; known keys in the same file or
    environment still apply. Audit L7 asked to move `to_analyze/` outside the
    repository; the owner removed it (bug 72, High). The gitignore line for the
    historical name stays.     Phase 4 is not finished.

45. [`44-the-until-excluded-the-month-it-named.md`](44-the-until-excluded-the-month-it-named.md)
    — Wave 44: Phase 4 query (I3). `--until 2024-12` used `date <= "2024-12"`, so
    a day in December sorted after the prefix and dropped out (bug 73, Medium).
    `--until` now cuts at the start of the next period. `--since` was already
    inclusive. Phase 4 is not finished.

46. [`45-the-skip-died-on-a-typed-overlap.md`](45-the-skip-died-on-a-typed-overlap.md)
    — Wave 45: Phase 4 store (A4). `load_quietly` caught `AnalysisStoreError`, so
    a `TypeError` from an ill-typed participant overlap killed the batch
    (bug 74, Medium). `load()` now raises `AnalysisReadError` for typed-field
    failures too. Event overlap already coerced. Phase 4 is not finished.

47. [`46-a-quoted-uidvalidity-superseded-the-mailbox.md`](46-a-quoted-uidvalidity-superseded-the-mailbox.md)
    — Wave 46: Phase 4 export state (ACQ-4). A string `uidvalidity` compared
    unequal to the server's int, so the export superseded the mailbox
    (bug 75, Medium). Integer fields are now coerced; a typed failure no
    longer raises out of the JSON guard. Phase 4 is not finished.

48. [`47-the-two-spellings-were-two-messages.md`](47-the-two-spellings-were-two-messages.md)
    — Wave 47: Phase 4 remainder (ACQ-5–8, L8, leftover `resolve()` callers).
    A quoted Message-ID and a bare one were two keys, so `dedupe` missed the
    pair (bug 76, Medium). Concurrent writes no longer share one `.tmp`
    (bug 77); a colliding id names the winner (bug 78); a self-cite is a
    root not a dangling gap (bug 79); the Keychain password is on stdin
    (bug 80); `resolve_or_exit` is the one catch (bug 81). A9 remains a
    deliberate leave.

49. [`48-every-message-rewrote-the-map.md`](48-every-message-rewrote-the-map.md)
    — Wave 48: feature 14b. Export state moves from a quadratically-rewritten
    `export_state.json` to `.acquisition.sqlite3` — one `INSERT` per message in
    a single transaction that commits identity and UID together, so a crash
    between them cannot produce half a record. Load order: sqlite wins over any
    leftover JSON; `clear_export_state` unlinks both. New units go under
    `YYYY-MM-DD/`; `list_unit_dirs` still walks, so month and day folders
    coexist without migration. `email-pipeline reorganize` moves month folders to
    day folders, rewrites `relations.json` keys, rebuilds each stream's
    acquisition store from `unit_metadata.json`, and re-renders the timeline with
    no model calls. `--dry-run` writes nothing; `--keep-layout` rebuilds sqlite
    only. `find_convertible_attachments` now walks units rather than the archive
    root. DECISIONS #5 settled: `export_state.json` folds into
    `.acquisition.sqlite3`. DECISIONS #3 unblocked: the feature-29 rename pass
    was waiting on the artifact name decision and can now run.

50. [`49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md`](49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md)
    — Wave 49: feature 29. The console script is `corpus` (`email-pipeline` kept
    as alias for one release); acquisition commands become `import-imap` /
    `import-files` / `import-chat` (`export` and `import` kept as aliases);
    `--archive-dir` is the primary flag name (`--dir` kept as alias; `dest`
    unchanged); `email_summary.md` becomes `unit_summary.md` (old name stays in
    `ANALYSIS_OUTPUT_NAMES`, read never written). Python package `email_to_disk`
    and git history untouched. DECISIONS #1 closed: `unit_summary.md`, pairing
    with `unit_metadata.json`. Feature 35 held; #9 and #11 remain open.

51. [`50-correspondence-leaves-the-machine-only-when-this-run-asks.md`](50-correspondence-leaves-the-machine-only-when-this-run-asks.md)
    — Wave 50: feature 35. `--remote PROVIDER` opens the local-only gate for one
    invocation; `config.json` and `EMAIL_TO_DISK_LLM_ALLOW_REMOTE` cannot.
    Opening prints the host. A local failure does not retry hosted. The hop
    tests from wave 36 still refuse a proxy and a redirect off the named host.
    `OpenAIProvider` speaks chat-completions. Tests stay hermetic. `CLAUDE.md`
    replaced in the same change. #9 and #11 remain open.

52. [`51-the-citation-landed-on-a-directory-listing.md`](51-the-citation-landed-on-a-directory-listing.md)
    — Wave 51: citation-to-summary, says-attached, and unresolved-people listing.
    `message:` now points at `unit_summary.md` (DECISIONS #19 settled).
    INDEX_VERSION 8 adds `attachment_count`, `claims_attachment`, and
    `attachment_claim` to `units`; `query --says-attached` finds messages that
    claim an attachment but had none recorded. `query --unresolved-people` lists
    the strings behind the unreachable count, grouped and ranked. Chat and
    import-files attachment status is unknown by construction and excluded from
    the finding. `people.json` writer and DECISIONS #9 unchanged.

53. [`52-the-chat-sat-in-the-same-dated-folder.md`](52-the-chat-sat-in-the-same-dated-folder.md)
    — Wave 52: `corpus nest-mail`. Adding a second IMAP account still refuses
    (ACQ-1) rather than forking the archive; the refuse now names this command.
    It moves only units that are mail (`email.eml` or recorded `kind=mail`) plus
    `.acquisition.sqlite3` into `tree_for(primary)`, leaving chat and
    `import-files` units at the archive root. `--dry-run` writes nothing. The
    sqlite is moved, not rebuilt, so the UID cursor survives. No `--account`
    filter on `import-imap`.

54. [`53-the-primary-skipped-the-folder-the-others-used.md`](53-the-primary-skipped-the-folder-the-others-used.md)
    — Wave 53: equal IMAP trees. `tree_for` used to add a folder slug only when
    an account listed more than one folder, so a one-folder primary sat at
    `<account>/<period>/` while another account with two folders sat at
    `<account>/<folder>/<period>/`. Once a second account exists, every stream
    uses `<account>/<folder>/`. `corpus nest-mail` hops the shallower layout
    and moves `.acquisition.sqlite3` with it; `import-imap` refuses until that
    has run. One account, one folder is still `output_dir`.

55. [`54-inbox-arrived-without-being-named.md`](54-inbox-arrived-without-being-named.md)
    — Wave 54: IMAP export walks only named folders. `folder` no longer
    defaults to INBOX, extra accounts no longer coerce a missing folder to
    INBOX, and `import-imap` refuses rather than inventing a stream when
    nothing is named. `folders: ["Archive"]` is Archive alone.

56. [`55-folder-and-folders-were-the-same-list.md`](55-folder-and-folders-were-the-same-list.md)
    — Wave 55: `ImapSettings` has one list, `folders`. Wave 54 emptied the
    `folder` default but kept two fields; a leftover `folder` could still name
    a mailbox the operator did not mean to export. `FOLDER` / `imap.folder` /
    `IMAP_FOLDER` still join that list so an existing config does not go
    silent. `corpus config` writes `folders` only.

57. [`56-select-encoded-the-folder-as-ascii.md`](56-select-encoded-the-folder-as-ascii.md)
    — Wave 56: IMAP mailbox names with non-ASCII are sent as modified UTF-7.
    `quote_folder` used to hand Unicode to imaplib, which encodes SELECT as
    ASCII, so a folder named with `ö` raised `UnicodeEncodeError`. Config still
    holds the name the mail client shows.

58. [`57-the-server-spelled-o-as-two-characters.md`](57-the-server-spelled-o-as-two-characters.md)
    — Wave 57: SELECT uses the LIST spelling. Config `ö` (NFC) and the
    server's `o` plus combining diaeresis (NFD) are the same mailbox; matching
    is NFC identity, the wire name is whatever LIST returned.

59. [`58-the-listing-was-not-a-people-file.md`](58-the-listing-was-not-a-people-file.md)
    — Wave 58: `people --draft` writes `people.json` stubs from unresolved
    mentions (DECISIONS #9); `summarize --only-repair` re-runs the quality tail.

60. [`59-the-question-lived-in-the-shell-history.md`](59-the-question-lived-in-the-shell-history.md)
    — Wave 59: `query --save` / `--load` write `queries.json`; `people --counts`
    and `--ignore-below` trim junk stubs. The files a people queue will write.

61. [`60-the-stubs-were-still-people-after-the-file-was-gone.md`](60-the-stubs-were-still-people-after-the-file-was-gone.md)
    — Wave 60: `--counts` / `--ignore-below` count indexed stubs; `--draft`
    writes nothing when the index still has the deleted file's aliases.

62. [`61-the-workshop-bound-only-this-machine.md`](61-the-workshop-bound-only-this-machine.md)
    — Wave 61: `corpus serve` is a loopback people queue and a clickable
    QuerySpec. Non-loopback binds are refused; there is no override.

63. [`62-the-cap-named-a-count-not-the-text.md`](62-the-cap-named-a-count-not-the-text.md)
    — Wave 62: a truncated generation reports reasoning length and a bounded
    copy of the JSON, so 8192 tokens and 988 characters can be told apart.

64. [`63-keep-did-nothing-on-two-people.md`](63-keep-did-nothing-on-two-people.md)
    — Wave 63: an ambiguous workshop card can attach to one mailbox or record
    two different people; `/list` is everyone in people.json.

65. [`64-the-unread-keys-had-no-length.md`](64-the-unread-keys-had-no-length.md)
    — Wave 64: a truncated generation names every completion-field length and
    every token-count the server sent; `make quote-stall` writes the nested-quote
    unit outside the testdata corpus.

66. [`65-one-message-had-several-mailboxes.md`](65-one-message-had-several-mailboxes.md)
    — Wave 65: Keep attaches every selected address from the same message to
    one person; two mailboxes that already name two people.json rows refuse.

67. [`66-merge-into-was-a-combo-box.md`](66-merge-into-was-a-combo-box.md)
    — Wave 66: Merge into… is a searchable list of people, not a combo box.

68. [`67-the-merge-list-closed-after-one-name.md`](67-the-merge-list-closed-after-one-name.md)
    — Wave 67: the merge picker keeps its filter after a write, so the next
    card can use the same short list.

69. [`68-the-merge-jumped-to-the-next-name.md`](68-the-merge-jumped-to-the-next-name.md)
    — Wave 68: Merge sits next to the person; the card stays on that person
    until Next.

70. [`69-the-list-could-not-undo-a-merge.md`](69-the-list-could-not-undo-a-merge.md)
    — Wave 69: the people list edits notes, identities and status, and can
    merge a record after a mistaken queue write.

71. [`70-the-query-named-a-folder-not-a-fact.md`](70-the-query-named-a-folder-not-a-fact.md)
    — Wave 70: query pages every hit, opens the unit, and picks a person
    from people.json rather than a typed spelling.

72. [`71-the-card-named-a-scan-not-a-person.md`](71-the-card-named-a-scan-not-a-person.md)
    — Wave 71: a queue card that is scrambled OCR goes on a redo list;
    convert and summarise run on that folder only.

73. [`72-the-stub-named-a-kindergarten-not-a-person.md`](72-the-stub-named-a-kindergarten-not-a-person.md)
    — Wave 72: a place, role or building is a collective you can query;
    the workshop is two panes, chips toggle once, and an open unit lists
    its files.

74. [`73-the-click-opened-a-tab-not-the-letter.md`](73-the-click-opened-a-tab-not-the-letter.md)
    — Wave 73: query hits are a title and a blurb; the original message
    opens in a modal, not a new tab.

75. [`74-this-is-that-person-sat-beside-the-letters.md`](74-this-is-that-person-sat-beside-the-letters.md)
    — Wave 74: merge, Keep and This is that person sit on the queue
    card; kinds come from Python; the viewer grows with the letter.

76. [`75-merge-jumped-to-the-other-person.md`](75-merge-jumped-to-the-other-person.md)
    — Wave 75: a merge leaves you on the person you were filing;
    identities are listed and can be taken off.

77. [`76-a-review-spelling-could-not-join-the-person.md`](76-a-review-spelling-could-not-join-the-person.md)
    — Wave 76: List merge folds a stub or review into the kept person;
    Apply status can make a stub of a review.

78. [`77-the-list-did-not-need-the-letter.md`](77-the-list-did-not-need-the-letter.md)
    — Wave 77: the List editor no longer shows event quotes;
    correspondence stays on the queue card and in Query.

79. [`78-a-handbook-is-not-a-conversation.md`](78-a-handbook-is-not-a-conversation.md)
    — Wave 78: `import-url` copies one https:// page and its document
    links as one unit; `--knowledge` skips the model;
    INDEX_VERSION 9.

80. [`79-the-import-converted-the-archive-it-was-adding-to.md`](79-the-import-converted-the-archive-it-was-adding-to.md)
    — Wave 79: `--process` on `import-*` converts and summarises only
    the units this run wrote; `all` still walks the archive.

81. [`80-the-hits-sat-under-the-form.md`](80-the-hits-sat-under-the-form.md)
    — Wave 80: Query is two panes; a person is mentioned, sender or
    recipient; Import runs the four acquisition commands.

82. [`81-the-orientation-named-every-wave.md`](81-the-orientation-named-every-wave.md)
    — Wave 81: the kernel and the read map no longer restate the wave
    log; commands, tests and prompts live in pipeline-orientation.

83. [`82-the-shelf-waited-for-run.md`](82-the-shelf-waited-for-run.md)
    — Wave 82: Query opens onto the shelf; Documents, Records and
    Knowledge are the same filters.

84. [`83-the-page-sat-among-the-letters.md`](83-the-page-sat-among-the-letters.md)
    — Wave 83: `refile` files an already-imported unit as knowledge or
    correspondence; the open unit has the same control.

85. [`84-the-record-sat-in-the-middle.md`](84-the-record-sat-in-the-middle.md)
    — Wave 84: Timeline centers on one event; other months are counts;
    the centered record shows its note and one-hop relations.

86. [`85-the-call-sat-on-the-quote.md`](85-the-call-sat-on-the-quote.md)
    — Wave 85: the centered record writes an off-channel note against
    its quote, then the index is rebuilt.

87. [`86-a-one-letter-change-was-still-a-verified-quote.md`](86-a-one-letter-change-was-still-a-verified-quote.md)
    — Wave 86: Phase 0 of the 28 September review. A quote verifies only
    verbatim and on word boundaries; IMAP opens read-only; one message
    cannot stall an export; scanned pages in text PDFs are OCR'd; the
    workshop's file view loads nothing remote; chat forwards, voice notes and
    WhatsApp date order no longer misattribute or misdate a message; every
    console script starts on Python 3.10–3.13 again.

88. [`87-a-day-belonged-to-whoever-ran-the-import.md`](87-a-day-belonged-to-whoever-ran-the-import.md)
    — Wave 87: DECISIONS #32 (a). Moments order by the instant, days file in
    one declared `time_zone`, and each mail keeps its sender's offset; the
    index gains `date_original` and `instant`; workshop writers take one
    lock; the suite no longer pins the machine's zone.

89. [`88-a-re-import-copied-the-history-it-meant-to-correct.md`](88-a-re-import-copied-the-history-it-meant-to-correct.md)
    — Wave 88: bug 86 and RC6. A chat burst is found by where it begins, so
    a re-import never copies history; `--refresh --reparse` applies a parser
    fix with a printed plan; WhatsApp is read on the phone's clock
    (`--zone`), Telegram keeps its offsets.

90. [`89-the-model-read-its-own-translation.md`](89-the-model-read-its-own-translation.md)
    — Wave 89: RV3, RC8, RC9. A translation is recognised by its own
    record; parts with no name are kept and files no extractor reads are
    counted; a "Nachname, Vorname" sender keeps the address.

91. [`90-a-translation-made-its-unit-look-changed.md`](90-a-translation-made-its-unit-look-changed.md)
    — Wave 90: bug 87. `--redo-changed-sources` reads only the files the
    loader reads, so a translation no longer brings its unit back; the
    owner's run order re-analyses once, after `convert` and the chat refresh,
    and renders and indexes last.
92. [`91-the-run-had-no-thinking-to-show.md`](91-the-run-had-no-thinking-to-show.md)
    — Wave 91: a content-free line per model call (`chunk i/n · tokens ·
    tok/s · seconds`); `--show-output` prints the model's words for one run
    only; `summarize --explain N --unit` traces the units named.
    `docs/backends.md` stops claiming Ollama deliberates under the grammar
    here.
93. [`92-every-stream-gets-its-own-directory-from-the-start.md`](92-every-stream-gets-its-own-directory-from-the-start.md)
    — Wave 92: bug 88. Every IMAP stream lives at `<account>/<folder>/`
    from its first export, so adding or dropping an account or folder moves
    nothing; `nest-mail` is the one-time migration for every older shape,
    and moves a renamed account only on evidence. `reorganize` waits for
    it; `budget` and `diag` see nested mail.
94. [`93-a-doc-is-whatever-the-sender-called-one.md`](93-a-doc-is-whatever-the-sender-called-one.md)
    — Wave 93: `convert` reads `.doc` (Word 97–2003 with tables and
    notes, Word 6.0/95, and the RTF, HTML or `.docx` sent under the name),
    `.ics` invitations on the archive's clock, and `.zip` members through
    the registry into one sidecar, with the standard library alone.
    Checked against Apache POI's 160 Word files; feature 39.
95. [`94-a-signature-is-not-a-gap.md`](94-a-signature-is-not-a-gap.md)
    — Wave 94: `.p7s` (an S/MIME signature) and `.ico` are counted as
    "Not A Document" on a line of their own, so "No Extractor For Format"
    names only real gaps; inside a ZIP they are ignored and counted.
    `.p7m` stays a gap: it is the message's content.
96. [`95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md`](95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)
    — Wave 95: feature 40, review Phase 1. Every source is cut into spans
    with one envelope (who wrote it, to whom, who passed it on, when, each
    with how it was known) and a record takes its span's: `INDEX_VERSION` 11
    adds `statements` and `record_roles`, derived at `index` time with no
    model and no re-analysis. A reply's quoted history is its own author's
    and a copy whose original is in the archive is hidden; a chat forward is
    its author's, passed on by the forwarder; a letter's author, addressee
    and date come from its closing, salutation and date line, a page's from
    its metadata. `query --said-by`, `--said-to`, `--about`,
    `--said-since/--said-until` select records, each with its denominator
    (RQ1, RV4's index half, RQ9). `index` prints the first measurement.
    `render` writes a `said:` line under each record of `unit_summary.md`
    and the timeline shards, and the workshop shows it and asks by the
    same roles. Bugs 90 and 91 filed, bug 92 found and fixed; the prompt
    batch is not built.
97. [`96-a-line-printed-when-a-file-was-done-looked-like-a-hang-on-the-one-before.md`](96-a-line-printed-when-a-file-was-done-looked-like-a-hang-on-the-one-before.md)
    — Wave 96: `convert` prints `Still reading: NAME (40 s so far)` for a
    file still being read after 20 seconds, and that file's line ends with
    how long it took; a ZIP's line says how many files inside needed OCR
    (`OCR in 2 of 5 files`) instead of a bare "OCR" that read as if the
    archive itself had been scanned.
98. [`97-a-correction-lives-beside-the-analysis-it-corrects.md`](97-a-correction-lives-beside-the-analysis-it-corrects.md)
    — Wave 97: feature 41, all seven recommendations as the owner accepted
    them. `convert` records a digest of each sidecar it writes and keeps a
    hand-edited one under `--force` and Redo (`--discard-edits` sets it
    aside, `--mark-edited` protects an older one). Records are corrected in
    a per-unit `corrections.json` (`corpus correct`, and Correct / Hide /
    Restore in the workshop) that every view applies and no writer of
    `analysis.json` reads; `store.save` refuses a reviewed analysis.
    `INDEX_VERSION` 12 keeps hidden records behind views, counts each
    correction's state and lists the ones to re-check; `query
    --include-hidden` and `--corrections`. `said_by` / `said_to` overrides
    carry the evidence `review`; `add` checks its quote as the model's are.
99. [`98-the-same-file-was-named-four-ways.md`](98-the-same-file-was-named-four-ways.md)
    — Wave 98: commands named a file absolute, archive-relative,
    `<unit>/<file>` or bare; now every line prints it relative to
    `--archive-dir` (`archive.display.shown_path`), untruncated, with a
    stream's lines relative to the archive, not the stream. `convert` prints
    an OCR header once and the file's result under it (`   👍 Converted (OCR)
    to X.md`, `   ❌ OCR executed but no readable text was detected`), by
    whether a header was printed for that path rather than by `used_ocr`; a
    ZIP member is named `<zip path>/<member>`; the verbose list is
    `FAILED / UNCONVERTED ATTACHMENTS:`. Stored names, import sources and
    the workshop's own warnings are unchanged.
100. [`99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md`](99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md)
    — Wave 99: a chat, a scanned letter and a web page shared a dated folder
    and nothing in the path said where any came from. Each import now files
    under its own tree: `whatsapp/<conversation>/`, `telegram/<chat>/`,
    `files/<directory imported from>/`, `web/<host asked for>/`, beside mail's
    `<account>/<folder>/`; those first-level names are reserved, an IMAP
    account that would take one is refused at config load, and a source name
    keeps its letters but never a `_`. `corpus nest` (alias `nest-mail`) moves
    what older imports left at the root and rewrites `relations.json` and
    `reanalyze.json` keys; every import and `reorganize` (without `--dry-run`)
    refuse (exit 1, the workshop's 409 for an import) until it has nothing to
    move. A chat's platform is settled
    in four stages: what its units store, `--exports DIR` matched by
    fingerprint and never by name (`--date-order`), else `chat/<conversation>/`
    claiming nothing, then `--platform "NAME=whatsapp|telegram"` or a
    re-import that records it. Three review rounds fixed the guard and `nest`
    disagreeing, an interrupted nest, a quadratic move on umlaut names (24-27 s
    to 0.56 s for 5,000) and unreadable bodies. Known limits are listed, among
    them the move journal (DECISIONS #37) and name-keyed chat state (#36).
101. [`100-two-chats-called-anna-were-one-conversation-to-the-importer.md`](100-two-chats-called-anna-were-one-conversation-to-the-importer.md)
    — Wave 100, bug 93, DECISIONS #36: a WhatsApp and a Telegram "Anna"
    were one conversation to `import-chat`. The second was cut at the
    first's threshold, either `--refresh` was refused, and a re-import
    counted the other's units as unmatched. A burst recording another
    messenger, or another fingerprint none of whose bursts this export
    begins, is now another conversation's. `chat_state.json` keeps an entry
    per conversation (`<name>`, then `<name>#<id>`, with `platform`), found
    by fingerprint, then by the bursts it begins, then by name. A
    conversation cut at the name's old threshold takes a copy of it. The
    guards stay. Closes wave 99's limit 2.
102. [`101-the-instructions-disagreed-about-what-an-agent-may-run.md`](101-the-instructions-disagreed-about-what-an-agent-may-run.md)
    — Wave 101, the 2 November review: five copies of what an agent must
    not run had drifted apart, and the kernel's lacked `relate`. One list
    now, in `CLAUDE.md`, with what is free and what of that writes nothing;
    agents and skills point at it. Agent scopes cover `src/` whole and no
    longer share `tests/fixtures/`. A dated audit's status banner is kept
    current by the change that closes a finding, and both stale banners
    are brought forward. The missing-path hook answers only a tool's own
    complaint. `.gitignore` covers the default archive and the files that
    quote mail. Bugs 94–96 filed: remote provenance stops at
    `analysis.json`, and `import-files` imports `.git/` and follows
    symlinks.
103. [`102-an-import-took-whatever-its-source-pointed-at.md`](102-an-import-took-whatever-its-source-pointed-at.md)
    — Wave 102, module 1 of the owner's 9 November queue: an import copies
    only what lies inside the source it was given. `import-files` skips
    hidden directories and follows no symlink (bugs 95, 96), and two files
    of one name both reach the identity while distinct names keep theirs
    (RC12). `import-chat` refuses an attachment path out of the export
    (RC14). A mail attachment named like a pipeline file is
    `imported_<name>`, and a re-export reuses its own copies (RC13, RC15).
    `import-url` keeps links and redirects off private hosts and drops a
    URL's password (RC20; bug 98). The Subject is read from its own bytes (RC24),
    the password migration does not ask without a terminal (RC23), and
    `load_unit` passes over a directory named `*.md` (bug 97).
104. [`103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md`](103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md)
    — Wave 103, module 2: relation verdicts and translations record the
    provider, host and locality of the model that made them, as every
    `analysis.json` has since schema 6, and `report` counts them beside
    analyses (bug 94, the 2 November review's N8). A record from before
    reads as unrecorded, never local.
105. [`104-the-procedure-was-in-six-places-and-loaded-in-none.md`](104-the-procedure-was-in-six-places-and-loaded-in-none.md)
    — Wave 104: the agent instructions become four phase skills, `plan`,
    `develop` (with writing tests), `review` and a `release` placeholder;
    the write map moves into `wave-doc`, the orientation into `develop`,
    and each rule is said once. Closes the 2 November review's N7.
106. [`105-the-indexes-kept-their-own-copies-of-the-log.md`](105-the-indexes-kept-their-own-copies-of-the-log.md)
    — Wave 105: `DECISIONS.md` drops its settled table for a lookup of
    the numbers code cites; `features/README.md` and `bugs/README.md` stop
    retelling the waves and the entries; `docs/README.md` points at the
    audit banners; the 22 August audit's session log is deleted. Part of N13.
107. [`106-the-pages-still-named-what-the-code-had-left.md`](106-the-pages-still-named-what-the-code-had-left.md)
    — Wave 106: the rest of N13. `README.md` names every command that
    costs network, disk or inference, and `budget`'s one call, and stops
    stating an index version; `REFACTORING.md` lists `serve/` and `diag/`
    and the `mail_exporter` facade; features 02 and 04 link `archive/`.
108. [`107-the-map-of-files-had-drifted-from-the-files.md`](107-the-map-of-files-had-drifted-from-the-files.md)
    — Wave 107: `docs/artifacts.md` corrected against the code — sidecar
    statuses, `export_metadata.json` rewritten in place, which files live
    in a mail stream's directory, missing writers and readers, a chat's
    `message_body.txt`, and rows for `config.json`, `.index.sqlite3.building`
    and the store's `-wal` / `-shm`. Closes N11.
109. [`108-the-hosted-provider-inherited-a-verdict-about-a-request-it-never-makes.md`](108-the-hosted-provider-inherited-a-verdict-about-a-request-it-never-makes.md)
    — Wave 108: `OpenAIProvider` no longer inherits oMLX's "thinking
    defeats the grammar" verdict, since it always sends thinking off, so
    `budget --remote openai` stops failing a check about a request it never
    makes; `docs/backends.md` names three backends and five checks. Closes N12.
110. [`109-a-stop-sent-to-a-paused-run-could-read-as-a-resume.md`](109-a-stop-sent-to-a-paused-run-could-read-as-a-resume.md)
    — Wave 109: `control` writes `.run-control.json` atomically. A paused
    run polling between a bare write's truncate and its write read a stop
    as `running` and resumed; the same race is the most likely cause of the
    review's flaky test. Closes N14.
111. [`110-the-tracker-said-open-and-meant-filed-here.md`](110-the-tracker-said-open-and-meant-filed-here.md)
    — Wave 110: the dated registers' open and partly closed findings
    become bugs 100–135, and bug 99 files `budget` failing on the built-in
    defaults; `docs/bugs/` counts 29 open and 11 partly fixed, and each
    register's banner maps its findings to their bugs. Module 8.
112. [`111-the-text-the-model-read-was-not-the-text-that-was-there.md`](111-the-text-the-model-read-was-not-the-text-that-was-there.md)
    — Wave 111, module 3: what reaches the model is the text that was
    there. One decoder keeps every byte and says how it read them (bug
    103); a WhatsApp system note is not a sender, and two exports in one
    folder are refused (117); a pasted message header inside a message
    is escaped (129), and a context marker counts only as a line (137).
    Two mails that differ only by attachment stay two, at export and in
    `dedupe` (100, 101). An OpenDocument note is read once and a tracked
    deletion not at all (90, 136). One fact from two chunks merges (109),
    and a quote wrapped across two `>` lines verifies (91).
113. [`112-a-system-note-had-a-name-and-a-late-message-stayed-late.md`](112-a-system-note-had-a-name-and-a-late-message-stayed-late.md)
    — Wave 112, the rest of module 3: an iOS WhatsApp note filed under
    the group's or the contact's name is a note, told apart by the
    export's own mark after that colon (bug 117), and WhatsApp messages
    are sorted by time, ties in file order, with the autumn's repeated
    hour read from file order (bug 116). Both heal with the same re-parse.
114. [`113-a-date-its-own-quote-contradicted-was-filed-anyway.md`](113-a-date-its-own-quote-contradicted-was-filed-anyway.md)
    — Wave 113, module 4: verification checks each event's date against
    the dates its quote states, and a contradicted one is shown marked
    and filed as undated (bug 107). A partial date is overdue only after
    its period (108); an unreadable date never matches a filter (130);
    the timeline has year groups and a real undated block (120); a unit
    with no record is found by its send date (133); an empty person
    query shows its coverage (113); migrated verdicts ask for `reverify`
    (110); `report` and `load_unit` read one list of inputs (104).
115. [`114-a-refusal-was-counted-as-an-answer.md`](114-a-refusal-was-counted-as-an-answer.md)
    — Wave 114, module 5: an answer is responded, fulfilled or refused,
    and a refusal is reported apart (bug 114). A candidate closes
    nothing until `relate` confirms it, and the owner is no shared
    person (115); one's own follow-up answers nothing (114); tier 2's
    window opens when the obligation was stated (118). A note closes
    an obligation only when it says how it ended (124). The notes
    count obligations in scope (121), `index` and `query` count alike
    (132), and a merged person keeps their name (131).
116. [`115-the-workshop-said-less-than-the-command-line.md`](115-the-workshop-said-less-than-the-command-line.md)
    — Wave 115, module 6: the Query page prints what `corpus query`
    prints (134) and every path refuses an unreadable date (128); a
    stale index is shown with a Rebuild button (125); a card's answer
    lands on its own card (126) and every people action can be undone
    exactly (127); a hand-added note field survives (123); the HTTP
    layer checks before it reads and says why it failed (135).
117. [`116-what-each-module-left-was-still-on-the-list.md`](116-what-each-module-left-was-still-on-the-list.md)
    — Wave 116, module 7: a move journal keeps `relations.json`
    true across a power cut (#37); `import-url` logs in by cookie
    file, Basic or header, to the typed origin only; the importers
    agree on reserved and sidecar-shaped names (139); `report` names
    what earlier imports left; `IMAP_PASS` stops answering every
    account (111), the IMAP module loads only for `import-imap`
    (112), the old scripts go, a non-UTF-8 `.md` is read right
    (138), and the index declares inputs as the stages do (140).
118. [`117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md`](117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md)
    — Wave 117, module 9, **built, awaiting the owner's measurement**: the
    prompt's example is the schema's shape (105); a payment states its
    direction and state and a decision its outcome, and the index
    closes a paid payment by itself, says "you owe" or "owed to you" and
    reads a refusal (119, RQ2); a reply's quoted history whose original
    is archived reaches the model as context (106); `actors` are `about`;
    every index rebuild passes the owner's addresses
    (`build_index_for`); `INDEX_VERSION` 15. Nine new fixture groups,
    one expectation rule, and a bench with `--src`, `--relate` and
    `--dump-reply-edges`. The owner's command list is on the page.
119. [`118-the-leftovers-had-answers.md`](118-the-leftovers-had-answers.md) — Wave 118, the
    owner's 18 November answers to what modules 7 and 9 left: the threading-header backfill is
    removed (the thread graph reads `email.eml` itself); `import-url` records which kinds of login
    it sent, never a value; `correct` and the workshop set a payment's direction and state and a
    decision's outcome, refused off their kind; the bench measures a group of two messages on its
    first, as the fact test does.
120. [`119-the-bench-read-the-operators-mail-account.md`](119-the-bench-read-the-operators-mail-account.md)
    — Wave 119, an incident in module 9's measurement: the bench built its synthetic corpus
    under the owner's `config.json` mail account, so every import refused the corpus's mail as
    still to be nested; the corpus is now built as if no account were configured. Instruments
    only.
121. [`120-the-suite-assumed-this-machine.md`](120-the-suite-assumed-this-machine.md) — Wave 120,
    the five tests that failed on the owner's Mac: Python 3.14's `imaplib` reads the socket itself,
    so the IMAP test double reads its wire through `read`/`readline`; APFS folds case, so three
    tests ask the volume and assert what a folding one must do; and bug 141, `--cookies` dropping
    the session cookie on Python 3.14.6, fixed in `load_cookies`.
122. [`121-an-empty-archive-path-ran-the-wrong-bench.md`](121-an-empty-archive-path-ran-the-wrong-bench.md)
    — Wave 121, an incident in module 9's measurement: `--dump-reply-edges "$ARCHIVE"` with
    `ARCHIVE` unset read as "not given" and ran an extraction bench instead of writing the dump;
    an empty path is now refused, and `--relate FILE` says when the file is missing. Instruments
    only.
123. [`122-the-model-read-the-direction-backwards.md`](122-the-model-read-the-direction-backwards.md)
    — Wave 122, the owner's measurement of module 9: 7 failing groups to 3, bug 106 fixed,
    `relate` kept its recall under the required outcome; a payment's direction came back reversed
    on two of four, so the values are renamed `sender_receives` and `sender_pays`, and the bench
    prints a failing group's records. `explicit_request` and the relation fact tests wait on the
    re-run.
124. [`123-a-request-lived-only-as-a-to-do.md`](123-a-request-lived-only-as-a-to-do.md) — Wave
    123, the re-run at `8d6e18a`: every payment fixture passes; a request the model wrote only as
    an action item now gets its `request` event, marked `added_from` (bug 142); and a reply
    reporting the asked-for thing done is put to `relate` as a candidate (bug 143).
125. [`124-the-fixture-answered-its-own-request.md`](124-the-fixture-answered-its-own-request.md)
    — Wave 124, the relation fact tests at `a5ce611`: the fixture's two mails shared one sender and
    had no unit date, so the index rightly paired nothing; a new thread between two people, with
    export metadata, replaces it in those tests. Tests only.
126. [`125-a-voice-message-is-heard-on-this-machine.md`](125-a-voice-message-is-heard-on-this-machine.md) — Wave 125,
    feature 42's audio converter (modules 1 and 2): `convert` transcribes audio attachments on
    this machine through ffmpeg and whisper.cpp behind an engine boundary that refuses a
    non-local engine, writes the words alone as a sidecar and the engine and model into
    `.sidecars.json`, and keeps a successful row when a later attempt fails. Decisions 5 to 7
    built as recommended. No real transcription was run where it was built.
127. [`126-a-voice-note-belongs-to-the-line-that-carried-it.md`](126-a-voice-note-belongs-to-the-line-that-carried-it.md) — Wave 126,
    feature 42's module 3: `import-chat` records `media_lines` in `unit_metadata.json`, the line
    that carried each file, on both import paths and on `--refresh`; two different files sharing a
    basename are now two files; `--backfill-media-lines` fills it from a WhatsApp body. A Telegram
    unit without its export stays unlinked: decision 4 is open and the reconstruction is a named
    seam that returns nothing.
128. [`127-a-lone-voice-note-is-found-again-without-its-export.md`](127-a-lone-voice-note-is-found-again-without-its-export.md) — Wave 127,
    feature 42's Telegram reconstruction (decision 4a): `import-chat --backfill-media-lines` links
    a Telegram voice note, `how: reconstructed`, when the burst has one `<voice message>` line and
    one listed audio file in Telegram's voice name and nothing contradicts it; a refresh keeps such
    a link the export no longer restates, counted apart. The review's five findings: four fixed,
    one stated, a captioned voice note beside another speaker's line, which only the unread
    filename stamp could refuse.
129. [`128-a-transcript-belongs-to-whoever-spoke-the-line.md`](128-a-transcript-belongs-to-whoever-spoke-the-line.md) — Wave 128,
    feature 42's module 4 (decision 1a): `index` reads `media_lines` through `carrying_line`, so
    a chat voice note's transcript is a `voice` span with the envelope of the line that carried it,
    a chat attachment has a passer, and the coverage block counts voice notes by `how`. Passages
    and search (modules 5 to 8) are not built.
130. [`129-a-sentence-in-a-source-file-is-found-where-it-was-written.md`](129-a-sentence-in-a-source-file-is-found-where-it-was-written.md) — Wave 129,
    feature 42's module 5: `index` cuts every file of every unit, analysed or not, into passages
    (a chat message, a group of paragraphs, a page, a transcript part) with the envelope of the
    span each lies in, and writes `passages`, `passage_roles` and a folded `passages_fts`;
    `INDEX_VERSION` 16. `query --text` also searches them, with `ß` and `ss` the same, and a
    quoted copy of an original in the archive is hidden unless `--with-quoted-copies`. The
    knowledge path's 80,000-character cap is gone. A stale index is now called out of date rather
    than missing. Prefix matching, the new query syntax, marks and the trigram table (modules 6 to
    8) are not built, and the build-time gate was not run.
131. [`130-a-rebuild-compared-every-obligation-with-every-unit.md`](130-a-rebuild-compared-every-obligation-with-every-unit.md) — Wave 130,
    after wave 129's build-time gate tripped: tier 2 of `derive_relations` picks its candidates
    from a date-sorted map instead of walking every unit, `_cut_unit` reads a unit's texts once,
    and quote normalisation waits for the first lookup. Every index row is the same, checked
    table by table by two agents. On the gate's archive a rebuild is back to 1.09 times what it
    was before module 5; the bound of 10 s per 10,000 units is still broken, as it was before.
132. [`131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md`](131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md) — Wave 131,
    feature 42's module 6 (decision 3a): `query --text` reads bare words as ANDed prefixes within
    one row (`Zahlung` finds "Zahlungen"), quoted words as a phrase, and `AND`, `OR`, `NOT` as
    words. With `--said-by`, `--said-to`, `--said-since` or `--said-until` the record or passage
    holding the words must itself satisfy them. Up to `--passages N` snippets are shown under each
    unit, `--by-relevance` orders by bm25, and the workshop shows the first passage. No schema
    change (`INDEX_VERSION` 16). A saved `text` is read by the new rules and can find more units or
    fewer. Stemming, the marks and the player (module 7) and compounds (module 8) are not built;
    not committed when written.
133. [`132-a-record-read-from-a-transcript-did-not-say-so.md`](132-a-record-read-from-a-transcript-did-not-say-so.md) — Wave 132,
    feature 42's module 7: where a sentence came from is now said. `report` counts records from a
    transcript apart from the text layer (a ZIP sidecar holding machine-heard members stays text
    layer, and the report says so only when there is one); `unit_summary.md` and the timeline shards,
    `summarize`'s included, end such a record's `source:` line with "machine transcript of" the audio
    file, or "may be a machine transcript" for a ZIP; `query` and the workshop mark a record or
    passage "from a transcript" (or "may be from a transcript"), and "possibly not speech" where the
    manifest flagged it. The workshop plays audio from `/api/file`, which now answers one byte range
    with 206 (or 416), and `diag` has a Transcription block (version number only, time-out, VAD).
    A review found seven defects and spec gaps and six nits; all are fixed but two nits. The model is not
    told a source is a transcript (that would change the prompt); no schema change
    (`INDEX_VERSION` 16; `documents.transcribed` gains the value 2). Headless Chromium was used by a
    reviewer only; whether Safari plays Ogg Opus was not checked; not committed when written.
134. [`133-a-word-inside-a-compound-was-never-found.md`](133-a-word-inside-a-compound-was-never-found.md) — Wave 133,
    feature 42's module 8: `query --text` has a second pass. `index` builds `passages_trigram`, a
    contentless trigram FTS5 table (`remove_diacritics 1` where SQLite accepts it, Python folding
    where not), and a bare word that is three characters or more once folded is also looked for
    inside longer words: `Zahlung` finds "Mietzahlung", listed apart under "inside a longer word"
    (JSON `inside_a_longer_word`, `matched_passages_inside_a_longer_word`; the workshop captions it),
    under the same said-by, said-to and said-at rules; `--passages N` caps the two lists together,
    and only the words searched inside words are highlighted inside words. `INDEX_VERSION` 17, so
    every index is rebuilt once. On the gate archive the table is 6.1 MB (+12.7%, the verify agent;
    +13.1%, the reviewer) and the build 22.4 s per 10,000 units against 21.8 s (verify agent); but
    the second list is noisy for common words: all 12 function words that got any inside hit got only
    unrelated ones (`der` in "fordert", `und` in "Kündigungsfrist" once `ü` is folded), while `frist`
    and `plan` found what the feature is for. A review found a word that folds under three
    characters widening the search, the `--passages` contract and highlights, and a crash on a lone
    surrogate (pre-existing); all four were fixed. The German dictionary question, a stop list, a
    longer minimum and the folding of diacritics inside words were left to the owner when this
    wave was written; the owner chose the stop list the next day, built in
    [wave 134](134-a-common-word-no-longer-searches-inside-other-words.md), and a dictionary, a
    longer minimum and the folding of diacritics are not built. Stemming,
    records and subjects inside words, and module 9 are left alone; an old SQLite and a browser were
    not tried; not committed when written.
135. [`134-a-common-word-no-longer-searches-inside-other-words.md`](134-a-common-word-no-longer-searches-inside-other-words.md) — Wave 134,
    a follow-up to feature 42's module 8, by the owner's decision of 22 November 2026: a stop list.
    `index/stop_words.py` holds 408 hand-written German and English function words (278 and 138
    forms, folded); a bare `--text` word in it is no longer searched inside longer words, still has
    to hold as a word, and `query` says once which words it skipped (each once, not on the
    records-only path). On the gate archive (the verify agent's runs, on the first list of 381) the
    inside lists of the 15 stop words that had any hit went from 15,363 passages to 0, with no first
    list, no content word and no unit count of a content word changed, and the queries on a stop
    word are faster. Three checks (a noise measurement, an engine extensibility check, an adversarial
    review) found 14 findings, recorded one by one on the page: the no-trigram note lost for a text
    of only stop words, the note repeating a word and showing on the records-only path, content
    words in the list (`waren`, `wohl`, `soll` removed), missing function words (`das`, `dass`,
    `mal`, `eben`, `halt`, `pro`, `statt` and others added), `diag` hard-coded for whisper.cpp
    (now `Transcriber.facts()`), `engine_version` storing the whole `--version` line (now the
    number), and the README and log saying the stop list was open. Left alone: `laut`, `fuer` and
    `ueber`, content-word noise for a dictionary (`ende` 2,556 passages, `tag` 2,224), and the
    no-VAD notice and phantom list that assume Whisper. Nothing was re-measured after the list grew.
    No configuration key, no `INDEX_VERSION` change, no step for an existing archive. Module 9 is
    closed by the owner with whisper.cpp only; not committed when written.
136. [`135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md`](135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md) — Wave 135,
    wave 127's seam `stamp_contradicts` is read, after the owner confirmed on 22 November 2026 that
    the stamp is the local time of sending: a lone voice file is not linked to a line unless the
    stamp has the line's minute (no tolerance: the line is the send time floored to the minute), nor
    where another speaker has a line in that minute, and a refresh drops a stored reconstructed
    link that now contradicts. This closes wave 127's wrong link (a captioned voice note beside
    another speaker's `<voice message>` line) at every gap the review tried, at the cost of a
    refused correct link where someone replies in the same minute. Not solved: an export made on
    another zone's clock loses its reconstructed links (whose clock a real export uses is
    unverified), and no real export was read. An adversarial review (F1 to F5) is recorded on the
    page; no `INDEX_VERSION` change; not committed when written.
137. [`136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md`](136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md) — Wave 136,
    the owner's decision of 22 November 2026 ("where possible, of course attribute to the second"):
    wave 135's minute rule becomes a second rule where the export gave a second. The parser says so
    (`ChatMessage.second_stated`: Telegram always, WhatsApp iOS yes, Android and the twelve-hour forms
    no), and `unit_metadata.json` stores `line_seconds` (`ordinal` and the declared zone's time to the
    second), read back only if it still matches the body (`carrying_line.line_seconds`) and carried
    across a refresh like `media_lines`. A lone voice file is linked only if the stamp equals the
    line's second, and another line refuses only if its own stored second is that very second; a
    captioned carrier and the same speaker's lost `<voice message>` line are told apart; bare photo,
    video, animation, sticker and video-message lines are no longer candidates, but only where both
    lines have a stored second, and a `(system)` line always stays one. The body, the fingerprint and
    the identity stay minute-precise and byte-identical (checked on nine coverage chats and four with
    seconds). The verify agent's runs over 3,000 generated exports, before the review's fixes: with
    seconds stored 0 links to a wrong line of the same speaker (48 before) and 13 of 827 correct links
    refused (318 before). An independent review then found two important faults, both fixed: a
    captioned voice note opening a Telegram page reads `(system): <caption>`, and narrowing `(system)`
    lines away could link its file to another speaker's line (F1); and without stored seconds, every
    unit imported before this wave, the narrowing raised wrong-line links from 48 to 61 (F2), so it
    now applies only where both seconds are stored and such a unit refuses as wave 135 did (argued,
    not yet re-measured). A stamp one second off the title is refused, a recorded cost (F3). Not
    built: the second in the index and `--said-since` (`INDEX_VERSION` 17 to 18); no real export
    read; no `INDEX_VERSION` change; not committed when written.
138. [`137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md`](137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md) — Wave 137,
    module 1 of [feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md),
    built under the page's recommendations for decisions 8, 9 and 11, none of which the owner has
    decided. With `search.word_list` set to a file the owner supplies (the OpenThesaurus text file or
    one word per line; nothing bundled, a `://` value refused), `query --text` sorts the second
    pass's "inside a longer word" passages into "inside a compound, as a part (by the word list)" and
    "inside a longer word, by letters only", which add up to the old total; the letters-only words are
    counted and named, and `--letters-only` lists them; a unit found only by letters says so on a line
    naming the words. The rule is a full-cover split (head pieces including verb stems, short
    non-function words and a closed set of prefixes; linking elements; an inflection ending; the
    "ae/oe/ue" spellings; four refusals by rule; a five-word deny list; a prefix counts only before a
    typed word of six letters or more), read at query time from a
    temporary `fts5vocab`: no `INDEX_VERSION` change, no network, no model. Without a usable list the
    answer is today's plus one note. Three independent reviews: ten findings on the first build (F1 to F10:
    `plan` lost its Lieferplan passages, precision 0.786 and recall 0.750 on a 360-pair fixture
    against the architect's 0.95 and 0.90, a reader that could hang, bare units, an exponential split,
    a false workshop note, wrong before-figures on the page); eight on a held-out fixture (V1 to V8:
    the prefix rule now needs a typed word of six letters or more, the reader takes CR and CRLF line
    ends and a BOM, a non-UTF-8 file is "is not UTF-8 text", the file cap is 8 MiB, a timing test that
    guarded nothing was replaced); and a final check on a third fixture (I1 to I3). A rule against
    competing covers was built, measured (held-out recall 0.697) and not shipped. Final figures on the
    three fixtures: precision 0.980, 0.912, 0.922 and recall 0.914, 0.853, 0.900 (the 0.95 and 0.90
    are the architect's proposal, not the owner's); the cold load adds a median 0.307 s against the
    proposed 0.3 s, narrowly over. Named limits, not fixed: rare three-letter heads (Sektor),
    competing covers (Arbeitsamt / samt), the participle rule (Schulende
    refused), the suffix refusals (Weinbar), prefix compounds
    (Ausland). The workshop uses the configured list. Not built: any external lookup (module 6), typed
    inflected words, synonyms and other forms.
139. [`138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md`](138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md) —
    module 4 of [feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md):
    `query --text --synonyms` reads each typed word's synonyms from the sets of the same word list and
    shows the passages holding one in a list of their own, naming the synonym and the word it stands
    for. Per run, not saved by `--save`, no index change, no network, no model. Without the flag the
    output is byte-identical to HEAD (315 queries, the reviewer's run). The review found two
    important faults in the first build: the index folds umlauts, so Zählung was searched as Zahlung
    and 3,123 of 4,819 hits on the gate archive carried a wrong reason (fixed: every accented synonym
    is now left out and named); and units found only by a synonym displaced word-holding units from the
    first page (fixed: they come after). Also fixed: quoted copies counted, the each-other's-synonyms
    pair named, the list text cached. Named limits: no sense choice, multi-word terms, prefix matching
    (Date finds Dateinamen), and an apt share of 35 % on 102 hits that one agent labelled on the
    template-generated archive; no real archive was read. The page's acceptance example (Abrechnung)
    lands in the compound list on a normal index, not the synonym list. The re-check found both important findings fixed and the output without the flag byte-identical to `9bd9e1a` on 315 queries; 16,050 of 96,275 list terms are left out as synonyms because they carry an umlaut or accent.
140. [`139-a-chat-line-is-said-at-the-second-the-export-stated.md`](139-a-chat-line-is-said-at-the-second-the-export-stated.md) —
    Wave 139, the owner's decision of 22 November 2026 ("where possible, of course attribute to the
    second") applied to the index: where a unit has a valid `line_seconds` entry
    ([wave 136](136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md)), a chat
    line's passages, the records quoted from it and a linked voice note's transcript get `said_at` to
    the second, precision `second`; a line without one stays at its minute. `archive/chat_seconds.with_seconds`
    asks the validated reader and nothing else, at the one body cut in `analysis/attribution`; body,
    fingerprint and identity are untouched. `--said-since` / `--said-until` accept a time with seconds
    (`date_refusal`, the serve API and the query page too) and compare by the period a time states
    (`index/said_bounds.py`): a minute-precise passage is kept by `--said-since 14:41:30` and by
    `--said-until 14:41:30`, dropped outside its minute; nothing is dropped silently. `INDEX_VERSION`
    17 to 18 with no DDL change (`corpus index` rebuilds; `query` refuses version 17). An archive with
    no `line_seconds` reads identically but for `built_at` and the version, except that a bound finer
    than a passage's precision now keeps what HEAD's string comparison dropped (D1, the owner has not
    decided it). `render` also shows `10:02:00` for such units. The review found two important faults in
    the first build, both fixed: bounds with seconds were refused on every operator path, and a record
    lost its time when two same-minute lines carried different seconds (now the shared minute). Named
    limits: a context-only line shows the minute, a forward's second has no precision column. No real
    export or archive read; the fixed state was not re-measured by the page's writer.
141. [`140-a-synonym-is-left-out-only-when-its-spelling-really-collides.md`](140-a-synonym-is-left-out-only-when-its-spelling-really-collides.md) —
    the owner's decision of 23 November 2026, "Synonyme mit Umlaut enger filtern", applied to
    `query --synonyms` ([feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md),
    module 4). Wave 138 left out every synonym spelled with an umlaut or accent (16,050 of 96,275 list
    terms, of which only 334 fold onto another list term); now a synonym is left out only when its fold
    is also the fold of another list term spelled differently (Zählung, Zahlung) or of a word this
    archive holds whose spelling does not start with it (Kalkül, Kalkulationsblatt). The archive is read
    through the passages that hold the synonym, bounded (2,000 per word, 20,000 per run); a word not read
    to the end is left out and named, never guessed, and each note gives its reason. A typed word with an
    accent gets a warning under the same rules, never a removal. No index change, no network, no model;
    JSON keys only under the flag. Figures of the independent re-check: 337 terms left out against 16,050 before, 0 of 9,445 synonym passages under a wrong heading, and a synonym with more than 2,000 passages still left out as "not checked to the end". Not confirmed by the page's writer: that FTS
    matches only tokens the reading regex finds, and byte identity without the flag. The same dialog
    confirmed decisions 8, 9 and 11 of the feature as built, and asked for sources of word forms to be
    proposed (a section of the feature page; module 5 is not built).
142. [`141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md`](141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md) —
    module 5 of [feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md),
    `query --text WORD --forms`, on the pattern of waves 138 and 140. A new setting `search.word_forms`
    names a local file the operator supplies (nothing bundled or fetched; `://` refused, UTF-8 only,
    64 MiB cap named in the note): one `lemma<TAB>form` pair per line, further columns ignored (the
    UniMorph shape). The typed word, folded as the index folds it, is looked up as a lemma and as a form;
    each member of its family is searched as a whole word, and the passages found only that way are a
    list of their own ("by another form: zahlte (zahlen)"), never in the first list and never a hit for
    the typed word. At most 40 forms per word, a cut said. Works beside `--synonyms` and
    `--letters-only` without changing their lists; per run, not saved, not in the workshop. Two
    **provisional defaults the owner has not confirmed**: a form with several lemmas expands to all and
    names each, and the umlaut collision follows wave 140's narrow rule (zählte beside zahlte). Derivation
    (Zahlung from zahlen) is left out, and the choice of file and licence stays the owner's. The same
    change raises `INDEX_VERSION` from 18 to 19 (nothing new stored; it separates an index built on the
    branch before the merge with main from one built after, so `query` asks for the rebuild). Reviewed
    three times; after the third re-check `5849 passed, 31 skipped, 4 xfailed` (the verify-agent's own
    run the same). Measured by the verify-agent on the real UniMorph German file and a copy of the gate
    archive: load 1.1 s and about 256 MiB (a file at the 64 MiB cap 4.5 s and 852 MiB), a flagged
    query adds a median 1.47 s, 0 differences of 230 without the flag, 48 of 53 labelled form passages
    right by meaning (a generated archive, not real mail). Three low findings of the last check, N1 to N3, are
    fixed (a ß/ss twin only the archive holds, the note's "in this archive" count, ß/ss in the
    naming of a lemma); the suite ended `5855 passed, 31 skipped, 4 xfailed`. The last check's low and nit
    findings are closed too: a typed ß word takes forms only from the lines of its own lemma spelling
    (W1), and its note says the index folds "accents, umlauts and ß" (W3); a later check
    extended that to a ß word that also carries an umlaut (W4), a capital ẞ (W5), and the naming of its
    forms by the spelling their own line writes (W6).
143. [`142-a-speech-model-can-be-named-by-repository-and-file.md`](142-a-speech-model-can-be-named-by-repository-and-file.md) —
    the owner's "Ja, `hf:...` bauen" of 25 November 2026, a change to the speech settings of
    [feature 42](../features/42-voice-messages-and-every-sentence-findable.md).
    `extraction.asr_model`, `extraction.asr_vad_model` and `--asr-model` take `hf:ORG/NAME/FILE` beside
    a path: the file of that repository as it lies in the local Hugging Face cache at revision `main`
    (`refs/main`, then `snapshots/<commit>/FILE`), never a snapshot id in the config. Cache root from
    `HF_HUB_CACHE`, `HUGGINGFACE_HUB_CACHE`, `HF_HOME`, `XDG_CACHE_HOME`, then `~/.cache`. Nothing is
    downloaded and `huggingface_hub` is not imported: a reference not in the cache is a counted failure
    with a fixed reason that names `hf download ORG/NAME FILE` for the operator to run. No fallback to
    another snapshot, no revision syntax, no new field in the transcript record; every part is checked
    against `..`, absolute and backslash parts, control characters, `--` in the organisation or name and
    a symlink out of the cache, and nothing raises. `diag` says so without a path. Reviewed twice (F1 to
    F9, R1 to R6): the fix round separated "not cached" from "no file at revision main", closed a
    `--` alias and control characters in a reason, and added a suite-level guard so no test reads the
    developer's real cache. Two limits are recorded and left alone (Unicode separators and bidi
    characters still reach a reason; a symlinked repository directory gets the "not in the cache"
    reason). Not checked: a real `hf download` (the network refused it), the owner's Mac, the real-engine
    test with an `hf:` value, Windows. Three questions are the owner's (commit in the row, a snapshot
    fallback, a symlinked repository directory).
144. [`143-the-default-answer-was-smaller-than-the-longest-real-one.md`](143-the-default-answer-was-smaller-than-the-longest-real-one.md) — Wave 143,
    [bug 99](../bugs/config-cli.md) fixed from the owner's archive run (3,617 calls, p95 1,509
    tokens, largest successful answer 5,716, two over 6,144 that completed at about 6,900 once
    given room): the built-in `llm.num_predict` and `analysis.response_reserve_tokens` are both
    8192, up from 4096 and 1024. `num_ctx` stays 16384, so a chunk holds less document. An archive
    that relies on the defaults counts every analysis as changed-prompt; one that sets both
    explicitly, the owner's, does not.
145. [`144-the-blobs-were-not-where-the-source-said.md`](144-the-blobs-were-not-where-the-source-said.md) — Wave 144,
     found by the owner's first real `hf download` (26 November 2026): the tool wrote the model's
     blob to `<cache>/blobs/<two hex>/<sha256>`, a store the whole cache shares, where wave 142 had
     read `<repository>/blobs/` in the library's source, so its path-safety rule refused a file the
     tool itself had placed. `hub_cache.locate` now accepts the repository's `blobs/` and
     `snapshots/` and the cache's shared `blobs/`, and nothing else. The opt-in speech check names
     the failing step of the lookup in its skip line, which is what found this. Not yet seen: the
     check passing with an `hf:` model.
146. [`145-a-date-in-a-file-name-was-counted-as-copies.md`](145-a-date-in-a-file-name-was-counted-as-copies.md) — Wave 145,
     [bug 144](../bugs/analysis.md), found by the owner's first `corpus report` on a real archive
     (26 November 2026): the leftovers scan of wave 116 built every name `stem_2 … stem_<N-1>` for a
     file ending in `_<N>`, so `Rechnung_20240115.pdf` made a list of about 20 million strings and
     the command grew past 25 GB. `_earlier_names` looks only at the folder's own files; results are
     the same for every case the old code could finish. The pattern for a numbered name is
     unchanged.
147. [`146-other-is-allowed-to-be-common.md`](146-other-is-allowed-to-be-common.md) — Wave 146,
     [bug 39](../bugs/analysis.md), the owner's decision of 26 November 2026 after the full archive
     re-run: mail events are 23.6% `other` and 10.3% `statement` (6,295 events; August's partial run
     had 10.3% and 47%), the designed result of the 17 August definitions. About 9 to 15% of the top
     25 `other` subtypes are records a listed kind fits; the rest are occurrences and the
     correspondence itself. The goal becomes "`other` holds no record a listed kind fits", the bug is
     closed by decision, and no prompt changes. A ninth kind for an occurrence (B) and no event for the
     correspondence itself (C) are queued in the batch table of `DECISIONS.md`.
148. [`147-the-payment-check-passed-and-found-a-second-question.md`](147-the-payment-check-passed-and-found-a-second-question.md)
     — Wave 147, [bug 119](../bugs/index-and-chat.md) fixed and [bug 145](../bugs/index-and-chat.md)
     filed, by the owner's decisions of 26 November 2026 after the check on the archive re-run: 132
     of 545 payments are `paid` and never listed, and 13 candidate "received" quotes among the rest
     are all rightly `due`; invoices paid outside the archive stay listed by the decision of 9
     November. The same query showed one payment quote in several units, so a payment quoted in
     replies may be listed once per message; the index already marks a quoted copy of a record
     (`duplicate_of`), so bug 145 is about what that rule misses, and it is not yet measured. No code
     changed.
149. [`148-the-repeat-was-an-attachment-not-a-reply.md`](148-the-repeat-was-an-attachment-not-a-reply.md)
     — Wave 148, [bug 145](../bugs/index-and-chat.md), measured and decided by the owner on 26
     November 2026: of 81 repeated payment records, 57 come from an attachment present in several
     messages, 16 from the same own text, 6 from forwards and 1 from a quoted reply; 27 of the 33
     repeated quotes are different payments sharing a wording. The bug is retitled for the real
     mechanism, kept open and lowered to Low; the fix queued is a digest of an attachment's bytes in
     the index, and merging by quote text is rejected. No code changed.

## See also

[`docs/bugs/README.md`](../bugs/README.md) for audit findings against the
code these waves produced, and
[`docs/features/README.md`](../features/README.md) for design ideas.
[`docs/REFACTORING.md`](../REFACTORING.md) remains the map of the
package-layout pass ([wave 22](22-packages-at-the-top.md)). Open
decisions and the work queue are in [`docs/DECISIONS.md`](../DECISIONS.md).

