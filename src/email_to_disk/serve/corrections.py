"""``POST /api/correct``: the workshop's Correct, Hide, Restore and Undo (feature 41).

It writes ``corrections.json`` through ``build_correction`` and
``corrections.add`` / ``withdraw``, exactly as ``corpus correct`` does, so a
correction made in the browser is refused for the same reasons. A record is
named by its position in the unit's analysis, which is what the page holds;
``was`` is filled from that record, so two records citing one sentence are
told apart without the page knowing they exist.

Restore and Undo are both a withdrawal: the entry stays in the file, stamped.
``analysis.json`` is never written. The caller updates the index; the
Markdown summaries change on the next ``render``, and the reply says so.
"""

from __future__ import annotations

from email_to_disk.analysis import review, store
from email_to_disk.analysis.correct import build_correction
from email_to_disk.archive import corrections
from email_to_disk.archive.annotations import AnnotationError, find_unit_dir
from email_to_disk.archive.corrections import (
    ACTION_AMEND,
    ACTION_HIDE,
    RECORD_EVENT,
    RECORD_GIST,
    RECORDS,
    CorrectionError,
)
from email_to_disk.archive.storage import ArchiveStorage

RENDER_NOTE = "The index is updated. unit_summary.md and the timeline files change on the next `corpus render`."


def correct(storage: ArchiveStorage, payload: dict) -> tuple[int, dict]:
    """``(status, body)``: 200 with what was written, or an error status and ``error``."""
    token = str(payload.get("path") or "")
    try:
        unit_dir = find_unit_dir(storage, token)
    except AnnotationError as exc:
        message = str(exc)
        return (404 if message.startswith("No unit") else 400), {"error": message}

    withdraw = payload.get("withdraw")
    if withdraw is not None and str(withdraw).strip() != "":
        try:
            if isinstance(withdraw, (bool, float)):
                raise TypeError(withdraw)
            item = corrections.withdraw(unit_dir, int(withdraw))
        except (TypeError, ValueError):
            return 400, {"error": "withdraw must be a correction number."}
        except CorrectionError as exc:
            return 400, {"error": str(exc)}
        return 200, {
            "path": storage.relative_dir(unit_dir),
            "withdrawn": int(withdraw),
            "action": item.action,
            "record": item.record,
            "note": RENDER_NOTE,
        }

    record = str(payload.get("record") or RECORD_EVENT)
    action = str(payload.get("action") or "")
    if record not in RECORDS:
        return 400, {"error": f"record is one of {', '.join(RECORDS)}."}
    if action not in (ACTION_AMEND, ACTION_HIDE):
        # Adding a record names a quote the page has no way to check as it is
        # typed; it stays on the command line (corpus correct --add).
        return 400, {
            "error": "action is amend or hide. Add a missed record with corpus correct --add."
        }
    position = None
    if record != RECORD_GIST:
        try:
            position = int(payload.get("position"))
        except (TypeError, ValueError):
            return 400, {"error": "position must be the record's number in the unit."}
    values = payload.get("set") or {}
    if not isinstance(values, dict):
        return 400, {"error": "set must be an object of field: value."}

    try:
        analysis = store.load(unit_dir, upgrade_in_place=False)
    except store.AnalysisStoreError as exc:
        return 409, {"error": f"The unit's analysis.json cannot be read: {exc}"}
    if analysis is None:
        return 409, {"error": "This unit has no analysis.json yet; summarize it first."}
    try:
        made = build_correction(
            analysis,
            record=record,
            action=action,
            values={str(name): value for name, value in values.items()},
            position=position,
            reason=str(payload.get("reason") or ""),
            in_force=corrections.load(unit_dir, archive_root=storage.archive_root),
        )
        _stored, number = corrections.add(unit_dir, made)
    except CorrectionError as exc:
        return 400, {"error": str(exc)}
    state = next(
        (
            outcome.state
            for outcome in review.review_unit(unit_dir, analysis).outcomes
            if outcome.number == number
        ),
        "",
    )
    return 200, {
        "path": storage.relative_dir(unit_dir),
        "number": number,
        "record": record,
        "action": action,
        "state": state,
        "note": RENDER_NOTE,
    }
