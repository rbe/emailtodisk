# The unload returned before the stop

Wave 42: Phase 4 CLI and settings. `--unload` returned before `--clear`/`--stop`/`--resume`;
timeout/port/retries arrived as strings; `seed` null became 0; `main` dumped a traceback for
a bad parsed value. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`run_control` handled `--pause`, `--resume` and `--stop` as early returns, then
`--unload` as another early return, then `--clear`. `--clear --unload` therefore
unloaded and left the control file in place. `--stop --unload` and
`--resume --unload` wrote the control state and never unloaded. `--pause --unload`
already worked because the pause branch called unload itself before returning.

In `settings.py`, `llm.timeout`, `llm.max_retries`, and `imap.port` were assigned
straight from the config layer with no integer parse. A `config.json` value `"600"`
(string) stayed a `str` through `resolve()` and reached the HTTP client. Environment
variables for these three already went through `int()`; the hole was the file.

`seed` had its own quieter hole: `_apply` drops `None` values so that unset CLI flags do
not clobber a config value — the right behaviour for optional flags. The same drop also
swallowed a JSON `"seed": null`, so an explicit `null` was indistinguishable from "not
supplied" and the default of `0` always survived. The field now has special handling so a
deliberate null reaches `resolve()` intact.

Finally, `main()` called `PipelineSettings.resolve()` without catching `ValueError`. A
well-shaped `config.json` with one bad parsed value — `"temperature": -1`,
`"llm": {"max_retries": -1}`, a `"timeout"` below 1 — raised an unhandled exception and
printed a raw traceback to the terminal instead of the short `Error: …` message a config
mistake warrants.

## What changed

**Bug 67 (Medium, [audit C4](../AUDIT-2026-08-22.md)): `--unload` now runs after the
exclusive state flag, not before.** (`src/email_to_disk/cli.py`)

The ordering in `run_control` is corrected: whichever exclusive state flag is present
(`--pause`, `--resume`, `--stop`, `--clear`) runs first, then `--unload` if requested.
`--pause --unload` still warns that unload may interrupt the message in flight.
`--stop --unload` now unloads as well, with the same kind of warning.

Pinned by the new `TestFlagCombinations` cases in `tests/test_control.py`.

**Bug 68 (Medium, [audit C5](../AUDIT-2026-08-22.md)): `main()` now exits cleanly on a
`ValueError` from `PipelineSettings.resolve`.** (`src/email_to_disk/cli.py`)

`main()` now wraps `resolve()` in `except ValueError` and calls
`raise SystemExit(f"Error: {e}")`. A bad parsed value — temperature out of range, a
negative retry count, a string timeout — now prints one line and exits 1 rather than
dumping a traceback. The `email-pipeline` entry point is the only caller changed; other
callers of `resolve()` are left as a named leftover (see below).

Pinned by `test_main_turns_a_bad_config_value_into_an_error_exit` in `tests/test_cli.py`.

**Bug 69 (Medium, [audit C6](../AUDIT-2026-08-22.md)): `llm.timeout`, `llm.max_retries`,
and `imap.port` are now parsed as integers.** (`src/email_to_disk/settings.py`)

`parse_int` coerces the value, rejects booleans (which `int` would otherwise accept),
and raises `ValueError` on out-of-range inputs. Parameters are `minimum` / `maximum` /
`allow_none`. `imap.port` accepts 1–65535 or `None`. `llm.timeout` requires ≥ 1.
`llm.max_retries` requires ≥ 0. Extra-account `port` fields receive the same treatment.
A `"600"` string from a config file now arrives at the LLM client as the integer `600`.

Pinned by the seed-null and string-timeout and bad-timeout tests in `tests/test_settings.py`.

**Bug 70 (Low, [audit C8](../AUDIT-2026-08-22.md)): `seed: null` in `config.json` now
reaches `resolve()` as `None`.** (`src/email_to_disk/settings.py`)

`llm.seed` is added to `_NULLABLE_LAYER_KEYS`. `_apply` continues to drop `None` for every
other field (preserving the invariant that unset CLI flags do not clobber config). For `seed`
specifically, a JSON `null` is carried through as `None`. Omitting `seed` from the config
entirely still yields the default of `0` — the hole was `_apply`, not `parse_seed`.

Pinned by `test_json_null_seed_means_let_the_server_choose` in `tests/test_settings.py`.

`make test`: 1778 passed, 20 skipped.

## What it deliberately left alone

**I3 (`--until` partial date), A4 (`load_quietly` TypeError/ValueError on ill-typed overlap),
ACQ-4 (string uidvalidity).** Probed live this session; not this wave.

**ACQ-5–ACQ-8, C7 (unknown config keys), L7 (`to_analyze/` in the working tree), L8.**
Not started; remain from the Phase 4 inventory.

**A9 (first gist vs modal).** The suite pins the current behaviour in
`test_merge_picks_the_dominant_language_and_the_first_gist`; changing it requires a
prompt bench. Not this wave.

**Other callers of `PipelineSettings.resolve()`.** `imap.py`, `importer.py`,
`pipeline.py`, `translator.py`, `convert/driver.py`, and the chat importer all call
`resolve()` directly and do not yet catch `ValueError`. Only `cli.main()` is the
`email-pipeline` entry point that a user reaches by typing a command; the others are
invoked by the pipeline itself after a successful `main()` start. They are a named
leftover, not claimed closed.

**IMAP_PASS without IMAP_USER still account-blind** (wave 41 leftover). `IMAP_PASS` without
`IMAP_USER` still answers any account — the deliberate single-account-script exception. No
change here.

**Feature 35 held.** Remote models on explicit request; the owner's call.

**14b and feature 29 still last.** The write-path migration and the rename pass wait
unchanged.

**`docs/AUDIT-2026-08-22.md` not rewritten.** Phase 4 closures go in waves and the bug
tracker; the audit snapshot describes the state on its day.

**Phase 4 is not finished.** This wave addresses C4–C6 and C8. The remaining items
(C7, ACQ-4–ACQ-8, I3, A4, A9, L7, L8, and the `resolve()` leftover callers) were not
touched.
