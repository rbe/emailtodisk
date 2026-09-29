# A one-letter change was still a verified quote

Wave 86: Phase 0 of the [28 September review](../AUDIT-2026-09-28.md). These are the fixes
that stop the archive stating something false, plus the two that stopped it from starting.
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

The review read the archive against the question it exists to answer: who said what, when,
whether it happened, and where accounts diverge. Before any of that could be built, a set of
defects had to go, because each let the archive say something untrue with nothing on the page
admitting it.

The worst was in the verifier:

- The near-miss path, built to forgive OCR noise, accepted any single-character change inside
  one word. "keine" for "eine", "Juni" for "Juli" and "not" for "now" were all certified
  `verified`, with `overlap` 1.0 on disk.
- Beside it, an exact match ignored word boundaries. "able" verified inside "unable", and "ja"
  inside "Januar".

Everything was hermetic: synthetic archives, a fake IMAP, a patched OCR function, no model. Five
agents with disjoint file ownership did the work, and the lead re-ran each group's original
reproduction before committing it.

## What changed

**Verification** ([RV1](../AUDIT-2026-09-28.md#rv1), [RV6](../AUDIT-2026-09-28.md#rv6),
[RV9](../AUDIT-2026-09-28.md#rv9)).

- A quote verifies only verbatim and on word boundaries.
- A quote that matches only through the near-miss path is `verified=False`, reason
  `near-miss`, with its measured overlap. It grades `near_miss` at any overlap, because it is
  the same words in the same order, and is captioned "one character differs from the source;
  check the original".
- A match found only inside a longer word fails as `partial-word`.
- `grade_for` takes the reason. Every caller passes it, and so does `--grade`'s SQL.
- Normalisation now undoes soft hyphens and line-break hyphens (before a lowercase letter).
- Normalisation also folds typographic quotes, apostrophes and dashes. The near-miss path used
  to absorb „…“ against "…" as a one-character difference, and demoting it without this fold
  would have demoted every such quote in German correspondence.

**The prompt's example shape** ([RV2](../AUDIT-2026-09-28.md#rv2), parser half).
`parse_extraction` accepts the flat `quote` and `due_date` the prompt's `<output_format>`
shows. An unconstrained response no longer loses every quote. `prompt_id` is `e3e78d2eb66e`
before and after, so no stored analysis goes stale.

**Start-up** ([RP1](../AUDIT-2026-09-28.md#rp1), [RP3](../AUDIT-2026-09-28.md#rp3)).

- `email_tools.py` named `email.message.Message` without importing the submodule. Before Python
  3.14 that annotation is evaluated at class definition, so `corpus` and four other scripts
  crashed on their first line.
- `archive.annotations` imported `analysis` for a type-only name, closing a cycle that stopped
  `convert-pdfs`.
- `tests/test_entry_points.py` spawns a fresh interpreter per console script and per package.
  pytest loads `email.message` itself, which is why no in-process test could see either defect.

**Test zone** ([RP2](../AUDIT-2026-09-28.md#rp2)). `tests/conftest.py` pins
`TZ=Europe/Berlin`, the zone the fixtures were written in. Two export tests failed on a UTC
runner.

**Mail export** ([RC10](../AUDIT-2026-09-28.md#rc10), [RC11](../AUDIT-2026-09-28.md#rc11)).

- Folders are opened with `EXAMINE`, and the session ends with `LOGOUT`, never `CLOSE`. `CLOSE`
  on a read-write selection expunges every `\Deleted` message. The fake servers now refuse a
  read-write select and any writing command.
- Attachment names are capped at 255 UTF-8 bytes, keeping the extension; collision suffixes
  stay inside the cap too.
- Any exception while writing one message is reported in one line and recorded as a failed UID,
  retried on later runs, and the stream continues. A folder is removed only when the call found
  it empty and it holds only the call's own files.

**Mixed PDFs** ([RC7](../AUDIT-2026-09-28.md#rc7)).

- After a text layer, a pdfminer device that stops at each page's first visible glyph finds the
  pages with nothing but an image or drawing. It costs 18 ms on a 69-page text PDF, against
  2.0 s for pdfplumber's `page.chars`.
- Only those pages are OCR'd, appended under the existing `<!-- Page N (OCR) -->` marker.
- A page OCR cannot read gets `<!-- Page N not read: … -->` instead of vanishing.
- A PDF whose every page has a text layer comes out byte for byte as before.

**Chat: who said it, and when** ([RC1](../AUDIT-2026-09-28.md#rc1)–[RC5](../AUDIT-2026-09-28.md#rc5),
[RQ5](../AUDIT-2026-09-28.md#rq5)).

- **Telegram.** Every per-message field starts empty, so a voice note no longer repeats
  the previous message's words. A media message whose file was not exported is kept, with
  a placeholder naming its kind, instead of being dropped.
- **Forwards.** The outer `from_name` is the sender. The nested one is recorded as
  `forwarded_from`, rendered `[time] Bob (forwarded from Carol): …`, and never made a
  participant.
- **Line breaks.** Bare `<br>` breaks a line.
- **WhatsApp date order** is decided once per file, from message-start lines only:
  - dotted and dashed dates are day first;
  - for slash dates, a day above 12 settles the order;
  - a file that shows both orders is refused;
  - a file that never shows its order is refused until `import-chat --date-order dmy|mdy`
    says it.

  German exports produce byte-identical timestamps.
- **Message starts.** A header needs `[date, time]` or `date, time - `, so a pasted list of
  dated lines stays inside its message.
- **Speaker attribution.** `speaker_of_quote` matches each whole message, continuation lines
  included. It names a speaker only when exactly one distinct speaker's messages contain the
  quote; otherwise the model's actor is kept.

**The workshop** ([RW1](../AUDIT-2026-09-28.md#rw1), [RW2](../AUDIT-2026-09-28.md#rw2),
[RW3](../AUDIT-2026-09-28.md#rw3)).

- `/api/file` sends `Content-Security-Policy: default-src 'none'; img-src data:; style-src
  'unsafe-inline'; sandbox`.
- Measured in headless Chromium, the policy stopped a remote image, a stylesheet and a meta
  refresh, but `<link rel="preconnect">` still reached the sender's host. So HTML is served with
  every `<link>` and `<meta http-equiv>` removed; the file on disk is untouched.
- The two body files the pipeline writes as UTF-8 declare it.
- A body cut at 8,000 characters now says so and links to the full text.

## What it deliberately left alone

- **The prompt itself.** Making `<output_format>` match the schema, and defining `actors`, both
  change `prompt_id` and would mark every stored analysis stale. They are the first rows of
  [the next prompt batch](../DECISIONS.md#batched-a-prompt-change-next).
- **Machine-local time** ([audit L4](../AUDIT-2026-08-22.md#l4)). The suite is pinned, not
  fixed. The owner decided to keep each message's original offset; how days are filed is
  [DECISIONS #32](../DECISIONS.md#open), and the work is review Phase 1.
  *Since [wave 87](87-a-day-belonged-to-whoever-ran-the-import.md): decided as (a) and built, and
  the pin is gone.*
- **Near-miss as a verdict.** It stays a grade that is shown and marked. Tightening it into a
  rejection would hide OCR-damaged but genuine records, which the verifier's own reasoning
  counts as the cheaper error only while they remain visible.
- **Per-page OCR provenance in `report`.** `report` still decides OCR per file, so a mixed PDF's
  text-layer facts count as OCR-derived. A small real text layer over a scan (a stamp, a fax
  header) still makes a page a text page.
- **Workshop hardening beyond the file view.** Serialising concurrent writers
  ([RW4](../AUDIT-2026-09-28.md#rw4)), the people-queue race ([RW8](../AUDIT-2026-09-28.md#rw8))
  and the rest of RW11 are later work. The Analysis tab's summary is still capped without a note.
  *RW4 shipped in [wave 87](87-a-day-belonged-to-whoever-ran-the-import.md).*
- **Chat re-import identity** ([RC6](../AUDIT-2026-09-28.md#rc6)).
  - A plain re-import of a conversation whose bursts now render differently adds the new
    bursts beside the old, wrong ones.
  - `--refresh` rewrites them in place, but only while none of the conversation's first eight
    messages changed. Otherwise it is refused as "a different conversation", and the old
    fingerprint in `chat_state.json` keeps refusing.
  - Segments that a fake WhatsApp message created stay behind after a refresh.
  - All three are the segment-identity problem RC6 names, and they need a decision about the
    guard, not a patch.
  - *Since [wave 88](88-a-re-import-copied-the-history-it-meant-to-correct.md): decided as
    DECISIONS #33 (a) and fixed, with [bug 86](../bugs/index-and-chat.md).*
- **Smaller chat gaps.**
  - A continuation line shaped like `[..] Name:` still starts a message
    ([RC22](../AUDIT-2026-09-28.md#rc22)).
  - The spaced `p. m.` of some locales is still not a meridiem. The old parser read it as a
    morning time with an invented sender; the new one treats the line as a continuation.
  - The workshop's import cannot pass `--date-order` yet, and shows the refusal in its log.
  - `forwarded_from` lives in the rendered body, not in `unit_metadata.json`.
- **Everything the review ranks after Phase 0**: attribution, follow-through, divergence.
  [Feature 38](../features/38-the-same-person-saying-the-opposite-later.md) is the design for
  the divergence view the owner ranked first.

**For an existing archive:**

- `corpus reverify`, then `render` and `index`, applies the verifier with no model calls.
  Expect the drop rate to rise by the records that were one character off.
- `convert --force --only pdf`, then `summarize --redo-changed-sources`, reads the scanned pages;
  only PDFs whose sidecar changed are re-analysed.
- `import-chat --from … --refresh` rewrites chat bursts whose body changed (a forward, a
  text-less message, a bare `<br>`, a pasted date line) — **but only for a conversation whose
  first eight messages parse the same as before.** Where one of them changed, the refresh is
  refused as "a different conversation", and a plain re-import duplicates bursts
  ([bug 86](../bugs/index-and-chat.md), filed after this wave). Until that is fixed, do not
  re-import such a conversation without `--refresh`. A US-format WhatsApp export now needs
  `--date-order`. Then `index`, which re-attributes chat actors under the new rule.
  *Since [wave 88](88-a-re-import-copied-the-history-it-meant-to-correct.md): where the refresh
  is refused for that reason, `--refresh --reparse --dry-run` shows the plan and `--refresh
  --reparse` applies it; a plain re-import no longer duplicates a burst.*
  *This list left out a step: a rewritten burst keeps its analysis, so the refresh needs
  `summarize --redo-changed-sources` after it, and `render` and `index` after that. The full
  order is in [`DECISIONS.md` → Next](../DECISIONS.md#next)
  ([wave 90](90-a-translation-made-its-unit-look-changed.md)).*
