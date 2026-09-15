# INBOX arrived without being named

Wave 54: IMAP export walks only the folders you name in `folder` and
`folders`. INBOX is not assumed. Part of the development log described in
[`docs/waves/README.md`](README.md).

---

`ImapSettings.folder` defaulted to `INBOX`, extra accounts coerced a missing
or empty `folder` to the same value, and `export_emails` fell back to
`imap.folder` when `all_folders` was empty. Naming `folders: ["Archive"]` on
an extra account therefore also exported INBOX. The operator did not name
INBOX, and did not want it.

## What changed

The default for `folder` is empty. Extra accounts copy `folder` only when the
entry names one. `all_folders` is still `folder` then `folders`, skipping
blanks; INBOX is in that list only when one of those names it.

`import-imap` no longer invents a stream when nothing is named. An account
with a server but no folder prints that it is skipped. If every account is
empty, the command exits with `INBOX is not assumed`.

`corpus config` writes `"folder": ""` like every other default. Name INBOX
there, or in `folders`, if you want it. Existing config files that already
set `FOLDER` / `imap.folder` to `INBOX` are unchanged: that is a name.

## What it deliberately left alone

**`folder` plus `folders` is still the set, in that order.** Naming
`"folder": "INBOX"` and `"folders": ["Archive"]` still exports both. Dedup
and quote-stripping are unchanged.

**Connection defaults still inherit.** An extra account can omit `server`,
`use_ssl` and `port`. It cannot omit the mailbox name and get INBOX.

**Layout rules from [wave 53](53-the-primary-skipped-the-folder-the-others-used.md)
are unchanged.** One named folder of one account still writes into
`output_dir`. A second *named* folder introduces a folder slug. A second
account still uses `<account>/<folder>/` for every named stream.

**`docs/AUDIT-2026-08-22.md` is not rewritten.**

Open decisions #9 and #11 unchanged.
