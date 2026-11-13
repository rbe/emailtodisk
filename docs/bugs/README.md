# Bugs

Findings from three independent read-only audits of the export/IO layer, the analysis/LLM
layer, and extraction/config/CLI/translator. Every finding was reproduced against synthetic
fixtures or throwaway files — nothing was run against a real mailbox. Probe scripts are under
`probe-export/`, `probe-analysis/`, `probe-extract/` in the audit scratch directory.

This directory splits that original single document into one file per pipeline area, so a
reader can find the part they need without paging through all 38 findings. Grouped by
**status** first, severity second, because "what still bites me" is the first question on a
re-run.

This document was first written while two fix agents were still mid-edit, so it originally
carried 17 entries marked "Fix in flight." Those agents have since finished, and several later
passes have moved entries again. A "Fixed" label means the reproduction was re-run against
current source and produces correct output, or — where the entry's own reproduction is not
mechanically re-runnable — that the current implementation was read and its mechanism described
here. Bug numbers are preserved from the original audits for traceability (into `docs/features/`
and elsewhere), so numbering within a section is no longer strictly sequential — status and
severity govern order, not the number.

## Areas

| area | file | Open | Partially fixed | Fixed | Closed | Total |
|---|---|---|---|---|---|---|
| Export (IMAP fetch, message parsing, attachment writing; `import-files`, `import-url`) | [`export.md`](export.md) | 0 | 0 | 21 | 0 | **21** |
| Extraction (attachment → Markdown conversion) | [`extraction.md`](extraction.md) | 0 | 0 | 11 | 0 | **11** |
| Analysis (typed fact extraction, verification, rendering) | [`analysis.md`](analysis.md) | 0 | 1 | 22 | 2 | **25** |
| LLM provider layer (Ollama, chunking, local-only gate) | [`llm.md`](llm.md) | 0 | 0 | 13 | 1 | **14** |
| Config & CLI (settings, secrets, command surface) | [`config-cli.md`](config-cli.md) | 0 | 0 | 17 | 0 | **17** |
| Translator | [`translator.md`](translator.md) | 0 | 0 | 5 | 0 | **5** |
| Index & chat acquisition (the derived index, the chat importer) | [`index-and-chat.md`](index-and-chat.md) | 0 | 0 | 7 | 0 | **7** |

## Summary

| | Critical | High | Medium | Low | Total |
|---|---|---|---|---|---|
| **Open** | 0 | 0 | 0 | 0 | **0** |
| **Partially fixed** | 0 | 0 | 1 | 0 | **1** |
| **Fixed** | 10 | 32 | 44 | 10 | **96** |
| **Closed, not observed** | 0 | 0 | 1 | 0 | **1** |
| **Closed by decision** | 0 | 0 | 2 | 0 | **2** |
| **Total** | 10 | 32 | 48 | 10 | **100** |

**This tracker is not the whole list.** Three dated registers hold findings not yet folded in:
[the 22 August audit](../AUDIT-2026-08-22.md), [the 28 September review](../AUDIT-2026-09-28.md)
and [the 2 November review](../AUDIT-2026-11-02.md). Each one's status banner is kept current
and lists what is closed, by which wave, and what is still open. Folding them is queued in
[`DECISIONS.md` → Next](../DECISIONS.md#next). Until then, "0 open" in an area above means
"none filed here", not "none known". [86](index-and-chat.md) is the first entry filed from
the review's follow-up work, and closed as
[wave 88](../waves/88-a-re-import-copied-the-history-it-meant-to-correct.md).
[87](analysis.md) was found and fixed together while checking the owner's run order: a translation
made `--redo-changed-sources` re-analyse its unit. It closed as
[wave 90](../waves/90-a-translation-made-its-unit-look-changed.md).
[88](export.md) was found while answering whether `import-imap` should always nest: three config
edits moved a mail stream past the refusal meant to stop that. It closed as
[wave 92](../waves/92-every-stream-gets-its-own-directory-from-the-start.md).
[89](llm.md) came from an owner's report that `budget --model` never measured: the probe
dropped the reason it failed and printed a guess.
[90](extraction.md) and [91](analysis.md) were found while building
[feature 40](../features/40-who-said-it-and-when.md)
([wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)) and
were filed rather than fixed there; both pre-date that work: the
OpenDocument converter glued a note into the paragraph that anchors it and repeated it, and a
verbatim quote that wraps across two `>` lines of quoted history verified only as a near miss.
Both closed as
[wave 104](../waves/104-the-text-the-model-read-was-not-the-text-that-was-there.md), with
[99](extraction.md) and [100](analysis.md), found on the way: text a tracked change had deleted
was read as body text, and a context marker's words inside a chat message moved the block the
model may not extract from.
[92](analysis.md) was found in the same work and fixed in it: `unit_summary.md` escaped a
participant's address and wrote the brackets around it bare, so an address could open an HTML
tag. It pre-dates the work by two months.
[93](index-and-chat.md) was found while reviewing the archive layout: a WhatsApp and a Telegram
chat both called "Anna" were one conversation to `import-chat`, which keyed its own past by name.
Nothing was written, but neither could be refreshed. It closed as
[wave 100](../waves/100-two-chats-called-anna-were-one-conversation-to-the-importer.md).
[94](llm.md), [95](export.md) and [96](export.md) were filed from
[the 2 November review](../AUDIT-2026-11-02.md) in
[wave 101](../waves/101-the-instructions-disagreed-about-what-an-agent-may-run.md), open: `relate`
and `translate` take `--remote` and record nowhere that they used it (the owner decided to
record it), and `import-files` imports the inside of a hidden directory and follows a symlink out
of the folder it was given. The last two are the 22 August audit's A7-chat and A8-chat, which no
page had tracked. Both closed as
[wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md), with
[97](export.md) and [98](export.md), found on the way: `load_unit` raised on a directory named
like a Markdown file, and one unreadable link aborted an `import-url`. 94 closed as
[wave 103](../waves/103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md).

[54](analysis.md) is now fixed: the extraction schema bounded how many records could come back
and not how long any of them could be, so constrained decoding could not stop a model repeating
itself inside one string. [52](extraction.md) closed as wave 31 — retired rather than
repaired; its unique fields moved to `.sidecars.json`. [58](llm.md) is the hop the hostname
check could not see: `urllib.request.urlopen` honoured `HTTP_PROXY` and followed a 302 off the
machine. The factory's verdict was loopback; the POST still left. Closed as
[wave 36](../waves/36-the-gate-checked-the-name-not-the-hop.md). [59](llm.md) and
[60](llm.md) are the accidental asymmetries the Ollama/oMLX inventory found:
a non-zero `top_k` that only one backend heard, and a rejected schema Ollama
re-probed on every chunk. Closed as
[wave 37](../waves/37-the-backends-differed-in-more-places-than-the-table.md).
One entry is Partially fixed: the `kind`
vocabulary's catch-all is closed as a *mechanism* ([39](analysis.md), [42](analysis.md)) but
its numbers still come from a corpus of seven synthetic messages.

[Bug 49](llm.md) closed on the owner's own run and was **raised** to High on the way, because the
run showed the entry had understated it. It reads as a recall trade between two fixtures; on a real
archive `enable_thinking` was defeating xgrammar outright, so the run had no constrained decoding
at all — two responses came back as bare arrays and one spent its whole token budget without
finishing, at roughly eight minutes each.

[Bug 42](analysis.md) closed on measurement, and the useful part is how. Three attempts failed
first, all of them putting the rule in the kind that should *lose* — appending an exclusion to
`deadline`, then reordering `deadline`. What worked was stating it in the kind that should win
("a request stays a request when it names a date"), which is exactly where `payment`'s earlier fix
had put it. The last piece was not the vocabulary at all: the request had become an *action item*,
and "record distinct facts once" was reading as permission to skip the event.

[Bug 39](analysis.md) is **Partially fixed** rather than Fixed, deliberately. Its mechanism is
closed and measured, but its numbers — `other` at 10.3%, `statement` at 47% — came from 222 real
messages, and the fact corpus is seven synthetic ones. Calling that fixed would repeat the exact
error the entry exists to record: the 40-message experiment whose sample size was never justified.
`report` settles it after the next run.

[Bug 39](analysis.md) is new, and is [entry 38](analysis.md)'s sequel rather than its return: the
vocabulary's catch-all *moved* instead of closing. `other` measures 10.3% over 222 messages
against the 2.6% a 40-message experiment predicted, and `statement` has inherited the role at 47%
of all events. The `subtype` values show the mechanism — the model reaches for `other` plus a
descriptive label where a listed `kind` already fits. Worth reading for what it says about the
entry-38 experiment: its sample size was never justified, and it appears to have been too small
to see a 10% effect.

[Bugs 40 and 41](llm.md) are the newest, both from one server log on qwen3.5:9b, and both are the
same class of mistake: **we let the model's defaults decide things we thought we controlled.**
Bug 40 is the severe one — Ollama routes a thinking model's chain-of-thought into a separate
`thinking` field, `_post` reads only `response`, and qwen3.5 thinks by default, so a call could
spend all 4096 tokens reasoning and return an empty string. The failure then climbed the fallback
ladder, spending roughly seven minutes on one short email. Bug 41 is the quieter one: `options`
never set the repetition penalties, so qwen3.5's `presence_penalty = 1.5` applied to
grammar-constrained JSON, where repeated keys and closing braces are the format rather than a
flaw. Bug 41's effect on output quality is **unmeasured** and must not be credited against
[bug 39](analysis.md) without a run.

[Bug 42](analysis.md) is the newest, and the first found by a *fixture* rather than by a
production run — the extraction-fact corpus of [feature 23](../features/23-fixtures-covering-every-fact.md)
failed three expectations the first time it was run. Its `payment` half is already closed: a
`--explain` trace caught the model paraphrasing that definition aloud as "money
transferred/demanded", dropping the clauses naming an invoice and a due date, so the definition was
reordered to put the concrete nouns first (`1d2f6b7`). The dropped record is closed too, and not
by the grammar fix everyone expected - see below. What remains is two classification disputes — see the entry, which separates them by how clear each one is.

**Two process notes attach to it, and both cost more than the bug.** The first re-measurement was
taken with `temperature: 0.1` in `config.json` against a documented default of `0.0`, whose own
comment says any non-zero temperature loses the property that a diff between two runs means the
data or the code changed. A fixture appeared to regress, which would have been a reasonable
argument for reverting a fix that works; at temperature 0 it passes. The second is that the
dropped record was blamed on the grammar for a day, because the `--explain` trace differs from a
production run in *two* ways — grammar and thinking — and only one was varied. Holding the grammar
constant and varying thinking gave 1 event against 3, so the cause was `enable_thinking: false` —
a setting added correctly days earlier, when oMLX accepted a schema without applying it, and never
re-tested once xgrammar was repaired.

[Bug 8](export.md) (raw 8-bit bytes in a `filename` parameter becoming U+FFFD) was the last of the
two entries above it to close, and the tables above already reflect it. Worth recording *how*, because the entry's own suggested fix was one of
two options and the other one was impossible: U+FFFD is a lossy substitution, so the "re-encode
via `latin-1`/`surrogateescape`" fallback the entry offered had nothing left to work from.
Parsing with `email.policy.default` was the only route, and it was checked against the malformed
shapes this pipeline must survive before being adopted, so that a stricter parser could not
become a new way to lose a message.

[Bug 46](analysis.md) closed last, and is the only entry here **no run could have produced**:
`prompt_hash` covered the prompt text but not `EXTRACTION_JSON_SCHEMA`, so a schema edit asked the
model a different question while leaving every stored hash identical and `--redo-changed-prompt`
with nothing to offer. Its symptom is a re-run that does not happen. It was found by auditing
[feature 7](../features/07-externalise-prompts-and-templates.md)'s specification — which named the
JSON schema explicitly — against what shipped. `prompt_id` now digests both halves; the fix cost
one forced re-analysis of the archive, because every hash written before it mismatches.

Two entries above carried a `**Severity:**` line with no `**Status:**` at all, which is why the
count check in `db98403`'s message under-reported Open by two. Both now say `Open` explicitly, so
the seven per-file headers and the tables above can be verified mechanically rather than by eye —
which is what got them wrong twice.

**"Closed" is not "Fixed," and there are two kinds of it.** Both mean the entry is finished
without its reported behaviour having been repaired, and they are kept apart because they say
different things about what a future reader should do:

- **Closed, not observed** — a filed risk refuted by measurement, with **no code change**. The
  mechanism is still present; it does not occur at a rate that matters against real data. What
  would have to be redone if the model, prompt or schema changes is the *measurement*, not a fix,
  because there was none. One entry: [entry 36](analysis.md), the German-date risk.
- **Closed by decision** — the entry's recommended fix was considered on the merits and refused,
  with the reasoning recorded in the code at the point where a future reader would look for it.
  Two entries. [Entry 31](llm.md) is the stronger case: its recommendation was *implemented*,
  measured in production, found to make a single slow message cost two hours, and withdrawn — the
  entry now records the opposite advice. [Entry 30](analysis.md) is the quieter one: `confidence`
  was deliberately not added to `ActionItem`, because it is the model's opinion of its own output
  where `overlap` is a measurement, and `overlap` is on both record types already.

The distinction earns its keep in exactly the case entry 31 is: an Open entry is an instruction to
a future reader, and leaving that one Open would have been an instruction to reintroduce a
two-hour stall.

Two new entries (36, 37) were opened after the original three audits: a risk the entry-33 fix
itself created, and a `schema.py` inconsistency the entry-32/33 fix deliberately left unresolved
outside `render.py`. Entry 38 came later still, from production measurement rather than a probe.
Their numbers are not "preserved from" those audits the way 1-35 are — they continue the same
numbering sequence for traceability going forward.

**Since then, one completed run over the owner's real data (419 analysed messages, 1025 extracted
events) moved two entries.** [Entry 36](analysis.md) is **Closed, not observed**: it predicted
that German `dd.mm.yyyy` dates would hollow out the timeline, and the run measured 1014 of 1025
dates as parseable ISO, 1 unparseable and 10 missing. Nothing was changed to achieve that — see
the status note under the summary table. [Entry 38](analysis.md) was opened **High**: 921
of those 1025 events (90%) were classified `other` and `statement` was never emitted once, because
the JSON schema exposed `kind` as a bare enum with no per-value descriptions and the only prompt
instruction about the vocabulary explained `other` and nothing else. It was the first entry filed
from production measurement rather than from a probe script.

**Since then, entry 38 moved to Fixed.** A controlled single-month experiment (40 messages, same
model and corpus before/after) measured the effect of giving the model per-value definitions for
the vocabulary: `other` fell from 84% to 2.6% of events, and `statement` — previously never
emitted — became the second most common kind. Two predictions made in advance were wrong (event
count rose rather than fell; verification rate fell rather than held flat), which is recorded in
the entry rather than smoothed over. See [`analysis.md`](analysis.md) for the full before/after
table.

**Since then, seven further passes closed everything except [bug 7](export.md).** In
order: the translator rewrite and the first `<pre>` fix (`75ef5fb`), which also brought the
`report` command and the OOXML container check; graded verification and schema 3 (`8e8f351`);
the bounded-generation and timeout revert that came out of a production stall (`a6ce709`,
[entry 31](llm.md)); PDF comments, typed amounts and schema 4 (`b3015db`); the atomic-write and
silent-loss batch (`4f6cf12`, bugs 9, 11, 12, 14, 15); the precision derivation (`7050224`,
bugs 37 and 30); and the message-parsing policy switch (`adb57ec`, bug 8). (The list said "six"
while naming seven; corrected here rather than in the list.) The arc through the
middle of that list, including the stall and what it cost, is written up in
[wave 12](../waves/12-graded-verification-and-the-schema-4-batch.md), and the tail of it —
`4f6cf12` through `adb57ec` and what came after — in
[wave 13](../waves/13-closing-the-tracker-and-the-absence-join.md).

**Five later commits closed no entry here, which is worth stating so nobody looks for them.**
`ff018cc` (`reverify` picks up the precision repair, so an existing archive is fixed with no model
call) belongs to bug 37's arc but adds no closure of its own. `c25c0da` (generating `config.json`
from the defaults) and `918a20b` (wiring `--only` to `convert`) closed items from
[`docs/features/README.md`](../features/README.md)'s smaller-items list, not numbered entries —
`918a20b` is the more interesting of the two anyway for the reason it names: the flag shipped
unwired because the argparse construction was inline in `main()` and unreachable from a test.
`422ad17` and `b197c17` are features ([18](../features/18-conversation-graph-from-threading-headers.md)
and [19](../features/19-absence-queries.md)), not fixes.

The tables above are recounted mechanically from the `**Severity:**` / `**Status:**` lines in the
seven area files rather than by hand — the previous version of this paragraph claimed 38 entries
against a table showing 39, which is what hand-counting buys. Current tally: **100** entries,
**0** Open,
**1** Partially fixed ([39](analysis.md)),
**96** Fixed, **3** Closed, severity totals 10 Critical / 32 High / 48 Medium / 10 Low.
Bugs 63 and 64 are the last §7.4 cluster ([wave 40](../waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md)):
63 is the recurring "unknown written as a negative" shape in the *reader* (bug 53 was the
writer); 64 is NFC-vs-NFD lookup at the filename boundary, now closed by normalising to NFC
before any manifest key is formed.
Bugs 65 and 66 are the start of audit Phase 4 ([wave 41](../waves/41-the-password-was-filed-under-no-one.md)):
65 (High) is `migrate_plaintext_password` filing a plaintext password under Keychain account
`""` when the config used the nested shape `email-pipeline config` generates — the secret was
erased from the file and stored where the later lookup could not find it; 66 (Low) is
`EnvSecretProvider.get` ignoring `account` when `IMAP_USER` was set.
Bugs 67–70 continue Phase 4 ([wave 42](../waves/42-the-unload-returned-before-the-stop.md),
audit C4–C6/C8): 67 (Medium) is `--unload` returning before `--clear` could run, and
`--stop`/`--resume` returning before `--unload` could; 68 (Medium) is `main()` not catching `ValueError` from
`resolve()`, dumping a traceback for a bad config value; 69 (Medium) is timeout, max_retries,
and port not being parsed as integers; 70 (Low) is `_apply` dropping `"seed": null` so an
explicit null was indistinguishable from an omitted field.
Bugs 71 and 72 continue Phase 4 ([wave 43](../waves/43-a-file-of-typos-looked-like-no-file.md),
audit C7/L7): 71 (Medium) is a typo'd `config.json` key or `EMAIL_TO_DISK_*` variable
accepted in complete silence; 72 (High) is `to_analyze/` removed from the working tree
rather than moved outside the repository.
Bug 73 continues Phase 4 ([wave 44](../waves/44-the-until-excluded-the-month-it-named.md),
audit I3): `--until 2024-12` used `date <= "2024-12"`, so a day in December sorted
after the prefix and dropped out.
Bug 74 continues Phase 4 ([wave 45](../waves/45-the-skip-died-on-a-typed-overlap.md),
audit A4): `load_quietly` caught `AnalysisStoreError`, so a `TypeError` from an
ill-typed `participants[].overlap` killed the batch.
Bug 75 continues Phase 4 ([wave 46](../waves/46-a-quoted-uidvalidity-superseded-the-mailbox.md),
audit ACQ-4): a string `uidvalidity` compared unequal to the server's int, so
the export superseded the mailbox; `int()` on other fields sat outside the
JSONDecodeError guard.
Bugs 76–81 finish the Phase 4 correctness batch
([wave 47](../waves/47-the-two-spellings-were-two-messages.md)): 76 (Medium, ACQ-5)
is `dedupe` treating `<id>` and `id` as two messages; 77 (Medium, ACQ-6) is two
writers sharing one `.tmp`; 78 (Medium, ACQ-7) is a colliding Message-ID that
never named the winner; 79 (Medium, ACQ-8) is a self-cite marked dangling;
80 (Medium, L8) is the Keychain password on `argv`; 81 (Medium) is the leftover
`resolve()` callers. A9 remains a deliberate leave.

The 22 August 2026 audit's data-loss Criticals (EXT-1, A1-chat, A3, ACQ-2, EXT-4, ACQ-1, …) were
closed in code by [waves 20–21](../waves/README.md) and have not been folded into these files
yet, so they do not appear in the tally.

```bash
grep -h '^\*\*Severity:\*\*' docs/bugs/*.md | sed 's/.*Severity:\*\* \([A-Za-z]*\).*/\1/' | sort | uniq -c
```

## Recurring patterns

Two shapes of bug showed up often enough to be worth naming as a class. One is now fully closed;
the other has a single known survivor.

- **Filename-based provenance guessing. Closed for the numbered family.** `is_generated_markdown` ([bug 19](extraction.md))
  no longer misclassifies a genuine sidecar as a translation, and `translator.py`'s complete lack of
  an exclusion filter ([bugs 1 and 2](translator.md)) — the same failure pointing the other way,
  feeding the pipeline's own generated Markdown back into a model as input — is fixed too. The
  translator did not just adopt the heuristic, it stopped needing it for files it writes: every
  translation now carries a front-matter block naming the stage, the source and the language pair,
  and the filename rules are consulted only as a fallback for files written before that block
  existed. [Bug 61](translator.md) was in this class — the `summary_` prefix inversion inside
  `_looks_like_translation` — and is now closed. Extraction now records what it writes in a per-folder `.sidecars.json`
  ([feature 2](../features/02-sidecar-provenance-tracking.md)), and [wave 20](../waves/20-the-repair-paths-were-the-destructive-ones.md)
  reordered the guess so the acquisition record and the manifest precede any filename rule
  (EXT-1 / L11 / L12). What remains is the pre-manifest archive and the unproven
  `report.pdf.md` case in [Suspected](#suspected-but-unproven) — corners, not the mechanism.
  [Bug 64](extraction.md) is the NFC/NFD lookup variant: the manifest key and the `iterdir`
  result for the same file on APFS differed by Unicode decomposition form. Closed at the
  filename boundary by normalising to NFC before any key is formed.
- **Silent, uncounted loss that looks like success. One survivor.** Bugs 17, 18 and 27 on the
  export side ([`export.md`](export.md)), 21 ([`llm.md`](llm.md)) and 28
  ([`analysis.md`](analysis.md)) on the analysis side, and 3, 9 and 11
  ([`extraction.md`](extraction.md)) on the extraction side are all fixed: a forwarded message's
  content is inlined rather than dropped, an unclosed `<head>`/`<style>` no longer erases the
  whole body, a degenerate `text/plain` stub no longer suppresses a real HTML body, an unclosed
  code fence or oversized table no longer bypasses chunking, fuzzy verification no longer silently
  gives up on long documents, a renamed zip is no longer converted into a listing of its own
  filenames and recorded as a success, an attachment named `.pdf` no longer loses the suffix that
  would have dispatched it, and a broken symlink now produces a failed record instead of vanishing
  before any counter sees it. [Bug 14](analysis.md) is adjacent and also fixed — an interrupted
  write no longer leaves a truncated artifact for the next run to read back as corrupt.
  Bug 29 ([`llm.md`](llm.md)) is the survivor and is only partially closed: the one real call site
  (`analyzers/structured.py`) now raises and counts a non-dict model payload as a failure instead
  of discarding it silently, but `generate_structured`'s own interface still hands back an
  unchecked payload, so the silent-loss shape still exists at the provider boundary for any caller
  that doesn't defensively check. This was the same failure mode that let the `<meta>` regression
  return `""` for every HTML email while 285 tests stayed green. See the
  [coverage-accounting idea](../features/04-extraction-coverage-reporting.md).
- **A third shape, named late: a failure that is loud but is then multiplied.** Only one instance,
  and it cost more than most of the silent ones. [Entry 31](llm.md)'s timeout retry did not hide
  anything — it reported honestly, four times, at half an hour each. The lesson it leaves is that
  "retry the transient failure" is a remote-service reflex, and against a local model the same
  prompt on the same machine fails the same way, so a retry multiplies the cost of a failure
  instead of recovering from it.

## Suspected but unproven

Findings the audits flagged but could not reproduce deterministically. Kept separate so they
aren't mistaken for confirmed defects. Not re-investigated since they were filed; none were
reproducible to begin with. One of them is worth a second look now that the numbered entries are
essentially clear — the `report.pdf.md` case below is the last surviving *unproven* corner of
the filename-guessing pattern above. Feature 2's manifest and wave 20's records-first guard
closed the numbered family; this case was never reproduced.

- **Concurrent runs clobber `export_state.json`.** No lock file; `save_export_state` is
  last-writer-wins. Looks self-healing (dropped UIDs re-export on the next run) — no
  deterministic reproduction constructed. (`bugs-export.md`)
- **A `text/plain` body part carrying a `name=` parameter is demoted to an attachment.** No
  content loss — the text still reaches analysis, just misattributed as a document rather than
  the body — judged too marginal to file as a numbered bug. (`bugs-export.md`)
- **`merge_results` keeps only the first non-empty `gist`**, so a 20-chunk document is
  summarised by its first chunk alone. Looks deliberate rather than accidental — a design
  question, not a bug. (`bugs-analysis.md`)
- **Keychain non-`_NOT_FOUND` exit codes are treated identically to "no password stored."** A
  locked Keychain or a permission error falls through to env/prompt with no diagnostic. This is
  explicitly asserted as intended by `tests/test_secrets.py::test_other_nonzero_exit_code_yields_none`,
  so it reads as a deliberate simplification rather than an oversight — a diagnosability gap, not
  a defect. (`bugs-extract.md`)
- **An attachment literally named `report.pdf.md`** would be classified as pipeline output by
  `is_pipeline_output`'s blanket `.md`-suffix rule and silently excluded — plausible mechanism,
  no full reproduction attempted (too contrived). (`bugs-extract.md`)

## Note on source-report accuracy

`bugs-export.md`'s own header states "3 critical · 4 high · 4 medium · 3 low" (14), but the
13 individual findings in the body are tagged 3 critical / 4 high / **3** medium / 3 low —
an arithmetic slip in the report's own summary line, not in the per-finding severities used
throughout this document. `bugs-analysis.md` and `bugs-extract.md` headers match their bodies
exactly.

## Cleared

Areas the audits specifically probed and found sound, so they don't need re-checking:
IMAP resume/retry after interrupt, path traversal in attachment names, `unique_path` collision
handling, RFC 2047 decoding, the void-element class of `html_text` bug, the local-only privacy
gate's hostname check (the 31 crafted bypass attempts were that check; the hop is
[bug 58](llm.md) / [wave 36](../waves/36-the-gate-checked-the-name-not-the-hop.md)), chunking content-preservation (no lost markers
at any overlap setting), the overlap-seed packing rule
([wave 38](../waves/38-the-next-chunk-started-with-more-than-it-could-hold.md): a flush no longer
assembles overlap plus the next segment over budget; `_enforce_budget` remains the backstop),
`reduce_all` termination, JSON round-trip fidelity, rendering
determinism, and Unicode/German casefolding in verification. Full lists are in
`bugs-export.md` and `bugs-analysis.md` under "Probed and found sound" / "What I probed that
turned out fine."

The *implicit-close* class of `html_text` bug ([bug 18](export.md) — an unclosed `<head>`,
`<style>`, `<script>` or `<title>` swallowing the rest of the document) joined this list earlier,
verified general rather than case-specific.

**The *whitespace-normalisation* class in the same file ([bug 12](export.md)) now joins it too,
and it is worth recording how, because an earlier version of this section used it as the
counter-example.** It was called out then as the standing proof that this project fixes reported
instances while leaving the mechanism in place — the `<meta>`-regression pattern. It did not close
that way. The first pass gave it a class-level repair (a marked region that whitespace
normalisation is structurally unable to touch, not a special case for `<pre>`), and a second pass
closed the nested-`<pre>` defect that the first pass's own protection had turned from cosmetic into
durable. Two passes, both at the mechanism, and the second one existed because the first was
mechanical rather than narrow. That is a better outcome than the criticism predicted, and the
sequence — not just the end state — is the part worth remembering.
