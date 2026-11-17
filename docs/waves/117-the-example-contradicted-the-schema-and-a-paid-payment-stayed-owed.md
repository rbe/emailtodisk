# The example contradicted the schema, and a paid payment stayed owed

Wave 117: module 9 of the owner's 9 November queue, the prompt batch. **Built, awaiting
measurement:** the suite passes (4856 passed, 30 skipped, 4 xfailed), but no model has run on any
of it, so what the model does with the new prompt is unmeasured until the owner's run
([the measurement](#the-measurement)). Nothing in it claims an extraction improved. Part of the
development log split described in [`docs/waves/README.md`](README.md).

It builds [bug 105](../bugs/analysis.md) (review RV2) and, in code, [bug 106](../bugs/analysis.md)
(RV4's model half) and [bug 119](../bugs/index-and-chat.md) (RQ6), and RQ2's third source of an
outcome ([wave 114](114-a-refusal-was-counted-as-an-answer.md) left it for this batch). The audit
banner says which findings it closes ([`AUDIT-2026-09-28.md`](../AUDIT-2026-09-28.md)).

---

## What was true before

- **The prompt's example was not the schema's shape.** `<output_format>` showed a flat `quote`,
  `due_date`, no `actors`, no `confidence`, and said "Output ONLY the keys shown". Where constrained
  decoding is off, a model that obeyed the prompt wrote records the parser had to rescue
  (bug 105). Nothing told the model what `actors` meant, or what a document's participant roles
  were.
- **A reply's quoted history was inside the extraction region.** The index already attributed such
  a record to its own author and hid a copy whose original is in the archive
  ([wave 95](95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)), but the model
  was still asked to extract from it (bug 106).
- **A payment did not say which way the money went or whether it had moved.** Every payment is an
  obligation, so "your payment has arrived" was listed as unanswered (bug 119). A `decision`
  did not say yes or no, so a refusal inside a reply edge was reported as `refused` only if `relate`
  was asked.
- **The instruments could not see any of this.** The fact corpus had no payment of either
  direction, no decision, no reply whose original is in the corpus, and its expectation rule was
  written twice, once in the fact tests and once in the bench.

## What changed

### 9A: the prompt and the schema

- `prompts/structured_system.md`: the output example is the schema's own shape, `source: {file,
  quote}`, `due`, `actors`, `confidence`, participants with a `role`. A test compares the
  example's keys with the grammar's, so they cannot drift apart again.
- Three new `Event` fields, required in the grammar and after `kind` in emission order:
  `payment_direction` (`to_sender`, `from_sender`, `unstated`), `payment_state` (`due`, `paid`,
  `unstated`) and `decision_outcome` (`accepted`, `refused`, `unstated`). `Event.__post_init__`
  makes each `unstated` on a kind it does not belong to, and also when a correction changes the
  kind. An analysis stored before the fields reads as `unstated` (`serde`), and the storage schema
  does not require them.
- **Direction is read from the message's sender**, the owner's decision of 17 November on RQ6
  ("direction and state"): `to_sender` when the money goes to whom the document is from,
  `from_sender` when it comes from them. The owner's side is worked out later, in the index.
- `actors` are defined as the people a record is about, never who wrote it. A document's
  participant roles are stated: sender is whom it is from, recipient to whom it is addressed,
  mentioned whom it is about.
- `render` shows a stated outcome beside the kind, for instance `(paid, to sender)` or
  `(refused)`. `TOKENS_PER_EVENT` is now 113 plus `TOKENS_PER_EVENT_OUTCOMES`, 24, so 137: an
  estimate for three keys that are mostly `unstated`, to be revisited from stored data.
- The prompt edit changes `prompt_id`, so every stored analysis is stale for
  `summarize --redo-changed-prompt`.

### 9B: quoted history as context (bug 106, RV4)

`pipeline.model_input(ctx, analyzer, originals)` is the one function that decides what the model
is asked about, for the structured analyzer only. A reply's quoted block whose original is in the
archive moves into the reference-only context block a chat's previous burst uses
(`quoted_readings.archived_quotes_as_context`, `context_block.with_context`). "In the archive" is
the index's own thread walk, `index.record_roles.thread_ancestors`, now public. The whole quoted
text must be in the original's own text, below its header, so an edited quote stays extractable. A
block whose original is absent stays extractable, because it is the only copy, and a forward is
never lifted. `message_body.txt` is unchanged and verification reads the unit as loaded, so a
record the model takes from the block anyway still verifies. `_analyze_one`, `explain` and the
instruments all call `model_input`. This is [feature 40](../features/40-who-said-it-and-when.md)'s
decision 2, applied before the model as well as after.

### 9C: the index reads the stated fields (bug 119, RQ6, RQ2)

`INDEX_VERSION` 14 to 15. `all_events` gains `payment_direction`, `payment_state`,
`decision_outcome` and `owner_side` (`index/stated.py`).

- **`reported-paid`:** a payment stated as paid closes itself, outcome `fulfilled`, with no
  relation row. It stays an obligation and is counted, neither tier looks for its answer, and
  `--unanswered` does not list it.
- **"You owe" / "owed to you":** `owner_side` is `payer` or `payee` where the direction is stated
  and the owner's addresses place them on one side, as tier 2 drops them. `query --unanswered` and
  the workshop's Query page say it.
- **A refusing `decision`** is RQ2's third source of a refusal. The precedence is the owner's
  note, then `relate`'s verdict, then this field, then the answering record's kind.
- **`actors` are `about`:** each event's `actors` gives an `about` row with evidence `actors`
  (feature 40, decision 5), only for analyses made by the current prompt, because before this
  wave nothing told the model what the field meant. `index` prints "N unit(s) were analysed by an
  older prompt: their actors are not read as whom a record is about until `summarize
  --redo-changed-prompt`."

### Review fixes found before this was written

- Every rebuild of the index now goes through `index.build.build_index_for(settings, storage=None,
  *, destination=None)`: `index`, `nest`, `reorganize`, `refile` and the workshop. Before, `nest`,
  `reorganize`, `refile` and `serve` rebuilt without the owner's addresses, so tier 2 and the owner
  labels were silently lost until the next plain `index`. The test is
  `tests/test_m9_review_actors_and_rebuilds.py`.
- `actors` are read as `about` only for analyses made by the current prompt, as above.

### 9D: the instruments

- **Nine fixture groups in ten messages:** `fee_received`, `invoice_due`,
  `deposit_refund_promised`, `refund_sent`, `decision_refused`, `decision_accepted`,
  `quoted_original_in_archive`, `quoted_original_absent`, `document_mentioned_person`. The
  twelve older groups are byte-pinned (`SHARED_WITH_MAIN`), so a before and after survives; never
  edit them. The corpus is about 22 analysed units. [Feature 23](../features/23-fixtures-covering-every-fact.md)
  says why each exists.
- **One expectation rule,** `expectations.observe` and `expectations.problems`, used by the fact
  tests and the bench; before there were two copies. A new field absent from a record or a package
  fails rather than skips.
- **`scripts/bench_prompt.py`:**
  - `--src DIR` measures another checkout's `src/` with this corpus and script: the recommended
    route for two arms.
  - Per-call `responses` (max, p95, median, truncated, tokens per second) for
    [bug 99](../bugs/config-cli.md).
  - A diff that separates the shared fixtures from the new ones by input fingerprints, and
    prints the distribution over each.
  - `--relate fixtures|FILE` measures `relate`'s adjudicator alone; the twelve pairs with known
    verdicts are in `tests/fixtures/relations.py`, six that answer and six that do not.
  - `--dump-reply-edges ARCHIVE --limit N` writes an archive's reply-edge pairs from the index,
    read-only.
  - An automatic diff against the newest record of the same mode and source.
- **"Decision 29" never existed as an instrument.** [`DECISIONS.md`](../DECISIONS.md) item 9 named
  a "reply-edge calibration (decision 29)" and `index/relations.py` points at "decision 29", but it was
  [feature 17](../features/17-query-and-navigation-ui.md)'s ad-hoc probe of twenty tier-1 pairs, all
  of which the adjudicator rejected. `--dump-reply-edges` with `--relate FILE` is the instrument now.
  Tier 1 is a header edge paired by kind, not ground truth: it measures how often the adjudicator
  agrees, never recall. Recall comes from the six known positives. With 100 pairs, a rise from about
  0 of 20 to about 5 of 100 is significant at about 0.03 (Fisher).

## Decided (17 November, the owner)

- **The owner runs the measurement,** from the command list below, on the Mac, in one Ollama
  session, and hands back the output ("I run commands you give"). The batch was built and pushed
  from a cloud session with no model.
- **RQ6: direction and state.** A payment records whether the money goes to or from the message's
  sender, and whether it is due or paid, either may be unstated; the index closes a paid payment
  by itself and says "you owe" or "owed to you" (earlier, 9 November: every payment stays an
  obligation).
- **Feature 38's `reported_speaker` is not in this batch.**

## The measurement

None of the changes above has been run against a model. This is what the owner runs. It is the
list as given, to be run in order from the top.

```bash
# 0. Paths - adjust
cd ~/emailtodisk
ARCHIVE="$HOME/path/to/your/archive"        # the archive config.json points at

# 1. Get the branch
git status --short                           # must be empty; commit or stash local edits first
git fetch origin
git checkout feature/loving-curie-r2bmre
git pull --ff-only
uv sync
uv run pytest -q                             # hermetic, ~2 min; must be green before spending inference
mkdir -p .bench

# 2. Before trees (no checkout switching mid-session)
git worktree add ../etd-before-m9 f40ddd0        # main before module 9: the extraction "before"
git worktree add ../etd-before-relate 534f9ed    # parent of wave 114: the relate "before"

# 3. Budget and defaults (bug 99); one short model call
uv run corpus budget 2>&1 | tee .bench/budget-m9.txt

# 4. Extraction bench, both arms, same Ollama session
uv run python scripts/bench_prompt.py --src ../etd-before-m9/src --label before-m9
uv run python scripts/bench_prompt.py --label after-m9         # diffs against before-m9 itself
uv run python scripts/bench_prompt.py --compare before-m9 after-m9 > .bench/diff-m9.txt

# 5. Fact tests (after only: the before code cannot produce the new fields)
uv run pytest -q -m extraction_facts --run-model 2>&1 | tee .bench/facts-after-m9.txt

# 6. relate: the adjudicator alone, fixed pairs with known verdicts
uv run python scripts/bench_prompt.py --src ../etd-before-relate/src --relate fixtures --label relate-before-114
uv run python scripts/bench_prompt.py --relate fixtures --label relate-after-m9

# 7. relate: reply-edge calibration on your archive (reads the index only; no relations.json written)
uv run python scripts/bench_prompt.py --dump-reply-edges "$ARCHIVE" --limit 100 --label archive
#    if it says there is no index:  uv run corpus index --archive-dir "$ARCHIVE"   (free; rewrites .index.sqlite3 only) and repeat
uv run python scripts/bench_prompt.py --src ../etd-before-relate/src --relate .bench/reply-edges-archive.json --label edges-before-114
uv run python scripts/bench_prompt.py --relate .bench/reply-edges-archive.json --label edges-after-m9

# 8. Relation fixture tests, before and after (whole chain; extraction differs too)
[ -f config.json ] && cp config.json ../etd-before-relate/
(cd ../etd-before-relate && uv run pytest -q -m relation_facts --run-model) 2>&1 | tee .bench/relations-before-114.txt
uv run pytest -q -m relation_facts --run-model 2>&1 | tee .bench/relations-after-m9.txt

# 9. Clean up
git worktree remove ../etd-before-m9
git worktree remove --force ../etd-before-relate   # --force: the copied config.json
```

About 55 to 75 minutes of inference in all: 22 units per extraction arm at 20 to 40 s each, and
about 6 s per adjudicated pair.

### What to paste back

- `.bench/diff-m9.txt` and after-m9's summary (synthetic data).
- The FAILED lines and their count from `.bench/facts-after-m9.txt`.
- `.bench/budget-m9.txt`.
- The output of `uv run python scripts/bench_prompt.py --compare relate-before-114 relate-after-m9`.
- Both `relations-*.txt` summaries.
- For the archive calibration **only** the last two lines of
  `uv run python scripts/bench_prompt.py --compare edges-before-114 edges-after-m9 | tail -2`.
  The full diff lists unit paths with real subjects, and `reply-edges-archive.json` and the
  `edges-*` records hold real quotes: they stay on the Mac.

### What the numbers decide

Nothing is recorded as closed until they are back.

| result | settles |
|---|---|
| the four payment fixtures and the two decision fixtures pass in `facts-after-m9.txt` | [bug 119](../bugs/index-and-chat.md) and RQ2's third source, in the model |
| `quoted_original_in_archive` passes and `quoted_original_absent` still passes | [bug 106](../bugs/analysis.md) |
| `document_mentioned_person` passes | the document roles, feature 40 decision 3 |
| the shared-fixture block of `diff-m9.txt` | whether the new fields cost the older groups anything (one more required field can cost recall) |
| `relate` recall on the fixtures and the agreement rate on the archive pairs | whether wave 114's change to the adjudicator cost it recall, and the calibration DECISIONS item 9 asked for |
| `budget-m9.txt`, with the archive run's `summarize` log | the defaults of [bug 99](../bugs/config-cli.md) |

Then the archive run in [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) follows, once, and
[bug 39](../bugs/analysis.md) is re-measured from it.

## What it deliberately left alone

- **Feature 38's `reported_speaker`.** The owner kept it out of this batch on 17 November; one
  more required field is already the risk being measured.
- **`correct` cannot edit the three new fields.** A correction can amend a record's other fields,
  but not `payment_direction`, `payment_state` or `decision_outcome`. Whether it should is an
  open question for the owner; until then a wrong value is fixed by a re-run or a hide.
- **No `SCHEMA_VERSION` bump.** A stored analysis reads the fields as `unstated`, which is the
  true answer (the model was never asked), so there is nothing a migration would add and a bump
  would only force a re-read. The prompt change makes every analysis stale for
  `--redo-changed-prompt` anyway. The index is derived and is rebuilt, so `INDEX_VERSION` does move.
- **The bench's `measure()` keeps the last unit of a group.** For `answered_request` the bench
  checks `min_action_items=1` against the reply, where the fact test checks it against the
  request. Left as it was so earlier records stay comparable; fix it after module 9.
- **The workshop's settings-less `build_index` call.** With no settings there are no owner
  addresses and no prompt id to pass, so the workshop rebuilds as a bare `build_index`. It is the
  one such call left.
- **Bench `responses` records only the last attempt** when the fallback ladder retries inside one
  call, so a call that was cut off and retried shows the retry's size.
- **`TOKENS_PER_EVENT`'s 24 is a declared estimate,** not a measurement. It is revisited from
  stored data once a real run has written the fields.
- **The model's `actors` are not checked against the text.** They are evidence of whom a record is
  about, not verified; the `about` rows say so by their evidence, `actors`.
- **The old analyses are not re-read here.** What re-running costs, and in which order, is
  [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md), which waits on the measurement above.
