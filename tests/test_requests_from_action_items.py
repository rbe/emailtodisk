"""A request the model wrote only as an action item gets its `request` event (wave 123).

Rule 5 of the prompt says a request that becomes an action item is still a
`request` event. On the owner's runs the model often wrote the action item
alone, and an action item takes no part in obligations, so the request never
reached `--unanswered`. Decided 21 November: the analyzer adds the event, marks
it ``added_from = "action_item"``, and verification checks its quote like any
other.
"""

from __future__ import annotations

from email_to_disk.analysis.analyzers.structured import (
    StructuredAnalyzer,
    parse_extraction,
    requests_for_action_items,
)
from email_to_disk.analysis.render import format_event
from email_to_disk.analysis.schema import (
    ADDED_FROM_ACTION_ITEM,
    ActionItem,
    Event,
    EventKind,
    SourceRef,
)
from email_to_disk.analysis.serde import event_from_dict, event_to_dict
from email_to_disk.archive.storage import ArchiveStorage
from tests.test_analyzers import FakeProvider

BODY = "message_body.txt"
ASK = "bitte senden Sie mir bis zum 12.02.2024 die unterschriebene Erklaerung"


def _event(kind: EventKind, quote: str) -> Event:
    return Event(
        date="2024-02-29",
        precision="day",
        kind=kind,
        subtype="",
        description="a record",
        actors=(),
        source=SourceRef(BODY, quote),
        confidence=0.9,
    )


def _item(quote: str = ASK, due: str | None = "2024-02-12") -> ActionItem:
    return ActionItem(
        description="Die Erklaerung zuruecksenden",
        owner="Frau Berger",
        due=due,
        source=SourceRef(BODY, quote),
    )


def test_an_action_item_without_its_request_gets_one():
    """id: ADR-0007"""
    deadline = _event(EventKind.DEADLINE, "Die Frist laeuft am 29.02.2024 ab")

    events = requests_for_action_items((deadline,), (_item(),))

    assert events[0] == deadline, "the model's own records keep their places"
    added = events[1]
    assert added.kind is EventKind.REQUEST
    assert added.source == SourceRef(BODY, ASK)
    assert (added.date, added.precision) == ("2024-02-12", "day")
    assert added.description == "Die Erklaerung zuruecksenden"
    assert added.actors == ("Frau Berger",)
    assert added.added_from == ADDED_FROM_ACTION_ITEM


def test_no_due_date_gives_an_undated_request():
    """id: ADR-0007"""
    (added,) = requests_for_action_items((), (_item(due=None),))
    assert (added.date, added.precision) == (None, "unknown")


def test_an_event_on_the_same_sentence_of_any_kind_stops_it():
    """A payment asked for is a payment, not also a request.

    The quotes need not be equal: the model quotes the same sentence with a
    different span for the event and for the action item.

    id: ADR-0007
    """
    for kind, quote in (
        (EventKind.REQUEST, "bitte senden Sie mir bis zum 12.02.2024"),
        (
            EventKind.PAYMENT,
            "Bitte senden Sie mir bis zum 12.02.2024 die unterschriebene Erklaerung, danke",
        ),
        (EventKind.DEADLINE, ASK),
    ):
        existing = _event(kind, quote)
        assert requests_for_action_items((existing,), (_item(),)) == (existing,), kind


def test_two_action_items_on_one_sentence_add_one_request():
    """id: ADR-0007"""
    events = requests_for_action_items((), (_item(), _item()))
    assert len(events) == 1


def test_an_action_item_with_no_quote_adds_nothing():
    """id: ADR-0007"""
    assert requests_for_action_items((), (_item(quote="  "),)) == ()


def test_the_model_cannot_mark_its_own_record_as_added():
    """id: ADR-0007"""
    payload = {
        "events": [
            {
                **event_to_dict(_event(EventKind.REQUEST, ASK)),
                "added_from": "action_item",
            }
        ],
        "action_items": [],
    }
    (parsed,) = parse_extraction(payload, BODY).events
    assert parsed.added_from == ""


def test_the_mark_is_stored_and_an_older_file_reads_as_model_written():
    """id: ADR-0007"""
    (added,) = requests_for_action_items((), (_item(),))
    stored = event_to_dict(added)
    assert stored["added_from"] == ADDED_FROM_ACTION_ITEM
    assert event_from_dict(stored) == added

    older = {
        k: v
        for k, v in event_to_dict(_event(EventKind.REQUEST, ASK)).items()
        if k != "added_from"
    }
    assert event_from_dict(older).added_from == ""
    assert event_from_dict({**older, "added_from": "something else"}).added_from == ""


def test_the_analyzer_adds_the_request_and_says_so(
    synthetic_mailbox, settings_for, capsys
):
    """id: ADR-0007"""
    storage = ArchiveStorage(synthetic_mailbox)
    ctx = storage.load_unit(storage.list_unit_dirs()[0])
    assert ctx is not None
    payload = {
        "language": "German",
        "gist": "Eine Bitte.",
        "participants": [],
        "events": [],
        "action_items": [
            {
                "description": "Die Erklaerung zuruecksenden",
                "owner": "",
                "due": "2024-02-12",
                "source": {"file": BODY, "quote": ASK},
            }
        ],
    }

    analysis = StructuredAnalyzer().analyze(
        ctx,
        FakeProvider(structured=lambda _prompt: payload),
        settings_for(synthetic_mailbox),
    )

    assert [(e.kind, e.added_from) for e in analysis.events] == [
        (EventKind.REQUEST, ADDED_FROM_ACTION_ITEM)
    ]
    assert "1 request event(s) added from action items" in capsys.readouterr().out


def test_the_summary_marks_an_added_request_and_only_that():
    """id: ADR-0007"""
    (added,) = requests_for_action_items((), (_item(),))
    assert "_(added from an action item)_" in format_event(added)
    assert "added from" not in format_event(_event(EventKind.REQUEST, ASK))
