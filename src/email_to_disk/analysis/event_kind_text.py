"""Reads ``prompts/event_kinds.md``: one ``kind: definition`` line per event kind.

A module of its own because two sides need it and neither may import the other:
``schema.py`` reads the packaged file into ``EVENT_KIND_DEFINITIONS``, and
``prompts.py``, which imports ``schema.py``, reads the one in ``--prompt-dir``.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

EVENT_KINDS = "event_kinds"

PACKAGED_EVENT_KINDS = Path(__file__).parent.parent / "prompts" / f"{EVENT_KINDS}.md"


class EventKindTextError(ValueError):
    """Raised when the file does not define each event kind exactly once."""


def parse_event_kinds(
    text: str, kinds: Iterable[str], *, source: str
) -> dict[str, str]:
    """``{kind: definition}`` in the order of ``kinds``, or an error naming the line."""
    expected = list(kinds)
    defined: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        name, separator, definition = line.partition(":")
        name, definition = name.strip(), definition.strip()
        if not separator or name not in expected:
            raise EventKindTextError(
                f"{source}, line {number}: expected '<kind>: <definition>' on one "
                f"line, with one of {', '.join(expected)}."
            )
        if name in defined:
            raise EventKindTextError(
                f"{source}, line {number}: '{name}' is defined twice."
            )
        if definition:
            defined[name] = definition
    missing = [kind for kind in expected if kind not in defined]
    if missing:
        raise EventKindTextError(
            f"{source} has no definition for {', '.join(missing)}."
        )
    return {kind: defined[kind] for kind in expected}
