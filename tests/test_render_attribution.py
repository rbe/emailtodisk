"""``render`` says who said each record, to whom and when (feature 40, step 7).

Under every event and action item, ``unit_summary.md`` and the timeline shards
carry one ``said:`` line, computed by the functions ``index`` uses -
``attribution.unit_spans`` and ``attribute`` - over the unit's own files. The
archives here are built the way acquisition writes one (a real ``email.eml``, a
body the exporter would write, a chat imported through the real importer), by
the helpers the index's own tests use, so the line a reader sees is the row the
index stores. Called without attributions, every renderer is what it was.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from email import message_from_bytes, policy
from pathlib import Path

import pytest

from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.analysis import attribution, pipeline, store
from email_to_disk.analysis.attribution import (
    LOCATION_CITATION,
    LOCATION_QUOTE,
    Attribution,
)
from email_to_disk.analysis.pipeline import process_mailbox_timeline, render_mailbox
from email_to_disk.analysis.render import (
    SAID_PARTIES_SHOWN,
    WhoSaid,
    _escaped,
    format_action_item,
    format_event,
    render_email_summary,
    render_master_timeline,
)
from email_to_disk.analysis.schema import (
    ActionItem,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.analysis.shards import SHARD_DIRNAME, write_timeline
from email_to_disk.archive import time_frame
from email_to_disk.archive.envelope import Envelope, Moment, Party
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    render_manifest,
)
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.schema import index_path
from tests.fixtures.mailbox import build_eml
from tests.test_analysis_render import (
    HOSTILE_STRINGS,
    _outside_code_spans,
    _skeleton,
    _unescaped,
)
from tests.test_analyzers import FakeProvider, patch_provider
from tests.test_index_record_roles import (
    ANNA,
    BERND,
    LETTER,
    RALF,
    REPLY_BODY,
    SUMMER,
    chat_archive,
    document_unit,
    event,
    item,
    mail,
    mail_participants,
    save,
)
from tests.test_timeline_shards import analysis as folder_analysis

ZONE = "Europe/Berlin"

#: The line under each sender's own text in the reply fixtures, and its quoted history's.
RALF_TO_ANNA = (
    r"said by: Ralf Bensmann \<ralf@example.test\> (headers)"
    r" · said to: Anna Schmidt \<anna@example.test\> (headers)"
    " · said at: 2018-06-08 09:00:00 (headers)"
)
ANNA_QUOTED = (
    r"said by: Anna Schmidt \<anna@example.test\> (quoted-header) · said to: unknown"
    " · said at: 2018-06-07 10:00 (quoted-header) · read from: quoted history"
)


def summary(unit: Path) -> str:
    return (unit / "unit_summary.md").read_text(encoding="utf-8")


#: The labels of the lines that say who said a record.
SAID_LABELS = (
    "said by: ",
    "signed by: ",
    "said to: ",
    "said at: ",
    "passed on by: ",
    "read from: ",
    "disputed: ",
)


def said_lines(text: str) -> list[str]:
    """The lines of one bullet, or of the section "Who said it", that say who said it."""
    lines = [line.strip().removeprefix("- ") for line in text.split("\n")]
    return [line for line in lines if line.startswith(SAID_LABELS)]


def said_for(text: str, quote: str) -> str:
    """Who said the one record whose quote is ``quote``: its own lines, or the shared ones."""
    found = [
        bullet
        for bullet in re.split(r"\n(?!  )", text)
        if f'\n  - quote: "{quote}"\n' in bullet
    ]
    assert len(found) == 1, (quote, found)
    _, _, shared = text.partition("## Who said it")
    shared, _, _ = shared.partition("\n## ")
    said = said_lines(found[0]) or said_lines(shared)
    assert said, found[0]
    return " · ".join(said)


def attach_letter(unit: Path) -> None:
    """``LETTER`` as the converted sidecar of a PDF attached to the mail."""
    (unit / "mahnung.pdf").write_bytes(b"%PDF-1.4 placeholder")
    (unit / "mahnung.pdf.md").write_text(LETTER, encoding="utf-8")
    (unit / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"mahnung.pdf.md": SidecarRecord(source_file="mahnung.pdf")}),
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Mail: own text, quoted history, forwards, letters, pages
# ---------------------------------------------------------------------------


def test_a_reply_s_quoted_history_is_its_author_s_and_says_so(tmp_path, settings_for):
    """id: ADR-0007"""
    original = mail(
        tmp_path,
        "2018-06-07_1000_orig_0001",
        body="Die Miete ist seit März offen.\nBitte zahlen Sie bis Freitag.\n",
        sender=ANNA,
        to=RALF,
        sent=datetime(2018, 6, 7, 10, 0, tzinfo=SUMMER),
        message_id="original",
    )
    save(original, events=[event("Die Miete ist seit März offen.")])
    reply = mail(
        tmp_path, "2018-06-08_0900_reply_0002", body=REPLY_BODY, replies_to="original"
    )
    save(
        reply,
        events=[
            event("ich habe die Rechnung am Montag bezahlt"),
            event("Die Miete ist seit März offen"),
        ],
        items=[item("Bitte zahlen Sie bis Freitag")],
        participants=mail_participants(),
    )

    render_mailbox(settings_for(tmp_path))

    # The original's own sentence: hers, to him, at her mail's time.
    assert said_for(summary(original), "Die Miete ist seit März offen.") == (
        r"said by: Anna Schmidt \<anna@example.test\> (headers)"
        r" · said to: Ralf Bensmann \<ralf@example.test\> (headers) · said at: 2018-06-07 10:00:00 (headers)"
    )
    # In the reply, the replier's own text is his, and the sentence he quotes is
    # still hers - never the person quoting it - and is marked as quoted history.
    assert (
        said_for(summary(reply), "ich habe die Rechnung am Montag bezahlt")
        == RALF_TO_ANNA
    )
    assert said_for(summary(reply), "Die Miete ist seit März offen") == ANNA_QUOTED
    # An action item gets the same line as an event.
    assert said_for(summary(reply), "Bitte zahlen Sie bis Freitag") == ANNA_QUOTED


def test_every_addressee_of_the_mail_is_named(tmp_path, settings_for):
    """id: ADR-0007"""
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=REPLY_BODY, cc=BERND)
    save(unit, events=[event("ich habe die Rechnung am Montag bezahlt")])

    render_mailbox(settings_for(tmp_path))

    assert said_for(summary(unit), "ich habe die Rechnung am Montag bezahlt") == (
        r"said by: Ralf Bensmann \<ralf@example.test\> (headers)"
        r" · said to: Anna Schmidt \<anna@example.test\>; Bernd Krause \<bernd@example.test\> (headers)"
        " · said at: 2018-06-08 09:00:00 (headers)"
    )


def test_a_time_is_the_declared_zone_s_clock_with_the_source_s_own_where_it_differs(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    stamp = datetime(2018, 6, 8, 7, 0, tzinfo=timezone.utc)
    body = "Gut so.\n\nAm 7. Juni schrieb Anna Schmidt <anna@example.test>:\n> Die Heizung ist kalt.\n"
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=body, sent=stamp)
    save(unit, events=[event("Gut so"), event("Die Heizung ist kalt")])

    render_mailbox(settings_for(tmp_path))
    text = summary(unit)

    # The rule `Sent` is shown by: Berlin's clock, and the sender's own beside it.
    shown = time_frame.shown(stamp.isoformat(), ZONE)
    assert shown == "2018-06-08 09:00:00 (sent 2018-06-08 07:00:00 +00:00)"
    assert said_for(text, "Gut so").endswith(f" · said at: {shown} (headers)")
    # A time the attribution line states and this archive cannot read: unknown,
    # as written - escaped like any stranger's text, so "7." opens no list.
    assert said_for(text, "Die Heizung ist kalt") == (
        r"said by: Anna Schmidt \<anna@example.test\> (quoted-header) · said to: unknown"
        r' · said at: unknown ("7\. Juni") · read from: quoted history'
    )


def test_a_forwarded_message_is_its_author_s_passed_on_by_the_forwarder(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    inner = build_eml(
        sender="Hausverwaltung Nord <info@hv-nord.test>",
        to=RALF,
        date=datetime(2018, 6, 5, 8, 30, tzinfo=SUMMER),
        message_id="<inner@hv-nord.test>",
        subject="Mahnung",
        body_text="Die Miete für März ist weiterhin offen.",
    )
    outer = build_eml(
        sender=RALF,
        to=BERND,
        date=datetime(2018, 6, 8, 9, 0, tzinfo=SUMMER),
        message_id="<outer@example.test>",
        subject="Fwd: Mahnung",
        body_text="Zur Info, siehe unten.",
        forwarded=inner,
    )
    unit = tmp_path / "2018-06-08_0900_fwd_0001"
    unit.mkdir()
    extract_body_and_attachments(message_from_bytes(outer, policy=policy.default), unit)
    (unit / "email.eml").write_bytes(outer)
    (unit / UNIT_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "kind": "mail",
                "subject": "Fwd: Mahnung",
                "date": "2018-06-08T09:00:00+02:00",
            }
        ),
        encoding="utf-8",
    )
    save(
        unit,
        events=[
            event("Die Miete für März ist weiterhin offen"),
            event("Zur Info, siehe unten"),
        ],
    )

    render_mailbox(settings_for(tmp_path))
    text = summary(unit)

    assert said_for(text, "Die Miete für März ist weiterhin offen") == (
        r"said by: Hausverwaltung Nord \<info@hv-nord.test\> (forwarded)"
        r" · said to: Ralf Bensmann \<ralf@example.test\> (forwarded) · said at: 2018-06-05 08:30:00 (forwarded)"
        r" · passed on by: Ralf Bensmann \<ralf@example.test\> (headers) at 2018-06-08 09:00:00 (headers)"
        " · read from: a forwarded message"
    )
    assert said_for(text, "Zur Info, siehe unten") == (
        r"said by: Ralf Bensmann \<ralf@example.test\> (headers)"
        r" · said to: Bernd Krause \<bernd@example.test\> (headers) · said at: 2018-06-08 09:00:00 (headers)"
    )


def test_a_letter_is_its_writer_s_signed_by_its_signer_and_passed_on_by_the_mail_s_sender(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    unit = mail(
        tmp_path, "2018-06-08_0900_letter_0001", body="Anbei die Mahnung.\n", to=BERND
    )
    attach_letter(unit)
    save(
        unit,
        events=[
            event("die Miete für März ist offen", file="mahnung.pdf.md"),
            event("Anbei die Mahnung"),
        ],
        participants=mail_participants(to=(BERND,)),
    )

    render_mailbox(settings_for(tmp_path))
    text = summary(unit)

    # The organisation in the closing wrote it; "i.A. Weber" signed it; the
    # salutation says to whom; the date line says when, to the day; the mail's
    # sender passed it on, at the mail's time.
    assert said_for(text, "die Miete für März ist offen") == (
        "said by: Hausverwaltung Nord GmbH (letter) · signed by: Weber (letter)"
        " · said to: Frau Schmidt (letter) · said at: 2018-06-07 (letter)"
        r" · passed on by: Ralf Bensmann \<ralf@example.test\> (headers) at 2018-06-08 09:00:00 (headers)"
    )
    assert said_for(text, "Anbei die Mahnung") == (
        r"said by: Ralf Bensmann \<ralf@example.test\> (headers)"
        r" · said to: Bernd Krause \<bernd@example.test\> (headers) · said at: 2018-06-08 09:00:00 (headers)"
    )


def test_where_the_letter_and_the_model_disagree_both_are_shown_and_marked(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    unit = mail(
        tmp_path, "2018-06-08_0900_letter_0001", body="Anbei die Mahnung.\n", to=BERND
    )
    attach_letter(unit)
    named = Participant(
        "Bernd Krause",
        "",
        "recipient",
        provenance="document",
        source=SourceRef("mahnung.pdf.md", "Herr Krause"),
    )
    save(
        unit,
        events=[event("die Miete für März ist offen", file="mahnung.pdf.md")],
        participants=[*mail_participants(to=(BERND,)), named],
    )

    render_mailbox(settings_for(tmp_path))

    assert (
        " · said to: Frau Schmidt (letter, disputed); Bernd Krause (named-in-text, disputed) · "
        in said_for(summary(unit), "die Miete für März ist offen")
    )


def test_an_imported_web_page_is_its_author_s_to_the_public(tmp_path, settings_for):
    """id: ADR-0007"""
    html = (
        '<html><head><meta name="author" content="Maria Weber">'
        '<meta property="article:published_time" content="2024-03-01T10:00:00+01:00">'
        "</head><body><p>Die Sprechstunde entfällt am Freitag.</p></body></html>"
    )
    unit = document_unit(
        tmp_path,
        "2024-05-01_1200_hinweis_0001",
        {
            "hinweis.html": html,
            "hinweis.html.md": "Die Sprechstunde entfällt am Freitag.\n",
        },
        kind="webpage",
        source_url="https://example.test/hinweis",
    )
    (unit / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"hinweis.html.md": SidecarRecord(source_file="hinweis.html")}),
        encoding="utf-8",
    )
    save(
        unit,
        events=[event("Die Sprechstunde entfällt am Freitag", file="hinweis.html.md")],
    )

    render_mailbox(settings_for(tmp_path))

    assert said_for(summary(unit), "Die Sprechstunde entfällt am Freitag") == (
        "said by: Maria Weber (page) · said to: the public · said at: 2024-03-01 10:00:00 (page)"
    )


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


def test_a_chat_record_is_its_speaker_s_to_the_reply_target_or_the_conversation(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    root, (first, second) = chat_archive(tmp_path, settings_for)
    save(
        first,
        events=[
            event("Danke dir"),
            event("Ich zahle ab Mai"),
            event("Die Miete ist überwiesen"),
        ],
    )
    save(
        second, events=[event("Wer zahlt die Nebenkosten?")], items=[item("Danke dir")]
    )

    render_mailbox(settings_for(root))
    one, two = summary(first), summary(second)

    # A reply names its target, at the line's minute.
    assert (
        said_for(one, "Danke dir")
        == "said by: Bob (headers) · said to: Anna (headers) · said at: 2024-03-01 10:02:00 (headers)"
    )
    # No target: everyone else who spoke in the conversation, in either burst.
    assert said_for(one, "Die Miete ist überwiesen") == (
        "said by: Anna (headers) · said to: Bob; Dora (conversation) · said at: 2024-03-01 10:01:00 (headers)"
    )
    assert said_for(two, "Wer zahlt die Nebenkosten?") == (
        "said by: Dora (headers) · said to: Anna; Bob (conversation) · said at: 2024-03-02 15:00:00 (headers)"
    )
    # A forward is the words of whom it came from, passed on by its poster at that minute.
    assert said_for(one, "Ich zahle ab Mai") == (
        "said by: Carol (headers) · said to: unknown · said at: unknown · passed on by: Bob (headers) at 2024-03-01 10:03:00 (headers)"
    )
    # Burst two's record of burst one's message, read from the marked context.
    assert said_for(two, "Danke dir") == (
        "said by: Bob (headers) · said to: Anna (headers) · said at: 2024-03-01 10:02 (headers)"
        " · read from: the previous burst"
    )


# ---------------------------------------------------------------------------
# Nobody can be named
# ---------------------------------------------------------------------------


def test_a_record_nobody_can_be_named_for_says_unknown_and_why(tmp_path, settings_for):
    """id: ADR-0007"""
    body = (
        "Die Miete ist seit März offen.\n"
        "\n"
        "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
        "> Die Miete ist seit März offen.\n"
    )
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=body)
    save(
        unit,
        events=[
            event("Die Miete ist seit März offen"),  # in his text and in hers
            event("Die Heizung ist kalt"),  # in neither
            event("nirgends", file="fehlt.pdf.md"),  # a file the unit does not have
        ],
    )

    render_mailbox(settings_for(tmp_path))
    text = summary(unit)

    assert said_for(text, "Die Miete ist seit März offen") == (
        "said by: unknown (ambiguous: the quote is in text by more than one author)"
    )
    assert said_for(text, "Die Heizung ist kalt") == (
        "said by: unknown (unlocated: the quote is not found in any one author's text)"
    )
    assert (
        said_for(text, "nirgends")
        == "said by: unknown (no-source: the cited file is missing or empty)"
    )


def test_a_quote_not_in_one_passage_of_a_one_author_file_is_that_author_s_and_says_why(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    unit = mail(tmp_path, "2018-06-08_0900_mail_0001", body="Alles bezahlt.\n")
    save(unit, events=[event("Alles ist bezahlt")])

    render_mailbox(settings_for(tmp_path))

    assert said_for(summary(unit), "Alles ist bezahlt") == (
        f"{RALF_TO_ANNA} · read from: the whole file, the quote is not in one passage"
    )


# ---------------------------------------------------------------------------
# Names from strangers' mail are escaped like model text
# ---------------------------------------------------------------------------

RECORD = Event(
    date="2024-01-10",
    precision="day",
    kind=EventKind.PAYMENT,
    subtype="",
    description="Zahlung eingegangen",
    actors=("Anna",),
    source=SourceRef("message_body.txt", "Zahlung eingegangen"),
    confidence=0.9,
)


def stated_by(value: str) -> Attribution:
    """Every string a stranger's file can put on the line, set to ``value``."""
    party = Party(name=value, address=value, evidence="headers")
    envelope = Envelope(
        authors=(party,),
        addressees=(party, Party(name=value, evidence="conversation")),
        passed_on_by=party,
        passed_on_at=Moment(
            stamp="2024-01-10T08:00:00+01:00", precision="second", evidence="headers"
        ),
        signed_by=party,
        said_at=Moment(stamp="", evidence="quoted-header", text=value),
    )
    return Attribution(LOCATION_QUOTE, envelope, None)


@pytest.mark.parametrize("hostile", HOSTILE_STRINGS)
def test_a_hostile_name_is_escaped_and_cannot_reshape_the_page(hostile):
    """id: ADR-0007"""
    baseline = format_event(RECORD, said=stated_by("benign text"))
    output = format_event(RECORD, said=stated_by(hostile))

    assert _skeleton(output) == _skeleton(baseline)
    for line in output.split("\n"):
        outside = _outside_code_spans(line)  # asserts every code span closes, too
        assert re.search(r"(?<!\\)[|<>]", outside) is None, line
    wanted = " ".join(hostile.split())
    if wanted:
        assert wanted in _unescaped(output)


def test_a_hostile_display_name_in_a_mail_header_is_escaped(tmp_path, settings_for):
    """id: ADR-0007"""
    hostile = '"<img src=x onerror=alert(1)> **Boss** | `tick` [link](http://evil.test) # _x_" <boss@example.test>'
    unit = mail(
        tmp_path,
        "2018-06-08_0900_mail_0001",
        body="Zahlen Sie bis Freitag.\n",
        sender=hostile,
    )
    save(unit, events=[event("Zahlen Sie bis Freitag")])

    render_mailbox(settings_for(tmp_path))
    said = said_for(summary(unit), "Zahlen Sie bis Freitag")

    assert said.startswith(
        r"said by: \<img src=x onerror=alert(1)\> \*\*Boss\*\* \| \`tick\` \[link\](http://evil.test) # \_x\_"
        r" \<boss@example.test\> (headers) · said to: "
    )
    assert re.search(r"(?<!\\)[<>|`*_\[\]]", said) is None


def test_a_crowd_of_addressees_is_counted_past_the_first_few():
    """id: ADR-0007"""
    crowd = tuple(
        Party(name=f"Person {n}", evidence="conversation")
        for n in range(SAID_PARTIES_SHOWN + 3)
    )
    said = Attribution(
        LOCATION_QUOTE,
        Envelope(authors=(Party(name="Anna", evidence="headers"),), addressees=crowd),
        None,
    )

    [line] = [
        at for at in said_lines(format_event(RECORD, said=said)) if "Person" in at
    ]

    assert line.endswith(f"; Person {SAID_PARTIES_SHOWN - 1} and 3 more (conversation)")
    assert f"Person {SAID_PARTIES_SHOWN} " not in line


def test_parties_known_in_different_ways_each_say_how():
    """id: ADR-0007"""
    said = Attribution(
        LOCATION_QUOTE,
        Envelope(
            authors=(Party(name="Anna", evidence="headers"),),
            addressees=(
                Party(name="Bob"),
                Party(name="Weber, Cara", evidence="letter"),
            ),
        ),
        None,
    )

    assert "said to: Bob (unknown); Weber, Cara (letter)" in said_lines(
        format_event(RECORD, said=said)
    )


# ---------------------------------------------------------------------------
# Without attributions nothing changes; with them nothing else does
# ---------------------------------------------------------------------------


def test_without_attributions_every_renderer_is_what_it_was(tmp_path):
    """id: ADR-0007"""
    item_record = ActionItem(
        "Rechnung pruefen",
        "Ralf",
        "2024-01-31",
        SourceRef("message_body.txt", "Bitte pruefen"),
    )
    unit = mail(
        tmp_path,
        "2024-01-10_0800_mail_0001",
        body="Zahlung eingegangen. Bitte pruefen.\n",
    )
    save(unit, events=[RECORD], items=[item_record])
    analysis = store.load(unit)
    other = store.load(unit)  # equal, and not the same object

    # One line for each fact, and none on who said it.
    assert format_event(RECORD) == (
        "- **2024-01-10** Zahlung eingegangen\n"
        "  - kind: `payment`\n"
        "  - about: Anna\n"
        '  - quote: "Zahlung eingegangen"\n'
        "  - source: `message_body.txt`"
    )
    assert format_event(RECORD, said=None) == format_event(RECORD)
    assert format_action_item(item_record, said=None) == format_action_item(item_record)
    page = render_email_summary(analysis)
    assert not said_lines(page)
    assert render_email_summary(analysis, said=None) == page
    assert render_email_summary(analysis, said={}) == page
    timeline = render_master_timeline([analysis])
    assert not said_lines(timeline)
    assert render_master_timeline([analysis], said=WhoSaid()) == timeline
    # Attributions held for another analysis object are not this one's.
    said = {RECORD.source: Attribution(LOCATION_QUOTE, Envelope(), None)}
    assert render_master_timeline([analysis], said=WhoSaid([(other, said)])) == timeline

    storage = ArchiveStorage(tmp_path)
    write_timeline(storage, [analysis])
    shard = (tmp_path / SHARD_DIRNAME / "2024-01.md").read_bytes()
    write_timeline(storage, [analysis], said=None)
    assert (tmp_path / SHARD_DIRNAME / "2024-01.md").read_bytes() == shard
    assert not said_lines(shard.decode("utf-8"))


def test_what_the_records_share_stands_once_and_nothing_else_moves(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=REPLY_BODY)
    save(
        unit,
        events=[
            event("Die Miete ist seit März offen", actors=("Anna",)),
            event("ich habe die Rechnung am Montag bezahlt"),
        ],
        items=[item("Bitte zahlen Sie bis Freitag")],
    )

    render_mailbox(settings_for(tmp_path))

    without = render_email_summary(store.load(unit), zone=ZONE)
    page = summary(unit)
    head, _, rest = page.partition("## Who said it")
    shared, _, records = rest.partition("## Events")
    assert " · ".join(said_lines(shared)) == ANNA_QUOTED
    # Only the record that differs says who said it.
    assert " · ".join(said_lines(records)) == RALF_TO_ANNA
    kept = [
        line
        for line in records.split("\n")
        if not line.strip("- ").startswith(SAID_LABELS)
    ]
    assert head + "## Events" + "\n".join(kept) == without
    assert "  - about: Anna\n" in page


def test_one_record_says_itself_who_said_it(tmp_path, settings_for):
    """id: ADR-0007"""
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=REPLY_BODY)
    save(unit, events=[event("Die Miete ist seit März offen")])

    render_mailbox(settings_for(tmp_path))

    assert "## Who said it" not in summary(unit)
    assert said_for(summary(unit), "Die Miete ist seit März offen") == ANNA_QUOTED


# ---------------------------------------------------------------------------
# The timeline, and the units that cannot be attributed
# ---------------------------------------------------------------------------


def test_a_timeline_shard_carries_the_line_between_the_source_and_the_message(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=REPLY_BODY)
    save(unit, events=[event("Die Miete ist seit März offen")])

    render_mailbox(settings_for(tmp_path))

    text = (tmp_path / SHARD_DIRNAME / "2018-06.md").read_text(encoding="utf-8")
    assert said_for(text, "Die Miete ist seit März offen") == ANNA_QUOTED
    lines = [line.partition(":")[0].strip("- ") for line in text.split("\n")]
    at = lines.index("source")
    assert lines[at + 1 : at + 6] == [
        "said by",
        "said to",
        "said at",
        "read from",
        "message",
    ]


def test_two_units_under_one_folder_name_keep_their_own_speakers():
    """id: ADR-0007"""
    anna = Attribution(
        LOCATION_QUOTE,
        Envelope(authors=(Party(name="Anna", evidence="headers"),)),
        None,
    )
    bob = Attribution(
        LOCATION_QUOTE, Envelope(authors=(Party(name="Bob", evidence="headers"),)), None
    )
    # Same folder name, same record: equal analyses of two different units.
    one = folder_analysis(
        "2024-01-10_0800_same_0001", "2024-01-10T08:00:00+01:00", [RECORD]
    )
    twin = folder_analysis(
        "2024-01-10_0800_same_0001", "2024-01-10T08:00:00+01:00", [RECORD]
    )
    assert one == twin and one is not twin

    text = render_master_timeline(
        [one, twin],
        said=WhoSaid([(one, {RECORD.source: anna}), (twin, {RECORD.source: bob})]),
    )

    assert text.index("said by: Anna (headers)") < text.index("said by: Bob (headers)")


def test_a_unit_whose_files_cannot_be_read_or_cut_renders_as_before_and_is_counted(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    real = attribution.mail_spans

    def breaks_on(text, own, **kwargs):
        if "KAPUTT" in text:
            raise RuntimeError("a body this cutter cannot read")
        return real(text, own, **kwargs)

    monkeypatch.setattr(attribution, "mail_spans", breaks_on)
    broken = mail(tmp_path, "2018-06-08_0900_broken_0001", body="KAPUTT und offen.\n")
    save(broken, events=[event("KAPUTT")])
    gone = mail(tmp_path, "2018-06-08_0900_gone_0002", body="Weg.\n")
    save(gone, events=[event("Weg")])
    (gone / "message_body.txt").unlink()  # no source left at all
    fine = mail(tmp_path, "2018-06-09_0900_fine_0003", body="Alles bezahlt.\n")
    save(fine, events=[event("Alles bezahlt")])

    assert render_mailbox(settings_for(tmp_path)) == 3

    for unit in (broken, gone):
        assert summary(unit) == render_email_summary(store.load(unit), zone=ZONE)
    assert said_for(summary(fine), "Alles bezahlt").startswith(
        r"said by: Ralf Bensmann \<ralf@example.test\> (headers)"
    )
    assert "2 unit(s) are shown without who said each record" in capsys.readouterr().out


def test_render_reads_the_conversation_once_per_run(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root, (first, second) = chat_archive(tmp_path, settings_for)
    save(first, events=[event("Die Miete ist überwiesen")])
    save(second, events=[event("Wer zahlt die Nebenkosten?")])
    calls = counting(monkeypatch)

    render_mailbox(settings_for(root))

    assert len(calls) == 1


def counting(monkeypatch) -> list:
    calls: list = []
    real = pipeline.conversation_members

    def counted(storage):
        calls.append(storage)
        return real(storage)

    monkeypatch.setattr(pipeline, "conversation_members", counted)
    return calls


# ---------------------------------------------------------------------------
# summarize writes the same line, by the same functions
# ---------------------------------------------------------------------------


def test_summarize_writes_the_line_and_reads_the_conversation_once(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root, (first, second) = chat_archive(tmp_path, settings_for)
    calls = counting(monkeypatch)

    def respond(prompt: str) -> dict:
        # Burst two shows burst one's last messages as context, so its own line decides.
        quote = (
            "Wer zahlt die Nebenkosten?"
            if "Wer zahlt die Nebenkosten?" in prompt
            else "Die Miete ist überwiesen"
        )
        return {
            "language": "German",
            "gist": "a gist",
            "participants": [],
            "events": [
                {
                    "date": "2024-03-01",
                    "precision": "day",
                    "kind": "statement",
                    "subtype": "",
                    "description": "something was stated",
                    "actors": [],
                    "source": {"file": "message_body.txt", "quote": quote},
                    "confidence": 0.9,
                }
            ],
            "action_items": [],
        }

    patch_provider(monkeypatch, FakeProvider(structured=respond))
    process_mailbox_timeline(settings_for(root))

    assert len(calls) == 1
    assert said_for(summary(first), "Die Miete ist überwiesen") == (
        "said by: Anna (headers) · said to: Bob; Dora (conversation) · said at: 2024-03-01 10:01:00 (headers)"
    )
    assert said_for(summary(second), "Wer zahlt die Nebenkosten?") == (
        "said by: Dora (headers) · said to: Anna; Bob (conversation) · said at: 2024-03-02 15:00:00 (headers)"
    )


# ---------------------------------------------------------------------------
# The line names whom the index names
# ---------------------------------------------------------------------------


def test_the_line_and_the_index_agree(tmp_path, settings_for):
    """id: ADR-0007"""
    unit = mail(tmp_path, "2018-06-08_0900_reply_0001", body=REPLY_BODY, cc=BERND)
    attach_letter(unit)
    quotes = [
        "ich habe die Rechnung am Montag bezahlt",
        "Die Miete ist seit März offen",
        "Die Heizung ist kalt",
    ]
    save(
        unit,
        events=[
            *(event(quote) for quote in quotes),
            event("die Miete für März ist offen", file="mahnung.pdf.md"),
        ],
        participants=mail_participants(to=(ANNA, BERND)),
    )

    render_mailbox(settings_for(tmp_path))
    build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    text = summary(unit)

    rows = conn.execute(
        "SELECT e.quote, s.location, e.id FROM events e JOIN statements s"
        " ON s.record_kind = 'event' AND s.record_id = e.id"
    ).fetchall()
    assert len(rows) == 4
    for quote, location, record_id in rows:
        said = said_for(text, quote)
        if location in (LOCATION_QUOTE, LOCATION_CITATION):
            by, _, rest = said.partition(" · said to: ")
            for role, shown in (("speaker", by), ("addressee", rest.split(" · ")[0])):
                for (value,) in conn.execute(
                    "SELECT value FROM record_roles WHERE record_kind = 'event' AND record_id = ? AND role = ?",
                    (record_id, role),
                ):
                    assert _escaped(value) in shown, (quote, role, value, said)
        else:
            assert said.startswith(f"said by: unknown ({location}: "), (quote, said)
