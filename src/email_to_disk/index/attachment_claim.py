"""Does this text *claim* a file travelled with it? A lexical question, on purpose.

`query --says-attached` compares two recorded facts: what the text says, and how
many filenames acquisition wrote down. Deciding the first half with a model would
make an absence finding rest on a generation, and the finding would then be as
trustworthy as the sentence that produced it. A word list can be read, argued
with, and shown next to the hit - which is the standard the rest of this pipeline
holds itself to.

**What this deliberately does not decide.** Whether the claim points at a file
that came with *this* message or one from an earlier one in the thread. That is a
guess, so the finding stays the comparison and `query` says so in its notes.

**Three German words in the obvious list are dropped**, because they are ordinary
prose as often as they are a claim: bare ``Anlage``/``Anlagen`` (a facility, an
investment, an appendix) and bare ``Anhang`` ("siehe Anhang A des Vertrags"
names a section of a document, not a file). They are matched only in the forms
that do claim something arrived - ``im Anhang``, ``als Anhang``, ``in der
Anlage``, ``als Anlage``, and the ``Anlagen:`` header convention.
"""

from __future__ import annotations

import re

#: Forms that must end on a word boundary. Ordering between them only matters
#: where two start at the same character; Python's ``re`` takes the leftmost
#: match, so ``im Anhang`` wins over ``Anhang`` by starting earlier.
_WORDS = (
    # English
    r"attachments?",
    r"attached",
    r"enclosed",
    r"enclosing",
    # German
    r"anbei",
    r"beigef(?:ü|ue)gt(?:e[mnrs]?)?",
    r"(?:im|als)\s+anhang",
    r"(?:in\s+der|als)\s+anlage",
)

#: The German header convention, which ends on the colon rather than on a word
#: boundary: ``Anlagen: rechnung.pdf``, and the same without the space.
_LABELS = (
    r"anlagen?\s*:",
    r"anhang\s*:",
)

_PATTERN = re.compile(
    r"\b(?:" + "|".join(_WORDS) + r")(?!\w)"
    r"|\b(?:" + "|".join(_LABELS) + r")",
    re.IGNORECASE,
)


def attachment_claim(text: str) -> str:
    """First span that claims an attachment is present, else ''.

    Word-bounded, so ``unattached`` is not ``attached``. Returned as written, so
    the operator sees the sentence's own wording rather than a normalised stem.
    """
    match = _PATTERN.search(text or "")
    return match.group(0) if match else ""
