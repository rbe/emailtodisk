"""The inputs `load_unit` never reads, read so their text can still be found.

Feature 42 §4's second source list. An imported or knowledge unit can hold a
raw ``.txt``, ``.csv`` or ``.html`` that was never converted: `load_unit`
reads only the body and Markdown, so without this the text of such a file
would be in no passage. Before feature 42 the knowledge path indexed exactly
these files (and raw HTML beside its own sidecar, markup included); now they
are cut like documents, and a file with a sidecar is found through the sidecar
only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from email_to_disk.archive.html_text import html_to_text
from email_to_disk.archive.provenance import written_sidecars
from email_to_disk.archive.unit_kinds import traits_of
from email_to_disk.archive.units import (
    BODY_FILENAME,
    REGISTER_KNOWLEDGE,
    read_unit_kind,
    unit_register,
)

#: The suffixes of a raw input that is text as it lies on disk.
RAW_SUFFIXES = frozenset({".txt", ".csv", ".html", ".htm"})
_HTML = frozenset({".html", ".htm"})


def raw_inputs(
    unit_dir: Path,
    metadata: Mapping | None,
    inputs: Iterable[str],
    sources: Mapping[str, str],
) -> dict[str, str]:
    """``{file: text}`` for each raw input of an imported or knowledge unit that has no sidecar.

    ``inputs`` are the unit's files the index gave the role ``input``;
    ``sources`` what `load_unit` read. HTML is read through `html_to_text`.
    A file that cannot be read is left out, as the knowledge path left it.
    """
    data = dict(metadata) if metadata else None
    if (
        not traits_of(read_unit_kind(data)).whole_files
        and unit_register(data) != REGISTER_KNOWLEDGE
    ):
        return {}
    try:
        converted = {
            record.source_file for record in written_sidecars(unit_dir).values()
        }
    except (
        Exception
    ):  # an unreadable manifest names no source; the ".md" sibling still does
        converted = set()
    found: dict[str, str] = {}
    for name in sorted(inputs):
        suffix = Path(name).suffix.lower()
        if suffix not in RAW_SUFFIXES or name == BODY_FILENAME or name in sources:
            continue
        if name in converted or f"{name}.md" in sources:
            continue
        try:
            text = (unit_dir / name).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        found[name] = html_to_text(text) if suffix in _HTML else text
    return found
