# 34. A PDF comment needs the text it was written about

Raised by the project owner after reading recovered comments. One file per idea, indexed in
[`docs/features/README.md`](README.md).

---

**What [feature 16](16-pdf-comment-annotations-not-extracted.md) shipped**: comment text recovered
from annotation objects, gathered under a provenance heading, each labelled with its page. It
explicitly deferred placement — *"the coordinate mapping inline would need is a larger problem than
the text recovery it was blocking"* — and shipping the text was the right first move.

**What the owner found on reading them**: a page number is not enough. A comment saying *"das ist
so nicht vereinbart"* is meaningless without the sentence it points at, and a page of a contract
holds a lot of sentences. The comment's *anchor* carries most of its meaning.

## This is much smaller than inline placement

Full inline placement means reflowing comments into the extracted text at the right position, which
needs a mapping from PDF coordinates into a linear Markdown document — genuinely hard, and what
feature 16 declined. **Naming the marked text is a different problem and a tractable one.**

Text-markup annotations — `Highlight`, `Underline`, `StrikeOut`, `Squiggly` — carry **`QuadPoints`**:
the corner coordinates of each quadrilateral covering the marked text. That is not a guess about
where the comment belongs; it is the region the annotation itself declares.

`pdfplumber` is already a dependency (it is what feature 16 used to reach the annotations), and it
exposes per-word bounding boxes via `page.extract_words()`. So the recovery is an intersection:
take the annotation's quads, take the words whose boxes fall inside them, and join them in reading
order. No new package, no coordinate mapping into the Markdown, no reflow.

Rendered, a comment becomes:

```
> "der Betrag von 1.250,00 ist zur Zahlung fällig"   ← the marked text
das ist so nicht vereinbart                          ← the comment
```

## What it cannot do, and should say so

- **A sticky note (`Text` annotation) has a point, not a span.** It marks a position on the page and
  no text at all. The honest output is the comment with its page and no quoted anchor — never the
  nearest paragraph, which would be a guess presented as the author's intent.
- **A `Popup` or `FreeText` annotation** likewise carries its own rectangle rather than a text
  region.
- **An annotation over a scanned page has no words to intersect with**, because the text came from
  OCR and OCR text has no reliable geometry here. Comments on scans get their page and nothing more.
- **Coordinate systems disagree.** PDF's origin is bottom-left, `pdfplumber`'s `extract_words` uses
  top-down `top`/`bottom`. Getting this backwards produces an anchor that is confidently wrong,
  which is worse than none — so the first fixture should be a page with a highlight near the top and
  another near the bottom, precisely to catch a flipped axis.

## Why it is worth doing

It closes the same gap [feature 31](31-linked-citations-in-the-timeline.md) just closed for the
timeline: the evidence existed and the reader could not reach it. A comment is often the most
load-bearing thing in a document — it is where someone disagreed — and one without its anchor is a
verdict with the subject removed.

**Prerequisite worth noting:** the anchor text belongs in the sidecar, so recovering it for an
existing archive is a `convert --force --only pdf`, not a re-analysis. Cheap, and no model calls.

---

## What shipped

**The marked text, not inline placement.** Feature 16's separate-section shape is unchanged;
each text-markup annotation (`Highlight`, `Underline`, `StrikeOut`, `Squiggly`) now quotes the
words whose boxes fall inside its `QuadPoints`, in reading order:

```
> "HEADLINE"
[Reviewer, page 1] top comment
```

under the same `<!-- PDF comments (annotations, not page text) -->` heading. A sticky note,
a `Popup`, and a `FreeText` annotation still have a page and no quoted span — the nearest
paragraph would be a guess. A comment on a scan is recovered the same way: the page, and
nothing more, because OCR text has no geometry here.

The intersection is in PDF user space. pdfplumber's `top`/`bottom` grow down the page; treating
them as PDF y puts a highlight at the top onto words at the bottom. The first fixture is a
`HEADLINE` near the top of a letter page and a `FOOTNOTE` near the bottom, which is the
flipped-axis case the page asked for.

No new dependency. Failure is still never fatal. Recovering it for an existing archive is
`convert --force --only pdf` — no model calls. [Wave 27](../waves/27-a-comment-needs-the-text-it-was-written-about.md).
