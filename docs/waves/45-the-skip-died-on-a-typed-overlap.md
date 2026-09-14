# The skip died on a typed overlap

Wave 45: Phase 4 store. `load_quietly` caught `AnalysisStoreError`, so a
`TypeError` from an ill-typed field killed the batch. Part of the development
log split described in [`docs/waves/README.md`](README.md).

---

`load_quietly` is the batch-safe wrapper: one corrupt `analysis.json` must not
take down a run over thousands of messages. It caught `AnalysisStoreError`.
`load()` already turned a missing file, bad JSON, and a future schema into that
family. A typed field that could not become the dataclass was not in the family.
`participants[].overlap` as a list raised `TypeError` from a bare `float()`;
`verification.total` as a string raised `ValueError` from `int()`. Both escaped
`load_quietly`. Event overlap already went through `_as_float` and became
`UNMEASURED` instead of refusing the file, so the crash the audit named was the
participant field.

## What changed

**Bug 74 (Medium, [audit A4](../AUDIT-2026-08-22.md#a4)): `load()` turns
`TypeError` and `ValueError` from `analysis_from_dict` into
`AnalysisReadError`.** (`src/email_to_disk/analysis/store.py`)

`load_quietly` then prints and returns `None`. `load_for_update` returns
`(None, False)`, so `summarize` leaves the file (bug 23's shape: refusing to
read is not a licence to overwrite). The file on disk is unchanged.

Pinned by `test_ill_typed_overlap_is_skipped_not_crashed` and
`test_ill_typed_verification_count_is_skipped_not_crashed`.

## What it deliberately left alone

**Event overlap.** `_as_float` still defaults a bad event overlap to
`UNMEASURED` rather than refusing the file. Matching participant overlap to that
would have loaded a corrupt analysis instead of skipping it.

**`participant_from_dict` on the model path.** Still a bare `float()`. A model
that writes a list there still raises during extraction. A4 named the store
boundary.

**A9 (first gist vs modal).** Left as first-non-empty.

**ACQ-4–ACQ-8, L8,** and the other callers of `PipelineSettings.resolve()`.
Not this wave.

**Feature 35 held.** Remote models on explicit request.

**14b and feature 29 still last.**

**`docs/AUDIT-2026-08-22.md` not rewritten.**

**Phase 4 is not finished.** Remaining: ACQ-4–ACQ-8, L8, A9, and the
`resolve()` leftover callers.
