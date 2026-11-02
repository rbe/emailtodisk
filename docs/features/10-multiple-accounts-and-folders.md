# 10. Multiple mail accounts and multiple folders

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**What it is.** Export from several accounts, and from several folders per account, into one
analysed corpus. Under [feature 9](09-source-abstraction.md) this is not a new capability: each
account is one `Source`, each folder is a unit stream within it, and the analysis stage is
unchanged.

Today every one of those is single-valued. `ImapSettings` holds one `server`, one `username`,
one `folder`; `PipelineSettings` holds one `output_dir`; `config.json`'s legacy flat keys
(`IMAP_SERVER`, `USERNAME`, `FOLDER`) and the `IMAP_*` environment variables assume the same.
`export_state.json` is one file per mailbox root, guarded by a single
`(server, folder, uidvalidity)` triple via `ExportState.matches`.

**Settled: one merged timeline.** Not one timeline per account. That is the decision that makes
this feature more than a loop.

**What it forces.** Message identity must become globally unique. `ExportState.messages` is keyed
on the UID *as a string* — `state.path_for(uid)` — with the account and folder held once at the
top of the file. Point two accounts at one merged corpus and UID 4711 exists in both on day one.
The key has to become `(source, account, uidvalidity, uid)`.

That composite key is a locator, not an identity, and it does not subsume
[feature 5](05-content-addressed-message-identity.md) — it makes it more necessary. Feature 5
answers "is this the same message I already have", which merged accounts ask constantly: the
same mail reaches two accounts, or is filed in Inbox and in a project folder, and a merged
timeline that shows it twice is wrong in a way a per-account timeline never was. Feature 5's
own open question — whether identity is `Message-ID` or `(folder, message-id)` — is the same
question this feature is forced to answer, one level up. They should be decided together.

**Cost.** Small *after* feature 9, mostly configuration shape and state keying. Large before it,
because without a `Source` the account has to be threaded through `MailboxStorage`,
`mail_exporter`, and `ExportState` by hand.

**Decided: one output tree per account.** `export_state.json` stays per account, almost
unchanged, and "delete this account's data" stays trivial — one directory. The timeline stays
merged (settled above); this decision is only about where the *documents and sidecars* live, not
where the timeline lives.

**New open question this creates.** With per-account trees, `MASTER_TIMELINE.md` — a single
merged, cross-account artifact — cannot live inside either account's tree; it belongs above them,
at a level the per-account decision doesn't define. Where that location is, and what else lands
there alongside it, is open. It interacts with the timeline-sharding decision in
[feature 14](14-scale-sqlite-state-and-sharding.md): if the timeline shards into per-period files
plus an index, the thing that needs a home above the per-account trees is the index, not one
file.

---

## What shipped

`imap.accounts` in `config.json`, plus `imap.folders` for the mailboxes of one account. Each
entry inherits the primary account's *connection*, so a second mailbox on the same server needs only
its username to log in. Folder names are not inherited: INBOX is exported only when you name it
([wave 54](../waves/54-inbox-arrived-without-being-named.md),
[wave 55](../waves/55-folder-and-folders-were-the-same-list.md)).

```json
"imap": {
  "server": "mail.example.invalid",
  "username": "work@example.invalid",
  "folders": ["INBOX", "Archive"],
  "accounts": [{"username": "home@example.invalid", "label": "home", "folders": ["INBOX"]}]
}
```

**The property held above everything else: one account exporting one folder keeps the layout it
already has.** Straight into `output_dir`, exactly as before — an existing archive is not moved,
re-exported or migrated by the mere existence of this feature. A second *folder* of one account
introduces `output_dir/<folder>/`. A second *account* introduces both an account slug and a folder
slug for **every** stream (`output_dir/<account>/<folder>/`), even an account that still has only
one folder. Otherwise the primary would sit at `<account>/<period>/` while another account with two
folders sat at `<account>/<folder>/<period>/`, and adding a folder to the primary later would be
another relocation.

**The open question answered itself, and the answer is that nothing had to move.** This page worried
that a merged `MASTER_TIMELINE.md` "cannot live inside either account's tree; it belongs above
them, at a level the per-account decision doesn't define". It already lives at `output_dir`, and the
per-account trees are *underneath* `output_dir` — so the timeline was always above them.
`ArchiveStorage.list_unit_dirs` walks the tree, so one pass finds every account's units and every
later stage reads across all of them without being told any of this. The interaction with
[feature 14](14-scale-sqlite-state-and-sharding.md)'s sharding is unchanged: whatever needs a home
above the accounts already has one.

**What the composite key turned into.** This page and [feature 9](09-source-abstraction.md) both
argue that `(source, account, uidvalidity, uid)` must replace the bare UID, because two accounts
collide on UID 4711 on day one. That is true of the *namespace* and did not have to become true of
the *key*: each stream keeps its own `export_state.json` inside its own tree, so the UIDs are
separated by the directory. `ExportState`'s schema is untouched, which matters more than elegance
here — bumping `EXPORT_STATE_SCHEMA_VERSION` would have discarded the owner's stored cursor and
re-fetched 422 messages from IMAP to gain a key they did not need.

Identity is the other half and is unaffected: [feature 5](05-content-addressed-message-identity.md)
answers "is this the same message" *across* trees, which is exactly the question a merged timeline
asks on every row, and it is recorded per unit rather than per state file.

**One constraint worth knowing about.** A tree name never contains an underscore.
`list_unit_dirs` recognises a message folder by the underscore in its name and stops descending
into it, so an account directory called `work_gmail` would be read as a single message and
everything underneath it would vanish from every stage. Slugs replace it, and a test pins that.

**Each unit records which account exported it**, in `unit_metadata.json`, so a merged timeline row
can be traced back to a mailbox without inferring it from the path.

**INBOX is not assumed** ([wave 54](../waves/54-inbox-arrived-without-being-named.md)).
Name it in `folders`. Write the name as the mail client shows it, umlauts
included — the IMAP wire form is handled, not configured
([wave 56](../waves/56-select-encoded-the-folder-as-ascii.md)). NFC and NFD
spellings of one umlaut are the same mailbox; SELECT uses the LIST name
([wave 57](../waves/57-the-server-spelled-o-as-two-characters.md)). The settings object has that one list
([wave 55](../waves/55-folder-and-folders-were-the-same-list.md)); older
`folder` / `FOLDER` spellings still join it. An extra account that lists
`folders` does not also export INBOX, and an account that names none is
skipped rather than defaulted.

**The operator move for an existing archive is `corpus nest-mail`**
([wave 52](../waves/52-the-chat-sat-in-the-same-dated-folder.md),
[wave 53](../waves/53-the-primary-skipped-the-folder-the-others-used.md)).
`import-imap` still refuses rather than relocating (ACQ-1). Chat and
`import-files` units share the dated folders at `output_dir`, so a hand-move of
"the mail folders" is not possible by eye. `nest-mail --dry-run` lists which
units are mail; `nest-mail` moves those plus `.acquisition.sqlite3` into
`tree_for` — from the archive root, or from an account slug that is still
missing its folder — leaves chat and documents at the root, then `import-imap`
can run. The sqlite is moved, not rebuilt.

## Later

**The promise above is withdrawn.**
[Wave 92](../waves/92-every-stream-gets-its-own-directory-from-the-start.md) puts every stream at
`<account>/<folder>/` from its first export, one account and one folder included. Under the
promise, a stream's path depended on how many accounts and folders were configured, so a config
edit moved it. Three such edits went past `import-imap`'s refusal ([bug 88](../bugs/export.md)).
`nest-mail` is now the one-time migration for an archive written before wave 92. It moves from
the root, from `<folder>/`, from `<account>/` without a folder level, and from the directory an
account had before a label was added.

**What shipped, later still.** [Wave 99](../waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md)
gave the other imports trees of their own (`whatsapp/`, `telegram/`, `files/`, `web/`, and `chat/`
for a conversation whose platform nothing settles), and `nest` (alias `nest-mail`) now moves chat,
files and web units too: the sentence above that `nest-mail` "leaves chat and documents at the
root" describes wave 52. `whatsapp`, `telegram`, `chat`, `files` and `web` are reserved, and an IMAP
account whose directory would be one is refused at config load, with `label` as the remedy. Every
import refuses until `nest` has nothing left to move.

