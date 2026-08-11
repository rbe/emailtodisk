# Bugs — Config & CLI

Findings scoped to settings resolution, secrets, and the command surface — `settings.py`, `secrets.py`, and `cli.py`. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Open: 3 · Fixed: 1 · **Total: 4**

---

## Open

### High

#### 5. `output_dir` containing `~` is never expanded — output silently lands in a literal `./~/...` directory

**Severity:** High · **Location:** `src/email_to_disk/settings.py:492` (`_layer_to_settings`)

`pathlib.Path("~/Desktop/Mailbox")` does not expand `~` — it's a literal path component. `output_dir` is built with a bare `Path(layer["output_dir"])`, and `MailboxStorage.__init__` happily `mkdir(parents=True)`s a directory named `~` next to wherever the process runs. A config using the natural `"OUTPUT_DIR": "~/Desktop/Mailbox_vN"` produces output nobody finds at `~/Desktop/Mailbox_vN`, which reads as data loss.

```
overrides={"output_dir": "~/Desktop/Mailbox_test"}
resolved output_dir: ~/Desktop/Mailbox_test
resolve() gives: /Users/rbe/project/EmailToDisk/~/Desktop/Mailbox_test
```

**Re-verified today** against current `settings.py` — reproduces identically; no `.expanduser()` call anywhere in the file.

**Fix:** call `.expanduser()` wherever a user-supplied path is accepted (`output_dir`, `--dir`, `--files`). Probe: `probe-extract/probe2_tilde.py`.

#### 6. A `../config.json` that is valid JSON but not an object crashes the whole pipeline with a raw `AttributeError`

**Severity:** High · **Location:** `src/email_to_disk/settings.py:306-323` (`_config_layer`)

`_config_layer` only guards against a file that fails to *parse* (`OSError`/`json.JSONDecodeError`). If `../config.json` is a JSON array, string, or number, `data.get(...)` inside `section()` raises `AttributeError` uncaught anywhere in `resolve()` — every entry point dies with a traceback instead of the "Warning: failed to parse" message the malformed-JSON case gets.

```
config.json = ["a", "b", "c"]  -> AttributeError: 'list' object has no attribute 'get'
config.json = "just a string"  -> AttributeError: 'str' object has no attribute 'get'
config.json = 42               -> AttributeError: 'int' object has no attribute 'get'
```

**Re-verified today** with all three shapes against current `settings.py` — every one still crashes with the exact `AttributeError` shown above; no `isinstance(data, dict)` check was added.

**Fix:** after `json.loads`, check `isinstance(data, dict)` and treat non-dict content the same as unparsable JSON. Probe: `probe-extract/probe1_config_shape.py`.

### Medium

#### 10. `migrate_plaintext_password` crashes uncaught if writing `../config.json` fails after the Keychain write already succeeded

**Severity:** Medium · **Location:** `src/email_to_disk/secrets.py:211-212`; invoked unconditionally at `cli.py:280` before *every* command

The Keychain write happens first, then a bare `path.write_text(...)` clears `PASSWORD` from `../config.json` with no `try`/`except`. If that write fails (permissions, read-only mount, an iCloud-sync lock), the exception escapes `cli.main()`, which still runs this migration unconditionally before even inspecting `args.command`. A transient filesystem hiccup while a plaintext password is still present breaks every command, including read-only ones like `stats`.

```
subprocess.run mocked (no real Keychain touched); Path.write_text made to raise on config.json only
CRASHED: PermissionError: Simulated: disk full / read-only filesystem
(password itself not exposed — but the tool is now unusable until the file is writable again)
```

**Re-verified today** by mocking the Keychain write to succeed and `Path.write_text` to raise `PermissionError` — the exception still escapes `migrate_plaintext_password` uncaught, exactly as audited.

**Fix:** wrap the `../config.json` write in `try/except OSError`, print an actionable warning, return `False` instead of propagating; consider skipping the migration for read-only commands. Probe: `probe-extract/probe6_secrets_migrate.py`.

## Fixed

### Medium

#### 34. Boolean environment-variable overrides used a deny-list, so any unrecognised value enabled the risky setting

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`EMAIL_TO_DISK_LLM_ALLOW_REMOTE`, `EMAIL_TO_DISK_IMAP_USE_SSL`, and `EMAIL_TO_DISK_ANALYSIS_DROP_UNVERIFIED` all parsed as `value.strip().lower() not in ("0", "false", "no")` — a deny-list. Every other spelling of "no" (`off`, `none`, `disabled`, a typo) was read as **true**, silently enabling the risky path.

```
EMAIL_TO_DISK_LLM_ALLOW_REMOTE='off'        -> allow_remote = True   (as audited)
EMAIL_TO_DISK_LLM_ALLOW_REMOTE='disabled'   -> allow_remote = True   (as audited)
```

Current source (`settings.py:404-419`) uses `_parse_bool_env(raw, *, safe_default)` — an allow-list that falls back to the safe value for that flag on anything unrecognised — at all three call sites (`settings.py:439, 456+`). Re-verified today by reading the current implementation; unchanged since it was already fixed when this document was first written.
