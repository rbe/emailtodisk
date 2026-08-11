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
