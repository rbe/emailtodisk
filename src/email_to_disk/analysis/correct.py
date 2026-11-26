"""``corpus correct``: write, list and withdraw corrections (feature 41). No model calls.

``build_correction`` turns "this record, these values" into a ``Correction``
and refuses what ``review.apply`` could not use. The CLI and the workshop
both go through it, so a correction written from the browser is checked
exactly like one typed here.

A record is named by what it cites (``--file`` and ``--quote``), the identity
the correction keeps, or, from the workshop, by its position in the
analysis. ``was`` is filled from the record as it stands: the values being
replaced, plus as many other fields as it takes to tell it apart from
another record citing the same sentence.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from email_to_disk.analysis import review, store
from email_to_disk.analysis.quoted_readings import marker_free_readings
from email_to_disk.analysis.schema import EmailAnalysis
from email_to_disk.archive import corrections
from email_to_disk.archive.annotations import AnnotationError, find_unit_dir
from email_to_disk.archive.corrections import (
    ACTION_ADD,
    ACTION_AMEND,
    ACTION_HIDE,
    RECORD_ACTION_ITEM,
    RECORD_EVENT,
    RECORD_GIST,
    RECORD_PARTICIPANT,
    RECORDS,
    Correction,
    CorrectionError,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.settings import PipelineSettings

#: Fields a hide records in ``was`` even when one record cites the quote, so
#: a re-analysis that turns it into something else is listed for re-check.
_HIDE_WAS: dict[str, tuple[str, ...]] = {
    RECORD_EVENT: ("kind",),
    RECORD_ACTION_ITEM: (),
    RECORD_PARTICIPANT: ("name",),
}
#: Tried in this order when ``was`` must tell two records apart.
_DISTINGUISHING: dict[str, tuple[str, ...]] = {
    RECORD_EVENT: (
        "kind",
        "date",
        "amount",
        "description",
        "subtype",
        "currency",
        "actors",
        "precision",
    ),
    RECORD_ACTION_ITEM: ("description", "owner", "due"),
    RECORD_PARTICIPANT: ("name", "address", "role"),
}


def build_correction(
    analysis: EmailAnalysis,
    *,
    record: str,
    action: str,
    source_file: str = "",
    quote: str = "",
    values: Mapping[str, Any] | None = None,
    position: int | None = None,
    pick: int | None = None,
    reason: str = "",
    sources: Mapping[str, str] | None = None,
    readings: Mapping[str, Sequence[str]] | None = None,
    in_force: Sequence[Correction] = (),
) -> Correction:
    """A correction ready to write, or ``CorrectionError`` saying why not.

    ``position`` names the record by its place in the analysis (the
    workshop); otherwise ``source_file`` and ``quote`` do, and ``pick``
    (1-based) chooses when several records cite them. An ``add`` needs
    ``sources`` to check its quote against, with the matcher ``verify.py``
    uses, and ``readings`` (a mail's quoted blocks without their ``>``
    markers) where it has them; a hide or an amend needs a record that cites
    it, which is a stronger test than the text containing it.

    ``in_force`` is the unit's ``corrections.json``. Only the kind is read
    from it: a payment's direction or state, or a decision's outcome, is
    refused on an event of another kind, and the kind that counts is the
    one the reader sees, an earlier correction's included.
    """
    if record not in RECORDS:
        raise CorrectionError(
            f"--record is one of {', '.join(RECORDS)}, not {record!r}."
        )
    clean = review.normalise_values(record, action, dict(values or {}))
    reason = str(reason or "").strip()

    if action == ACTION_ADD:
        source_file, quote = str(source_file or "").strip(), str(quote or "").strip()
        if not source_file or not quote:
            raise CorrectionError("An added record needs --file and --quote.")
        if sources is None:
            raise CorrectionError(
                "Cannot check the quote: the unit's files could not be read."
            )
        text = sources.get(source_file)
        if text is None:
            names = ", ".join(sorted(sources)) or "none"
            raise CorrectionError(
                f"{source_file!r} is not one of this unit's sources ({names})."
            )
        from email_to_disk.analysis.verify import quote_occurs_in_file

        if not quote_occurs_in_file(quote, text, (readings or {}).get(source_file, ())):
            raise CorrectionError(
                f"That quote is not in {source_file} word for word. An added record "
                "needs a verbatim quote, as the model's do."
            )
        return Correction(
            record=record,
            source_file=source_file,
            quote=quote,
            action=action,
            values=clean,
            reason=reason,
        )

    if record == RECORD_GIST:
        if action != ACTION_AMEND:
            raise CorrectionError("A gist can be amended, not hidden or added.")
        if analysis.strategy == "prose":
            raise CorrectionError(
                "This unit was summarised as prose: its gist is the whole report. "
                "Correct the records instead, or re-summarise it."
            )
        if review.holds({"gist": analysis.gist}, clean):
            raise CorrectionError("That is already the gist.")
        return Correction(
            record=record,
            source_file="",
            quote="",
            action=action,
            values=clean,
            was={"gist": analysis.gist},
            reason=reason,
        )

    records = review.records_of(analysis, record)
    if position is not None:
        if not 0 <= position < len(records):
            raise CorrectionError(f"There is no {record} {position} in this analysis.")
        target = records[position]
        if getattr(target, "review", "") == review.REVIEW_ADDED:
            raise CorrectionError(
                "That record was added by review. Withdraw its correction instead."
            )
        source = getattr(target, "source", None)
        if source is None:
            raise CorrectionError(
                "That participant was read off the envelope, not extracted; there is "
                "nothing to correct. A wrong name is people.json's."
            )
        source_file, quote = source.file, source.quote
        found = review.candidates(analysis, record, source_file, quote)
    else:
        found = review.candidates(analysis, record, source_file, quote)
        if not found:
            raise CorrectionError(
                f"No {record.replace('_', ' ')} cites that quote in {source_file}. "
                "corpus correct UNIT --list shows what the unit's records cite."
            )
        if len(found) > 1 and pick is None:
            listed = "; ".join(
                f"{number}: {_describe(record, records[i])}"
                for number, i in enumerate(found, 1)
            )
            raise CorrectionError(
                f"{len(found)} records cite that quote. Pass --pick N to choose one ({listed})."
            )
        chosen = 0 if pick is None else pick - 1
        if not 0 <= chosen < len(found):
            raise CorrectionError(f"--pick is 1 to {len(found)}.")
        position = found[chosen]
        target = records[position]

    current = review.field_values(record, target)
    stated = any(name in clean for name in review.STATED_FIELDS)
    if (
        record == RECORD_EVENT
        and action == ACTION_AMEND
        and stated
        and "kind" not in clean
    ):
        # With a kind in `clean`, normalise_values has checked against it.
        shown = (
            review.apply(analysis, in_force).analysis.events[position]
            if in_force
            else target
        )
        review.check_stated_kind(clean, shown.kind)
    if action == ACTION_AMEND:
        fields = {
            name: value
            for name, value in clean.items()
            if name in review.AMENDABLE[record]
        }
        if fields and review.holds(current, fields) and fields.keys() == clean.keys():
            # Compared with the model's record, not the corrected one: setting a
            # value back to the model's is withdrawing the correction that changed it.
            raise CorrectionError(
                "The model's record already says that. To undo a correction, withdraw it "
                "(Undo in the workshop, corpus correct UNIT --withdraw N)."
            )
        wanted = [name for name in fields]
    else:
        wanted = list(_HIDE_WAS.get(record, ()))
    was = _distinguishing_was(record, records, found, position, wanted)
    return Correction(
        record=record,
        source_file=source_file,
        quote=quote,
        action=action,
        values=clean,
        was=was,
        reason=reason,
    )


def _distinguishing_was(
    record: str,
    records: Sequence,
    found: Sequence[int],
    position: int,
    wanted: list[str],
) -> dict[str, Any]:
    """``wanted`` from the record, widened until no other candidate holds the same values."""
    current = review.field_values(record, records[position])
    names = list(dict.fromkeys(wanted))
    others = [review.field_values(record, records[i]) for i in found if i != position]

    def clashes() -> bool:
        mine = {name: current[name] for name in names}
        return any(review.holds(other, mine) for other in others)

    for extra in _DISTINGUISHING.get(record, ()):
        if not others or (names and not clashes()):
            break
        if extra not in names:
            names.append(extra)
    if others and clashes():
        raise CorrectionError(
            "Two records cite that quote with identical values; they cannot be told apart. "
            "Hide both, or correct one in the workshop after the next summarize."
        )
    return {name: current[name] for name in names}


def _describe(record: str, target: object) -> str:
    values = review.field_values(record, target)
    if record == RECORD_EVENT:
        return f"{values['kind']} {values['date'] or 'undated'}: {_short(values['description'])}"
    if record == RECORD_ACTION_ITEM:
        return f"{_short(values['description'])} (owner {values['owner'] or '-'}, due {values['due'] or '-'})"
    if record == RECORD_PARTICIPANT:
        return f"{values['name']} {values['address']}".strip()
    return _short(values.get("gist", ""))


def _short(text: object, limit: int = 60) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def parse_assignments(pairs: Sequence[str]) -> dict[str, str]:
    """``["date=2026-03-15", "kind=deadline"]`` -> a dict. A pair without ``=`` is refused."""
    values: dict[str, str] = {}
    for pair in pairs:
        name, sep, value = str(pair).partition("=")
        if not sep or not name.strip():
            raise CorrectionError(f"--set takes NAME=VALUE, not {pair!r}.")
        values[name.strip()] = value
    return values


def describe_outcomes(
    unit_dir: Path,
    analysis: EmailAnalysis | None,
    archive_root: str | Path | None = None,
) -> list[str]:
    """One line per correction in the file, withdrawn ones included, with its state now."""
    written = corrections.load(unit_dir, archive_root=archive_root)
    states: dict[int, str] = {}
    if analysis is not None:
        for outcome in review.apply(analysis, written).outcomes:
            states[outcome.number] = outcome.state
    lines = []
    for number, item in enumerate(written, start=1):
        state = "withdrawn" if not item.active else states.get(number, "no analysis")
        what = item.action
        if item.values:
            what += " " + ", ".join(f"{k}={_shown(v)}" for k, v in item.values.items())
        where = (
            f'{item.source_file}: "{_short(item.quote)}"' if item.quote else "the gist"
        )
        reason = f" — {item.reason}" if item.reason else ""
        lines.append(
            f"{number:>3}  {state:<10} {item.record:<12} {what} · {where}{reason}"
        )
    return lines


def _shown(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, list):
        return ",".join(str(part) for part in value)
    return str(value)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "unit",
        nargs="?",
        default="",
        help="Unit folder name, or an archive-relative path when the name is not unique",
    )
    parser.add_argument(
        "--record",
        choices=RECORDS,
        default=RECORD_EVENT,
        help="Which kind of record (default: event). A gist needs no --file or --quote",
    )
    parser.add_argument(
        "--file",
        dest="source_file",
        default="",
        metavar="NAME",
        help="The file the record cites, inside the unit (message_body.txt, report.pdf.md, ...)",
    )
    parser.add_argument(
        "--quote", default="", help="The record's quote, as the record cites it"
    )
    parser.add_argument(
        "--set",
        dest="assignments",
        action="append",
        default=None,
        metavar="NAME=VALUE",
        help=(
            "A value to correct. Repeatable. Event: date, precision, kind, subtype, "
            "description, amount, currency, actors (comma-separated); on a payment also "
            "payment_direction (sender_receives, sender_pays, unstated) and payment_state "
            "(due, paid, unstated), on a decision decision_outcome (accepted, refused, "
            "unstated). Action item: description, owner, due. Gist: gist. Both records "
            "also take said_by and said_to (who said it, and to whom). An empty value "
            "clears a date or amount"
        ),
    )
    parser.add_argument(
        "--hide",
        action="store_true",
        help="Hide the record from every view; it stays in analysis.json",
    )
    parser.add_argument(
        "--add",
        action="store_true",
        help="Add a record the model missed. Its --quote must be in --file word for word",
    )
    parser.add_argument(
        "--pick",
        type=int,
        default=None,
        metavar="N",
        help="Which record, when several cite the quote",
    )
    parser.add_argument(
        "--reason", default="", help="Why, in a few words; kept in corrections.json"
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List this unit's corrections and what became of each",
    )
    parser.add_argument(
        "--withdraw",
        type=int,
        default=None,
        metavar="N",
        help="Withdraw correction N (from --list). It stays in the file, stamped",
    )


def run_correct(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """``corpus correct``. Writes corrections.json; no model calls, never analysis.json."""
    token = str(getattr(args, "unit", "") or "")
    if not token:
        print(
            "correct needs a unit: corpus correct UNIT --file F --quote Q --set date=2026-03-15"
        )
        return
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    try:
        unit_dir = find_unit_dir(storage, token)
    except AnnotationError as e:
        print(str(e))
        return
    relative = storage.relative_dir(unit_dir)
    # Listing and withdrawing do not need the analysis; an unreadable one only
    # means the states cannot be worked out, and writing a new one is refused below.
    unreadable = ""
    try:
        analysis = store.load(
            unit_dir, upgrade_in_place=False, archive_root=storage.archive_root
        )
    except store.AnalysisStoreError as e:
        analysis, unreadable = None, str(e)

    if getattr(args, "list", False):
        lines = describe_outcomes(unit_dir, analysis, storage.archive_root)
        print(
            f"{len(lines)} correction(s) in {relative}."
            if lines
            else f"No corrections in {relative}."
        )
        for line in lines:
            print(line)
        return

    withdraw = getattr(args, "withdraw", None)
    if withdraw is not None:
        try:
            item = corrections.withdraw(unit_dir, int(withdraw))
        except CorrectionError as e:
            print(str(e))
            return
        print(
            f"Withdrew correction {withdraw} in {relative} ({item.action} {item.record})."
        )
        print(_UPDATE_HINT)
        return

    if unreadable:
        print(f"Cannot read the analysis of {relative}: {unreadable}")
        return
    if analysis is None:
        print(f"{relative} has no analysis.json yet; summarize it first.")
        return
    actions = [
        name
        for name, chosen in (
            (ACTION_HIDE, getattr(args, "hide", False)),
            (ACTION_ADD, getattr(args, "add", False)),
        )
        if chosen
    ]
    assignments = getattr(args, "assignments", None) or []
    if len(actions) > 1:
        print("Pass one of --hide or --add, not both.")
        return
    action = actions[0] if actions else ACTION_AMEND
    if action == ACTION_AMEND and not assignments:
        print(
            "Say what to correct: --set NAME=VALUE, --hide or --add. --list shows what is there."
        )
        return
    record = str(getattr(args, "record", RECORD_EVENT) or RECORD_EVENT)
    source_file = str(getattr(args, "source_file", "") or "")
    quote = str(getattr(args, "quote", "") or "")
    if record != RECORD_GIST and (not source_file or not quote):
        print("Name the record by what it cites: --file NAME --quote '...'.")
        return

    sources = None
    readings = None
    if action == ACTION_ADD:
        unit = storage.load_unit(unit_dir)
        sources = unit.source_documents() if unit is not None else None
        readings = marker_free_readings(unit)
    try:
        correction = build_correction(
            analysis,
            record=record,
            action=action,
            source_file=source_file,
            quote=quote,
            values=parse_assignments(assignments),
            pick=getattr(args, "pick", None),
            reason=str(getattr(args, "reason", "") or ""),
            sources=sources,
            readings=readings,
            in_force=corrections.load(unit_dir, archive_root=storage.archive_root),
        )
        stored, number = corrections.add(unit_dir, correction)
    except CorrectionError as e:
        print(str(e))
        return
    state = next(
        (
            o.state
            for o in review.apply(
                analysis, corrections.load(unit_dir, archive_root=storage.archive_root)
            ).outcomes
            if o.number == number
        ),
        "",
    )
    print(
        f"Correction {number} in {relative}: {stored.action} {stored.record} ({state})."
    )
    print(_UPDATE_HINT)


_UPDATE_HINT = (
    "analysis.json is unchanged. `corpus render` updates the summaries and the "
    "timeline, `corpus index` the index and the workshop."
)
