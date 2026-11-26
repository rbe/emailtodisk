"""Audit RV8: the model's ``precision`` must not keep one fact as two records.

``precision`` is a claim about ``date``, and verification replaces it with
what the date supports. While it was part of ``event_key``, the same fact read
from two chunks as ``day`` and ``month`` merged as two records, verification
made them identical, and the unit stayed an ``--only-repair`` target that no
re-run could clear. Nothing here touches the network or a model.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.analyzers.structured import (
    event_key,
    merge_results,
    parse_extraction,
)
from email_to_disk.analysis.pipeline import _is_repair_target, process_mailbox_timeline
from email_to_disk.analysis.verify import verify_analysis
from tests.test_analyzers import FakeProvider, patch_provider

BODY = "message_body.txt"
QUOTE = "Die Miete fuer Juli ist am 15.07.2024 faellig."


def _record(
    *, date: str, precision: str, actors=(), confidence=0.5, description="Miete faellig"
) -> dict:
    return {
        "date": date,
        "precision": precision,
        "kind": "deadline",
        "subtype": "",
        "description": description,
        "actors": list(actors),
        "source": {"file": BODY, "quote": QUOTE},
        "confidence": confidence,
    }


def _chunk(*records: dict):
    return parse_extraction({"language": "German", "events": list(records)}, BODY)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param("day", "month", id="supported-first"),
        pytest.param("month", "day", id="supported-second"),
    ],
)
def test_one_fact_from_two_chunks_differing_only_in_precision_merges_once(
    first: str, second: str
):
    """id: ADR-0007"""
    merged = merge_results(
        [
            _chunk(
                _record(
                    date="2024-07-15", precision=first, actors=("Anna",), confidence=0.6
                )
            ),
            _chunk(
                _record(
                    date="2024-07-15",
                    precision=second,
                    actors=("Ralf",),
                    confidence=0.9,
                    description="miete  faellig",
                )
            ),
        ]
    )

    (event,) = merged.events
    # The precision its date supports wins, whichever chunk carried it.
    assert event.precision == "day"
    # Everything else follows the existing merge rule: first-seen wording and
    # source, unioned actors, the higher confidence.
    assert event.description == "Miete faellig"
    assert set(event.actors) == {"Anna", "Ralf"}
    assert event.confidence == 0.9


def test_when_neither_precision_fits_the_date_the_first_stays_and_verification_corrects_it():
    """id: ADR-0007"""
    merged = merge_results(
        [
            _chunk(_record(date="2024-07", precision="day")),
            _chunk(_record(date="2024-07", precision="year")),
        ]
    )

    (event,) = merged.events
    assert event.precision == "day"
    checked = verify_analysis(_as_analysis(merged), {BODY: QUOTE})
    assert checked.events[0].precision == "month"


def test_a_repeat_inside_one_chunk_differing_only_in_precision_merges_once():
    """``analyze`` runs the merge over a single chunk too (bug 51); same rule there.

    id: ADR-0007
    """
    merged = merge_results(
        [
            _chunk(
                _record(date="2024-07-15", precision="month"),
                _record(date="2024-07-15", precision="day"),
            )
        ]
    )

    assert [e.precision for e in merged.events] == ["day"]


def test_records_differing_in_date_still_stay_apart():
    """id: ADR-0007"""
    merged = merge_results(
        [
            _chunk(_record(date="2024-07-15", precision="day")),
            _chunk(_record(date="2024-07", precision="day")),
        ]
    )

    assert len(merged.events) == 2


def test_a_merged_and_verified_unit_is_no_longer_a_repair_target():
    """id: ADR-0007"""
    merged = merge_results(
        [
            _chunk(_record(date="2024-07-15", precision="day")),
            _chunk(_record(date="2024-07-15", precision="month")),
        ]
    )
    checked = verify_analysis(_as_analysis(merged), {BODY: QUOTE})

    assert len(checked.events) == 1
    assert checked.verification.verified == 1
    assert _is_repair_target(checked) is False


def test_a_stored_pair_is_still_found_by_only_repair():
    """An archive written before the fix holds the pair; ``--only-repair`` must still see it.

    id: ADR-0007
    """
    first = _chunk(_record(date="2024-07-15", precision="day")).events[0]
    stored = replace(
        _as_analysis(merge_results([])),
        events=(first, replace(first, precision="month")),
    )
    pair = verify_analysis(stored, {BODY: QUOTE})

    assert pair.events[0] == pair.events[1]
    assert event_key(pair.events[0]) == event_key(pair.events[1])
    assert _is_repair_target(pair) is True


def test_only_repair_under_force_clears_a_stored_pair(
    tmp_path: Path, settings_for, monkeypatch
):
    """The re-run that used to reproduce the pair now converges, so the unit leaves the target list.

    id: ADR-0007
    """
    root = tmp_path / "archive"
    unit_dir = root / "2024-07" / "2024-07-01_0900_Miete_1001"
    unit_dir.mkdir(parents=True)
    (unit_dir / BODY).write_text(f"Hallo,\n\n{QUOTE}\n", encoding="utf-8")
    first = _chunk(_record(date="2024-07-15", precision="day")).events[0]
    pair = verify_analysis(
        replace(
            _as_analysis(merge_results([])),
            events=(first, replace(first, precision="month")),
        ),
        {BODY: QUOTE},
    )
    store.save(unit_dir, pair)
    assert _is_repair_target(store.load(unit_dir)) is True

    def two_precisions(prompt: str) -> dict:
        return {
            "language": "German",
            "gist": "Miete",
            "events": [
                _record(date="2024-07-15", precision="day"),
                _record(date="2024-07-15", precision="month"),
            ],
            "action_items": [],
            "participants": [],
        }

    settings = settings_for(root, force=True, **{"analysis.strategy": "structured"})
    provider = FakeProvider(structured=two_precisions)
    patch_provider(monkeypatch, provider)
    process_mailbox_timeline(settings, only_repair=True)

    assert provider.structured_prompts, "the stored pair must be re-analysed"
    stored = store.load(unit_dir)
    assert len(stored.events) == 1
    assert stored.events[0].verified is True
    assert _is_repair_target(stored) is False


def _as_analysis(merged):
    from email_to_disk.analysis.schema import SCHEMA_VERSION, EmailAnalysis

    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1001",
        sent_at="2024-07-01T09:00:00+02:00",
        subject="Miete",
        language="de",
        participants=(),
        gist="",
        events=merged.events,
        action_items=merged.action_items,
        model="test",
        generated_at="2024-07-01T10:00:00+00:00",
        strategy="structured",
        folder="2024-07-01_0900_Miete_1001",
    )
