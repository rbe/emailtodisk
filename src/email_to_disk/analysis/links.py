"""Turning a stored filename into a link the reader can follow.

Every record in this archive cites a file and a verbatim quote, and the timeline
prints both - as text. The evidence is there, was verified against the file, and
the reader still has to go and find it by hand
([feature 31](../../../docs/features/31-linked-citations-in-the-timeline.md)).

**Resolved at render time, not stored.** `EmailAnalysis.folder` holds only the
directory name (`2021-08-11_1258_Auftrag_11`), not the `2021-08/` above it -
despite a docstring promising a mailbox-relative one. Rather than a schema
version for something derivable from the tree, `render` builds the mapping from
whatever is on disk when it runs. That fixes archives already written, needs no
re-analysis, and survives the tree being re-sharded later.

**A name two units share gets no link.** Same rule the person model follows for
a name two people answer to: a wrong link is worse than no link, and there is
nothing in the record to break the tie with.

**Relative, always.** `SourceRef`'s own docstring gives the reason - "never an
absolute path - the mailbox has to stay movable" - and a link is subject to it
exactly as a citation is. The prefix differs by where the document is written:
none from `MASTER_TIMELINE.md` at the root, `../` from a shard in `timeline/`.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote

from email_to_disk.archive.units import EMAIL_SUMMARY_FILENAME


def build_unit_paths(storage) -> dict[str, str]:
    """``folder name -> archive-relative path``, minus every ambiguous name.

    A name claimed by two units is dropped rather than resolved to the first
    one found: that would make the link depend on directory iteration order,
    which is the kind of wrong that is right most of the time.
    """
    seen: dict[str, str | None] = {}
    for unit_dir in storage.list_unit_dirs():
        name = unit_dir.name
        relative = storage.relative_dir(unit_dir)
        seen[name] = None if name in seen else relative
    return {name: path for name, path in seen.items() if path is not None}


@dataclass(frozen=True)
class UnitLinks:
    """Resolves a folder name (and a filename inside it) to a relative link."""

    paths: dict[str, str]
    prefix: str = ""

    def unit(self, folder: str) -> str | None:
        path = self.paths.get(folder)
        return None if path is None else self.prefix + encode_path(path)

    def document(self, folder: str, filename: str) -> str | None:
        base = self.unit(folder)
        if base is None or not filename:
            return None
        return f"{base}/{encode_path(filename)}"

    def summary(self, folder: str) -> str | None:
        """The unit's rendered summary - what a reader following a citation wants.

        Always the canonical `unit_summary.md`, even where an archive still
        holds a leftover `email_summary.md` from before the rename: render
        writes the new name, and picking by what happens to be on disk would
        make the link depend on leftover state. A folder that `unit` refuses
        to resolve gets no summary link either, for its reasons.
        """
        return self.document(folder, EMAIL_SUMMARY_FILENAME)


def encode_path(path: str) -> str:
    """Percent-encode a path for Markdown, keeping separators readable.

    Real archives hold `Rechnung_Übersicht_März.pdf.md` and folder names built
    from subjects, so spaces and non-ASCII are the normal case rather than the
    exception. `/` is left alone because it is the path separator, not content.
    """
    return quote(path.replace("\\", "/"), safe="/")
