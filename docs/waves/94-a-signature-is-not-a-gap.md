# A signature is not a gap

Wave 94: an S/MIME signature (`.p7s`) or an icon (`.ico`) is counted as "Not A Document", on a
line of its own, instead of under "No Extractor For Format". Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

After [wave 93](93-a-doc-is-whatever-the-sender-called-one.md), the owner's count of what no
extractor reads would have read `21 (.p7s 10, .ico 6, (no suffix) 3, .bin 1, .m4a 1)`. Sixteen of
those are not missing anything. A `smime.p7s` is the signature a mailer attaches to a signed
message, and an `.ico` is a logo. No extractor will ever be written for them, so counting them
with the formats that do lack one hid the five files that might matter.
[Review RC8](../AUDIT-2026-09-28.md#rc8)'s rule still holds: nothing an email carried disappears
without a count. So they are counted apart, not dropped.

## What changed

- `archive/units.py` names them in `NOT_DOCUMENT_SUFFIXES` (`.p7s`, `.ico`), with
  `is_not_document`. `ArchiveStorage.find_unreadable_attachments` leaves them out, and
  `find_non_documents` finds them.
- `ConversionHistory.not_documents` carries them. `convert` and `stats` print
  `Not A Document           : 16 (.p7s 10, .ico 6)` under the unreadable line, which now names
  only real gaps.
- **A registered reader wins.** A suffix some converter is registered for is that converter's,
  even if it is on the list.
- **Inside a ZIP** the same files are counted with the ignored noise ("Ignored: 2 files that are
  not documents."), not listed under "Not read".
- Six tests, four of which fail when the list is emptied.

## What it deliberately left alone

- **`.p7m` stays an unread format.** An opaque-signed or encrypted S/MIME message is not a
  signature beside the content: it *is* the content, and counting it as no document would hide a
  real gap.
- **A signature's signer is not read.** A `.p7s` carries the signer's certificate, with a name and
  an address, but the message's own headers already say who sent it.
- **`--verbose` does not list them file by file.** The unreadable list does, because each entry
  there is a gap someone might act on. These are not.
- **Nothing else joined the list.** A `.vcf` is a contact card and `winmail.dat` carries a body
  and attachments: both are content without a reader. The remaining five in the owner's count are
  still counted as gaps:
  - `(no suffix)` and `.bin`, whose content is unknown;
  - `.m4a`, a voice message.
