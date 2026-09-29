# A translation made its unit look changed

Wave 90: [bug 87](../bugs/analysis.md), and the owner's run order it was found in. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

The owner asked where `summarize --redo-changed-sources` had gone. The flag was there, and
`corpus summarize --help` lists it. What was missing was its place in the order of work:

- The run order in [`DECISIONS.md` → Next](../DECISIONS.md#next) put the flag after `convert` and
  before `import-chat --refresh`. A refresh keeps each rewritten burst's analysis, so the bursts
  it rewrote were never analysed again, and those it wrote new waited for a later run.
- The same list ran `render` and `index` first, before either step that changes what they show.
- [Wave 86](86-a-one-letter-change-was-still-a-verified-quote.md)'s list for an existing archive
  and the README's chat section said nothing about what follows a refresh.

Checking that the flag does what the corrected order relies on found bug 87. The check globbed
every `*.md` in a unit folder and set aside only the analysis stage's own file names. A
translation is always written after the analysis it translates, so every translated unit looked
changed. The next run of the flag re-analysed each one, although nothing the model reads had
moved.

## What changed

**The flag reads what the loader reads** (bug 87).

- `_sources_changed_since_analysis` takes the unit `load_unit` returned and looks only at its
  body and `documents`. What counts as a source now has one definition, the loader's.
  Translations (by record or by name, RV3's rules), a legacy `summary_*.md` and the analysis
  stage's own output stay out. A sidecar the loader reads still counts.
- The call site already held the loaded unit, so the check reads nothing extra.
- On the old code, three files read as changed although the model never reads them: a recorded
  translation, a translation known only by its name, and a legacy `summary_2024.md`. Now none of
  them does, and a rewritten body still does.
- End to end, the old code prints "1 redone because their sources changed" for a unit whose only
  new file is its translation. The new code reuses the analysis.

**The owner's run order** ([`DECISIONS.md` → Next](../DECISIONS.md#next), item 2):

1. `reverify`, and the unverified count. It measures the stricter verifier on its own, so it
   runs before anything is re-analysed. It keeps each analysis's `generated_at`, so it cannot
   hide a later source change from the flag.
2. `convert --force --only pdf`.
3. `import-chat --refresh` for each chat, with `--reparse` where the refresh is refused.
4. `summarize --redo-changed-sources`, once. It covers the sidecars `convert` rewrote, the
   bodies the refresh rewrote, and every burst the import wrote new, which has no analysis yet.
5. `render` and `index`, last.

The README's chat section now says what follows a refresh. Wave 86's list carries a note that
points at the full order.

## What it deliberately left alone

- **A source that disappeared.** The flag compares modification times, so two things never
  bring a unit back: a sidecar deleted since the analysis, and a file the loader has stopped
  reading, such as a translation RV3 now recognises. `reverify` marks the quotes that cited such
  a file as unverified. Re-analysing such a unit takes `summarize --force --unit <folder>`;
  `--only-repair` reaches it only when every one of its records dropped.
- **Metadata.** A refresh that rewrites only `unit_metadata.json` still does not raise the flag
  ([wave 21](21-the-archive-could-not-prove-it-was-itself.md)). The reply edge it adds is read
  by `index`, not by the model.
- **Wall time in the comparison.** Both sides are still compared as the machine's local time.
  Within the hour a clock repeats in autumn, a change can therefore be missed, or an unchanged
  file counted. Comparing instants would close that gap, and it was not part of this fix.
