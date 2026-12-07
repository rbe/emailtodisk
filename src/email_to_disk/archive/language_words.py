"""The words and date forms of every language, read from ``archive/languages/*.toml``.

One TOML file per language (``de.toml``, ``en.toml``) holds the words that the
archive's readers compare with a text (ADR-0003). A module holds no word list of
a language: it asks for a table here by module name and key. A new language is
a new file with the same tables and keys, and no change to a module.

The files are read once, when the first module asks. A missing or broken file
raises there and is not caught: a reader without its words would read nothing,
and nothing is not a result worth hiding.
"""

from __future__ import annotations

import re
import tomllib
from functools import cache
from importlib import resources
from typing import Any


@cache
def _languages() -> tuple[dict[str, Any], ...]:
    folder = resources.files("email_to_disk.archive") / "languages"
    files = sorted(
        (entry for entry in folder.iterdir() if entry.name.endswith(".toml")),
        key=lambda entry: entry.name,
    )
    if not files:
        raise FileNotFoundError("no language file in archive/languages")
    return tuple(tomllib.loads(entry.read_text(encoding="utf-8")) for entry in files)


def words(module: str, key: str) -> frozenset[str]:
    """The words of ``[module] key`` in every language, together."""
    return frozenset(word for table in _languages() for word in table[module][key])


def mapping(module: str, key: str) -> dict[str, Any]:
    """The table ``[module.key]`` of every language, merged.

    Raises ValueError where two languages give one word two values.
    """
    merged: dict[str, Any] = {}
    for table in _languages():
        for word, value in table[module][key].items():
            if merged.setdefault(word, value) != value:
                raise ValueError(f"{module}.{key}: {word!r} has two values")
    return merged


def alternation(found: frozenset[str] | set[str], *, spaces: str = "literal") -> str:
    """The words as a regex alternation, longest first so no word hides a longer one.

    ``spaces="flexible"`` lets a space of a phrase match any run of white space.
    """
    parts = []
    for word in sorted(found, key=lambda word: (-len(word), word)):
        escaped = re.escape(word)
        parts.append(
            escaped.replace(r"\ ", r"\s+") if spaces == "flexible" else escaped
        )
    return "|".join(parts)
