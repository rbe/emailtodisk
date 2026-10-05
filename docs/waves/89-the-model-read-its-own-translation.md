# The model read its own translation

Wave 89: three High findings of the [28 September review](../AUDIT-2026-09-28.md) that are
Phase-0-sized and belong to no phase: [RV3](../AUDIT-2026-09-28.md#rv3),
[RC8](../AUDIT-2026-09-28.md#rc8) and [RC9](../AUDIT-2026-09-28.md#rc9). The fourth in that group,
[RW4](../AUDIT-2026-09-28.md#rw4), shipped with the index in
[wave 87](87-a-day-belonged-to-whoever-ran-the-import.md). Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

Three places where the archive lost something, or invented it, and said nothing:

- **RV3.** The loader decided whether a Markdown file was a translation from its name and the
  languages configured *now*. Translate a unit's summary into French, drop French from the
  configuration, and `unit_summary_French.md` became an analysis source. The model extracted
  from its own translation, and those quotes "verified" against it.
- **RC8.** At export, a part that was not text and had no filename and no disposition was neither
  body nor attachment, and vanished. A message that was only such a part reported its body as
  `empty`: "nothing was lost, because there was nothing to convert". At conversion, a file no
  extractor reads was neither converted nor counted.
- **RC9.** Address headers were decoded whole and then parsed. `=?utf-8?q?Schmidt=2C_Anna?=`
  became `Schmidt, Anna`, and the comma, now bare, split the list: the sender lost the address,
  and a recipient became two people.

## What changed

**A translation is recognised by its own record** (RV3).

- The front matter the translator writes on every file it produces moved from
  `analysis/translator.py` to `archive/translation_record.py`, where every reader below the
  translate stage can reach it. The translator imports it unchanged.
- `load_unit` skips a Markdown file carrying that record, whatever its name and whatever is
  configured.
- It asks after acquisition's record and the sidecar manifest, as every rule there does. A file
  `import-files` brought in is the user's document, whoever once wrote it.
- The index records such a file as `generated`, so a knowledge unit's full-text index no longer
  treats it as source text.
- `report`'s test for "is there text to analyse" agrees with the loader. It reads at most the
  first 4,096 characters of a Markdown file the name rules call an input, and only in a folder
  with no body.
- On the old code, five of the eight new tests fail: a summary's translation and an imported
  note's translation were both read as sources. The three guards pass on both.

**Nothing an email carried disappears without a count** (RC8).

- **Export.** Any part that is neither `text/plain` nor `text/html`, nor a container, is
  written as a file. That covers a scanner's bare PDF, an image in `multipart/related`, and
  Outlook's `text/calendar` invite (`attachment_1.ics`).
- A forwarded message is still read into the body, and is a file only when it is inline or
  named, as before.
- A message holding only such a part is now `attachments_only`, not `empty`.
- **Conversion.** `find_unreadable_attachments` is the rest of the walk that finds convertible
  files. `convert` and `stats` print a count by suffix, e.g.
  `No Extractor For Format  : 5 (.dat 1, .doc 1, .heic 1, .opus 1, .zip 1)`, and `--verbose`
  lists each file.
- The count is taken against the whole registry, so `--only pdf` narrows what is converted, not
  what counts as unreadable. Pipeline output (`analysis.json`, `email.eml`, dotfiles) is never
  counted.
- On the old code, nine of the ten new tests fail. The one that passes on both is the
  forwarded-message guard.

**A "Nachname, Vorname" name stays one person** (RC9).

- `_read_addresses` reads address headers with the email package's address parser
  (`policy.default`), which splits the list before it decodes a name.
- Each entry is written back with its name quoted where a comma or another special needs it:
  `"Schmidt, Anna" <anna@x>`. Reading it again gives the same person.
- A client that writes UTF-8 straight into a header now gets UTF-8 back, not the surrogates the
  parser holds such bytes in.
- Such a client's unquoted `Müller, Jörg <j@x>` is read by the standard as two addresses. It is
  put back together when the first half cannot be an address (no `@`, no name of its own) and a
  named address follows.
- The envelope is read from `email.eml` on every load. Every archive already exported is
  therefore corrected by its next `index`, with no re-export.
- On the old code, the sender read as `Schmidt, Anna <anna@…>` with no address, and the
  recipient as `Müller` (address `Müller`) and `Jörg <j@…>`.

## What it deliberately left alone

- **Reading the unreadable formats.** An extractor for `.doc`, `.heic` or a voice message is a
  feature; this wave counts them. `.eml` stays pipeline-owned, because a forwarded message's
  text is already in the body. (`.doc`, `.ics` and `.zip` are read since
  [wave 93](93-a-doc-is-whatever-the-sender-called-one.md).)
- **Logos get converted.** Keeping every non-text part means `convert` may OCR an image a
  mailer embedded in `multipart/related`, such as a signature logo. The rule is that nothing is
  lost. The cost is some OCR time and a small sidecar, which is shown with its OCR provenance
  rather than hidden.
- **A translation imported on purpose** stays an input: acquisition's record outranks the front
  matter.
- **Translations written before the translator marked its output** still fall back to the name
  rules and the configured languages.
- **A recipient that is a bare local part followed by a named address** (`To: alice, Bob <b@x>`)
  would be joined into one name. Addresses with no domain do not survive a real mail transport;
  the rule was kept narrow rather than left unbuilt.
- **`threads`' sender line** is display text and was never split, so it needed no change.
- **`people.json`.** Entries the owner wrote against the split names are theirs to review. The
  next `index` shows the corrected names beside them.
