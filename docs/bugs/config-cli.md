# Bugs — Config & CLI

Findings scoped to settings resolution, secrets, and the command surface — `settings.py`, `secrets.py`, and `cli.py`. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Partially fixed: 1 · Fixed: 19 · **Total: 20**

---

## Partially fixed

### Medium

#### 112. Commands import layers they do not use: `threads` and `duplicates` load the IMAP module

**Severity:** Medium · **Status:** Partially fixed · **Location:** `src/email_to_disk/analysis/threads.py` and `src/email_to_disk/acquire/duplicates.py` import through `acquire/mail_exporter.py`; `src/email_to_disk/archive/storage.py` — filed from the [22 August audit](../AUDIT-2026-08-22.md#l9) (L9)

The audit found four layering faults: `threads` and `duplicates` imported the IMAP module, `storage`
lazily imported two layers above it, `index` imported the adjudicator, and `pdf_converter.py` was a
dead shim.

**Fixed so far.** `pdf_converter.py` is gone, and the adjudicator loads the model provider only
when it runs. Since [wave 116](../waves/116-what-each-module-left-was-still-on-the-list.md),
`threads` and `duplicates` import what they read from `acquire/mime.py`, which opens no
connection, and `cli.py` imports `import-imap`'s exporter only when it runs: importing either
module, or the command line, loads no `imaplib` (`tests/test_m7c_layering.py`).

**Still open.** `storage` still imports `analysis` and `convert` inside functions. Not queued: it
is a layering fault with no behaviour to repair.

---

## Fixed

### Low

#### 111. Without `IMAP_USER`, `IMAP_PASS` still answers for every account, however many are configured

**Severity:** Low · **Status:** Fixed ([wave 116](../waves/116-what-each-module-left-was-still-on-the-list.md)) · **Location:** `src/email_to_disk/secrets.py` — `EnvSecretProvider.get` — filed from the [22 August audit](../AUDIT-2026-08-22.md#c10) (C10); the half with `IMAP_USER` set is [bug 66](config-cli.md), fixed in [wave 41](../waves/41-the-password-was-filed-under-no-one.md)

Bug 66 left this path on purpose, so a single-account script needs only `IMAP_PASS`. With several
accounts configured and `IMAP_USER` unset, account A's password was still offered to account B.

**Fixed** as the owner decided on 9 November: with more than one account configured, an
`IMAP_PASS` that `IMAP_USER` does not pin is ignored, and the run says so once, without the
secret. One account, or `IMAP_USER` set, behaves as before (`tests/test_m7c_imap_pass.py`).

### High

#### 5. `output_dir` containing `~` is never expanded — output silently lands in a literal `./~/...` directory

**Severity:** High (was) · **Status:** Fixed, verified in current source

`pathlib.Path("~/Desktop/Mailbox")` does not expand `~` — it is a literal path component — and
`output_dir` was built with a bare `Path(layer["output_dir"])`, so `MailboxStorage.__init__`
happily created a directory named `~` next to wherever the process ran. A config using the natural
`"OUTPUT_DIR": "~/Desktop/Mailbox_vN"` produced output nobody could find, which reads as data loss.

Current source expands at the single coercion point: `settings.py:525`
(`output_dir=Path(layer["output_dir"]).expanduser()`) and `:566` for `files`, which is the other
place a user-supplied path enters. Because both sit in `_layer_to_settings`, the expansion applies
identically to config.json, `EMAIL_TO_DISK_*` env vars and CLI flags rather than being repeated per
entry point.

**The comment above it is the part worth reading (`:517-523`), because it records what was
deliberately *not* done.** Only `.expanduser()` is applied; shell-style `$VAR`/`${VAR}` expansion
is not, on the grounds that it would make a path's meaning depend on which process environment
happened to be present when `config.json` was read — the opposite of this module's explicit-layering
design — and a path can already be templated explicitly through a CLI override or an env var when
that is genuinely wanted. `.resolve()` is likewise not applied: `~` is an unambiguous convention
with a well-defined expansion, while resolving would also follow symlinks and bind the path to the
current working directory, neither of which the entry asked for.

Probe: `probe-extract/probe2_tilde.py`.

#### 6. A `../config.json` that is valid JSON but not an object crashes the whole pipeline with a raw `AttributeError`

**Severity:** High (was) · **Status:** Fixed, verified in current source

`_config_layer` only guarded against a file that failed to *parse*. A JSON array, string or number
parsed fine and then met `data.get(...)` inside `section()`, raising `AttributeError` uncaught
anywhere in `resolve()` — every entry point died with a traceback instead of the
"Warning: failed to parse" message the malformed-JSON case got.

Current source adds an explicit shape check at `settings.py:333`
(`if not isinstance(data, dict)`), which prints and returns the empty layer, putting a wrong-shaped
file on exactly the same footing as an unparsable one:

```
config.json = ["a", "b", "c"]  -> Warning: <path> must contain a JSON object at the top level, got list. Ignoring it and using defaults.
config.json = "just a string"  -> ... got str. Ignoring it and using defaults.
config.json = 42               -> ... got int. Ignoring it and using defaults.
```

All three now leave the pipeline running on defaults instead of aborting. Probe:
`probe-extract/probe1_config_shape.py`.

#### 65. `migrate_plaintext_password` filed a plaintext password under Keychain account `""` when the config used the nested shape

**Severity:** High · **Status:** Fixed, verified in current source

`email-pipeline config` generates `imap.username`, not the legacy flat `USERNAME`, and
deliberately no password field. The migration still read only `PASSWORD` / `USERNAME`. A
nested file with a top-level `PASSWORD` therefore used `data.get("USERNAME") or ""` as the
Keychain account, stored the secret under `""`, and blanked `PASSWORD`.
`get_imap_password(account.username)` later looked up `imap.username` and found nothing.
The password was filed under no one and silently lost. A nested `imap.password` was never
seen, so that copy was never offered a move.

Current source (`secrets.py`) collects plaintext from all three locations: top-level
`PASSWORD`, nested `imap.password`, and each `imap.accounts[].password`. The Keychain
account is whichever username the later lookup will use — legacy `USERNAME` wins over
`imap.username`, matching the precedence `settings.py` already uses; an extra account entry
uses that entry's own `username`. Three deliberate refusals: a password with no resolvable
username is left in place with a warning (not filed under `""`); two different passwords for
the same username are both left in place with a warning; nested `password` keys are removed
after a successful write, while legacy `PASSWORD` is still blanked to `""`.

Pinned by `test_nested_username_is_the_keychain_account`,
`test_legacy_username_wins_over_nested_for_the_keychain_account`,
`test_nested_imap_password_is_migrated_and_removed`,
`test_password_with_no_username_is_left_in_place`,
`test_extra_account_password_uses_that_entry_username`,
`test_conflicting_passwords_for_one_username_are_left_in_place`. Closed as
[wave 41](../waves/41-the-password-was-filed-under-no-one.md) (audit C9).

See also [bug 10](#10-migrate_plaintext_password-crashes-uncaught-if-writing-configjson-fails-after-the-keychain-write-already-succeeded) — same function, filesystem-error path.

#### 72. Real correspondence lived in the repo working tree, protected only by `.gitignore`

**Severity:** High · **Status:** Fixed · **Location:** the working tree (directory removed); `.gitignore` (`to_analyze/` kept as a historical-name backstop, plus the export filenames)

**As filed (audit L7).** `to_analyze/` sat in the repository working tree. `.gitignore` is a
text file, not a boundary; a bare `git add -A` once swept a real exported message into a
commit (2026-08-18). The audit asked to move the directory outside the repository.

The owner removed it completely rather than relocating it. Mail lives in `output_dir`
(`Organized_Mailbox/` by default, empty in the repo). The `to_analyze/` gitignore line
stays so recreating the historical name cannot be committed; the filename patterns
(`email.eml`, `unit_metadata.json`, …) still catch a mailbox anywhere else, and the
`PreToolUse` hook still refuses a bare `git add`. Objects from the 2026-08-18 commit
survive in `.git` until the owner expires the reflog and gcs — that cleanup is unchanged
and still theirs.

Closed as [wave 43](../waves/43-a-file-of-typos-looked-like-no-file.md) (audit L7).

### Medium

#### 47. `budget`'s probe was never capped, and its throughput was read off the visible answer

**Severity:** Medium (was) · **Status:** Fixed, verified by measurement

Three faults in one preflight, found by running it: it did not complete, twice, and had to be killed.

**The cap was declared and never wired.** `PROBE_TOKENS = 120` sat in `budget.py` unused; the probe called `provider.generate`, which sends `max_tokens = llm.num_predict` — 8192 here. Measured on this archive's model with `enable_thinking: true`, an unconstrained two-sentence answer cost **3202 tokens and 160 seconds**. A preflight that costs more than the messages it is planning for does not get run, and an unrun preflight checks nothing. Same family as [bug 44](llm.md): a configured value that silently does nothing.

**The rate was computed from the wrong numerator.** `produced = estimate_tokens(text)` counts the *answer*; the backend charges for everything it generated. With deliberation on, 55 visible tokens over 160s reads as **0.34 tok/s** — below the `CONTENDED_TOKENS_PER_SECOND` threshold, so the report would have warned that another run was holding the server and inflated every estimate roughly fiftyfold. The machine actually decodes at ~17 tok/s.

**A duration was measured with `time.time()`**, which is neither monotonic nor fine-grained; a fast call could measure as exactly zero elapsed and be reported as "could not be measured". Found because it made a test flaky.

**Fix:** the probe runs under a `_capped` context manager that restores the provider's own setting afterwards; the rate comes from `last_completion_tokens`, added to the provider contract for this; `perf_counter` replaces `time.time()`.

**One thing the fix deliberately does *not* do.** The probe generates freely and the run generates under a grammar, and that is the whole difference. Measured, same model, same message: unconstrained cost 3202 tokens, while under `EXTRACTION_JSON_SCHEMA` the same message cost **705 tokens with thinking on and 782 with it off** — 41.1s against 46.6s, three events extracted either way. The grammar leaves no room to deliberate in. So the probe's deliberation is reported but applied to the archive estimate only where `constrained_decoding != "grammar"`; scaling a grammar backend by it would inflate the estimate fourfold, which is the same error in the other direction.

Before: killed after 7 minutes with no output, twice. After: **7.4 seconds**, `~17.2 tokens/second (120 tokens in 7.0s)`, all four checks passing.


#### 10. `migrate_plaintext_password` crashes uncaught if writing `../config.json` fails after the Keychain write already succeeded

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

The Keychain write happened first, then a bare `path.write_text(...)` cleared `PASSWORD` from
`../config.json` with no `try`/`except`. A failure there (permissions, read-only mount, an
iCloud-sync lock) escaped `cli.main()`, which runs this migration unconditionally before even
inspecting `args.command` — so a transient filesystem hiccup broke every command, including
read-only ones like `stats`.

Current source (`secrets.py:217-232`) wraps that write in `except OSError`, prints the mixed state
precisely rather than generically, and returns `False`. The message says what is true: the password
is in the Keychain and is what will be used from now on, the plaintext copy is still in the file,
and the user should remove it by hand once the file is writable. The function's docstring
(`:171-182`) now states the reasoning at the definition — this runs before every command, so an
uncaught exception here costs the whole tool.

The wider half of the entry's suggestion — skipping the migration entirely for read-only commands —
was not taken, and does not need to be now that the failure is contained: the migration is a
no-op on a file with no `PASSWORD`, and its one destructive step can no longer abort a command.

#### 34. Boolean environment-variable overrides used a deny-list, so any unrecognised value enabled the risky setting

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`EMAIL_TO_DISK_LLM_ALLOW_REMOTE`, `EMAIL_TO_DISK_IMAP_USE_SSL`, and `EMAIL_TO_DISK_ANALYSIS_DROP_UNVERIFIED` all parsed as `value.strip().lower() not in ("0", "false", "no")` — a deny-list. Every other spelling of "no" (`off`, `none`, `disabled`, a typo) was read as **true**, silently enabling the risky path.

```
EMAIL_TO_DISK_LLM_ALLOW_REMOTE='off'        -> allow_remote = True   (as audited)
EMAIL_TO_DISK_LLM_ALLOW_REMOTE='disabled'   -> allow_remote = True   (as audited)
```

Current source (`settings.py:441`) uses `_parse_bool_env(raw, *, safe_default)` — an allow-list that
falls back to the safe value for that flag on anything unrecognised — at all three call sites
(`:476`, `:493`, `:516`).

---

#### 44. A configured setting could do nothing, silently, depending on the provider

**Severity:** Medium (was) · **Status:** Fixed · **Location:** `src/email_to_disk/llm/base.py` (`unsupported_settings`), `analysis/pipeline.py`, `llm/budget.py`

`llm.enable_thinking` was measured to triple recall on oMLX and is actively harmful on Ollama,
where deliberation goes to a field the provider does not read and the answer comes back empty
([bug 40](llm.md)). It was never wired into the Ollama provider at all, so setting it there did
nothing and said nothing.

A knob meaning *much better*, *actively harmful* and *no effect* depending on a provider the user
did not change is worse than no knob. Providers now declare `constrained_decoding` and
`thinking_channel`; `summarize` prints anything the configured provider will ignore before the
first model call, and `budget` prints the backend's capabilities beside the numbers that depend on
them.

Two related CLI faults were found and fixed in the same area, both of the same shape — something
configured that quietly did not exist. `cli.py` carried **two** `COMMANDS` registries, the second
shadowing the first, so a command added to the wrong one simply was not there; and the `--dir`/`-v`
allow-list was a hand-maintained tuple, so `dedupe` shipped without `--dir` exactly as
`convert --only` once shipped unwired. The registry is now single and the flags are derived by
exclusion, both with tests. The first version of `dedupe` passed all 835 unit tests while failing
on every real invocation, which is why it was also run end to end.

#### 45. An interrupted run left the timeline describing the previous run

**Severity:** Medium (was) · **Status:** Fixed · **Location:** `src/email_to_disk/analysis/pipeline.py` (`_install_interrupt_handler`)

`MASTER_TIMELINE.md` is written once, after the loop. A `Ctrl-C` aborted mid-loop, so the write
never happened and the file on disk still described the run *before* the one just interrupted —
silently, and looking entirely current.

The analyses themselves were never at risk: each `analysis.json` is written as it is produced. Only
the summary artifact was, which is the harder kind to notice. The first `Ctrl-C` now stops after the
current message and writes the timeline; a second is immediate. Found while building
[feature 28](../features/28-pausing-a-long-run.md), on an archive that had been interrupted often
enough that it had almost certainly already happened.

#### 67. `--unload` returned before `--clear` could run, and `--stop`/`--resume` returned before `--unload` could

**Severity:** Medium · **Status:** Fixed, verified in current source

`run_control` in `cli.py` returned after `--pause` / `--resume` / `--stop`, then again
after `--unload`, and only then looked at `--clear`. `--clear --unload` therefore
unloaded and left the control file in place. `--stop --unload` and `--resume --unload`
wrote the control state and never unloaded. `--pause --unload` already called unload
inside the pause branch.

Current source runs the exclusive state flag first, then `--unload` if present.
`--stop --unload` additionally prints a note that unloading may interrupt the current
message. Pinned by `TestFlagCombinations` in `tests/test_control.py`. Closed as
[wave 42](../waves/42-the-unload-returned-before-the-stop.md) (audit C4).

#### 68. `main()` did not catch `ValueError` from `PipelineSettings.resolve`, so a bad config value produced a traceback

**Severity:** Medium · **Status:** Fixed, verified in current source

`PipelineSettings.resolve()` raises `ValueError` for an out-of-range setting — a negative
temperature, a timeout below 1, a port outside 1–65 535. `cli.main()` called it bare. A
well-shaped `config.json` with one bad parsed value therefore printed a raw Python traceback
instead of a short, actionable error message.

Current source wraps `resolve()` in `except ValueError` and calls
`raise SystemExit(f"Error: {e}")` — one line, exit 1. The other callers were a named leftover
and are closed as [bug 81](#81-per-module-__main__-entry-points-still-dumped-a-traceback-on-a-bad-config-value). Pinned by
`test_main_turns_a_bad_config_value_into_an_error_exit` in `tests/test_cli.py`. Closed as
[wave 42](../waves/42-the-unload-returned-before-the-stop.md) (audit C5).

#### 69. `llm.timeout`, `llm.max_retries`, and `imap.port` were not parsed as integers, so string values were passed to clients

**Severity:** Medium · **Status:** Fixed, verified in current source

The three fields were assigned from the config layer with no integer parse. A `config.json`
entry `"timeout": "600"` stayed the string `"600"` through `resolve()` into the HTTP client.
Environment variables for these three already went through `int()`. Booleans would also have
passed — `int(True)` is 1.

Current source introduces `parse_int` (`minimum` / `maximum` / `allow_none`): rejects
booleans explicitly, rejects out-of-range values with a named `ValueError`, and coerces
otherwise. `imap.port` accepts 1–65535 or `None`. `llm.timeout` requires ≥ 1.
`llm.max_retries` requires ≥ 0. Extra-account `port` fields receive the same treatment.
Pinned by string-timeout and bad-timeout tests in `tests/test_settings.py`. Closed as
[wave 42](../waves/42-the-unload-returned-before-the-stop.md) (audit C6).

#### 71. A typo'd key in `config.json` or `EMAIL_TO_DISK_*` was accepted in complete silence

**Severity:** Medium · **Status:** Fixed, verified in current source

`_config_layer` copied only the keys it knew. An unknown key was dropped with no
message, so a file of nothing but typos resolved identically to a missing file —
audit C7. A misspelling of `llm.model` as `llm.modle` left the default model in
place and said nothing.

Current source warns, then ignores, in both the config file and the environment.
Nested file unknowns are dotted (`llm.modle`); an unknown field on an extra account
is indexed (`imap.accounts[0].passwd`). A known section that is not an object gets
its own warning. Environment unknowns are only scanned under the `EMAIL_TO_DISK_`
prefix — `IMAP_*` is a crowded namespace, so `IMAP_SERVR` stays silent.
`EMAIL_TO_DISK_LLM_API_KEY` is treated as known because oMLX reads it.
Known keys in the same file or environment still apply. `PASSWORD`,
`imap.password`, and `imap.accounts[].password` are treated as known because
`secrets.py` reads them. The pipeline does not refuse: a typo of an unused knob
must not abort a long run. Keys starting with `_` are not a comment convention.
Pinned by the C7 tests in `tests/test_settings.py`. Closed as
[wave 43](../waves/43-a-file-of-typos-looked-like-no-file.md) (audit C7).

#### 80. The Keychain password was passed in `argv`

**Severity:** Medium · **Status:** Fixed, verified in current source

`KeychainSecretProvider.set` ran `security add-generic-password … -w password`, so the secret
was visible in `ps` for the life of the process. The comment said stdin was impractical;
`subprocess.run(..., input=password)` drives `-w` with no value.

Current source omits the value from argv and passes it as `input=`. Pinned by
`test_set_sends_the_password_on_stdin_not_argv`. Closed as
[wave 47](../waves/47-the-two-spellings-were-two-messages.md) (audit L8).

#### 81. Per-module `__main__` entry points still dumped a traceback on a bad config value

**Severity:** Medium · **Status:** Fixed, verified in current source

Bug 68 caught `ValueError` in `cli.main`. The same `resolve()` call in `imap.py`,
`importer.py`, the chat importer, `pipeline.py`, `translator.py`, and `convert/driver.py`
still raised a traceback when those modules were run directly.

Current source is `resolve_or_exit` in `settings.py`. `cli.main` uses it too. Scripts
(`bench_prompt.py`, `restamp_prompt_hash.py`) still call `resolve()` directly. Pinned by
`test_resolve_or_exit_turns_a_bad_value_into_systemexit`. Closed as
[wave 47](../waves/47-the-two-spellings-were-two-messages.md).

#### 99. The built-in defaults fail two of `budget`'s own checks

**Severity:** Medium · **Status:** Fixed ([wave 143](../waves/143-the-default-answer-was-smaller-than-the-longest-real-one.md)) · **Location:** `src/email_to_disk/settings.py` — `LLMSettings.num_predict` and `AnalysisSettings.response_reserve_tokens` (and the same two values in the defaults table); the checks are in `src/email_to_disk/llm/budget.py` — found on 15 November while closing the 2 November review's N12 ([wave 108](../waves/108-the-hosted-provider-inherited-a-verdict-about-a-request-it-never-makes.md)), and filed from there

With no `config.json`, `corpus budget --no-measure` against an empty archive (no model call) printed:

```
  ❌ schema fits num_predict: schema may produce ~5450 tokens, num_predict is 4096
  ❌ context reserves room for the answer: analysis.response_reserve_tokens is 1024, num_predict is 4096
```

The first means a message rich enough to fill the schema is cut off at the cap by design, and its
truncated JSON is thrown away. The comment beside `num_predict` reasons that the schema's 25-event
bound needs roughly 3000 tokens; `budget`'s own estimate was about 5450. The second means chunks
are sized as if an answer fits in 1024 tokens while the model may write 4096: on Ollama a full chunk
plus a long answer can overrun `num_ctx`.
[Feature 27](../features/27-budget-do-the-numbers-agree.md) found the same mismatch (1024 against
8192) when `budget` was first run. The [22 August audit](../AUDIT-2026-08-22.md#b1) worked with
`num_predict = response_reserve_tokens = 6144`. A configured archive can set both, so this bit a
fresh install, and anyone who trusted the defaults. Checked only on the default provider, Ollama.

**Not fixed at first, because the numbers are a measurement.** Raising `num_predict` costs wall clock
on every message that uses it (the same comment: 4096 tokens is about 10 minutes on the machine it
was measured on), and `timeout covers num_predict` then has to hold too. What the defaults should be is a
`bench-a-change` question, not an edit.

**Wave 117 added the instrument, not the answer.** The prompt bench now records every call's
response size (`responses`: max, p95, median, whether it was cut off, tokens per second), so a
`--compare` shows them. On short synthetic mail the max and p95 are a floor: they say what the
smallest realistic messages need, not what the archive needs. The real distribution comes from the
archive run's own `summarize` log
([`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) step 7, which prints the one-line count, max
and p95), and the defaults are decided from that and from `corpus budget`'s checks, not from the
bench. Wave 117 also raised `budget`'s per-event estimate for the three new fields
(`TOKENS_PER_EVENT` 113 to 137), so the first check above read a little worse than before.

**Measured on the owner's config ([wave 122](../waves/122-the-model-read-the-direction-backwards.md)).**
`num_predict` and `response_reserve_tokens` both 6144, `num_ctx` 16384, timeout 600 s: all five
checks pass, at about 27.8 tokens per second. The bench's responses peaked at 812 tokens (p95
723), a floor from short synthetic mail. The built-in defaults were unchanged and still failed the two
checks above.

**Fixed, 23 November, from the archive run's own log.** Step 7 of `UPDATING_ARCHIVE.md` on the
owner's archive (model `gemma-4-26b-a4b-it-8bit` on omlx, `num_ctx` 16384, both settings 6144):
3,617 model calls, p95 1,509 tokens, the largest successful answer 5,716. Answers over 3,072
tokens: 24; over 4,096: 7; over 5,120: 3; over 6,144: 2, both of which failed with
`finish_reason='length'`. Those two messages were retried with `--num-ctx 24k --num-predict 12k
--timeout 900` and `response_reserve_tokens` 12288, and both completed, at 6,995 and 6,899 tokens
(each the second of two chunks, about 37 tokens per second, about 190 s a chunk). They were real
long answers, not loops. `corpus budget` on that archive now estimates a full schema at about 6,005
tokens (an event about 140, an action item about 79, from 918 stored records), still below the real
6,995. The owner decided to raise the built-in defaults to `llm.num_predict` **8192** and
`analysis.response_reserve_tokens` **8192**: it covers the largest observed answer with about 17%
headroom, and both of `budget`'s failing checks pass. `num_ctx` stays 16384 and `timeout` 600. The
cost is that at `num_ctx` 16384 a chunk holds about 6,000 document tokens instead of about 13,000,
so a long message takes more calls. Raising `num_ctx` to 24576 as well was rejected as a default
because of memory on a 16 GB machine.

**Consequence.** `num_predict`, `response_reserve_tokens` and `num_ctx` are digested into
`prompt_id` (`analysis/prompts.py`, `_QUESTION_SETTINGS`). An archive that relies on the built-in
defaults will see every analysis count as changed under `summarize --redo-changed-prompt`. An
archive whose `config.json` sets both explicitly, the owner's, is unaffected, and so is one that
keeps its own values. Changing either value in one's own config has the same effect.

### Low

#### 66. `EnvSecretProvider.get` ignored `account`, so `IMAP_PASS` answered for every username when `IMAP_USER` was set

**Severity:** Low · **Status:** Fixed, verified in current source

`EnvSecretProvider.get` accepted an `account` argument and never used it. `IMAP_PASS` therefore
answered for any account regardless of which username was being looked up, even when `IMAP_USER`
was explicitly set — a second account's password lookup could silently return the first account's
secret.

Current source checks: if `IMAP_USER` is set, `IMAP_PASS` answers only when the requested
account matches that username. If `IMAP_USER` is unset, `IMAP_PASS` still answers for any account
— a deliberate leftover, so a single-account script using only `IMAP_PASS` does not need to also
set `IMAP_USER`. Pinned by `test_imap_user_pins_imap_pass_to_that_account`; the leftover
by `test_imap_pass_without_imap_user_still_answers_any_account`. Closed
as [wave 41](../waves/41-the-password-was-filed-under-no-one.md) (audit C10, partial — the
account-blind path remains when `IMAP_USER` is unset).

#### 70. `_apply` dropped JSON `"seed": null`, so an explicit null was indistinguishable from "not supplied"

**Severity:** Low · **Status:** Fixed, verified in current source

`_apply` drops `None` values to prevent unset CLI flags from overwriting a config value — the
correct behaviour for optional flags. The same drop also swallowed a deliberate `"seed": null`
in `config.json`, leaving the default of `0` in place as if the field had been omitted entirely.
The hole was in `_apply`, not in `parse_seed` (which already handles `None` correctly).

Current source adds `llm.seed` to `_NULLABLE_LAYER_KEYS`; `_apply` preserves `None` for those
keys while continuing to drop `None` for all others. Omitting `seed` from the config still yields
the default of `0`. Pinned by `test_json_null_seed_means_let_the_server_choose` in `tests/test_settings.py`. Closed as
[wave 42](../waves/42-the-unload-returned-before-the-stop.md) (audit C8).
