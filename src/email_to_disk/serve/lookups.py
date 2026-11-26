"""Vocabulary the workshop reads, from the Python enums, not a second copy.

The query form, topic buttons and status list used to repeat ``EventKind``,
``UnitKind`` and the people buckets in HTML. Adding a kind meant editing both.
``GET /api/lookups`` is the one list the static page fills.
"""

from __future__ import annotations

from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive.units import REGISTERS, UnitKind
from email_to_disk.index.people_edit import (
    PERSON_STATUSES,
    TOPIC_BUTTON_LABELS,
    TOPIC_KINDS,
)


def workshop_lookups() -> dict:
    """JSON the workshop paints once at boot."""
    return {
        "event_kinds": [
            {"value": member.value, "label": member.value} for member in EventKind
        ],
        "source_kinds": [
            {"value": member.value, "label": member.value} for member in UnitKind
        ],
        "registers": [{"value": value, "label": value} for value in REGISTERS],
        "topic_kinds": [
            {"value": kind, "label": TOPIC_BUTTON_LABELS.get(kind, kind)}
            for kind in TOPIC_KINDS
        ],
        "person_statuses": [
            {"value": value, "label": label} for value, label in PERSON_STATUSES
        ],
    }
