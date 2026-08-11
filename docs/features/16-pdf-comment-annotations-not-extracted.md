# 16. PDF review comments are never extracted

One design idea raised by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**What it is.** The owner reported three PDFs that failed conversion during a real `summarize`
run: an ordinary Word-to-PDF export, one with a watermark, and one with review comments. The
third is a genuine capability gap, not a bug in either extraction path — it is worth its own
entry because neither path can ever see this content, no matter how well each is implemented.
(The other two are still being diagnosed and no cause is asserted for them here.)

**Why both extraction paths miss it.** A PDF review comment (a "sticky note," a highlight with a
reply thread, a margin note added in Acrobat or Preview) is stored as an **annotation object** —
a separate entry in the PDF's object graph, outside the page's content stream, carrying its own
author, timestamp and text. Neither of `PdfExtractor`'s two attempts (`extractors/pdf.py`) reads
that object graph:

- **The MarkItDown text-layer pass** reads the content stream — the sequence of drawing
  operators that paints the page's actual text and graphics. An annotation's text is not a
  drawing operator; it is metadata attached to the page, invisible to anything that reads only
  the content stream.
- **The Tesseract OCR fallback** rasterises each page to an image and reads what is visibly
  painted on it. Annotation text is not painted onto the page at all in most viewers and PDF
  producers — a comment renders as a small icon or highlight, with the text itself sitting in a
  popup that is closed by default and has no fixed position on the page. There is nothing there
  for OCR to see.

Because the OCR fallback only runs when the text-layer pass returns nothing (`pdf.py`'s
documented two-attempt design), a document with a normal text layer *and* comments takes the
text-layer branch, succeeds, and the comments are silently absent from the sidecar — not a
failure either path reports, because neither path is wrong about what it does.

**Why it matters for this pipeline.** Review comments routinely carry exactly what this pipeline
exists to extract — commitments, deadlines, requested changes — often more directly than the
document body they're attached to ("can we push this to the 15th?" as a margin note beats the
same fact buried in prose).

**Rough cost.** Moderate, and no new runtime dependency: `pdfplumber` — which reads the object
graph, not only the content stream, and exposes it per page as `page.annots` — is already
installed, as a transitive dependency of `markitdown[pdf]` (`uv.lock`). MarkItDown's own PDF
converter is pdfminer-based and does not use pdfplumber's annotation access, so this needs a
second, deliberate read of the file rather than a MarkItDown option, but not a new package. Per
annotation, type, author, text, timestamp and a page/rectangle already exist as attributes on the
object — the work is unpacking and formatting them, not inferring anything.

**Open question.** How should annotation text be represented in the sidecar? Two shapes:

- **Inline at position** — interleave each comment into the extracted text near the passage it
  annotates, so a reader (and the analysis model) sees the comment in the same context as the
  text it responds to. Requires mapping an annotation's rectangle back to a position in the
  extracted Markdown, which the content-stream text and the annotation's page-coordinate
  rectangle don't share a coordinate system for free.
- **Separate section** — append a `## Comments` block listing every annotation with its page
  number, author and text, leaving the body text untouched. Simpler and unambiguous about
  provenance (nothing added mid-document that wasn't in the content stream), at the cost of
  losing the comment's context unless the model or a later step reconnects the two.

Not decided here.
