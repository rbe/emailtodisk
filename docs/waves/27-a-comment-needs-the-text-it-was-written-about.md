# A comment needs the text it was written about

Wave 27: a PDF review comment quotes the sentence it marks.
[Feature 16](../features/16-pdf-comment-annotations-not-extracted.md) recovered
the comment; this wave names the span. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

A page number is not enough. A comment saying the amount was not agreed is a
verdict with the subject removed, and a page of a contract holds a lot of
amounts. Feature 16 deferred placement because mapping a rectangle into
MarkItDown's linear Markdown is a coordinate-system problem. Naming the marked
text is a different problem: text-markup annotations already declare the region
as `QuadPoints`, and `pdfplumber` already gives per-word boxes.

## What changed

`_page_annotations` (`convert/pdf.py`) intersects those quads with the page's
word boxes, in PDF user space. pdfplumber's `top`/`bottom` are measured from
the top of the page; treating them as PDF y puts a highlight at the top onto
words at the bottom, which is a confidently wrong anchor. The first fixture is
therefore a `HEADLINE` at the top of a letter page and a `FOOTNOTE` near the
bottom.

Rendered, a highlight becomes:

```
> "HEADLINE"
[Reviewer, page 1] top comment
```

under the same provenance heading feature 16 already used. Recovering it for
an existing archive is `convert --force --only pdf` — no model calls.

## What it deliberately left alone

- **Inline placement.** Comments stay in the separate section. Reflowing them
  into the extracted Markdown is still the larger problem feature 16 declined.
- A sticky note (`/Text`), a `Popup`, and a `FreeText` annotation. They mark a
  point or a drawn rectangle, not a span of page text, so they keep a page and
  no guessed paragraph.
- A comment on a scan. OCR text has no geometry here; the comment is still
  recovered.
- **[Feature 35](../features/35-remote-models-on-explicit-request.md)** — the
  owner's call.
- Phase 3 of the 22 August audit (instruments).
- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.
- No mailbox is pointed at. No network. No re-summarise.

Next is Phase 3 of the audit (instruments), started as
[wave 28](28-the-budget-did-not-count-the-background.md). Not a better tier-2
heuristic, not the rename pass, not folding the audit into `docs/bugs/`.
