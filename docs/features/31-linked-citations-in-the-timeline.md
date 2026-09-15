# 31. A citation should be a link you can follow

Raised by the project owner after reading a rendered timeline. One file per idea, indexed in
[`docs/features/README.md`](README.md).

---

**The observation.** A timeline entry shows a date, what was said, and then

```
- source: `Rechnung_Maerz.pdf.md` — "der Betrag von 1.250,00 ist zur Zahlung faellig"
- message: `2021-08-11_1258_Auftrag_11`
```

Both of those are **filenames rendered as code**, not links. The evidence exists, is verbatim, and
was verified against the file — and the reader still has to go and find the file by hand. The whole
audit trail this pipeline builds stops one step short of being walkable.

**What it should be.** From `timeline/2021-08.md`, the unit folder is `../2021-08/<folder>/` and the
cited document is `../2021-08/<folder>/<file>`. Relative, so the archive stays movable — the same
constraint `SourceRef` already states: *"never an absolute path - the mailbox has to stay movable"*.

## The obstacle, and it is small but real

`EmailAnalysis.folder` holds **only the directory name** (`2021-08-11_1258_Auftrag_11`), not the
mailbox-relative path — despite a docstring that says "Mailbox-relative folder name, so the
timeline can point back at a message". The comment describes the intent; the code stores
`unit_dir.name` (`archive/storage.py`, `load_unit`). A link built from it would be missing the `2021-08/`
segment and would not resolve.

Two ways out:

1. **Resolve at render time.** `render` already enumerates every unit directory, so it can build a
   `folder name → archive-relative path` map and hand it to the renderer. **No schema change, no
   re-analysis**, and it fixes existing archives immediately. Recommended.
2. **Store the relative path on the analysis.** Cleaner in the record, but it is a schema version
   for a field that is derivable from the tree, and every stored analysis would carry the old value
   until re-analysed.

Option 1 also survives an archive being re-sharded later, because the map is rebuilt from whatever
is on disk at render time rather than from what was true when the model ran.

**Ambiguity to handle honestly:** two units in different months can share a folder name. When the
map has more than one candidate, render the filename as it does today rather than link to a guess —
a wrong link is worse than no link, and this is the same rule the person model follows for a name
two people answer to.

## Also worth doing here

- **Anchor per date.** The month shards already emit `### 2021-08-11` headings; the index could link
  straight to the day rather than only to the file.
- **The unit summary is a better landing place than the folder** for a human — `unit_summary.md`
  (see [feature 29](29-naming-what-this-became.md)) renders the whole message. Link the *message*
  to the summary and the *source* to the document.

---

## What shipped

Option 1, as recommended: resolved at render time from `analysis/links.py`, no schema change, and
existing archives gain links on the next `render`.

- **Both lines link.** `source:` points at the cited document, `message:` at the unit folder, and
  the *Messages* section's **Folder:** line as well.
- **The unit summary links too**, and more cheaply: it is written *inside* the unit folder, so the
  cited document is one relative hop away and needs no path resolution at all - only encoding.
- **Paths are percent-encoded.** Real archives hold `Rechnung_Übersicht_März.pdf.md`, and a `(`
  in a filename would otherwise close the Markdown link early. Separators are left readable.
- **Ambiguity is refused, twice over.** A folder name claimed by two units is dropped from the map
  rather than resolved to whichever was found first - that would make the link depend on directory
  iteration order. A unit that is in the analyses but not on disk is printed as code, as before.

The docstring on `EmailAnalysis.folder` still says "mailbox-relative", and still is not. Left as
found: correcting it means either changing the field (a schema version for something derivable) or
editing a comment to describe a weaker guarantee, and the resolver above makes the distinction moot
for every reader that matters.

---

## Also shipped: `message:` points at `unit_summary.md` ([wave 51](../waves/51-the-citation-landed-on-a-directory-listing.md))

The "Also worth doing" bullet above — "The unit summary is a better landing place than the folder
for a human" — is now done.

`UnitLinks.summary(folder)` is `unit()` plus `/unit_summary.md`. `_timeline_entry` uses it for
the `- message:` line; `source:` still points at the cited document. The same ambiguity rule
applies: a folder name claimed by two units is left as code, not linked to a guess. The canonical
`unit_summary.md` is always chosen, even when a leftover `email_summary.md` exists alongside it.

This settles DECISIONS #19 ("Link the *message* to its summary rather than its folder").
