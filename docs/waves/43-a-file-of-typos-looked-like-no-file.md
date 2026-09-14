# A file of typos looked like no file

Wave 43: Phase 4 settings and layout. A misspelt key in `config.json` or
`EMAIL_TO_DISK_*` was silence; `to_analyze/` is gone from the working tree.
Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`_config_layer` copied only the keys it knew. An unknown key was dropped with
no message, so a file of nothing but typos resolved identically to a missing
file. A misspelling of `llm.model` as `llm.modle` left the default model in
place and said nothing; the run looked configured. The same hole existed for
environment variables under the `EMAIL_TO_DISK_` prefix.

The audit's other hygiene item in this pair was [L7](../AUDIT-2026-08-22.md#l7):
real correspondence under `to_analyze/`, protected only by `.gitignore`. The
owner removed the directory.

## What changed

**Bug 71 (Medium, [audit C7](../AUDIT-2026-08-22.md#c7)): unknown `config.json`
keys and unknown `EMAIL_TO_DISK_*` variables now warn, and are still
ignored.** (`src/email_to_disk/settings.py`)

`_warn_unknown_config_keys` runs after the file has parsed as a JSON object.
It names every key that is not in the resolver's own layer (plus the legacy
flat keys and `PASSWORD` / `imap.password` / `imap.accounts[].password`, which
`secrets.py` reads). Nested unknowns are dotted (`llm.modle`); an unknown field
on an extra account is indexed (`imap.accounts[0].passwd`). A known section that
is not an object gets its own warning and is ignored as before.

`_warn_unknown_env_keys` runs at the start of `_env_layer`. It names every
`EMAIL_TO_DISK_*` variable that is not in `_KNOWN_ENV_VARS`. Known names in the
same environment still apply. `EMAIL_TO_DISK_LLM_API_KEY` is treated as known
because oMLX reads it; `IMAP_PASS` is treated as known because secrets reads it.
`IMAP_*` typos outside that prefix are not scanned — that namespace is crowded
with other tools, and a false warning on someone else's `IMAP_HOST` would be
worse than the silence.

Known keys in the same file still apply. A generated template
(`email-pipeline config`) produces no warning. The pipeline does not refuse:
a typo of an unused knob must not abort a long run, and an older binary reading
a newer file should still start, with a line that the extra key was not applied.
Keys starting with `_` are not a comment convention — they warn like any other
unknown.

Pinned by `test_a_file_of_typos_warns_and_resolves_like_no_file`,
`test_unknown_nested_key_warns_and_known_keys_still_apply`,
`test_password_and_legacy_flat_keys_are_not_unknown`,
`test_generated_config_does_not_warn_about_unknown_keys`,
`test_unknown_account_key_is_named_with_its_index`,
`test_non_object_section_warns_and_is_ignored`,
`test_underscore_comment_keys_are_not_a_convention`,
`test_unknown_env_var_warns_and_known_env_vars_still_apply`,
`test_known_env_vars_including_the_api_key_do_not_warn`,
`test_unprefixed_env_typos_are_not_scanned`.

**Bug 72 (High, [audit L7](../AUDIT-2026-08-22.md#l7)): `to_analyze/` is gone
from the working tree.** (`/.gitignore`)

The audit asked to move the directory outside the repository. The owner deleted
it. Mail lives in `output_dir`. The gitignore line for the historical name
stays, so recreating `to_analyze/` cannot be committed; the export-filename
patterns and the bare-`git add` hook are unchanged.

## What it deliberately left alone

**A9 (first gist vs modal).** Not changed. `merge_results` still keeps the first
non-empty `gist` and takes a modal vote for `language`. Example: a unit whose
body is "Please see the attached invoice." and whose PDF gist is "Invoice 4711
dated 12 March for €2.400, payable by 31 March." stores the cover note. The
invoice gist is dropped. Language on a 1–1 split (English body, German PDF)
also follows the body, because a tie breaks by first appearance and the body
is first in `source_documents()`. Switching gist to modal would not change
this unit: the two gists are unique strings, and `_dominant` already breaks
ties by first appearance. The suite pins the current behaviour in
`test_merge_picks_the_dominant_language_and_the_first_gist`. A real change
would need a different rule (longest, concatenate, or pick the largest
document), which is not what the audit asked for, and would rewrite `gist` on
the next `summarize` without moving `prompt_id`.

**Refuse vs warn.** Refuse was considered and rejected: a misspelt unused key
would abort every command, including `budget` and `query`, and an older checkout
would die on a newer config.json. Stay-silent was the defect.

**Unprefixed environment typos.** `IMAP_SERVR` is not named. Only
`EMAIL_TO_DISK_*` is scanned.

**Non-dict `imap.accounts[]` entries.** Still skipped without a per-entry
warning; only unknown *keys* on a dict entry are named.

**I3, A4, ACQ-4–ACQ-8, L8,** and the other callers of
`PipelineSettings.resolve()`. Not this wave.

**IMAP_PASS without IMAP_USER** still account-blind (wave 41 leftover).

**Feature 35 held.** Remote models on explicit request.

**14b and feature 29 still last.**

**`docs/AUDIT-2026-08-22.md` not rewritten.**

**Phase 4 is not finished.** Remaining: I3, A4, ACQ-4–ACQ-8, L8, A9, and the
`resolve()` leftover callers.
