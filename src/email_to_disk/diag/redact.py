"""Scrub anything that could identify correspondence out of a diagnostic bundle.

The bundle exists to be pasted somewhere else, so it is the one place in this
pipeline where local-only processing stops protecting the archive. Everything
that leaves here goes through this module, and the rule is to over-redact: a
diagnostic that says ``<address>`` too often is usable, one that leaks a
counterparty is not.
"""

from __future__ import annotations

import os
import re

_HOME = os.path.expanduser("~")

# Ordered: the earlier patterns claim their text before the looser ones see it.
_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}"), "<address>"),
    # Grouped in fours when printed, unbroken when stored, and not always a
    # multiple of four either way - matching per character covers both.
    (re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]){10,30}\b"), "<account>"),
    (re.compile(r"\+\d[\d ()/-]{7,}\d"), "<phone>"),
)

# Artifacts every archive has. Their names describe the pipeline, not a person,
# and losing them costs the diagnostic its subject - the first draft of this
# module redacted "analysis.json" out of a sentence counting analyses.
GENERIC_NAMES = frozenset(
    {
        "analysis.json",
        "unit_metadata.json",
        "export_metadata.json",
        "conversion_history.json",
        "export_state.json",
        ".acquisition.sqlite3",
        "config.json",
        "email.eml",
        "unit_summary.md",
        # The former name of the above. An existing archive still holds them,
        # and a diagnostic that redacts the filename loses its subject.
        "email_summary.md",
        "message_body.txt",
        "message_body.html",
        "server.log",
    }
)

# A unit folder is named from the message it came from, so the name is content.
# Only path *segments* qualify: a bare word before an extension is prose, and
# redacting prose is how the diagnostic loses the thing it was written to say.
# Spaces are inside the segment, not outside it: real unit names read like
# "Kuendigung Mietvertrag <name>.pdf". Anchored after a separator and lazy, so
# the match starts at the segment boundary and stops at the first extension.
_SEGMENT = re.compile(
    r"(?<=/)([^/\n]{8,}?\.(?:eml|pdf|docx?|xlsx?|md|json|txt|html?))\b", re.I
)


def _mask_segments(text: str) -> str:
    def swap(match: re.Match[str]) -> str:
        name = match.group(1)
        if name.lower() in GENERIC_NAMES:
            return name
        _, dot, extension = name.rpartition(".")
        return f"<unit>{dot}{extension}" if dot else "<unit>"

    return _SEGMENT.sub(swap, text)


def redact(text: str) -> str:
    """Return ``text`` with identifying material replaced by placeholders."""
    if not text:
        return ""
    out = text.replace(_HOME, "~")
    for pattern, placeholder in _RULES:
        out = pattern.sub(placeholder, out)
    return _mask_segments(out)


def redact_path(path: str | os.PathLike[str]) -> str:
    """Return a path with the home prefix collapsed and the leaf elided.

    A directory name in this project usually encodes a message, so the parent
    chain is the useful half and the leaf is the private one.
    """
    text = str(path).replace(_HOME, "~")
    parent, sep, leaf = text.rpartition("/")
    if not sep or not leaf:
        return text
    keep = leaf if leaf.startswith(".") or len(leaf) <= 12 else "<name>"
    return f"{parent}/{keep}"


def count_redactions(before: str, after: str) -> int:
    """How many placeholders this pass introduced, for the bundle's own header."""
    placeholders = ("<address>", "<account>", "<phone>", "<unit>", "<name>")
    return sum(after.count(p) - before.count(p) for p in placeholders)
