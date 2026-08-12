# Bugs — Config & CLI

Findings scoped to settings resolution, secrets, and the command surface — `settings.py`, `secrets.py`, and `cli.py`. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Fixed: 4 · **Total: 4**

---

## Fixed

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

### Medium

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
