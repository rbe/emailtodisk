# The server spelled ö as two characters

Wave 57: SELECT uses the mailbox spelling LIST returned, matched by NFC
identity. Part of the development log described in
[`docs/waves/README.md`](README.md).

---

After [wave 56](56-select-encoded-the-folder-as-ascii.md), a folder named
`Tom-Fiete.Tiete_Behörden` still returned NO. The error printed the name from
config (NFC `ö`, U+00F6). LIST printed what looked like the same name
(NFD `o` plus combining diaeresis, U+006F U+0308). They are not equal, and
their modified UTF-7 encodings are not equal, so the server had never heard
of the NFC form.

This is [bug 64](../bugs/extraction.md) again, on the IMAP wire rather than
a filename. NFC-normalising the config name and SELECTing that would still
miss: the server wants *its* bytes.

## What changed

After login, `LIST` is cached on the connection. A configured name matches a
listed name when their NFC forms are equal. `quote_folder` encodes the listed
spelling. `ExportState.folder` and `tree_for` keep the operator's spelling.

[Bug 83](../bugs/export.md).

## What it deliberately left alone

**Hierarchy delimiters are not rewritten.** This server uses `.`; a config
that writes `/` still will not match. The operator already used `.`.

**Names are not case-folded.** `Rechnung` and `rechnung` stay distinct.

**ENABLE UTF8=ACCEPT is still not used.** Wave 56's leave stands.

**`docs/AUDIT-2026-08-22.md` is not rewritten.**

Open decisions #9 and #11 unchanged.
