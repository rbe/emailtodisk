"""What each unit kind means for the stages that read it, in one table.

A reader that needs a fact about a kind looks it up here instead of
comparing the kind with ``UnitKind.X``. A new kind is one row. A comparison
that only selects the units of one kind (``unit.kind is UnitKind.CHAT``)
stays a comparison: it states a filter, not a fact about the kind.
"""

from __future__ import annotations

from dataclasses import dataclass

from email_to_disk.archive.units import UnitKind


@dataclass(frozen=True)
class KindTraits:
    """The facts about one unit kind that several stages read.

    ``quotes_history``: the body quotes earlier messages, so it is cut into
    own and quoted spans and a quoted span can be a copy of its original.
    ``html_body``: the body can come from an HTML part alone.
    ``speaks``: a body line can carry a voice note.
    ``whole_files``: acquisition copied the files whole; no mailer or chat
    export wrote a body, and each file is an imported input.
    ``body_is_own_source``: the body file is the medium itself, so a record
    read from it is labelled with the kind (``mail``, ``chat``).
    """

    quotes_history: bool = False
    html_body: bool = False
    speaks: bool = False
    whole_files: bool = False
    body_is_own_source: bool = False


KIND_TRAITS: dict[UnitKind, KindTraits] = {
    UnitKind.MAIL: KindTraits(
        quotes_history=True, html_body=True, body_is_own_source=True
    ),
    UnitKind.CHAT: KindTraits(speaks=True, body_is_own_source=True),
    UnitKind.DOCUMENT: KindTraits(whole_files=True),
    UnitKind.WEBPAGE: KindTraits(whole_files=True),
}

#: The kinds whose files acquisition copied whole: an imported file or a
#: fetched page.
FILE_KINDS = frozenset(
    kind for kind, traits in KIND_TRAITS.items() if traits.whole_files
)


def traits_of(kind: UnitKind | str) -> KindTraits:
    """The row of ``kind``; a stored value this version does not know has no traits."""
    try:
        return KIND_TRAITS[UnitKind(kind)]
    except ValueError:
        return KindTraits()
