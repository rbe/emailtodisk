# 26. `dedupe` — messages exported more than once

Built without a prior proposal, so this page was written after the fact — like [19](19-absence-queries.md), because it made decisions of its own. Part of the set indexed in [`docs/features/README.md`](README.md).

---

## The problem

Export selects one IMAP folder, walks its UIDs, and writes one directory per UID. `message_id` is
recorded in `export_metadata.json` and was **never compared to anything**. A message sitting in
that folder under two UIDs — a thread dragged back in by a mail client, a re-import, a migration —
became two complete exports, each analysed separately and each contributing its events to the
timeline twice.

Measured on the owner's archive: **13 of 434 messages.** Roughly 3% of every run's inference,
spent producing duplicate rows.

## How it was found, and why the evidence mattered

The owner noticed two folders with the same date, time and subject differing only in a trailing
number, and initially read it as a forwarded message being mishandled. It was not — but the check
that settled it is worth recording, because the first two explanations offered were both wrong.

The UIDs give it away:

| pair | low UID | high UID |
|---|---|---|
| 2023-07-14 1147 Terminänderung | 81 | 356 |
| 2023-07-14 1228 AW Terminänderung | 82 | 355 |
| 2023-07-14 1247 Re Terminänderung | 83 | 354 |

An ascending block of low UIDs paired with a *descending* block of high ones: a set of threads
re-added to the folder later, in reverse order. UIDs are assigned on arrival, so the 350s are the
second copy.

And the run's own output corroborated it independently — two adjacent messages with identical
elapsed time and identical record counts, which is what analysing the same message twice looks
like from the outside.

## Two refusals

**A matching Message-ID is not enough to act on.** It is trivially forgeable and some mailers
reuse them, so the bodies must agree too. A pair sharing an identifier but not a body is
*reported* and left exactly where it is — that disagreement is the interesting finding, not an
obstacle to clearing it.

**Nothing is deleted, ever.** Redundant folders move into the hidden `.superseded-` area that
`supersede_exported_dirs` already uses for the UIDVALIDITY case. Later stages skip hidden
directories, so the copy leaves the pipeline while staying on disk. Dry run by default; `--apply`
moves.

## Decisions worth keeping

**Bodies are compared as normalised text, not as raw `.eml` bytes.** Two deliveries of one message
routinely differ in `Received` and `X-` headers the server added on each, so hashing the raw bytes
would make every real duplicate look like a conflict.

**The survivor is the lowest UID** — the earliest arrival, and therefore the one existing analyses
and timelines already point at. A folder with no parseable UID sorts last and is never chosen as
keeper over one that has one.

**It operates on the archive, not on IMAP.** Re-exporting would not remove these duplicates; it
would recreate them, since export still compares nothing. It could also *add* some, via
[bug 7](../bugs/export.md).

## What it does not do

**It does not stop new duplicates.** Export is unchanged, so the next `--full` produces the same
13 pairs. [Feature 5](05-content-addressed-message-identity.md) is the root fix — key the on-disk
folder on something stable about the message rather than on a UID — and this command is the
cleanup that feature would make unnecessary.

Whether export should refuse to write a second copy at all is a real question and deliberately not
answered here: refusing at export time means deciding, with no body to compare yet, that two UIDs
are the same message on the strength of a header.

## Open questions

- **Should `report` know about this?** A duplicate inflates every aggregate it prints, and nothing
  currently says so.
- **The conflict case has no workflow.** A pair sharing a Message-ID with different bodies is
  printed and abandoned. That is right by default, and it leaves the owner with no tool for the
  case beyond reading both by hand.

## Shipped in

`c1d6674`. Found and closed nothing in the bug tracker — the underlying export behaviour is still
there, which is why this is a feature page and not a fix.
