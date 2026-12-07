"""Named ``QuerySpec`` files — reusable questions, not a search history.

``query`` answers one question from flags and, until this module, forgot it
when the process exited. A UI that wants clickable, saveable queries needs
those questions on disk in the same shape the command already uses. One JSON
object at the archive root, next to ``people.json``: the operator names a
question, ``--load`` asks it again.

Limit, offset, ``passages``, ``by_relevance`` and ``near_miss_threshold`` stay
invocation settings, not part of the saved question.

A saved ``text`` is read by today's syntax (feature 42 §5): bare words as
prefixes, ANDed; with ``said_by``, ``said_to``, ``said_since`` or
``said_until`` the text must be that person's, or said then, row by row. Nothing
stored is migrated, so an old question can find more, or fewer, units. Filters intersect at run time the same way they do on the
CLI; loading a spec does not combine with a second set of filters.

Feature 17.
"""

from __future__ import annotations

import re
from pathlib import Path

from email_to_disk.archive.units import load_json_document, write_json_document
from email_to_disk.index.query_spec import SAVED_FIELDS, QuerySpec


SAVED_QUERIES_FILENAME = "queries.json"
GENERATOR = "corpus query --save"

#: Lowercase letters, digits, hyphens. A name is a handle, not a title.
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


def canonical_name(value: str) -> str | None:
    """The stored key, or None when the spelling is not a handle."""
    key = (value or "").strip().casefold()
    return key if _NAME.fullmatch(key) else None


def spec_to_payload(spec: QuerySpec) -> dict:
    """The question, with empty filters omitted."""
    payload: dict = {}
    for spec_field in SAVED_FIELDS:
        value = getattr(spec, spec_field.name)
        if value:
            payload[spec_field.name] = (
                list(value) if isinstance(value, tuple) else value
            )
    return payload


def spec_from_payload(
    payload: dict,
    *,
    near_miss_threshold: float,
    limit: int,
    offset: int = 0,
    passages: int = QuerySpec.passages,
    by_relevance: bool = False,
) -> QuerySpec:
    return QuerySpec(
        **{
            f.name: _payload_value(f.default, payload.get(f.name)) for f in SAVED_FIELDS
        },
        near_miss_threshold=near_miss_threshold,
        limit=limit,
        offset=max(0, int(offset or 0)),
        passages=max(0, int(passages)),
        by_relevance=bool(by_relevance),
    )


def _payload_value(default, raw):
    """A saved field's value from JSON, in the type of its default: list, flag or text.

    A list drops blank items, and a single string is one item.
    """
    if isinstance(default, tuple):
        if isinstance(raw, str):
            return (raw,) if raw.strip() else ()
        return tuple(str(item) for item in raw or () if str(item).strip())
    if isinstance(default, bool):
        return bool(raw)
    return str(raw or "")


def load_queries_document(path: Path) -> dict | None:
    """Existing file as a mapping, or None when it is unusable.

    Missing is empty. Unreadable JSON is None so the caller can refuse rather
    than overwrite a named question it could not parse.
    """
    data = load_json_document(path)
    if data is None:
        return None
    queries = data.get("queries")
    if queries is None:
        queries = {}
    if not isinstance(queries, dict):
        return None
    return {
        "queries": dict(queries),
        **{k: v for k, v in data.items() if k != "queries"},
    }


def put_query(document: dict, name: str, spec: QuerySpec) -> dict:
    queries = dict(document.get("queries") or {})
    queries[name] = spec_to_payload(spec)
    return {
        **document,
        "queries": queries,
        "generated_by": GENERATOR,
    }


def get_payload(document: dict, name: str) -> dict | None:
    queries = document.get("queries") or {}
    if not isinstance(queries, dict):
        return None
    payload = queries.get(name)
    return payload if isinstance(payload, dict) else None


def write_queries_document(path: Path, document: dict) -> None:
    write_json_document(path, document)
