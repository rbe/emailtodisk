# The default answer was smaller than the longest real one

Wave 131: [bug 99](../bugs/config-cli.md) fixed from the owner's archive run, by raising the
built-in `llm.num_predict` from 4096 and `analysis.response_reserve_tokens` from 1024, both to
8192. Part of the development log split described in [`docs/waves/README.md`](README.md).

---

[Wave 110](110-the-tracker-said-open-and-meant-filed-here.md) filed bug 99: with no `config.json`,
`corpus budget` failed `schema fits num_predict` and `context reserves room for the answer`. It was
left open on purpose, because the right numbers are a measurement, and
[wave 117](117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md) built the
instrument that would take it: step 7 of [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) prints
the count, maximum and p95 of the answer sizes from the archive run's own `summarize` log. The
bench's own figures on short synthetic mail were only a floor (max 812 tokens,
[wave 122](122-the-model-read-the-direction-backwards.md)).

## The measurement

The owner's archive run, model `gemma-4-26b-a4b-it-8bit` on omlx, `num_ctx` 16384,
`num_predict` and `response_reserve_tokens` both 6144. Counts only; no message content left the
log.

| | |
|---|---|
| model calls | 3,617 |
| p95 | 1,509 tokens |
| largest successful answer | 5,716 tokens |
| answers over 3,072 / 4,096 / 5,120 / 6,144 | 24 / 7 / 3 / 2 |

The two answers over 6,144 both failed with `finish_reason='length'`. They were retried with
`--num-ctx 24k --num-predict 12k --timeout 900` and `response_reserve_tokens` 12288, and both
completed, at 6,995 and 6,899 tokens, each the second of two chunks, at about 37 tokens per second
and about 190 s a chunk. So they were real long answers, not a model repeating itself, and a cap
sized to the 95th percentile, or to the largest answer that happened to succeed, would have cut
them off. `corpus budget` on the same archive now estimates a full schema at about 6,005 tokens
(an event about 140, an action item about 79, measured from 918 stored records), which is still
below the real 6,995.

## What changed

- **`llm.num_predict` 4096 to 8192 and `analysis.response_reserve_tokens` 1024 to 8192**, the
  built-in defaults in `src/email_to_disk/settings.py` (and the defaults table they appear in).
  8192 covers the largest observed answer with about 17% headroom. Both of `budget`'s failing
  checks pass at 8192 and 8192. The owner decided this on 23 November.
- **Bug 99** is Fixed; its entry keeps its history and gains the measurement.
  [`DECISIONS.md` → Next](../DECISIONS.md#next) item 9 no longer queues it.
- [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) step 7 says what the new defaults are and what
  changing them costs an existing archive.
- [Feature 27](../features/27-budget-do-the-numbers-agree.md) gains a note that its first finding
  was closed by the defaults, not only by the check.

## What it cost

- **Every analysis of an archive that relies on the defaults counts as changed.** `num_predict`,
  `response_reserve_tokens` and `num_ctx` are digested into `prompt_id`
  (`analysis/prompts.py`, `_QUESTION_SETTINGS`), so such an archive sees every analysis as redone
  under a changed prompt on the next `summarize --redo-changed-prompt`. An archive whose
  `config.json` sets both explicitly, the owner's, is unaffected. Changing either value in one's own
  config has the same effect.
- **Longer messages take more calls.** The response reserve comes out of the chunk: at `num_ctx`
  16384 a chunk holds about 6,000 document tokens instead of about 13,000.

## What it deliberately left alone

- **`num_ctx` stays 16384.** Raising it to 24576 would have kept the chunks large, and was
  rejected as a default because of memory on a 16 GB machine. It remains a per-machine setting.
- **`timeout` stays 600.** The two retried answers took about 190 s a chunk at 37 tokens per
  second; `budget`'s `timeout covers num_predict` check is the one that says when a slower machine
  needs more.
- **The owner's own config** (6144 and 6144) is not changed, and its fingerprints stay. Its two
  failures at 6144 are the reason for the new defaults, not an instruction to edit that file.
- **The estimate in `budget`** (about 6,005 tokens for a full schema against 6,995 seen) is not
  raised to match. It is an estimate from stored records; the real answers are the measurement.
- **No re-run was triggered.** Whether an archive redoes its analyses under the new defaults is the
  owner's decision, step 7.
