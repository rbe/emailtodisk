"""The JSON output of a query result."""

from __future__ import annotations

from email_to_disk.analysis.schema import (
    VerificationGrade,
)
from email_to_disk.index.passage_hits import (
    passage_json,
)
from email_to_disk.index.query import (
    _EXPANSIONS,
    HIT_ROLES,
    ClosedBy,
    EventHit,
    NoteHit,
    QueryResult,
    RecordRef,
)
from email_to_disk.index.query_spec import QuerySpec


def _roles_json(hit: EventHit) -> dict[str, list[dict]]:
    """Every role, the five a hit knows always present, any other kept under its own name."""
    names = list(HIT_ROLES) + [role for role in hit.roles if role not in HIT_ROLES]
    return {
        role: [
            {
                "value": party.value,
                "person": party.person,
                "resolved": party.resolved,
                "evidence": party.evidence,
                "resolution": party.resolution,
                "disputed": party.disputed,
                "cue": party.cue,
            }
            for party in hit.party(role)
        ]
        for role in names
    }


def _record_ref_json(ref: RecordRef) -> dict:
    return {
        "record": ref.record,
        "path": ref.path,
        "ordinal": ref.ordinal,
        "kind": ref.kind,
        "subtype": ref.subtype,
        "description": ref.description,
        "date": ref.date,
        "detail": ref.detail,
    }


def _note_json(written: NoteHit) -> dict:
    return {
        "note": written.note,
        "on": written.on,
        "medium": written.medium,
        "outcome": written.outcome,
        "created_at": written.created_at,
    }


def _closed_by_json(closed: ClosedBy | None) -> dict | None:
    if closed is None:
        return None
    payload: dict = {"source": closed.source, "outcome": closed.outcome}
    if closed.note is not None:
        payload["note"] = _note_json(closed.note)
    if closed.record is not None:
        payload.update(_record_ref_json(closed.record))
        payload["derivation"] = closed.derivation
    return payload


def _record_json(hit: EventHit, spec: QuerySpec) -> dict:
    record = {
        "date": hit.date,
        "date_filed": hit.date_filed,
        "date_check": hit.date_check,
        "date_problem": hit.date_problem,
        "kind": hit.kind,
        "subtype": hit.subtype,
        "description": hit.description,
        "amount": hit.amount,
        "currency": hit.currency,
        "verified": hit.verified,
        "grade": hit.grade,
        "source": hit.source_file,
        "uncertain_because": hit.uncertain_because,
        "overdue": hit.overdue,
        "ordinal": hit.ordinal,
        "quote": hit.quote,
        "roles": _roles_json(hit),
        "said_at": hit.said_at,
        "said_at_shown": hit.said_at_shown,
        "said_at_original": hit.said_at_original,
        "said_at_precision": hit.said_at_precision,
        "said_at_evidence": hit.said_at_evidence,
        "passed_on_at": hit.passed_on_at,
        "location": hit.location,
        "span_kind": hit.span_kind,
        "quoted_from": hit.quoted_from,
        "quoted_copy": hit.quoted_copy,
        "copy_of": hit.copy_of,
        "review": hit.review,
        "review_was": dict(hit.review_was),
        "from_hand_corrected_text": hit.from_edited_text,
        "from_transcript": hit.from_transcript,
        "may_be_transcript": hit.may_be_transcript,
    }
    if spec.unanswered:
        # Only on an absence answer: elsewhere an empty list would read as
        # "no note, no candidate" for a question that never looked.
        record["possibly_answered"] = hit.possibly_answered
        record["candidates"] = [_record_ref_json(ref) for ref in hit.candidates]
        record["notes"] = [_note_json(written) for written in hit.notes]
        record["outcome"] = hit.closed_by.outcome if hit.closed_by else ""
        record["closed_by"] = _closed_by_json(hit.closed_by)
        # payer | payee | ''; the page says it in the words the text does.
        record["owner_side"] = hit.owner_side
    return record


def render_json(result: QueryResult, spec: QuerySpec) -> dict:
    payload = {
        "matched_units": result.matched_units,
        "shown_units": result.shown_units,
        "matched_records": result.matched_events,
        "offset": spec.offset if spec.offset > 0 else 0,
        "limit": spec.limit,
        "uncertain": result.uncertain,
        "overdue": {"as_of": spec.as_of, "total": result.overdue},
        # Whether a filter went through name mentions, so ``people_coverage``
        # bounds this answer: the text output prints its People line only then.
        "uses_mentions": spec.uses_mentions,
        "people_coverage": {
            "mentions": result.coverage.mentions,
            "resolved": result.coverage.resolved,
            "ambiguous": result.coverage.ambiguous,
            "shared": result.coverage.shared,
            "unresolved": result.coverage.unresolved,
        },
        "notes": list(result.notes),
        "units": [
            {
                "path": unit.path,
                "date": unit.date,
                "date_original": unit.date_original,
                "date_shown": unit.date_shown,
                "subject": unit.subject,
                "source_kind": unit.source_kind,
                "gist": unit.gist,
                "conversation": unit.conversation,
                "attachment_claim": unit.attachment_claim,
                "participants": [
                    {
                        "name": person.name,
                        "address": person.address,
                        "role": person.role,
                    }
                    for person in unit.participants
                ],
                "thread_mates": list(unit.thread_mates),
                "matched_by_send_date": unit.matched_by_send_date,
                "no_records": unit.no_records,
                "records": [_record_json(hit, spec) for hit in unit.events],
                "passages": [passage_json(passage) for passage in unit.passages],
                # Feature 43: only where a word list sorted the second pass.
                **(
                    {"found_only_by_letters": list(unit.found_only_by_letters)}
                    if result.inside_split is not None
                    else {}
                ),
                # Feature 43, modules 4 and 5: only on a run that asked for that expansion.
                **{
                    f"found_only_by_{kind.key}": [
                        kind.only_json(named)
                        for named in unit.found_only_by.get(kind.key, [])
                    ]
                    for kind in _EXPANSIONS
                    if kind.asked(spec) and spec.text
                },
            }
            for unit in result.units
        ],
        "with_quoted_copies": spec.with_quoted_copies,
        "quoted_copies_hidden": result.quoted_copies_hidden,
        "matched_passages": result.matched_passages,
        "matched_passages_inside_a_longer_word": result.matched_passages_inside,
        "passage_copies_hidden": result.passage_copies_hidden,
        "passages_speaker_unknown": result.passages_speaker_unknown,
        "passages_suspect": result.passages_suspect,
        "passages_said_at_unknown": result.passages_said_at_unknown,
        "include_hidden": spec.include_hidden,
        "hidden_left_out": result.hidden_left_out,
        "matched_by_send_date": result.matched_by_send_date,
    }
    if result.inside_split is not None:
        # Feature 43: only where a word list sorted the second pass; the three keys sum
        # as the first one says.
        payload["matched_passages_inside_a_longer_word_as_a_part"] = (
            result.matched_passages_as_part
        )
        payload["matched_passages_inside_a_longer_word_by_letters_only"] = (
            result.matched_passages_by_letters_only
        )
        payload["inside_by_letters_only_words"] = [
            {"word": word, "passages": count}
            for word, count in result.letters_only_words
        ]
        payload["inside_by_letters_only_more_words"] = result.letters_only_more_words
        payload["inside_by_letters_only_more_words_capped"] = (
            result.letters_only_more_capped
        )
        payload["word_list"] = dict(result.word_list or {})
    for kind in _EXPANSIONS:
        if not (kind.asked(spec) and spec.text):
            continue
        # Modules 4 and 5: counted apart, never inside the totals above.
        counted = result.expansions.get(kind.key)
        payload[f"matched_passages_by_{kind.key}"] = counted.matched if counted else 0
        payload[f"matched_passages_by_{kind.key}_listed_above"] = (
            counted.listed_above if counted else 0
        )
        payload[f"{kind.key}s"] = (
            kind.report(counted.rows, counted.counts)
            if counted
            else kind.report(None, None)
        )
    if (
        spec.synonyms
        and spec.forms
        and spec.text
        and result.matched_passages_in_synonym_and_form_lists
    ):
        payload["matched_passages_in_synonym_and_form_lists"] = (
            result.matched_passages_in_synonym_and_form_lists
        )
    if spec.uses_roles:
        payload["role_coverage"] = {
            flag: {
                "records": found.records,
                "resolved": found.resolved,
                "unknown": found.unknown,
                "unresolved": found.unresolved,
                "ambiguous": found.ambiguous,
                "shared": found.shared,
            }
            for flag, found in result.role_coverage.items()
        }
    if spec.uses_said_at:
        payload["said_at_unknown"] = result.said_at_unknown
    if spec.unanswered:
        payload["minimum_grade"] = VerificationGrade.coerce(
            spec.grade or "verified"
        ).value
        payload["off_channel"] = result.off_channel
        payload["answered"] = result.answered
        payload["closed_by_itself"] = result.closed_by_itself
        payload["possibly_answered"] = result.possibly_answered
        payload["outcome_not_stated"] = result.outcome_not_stated
        payload["rejected"] = result.rejected_open
        payload["refused"] = {
            "total": len(result.refused),
            "obligations": [
                {
                    "path": item.path,
                    "date": item.date,
                    "source_kind": item.source_kind,
                    "record": _record_json(item.hit, spec),
                }
                for item in result.refused
            ],
        }
    if spec.says_attached:
        payload["says_attached"] = {
            "units_with_a_recorded_list": result.attachments.recorded,
            "claiming": result.attachments.claiming,
            "findings": result.attachments.findings,
            "unknown": result.attachments.unknown,
        }
    return payload
