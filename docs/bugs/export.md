# Bugs — Export

Findings scoped to the IMAP export stage — `acquire/imap.py`, `acquire/mime.py`, `acquire/attachments.py`, `archive/email_tools.py`, `archive/html_text.py`, `archive/storage.py`'s export-state/attachment-writing paths, and the folders/metadata `export` produces — and to `import-files` (`acquire/importer.py`) and `import-url` (`acquire/import_url.py`), the other acquisitions that copy files into units without a chat parser in between, and `ArchiveStorage.load_unit`'s reading of what they wrote. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Fixed: 25 · Closed: 1 · **Total: 26**

---

## Fixed

### Medium

#### 141. `import-url --cookies` drops the login cookie on a Python release that reads expiry `0` as expired

**Severity:** Medium · **Status:** Fixed ([wave 120](../waves/120-the-suite-assumed-this-machine.md)) · **Location:** `src/email_to_disk/acquire/url_login.py` — `load_cookies` — found on 21 November running the suite on the owner's machine and under Python 3.14.6

A browser or curl export writes a session cookie, the usual login cookie, with expiry `0`.
`load_cookies` left it to `MozillaCookieJar.load(ignore_expires=False)` to keep it, and the
standard library's reading of `0` differs between releases: 3.13 reads it as a session cookie, and
so does 3.14.9 (the owner's machine passed), but 3.14.6 reads it as expired in 1970 and drops it.
On such a release `--cookies` loaded an empty jar, sent no cookie, and the site's 401 read as "the
login given was not accepted" although no login had been sent. `requires-python` is `>=3.10`, so
any of them may run it.

**Fixed:** the loader reads every line (`ignore_expires=True`) and `load_cookies` decides expiry
itself: no expiry or `0` is a session cookie and is kept, a past one is dropped.
`tests/test_m7a_url_login.py::test_a_session_cookie_is_kept_whatever_the_python_release_reads_expiry_0_as`
makes the loader behave as 3.14.6's does, so it fails on the old code under any interpreter.

#### 139. `import-url` keys a page's documents by name alone, so two linked files of one name count as one in its identity

**Severity:** Medium · **Status:** Fixed ([wave 116](../waves/116-what-each-module-left-was-still-on-the-list.md)) · **Location:** `src/email_to_disk/acquire/import_url.py` — `document_digests` and the identity built from it — found on 17 November while making the importers agree (module 7)

A page linking `/2023/bescheid.pdf` and `/2024/bescheid.pdf` stored both files, but recorded one
`document_digests` entry under `bescheid.pdf`, so one file's bytes were not in the unit's identity.
Replacing that file on the site and importing the page again said "Already imported". It is
[RC12](../AUDIT-2026-09-28.md#rc12)'s defect, which [wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md)
fixed for `import-files` only.

**Fixed** as RC12 was: a name two documents share is keyed by its URL, so each file's bytes count.
A page whose document names are all different keeps exactly the identity it had (a literal value
is pinned in `tests/test_m7a_importers_agree.py`); a page that held two files of one name gets a
new identity, so importing it again files a second unit beside the old one.

### High

#### 100. Two messages that share a Message-ID and a body but differ by attachment are filed as one, and the second `.eml` replaces the first

**Severity:** High · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/acquire/imap.py` — the content digest is `digest_text(body_text)` (line 585 on 15 November) — filed from the [22 August audit](../AUDIT-2026-08-22.md#acq-3) (ACQ-3)

The digest that decides whether an arriving message is one already on disk covers the body text
and not the attachments. Two invoices sent under one Message-ID with the same covering text land in
one folder, and the second message's `.eml` overwrites the first's. The audit reproduced it; its
register holds the reproduction. The digest was still the body alone when the audit's banner was
checked on 9 November, and on 15 November.

**Fixed** (13 November 2026), without changing what `content_digest` or `message_identity` mean: every export on disk stores them, and redefining either would make every re-export of an existing mail look like a different message and fork it. Instead `unit_metadata.json` gains `attachments_digest`, one digest over every attachment's declared name and decoded bytes, inline images included, in no particular order; a message with none records a value too (`archive/identity.digest_attachments`, `acquire/imap.attachments_digest`). A folder is reused only when both digests agree. For a folder exported before the field, the digest is read from that folder's own `email.eml` (`imap.folder_attachments_digest`), so it is protected too; a missing or unreadable `.eml` counts as unknown and keeps the reuse it always had. The payload rule is `acquire/attachments.attachment_payload`, shared by the writer and the digest. Pinned in `tests/test_imap_attachment_identity.py` (two invoices get two folders, both `.eml` byte-exact; an old folder is not overwritten by a different attachment; an old folder without its `.eml` and a genuine re-export are still reused) and `tests/test_identity.py`. Not recoverable: an `email.eml` already replaced before this fix; the attachment files may survive beside it with a `_2` suffix.

### Low

#### 101. `dedupe --apply` compares Message-ID and body only, so a copy with different attachments can be superseded

**Severity:** Low · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/acquire/duplicates.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rc19) (RC19)

The same blind spot as bug 100, in `dedupe`: two folders whose Message-ID and body agree are
treated as copies whatever their attachments, so `--apply` can supersede one that holds a
document the other lacks. The review marked this plausible from reading; it was not run.

**Fixed** (13 November 2026). A group is acted on only when bodies and attachments both agree. The attachments digest is the recorded `attachments_digest`, or read from the folder's `email.eml` (`imap.folder_attachments_digest`, the export's own fallback), so older exports are protected too; one that cannot be read counts as a disagreement. The report says why a group was left alone ("whose attachments DIFFER", "whose attachments could not be read for N copies"). Pinned in `tests/test_duplicates.py`.

### Critical

#### 17. `message/rfc822` parts without a filename are dropped entirely — forwarded mail vanishes

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

A `message/rfc822` part has maintype `message`, so `collect_body` never used to recurse into it and matched neither `text/plain` nor `text/html` — it returned `("", "")`. `is_attachment_part` only fired on an explicit `Content-Disposition: attachment` or a filename, so "forward as attachment" without either was invisible to `attachment_parts` too. The forwarded body, its attachments, and its headers ended up nowhere but `email.eml`, which no downstream stage parses.

Current source (`acquire/mime.py`, `sub_message`/`forwarded_text`) recurses into `message/rfc822` explicitly, ahead of the attachment check (`collect_body`), and inlines the forwarded content into `message_body.txt` behind a literal delimiter:

```
message_body.txt =
See attached forwarded mail.

--- Forwarded message ---
From: sender@orig.com
To: me@x.com
Date: Tue, 1 Jan 2025 09:00:00 +0100
Subject: Kuendigung

Wir kuendigen den Vertrag fristgerecht zum 31.12.2025. Betrag offen: 12.345,67 EUR.
--- End of forwarded message ---
```

**New behaviour worth knowing:** the delimiters are the literal constants `FORWARDED_OPENING = "--- Forwarded message ---"` / `FORWARDED_CLOSING = "--- End of forwarded message ---"` (`acquire/mime.py`), with `From`/`To`/`Cc`/`Date`/`Subject` reproduced in between (`_FORWARDED_HEADERS`). A forwarded message's own attachments are still written to disk as ordinary attachments (`msg.walk()` recurses through the `message/rfc822` part). A forward-as-attachment (named `fwd.eml`) gets *both* treatments — the `.eml` is written to disk **and** its text is inlined into the body — verified directly. Probe: `probe-export/p1.py` (adapted).

#### 18. `html_to_text` returns `""` for any document with an unclosed `<head>` or `<style>` — the email disappears from analysis

**Severity:** Critical (was) · **Status:** Fixed, verified in current source — and the fix is at the class level

Previously `_skip_depth` was raised by `<head>`/`<style>`/`<script>`/`<title>` and only lowered by the matching end tag; `HTMLParser` does no implicit-close inference, so an unclosed `<head>` left the skip region open for the rest of the document and discarded every `handle_data` call.

Current source (`archive/html_text.py`) is a genuine rewrite, not a single-tag patch: skip regions are tracked as a stack (`_SkipRegion`) closed either by content-model exclusion (`_end_regions_not_holding` — any start tag illegal inside the open region's content model closes it, mirroring how a browser implicitly closes `<head>` at the first non-metadata element) or explicitly by its own end tag, **and** anything still open at end-of-document is recovered and re-parsed rather than discarded (`_recover_unbounded_regions`).

Tested beyond the two originally-reported cases to confirm this generalises rather than patching the reported instance:

```
missing </head>              -> real body text recovered, non-empty
unclosed <style>              -> real body text recovered, non-empty
unclosed <script>             -> real text after the script recovered
unclosed <title> (no <head>)  -> real body text recovered
nested unclosed <head><style> -> real body text recovered
```

All five produce the real body text; none return `""`. This closes the specific case bug 18 reported *and* the class it belongs to — worth stating plainly given this project has twice before fixed one reported instance of an `html_to_text` defect while leaving the mechanism-level bug in place. Bug 12, in this same file, was the standing counter-example when that was written — it has since been closed the same way, with a mechanism rather than a special case, in two passes. Probe: `probe-export/p4.py`, `p5.py` (adapted).

### High

#### 24. Every message without a `Cc` header gained a phantom recipient literally named `No_Subject`

**Severity:** High (was) · **Status:** Fixed, verified in current source

`decode_header_str` used to return the sentinel `"No_Subject"` for any missing header — correct for `Subject`, wrong for `From`/`To`/`Cc`, all of which called it, and `"No_Subject"` was truthy so `getaddresses(["No_Subject"])` fabricated a participant.

Current source (`archive/email_tools.py`) gives `decode_header_str` a `default: str = ""` parameter; the `"No_Subject"` sentinel is now passed only at the `Subject` call site (`acquire/imap.py`). `archive/units.py` (`_read_addresses`) calls it with no `default`, so a missing `From`/`Cc` decodes to `""` and is skipped.

```
no From, no Cc header:
  sender: ''   recipients: ('Bob <bob@example.com>',)
  header_participants() -> no "No_Subject" participant anywhere
```

Probe: `probe-export/p2.py` (adapted).

#### 25. `decode_part_text` silently deleted every non-ASCII character from a body mislabelled `us-ascii`

**Severity:** High (was) · **Status:** Fixed, verified in current source

The old charset fallback ladder decoded with `errors="ignore"` on the first candidate, so the declared label always "succeeded" by dropping bytes it couldn't map — a body declared `us-ascii` that actually carried UTF-8 lost every accented character and currency symbol silently.

Current source (`acquire/mime.py`, `_decode_candidates`/`decode_part_text`) tries every candidate with `errors="strict"` first, and — the key change — tries UTF-8 *ahead of* the declared label whenever that label matches `_UNRELIABLE_CHARSET` (`us-ascii` and the single-byte legacy sets); `errors="replace"` is only a later fallback.

```
us-ascii mislabel -> 'Kündigung: Betrag 12.345,67 € – Grüße'   (was: 'Kndigung: Betrag 12.345,67   Gre')
no charset at all -> 'Kündigung: Betrag 12.345,67 € – Grüße'   (identical either way, as expected)
```

Probe: `probe-export/p3.py` (adapted).

#### 26. A UIDVALIDITY change no longer duplicates the entire mailbox on disk

**Severity:** High (was) · **Status:** Fixed, verified in current source

Previously, state was correctly discarded on a UIDVALIDITY change but nothing removed or superseded the old folders, so `list_email_dirs()` returned both the old and new copies and every message was analysed twice.

Current source adds `ArchiveStorage.supersede_unit_dirs` (`archive/storage.py`) and calls it from `export_one_stream` exactly when `uidvalidity_changed(...)` is true (`acquire/imap.py`), moving (never deleting) the previously-exported folders into a hidden holding directory before the new UIDs are issued. `list_unit_dirs`/`find_convertible_attachments` both skip any path with a dot-prefixed component (`_is_hidden`), so the superseded copy is out of every later stage while remaining on disk for the user.

```
UIDVALIDITY 9000 -> 9001, same 2 logical messages, new UIDs 101/102:
  "Moved 2 superseded message folder(s) into .superseded-uidvalidity-9000/."
  list_email_dirs():            2025-03/..._Rechnung_102, 2025-03/..._Vertrag_101   (2 dirs, not 4)
  raw rglob (incl. hidden):      .superseded-uidvalidity-9000/2025-03/..._Rechnung_2, .../..._Vertrag_1,
                                  plus the two new dirs above
  state.messages:                only the two new UIDs
```

**New behaviour confirmed exactly as expected:** the holding directory is named `.superseded-uidvalidity-<old-uidvalidity>/` (label built as `f"uidvalidity-{state.uidvalidity}"`, `acquire/imap.py`, prefixed with the constant `SUPERSEDED_DIR_PREFIX = ".superseded-"` at `archive/storage.py`). Nothing is deleted — `Path.rename`, not remove. This mechanism is narrower than bug 7's fix would need to be: it fires only on a detected UIDVALIDITY change, not on every case where a folder name becomes unstable (see bug 7, still Open, for the case it doesn't cover). Probe: `probe-export/p10.py` (adapted).

#### 27. HTML content is no longer discarded whenever a degenerate `text/plain` stub exists

**Severity:** High (was) · **Status:** Fixed, verified in current source

The old HTML→text fallback only fired when the plain body was *entirely* empty, so a placeholder plain part ("please use an HTML-capable reader") always won, and the real HTML content was lost for analysis.

Current source (`acquire/mime.py`, `prefer_html_rendering`/`_shared_word_fraction`) no longer requires the plain part to be empty — it compares vocabulary overlap and relative length between the plain and HTML-derived renderings, and prefers the HTML rendering when the plain part shares too little vocabulary with it (a placeholder) or is much shorter.

```
message_body.txt -> 'Sehr geehrte Frau Meyer,\n\nwir bieten Ihnen den Vertrag zu 84.500 EUR netto an, gueltig bis 30.04.2025.\n\nMit freundlichen Gruessen'
result: has_html_body=True body_from_html=True body_chars=129
```

The real offer text (amount, validity date) now reaches `message_body.txt`; the placeholder sentence is discarded instead. Probe: `probe-export/p12.py` (adapted).

#### 82. A mailbox name with `ö` could not be SELECTed

**Severity:** High · **Status:** Fixed

`quote_folder` quoted the name the operator wrote and handed it to `imaplib.IMAP4.select`. imaplib encodes every command argument with `self._encoding`, which starts as `ascii`. A folder whose name contains `ö` (`'\\xf6'`) therefore raised `UnicodeEncodeError` before the server saw SELECT.

There is nothing to configure. `imap.folders` holds the name the mail client shows; JSON is already UTF-8. The wire form is IMAP modified UTF-7 (RFC 3501 §5.1.3). `quote_folder` now encodes that, so `"Büro"` is sent as `"B&APw-ro"` and still encodes as ASCII. An already-encoded LIST copy is decoded first so it is not double-shifted. `ExportState.folder` and `tree_for` keep the Unicode spelling.

ENABLE UTF8=ACCEPT was considered and not taken: it is optional, it changes the whole session encoding, and a dual path would mis-encode on servers that do not offer it. Modified UTF-7 is the IMAP4rev1 mailbox encoding.

Pinned by `test_quote_folder` (`Büro`, `ö`, `a&b`), `test_imap_utf7_round_trips`, `test_quote_folder_accepts_an_already_encoded_name`, and `test_a_folder_with_an_umlaut_is_selected_as_modified_utf7`. Closed as [wave 56](../waves/56-select-encoded-the-folder-as-ascii.md).

#### 83. SELECT used `ö` while the server listed `o` plus a combining accent

**Severity:** High · **Status:** Fixed

The same mailbox as bug 82, after the UTF-7 fix. Config.json held NFC `Behörden` (`ö` = U+00F6). LIST returned NFD `Behörden` (`o` = U+006F, combining diaeresis = U+0308). They NFC-normalise to the same string and look identical; they are not equal, and the modified UTF-7 forms differ, so SELECT returned NO.

The same class as [bug 64](extraction.md) (filename lookup). The fix is not "always NFC": SELECT must use the **server's** spelling. After login, LIST is cached, names are matched by NFC identity, and `quote_folder` encodes the LIST name. `ExportState.folder` keeps the operator's spelling.

Pinned by `test_select_uses_the_servers_unicode_spelling` and `test_mailbox_from_list_line`. Closed as [wave 57](../waves/57-the-server-spelled-o-as-two-characters.md).

#### 88. Three config edits moved a mail stream past `import-imap`'s refusal

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/settings.py` (`tree_for`), `src/email_to_disk/archive/nest_mail.py` (`pending_nest`)

`tree_for` put a stream at the archive root, at `<folder>/` or at `<account>/<folder>/` depending on how many accounts and folders were configured. A config edit could therefore move a stream that already existed. `export_one_stream` loads its acquisition state only from `tree_for`, so after such a move the next export starts that stream again from UID 1. The units already on disk stay where they are, and every later stage reads both copies. That is the fork ACQ-1 refuses, and `refuse_relocating_existing_mail` knew two of the moves: mail at the root, and mail at `<account>/<period>/`. Three more went through without a refusal, and `nest-mail` had nothing to do for any of them:

```
one account, INBOX + Sent; a second account added   INBOX/                   -> user-example.invalid/INBOX/
one account, INBOX + Sent; Sent dropped             INBOX/                   -> archive root
two accounts; the primary given label "work"        user-example.invalid/INBOX/ -> work/INBOX/
pending_relocations: []   plan_nest: nothing to do   import-imap: not refused
```

**Fix.** `tree_for` is always `<output_dir>/<account>/<folder>/`, so the first two edits no longer move anything. The guard and `nest-mail` share one plan (`pending_nest`) that covers every shape the old rule wrote: the root, `<account>/<period>/` and `<folder>/`. It also covers the directory an account had before a label was added. Such a tree is identified by the server and folder its store records, and by a directory named what the account is called without its label. A tree that could belong to more than one stream is named, never moved. That includes a label changed from one value to another, which looks exactly like an account replaced on the same server and folder. Moving in that case would file one login's mail under another's directory. `reorganize` refuses while anything is pending. The workshop shows the refusal as a 409 carrying its own text.

Pinned by the three scenarios run end to end through the fake IMAP server in `tests/test_mail_exporter.py`: refused, `nest-mail`, then an export that fetches nothing already held. Also by `test_a_label_added_moves_the_tree_its_username_named`, `test_a_label_changed_to_another_is_named_not_moved` and `test_an_account_replaced_on_the_same_server_and_folder_is_named_not_moved` in `tests/test_nest_mail.py`, and by `tests/test_reorganize_nesting.py` and `tests/test_serve_import_refusal.py`. Closed as [wave 92](../waves/92-every-stream-gets-its-own-directory-from-the-start.md).

### Medium

#### 48. Listing messages walked everything inside them, at the start of every stage

**Severity:** Medium (was) · **Status:** Fixed, verified by comparison against the old implementation

`MailboxStorage.list_email_dirs` was `rglob("*_*")` filtered to directories. `rglob` descends unconditionally, so listing 434 message folders first enumerated every attachment, every converted Markdown file and every sidecar inside them — and `summarize`, `render`, `dedupe` and `budget` all begin by calling it.

Found while investigating why `budget` never returned. It was not only `budget`: a single `os.scandir` of this archive's root blocked for **over 20 seconds** (the volume is synced, and enumeration is not free there), and a full-tree walk multiplies that by every directory in it. The pipeline was paying it four times over.

A second, quieter fault came with it: a directory *inside* a message folder whose name contains an underscore was returned as a message. Every stage would then treat it as one — analysed, counted, timelined.

**Fix:** `os.walk` with pruning. Hidden directories (the `.superseded-` holding areas) are dropped before descent, and a directory that matches is recorded and then pruned — a message folder cannot contain another message. Still a walk rather than a fixed two-level scan, because the layout is `<root>/<YYYY-MM>/<message>` *today* and finding messages should not be the thing that breaks if that changes.

Verified by running both implementations over a synthetic tree covering all five shapes (message, message at root, month folder, attachment subfolder with an underscore, hidden superseded copy). Identical output except the attachment subfolder, which the old one returned and which was never a message.


#### 7. `--full` re-export of a message with no `Date` header created a second folder for the same UID

**Severity:** Medium (was) · **Status:** Fixed, verified by test

A missing `Date` header synthesises a timestamp from `datetime.now()`, which becomes part of the folder name. `--full` set `existing = None` unconditionally for every UID, so a re-export of the same Date-less message landed in a freshly-named folder every time. The old folder stayed on disk and `list_email_dirs()` still returned it, so the message was analysed twice.

```
2026-08-09_1827_Kein_Datum_7
2026-08-09_1845_Kein_Datum_7      <- same UID 7, second folder
state.messages: {'7': '2026-08/2026-08-09_1845_Kein_Datum_7'}
```

Not fixed by bug 26's UIDVALIDITY-supersede mechanism — `supersede_exported_dirs` is only called from the `uidvalidity_changed(...)` branch; a plain `--full` re-export with an unchanged UIDVALIDITY took neither that branch nor any other path that moved the old folder aside. Bugs 7 and 26 were the same underlying shape (a folder name encodes something unstable) but only the UIDVALIDITY trigger got a fix.

**Fix:** `export_emails` keeps the recorded UID → folder mapping across the `--force` state reset and passes it to `process_single_email` as `reuse_dir`; a message whose folder is still on disk is written back into it rather than into a newly derived name. This restores what `--full` already documented ("overwriting what is already on disk") — the synthesised timestamp was what defeated it.

Three details decided with it:

- **Reuse is by recorded path, not by re-deriving a stable name.** The date is the instability we know about; the sanitised subject is another, and bug 26 was a third. A recorded name is immune to all of them.
- **The synthesised date is read back from the old `export_metadata.json` rather than re-invented**, so the metadata and the folder name do not tell different stories about when the message is filed. A later stage reads one and a human reads the other.
- **Never reused after a UIDVALIDITY change or a different mailbox.** Those UIDs no longer identify those messages and their folders have just been moved aside; writing into them is precisely what superseding exists to prevent.

Verified by six tests, of which the interesting two are the ones about not over-applying it: a UIDVALIDITY change still gets a fresh folder, and a folder the user deleted is recreated rather than skipped. Reproducing it at all needed a pinned clock — the folder name has minute resolution, so back-to-back runs collide harmlessly, which is why this survived so long.

**The class is now closed at the root too.** This fix reuses the folder recorded for a *UID*; [feature 5](../features/05-content-addressed-message-identity.md) records what makes a folder *this message* and reuses it whichever UID it arrives under, which is the same repair from the angle [bug 26](#) approaches it from.


#### 8. Raw 8-bit bytes in a `filename` parameter become U+FFFD in the attachment name

**Severity:** Medium (was) · **Status:** Fixed, verified through the export path

`decode_header_str` handles RFC 2047 encoded words, but a filename sent as raw 8-bit bytes (common from older/misconfigured clients) was already mangled to replacement characters by the time `msg.get_filename()` returned it, because the message was parsed with the default Compat32 policy. Content was intact; the name — which `SourceRef.file` cites — was not, so an extracted fact pointed at a filename that existed nowhere and verification could not load its source.

**The entry's own suggested fallback was refuted before the fix was chosen.** It offered "or re-encode via `latin-1`/`surrogateescape` and re-decode as UTF-8 when it round-trips" as an alternative to changing the policy. That cannot work: U+FFFD is a lossy substitution, so the original bytes are gone before any downstream code sees the name. Measured both ways on the same message:

```
compat32   -> 'R��sum��.pdf'   repair attempt: UnicodeEncodeError (bytes already gone)
default    -> 'Résumé.pdf'               correct
```

So the policy is the fix, and there is no in-place alternative. `mail_exporter.MESSAGE_POLICY = email.policy.default` is now used at both parse sites (`:696`, `:939`).

**A stricter parser was not allowed to become a new way to lose a message.** Before switching, both policies were run over the malformed shapes this pipeline has to survive — no headers at all, unterminated boundary, unknown charset, null bytes in a header, empty input. Neither raises on any of them, and subjects, dates, addresses, threading headers and decoded payloads come back identical under both.

**One genuine behaviour difference, and where it was handled.** Compat32 *dropped* undecodable bytes in a Message-ID; `policy.default` replaces them with U+FFFD, which changed `abc@example.invalid` to `abc��@example.invalid` and broke `test_a_malformed_message_id_does_not_abort_the_export`. Fixed at `_strip_id_brackets` (`:552`) rather than at the parse site, so Message-ID, In-Reply-To and References are all normalised identically and threading still matches — a message identifier is opaque, so a replacement character in one carries no information worth keeping. Two ids differing *solely* in undecodable bytes still collapse together, but they collapsed under Compat32's dropping too, so this is not a new collision.

Covered by `test_raw_8bit_attachment_filename_survives_export`, which drives a real export and was confirmed to fail under the old policy.

#### 75. A string `uidvalidity` looked like a new mailbox, and a wrong type crashed the load

**Severity:** Medium · **Status:** Fixed, verified in current source

`load_export_state` caught `OSError`/`JSONDecodeError`, then called `int()` on
`schema_version` and `highest_uid_seen` and `[int(u) for u in failed]`. Those sat
outside the guard, so well-formed JSON with the wrong types killed the command.
`uidvalidity` was stored as given: `"9000" != 9000`, so `state_is_reusable`
reported a UIDVALIDITY change and the export superseded the whole mailbox.

Current source coerces integer fields through `as_optional_int` — a quoted
`"9000"` is 9000, a JSON `true` is not 1, an unreadable `highest_uid_seen`
becomes 0 without dropping the messages map. Pinned by
`test_string_uidvalidity_is_the_same_namespace` and
`test_ill_typed_export_state_fields_do_not_crash_the_load`. Closed as
[wave 46](../waves/46-a-quoted-uidvalidity-superseded-the-mailbox.md) (audit ACQ-4).

#### 76. `dedupe` missed a duplicate whose Message-ID was spelled two ways

**Severity:** Medium · **Status:** Fixed, verified in current source

`_message_id` took metadata with `str.strip()` (angle brackets kept) and the `.eml` with
`BytesHeaderParser()` under Compat32. Export stores `parse_message_id` under `policy.default`.
`<same@example.test>` and `same@example.test` were two keys, so the command missed the pair it
exists to find.

Current source runs both sources through `parse_message_id` under `MESSAGE_POLICY`. Pinned by
`test_bracketed_and_bare_ids_are_the_same_message`. Closed as
[wave 47](../waves/47-the-two-spellings-were-two-messages.md) (audit ACQ-5).

#### 77. Two concurrent `atomic_write_text` calls shared one `.tmp` and crashed

**Severity:** Medium · **Status:** Fixed, verified in current source

The temp sibling was `path.name + ".tmp"`. Two writers to the same destination clobbered that
file; the second `replace` then raised `FileNotFoundError`. The filed suspicion was last-writer
clobbering; the mechanism is a crash.

Current source names the temp `{name}.{pid}.{hex}.tmp` and unlinks it if the write does not
finish. Last-writer-wins on the destination is unchanged. Pinned by
`test_two_writes_to_the_same_path_do_not_crash_each_other`. Closed as
[wave 47](../waves/47-the-two-spellings-were-two-messages.md) (audit ACQ-6).

#### 95. `import-files` imports what sits inside a hidden directory, such as `.git/config`

**Severity:** Medium · **Status:** Fixed ([wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md)) · **Location:** `src/email_to_disk/acquire/importer.py` — `_is_importable` (line 135; the dotfile test at 159) and `_unit_files` (line 167) — filed from the [2 November review](../AUDIT-2026-11-02.md#n9); first recorded as [A7-chat](../AUDIT-2026-08-22.md#a7-chat) in the 22 August audit and tracked nowhere since

**Mechanism.** `_unit_files` collects a unit with `sorted(directory.rglob("*"))`, which descends into every subdirectory, hidden ones included. `_is_importable` then refuses a dotfile by its own name only: `if name.startswith("."): return False`. A file *inside* a hidden directory has an ordinary name (`config`, `HEAD`, `pyvenv.cfg`), so it passes. The top level is safe because the unit directories themselves are filtered; the depth is not.

**Evidence.** A hermetic probe (`plan_import` only, nothing copied) over a unit folder holding `letter.txt`, `.hidden.txt`, `.git/config` and one symlink printed `.git/config`, `letter.txt` and the link as the unit's documents. `.hidden.txt` was refused. A unit folder that is a checkout, or holds a `.venv`, brings hundreds of such files, and the size guard (`MAX_FILES_PER_UNIT`) then refused the user's real folder for files that were never theirs, as the audit described.

**Fixed.** `_unit_files` walks with `os.walk` and prunes every directory whose name starts with `.`, the rule `iter_unit_dirs` uses, reading the folder's `.sidecars.json` claims once per directory as before. A non-hidden subdirectory (`drafts/letter.txt`) still comes in, and the files come back in the same sorted order, so a unit's identity is computed as before. Pinned by `test_a_hidden_directory_inside_a_unit_is_not_imported`, `test_a_hidden_directory_does_not_count_against_the_size_guard`, `test_a_subdirectory_that_is_not_hidden_still_comes_in` and `test_a_sidecar_the_folder_claims_stays_out_at_any_depth`. A folder imported before the fix that held a hidden directory gets a new identity, so re-importing it adds one unit beside the old one.

#### 96. `import-files` follows a symlink and copies the file it points at, from anywhere

**Severity:** Medium · **Status:** Fixed ([wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md)) · **Location:** `src/email_to_disk/acquire/importer.py` — `_unit_files` (`path.is_file()`, line 171), `plan_import`, and the copy in the import loop (`shutil.copy2(path, destination)`, line 304) — filed from the [2 November review](../AUDIT-2026-11-02.md#n9); first recorded as [A8-chat](../AUDIT-2026-08-22.md#a8-chat) in the 22 August audit and tracked nowhere since

**Mechanism.** `Path.is_file()` follows symlinks, and `shutil.copy2` copies the target's bytes by default (`follow_symlinks=True`). Nothing in `acquire/` asked `is_symlink()`. So a link inside the source folder imported whatever it pointed at — outside the folder the operator named, under the link's name, and with no trace in `unit_metadata.json` that it came from elsewhere. Run with `--process --remote PROVIDER`, that file was then converted and sent to the hosted model with the rest of the unit. `plan_import` asked `is_dir()` of a top-level entry, which follows a link too, so a linked folder became a unit of whatever it pointed at.

**Fixed.** No link is followed, file or directory, at the top or at any depth: `plan_import` refuses a top-level link before asking `is_dir()`, and `os.walk` does not descend into a linked directory. Links are collected on `ImportPlan.links` and the run prints, in a dry run too: `⚠️  Skipping N symlink(s): import-files follows no symlink. Copy what a link points at into the folder to import it.` A folder holding nothing but links no longer says it holds no documents. This matches `archive/chat_exports.py`, which already refused a symlinked page. Pinned by `test_a_symlink_inside_a_unit_is_left_out_and_counted`, `test_a_symlinked_directory_is_not_followed_at_any_depth`, `test_a_folder_of_nothing_but_links_says_so` and `test_a_hidden_link_is_passed_over_like_any_hidden_entry`.

#### 97. `load_unit` raises on a directory whose name ends in `.md`

**Severity:** Medium · **Status:** Fixed ([wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md)) · **Location:** `src/email_to_disk/archive/storage.py` — `ArchiveStorage.load_unit` and `find_markdown_files` — found on 8 November while checking the 22 August audit's EXT-3

**Mechanism.** `load_unit` read every `unit_dir.glob("*.md")` match with `read_text`, and `import-files` keeps a folder's shape, so a unit can hold a directory called `notes.md`. That raised `IsADirectoryError` and the unit could not be loaded by `summarize`. The body check had the same shape: `message_body.txt` was read when it `exists()`, a directory included. `find_markdown_files`, the list `translate` works from, kept such a directory too; the translator caught the `OSError`, so it did not crash, but it recorded a failed translation for it on every run.

**Fixed.** All three take regular files only (`is_file()`). The other glob in the file, `_attachment_candidates`, already did. Pinned by `test_a_directory_named_like_markdown_is_not_read_as_a_document`, `test_a_directory_named_like_the_body_is_not_read_as_the_body` and `test_a_directory_named_like_markdown_is_not_offered_for_translation`.

### Low

#### 12. `<pre>` content loses all indentation, and nested `<pre>` closes early

**Severity:** Low (was) · **Status:** Fixed, in two passes, verified in current source

`_pre_depth` correctly suppressed whitespace collapsing during parsing, but `_normalise_whitespace`
then ran `line.strip(" \t")` over *every* line of the finished document, undoing the `<pre>`
handling after the fact. Separately, a nested `<pre>` emitted a stray paragraph break on the inner
close.

**The indentation half (commit `75ef5fb`).** Top-level `<pre>` regions are now wrapped at parse
time in the private-use-area sentinels `_PRE_START`/`_PRE_END` (`html_text.py:96-102`), and
`_normalise_whitespace` (`:281-315`) stashes each sentinel-delimited region behind a
single-character placeholder before the line-stripping pass and restores it verbatim afterwards.
The sentinel choice is load-bearing and the comment says why: private-use code points cannot occur
in real mail, are single non-whitespace characters (so the collapsing and stripping regexes step
over them), and need no escaping inside a regex. The `text.strip()` deliberately runs *before*
restoration (`:283-312`), so a document that begins or ends inside a `<pre>` does not lose its
leading indentation to the outer strip.

**The nested half (commit `4f6cf12`).** The remaining defect was that both `<pre>` tags emitted a
paragraph break unconditionally, and inside a sentinel-protected region those breaks were preserved
verbatim — the first fix's own protection turned a cosmetic break into a durable one. Only the
outermost `<pre>` is a block boundary now: `handle_starttag` breaks and opens the sentinel only at
`_pre_depth == 0` (`:172-180`), and `handle_endtag` closes the sentinel and breaks only when the
depth returns to 0, returning early otherwise (`:219-227`).

```
<pre>def f():\n    return 1\n        deeper\n</pre>  ->  'def f():\n    return 1\n        deeper\n'
<pre>outer <pre>inner</pre> after</pre>              ->  'outer inner after'
```

Both verified by calling `html_to_text` directly against current source; the first previously gave
`'def f():\nreturn 1\ndeeper'` and the second `'outer \n\ninner\n\n after'`.

**This closes the criticism the entry itself raised, and it is worth recording that it closed the
way the entry wanted rather than by patching the reported case.** The entry's sharpest point was
not the missing indentation: it was that `html_text.py` had just received a genuine class-level fix
for bug 18 while a different defect in the same module survived, which is the `<meta>`-regression
pattern this project had already hit twice. The repair is a mechanism — a marked region that
whitespace normalisation is structurally unable to touch — not a special case for `<pre>`, and the
second pass then had to fix the interaction the mechanism itself created. That sequence is the
honest version: the class-level fix was right, and it still took a second look to be complete.
Probe: `probe-export/p4.py`.

#### 13. `export_metadata.json` recorded `body_from_html: true` alongside `body_chars: 0`

**Severity:** Low (was) · **Status:** Fixed, verified in current source

`body_from_html` used to be set as soon as the HTML branch was entered, before checking whether conversion produced anything, so a total conversion failure was recorded as a successful zero-length body.

Current source (`acquire/mime.py`, `extract_body_and_attachments`) sets `result.body_from_html = True` only inside the branch that assigns `body = from_html`, and `prefer_html_rendering` itself returns `False` immediately when `from_html` is empty — so the flag can no longer be `True` while `body` is empty. A warning was also added for the genuinely-empty case (`has_html_body and not body`).

```
degenerate/unbounded HTML that legitimately yields no text:
  ExtractionResult(has_html_body=True, body_from_html=False, body_chars=0)
  WARNING: message has an HTML body but no readable text could be extracted from it - no message_body.txt written
```

`body_from_html: true` with `body_chars: 0` can no longer occur. Probe: `probe-export/p5.py` (adapted).

#### 98. One unreadable link on a page aborted the whole `import-url`

**Severity:** Low · **Status:** Fixed ([wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md)) · **Location:** `src/email_to_disk/acquire/import_url.py` — `attachment_urls` — found while fixing the 28 September review's RC20

**Mechanism.** `attachment_urls` joined every `href` and `src` on the page with `urljoin`, which raises `ValueError` on a link no URL parser can read (`https://[oops/x.pdf`: "Invalid IPv6 URL"). Nothing caught it, so one malformed link stopped the import before anything was written.

**Fixed.** A link that does not parse is dropped, like any other link that is not a document. Pinned by `test_a_link_no_parser_can_read_is_dropped_not_fatal` in `tests/test_import_url.py`.

---

## Closed — by decision

### Low

#### 102. A header in raw 8-bit latin-1 loses its non-ASCII letters

**Severity:** Low · **Status:** Closed by decision, 15 November (the Subject was fixed in [wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md)) · **Location:** `src/email_to_disk/archive/email_tools.py` — `decode_header_str` decodes with `errors="ignore"` — filed from the [28 September review](../AUDIT-2026-09-28.md#rc24) (RC24)

A raw latin-1 `Subject` decoded to `K�ndigung`.

**Fixed.** The Subject is read from its arriving bytes, so it is exported as written.

**Kept, by decision.** `decode_header_str` still drops what it cannot decode. It also decodes the
Message-ID behind the `mid:` identity and the forwarded headers inside the content digest, so
changing it would change identities already on disk. A header other than the Subject read through
it keeps the loss. The owner decided on 15 November to keep it as it is. Reopen only together with
a plan for the identities it would move. A comment at the `errors="ignore"` in `decode_header_str`
says so, where a reader would look.
