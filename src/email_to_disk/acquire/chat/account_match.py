"""Finds the stored chat, or the stored person of a chat, that an export names.

An app knows a person by several keys, and an export can lack one of them: a
number changes, another person gets it, and a deleted contact has no key at all.
So a strong key decides first, then the messages that both sides hold, and a
phone number last (ADR-2027-01-01-wxp).

A key is ``<kind>:<digest>``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping

#: Kinds that only one chat or person ever has. Two different ones are two parties.
#: ``address`` and ``room`` are of Messages, where the number or the mail address is
#: all that a person is known by.
STRONG_KINDS = ("self", "group", "aci", "address", "room")
PHONE_NUMBER_ID = "pni"
PHONE_NUMBER = "e164"

#: How many messages a party of the export shares with a stored one, 0 for no match.
Shared = Callable[[str, str], int]


def matches(
    exported: Mapping[str, Iterable[str]],
    stored: Mapping[str, set[str]],
    shared: Shared,
) -> dict[str, str]:
    """The stored party of each exported one, for those that have one. Nobody gets two."""
    found: dict[str, str] = {}
    _by_kinds(exported, stored, STRONG_KINDS, found)
    _by_kinds(exported, stored, (PHONE_NUMBER_ID,), found)
    _by_messages(exported, stored, shared, found)
    _by_kinds(exported, stored, (PHONE_NUMBER,), found)
    return found


def _by_kinds(
    exported: Mapping[str, Iterable[str]],
    stored: Mapping[str, set[str]],
    kinds: tuple[str, ...],
    found: dict[str, str],
) -> None:
    for party, keys in exported.items():
        wanted = {key for key in keys if key.split(":", 1)[0] in kinds}
        for other, known in _open(party, keys, stored, found):
            if wanted & known:
                found[party] = other
                break


def _by_messages(
    exported: Mapping[str, Iterable[str]],
    stored: Mapping[str, set[str]],
    shared: Shared,
    found: dict[str, str],
) -> None:
    for party, keys in exported.items():
        counts = Counter(
            {
                other: shared(party, other)
                for other, _ in _open(party, keys, stored, found)
            }
        )
        for other, count in counts.most_common(1):
            if count:
                found[party] = other


def _open(
    party: str,
    keys: Iterable[str],
    stored: Mapping[str, set[str]],
    found: dict[str, str],
) -> list[tuple[str, set[str]]]:
    """The stored parties that ``party`` can still be."""
    if party in found:
        return []
    own = _strong(keys)
    taken = set(found.values())
    return [
        (other, known)
        for other, known in stored.items()
        if other not in taken
        and not (own and _strong(known) and not own & _strong(known))
    ]


def _strong(keys: Iterable[str]) -> set[str]:
    return {key for key in keys if key.split(":", 1)[0] in STRONG_KINDS}
