# SELECT encoded the folder as ASCII

Wave 56: IMAP mailbox names with non-ASCII (German umlauts) are sent as
modified UTF-7. Part of the development log described in
[`docs/waves/README.md`](README.md).

---

`import-imap` crashed on a named folder containing `ö`:

`UnicodeEncodeError: 'ascii' codec can't encode character '\xf6'`

`quote_folder` quoted the Unicode name from `imap.folders` and passed it to
`imaplib.IMAP4.select`. imaplib encodes every command argument as ASCII unless
the session has ENABLE UTF8=ACCEPT. The operator did not need a different
config spelling; the wire form was missing.

## What changed

`quote_folder` encodes RFC 3501 modified UTF-7 before quoting.
`"Büro"` is sent as `"B&APw-ro"`. ASCII names (`INBOX`,
`Tom-Fiete/Tiete_RA`) are unchanged. A LIST-copied `&APY-` name is decoded
first so it is not double-encoded. Failed SELECT still lists the server's
folders, now decoded so the operator sees the umlaut rather than the shift
sequence.

[Bug 82](../bugs/export.md).

## What it deliberately left alone

**Config stays Unicode.** Write the name the mail client shows. There is no
encoding setting, and `FOLDER` / `imap.folders` are not switched to the
`&APY-` form.

**ENABLE UTF8=ACCEPT is not used.** It is optional, it would change every
string on the session, and servers that lack it would still need UTF-7. One
path.

**`ExportState.folder` and `tree_for` keep the operator's spelling**, not the
wire token. Layout slugs still strip non-ASCII the way they already did.

**`docs/AUDIT-2026-08-22.md` is not rewritten.**

Open decisions #9 and #11 unchanged.
