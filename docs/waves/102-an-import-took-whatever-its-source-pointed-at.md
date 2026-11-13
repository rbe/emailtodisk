# An import took whatever its source pointed at

Wave 102: module 1 of the owner's 9 November queue, what a source can make an import write or
fetch. Bugs 95 to 98 close, with the 28 September review's RC12, RC13, RC14, RC15, RC20 and
RC23; RC24 closes for the Subject. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

On 9 November the owner set the goal: no known defect left, so that what remains is a list of
features. They decided the questions that blocked it, and
[`DECISIONS.md` → Next](../DECISIONS.md#next) became nine modules and one archive run, in order.
This is the first module.

Each importer trusted what its source named. `import-files` walked into `.git/` and followed a
symlink to anywhere on the machine. `import-chat` copied whatever path a chat line named,
`../../` and absolute paths included. A mail attachment called `unit_metadata.json` was written
over by the pipeline, or wrote over it. `import-url` followed a page's links and redirects into
the operator's own network, and printed the password typed into the URL. None of this needs an
attacker: a checkout
in a document folder, a link made for convenience, or a scanner that names its file
`analysis.json` is enough. And with `--process --remote PROVIDER`, whatever came in was sent to the
hosted model with the rest.

The fixes share one rule: an import copies only what lies inside the source it was given, under a
name the pipeline does not use itself, and says what it left out.

## What changed

- **`import-files`** ([bugs 95 and 96](../bugs/export.md); review
  [RC12](../AUDIT-2026-09-28.md#rc12)).
  - The walk prunes hidden directories, the rule `iter_unit_dirs` already used.
  - No symlink is followed, file or directory, at the top or at any depth. The run counts them and
    says so, in a dry run too: `⚠️  Skipping N symlink(s): import-files follows no symlink. Copy
    what a link points at into the folder to import it.`
  - RC12, the owner's choice: a file is keyed by its basename unless another file of the unit
    shares it, and then by its path relative to the unit's source (`2023/Bescheid.pdf`). Both
    files reach the identity, so replacing either is a new unit, not "Already imported". A unit
    whose names are distinct keeps its identity byte for byte; a test pins the literal digests
    taken from the code before the change. `document_digests` now holds one entry per copied file,
    in the order of `documents`; it had one entry for two files, keyed by one name and holding
    the other's digest.
- **`import-chat`** (review [RC14](../AUDIT-2026-09-28.md#rc14)). An attachment a chat line names
  is resolved against the export folder, every `..` and link followed, and copied only when it
  lands inside it. An absolute path, a `..` out or a link out is refused and counted apart from
  missing files: `N referenced file(s) point outside the export (an absolute path, a '..' or a
  symlink) and were not copied.` The body keeps the reference as written, so the conversation
  fingerprint does not move. Both platforms pass through the one copy function; Telegram's
  `files/../../x` escaped the same way.
- **Mail attachments** (review [RC13](../AUDIT-2026-09-28.md#rc13) and
  [RC15](../AUDIT-2026-09-28.md#rc15)).
  - An attachment named like a file the pipeline writes into a unit is stored as
    `imported_<name>`, the rule `import-files` already had, compared without case because APFS
    and NTFS are case-insensitive as installed.
  - A re-export into the folder it wrote walks `name`, `stem_2`, `stem_3` … and reuses the file
    already holding the part's bytes. Comparing with `name` alone had given the second of two
    different `scan.pdf` parts another `scan_N.pdf` on every `--full` run.
- **`import-url`** (review [RC20](../AUDIT-2026-09-28.md#rc20); [bug 98](../bugs/export.md)).
  - The URL the operator typed is fetched as asked, a LAN or loopback host included: that is the
    request. A link on the page, and every redirect hop, is fetched only on that same origin
    (scheme, host, port) or when every address its name resolves to is public (`HostPolicy`).
    Loopback, private, link-local, multicast, reserved and unspecified addresses are refused,
    IPv6 too, with an IPv4 address inside a mapped, NAT64 or 6to4 one unwrapped first.
  - A refused link is not fetched, is named with its reason (`⚠️  Skipping attachment URL:
    10.0.0.7 is a private address`), does not use up `--max-attachments`, and is counted: `⚠️  N
    document link(s) refused: a link may leave ORIGIN only for a public address.` A refused
    redirect of the typed URL itself stops the import, and nothing is written.
  - The connection goes to the address that was checked, not to a second answer from the
    resolver, so a name cannot pass the check and then resolve elsewhere (DNS rebinding);
    TLS still verifies the name.
  - `user:password@` is dropped before anything is fetched, stored or printed. Before, it was
    kept in the stored URL (the review's finding), printed in the run's output and the dry run's
    lines, and urllib took it for part of the host name and handed it to the resolver.
  - One link no URL parser can read (`https://[oops/x.pdf`) aborted the whole import (bug 98).
    It is dropped like any other link that is not a document.
  - `tests/test_import_url_hosts.py` serves HTTPS on 127.0.0.1 with a certificate it makes, with
    a resolver table standing in for DNS and a guard that refuses any other connection, so
    nothing leaves the machine. The six tests that need the server skip when `cryptography` is
    not installed.
- **The Subject** (review [RC24](../AUDIT-2026-09-28.md#rc24)). The parser turns undeclared 8-bit
  header bytes into U+FFFD, or drops them under `compat32`, before `decode_header_str` sees them,
  so `Kündigung` was filed as `K�ndigung`. `EmailTools.decode_subject` reads the arriving bytes
  from the raw header: UTF-8 when valid, else cp1252, else latin-1. The export uses it for the
  folder name and the stored subject only. A test pins that such a message's identity is unchanged
  and that a re-export reuses its folder.
- **No terminal** (review [RC23](../AUDIT-2026-09-28.md#rc23)). The plaintext-password migration
  runs before every command and asked with `input()`, so from a pipe, a scheduled job or a closed
  stdin no command could start. It asks only when stdin is a terminal; otherwise it warns, prints
  `Migration skipped: there is no terminal to ask in. It will be offered on the next run from a
  terminal.`, and leaves `config.json` byte-identical.
- **`load_unit`** ([bug 97](../bugs/export.md), found while checking the 22 August audit's EXT-3).
  A directory named `notes.md`, which `import-files` can bring in, made `load_unit` raise. It, the
  body check and `find_markdown_files` take regular files only.
- **The record.**
  - `DECISIONS.md` → Next holds the owner's decisions in the modules they govern; #11 (leave) and
    #37 (leave: the archive has no `relations.json`) are settled. *Since 13 November #37 is (a):
    the archive's `relations.json` holds 100 relations, so the move journal is queued in
    module 7.*
  - The 22 August banner: the nine findings no page cited were checked against the code;
    A7-chat, A8-chat and A2-chat close here.
  - The 28 September banner: the RC findings above close, RC24 partly, and RW6 is partly closed.
  - The 2 November banner: N9 closes.
  - `README.md` says what an import leaves out, and `artifacts.md` gives `document_digests`' key
    and the attachment names.

Five agents made the fixes, one module each with disjoint files, and each change was read and its
tests re-run by hand before it was committed. Their probes are not committed; each fix is pinned
by the tests named in its bug entry or its test module's docstring.

## What it deliberately left alone

- **Units imported before this wave.** A folder that held a hidden directory, or two files of one
  name, gets a new identity, so re-importing it adds one unit beside the old one. A chat unit that
  already holds a file from outside its export keeps it. The `scan_N` copies earlier re-exports
  left stay on disk: they are no longer listed, but `convert` and `summarize` still read them.
  Finding or deleting any of these is the owner's call, not an import's.
- **`decode_header_str`.** It also decodes the Message-ID behind the `mid:` identity and the
  forwarded headers inside the content digest. Changing what it returns would give exported
  messages a new identity, and the next export would write each again beside itself. Its RC24
  tests are in the suite as strict xfail, so a change that makes them pass has to say what it did
  to identity.
- **Case.** Mail compares a reserved name without case; `import-files` and `import-url` still
  compare exactly. Queued in module 7.
- **An attachment named like a sidecar.** `scan.pdf.md` arriving beside `scan.pdf` would, reading
  `convert/driver.py`, be taken as the PDF's extracted text. Not reproduced; it needs a rule for
  `.md` attachments, queued in module 7.
- **A link swapped between the check and the copy, and hardlinks.** Both need write access to the
  source while the import runs, and a path check cannot see a hardlink.
- **Login.** `import-url` could send a typed `user:password@` as Basic authorization to the typed
  origin only; that was built and taken out again, because [feature 37](../features/37-a-page-is-not-a-conversation.md)
  leaves login alone on purpose. A URL with credentials is fetched without them.
- **A proxy, and the typed host.** Behind `HTTPS_PROXY` the proxy resolves the target, so a link
  is checked by name only. The typed host is matched by name, not pinned, so if it rebinds during
  the run a same-host link could go elsewhere; certificate checking still stands in the way.
- **A private hook.** The vetted connection replaces `http.client`'s `_create_connection`, present
  from 3.10 to 3.13. If a later Python drops it, the rebinding defence stops working, and the
  rebinding test says so; the host check before each fetch does not depend on it.
- **The workshop's import.** It returns only the units created, so a refused count reaches the
  server's output and not the page, as missing files already did.
