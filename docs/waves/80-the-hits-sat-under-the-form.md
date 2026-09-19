# The hits sat under the form

Wave 80: Query is two panes, a person is mentioned or sender or
recipient, and Import runs the four acquisition commands. Part of the
development log split described in
[`docs/waves/README.md`](README.md).

---

The query screen was one tall form. Hits lived below the people list,
so a search was a scroll. The people box joined `mentions` (who is
named in the text). Sender and recipient were free-text headers on
that same long form, not a pick from people.json. Import lived only
in the shell.

## What changed

- **Query is two panes.** Filters are a narrow left rail; hits own
  the rest of the row so they are visible without scrolling past the
  form. Kind, source, register and saved queries sit behind
  disclosures. The people list is empty until you type. Pagination
  appears only when there is more than one page.
- **Mentioned / sender / recipient** on the selected person. One
  name from people.json; the checkboxes fill `person`, `sender` and
  `recipient` on the same QuerySpec the CLI already had. Mentioned
  stays the default.
- **`/import`.** Mail (IMAP from config.json), a documents directory,
  a chat export, and a `https://` URL. `--process` is a checkbox:
  convert and summarize only the units this run wrote. Knowledge is
  offered on documents and URL.

## What it deliberately left alone

- **The QuerySpec itself.** No fifth join. Sender and recipient are
  still header ground truth; mentioned is still the person model.
- **A file picker.** Paths are typed, because the archive and the
  sources live on this machine and the workshop is loopback HTTP.
- **Auto-index after import.** Same as `--process` on the CLI.
