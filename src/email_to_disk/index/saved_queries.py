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

[Feature 17](../../../docs/features/17-query-and-navigation-ui.md).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from email_to_disk.archive.storage import atomic_write_text
from email_to_disk.index.query import QuerySpec


SAVED_QUERIES_FILENAME = "queries.json"
GENERATOR = "corpus query --save"

#: Lowercase letters, digits, hyphens. A name is a handle, not a title.
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")

_TUPLE_FIELDS = (
    "person",
    "sender",
    "recipient",
    "said_by",
    "said_to",
    "about",
    "kinds",
    "source_kinds",
    "registers",
    "date_checks",
)
_TEXT_FIELDS = ("text", "since", "until", "said_since", "said_until", "grade", "as_of")
_FLAG_FIELDS = (
    "verified_only",
    "with_quoted_copies",
    "unanswered",
    "says_attached",
    "unresolved_people",
)


def canonical_name(value: str) -> str | None:
    """The stored key, or None when the spelling is not a handle."""
    key = (value or "").strip().casefold()
    return key if _NAME.fullmatch(key) else None


def spec_to_payload(spec: QuerySpec) -> dict:
    """The question, with empty filters omitted."""
    payload: dict = {}
    for name in _TUPLE_FIELDS:
        value = getattr(spec, name)
        if value:
            payload[name] = list(value)
    for name in _TEXT_FIELDS:
        value = getattr(spec, name)
        if value:
            payload[name] = value
    for name in _FLAG_FIELDS:
        if getattr(spec, name):
            payload[name] = True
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
    def many(name: str) -> tuple[str, ...]:
        raw = payload.get(name) or ()
        if isinstance(raw, str):
            return (raw,) if raw.strip() else ()
        return tuple(str(item) for item in raw if str(item).strip())

    def flag(name: str) -> bool:
        return bool(payload.get(name))

    return QuerySpec(
        person=many("person"),
        sender=many("sender"),
        recipient=many("recipient"),
        said_by=many("said_by"),
        said_to=many("said_to"),
        about=many("about"),
        text=str(payload.get("text") or ""),
        kinds=many("kinds"),
        since=str(payload.get("since") or ""),
        until=str(payload.get("until") or ""),
        said_since=str(payload.get("said_since") or ""),
        said_until=str(payload.get("said_until") or ""),
        source_kinds=many("source_kinds"),
        registers=many("registers"),
        date_checks=many("date_checks"),
        verified_only=flag("verified_only"),
        with_quoted_copies=flag("with_quoted_copies"),
        unanswered=flag("unanswered"),
        says_attached=flag("says_attached"),
        unresolved_people=flag("unresolved_people"),
        grade=str(payload.get("grade") or ""),
        as_of=str(payload.get("as_of") or ""),
        near_miss_threshold=near_miss_threshold,
        limit=limit,
        offset=max(0, int(offset or 0)),
        passages=max(0, int(passages)),
        by_relevance=bool(by_relevance),
    )


def load_queries_document(path: Path) -> dict | None:
    """Existing file as a mapping, or None when it is unusable.

    Missing is empty. Unreadable JSON is None so the caller can refuse rather
    than overwrite a named question it could not parse.
    """
    if not path.exists():
        return {"queries": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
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
    atomic_write_text(path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
