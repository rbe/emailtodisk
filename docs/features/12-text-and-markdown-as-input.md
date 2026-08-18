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

---

## What shipped

**`.txt` needed nothing, as this page said.** `.md` needed a record, also as this page said — and
the record now exists in two halves, neither of which is the front-matter block the open question
below expected.

**The blocker was never the extractor.** `PlainTextExtractor` always registered `.md`;
`PIPELINE_OUTPUT_SUFFIXES` claims the extension so mailbox *discovery* never yields one. That rule
is correct for a mailbox and it is unchanged — inside a folder this pipeline exported, a Markdown
file really is always something we wrote.

What changed is that a unit can now carry a positive record of the files acquisition *brought in*.
`import` writes a `documents` list into `unit_metadata.json`, and `is_generated_markdown` treats a
name on that list as an input **whatever the name looks like**. That is the step
[feature 2](02-sidecar-provenance-tracking.md) deliberately left for this page to take, and at
import time it needs no completeness argument at all: in a mailbox, whether a `.md` is ours can
only be guessed from its name; at import time it is simply known.

The case that shows why it matters is [bug 19](../bugs/extraction.md)'s exact shape:
`Angebot_final.md` sitting beside `Angebot.md` matches the translation rule and used to be dropped
without a word. Both now reach analysis, because both were recorded as brought in.

**And no `report.md.md`.** An imported `.md` is analysable as it stands, so it is not converted and
no sidecar of a sidecar is ever written — which dissolves the collision
[feature 11](11-directory-as-input-source.md) proposed to settle by other means, rather than
resolving it.

**Answering the open question.** It asked whether provenance should live in a front-matter block
that travels with the file or in the state store, and observed that doing both is "the only option
that makes a *stray* `.md` safe to treat as genuine input". What shipped is neither and is closer
to the second: a record beside the files, in the unit's own folder, which travels with the folder
because it *is* in the folder. Front matter was refused for a reason specific to this pipeline
rather than to the question — a sidecar's bytes are the model's input and its mtime is the signal
`--redo-changed-sources` runs on — and the reasoning is written out in feature 2.

A stray `.md` — one no record mentions — is still decided by the name rules, unchanged. That is not
a gap left open by accident: the mailbox case still needs those rules, and an archive written
before any of this has nothing else.

