# Folder and folders were the same list

Wave 55: IMAP settings have one field, `folders`. INBOX is in that list only
when you write it there. Part of the development log described in
[`docs/waves/README.md`](README.md).

---

[Wave 54](54-inbox-arrived-without-being-named.md) stopped assuming INBOX, then
kept two fields: `folder` and `folders`. The empty default on the first was
how the second could look like the whole set while a leftover `folder` still
named a mailbox. The operator asked for one list: export what was named,
nothing else.

## What changed

`ImapSettings` has `folders` and nothing beside it. Empty means none.
`all_folders` is gone; every walker (`import-imap`, `nest-mail`,
`reorganize`) reads `.folders`.

`corpus config` writes `"folders": []`. It does not offer `"folder"`.

Older spellings still join the same list, in that order: nested `imap.folder`,
flat `FOLDER`, env `IMAP_FOLDER`, and an extra account's `folder` key. A
config that already names `Tom-Fiete/Tiete_RA` as `FOLDER` keeps exporting
it. A file that names both `folder` and `folders` still exports both. A
generated file names only `folders`.

## What it deliberately left alone

**INBOX is still not assumed.** Wave 54's rule stands. Naming
`"folders": ["Archive"]` is Archive alone.

**Aliases are still read.** `imap.folder` is a known nested key so an older
config is not a C7 warning. It is not a settings field and not a generated
default.

**Layout rules from [wave 53](53-the-primary-skipped-the-folder-the-others-used.md)
are unchanged.** One named folder of one account still writes into
`output_dir`. A second named folder introduces a folder slug. A second
account still uses `<account>/<folder>/` for every named stream.

**`corpus nest-mail` from [wave 52](52-the-chat-sat-in-the-same-dated-folder.md)
is unchanged.** It hops shallower trees; it does not grow a mailbox list.

**`ExportState.folder` and unit metadata `folder` are not this key.** They
record which mailbox a stream or a unit came from. `EmailAnalysis.folder` is
still the unit directory name.

**`docs/AUDIT-2026-08-22.md` is not rewritten.**

Open decisions #9 and #11 unchanged.
