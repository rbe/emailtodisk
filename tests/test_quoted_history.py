"""A mail body is cut into the sender's own text, quoted history and forwards (feature 40, step 1).

A reply carries the other party's words under the replier's ``From``. Read
whole, the other party's sentence was filed as the replier's statement (review
RV4). These fixtures are the shapes German and English clients write - Outlook,
Thunderbird, Gmail, Apple Mail, GMX - plus the exporter's own forward markers,
built by running a real ``message/rfc822`` part through the exporter.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.parser import BytesParser
from functools import lru_cache
from pathlib import Path
from random import Random
from zoneinfo import ZoneInfo

import pytest

from email_to_disk.acquire.mime import (
    FORWARDED_CLOSING,
    FORWARDED_OPENING,
    MESSAGE_POLICY,
    extract_body_and_attachments,
)
from email_to_disk.analysis.verify import normalise_for_matching
from email_to_disk.archive.envelope import (
    Envelope,
    Moment,
    Party,
    Span,
    partition_problem,
)
from email_to_disk.archive.html_text import html_to_text
from email_to_disk.archive.quoted_history import _Cutter, mail_spans, parties_of
from email_to_disk.archive.units import BODY_FILENAME
from tests.fixtures.mailbox import build_eml

ZONE = "Europe/Berlin"
OWN, QUOTED, FORWARDED = "own", "quoted", "forwarded"
CET = timezone(timedelta(hours=1))

RALF = Party(
    "Ralf Bensmann",
    "ralf@example.test",
    "headers",
    "From: Ralf Bensmann <ralf@example.test>",
)
ANNA = Party(
    "Anna Schmidt",
    "anna@example.test",
    "headers",
    "To: Anna Schmidt <anna@example.test>",
)


def own_envelope(
    stamp: str | None = "2018-06-08T09:00:00+02:00", author: Party = RALF
) -> Envelope:
    """The mail's own envelope as the caller builds it from the headers."""
    said_at = Moment(stamp, "second", "headers") if stamp else None
    return Envelope(authors=(author,), addressees=(ANNA,), said_at=said_at)


def cut(
    text: str, own: Envelope | None = None, zone: object = ZONE
) -> tuple[Span, ...]:
    own = own_envelope() if own is None else own
    spans = mail_spans(text, own, zone=zone)
    assert partition_problem(text, spans) == ""
    # The same cut without the safety net: a fallback must not be what passed.
    assert _Cutter(text, own, zone, BODY_FILENAME).spans() == spans
    return spans


def kinds(spans: tuple[Span, ...]) -> list[str]:
    return [span.kind for span in spans]


def who(span: Span) -> list[tuple[str, str, str]]:
    return [
        (party.name, party.address, party.evidence) for party in span.envelope.authors
    ]


def to_whom(span: Span) -> list[tuple[str, str]]:
    return [(party.name, party.address) for party in span.envelope.addressees]


# --------------------------------------------------------------------------
# Fixtures: what clients write
# --------------------------------------------------------------------------

OUTLOOK_GERMAN = """Hallo Anna,

passt, ich komme.

Gruß
Ralf

-----Ursprüngliche Nachricht-----
Von: Anna Schmidt <anna@example.test>
Gesendet: Donnerstag, 7. Juni 2018 10:00
An: Ralf Bensmann <ralf@example.test>
Cc: "Meier, Bob" <bob@example.test>
Betreff: AW: Termin

Hallo Ralf,

geht Montag?

Anna

-----Ursprüngliche Nachricht-----
Von: Ralf Bensmann <ralf@example.test>
Gesendet: Mittwoch, 6. Juni 2018 18:30
An: Anna Schmidt <anna@example.test>
Betreff: Termin

Hallo Anna, wann passt es dir?
"""

OUTLOOK_ENGLISH = """Thanks, will do.

Ralf

________________________________
From: Anna Schmidt <anna@example.test>
Sent: Thursday, June 7, 2018 10:00 PM
To: Ralf Bensmann <ralf@example.test>
Subject: RE: Meeting

Monday works for me.

-----Original Message-----
From: Bob Meier [mailto:bob@example.test]\x20
Sent: Wednesday, June 06, 2018 9:15 AM
To: 'Ralf Bensmann'
Cc: Schmidt, Anna; Meier, Bob
Subject: Meeting

Can we meet on Monday?
"""

GMX = """Danke dir.

Gesendet: Donnerstag, 07. Juni 2018 um 10:00 Uhr
Von: "Anna Schmidt" <anna@example.test>
An: ralf@example.test
Betreff: Termin

Hallo Ralf, Montag geht.
"""

THUNDERBIRD_BOTTOM = """Am 07.06.2018 um 10:00 schrieb Anna Schmidt:
> Kannst du Montag?
>
> Anna

Ja, Montag passt.

--\x20
Ralf
"""

THUNDERBIRD_SENDER_FIRST = """Anna Schmidt <anna@example.test> schrieb am 07.06.2018 um 10:00:
> Kannst du Montag?

Ja.
"""

THUNDERBIRD_ENGLISH = """On 07/06/2018 10:00, Anna Schmidt wrote:
> Can you do Monday?

Yes.
"""

GMAIL_ENGLISH = """Sounds good, see you then.

On Thu, Jun 7, 2018 at 10:00 AM Anna Schmidt <anna@example.test> wrote:

> Hi Ralf,
> can you do Monday?
> Anna
"""

GMAIL_GERMAN = """Passt!

Am Do., 7. Juni 2018 um 10:00 Uhr schrieb Anna Schmidt <anna@example.test>:

> Hallo Ralf,
> geht Montag?
"""

APPLE_ENGLISH = """Super.

Sent from my iPhone

> On 7 Jun 2018, at 10:00, Anna Schmidt <anna@example.test> wrote:
>
> Hi Ralf,
> Monday works.
"""

APPLE_GERMAN = """Gerne.

Von meinem iPhone gesendet

> Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:
>\x20
> Hallo Ralf,
> Montag geht.
"""

INLINE = """Hallo Anna,

Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:
> Kannst du am Montag?

Ja, Montag passt.

> Bringst du die Unterlagen mit?

Mache ich.

Bob schrieb mir dazu noch:
> Ich komme auch.

Gruss
Ralf
"""

NESTED = """Super, danke.

Am 08.06.2018 um 08:00 schrieb Anna Schmidt <anna@example.test>:
> Montag passt mir.
>
> Am 07.06.2018 um 18:30 schrieb Bob Meier <bob@example.test>:
> > Wie waere Montag?
> >
> > Bob
>
> Anna
"""

GMAIL_FORWARD = """FYI

---------- Forwarded message ---------
From: Anna Schmidt <anna@example.test>
Date: Thu, Jun 7, 2018 at 10:00 AM
Subject: Termin
To: Ralf Bensmann <ralf@example.test>, "Meier, Bob" <bob@example.test>


Hallo Ralf,
Montag passt.
Anna
"""

APPLE_FORWARD = """Zur Info.

Begin forwarded message:

From: Anna Schmidt <anna@example.test>
Subject: Termin
Date: 7 June 2018 at 10:00:00 CEST
To: Ralf Bensmann <ralf@example.test>

Hallo Ralf, Montag passt.
"""

THUNDERBIRD_FORWARD = """Weiterleitung, wie besprochen.

-------- Weitergeleitete Nachricht --------
Betreff: 	Termin
Datum: 	Thu, 7 Jun 2018 10:00:00 +0200
Von: 	Anna Schmidt <anna@example.test>
An: 	Ralf Bensmann <ralf@example.test>

Hallo Ralf, Montag passt.
"""

FORWARD_IN_A_QUOTE = """Danke!

Am 08.06.2018 um 09:00 schrieb Bob Meier <bob@example.test>:
> Siehe unten.
>
> ---------- Forwarded message ---------
> From: Anna Schmidt <anna@example.test>
> Date: Thu, Jun 7, 2018 at 10:00 AM
> Subject: Termin
> To: Bob Meier <bob@example.test>
>
> Hallo Bob, Montag passt.
"""

FIXTURES = (
    OUTLOOK_GERMAN,
    OUTLOOK_ENGLISH,
    GMX,
    THUNDERBIRD_BOTTOM,
    THUNDERBIRD_SENDER_FIRST,
    THUNDERBIRD_ENGLISH,
    GMAIL_ENGLISH,
    GMAIL_GERMAN,
    APPLE_ENGLISH,
    APPLE_GERMAN,
    INLINE,
    NESTED,
    GMAIL_FORWARD,
    APPLE_FORWARD,
    THUNDERBIRD_FORWARD,
    FORWARD_IN_A_QUOTE,
)


# --------------------------------------------------------------------------
# Own text
# --------------------------------------------------------------------------


def test_an_empty_body_has_no_spans():
    """id: ADR-0012"""
    assert mail_spans("", own_envelope(), zone=ZONE) == ()


def test_a_body_that_quotes_nothing_is_the_senders_own_text():
    """id: ADR-0012"""
    text = "Hallo Anna,\n\nbis Montag.\n\n-- \nRalf\n"
    spans = cut(text)

    assert kinds(spans) == [OWN]
    assert spans[0].envelope == own_envelope()
    assert (spans[0].start, spans[0].end, spans[0].plain, spans[0].depth) == (
        0,
        len(text),
        "",
        0,
    )
    assert spans[0].file == BODY_FILENAME


def test_the_file_and_a_zone_object_pass_through():
    """id: ADR-0012"""
    spans = mail_spans(
        GMAIL_GERMAN, own_envelope(), zone=ZoneInfo(ZONE), file="other.txt"
    )

    assert partition_problem(GMAIL_GERMAN, spans) == ""
    assert {span.file for span in spans} == {"other.txt"}


# --------------------------------------------------------------------------
# Header blocks (Outlook, GMX): unprefixed, to the end of the block
# --------------------------------------------------------------------------


def test_an_outlook_reply_in_german_quotes_its_history_older_and_deeper():
    """id: ADR-0012"""
    spans = cut(OUTLOOK_GERMAN)

    assert kinds(spans) == [OWN, QUOTED, QUOTED]
    own, newer, older = spans
    assert own.text == "Hallo Anna,\n\npasst, ich komme.\n\nGruß\nRalf\n\n"
    assert newer.start == OUTLOOK_GERMAN.index("-----Ursprüngliche Nachricht-----")
    assert who(newer) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert newer.envelope.authors[0].cue == "Von: Anna Schmidt <anna@example.test>"
    # "Meier, Bob" is quoted, so its comma is part of one name (review RC9).
    assert to_whom(newer) == [
        ("Ralf Bensmann", "ralf@example.test"),
        ("Meier, Bob", "bob@example.test"),
    ]
    assert newer.envelope.addressees[1].cue == 'Cc: "Meier, Bob" <bob@example.test>'
    assert newer.envelope.said_at == Moment(
        "2018-06-07T10:00", "minute", "quoted-header", "Donnerstag, 7. Juni 2018 10:00"
    )
    assert newer.envelope.passed_on_by is None
    assert (newer.depth, newer.plain) == (1, "")
    # The older message is the replier's own earlier mail, stated by its header.
    assert older.start == OUTLOOK_GERMAN.rindex("-----Ursprüngliche Nachricht-----")
    assert who(older) == [("Ralf Bensmann", "ralf@example.test", "quoted-header")]
    assert older.envelope.said_at.stamp == "2018-06-06T18:30"
    assert older.depth == 2
    assert older.text.endswith("Hallo Anna, wann passt es dir?\n")


def test_an_outlook_reply_in_english_with_a_rule_and_an_original_message():
    """id: ADR-0012"""
    spans = cut(OUTLOOK_ENGLISH)

    # "-----Original Message-----" heads a reply and a forward alike: quoted.
    assert kinds(spans) == [OWN, QUOTED, QUOTED]
    _, newer, older = spans
    assert newer.start == OUTLOOK_ENGLISH.index("________________________________")
    assert who(newer) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert newer.envelope.said_at.stamp == "2018-06-07T22:00"
    assert who(older) == [("Bob Meier", "bob@example.test", "quoted-header")]
    assert older.envelope.authors[0].cue == "From: Bob Meier [mailto:bob@example.test] "
    # Outlook separates with ";" and keeps the comma inside "Schmidt, Anna".
    assert to_whom(older) == [
        ("Ralf Bensmann", ""),
        ("Schmidt, Anna", ""),
        ("Meier, Bob", ""),
    ]
    assert older.envelope.said_at.stamp == "2018-06-06T09:15"


def test_a_gmx_header_block_states_the_date_before_the_sender():
    """id: ADR-0012"""
    spans = cut(GMX)

    assert kinds(spans) == [OWN, QUOTED]
    assert spans[1].start == GMX.index("Gesendet:")
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert to_whom(spans[1]) == [("", "ralf@example.test")]
    assert spans[1].envelope.said_at.stamp == "2018-06-07T10:00"


def test_a_rule_of_underscores_with_no_header_below_is_the_senders_own():
    """id: ADR-0012"""
    text = "Gruss\nRalf\n\n________________________________\nDiese Nachricht ist vertraulich.\n"

    assert kinds(cut(text)) == [OWN]


def test_a_header_inside_the_quote_below_a_separator_names_that_quote():
    """id: ADR-0012"""
    text = (
        "Danke.\n\n"
        "-------- Original-Nachricht --------\n"
        "> Datum: Thu, 07 Jun 2018 10:00:00 +0200\n"
        "> Von: Anna Schmidt <anna@example.test>\n"
        "> An: ralf@example.test\n"
        "> Betreff: Termin\n"
        ">\n"
        "> Montag geht.\n"
    )
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED]
    assert spans[1].start == text.index("--------")
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert spans[1].envelope.said_at.stamp == "2018-06-07T10:00:00+02:00"
    assert spans[1].depth == 1


# --------------------------------------------------------------------------
# Attribution lines and ">" quoting
# --------------------------------------------------------------------------


def test_a_thunderbird_reply_quotes_above_the_answer():
    """id: ADR-0012"""
    spans = cut(THUNDERBIRD_BOTTOM)

    assert kinds(spans) == [QUOTED, OWN]
    quoted, own = spans
    assert quoted.start == 0
    assert who(quoted) == [("Anna Schmidt", "", "quoted-header")]
    assert (
        quoted.envelope.authors[0].cue == "Am 07.06.2018 um 10:00 schrieb Anna Schmidt:"
    )
    # Nobody states to whom the quoted mail went (decision 4).
    assert quoted.envelope.addressees == ()
    assert quoted.envelope.said_at == Moment(
        "2018-06-07T10:00", "minute", "quoted-header", "07.06.2018 um 10:00"
    )
    assert quoted.depth == 1
    assert (
        quoted.plain
        == "Am 07.06.2018 um 10:00 schrieb Anna Schmidt:\nKannst du Montag?\n\nAnna\n"
    )
    # The signature separator is the sender's own text.
    assert own.text == "\nJa, Montag passt.\n\n-- \nRalf\n"
    assert own.envelope == own_envelope()


def test_thunderbird_can_name_the_sender_before_the_date():
    """id: ADR-0012"""
    spans = cut(THUNDERBIRD_SENDER_FIRST)

    assert kinds(spans) == [QUOTED, OWN]
    assert who(spans[0]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert spans[0].envelope.said_at.stamp == "2018-06-07T10:00"


def test_a_slash_date_is_read_by_the_mails_own_date():
    # 07/06 is 7 June or 6 July; the mail was sent on 8 June, so only 7 June can be meant.
    """id: ADR-0012"""
    spans = cut(THUNDERBIRD_ENGLISH)

    assert who(spans[0]) == [("Anna Schmidt", "", "quoted-header")]
    assert spans[0].envelope.said_at == Moment(
        "2018-06-07T10:00", "minute", "quoted-header", "07/06/2018 10:00"
    )


@pytest.mark.parametrize("text", [GMAIL_ENGLISH, GMAIL_GERMAN])
def test_a_gmail_reply_on_top_quotes_below_its_attribution(text):
    """id: ADR-0012"""
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED]
    attribution = text.splitlines()[2]
    assert spans[1].start == text.index(attribution)
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert spans[1].envelope.authors[0].cue == attribution
    assert spans[1].envelope.said_at.stamp == "2018-06-07T10:00"
    assert spans[1].depth == 1


@pytest.mark.parametrize("text", [APPLE_ENGLISH, APPLE_GERMAN])
def test_apple_mail_puts_the_attribution_inside_the_quote(text):
    """id: ADR-0012"""
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED]
    assert spans[1].start == text.index("> ")
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert spans[1].envelope.said_at.stamp == "2018-06-07T10:00"
    assert spans[1].depth == 1


def test_an_inline_reply_keeps_the_author_its_attribution_named():
    """id: ADR-0012"""
    spans = cut(INLINE)

    assert kinds(spans) == [OWN, QUOTED, OWN, QUOTED, OWN, QUOTED, OWN]
    first, second, third = spans[1], spans[3], spans[5]
    assert first.text.startswith("Am 07.06.2018 um 10:00 schrieb")
    assert second.text == "> Bringst du die Unterlagen mit?\n"
    assert second.envelope == first.envelope
    assert spans[2].text == "\nJa, Montag passt.\n\n"
    # Introduced by a line nothing here reads: not inherited, and not the replier's.
    assert third.text == "> Ich komme auch.\n"
    assert third.envelope.authors == ()
    assert spans[4].text == "\nMache ich.\n\nBob schrieb mir dazu noch:\n"


def test_an_attribution_inside_a_quote_introduces_the_deeper_quote():
    """id: ADR-0012"""
    spans = cut(NESTED)

    assert kinds(spans) == [OWN, QUOTED, QUOTED, QUOTED]
    anna, bob, anna_again = spans[1], spans[2], spans[3]
    assert (anna.depth, bob.depth, anna_again.depth) == (1, 2, 1)
    assert (
        who(anna)
        == who(anna_again)
        == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    )
    assert who(bob) == [("Bob Meier", "bob@example.test", "quoted-header")]
    assert bob.text.startswith("> Am 07.06.2018 um 18:30 schrieb Bob Meier")
    assert (
        bob.envelope.authors[0].cue
        == "Am 07.06.2018 um 18:30 schrieb Bob Meier <bob@example.test>:"
    )
    assert bob.envelope.said_at.stamp == "2018-06-07T18:30"
    assert bob.plain == (
        "Am 07.06.2018 um 18:30 schrieb Bob Meier <bob@example.test>:\nWie waere Montag?\n\nBob\n"
    )
    assert anna_again.text == ">\n> Anna\n"


@pytest.mark.parametrize(
    ("attribution", "name", "address"),
    [
        (
            "Am Do., 7. Juni 2018 um 10:00 Uhr schrieb Anna Schmidt <\nanna.schmidt@example.test>:",
            "Anna Schmidt",
            "anna.schmidt@example.test",
        ),
        (
            "On Thu, Jun 7, 2018 at 10:00 AM Anna Schmidt <anna.schmidt@example.test>\nwrote:",
            "Anna Schmidt",
            "anna.schmidt@example.test",
        ),
        (
            "Am Donnerstag, 7. Juni 2018 um 10:00 Uhr\nschrieb Anna Schmidt\n<anna.schmidt@example.test>:",
            "Anna Schmidt",
            "anna.schmidt@example.test",
        ),
    ],
)
def test_a_wrapped_attribution_is_one_cue(attribution, name, address):
    """id: ADR-0012"""
    text = f"Danke!\n\n{attribution}\n\n> Hallo Ralf,\n> passt Montag?\n"
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED]
    assert spans[0].text == "Danke!\n\n"
    party = spans[1].envelope.authors[0]
    assert (party.name, party.address) == (name, address)
    assert party.cue == attribution
    assert spans[1].envelope.said_at.stamp == "2018-06-07T10:00"


def test_quoted_lines_with_no_attribution_have_no_author():
    """id: ADR-0012"""
    text = "Ja, das stimmt.\n\n> Die Lieferung kam am Freitag.\n> Bitte bestaetigen.\n\nRalf\n"
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED, OWN]
    assert spans[1].envelope.authors == ()
    assert spans[1].envelope.said_at is None
    assert RALF not in spans[1].envelope.authors


def test_a_single_line_starting_with_a_marker_is_quoted_by_convention():
    """id: ADR-0012"""
    spans = cut("Siehe hier\n>From the start it was clear.\nRalf\n")

    assert kinds(spans) == [OWN, QUOTED, OWN]
    assert spans[1].text == ">From the start it was clear.\n"
    assert spans[1].envelope.authors == ()


def test_a_bare_attribution_names_only_a_quote_with_markers():
    """id: ADR-0012"""
    quoted = cut("Anna Schmidt schrieb:\n> Montag passt.\n\nGut.\n")
    prose = cut("Anna Schmidt schrieb:\nMontag passt.\n")

    assert kinds(quoted) == [QUOTED, OWN]
    assert who(quoted[0]) == [("Anna Schmidt", "", "quoted-header")]
    assert quoted[0].envelope.said_at is None
    # Without markers a bare "X schrieb:" is too weak to quote the rest of the mail.
    assert kinds(prose) == [OWN]


ANNA_WITH_ADDRESS = ("Anna Schmidt", "anna@example.test")
ANNA_BY_NAME = ("Anna Schmidt", "")


@pytest.mark.parametrize(
    ("attribution", "author", "stamp"),
    [
        # Thunderbird, Apple Mail and Gmail in German, Thunderbird naming the sender first, GMX.
        (
            "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:",
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00",
        ),
        (
            "Am Mo., 7. Juni 2018 um 10:00 Uhr schrieb Anna Schmidt <anna@example.test>:",
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00",
        ),
        (
            "Am 07.06.18 um 10:00 schrieb Anna Schmidt:",
            ANNA_BY_NAME,
            "2018-06-07T10:00",
        ),
        (
            'Am 07.06.18, 10:00 schrieb "Anna Schmidt" <anna@example.test>:',
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00",
        ),
        (
            "Anna Schmidt <anna@example.test> schrieb am 07.06.2018 um 10:00:",
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00",
        ),
        (
            "Anna Schmidt <anna@example.test> hat am 07.06.2018 10:00 geschrieben:",
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00",
        ),
        ("Anna Schmidt schrieb:", ANNA_BY_NAME, None),
        ("Zitat von Anna Schmidt <anna@example.test>:", ANNA_WITH_ADDRESS, None),
        # Gmail, Thunderbird, Apple Mail, Outlook for Mac, Yahoo and Evolution in English.
        (
            "On Mon, Jun 7, 2018 at 10:00 AM Anna Schmidt <anna@example.test> wrote:",
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00",
        ),
        ("On 07/06/2018 10:00, Anna Schmidt wrote:", ANNA_BY_NAME, "2018-06-07T10:00"),
        (
            "On 7 Jun 2018, at 10:00, Anna Schmidt <anna@example.test> wrote:",
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00",
        ),
        (
            'On 6/7/18, 10:00 AM, "Anna Schmidt" <anna@example.test> wrote:',
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00",
        ),
        (
            "On Thursday, June 7, 2018, 10:00:00 AM GMT+2, Anna Schmidt <anna@example.test> wrote:",
            ANNA_WITH_ADDRESS,
            "2018-06-07T10:00:00+02:00",
        ),
        (
            "On Thu, 2018-06-07 at 10:00 +0200, Anna Schmidt wrote:",
            ANNA_BY_NAME,
            "2018-06-07T10:00+02:00",
        ),
        (
            "On Thursday, June 7, 2018, Anna Schmidt <anna@example.test> wrote:",
            ANNA_WITH_ADDRESS,
            "2018-06-07",
        ),
        ("Anna Schmidt <anna@example.test> wrote:", ANNA_WITH_ADDRESS, None),
        ("Anna Schmidt wrote:", ANNA_BY_NAME, None),
        (
            "Schmidt, Anna <anna@example.test> writes:",
            ("Schmidt, Anna", "anna@example.test"),
            None,
        ),
    ],
)
def test_an_attribution_names_its_author_and_time(attribution, author, stamp):
    """id: ADR-0012"""
    text = f"Ok.\n\n{attribution}\n> Montag passt.\n\nRalf\n"
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED, OWN]
    assert spans[1].text == f"{attribution}\n> Montag passt.\n"
    party = spans[1].envelope.authors[0]
    assert (party.name, party.address) == author
    assert (party.evidence, party.cue) == ("quoted-header", attribution)
    said_at = spans[1].envelope.said_at
    assert (said_at.stamp if said_at else None) == stamp


@pytest.mark.parametrize(
    "introduction",
    [
        "Wie ich Ihnen am 12.03.2018 schrieb:",
        "Am 12.03.2018 schrieb ich Ihnen:",
        "As I wrote:",
    ],
)
def test_prose_that_introduces_a_quote_names_nobody(introduction):
    """id: ADR-0012"""
    spans = cut(
        f"Sehr geehrte Frau Schmidt,\n\n{introduction}\n> Die Frist endet am 30.04.2018.\n"
    )

    assert kinds(spans) == [OWN, QUOTED]
    assert spans[1].text == "> Die Frist endet am 30.04.2018.\n"
    assert spans[1].envelope.authors == ()


# --------------------------------------------------------------------------
# HTML-only mail (decision 6): no markers survive the conversion
# --------------------------------------------------------------------------

GMAIL_HTML = (
    '<div dir="ltr">Danke, Montag passt.</div><br><div class="gmail_quote">'
    '<div dir="ltr" class="gmail_attr">Am Do., 7. Juni 2018 um 10:00 Uhr schrieb Anna Schmidt '
    '&lt;<a href="mailto:anna@example.test">anna@example.test</a>&gt;:<br></div>'
    '<blockquote class="gmail_quote"><div dir="ltr">Hallo Ralf,<div>geht Montag?</div>'
    "<div>Anna</div></div></blockquote></div>"
)
OUTLOOK_HTML = (
    '<div><p>Thanks, will do.</p></div><hr><div id="divRplyFwdMsg"><b>From:</b> Anna Schmidt '
    "&lt;anna@example.test&gt;<br><b>Sent:</b> Thursday, June 7, 2018 10:00 AM<br><b>To:</b> "
    "Ralf Bensmann &lt;ralf@example.test&gt;<br><b>Subject:</b> Meeting</div>"
    "<div><p>Hi Ralf, Monday works.</p></div>"
)


def test_an_html_only_reply_is_quoted_from_its_attribution_to_the_end():
    """id: ADR-0012"""
    text = html_to_text(GMAIL_HTML)
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED]
    assert spans[0].text == "Danke, Montag passt.\n\n"
    assert spans[1].text.endswith("Anna")
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert (spans[1].depth, spans[1].plain) == (1, "")


def test_an_html_only_reply_is_quoted_from_its_header_block_to_the_end():
    """id: ADR-0012"""
    text = html_to_text(OUTLOOK_HTML)
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED]
    assert spans[1].text.startswith("From: Anna Schmidt <anna@example.test>")
    assert spans[1].envelope.said_at.stamp == "2018-06-07T10:00"


def test_an_html_only_inline_reply_is_read_as_quoted_to_the_end():
    # The gap decision 6 measures first: the answer below the quote is read as quoted too.
    """id: ADR-0012"""
    text = (
        "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n\n"
        "Kannst du Montag?\n\nJa, Montag passt.\n"
    )
    spans = cut(text)

    assert kinds(spans) == [QUOTED]
    assert who(spans[0]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]


# --------------------------------------------------------------------------
# Forwards
# --------------------------------------------------------------------------


def exported_body(folder: Path, raw: bytes) -> str:
    """``message_body.txt`` as the exporter writes it and the pipeline reads it."""
    folder.mkdir(parents=True, exist_ok=True)
    extract_body_and_attachments(
        BytesParser(policy=MESSAGE_POLICY).parsebytes(raw), folder
    )
    return (folder / BODY_FILENAME).read_text(encoding="utf-8", errors="ignore")


def test_the_exporters_forward_is_the_forwarded_authors_and_passed_on_by_the_sender(
    tmp_path,
):
    """id: ADR-0012"""
    invoice = build_eml(
        subject="Rechnung 4711",
        sender="Buchhaltung <buchhaltung@example.test>",
        to='"Keller, Jonas" <keller@example.test>',
        message_id="<invoice@fixtures.email-to-disk.test>",
        date=datetime(2024, 2, 12, 8, 0, tzinfo=CET),
        body_text="Die Rechnung 4711 ueber 1.840,00 EUR ist faellig.",
    )
    reply = build_eml(
        subject="AW: Ortstermin",
        sender='"Keller, Jonas" <keller@example.test>',
        to="Sabine Vogt <sabine@example.test>",
        message_id="<reply@fixtures.email-to-disk.test>",
        date=datetime(2024, 2, 19, 7, 45, tzinfo=CET),
        body_text=(
            "Sehr geehrte Frau Vogt,\n\nder Termin bleibt am 11.03.2024.\n\n"
            "Am 18.02.2024 um 16:20 schrieb Sabine Vogt <sabine@example.test>:\n"
            "> Bleibt es beim 11.03.?\n> Gruesse, Sabine\n\n"
            "Mit freundlichen Gruessen\nJonas Keller"
        ),
        forwarded=invoice,
    )
    outer = build_eml(
        subject="Fwd: AW: Ortstermin",
        sender="Sabine Vogt <sabine@example.test>",
        to="Ralf Bensmann <ralf@example.test>",
        message_id="<outer@fixtures.email-to-disk.test>",
        date=datetime(2024, 2, 19, 9, 0, tzinfo=CET),
        body_text="Hallo Ralf,\n\nzur Kenntnis.\n\nSabine",
        forwarded=reply,
    )
    text = exported_body(tmp_path / "unit", outer)
    sabine = Party(
        "Sabine Vogt",
        "sabine@example.test",
        "headers",
        "From: Sabine Vogt <sabine@example.test>",
    )
    own = own_envelope("2024-02-19T09:00:00+01:00", author=sabine)
    spans = cut(text, own)

    assert kinds(spans) == [OWN, FORWARDED, QUOTED, FORWARDED, FORWARDED, FORWARDED]
    head, history, tail, nested, closing = spans[1:]
    assert spans[0].text == "Hallo Ralf,\n\nzur Kenntnis.\n\nSabine\n\n"
    assert head.start == text.index(FORWARDED_OPENING)
    assert closing.text == FORWARDED_CLOSING and closing.end == len(text)
    keller = head.envelope
    assert tail.envelope == closing.envelope == keller
    assert who(head) == [("Keller, Jonas", "keller@example.test", "forwarded")]
    assert keller.authors[0].cue == 'From: "Keller, Jonas" <keller@example.test>'
    assert to_whom(head) == [("Sabine Vogt", "sabine@example.test")]
    assert keller.said_at == Moment(
        "2024-02-19T07:45:00+01:00",
        "second",
        "forwarded",
        "Mon, 19 Feb 2024 07:45:00 +0100",
    )
    assert (keller.passed_on_by, keller.passed_on_at) == (sabine, own.said_at)
    assert head.depth == 0
    # The forwarded mail's own quoted history: its author, passed on by the forwarder.
    assert history.text.startswith("Am 18.02.2024 um 16:20 schrieb Sabine Vogt")
    assert who(history) == [("Sabine Vogt", "sabine@example.test", "quoted-header")]
    assert history.envelope.said_at.stamp == "2024-02-18T16:20"
    assert (history.envelope.passed_on_by, history.envelope.passed_on_at) == (
        sabine,
        own.said_at,
    )
    assert history.depth == 1
    # A forward inside the forward was passed on by the author of the one around it.
    assert who(nested) == [("Buchhaltung", "buchhaltung@example.test", "forwarded")]
    assert to_whom(nested) == [("Keller, Jonas", "keller@example.test")]
    assert nested.envelope.said_at.stamp == "2024-02-12T08:00:00+01:00"
    assert (nested.envelope.passed_on_by, nested.envelope.passed_on_at) == (
        keller.authors[0],
        keller.said_at,
    )
    assert nested.text.endswith(FORWARDED_CLOSING + "\n")


def test_an_exported_date_with_no_zone_stays_a_wall_time(tmp_path):
    """id: ADR-0012"""
    inner = build_eml(
        subject="Termin",
        sender="Anna Schmidt <anna@example.test>",
        to="Ralf Bensmann <ralf@example.test>",
        message_id="<no-zone@fixtures.email-to-disk.test>",
        date=None,
        date_header="Thu, 7 Jun 2018 10:00:00",
        body_text="Montag passt.",
    )
    outer = build_eml(
        message_id="<no-zone-outer@fixtures.email-to-disk.test>",
        body_text="Siehe unten.",
        forwarded=inner,
    )
    text = exported_body(tmp_path / "unit", outer)
    spans = cut(text)

    # The exporter re-renders a zone-less Date as -0000; it is read as no zone, not as UTC.
    assert "-0000" in text
    assert spans[1].envelope.said_at.stamp == "2018-06-07T10:00:00"


def test_an_exporter_forward_that_lost_its_closing_line_runs_to_the_end():
    """id: ADR-0012"""
    text = f"Siehe unten.\n\n{FORWARDED_OPENING}\nFrom: Anna Schmidt <anna@example.test>\n\nMontag passt.\n"
    spans = cut(text)

    assert kinds(spans) == [OWN, FORWARDED]
    assert spans[1].end == len(text)
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "forwarded")]


def test_a_gmail_forward_was_passed_on_by_the_sender():
    """id: ADR-0012"""
    spans = cut(GMAIL_FORWARD)

    assert kinds(spans) == [OWN, FORWARDED]
    forward = spans[1].envelope
    assert spans[1].start == GMAIL_FORWARD.index("----------")
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert to_whom(spans[1]) == [
        ("Ralf Bensmann", "ralf@example.test"),
        ("Meier, Bob", "bob@example.test"),
    ]
    assert forward.said_at.stamp == "2018-06-07T10:00"
    assert (forward.passed_on_by, forward.passed_on_at) == (
        RALF,
        own_envelope().said_at,
    )
    assert spans[1].depth == 0


def test_an_apple_mail_forward_keeps_its_stated_zone():
    """id: ADR-0012"""
    spans = cut(APPLE_FORWARD)

    assert kinds(spans) == [OWN, FORWARDED]
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert spans[1].envelope.said_at == Moment(
        "2018-06-07T10:00:00+02:00",
        "second",
        "quoted-header",
        "7 June 2018 at 10:00:00 CEST",
    )


def test_a_thunderbird_forward_states_its_subject_first():
    """id: ADR-0012"""
    spans = cut(THUNDERBIRD_FORWARD)

    assert kinds(spans) == [OWN, FORWARDED]
    assert who(spans[1]) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert to_whom(spans[1]) == [("Ralf Bensmann", "ralf@example.test")]
    assert spans[1].envelope.said_at.stamp == "2018-06-07T10:00:00+02:00"


def test_a_forward_inside_quoted_history_was_passed_on_by_the_quoted_author():
    """id: ADR-0012"""
    spans = cut(FORWARD_IN_A_QUOTE)

    assert kinds(spans) == [OWN, QUOTED, FORWARDED]
    bob = spans[1].envelope.authors[0]
    assert (bob.name, bob.address) == ("Bob Meier", "bob@example.test")
    forward = spans[2]
    assert forward.text.startswith("> ---------- Forwarded message ---------")
    assert who(forward) == [("Anna Schmidt", "anna@example.test", "quoted-header")]
    assert (forward.envelope.passed_on_by, forward.envelope.passed_on_at) == (
        bob,
        spans[1].envelope.said_at,
    )
    assert forward.depth == 1
    assert forward.plain.startswith(
        "---------- Forwarded message ---------\nFrom: Anna Schmidt"
    )


# --------------------------------------------------------------------------
# Dates (decision 7)
# --------------------------------------------------------------------------


def said_at_of(
    written: str, own: Envelope | None = None, zone: object = ZONE
) -> Moment | None:
    """The time a quoted header block states, read through the whole cut."""
    text = (
        "Siehe unten.\n\n"
        "-----Ursprüngliche Nachricht-----\n"
        "Von: Anna Schmidt <anna@example.test>\n"
        f"Gesendet: {written}\n"
        "An: Ralf Bensmann <ralf@example.test>\n"
        "Betreff: Termin\n\n"
        "Hallo Ralf.\n"
    )
    spans = cut(text, own, zone)
    assert kinds(spans) == [OWN, QUOTED]
    return spans[1].envelope.said_at


@pytest.mark.parametrize(
    ("written", "stamp", "precision"),
    [
        ("07.06.2018 10:00", "2018-06-07T10:00", "minute"),
        ("7.6.2018 um 10:00", "2018-06-07T10:00", "minute"),
        ("07.06.18 um 10:00", "2018-06-07T10:00", "minute"),
        ("Donnerstag, 7. Juni 2018 10:00", "2018-06-07T10:00", "minute"),
        ("Do., 7. Juni 2018 um 10:00 Uhr", "2018-06-07T10:00", "minute"),
        ("Mittwoch, 7. März 2018 10:00", "2018-03-07T10:00", "minute"),
        ("7. Maerz 2018", "2018-03-07", "day"),
        ("um 10 Uhr am 7.6.2018", "2018-06-07T10:00", "minute"),
        ("10:00 am 7. Juni 2018", "2018-06-07T10:00", "minute"),
        ("Donnerstag, 7. Juni 2018 10.30 Uhr", "2018-06-07T10:30", "minute"),
        ("Thu, Jun 7, 2018 at 10:00 AM", "2018-06-07T10:00", "minute"),
        ("Thursday, June 7, 2018 10:00 PM", "2018-06-07T22:00", "minute"),
        ("7 Jun 2018, at 10:00", "2018-06-07T10:00", "minute"),
        ("Jun 7, 2018, at 12:15 AM", "2018-06-07T00:15", "minute"),
        ("Jun 7, 2018, at 12:15 PM", "2018-06-07T12:15", "minute"),
        ("7 Jun 18 10:00", "2018-06-07T10:00", "minute"),
        ("2018-06-07 10:00", "2018-06-07T10:00", "minute"),
        ("2018-06-07 10:00:30", "2018-06-07T10:00:30", "second"),
        ("7.6.2018", "2018-06-07", "day"),
        ("Thu, 7 Jun 2018 10:00:00 +0200", "2018-06-07T10:00:00+02:00", "second"),
        ("7. Juni 2018 um 10:00:00 MESZ", "2018-06-07T10:00:00+02:00", "second"),
        (
            "Thursday, June 7, 2018 10:00:00 AM GMT+2",
            "2018-06-07T10:00:00+02:00",
            "second",
        ),
        ("2018-06-07T10:00:00Z", "2018-06-07T10:00:00+00:00", "second"),
        # JavaScript's toISOString(), common in a web page's JSON-LD: the zone
        # after the fraction is still the zone.
        ("2018-06-07T10:00:00.000Z", "2018-06-07T10:00:00+00:00", "second"),
        ("2018-06-07T10:00:00.123+02:00", "2018-06-07T10:00:00+02:00", "second"),
    ],
)
def test_a_stated_time_is_read_as_written(written, stamp, precision):
    """id: ADR-0012"""
    assert said_at_of(written) == Moment(stamp, precision, "quoted-header", written)


@pytest.mark.parametrize(
    ("written", "own_stamp", "stamp"),
    [
        (
            "07/06/2018 10:00",
            "2018-06-08T09:00:00+02:00",
            "2018-06-07T10:00",
        ),  # 6 July is after
        (
            "06/07/2018",
            "2018-06-08T09:00:00+02:00",
            "2018-06-07",
        ),  # month first this time
        ("6/7/18, 10:00 AM", "2018-06-08T09:00:00+02:00", "2018-06-07T10:00"),
        (
            "13/06/2018",
            "2018-06-08T09:00:00+02:00",
            "2018-06-13",
        ),  # only one reading exists
        ("07/06/2018 10:00", "2018-07-08T09:00:00+02:00", ""),  # both before: unknown
        ("07/06/2018 10:00", None, ""),  # no own date to decide by: unknown
    ],
)
def test_a_slash_date_takes_the_one_reading_not_after_the_mail(
    written, own_stamp, stamp
):
    """id: ADR-0012"""
    assert said_at_of(written, own_envelope(own_stamp)).stamp == stamp


def test_the_mails_own_day_is_taken_in_the_declared_zone():
    # Sent 23:30 UTC on 7 June: 8 June in Berlin, so 08/06 (not 6 August) fits there only.
    """id: ADR-0012"""
    own = own_envelope("2018-06-07T23:30:00+00:00")

    assert said_at_of("08/06/2018", own, "Europe/Berlin").stamp == "2018-06-08"
    assert said_at_of("08/06/2018", own, "UTC").stamp == ""


def test_an_unknown_zone_name_never_stops_the_cut():
    """id: ADR-0012"""
    assert said_at_of("07/06/2018", zone="Not/A_Zone").stamp == ""


@pytest.mark.parametrize(
    "written",
    ["gestern Nachmittag", "31.02.2018", "25:00 7.6.2018", "7. Juni um 10:00"],
)
def test_a_date_that_does_not_parse_keeps_its_text(written):
    """id: ADR-0012"""
    assert said_at_of(written) == Moment("", "", "quoted-header", written)


def test_a_block_that_states_no_date_has_no_time():
    """id: ADR-0012"""
    text = "Ok.\n\nVon: Anna Schmidt <anna@example.test>\nAn: Ralf <ralf@example.test>\nBetreff: Termin\n\nMontag.\n"
    spans = cut(text)

    assert kinds(spans) == [OWN, QUOTED]
    assert spans[1].envelope.said_at is None


# --------------------------------------------------------------------------
# Names, addresses and the plain text
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "parties"),
    [
        (
            '"Schmidt, Anna" <anna@example.test>',
            [("Schmidt, Anna", "anna@example.test")],
        ),
        ("Schmidt, Anna <anna@example.test>", [("Schmidt, Anna", "anna@example.test")]),
        (
            "Anna Schmidt [mailto:anna@example.test]",
            [("Anna Schmidt", "anna@example.test")],
        ),
        (
            "Anna Schmidt <mailto:anna@example.test>",
            [("Anna Schmidt", "anna@example.test")],
        ),
        (
            "Anna Schmidt <anna@example.test <mailto:anna@example.test>>",
            [("Anna Schmidt", "anna@example.test")],
        ),
        ("'Anna Schmidt' <anna@example.test>", [("Anna Schmidt", "anna@example.test")]),
        ('"anna@example.test" <anna@example.test>', [("", "anna@example.test")]),
        ("anna@example.test", [("", "anna@example.test")]),
        ("Anna Schmidt", [("Anna Schmidt", "")]),
        ("Schmidt, Anna", [("Schmidt, Anna", "")]),
        ("Schmidt, Anna; Meier, Bob", [("Schmidt, Anna", ""), ("Meier, Bob", "")]),
        ("Anna Schmidt, Bob Meier", [("Anna Schmidt", ""), ("Bob Meier", "")]),
        (
            "Ralf <ralf@example.test>, Schmidt, Anna <anna@example.test>",
            [("Ralf", "ralf@example.test"), ("Schmidt, Anna", "anna@example.test")],
        ),
        ("undisclosed-recipients:;", []),
        ("", []),
    ],
)
def test_names_and_addresses_split_as_stated(value, parties):
    """id: ADR-0012"""
    found = parties_of(value, "quoted-header", cue=f"An: {value}")

    assert [(party.name, party.address) for party in found] == parties
    assert all(
        party.cue == f"An: {value}" and party.evidence == "quoted-header"
        for party in found
    )


def test_plain_finds_a_quote_that_runs_across_two_quoted_lines():
    """id: ADR-0012"""
    text = (
        "Ok.\n\nAm 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
        "> Die Rechnung ueber 450 Euro\n> zahle ich bis Freitag.\n"
    )
    quoted = cut(text)[1]
    quote = normalise_for_matching("Die Rechnung ueber 450 Euro zahle ich bis Freitag.")

    assert quote not in normalise_for_matching(quoted.text)
    assert quote in normalise_for_matching(quoted.plain)
    assert quoted.searchable() == (quoted.text, quoted.plain)


# --------------------------------------------------------------------------
# Damage: never raise, always partition
# --------------------------------------------------------------------------

SHARDS = (
    FORWARDED_OPENING,
    FORWARDED_CLOSING,
    "-----Original Message-----",
    "-----Ursprüngliche Nachricht-----",
    "________________________________",
    "---------- Forwarded message ---------",
    "Begin forwarded message:",
    "Von: Anna\nGesendet: 7.6.2018 10:00\nAn: Ralf\nBetreff: x",
    "Gesendet: 99/99/9999 99:99\nVon: <>",
    "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <",
    "anna@example.test>:",
    "On Mon, Jun 7, 2018 at 10:00 AM Anna wrote:",
    "Anna schrieb:",
    "> > > > > > > > > > > > > > > > > > > > > > > > > > > > > > > > > > > tief",
    ">" * 300,
    'From: \nTo: ,,,;;;\nCc: "unclosed <a@\nDate: 32/13/2018 24:61:61 +9999',
    ":" * 50,
    "x" * 3000,
    "\r\n\r\n",
    " \x00﻿�",
)
ODD_CHARACTERS = (
    "\r",
    "\x00",
    " ",
    "﻿",
    "�",
    ">",
    ":",
    "<",
    '"',
    "\t",
    "ß",
    "\U0001f600",
    "\\",
)


def _mutated(random: Random, body: str) -> str:
    position = random.randint(0, len(body))
    operation = random.randrange(6)
    if operation == 0:  # a stretch cut out
        return body[:position] + body[position + random.randint(1, 200) :]
    if operation == 1:  # a stretch repeated
        end = min(len(body), position + random.randint(1, 300))
        return body[:end] + body[position:end] + body[end:]
    if operation == 2:  # another piece spliced in
        return body[:position] + random.choice(FIXTURES + SHARDS) + body[position:]
    if operation == 3:  # everything from here quoted one level deeper
        return body[:position] + "\n".join(
            ">" + line for line in body[position:].split("\n")
        )
    if operation == 4:  # a stray character
        return body[:position] + random.choice(ODD_CHARACTERS) + body[position:]
    return body[:position] + "\n" + body[position:]


@lru_cache(maxsize=1)
def damaged_bodies() -> tuple[str, ...]:
    """Four hundred bodies from the fixtures, spliced and mutated; built once, seeded."""
    random = Random(40)
    bodies = []
    for _ in range(400):
        body = "\n".join(
            random.choice(FIXTURES + SHARDS) for _ in range(random.randint(1, 6))
        )
        for _ in range(random.randint(0, 6)):
            body = _mutated(random, body)
        bodies.append(body)
    return tuple(bodies)


def test_damaged_bodies_never_raise_and_always_partition():
    """id: ADR-0012"""
    own = own_envelope()
    for body in damaged_bodies():
        spans = _Cutter(body, own, ZONE, BODY_FILENAME).spans()
        assert partition_problem(body, spans) == "", body
        assert mail_spans(body, own, zone=ZONE) == spans
        # The sender's own text is only ever the top level, under the mail's own envelope.
        assert all(
            span.envelope == own and span.depth == 0
            for span in spans
            if span.kind == OWN
        )


@pytest.mark.parametrize(
    "body",
    [
        "x" * 200_000,
        ">" * 200_000,
        "> " * 60_000 + "Am 07.06.2018 um 10:00 schrieb Anna:",
        "\n".join(
            "> " * depth + "Am 07.06.2018 um 10:00 schrieb Anna <a@example.test>:"
            for depth in range(300)
        ),
        "Von: Anna\nGesendet: 7.6.2018 10:00\nAn: Ralf\nBetreff: x\n\n" * 3_000,
        "\n".join([FORWARDED_OPENING] * 500 + ["Mitte"] + [FORWARDED_CLOSING] * 500),
        "schrieb:\n" * 4_000,
        ":\n" * 10_000,
        "Am 1.1.2018 um 1:00 schrieb " + "a " * 100_000 + ":",
        "\n".join(FIXTURES) * 40,
    ],
    ids=[
        "one-long-line",
        "only-markers",
        "deep-markers-on-one-line",
        "300-levels",
        "3000-header-blocks",
        "500-nested-forwards",
        "bare-attributions",
        "colons",
        "endless-attribution",
        "fixtures-repeated",
    ],
)
def test_a_hostile_body_is_still_cut(body):
    """id: ADR-0012"""
    spans = cut(body)

    assert spans[0].start == 0 and spans[-1].end == len(body)


def test_a_body_the_cutter_cannot_read_is_nobodys(monkeypatch):
    """The fallback must not hand quoted history to the replier.

    id: ADR-0012
    """

    def broken(self):
        raise RuntimeError("a cutter bug")

    monkeypatch.setattr(_Cutter, "spans", broken)
    body = "Ok.\n\nAm 07.06.2018 um 10:00 schrieb Anna Schmidt:\n> Ich habe gezahlt.\n"

    [span] = mail_spans(body, own_envelope(), zone=ZONE)

    assert (span.kind, span.start, span.end) == ("other", 0, len(body))
    assert span.envelope.authors == ()
