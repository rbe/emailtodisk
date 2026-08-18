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

---

## What shipped

`src/email_to_disk/identity.py`, an `identities` index on `ExportState`, two new fields in
`export_metadata.json`, and a backfill. **The folder name did not change**, exactly as this page
proposed: identity is recorded and consulted, not encoded in the path.

**The open question, decided: identity is the message, not the message-in-a-folder.**
[Feature 9](09-source-abstraction.md) already settled that the timeline is merged and therefore
message identity is globally unique, and `dedupe` already treats one `Message-ID` in two folders
as one message. Scoping to `(folder, message-id)` would contradict both.

**With the limit stated rather than implied:** the index lives in `export_state.json`, which is
per `(server, folder)`, so today it recognises a repeat *within* the folder being exported. Across
two IMAP folders, `dedupe` is still the answer. Closing that properly is
[feature 10](10-multiple-accounts-and-folders.md)'s `(source, account, uidvalidity, uid)` key, and
this is the half that can be built before it.

**Two signals, and the second is a refusal.** A `Message-ID` is trivially forgeable and some
mailers reuse them, so a folder is reused only when the identity *and* the content digest agree.
An identity match with different content prints a warning and keeps both copies — the same refusal
`dedupe` makes after the fact, moved to export where the duplicate would otherwise be created.

**The digest is over readable text, not raw bytes — this page was wrong.** It proposed hashing the
raw bytes; `duplicates.py` had already found why that fails, and the shipped decision won: two
deliveries of one message differ in `Received` and `X-` headers, so hashing the envelope makes
every real duplicate look like a conflict.

**The near-miss worth recording.** The first implementation digested the body alone, and the
export tests failed immediately: `plain_message` gives several distinct fixtures one body, and
every one of them collapsed into a single folder. That is not a fixture artefact — "Danke", "OK"
and an identical notification under two subjects are whole messages in a real archive. The
fallback now digests subject, date header, sender and body, because the two failure directions are
not symmetric: under-merging costs a duplicate `dedupe` can find, over-merging destroys a message.
The date used is the header **as sent**, never a synthesised one, or the identity would carry the
very instability it exists to route around.

**Migration, as this page predicted.** `backfill_identities` indexes an existing mailbox on the
first run: `export_metadata.json` first, and only a folder without an identity costs an
`email.eml` parse. `ExportState.schema_version` is deliberately *not* bumped — an older state file
loads with an empty index, because bumping it would invalidate the state and force a full
re-export to gain an index that can be rebuilt from the folders themselves.

