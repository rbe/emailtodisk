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

The words are in the table ``[attachment_claim]`` of each file in
``archive/languages/`` (ADR-0003).
"""

from __future__ import annotations

import re

from email_to_disk.archive.language_words import alternation, words

#: Forms that must end on a word boundary.
_CLAIMS = alternation(words("attachment_claim", "claims"), spaces="flexible")

#: The header convention, which ends on the colon rather than on a word boundary:
#: ``Anlagen: rechnung.pdf``, and the same without the space.
_LABELS = alternation(words("attachment_claim", "labels"))

_PATTERN = re.compile(
    rf"\b(?:{_CLAIMS})(?!\w)"
    rf"|\b(?:{_LABELS})\s*:",
    re.IGNORECASE,
)


def attachment_claim(text: str) -> str:
    """First span that claims an attachment is present, else ''.

    Word-bounded, so ``unattached`` is not ``attached``. Returned as written, so
    the operator sees the sentence's own wording rather than a normalised stem.
    """
    match = _PATTERN.search(text or "")
    return match.group(0) if match else ""
