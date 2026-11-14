# The indexes kept their own copies of the log

Wave 105: the record's indexes stop retelling what the waves, the area files and the audit banners
already say. Part of the 2 November review's [N13](../AUDIT-2026-11-02.md#n13) closes. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

The write map says a settled decision lives on the page that made it, and the wave log is the one
copy of what happened. Four index pages had grown copies of both anyway, and the copies had begun
to disagree with their sources:

- `DECISIONS.md`, which opens by saying it is "not a copy of the decisions already made", carried
  43 settled rows under "Settled since this file was written", a paragraph retelling waves 50–57
  under "Raised, not yet scheduled", a row marked **Done** in that same table (#26), and the
  completed prompt batch in full. Its own "Open" line and its **Next** intro pointed at "the table
  above" for #11 and #37.
- `features/README.md` retold waves 22–80, one "landed as" per line, twice: once under **Built**
  (ending "Open decision is #11", settled on 9 November) and once as the "Current queue" of
  **Suggested sequencing**, which still named Phase 3 of the 22 August audit — a second work queue
  beside `DECISIONS.md` → Next.
- `bugs/README.md` spent about 210 of its 407 lines retelling individual entries — how 86 to 98 were
  found, why 39 is partly fixed, how 42 closed — each already on its area page and in the wave that
  closed it.
- `docs/README.md`'s rows for the three audits restated their banners' state and had drifted: the
  November row said 13 findings against the review's 14, and called N8 and N9 "filed as bugs" after
  waves 102 and 103 had closed them. Its `DECISIONS.md` row said "Open: #11, #37".

`docs/AUDIT-2026-08-22.log.md`, linked from nowhere, held the prompt that began that audit and the
session's progress messages.

## What changed

- **`DECISIONS.md`.** The settled table is gone. Each row was checked for another home: 31 already
  linked the page that settled them; of the 12 that did not, seven were already recorded elsewhere
  (feature 29 has the rename-forward argument, feature 14 incremental indexing, wave 35 the refusal
  to auto-run `index`, feature 17 tier 3's fixture, bug 53 the OCR collapse, `bench-a-change` how to
  read a diff, `README.md` the one `.bench/` root), and five gained one: `SHARED_NAME_THRESHOLD`
  stays a constant (feature 17), #11 "leave it" (feature 14), the timestamp helper and "no
  `tests/` rename" (the smaller-items list of `features/README.md`), and #37's journal design
  (module 7 of Next, which already held its decision). The dropped `statement` subtype, which lived
  only in the completed batch, is a **Decided:** paragraph on [bug 39](../bugs/analysis.md). In the
  table's place, **Where a settled number lives** maps each number that code, tests or pages cite
  (#32 alone 28 times under `src/` and `tests/`) to its page, with no decision text.
  The waves-50–57 paragraph and row #26 are gone from **Raised**, and the completed batch is three
  lines.
- **`features/README.md`.** Both retellings are a pointer to `DECISIONS.md` → Next and the wave log.
  The recommendation order of the unbuilt ideas stays, marked as history.
- **`bugs/README.md`.** The per-entry retelling is gone; the tables, the "not the whole list" note,
  the two kinds of Closed, the tally sentence `tests/test_bugs_tally.py` checks and the grep remain.
  407 lines to 194.
- **`docs/README.md`.** The audit rows say what each audit is and when to read it; one paragraph
  says the banner is the current state. The `DECISIONS.md` row no longer lists open numbers.
- **`docs/AUDIT-2026-08-22.log.md`** is deleted, as the owner asked.
- **`Makefile`**: the `testdata` comment cited `DECISIONS.md #22`, which no row carried; it points
  at `README.md`'s Development section, which states the rule.

## What it deliberately left alone

- **The rest of N13** — `README.md`'s `INDEX_VERSION` and its lists of which commands cost network
  or inference, `REFACTORING.md`'s target listing, and the pre-wave-22 module links in features 02
  and 04. Those are wrong statements, not copies; they stay on the review's banner.
- **Folding the three audit registers into `docs/bugs/`** (module 8). Large, and the tracker's
  numbering is load-bearing.
- **Code comments that cite DECISIONS numbers.** They resolve through the new lookup; rewriting them
  is the pipeline-agent's and not needed.
- **The wave log and the features' Built table.** They are the copies the others now point at.
- **The bug entries' own stories.** Only the index's retelling of them went.
