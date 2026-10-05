# Every stream gets its own directory from the start

Wave 92: every IMAP stream lives at `<account>/<folder>/` from its first export, `nest-mail`
becomes the one-time migration, and [bug 88](../bugs/export.md) closes. Part of the development
log split described in [`docs/waves/README.md`](README.md).

---

Where `import-imap` put a stream depended on how many accounts and folders were configured:

| configured | mail went to |
|---|---|
| one account, one folder | the archive root |
| one account, several folders | `<folder>/` |
| a second account | `<account>/<folder>/` |

That was [feature 10](../features/10-multiple-accounts-and-folders.md)'s promise: an archive
exported before multi-account support is not moved by its mere existence.
[Wave 53](53-the-primary-skipped-the-folder-the-others-used.md) kept it on purpose. Its price is
that a config edit moves streams. [Wave 52](52-the-chat-sat-in-the-same-dated-folder.md)'s
`nest-mail` repaired two of those moves, and `import-imap` refused until it had.

The owner asked for the third row always: easy and predictable, so that neither `reorganize`
nor `nest-mail` is needed any more. Checking the guard to answer that found
[bug 88](../bugs/export.md). Three more config edits moved a stream with no refusal and nothing
for `nest-mail` to do:
- adding a second account to one with two folders;
- dropping one of two folders;
- giving an account a label.

`export_one_stream` loads its state only from `tree_for`, so each of those would have started
the stream again from UID 1 beside its own copy, and every later stage would have read both.

## What changed

**One layout.** `tree_for` is `<output_dir>/<account>/<folder>/`, whatever else is configured.
Adding or dropping an account or a folder no longer moves any stream. The account directory is
named as before: `label`, else the username, else the server.

**One plan for the guard and the migration** (`archive/nest_mail.py`, `pending_nest`).
`import-imap`'s refusal and `nest-mail` read the same plan. It covers every shape the old rule
wrote:
- mail at the archive root, which goes to the primary's first folder;
- `<account>/<period>/`, which goes to that account's first folder;
- `<folder>/`, which goes to the primary's folder of that name;
- the directory an account had before a label was added.

Units, the acquisition store and a leftover `export_state.json` move together; directories left
empty go. A tree is **named, never moved** when the plan cannot settle it:
- its store records another server or folder than the stream a rule sends it to;
- one directory fits two streams;
- two trees would bring state into one stream.

The import refuses until those are resolved.

**A rename moves only on evidence.** The store records a server and a folder, not a login. A
tree under a directory no configured account uses, whose store matches a stream that has none,
is therefore one of two things: this account under an earlier name, or an account removed while
another was added on the same server and folder. Moving the second files one person's mail under
another's directory. That account's export then meets a different UIDVALIDITY and sets every
unit aside.

- The tree moves only when its directory is what the account is called without its label, the
  one thing adding a label leaves behind.
- Anything else is named, with two remedies that need no move: give the account its old label
  back, or keep a removed account in `imap.accounts` with no folders.
- The first version moved a single candidate without evidence. A probe of a replaced account
  showed where that leads, and the rule was tightened before it shipped.

**The guard writes nothing.** Learning a store's server and folder opens the SQLite file
immutable, or reads a copy when a write-ahead log exists. Even a read-only connection leaves
`-wal` and `-shm` beside a WAL database.

**`reorganize` refuses while `nest-mail` has work.** Its store rebuild runs inside `tree_for`, so
on an archive not yet nested it would rebuild stores where the mail is not. `stream_roots` falls
back to the archive root only when no stream is configured at all.

**The workshop says why.** `RelocationRefused` is a `SystemExit(1)` of its own type. A workshop
import answers 409 with the refusal's text; it used to be a 400 claiming IMAP was not
configured.

**`budget` and `diag` see mail again.** Both scanned exactly two levels below the archive, which
found no mail once streams nested; `diag` counted an account directory as a date folder. Both now
use `iter_unit_dirs`, the walk `list_unit_dirs` sorts, read lazily so their caps still stop it
early.

## What it deliberately left alone

- **`nest-mail` and `reorganize` stay.** On an archive started after this wave neither has
  anything to do. An archive written under the old rule needs `nest-mail` once, and the refusal
  says so. `reorganize --keep-layout` is still the only path that rebuilds a lost acquisition store
  from the tree. Its month-to-day re-shard matters only for archives from before feature 14b.
- **`import-imap` still does not migrate.** That is wave 52's reason: a silent move on export is
  the fork with extra steps.
- **Chat and imported documents stay in day folders at the archive root.** They have no stream
  and no store, and moving them would be a migration nobody asked for.
- **The slug rule.** Changing it would move every archive already nested. A username slug puts
  the address in every unit path, so set `label` before the first export if that matters.
- **A label changed from one value to another.** It is named, not moved, for the reason above.
- **Weak evidence.** A store that records no server, such as one rebuilt from units exported
  before units carried it, never matches a renamed stream. An unreadable store matches nothing.
  Accounts reordered on the same server still look alike to the root rule; the `account` field
  on each unit could tell them apart, and nothing reads it for that yet.
- **What travels.** `.superseded-*` holding areas stay in the tree they were made in.
- **The other workshop error.** `connect_and_select_folder` exits for a folder the server will
  not select, and the workshop still reports that as "not configured".
