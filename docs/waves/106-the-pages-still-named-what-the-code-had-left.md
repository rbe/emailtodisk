# The pages still named what the code had left

Wave 106: the rest of the 2 November review's [N13](../AUDIT-2026-11-02.md#n13) — four statements in
`README.md`, `REFACTORING.md` and two feature pages that described a tree the code no longer is.
N13 closes. Part of the development log split described in [`docs/waves/README.md`](README.md).

---

[Wave 105](105-the-indexes-kept-their-own-copies-of-the-log.md) removed the copies; what was left of
N13 was plain wrong statements, each checked against the code before it was changed:

- `README.md` said an old index is refused "(`INDEX_VERSION` 11)". `index/schema.py` says 12, and
  `query` refuses any version but the current one (`index/query.py`, the `version != INDEX_VERSION`
  check).
- `README.md`'s overview said "only `import-imap`, `convert`, `summarize`, `relate` and `translate`
  cost network, disk or local inference" — leaving out `import-url`, an explicit network fetch, the
  two imports that copy their source into the archive, `all`, `--process`, and `budget`'s one model
  call. Further down, "the rest make **no LLM calls**" took in `budget` too.
- `REFACTORING.md`'s target listing, the page that says `ls src/email_to_disk/` should be the
  architecture diagram, had no `serve/` or `diag/`, both packages at the top today. Its "**Shims.**
  None" stood beside `acquire/mail_exporter.py`, a 68-line facade that re-exports `imap`, `mime` and
  `attachments` for four callers.
- Features [02](../features/02-sidecar-provenance-tracking.md) and
  [04](../features/04-extraction-coverage-reporting.md) linked `src/email_to_disk/provenance.py` and
  `body_outcome.py`, root modules before [wave 22](22-packages-at-the-top.md) moved them into
  `archive/`.

## What changed

- **`README.md`.** The overview names every command that costs network, disk or inference, as
  `CLAUDE.md`'s do-not-run list does, and says `budget` makes one short call (`--no-measure` skips
  it); the command section says the same where it says the rest make no LLM calls. The index note
  no longer carries a version number: it says `query` refuses any other version, and points at
  `docs/artifacts.md`, which states the current one.
- **`REFACTORING.md`.** `serve/` (wave 61) and `diag/` (feature 36) are in the listing, marked as
  added after the pass on the same rule. "Shims" says none at the package root, and names the one
  facade inside a package, with its callers, as audit L9's leftover queued in `DECISIONS.md` → Next,
  module 7.
- **Features 02 and 04.** The two links point at `archive/provenance.py` and
  `archive/body_outcome.py`; their text is unchanged.
- **The record.** The review's banner moves N13 to Closed; module 8 of Next says so.

## What it deliberately left alone

- **`mail_exporter.py` itself.** Removing the facade is code, and already queued as L9's leftover;
  this wave only stops the page from denying it exists.
- **`README.md`'s `[expensive]` markers.** The command table marks six commands; it is the
  overview's sentence that was wrong, not the table.
- **The rest of the record's module 8**: N11 (`artifacts.md`'s wrong values) and folding the dated
  registers into `docs/bugs/`.
