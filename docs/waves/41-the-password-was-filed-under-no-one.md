# The password was filed under no one

Wave 41: start of audit Phase 4. `migrate_plaintext_password` read only the legacy flat keys,
so the nested config the tool generates filed a plaintext password under Keychain account `""`
and then erased it. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`email-pipeline config` writes a nested config — `imap.username`, no `USERNAME` — and
deliberately no password field at all. `migrate_plaintext_password` still looked only at
the legacy flat keys. A nested file with a top-level `PASSWORD` added by hand (the key
the README named) hit:

1. `data.get("USERNAME") or ""` → Keychain account `""`.
2. `security add-generic-password` recorded the secret under `""`.
3. `PASSWORD` was blanked.
4. `get_imap_password(account.username)` looked up `imap.username` — not `""` — and found nothing.

The password was filed under no one and could not be retrieved. A nested `imap.password`
was a second, quieter hole: the migrator never saw it, so the plaintext sat in the file
forever.

## What changed

**Bug 65 (High, [audit C9](../AUDIT-2026-08-22.md)): `migrate_plaintext_password` now covers
the nested config shape.** (`src/email_to_disk/secrets.py`)

The fix collects plaintext from three locations: top-level `PASSWORD`, nested `imap.password`,
and each entry in `imap.accounts[].password`. The Keychain account is whichever username the
later lookup will use — legacy `USERNAME` wins over `imap.username`, matching the precedence
`settings.py` already uses; an extra account entry uses that entry's own `username`.

Three deliberate refusals carry the fix:

- A password with no resolvable username is **left in place** with a warning and is not filed
  under `""`. The user must set `USERNAME` or `imap.username` before the migration can run.
- Two different passwords for the same username are **left in place** with a warning. The tool
  does not guess which is current.
- Nested `password` keys are **removed** after a successful Keychain write (they should not
  exist in a generated config). Legacy `PASSWORD` is still blanked to `""` (legacy behaviour,
  preserved).

Pinned by: `test_nested_username_is_the_keychain_account`,
`test_legacy_username_wins_over_nested_for_the_keychain_account`,
`test_nested_imap_password_is_migrated_and_removed`,
`test_password_with_no_username_is_left_in_place`,
`test_extra_account_password_uses_that_entry_username`,
`test_conflicting_passwords_for_one_username_are_left_in_place`.

**Bug 66 (Low, [audit C10](../AUDIT-2026-08-22.md), partial):
`EnvSecretProvider.get` now respects `account` when `IMAP_USER` is set.**
(`src/email_to_disk/secrets.py`)

Previously `IMAP_PASS` answered for any account regardless of the `account` argument.
When `IMAP_USER` is set, `IMAP_PASS` now answers only for that username.
Pinned by `test_imap_user_pins_imap_pass_to_that_account`. The leftover
(`IMAP_USER` unset still answers any account) is pinned by
`test_imap_pass_without_imap_user_still_answers_any_account`.

`make test`: 1769 passed, 20 skipped.

## What it deliberately left alone

**L8 — `security -w` still takes the password as argv.** The audit proposed passing the
password to `security add-generic-password` via stdin with the `-w` flag. On this machine,
`security add-generic-password -w` with no password argument prompts *twice* ("password data
for new item" / "retype password"); a piped one-line stdin does not set the item. The original
code comment saying stdin is impractical is closer to the truth than the audit's proposed
one-liner. The password remains in argv. This is not filed as a new numbered bug — the finding
is real but the proposed fix does not work on the hardware the pipeline runs on.

**C10 is only partially closed.** `IMAP_PASS` with `IMAP_USER` unset still answers for any
account — a single-account script can remain as-is without breaking. C10 is not claimed fully
closed.

**Feature 35 held.** Remote models on explicit request; the owner's call.

**14b and feature 29 still last.** The write-path migration and the rename pass wait
unchanged.

**`docs/AUDIT-2026-08-22.md` not rewritten.** Phase 4 closures go in waves and the bug
tracker; the audit snapshot describes the state on its day.

**The rest of Phase 4 not started.** This wave addresses C9 and the C10 partial only.
C4–C8, ACQ-4–ACQ-8, I3, A4, A9, and L7 were not touched. C1 was already closed in
[wave 22](22-packages-at-the-top.md) / [`docs/REFACTORING.md`](../REFACTORING.md). File
locking and folding the audit snapshot into `docs/bugs/` are likewise out of scope here.
