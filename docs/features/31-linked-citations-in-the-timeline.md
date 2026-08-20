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
`unit_dir.name` (`storage.py`, `load_unit`). A link built from it would be missing the `2021-08/`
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
