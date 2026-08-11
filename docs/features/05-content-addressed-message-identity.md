# 5. Content-addressed message identity, so re-export cannot duplicate a mailbox

One design idea from the audits, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**What it is.** Key the on-disk folder on something stable about the *message* — `Message-ID`,
falling back to a hash of the raw bytes — instead of on `(synthesised timestamp, subject, UID)`.
Keep the current human-readable name; add the identity as a field in `export_metadata.json` and
use it to detect that a folder for a given message already exists.

**Problem it solves.** [bug 7](../bugs/export.md) and [bug 26](../bugs/export.md) are the same underlying bug seen from two angles: the
folder name encodes things that aren't stable — the server's UID namespace, or `datetime.now()`
for a message with no `Date` header — so any event that changes them silently forks the mailbox
into two copies, both of which `list_email_dirs()` then feeds to analysis together. UIDVALIDITY
changes aren't exotic; a server migration or mailbox recreation causes one, and the code already
has a branch for it that ends in "re-exported in full" without mentioning that the old export is
still sitting there, double-counted in every timeline.

**Cost.** Moderate, and it touches migration: existing mailboxes have no identity recorded, so
the first run after this change needs to backfill by reading `email.eml` in each folder.
`Message-ID` is absent or duplicated often enough in the wild that the hash fallback is
mandatory, not optional.

**Open question.** The same message can legitimately appear in two IMAP folders (Inbox and a
filed copy), and a bare `Message-ID` key would merge them — which may or may not be wanted.
Scoping identity to `(folder, message-id)` preserves current per-folder behaviour but then
doesn't help across a folder rename. Worth deciding what "the same message" means for this
pipeline before implementing either way.
