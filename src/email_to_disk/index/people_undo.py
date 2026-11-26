"""Undo for a ``people.json`` write: the touched entries, as they were.

Bug 127 (review RW9). An inverse verb is a guess: ignoring a kept person and
restoring the name gave back a bare stub, without aliases, notes or extra keys.
The undo is instead a snapshot taken from the document before and after the
write: per top-level key, the entries the write removed (with their place) and
the ones it added. Undoing takes the added entries out and puts the removed
ones back where they were, so with nothing changed in between the file comes
back byte for byte. An entry the write added that is no longer there means the
file changed since; the undo is then refused whole and changes nothing.

The snapshot is plain JSON so the workshop can hold it and post it back.
"""

from __future__ import annotations

import json

CONFLICT = (
    "people.json changed since that action, so it cannot be put back exactly. "
    "Nothing was undone."
)
MALFORMED = "That is not an undo the workshop wrote. Nothing was undone."

_MISSING = object()


def undo_snapshot(before: dict, after: dict) -> dict:
    """What writing ``after`` over ``before`` changed, enough to take it back."""
    keys: dict[str, dict] = {}
    for key in [*before, *(k for k in after if k not in before)]:
        old = before.get(key, _MISSING)
        new = after.get(key, _MISSING)
        if old is not _MISSING and new is not _MISSING and _canon(old) == _canon(new):
            continue
        if _is_list(old) and _is_list(new):
            keys[key] = _list_change(old, new)
        else:
            keys[key] = {
                "kind": "value",
                "had": old is not _MISSING,
                "before": None if old is _MISSING else old,
                "has": new is not _MISSING,
                "after": None if new is _MISSING else new,
            }
    return {"keys": keys}


def apply_undo(document: dict, snapshot: object) -> tuple[dict, str]:
    """``document`` with the snapshot's write taken back, or unchanged and why not."""
    changes = snapshot.get("keys") if isinstance(snapshot, dict) else None
    if not isinstance(changes, dict) or not changes:
        return document, MALFORMED
    result = dict(document)
    for key, change in changes.items():
        if not isinstance(change, dict):
            return document, MALFORMED
        if change.get("kind") == "list":
            err = _undo_list(result, key, change)
        elif change.get("kind") == "value":
            err = _undo_value(result, key, change)
        else:
            err = MALFORMED
        if err:
            return document, err
    return result, ""


def _canon(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _is_list(value: object) -> bool:
    return value is _MISSING or isinstance(value, list)


def _list_change(old: object, new: object) -> dict:
    before = [] if old is _MISSING else list(old)
    after = [] if new is _MISSING else list(new)
    left = _counts(after)
    removed: list[list] = []
    kept_before: list[str] = []
    for index, entry in enumerate(before):
        canon = _canon(entry)
        if left.get(canon, 0) > 0:
            left[canon] -= 1
            kept_before.append(canon)
        else:
            removed.append([index, entry])
    left = _counts(before)
    added: list = []
    kept_after: list[str] = []
    for entry in after:
        canon = _canon(entry)
        if left.get(canon, 0) > 0:
            left[canon] -= 1
            kept_after.append(canon)
        else:
            added.append(entry)
    if kept_before != kept_after:
        # The write reordered entries it did not change: take the whole list back.
        removed = [[index, entry] for index, entry in enumerate(before)]
        added = after
    return {
        "kind": "list",
        "had": old is not _MISSING,
        "has": new is not _MISSING,
        "removed": removed,
        "added": added,
    }


def _counts(entries: list) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in entries:
        canon = _canon(entry)
        counts[canon] = counts.get(canon, 0) + 1
    return counts


def _undo_list(document: dict, key: str, change: dict) -> str:
    removed = change.get("removed")
    added = change.get("added")
    if not isinstance(removed, list) or not isinstance(added, list):
        return MALFORMED
    if not all(
        isinstance(pair, list)
        and len(pair) == 2
        and isinstance(pair[0], int)
        and pair[0] >= 0
        for pair in removed
    ):
        return MALFORMED
    current = document.get(key, _MISSING)
    if current is _MISSING:
        if added or change.get("has", True):
            return CONFLICT
        current = []
    if not isinstance(current, list):
        return CONFLICT
    entries = list(current)
    for entry in added:
        canon = _canon(entry)
        at = next((i for i, item in enumerate(entries) if _canon(item) == canon), -1)
        if at < 0:
            return CONFLICT
        del entries[at]
    for index, entry in sorted(removed, key=lambda pair: pair[0]):
        entries.insert(min(index, len(entries)), entry)
    if not change.get("had", True) and not entries:
        document.pop(key, None)
    else:
        document[key] = entries
    return ""


def _undo_value(document: dict, key: str, change: dict) -> str:
    current = document.get(key, _MISSING)
    if change.get("has", True):
        if current is _MISSING or _canon(current) != _canon(change.get("after")):
            return CONFLICT
    elif current is not _MISSING:
        return CONFLICT
    if change.get("had", True):
        document[key] = change.get("before")
    else:
        document.pop(key, None)
    return ""
