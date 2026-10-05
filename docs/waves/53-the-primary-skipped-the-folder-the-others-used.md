# The primary skipped the folder the others used

Wave 53: every IMAP stream under more than one account uses
`<account>/<folder>/`, and `corpus nest-mail` hops an archive that still sits
at `<account>/<period>/`. Part of the development log described in
[`docs/waves/README.md`](README.md).

---

[Wave 52](52-the-chat-sat-in-the-same-dated-folder.md) moved mail off the
archive root so a second IMAP account could be added without taking WhatsApp
and Telegram with it. `tree_for` still treated the folder slug as optional:
it was added only when `len(account.all_folders) > 1`. A primary with one
mailbox therefore landed at `<account>/<year>-<month>/`, while another
account that listed two folders landed at `<account>/<folder>/<year>-<month>/`.

That is the layout an operator with a mixed archive actually sees, and it is
wrong for the reason they named: the primary can grow extra folders too. Adding
one later would be another relocation of everything already exported under the
account slug — ACQ-1 again, one level down. Wave 52's refuse only looked at
the archive root, so `import-imap` would have re-fetched into the new folder
tree and left the UID map behind.

## What changed

Once `imap.accounts` is non-empty, `tree_for` always appends the folder slug.
A one-folder primary and a two-folder extra account now share the same shape:
`output_dir/<account>/<folder>/`. One account exporting one folder is
untouched (still straight into `output_dir`). One account exporting several
folders still uses `output_dir/<folder>/` with no account slug.

`corpus nest-mail` grows a second hop. Mail already under an account slug but
not under a folder slug moves into that account's first configured folder —
the mailbox the archive was exported from before a second stream existed —
and `.acquisition.sqlite3` moves with it. The root → `tree_for` hop from
wave 52 stays. Chat and `import-files` units stay at the archive root.

`import-imap` refuses either pending hop. The error still names
`corpus nest-mail --dry-run`.

```bash
uv run corpus nest-mail --dry-run
uv run corpus nest-mail
uv run corpus import-imap
```

`reorganize` is still the period command (month → day). Nest first, then
re-shard, if both apply.

## What it deliberately left alone

**One account, one folder still writes into `output_dir`.** The feature-10
promise that an existing single-stream archive is not moved by the mere
existence of the multi-account code stays. The folder slug appears only when
a second *account* exists, or when one account lists a second *folder*.

**Mail is not split by `metadata["folder"]`.** Everything at a shallower
stream root belongs to that account's original folder. Extra folders of the
same account already have their own trees going forward.

**Chat is not nested.** Same as wave 52: no IMAP stream, no acquisition
store.

**`reorganize` does not grow an account or folder slug.** It still changes
only the period component above a unit.

**`import-imap` still does not migrate.** The refuse stays; this command is
the operator path.

**`docs/AUDIT-2026-08-22.md` is not rewritten.** ACQ-1 remains a snapshot of
the refuse.

Open decisions #9 and #11 unchanged.

[Wave 92](92-every-stream-gets-its-own-directory-from-the-start.md) later gave one account with
one folder the same `<account>/<folder>/` tree, withdrawing the first item above. A stream's path
had depended on what else was configured, and three such edits went past the refusal
([bug 88](../bugs/export.md)).
