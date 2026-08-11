# 12. `.txt` and `.md` as input documents

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**What it is.** Accept plain text and Markdown as first-class input documents, from a mailbox or
from a directory ([feature 11](11-directory-as-input-source.md)), through the `Source`
abstraction ([feature 9](09-source-abstraction.md)).

**Half of it already works, and the other half is blocked.** `PlainTextExtractor` already
registers `.txt`, `.md`, `.csv`, `.html` and `.htm`, and its docstring says outright that `.md`
is registered so a direct `extract()` call works "but note that mailbox *discovery* never yields
`.md` files". `.txt` attachments are discovered normally. `.md` is excluded **by construction**:
`PIPELINE_OUTPUT_SUFFIXES` in `storage.py` claims the whole extension, and the comment there
states the reason plainly — every Markdown file inside a mailbox is something the pipeline wrote,
a genuine Markdown attachment is indistinguishable from a sidecar by name, and excluding the
extension wholesale is what makes "a sidecar can never be re-converted into a sidecar of a
sidecar" true by construction rather than by luck.

That is a correct rule for the world it was written in. It is also a hard blocker here, and it
cannot be relaxed by tightening the name heuristic, because the heuristic is the problem.

**The prerequisite.** [Feature 2, sidecar provenance tracking](02-sidecar-provenance-tracking.md),
stops being a nice-to-have and becomes a dependency. Mark generated files at write time and the
question "is this `.md` ours?" becomes a lookup; leave it inferred from the filename and every
tightening trades one silent-loss direction for the other. The same missing fact is the
documented root of a family of silent-data-loss bugs already on record —
[bug 19](../bugs/extraction.md), where a genuine legacy sidecar was misclassified as a
translation and its text dropped from analysis, and [bugs 1 and 2](../bugs/translator.md), the
same gap in the opposite direction, where the translator feeds the pipeline's own generated
Markdown back into a model as if it were untouched input. `docs/bugs/README.md` names this as one
of two recurring bug *classes*, not an isolated defect.

**Cost.** Near zero for `.txt`. For `.md`, the cost *is* feature 2 — and feature 2 is worth doing
on its own merits, so this feature is best read as one more argument for scheduling it.

**Open question.** Where does provenance live? A front-matter block in the generated file travels
with the file — a user who copies a folder between mailboxes, or hands one to someone else, keeps
the answer. A record in the state store ([feature 14](14-scale-sqlite-state-and-sharding.md)) is
cheaper to query in bulk and cannot be mangled by an editor, but it is lost the moment a file
moves. Feature 2 already concedes that a name-based fallback survives either way for
unknown-provenance files; the question is which of the two is the primary record. Doing both is
defensible and is the only option that makes a *stray* `.md` — one the pipeline has no record of
— safe to treat as genuine input rather than as suspected output.
