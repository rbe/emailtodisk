# The two spellings were two messages

Wave 47: Phase 4 remainder. A quoted Message-ID and a bare one were two
keys, so `dedupe` missed the pair it exists to find. The rest of the
audit's leftover correctness batch landed with it. Part of the development
log split described in [`docs/waves/README.md`](README.md).

---

`dedupe` read `message_id` from metadata with `str.strip()` (brackets kept)
and from `email.eml` with `BytesHeaderParser()` under Compat32. Export stores
`parse_message_id` under `policy.default`, brackets already gone. A folder
whose metadata said `same@example.test` and a copy whose metadata still had
`<same@example.test>` did not group. The command reported a clean mailbox.

The same leftover batch had four more holes: a shared `.tmp` that two
concurrent writes crashed on; a colliding Message-ID report that named
everyone except the folder that won; a message citing its own id marked
dangling while `missing_ancestors` said nothing was missing; the Keychain
password on `argv`; and `resolve()` still dumping a traceback from the
per-module `__main__` entry points.

## What changed

**Bug 76 (Medium, [audit ACQ-5](../AUDIT-2026-08-22.md#acq-5)): `dedupe`
normalises both sources through `parse_message_id` under `MESSAGE_POLICY`.**
(`src/email_to_disk/acquire/duplicates.py`)

Pinned by `test_bracketed_and_bare_ids_are_the_same_message`.

**Bug 77 (Medium, [audit ACQ-6](../AUDIT-2026-08-22.md#acq-6)):
`atomic_write_text` uses a pid-and-random `.tmp` sibling, and unlinks it
if the write does not finish.** (`src/email_to_disk/archive/units.py`)

Two concurrent writes to the same destination no longer share one temp name.
Last-writer-wins on the *destination* is unchanged. Pinned by
`test_two_writes_to_the_same_path_do_not_crash_each_other`.

**Bug 78 (Medium, [audit ACQ-7](../AUDIT-2026-08-22.md#acq-7)): a colliding
Message-ID lists the folder that won, then the others.**
(`src/email_to_disk/analysis/threads.py`)

`duplicate_ids[id][0]` is the survivor `resolve_parent` uses. The report
prints `kept a; also b`. First-wins is unchanged.

**Bug 79 (Medium, [audit ACQ-8](../AUDIT-2026-08-22.md#acq-8)): citing
your own Message-ID is a root, not a dangling gap.**
(`src/email_to_disk/analysis/threads.py`)

A truly missing parent is still dangling. Pinned by
`test_a_message_citing_itself_is_a_root_not_a_dangling_gap`.

**Bug 80 (Medium, [audit L8](../AUDIT-2026-08-22.md#l8)): `security
add-generic-password -w` reads the password from stdin.**
(`src/email_to_disk/secrets.py`)

The value is no longer an argv token. Pinned by
`test_set_sends_the_password_on_stdin_not_argv`.

**Bug 81 (Medium): `resolve_or_exit` is the one catch for a bad config
value.** (`src/email_to_disk/settings.py`)

`cli.main` and the per-module `__main__` entry points use it. Bug 68's
named leftover. Scripts (`bench_prompt.py`, `restamp_prompt_hash.py`)
still call `resolve()` directly. Pinned by
`test_resolve_or_exit_turns_a_bad_value_into_systemexit`.

## What it deliberately left alone

**A9 (first gist vs modal).** Left as first-non-empty until a measured
query miss.

**Last-writer-wins on `export_state.json`.** ACQ-6 is the `.tmp` collision,
not two writers replacing the same destination. Still the suspected item.

**Developer scripts** still call `PipelineSettings.resolve()` bare.

**Feature 35 held.** Remote models on explicit request.

**14b and feature 29 still last.**

**`docs/AUDIT-2026-08-22.md` not rewritten.**

The Phase 4 correctness batch the audit named is finished. A9 remains a
deliberate leave.
