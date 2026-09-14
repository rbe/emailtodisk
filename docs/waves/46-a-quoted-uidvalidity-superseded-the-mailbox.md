# A quoted uidvalidity superseded the mailbox

Wave 46: Phase 4 export state. A string `uidvalidity` compared unequal to the
server's int, so the export treated the mailbox as a new namespace. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

`load_export_state` caught `OSError` and `JSONDecodeError`, then called `int()`
on `schema_version` and `highest_uid_seen` and built `failed_uids` with
`int(u) for u in failed`. Well-formed JSON with the wrong types raised
`TypeError`/`ValueError` out of that guard. `uidvalidity` was copied through
with no coercion: `"9000" != 9000`, so `state_is_reusable` reported a
UIDVALIDITY change and `export_one_stream` moved every folder into
`.superseded-uidvalidity-9000`. The suspected item in
[`docs/bugs/README.md`](../bugs/README.md) had the crash; the audit named the
supersede as well.

## What changed

**Bug 75 (Medium, [audit ACQ-4](../AUDIT-2026-08-22.md#acq-4)): integer fields
in `export_state.json` are coerced, including a quoted `uidvalidity`.**
(`src/email_to_disk/archive/export_state.py`,
`src/email_to_disk/archive/storage.py`)

`as_optional_int` accepts an int, a whole float, or a digit string, and refuses
`bool` (a JSON `true` is not UIDVALIDITY 1). Unreadable values become `None` or
`0` rather than raising; a bad `failed_uids` entry is dropped, not the whole
file. The messages map is kept, so a typed failure does not start a blank
export.

Pinned by `test_string_uidvalidity_is_the_same_namespace` and
`test_ill_typed_export_state_fields_do_not_crash_the_load`.

## What it deliberately left alone

**A boolean `uidvalidity`.** Coerced to `None`. That does not fire
`uidvalidity_changed` (both sides must be set). It still fails
`state_is_reusable`, which starts a fresh export without moving folders. A
boolean is not a number we can guess.

**Concurrent writers of `export_state.json`.** Still last-writer-wins; still
the suspected item, not this wave (ACQ-6 is the `.tmp` collision).

**ACQ-5–ACQ-8, L8,** A9, and the other callers of
`PipelineSettings.resolve()`. Not this wave.

**Feature 35 held.** Remote models on explicit request.

**14b and feature 29 still last.**

**`docs/AUDIT-2026-08-22.md` not rewritten.**

**Phase 4 is not finished.** Remaining: ACQ-5–ACQ-8, L8, A9, and the
`resolve()` leftover callers.
