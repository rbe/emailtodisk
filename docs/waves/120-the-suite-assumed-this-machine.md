# The suite assumed this machine

Wave 120: five tests that failed on the owner's Mac (Python 3.14.9, APFS) on 21 November, during
step 1 of [module 9's measurement](117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md#the-measurement),
and one product bug found while reproducing them. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The suite had only ever run on Linux, under Python 3.13, on a case-sensitive file system. The
owner's machine differs in two ways that mattered, and reproducing the first under Python 3.14.6
found a third.

## What changed

### Python 3.14's `imaplib` reads the socket itself (two tests)

`test_the_wire_carries_examine_and_never_a_write_command` and
`test_uidvalidity_is_read_from_the_examine_response` drive the real `imaplib` over a scripted wire
(`tests/test_mail_exporter.py`'s `WireIMAP`). Up to 3.13, `IMAP4.read` and `readline` went through
`self.file`, so the double assigned its wire there. In 3.14 `file` is a read-only property and
reading goes through `sock.recv` with a buffer of its own, so the assignment raised. The double now
overrides `read` and `readline` to read its wire, which works on both. The product never touched
`file`: only the test was version-bound.

### APFS folds case (three tests)

`test_an_exact_name_wins_over_one_that_only_folds_to_it` (nest),
`test_an_exact_name_still_wins_over_one_this_run_made` (reorganize) and
`test_import_url_keys_its_digests_as_import_files_does_and_keeps_the_identity` asserted what a
case-sensitive volume does: `anna` beside `Anna`, and two copied files `imported_Unit_Summary.md`
and `imported_unit_summary.md`. On APFS, as macOS formats it, those are one name.

They now ask the volume (`tests/fixtures/filesystem.folds_case`) and, on one that folds, assert
what it must do. A move into `anna` lands in the existing `Anna` and is recorded under the spelling
on disk. The second copy takes a suffix, `imported_unit_summary_2.md`, while its digest key and the
unit's identity stay what they are on Linux. These are the expectations the suite's simulated
folding tests already held. With `folds_case` forced true, the three pass under that simulation,
so the folding branch asserts what the code does. On the owner's Mac they now run against a real
APFS volume. That is the first real-volume check of module 7's spelling logic
([`DECISIONS.md` → Next](../DECISIONS.md#next), module 7). It is not yet the timing run module 7
asks for.

### `--cookies` dropped the login cookie on Python 3.14.6 ([bug 141](../bugs/export.md))

Running the suite under 3.14.6 to reproduce the `imaplib` failures, two `--cookies` tests failed
there that pass on 3.13 and on the owner's 3.14.9. The standard library's Netscape loader reads a
cookie with expiry `0`, the way browsers and curl write a session cookie, as a session cookie on
3.13 and 3.14.9, but as expired on 3.14.6, which drops it. `load_cookies` now reads every line and
decides expiry itself.

All of it passes under Python 3.13 and 3.14.6 here (4880 passed each).

## What it deliberately left alone

- **The interpreter is not pinned.** `requires-python` stays `>=3.10`. The product's one
  dependence on a stdlib detail that moved is fixed instead.
- **No CI on macOS or on 3.14.** The suite runs where the session runs. A folding-volume check runs
  only where the volume folds. This machine cannot mount one, so the folding branch was checked
  here under the simulation only.
- **Every other test passed on the owner's Mac** and is unchanged. Why each holds on a folding
  volume was not examined one by one.
