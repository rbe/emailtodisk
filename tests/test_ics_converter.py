"""iCalendar extraction, with the stdlib only.

A `text/calendar` invite the exporter keeps as `invite.ics` or `attachment_1.ics`
was counted under "No Extractor For Format" and never read. These tests pin the
shapes real producers write - Outlook's Windows zone names and CRLF folds,
Google's IANA zones, a fold through the middle of a character - and the files
this must refuse rather than appear to succeed on.
"""

from __future__ import annotations

import random
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from email_to_disk.convert.base import STATUS_EXTRACTED, STATUS_FAILED
from email_to_disk.convert.ics import CalendarConverter
from email_to_disk.settings import PipelineSettings

OUTLOOK = r"""
BEGIN:VCALENDAR
METHOD:REQUEST
PRODID:Microsoft Exchange Server 2010
VERSION:2.0
BEGIN:VTIMEZONE
TZID:W. Europe Standard Time
BEGIN:STANDARD
DTSTART:16010101T030000
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=10
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE
BEGIN:VEVENT
ORGANIZER;CN=Max Müller:mailto:max.mueller@example.org
ATTENDEE;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE;CN="Schmidt,
  Anna":mailto:anna.schmidt@example.org
ATTENDEE;ROLE=OPT-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE;CN=Bob Weber:
 MAILTO:bob.weber@example.org
DESCRIPTION;LANGUAGE=de-DE:Bitte um Prüfung der Unterlagen bis Freitag.\n\nV
 iele Grüße\nMax\n
UID:040000008200E00074C5B7101A82E00800000000A0B1C2D3E4F5A6B7C8D9E0F1A2B3C4D5
SUMMARY;LANGUAGE=de-DE:Projektbesprechung Übergabe
DTSTART;TZID=W. Europe Standard Time:20180607T100000
DTEND;TZID=W. Europe Standard Time:20180607T113000
CLASS:PUBLIC
PRIORITY:5
DTSTAMP:20180601T120000Z
TRANSP:OPAQUE
STATUS:CONFIRMED
SEQUENCE:0
LOCATION;LANGUAGE=de-DE:Raum 4.12\, Hauptstraße 5
X-MICROSOFT-CDO-APPT-SEQUENCE:0
X-MICROSOFT-CDO-BUSYSTATUS:TENTATIVE
X-MICROSOFT-CDO-INTENDEDSTATUS:BUSY
X-MICROSOFT-CDO-ALLDAYEVENT:FALSE
X-MICROSOFT-DISALLOW-COUNTER:FALSE
X-ALT-DESC;FMTTYPE=text/html:<html><body><p>Bitte um Prüfung</p></body></html>
BEGIN:VALARM
DESCRIPTION:REMINDER
TRIGGER;RELATED=START:-PT15M
ACTION:DISPLAY
END:VALARM
END:VEVENT
END:VCALENDAR
"""

GOOGLE = r"""
BEGIN:VCALENDAR
PRODID:-//Google Inc//Google Calendar 70.9054//EN
VERSION:2.0
CALSCALE:GREGORIAN
METHOD:REQUEST
BEGIN:VTIMEZONE
TZID:Europe/Berlin
X-LIC-LOCATION:Europe/Berlin
BEGIN:DAYLIGHT
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
TZNAME:CEST
DTSTART:19700329T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
TZNAME:CET
DTSTART:19701025T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
DTSTART;TZID=Europe/Berlin:20180607T100000
DTEND;TZID=Europe/Berlin:20180607T110000
DTSTAMP:20180601T093000Z
ORGANIZER;CN=max@example.org:mailto:max@example.org
UID:7kukuqrfedlm2f9t0vr42q2g1n@google.com
ATTENDEE;CUTYPE=INDIVIDUAL;ROLE=REQ-PARTICIPANT;PARTSTAT=ACCEPTED;RSVP=TRUE
 ;CN=max@example.org;X-NUM-GUESTS=0:mailto:max@example.org
ATTENDEE;CUTYPE=INDIVIDUAL;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=
 TRUE;CN=Anna Schmidt;X-NUM-GUESTS=0:mailto:anna@example.org
CREATED:20180601T093000Z
DESCRIPTION:Agenda folgt.\n\nBitte diese Einladung nicht weiterleiten\, Dan
 ke.
LAST-MODIFIED:20180601T093000Z
LOCATION:
SEQUENCE:0
STATUS:CONFIRMED
SUMMARY:Abstimmung Angebot
TRANSP:OPAQUE
END:VEVENT
END:VCALENDAR
"""

SERIES = r"""
BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Example//Calendar//EN
METHOD:REQUEST
BEGIN:VEVENT
UID:jour-fixe@example.org
SUMMARY:Jour fixe
DTSTART;TZID=Europe/Berlin:20180607T100000
DTEND;TZID=Europe/Berlin:20180607T103000
RRULE:FREQ=WEEKLY;BYDAY=TH;COUNT=10
URL:https://example.org/termine/jour-fixe
END:VEVENT
BEGIN:VEVENT
UID:jour-fixe@example.org
RECURRENCE-ID;TZID=Europe/Berlin:20180614T100000
SUMMARY:Jour fixe (verschoben)
DTSTART;TZID=Europe/Berlin:20180614T140000
DTEND;TZID=Europe/Berlin:20180614T143000
END:VEVENT
END:VCALENDAR
"""


def wrap(*lines: str, method: str = "") -> str:
    """A calendar holding ``lines``."""
    head = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Example//Calendar//EN"]
    if method:
        head.append(f"METHOD:{method}")
    return "\n".join([*head, *lines, "END:VCALENDAR"])


def event(*lines: str, kind: str = "VEVENT", method: str = "") -> str:
    """A calendar holding one component made of ``lines``."""
    return wrap(f"BEGIN:{kind}", *lines, f"END:{kind}", method=method)


def write(
    tmp_path: Path,
    text: str,
    *,
    name: str = "invite.ics",
    newline: str = "\r\n",
    encoding: str = "utf-8",
) -> Path:
    path = tmp_path / name
    lines = textwrap.dedent(text).strip("\n").split("\n")
    path.write_bytes((newline.join(lines) + newline).encode(encoding))
    return path


def fold_inside(path: Path, word: str, after: int, fold: bytes = b"\r\n ") -> Path:
    """Fold ``word`` ``after`` bytes into its UTF-8 form, as a 75-octet folder does."""
    data, encoded = path.read_bytes(), word.encode("utf-8")
    assert encoded in data
    path.write_bytes(data.replace(encoded, encoded[:after] + fold + encoded[after:], 1))
    return path


def convert(path: Path, settings=None):
    return CalendarConverter().to_markdown(path, settings)


def text_of(result) -> str:
    assert result.status == STATUS_EXTRACTED, result.error_message
    assert result.extractor == "calendar"
    return result.text


def rendered(tmp_path: Path, text: str, settings=None) -> list[str]:
    return text_of(convert(write(tmp_path, text), settings)).split("\n")


def new_york(tmp_path: Path) -> PipelineSettings:
    return PipelineSettings.resolve(
        config_file=None,
        env={},
        overrides={"output_dir": tmp_path, "time_zone": "America/New_York"},
    )


# ---------------------------------------------------------------------------
# What producers send
# ---------------------------------------------------------------------------


def test_outlook_invite_keeps_a_windows_zone_as_written(tmp_path):
    # The description is folded between the two bytes of "ü", as a 75-octet
    # folder does; decoding before unfolding would garble it.
    """id: ADR-0006"""
    path = fold_inside(write(tmp_path, OUTLOOK), "Prüfung der", after=3)

    text = text_of(convert(path))

    assert text == "\n".join(
        [
            "# Invitation",
            "",
            "Times are in Europe/Berlin unless marked otherwise.",
            "",
            "## Projektbesprechung Übergabe",
            "",
            "- When: 2018-06-07 10:00 – 11:30 (W. Europe Standard Time)",
            "- Where: Raum 4.12, Hauptstraße 5",
            "- Organizer: Max Müller <max.mueller@example.org>",
            "- Attendees: Schmidt, Anna <anna.schmidt@example.org> (no reply yet); "
            "Bob Weber <bob.weber@example.org> (no reply yet, optional)",
            "- Status: confirmed",
            "",
            "Bitte um Prüfung der Unterlagen bis Freitag.",
            "",
            "Viele Grüße",
            "Max",
        ]
    )
    # The alarm's reminder, the zone's 1601 rules, and the bookkeeping
    # (UID, DTSTAMP, the HTML copy) never reach the text.
    for absent in ("REMINDER", "1601", "040000008200", "2018-06-01", "<html>", "Ã"):
        assert absent not in text


def test_google_invite_in_the_declared_zone_needs_no_second_clock(tmp_path):
    """id: ADR-0006"""
    text = text_of(convert(write(tmp_path, GOOGLE, newline="\n")))

    assert text == "\n".join(
        [
            "# Invitation",
            "",
            "Times are in Europe/Berlin unless marked otherwise.",
            "",
            "## Abstimmung Angebot",
            "",
            "- When: 2018-06-07 10:00 – 11:00",
            "- Organizer: max@example.org",
            "- Attendees: max@example.org (accepted); Anna Schmidt <anna@example.org> "
            "(no reply yet)",
            "- Status: confirmed",
            "",
            "Agenda folgt.",
            "",
            "Bitte diese Einladung nicht weiterleiten, Danke.",
        ]
    )


@pytest.mark.parametrize("fold", [b"\r\n ", b"\r\n\t", b"\n "])
def test_a_fold_inside_a_character_is_undone_before_decoding(tmp_path, fold):
    """id: ADR-0006"""
    newline = "\n" if fold.startswith(b"\n") else "\r\n"
    path = write(
        tmp_path,
        event("SUMMARY:Grüße aus Köln", "DTSTART;VALUE=DATE:20180607"),
        newline=newline,
    )
    fold_inside(path, "Grüße", after=3, fold=fold)

    lines = text_of(convert(path)).split("\n")

    assert "## Grüße aus Köln" in lines


def test_a_line_that_is_not_utf8_falls_back_on_its_own(tmp_path):
    """id: ADR-0006"""
    path = write(
        tmp_path,
        event("SUMMARY:@@", "LOCATION:Köln", "DTSTART;VALUE=DATE:20180607"),
    )
    path.write_bytes(path.read_bytes().replace(b"@@", "Grüße".encode("latin-1")))

    lines = text_of(convert(path)).split("\n")

    # One latin-1 line does not push the UTF-8 lines onto the fallback.
    assert "## Grüße" in lines
    assert "- Where: Köln" in lines


def test_a_utf16_file_with_a_byte_order_mark_is_read(tmp_path):
    """id: ADR-0006"""
    path = write(
        tmp_path,
        event("SUMMARY:Übergabe", "DTSTART;VALUE=DATE:20180607"),
        encoding="utf-16",
    )

    assert "## Übergabe" in text_of(convert(path)).split("\n")


# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------

UTC_CALL = event(
    "SUMMARY:Telefonat", "DTSTART:20180607T080000Z", "DTEND:20180607T093000Z"
)


def test_a_utc_time_in_summer_is_shown_on_the_declared_clock(tmp_path):
    """id: ADR-0006"""
    lines = rendered(tmp_path, UTC_CALL)

    assert (
        "- When: 2018-06-07 10:00 – 11:30 (as written: 2018-06-07 08:00 – 09:30 UTC)"
        in lines
    )


def test_the_declared_zone_decides_how_the_same_file_reads(tmp_path):
    """id: ADR-0006"""
    lines = rendered(tmp_path, UTC_CALL, new_york(tmp_path))

    assert "Times are in America/New_York unless marked otherwise." in lines
    assert (
        "- When: 2018-06-07 04:00 – 05:30 (as written: 2018-06-07 08:00 – 09:30 UTC)"
        in lines
    )


def test_a_named_zone_other_than_the_declared_one_keeps_its_own_clock_beside(tmp_path):
    """id: ADR-0006"""
    lines = rendered(tmp_path, GOOGLE, new_york(tmp_path))

    assert (
        "- When: 2018-06-07 04:00 – 05:00 (as written: 2018-06-07 10:00 – 11:00 Europe/Berlin)"
        in lines
    )


def test_a_declared_utc_zone_shows_utc_times_alone(tmp_path):
    """id: ADR-0006"""
    lines = rendered(tmp_path, UTC_CALL, SimpleNamespace(time_zone="UTC"))

    assert "Times are in UTC unless marked otherwise." in lines
    assert "- When: 2018-06-07 08:00 – 09:30" in lines


def test_without_settings_the_default_zone_is_declared(tmp_path):
    """id: ADR-0006"""
    path = write(tmp_path, UTC_CALL)

    for settings in (None, object(), SimpleNamespace(time_zone="")):
        lines = text_of(convert(path, settings)).split("\n")
        assert lines[2] == "Times are in Europe/Berlin unless marked otherwise."


def test_a_span_that_crosses_midnight_only_as_written_says_both_days(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Spätschicht", "DTSTART:20180607T230000Z", "DTEND:20180608T003000Z"
        ),
    )

    assert (
        "- When: 2018-06-08 01:00 – 02:30 (as written: 2018-06-07 23:00 – 2018-06-08 00:30 UTC)"
        in lines
    )


def test_a_single_moment_in_utc(tmp_path):
    """id: ADR-0006"""
    lines = rendered(tmp_path, event("SUMMARY:Anruf", "DTSTART:20180607T080000Z"))

    assert "- When: 2018-06-07 10:00 (as written: 2018-06-07 08:00 UTC)" in lines


def test_a_mozilla_zone_id_resolves_to_its_iana_name(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Call mit London",
            "DTSTART;TZID=/mozilla.org/20070129_1/Europe/London:20180607T090000",
            "DTEND;TZID=/mozilla.org/20070129_1/Europe/London:20180607T100000",
        ),
    )

    assert (
        "- When: 2018-06-07 10:00 – 11:00 (as written: 2018-06-07 09:00 – 10:00 Europe/London)"
        in lines
    )


def test_a_time_with_no_zone_is_floating_and_says_so(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Mittagessen", "DTSTART:20180607T120000", "DTEND:20180607T130000"
        ),
    )

    assert "- When: 2018-06-07 12:00 – 13:00 (no time zone given)" in lines


@pytest.mark.parametrize(
    ("timing", "shown"),
    [
        (
            ("DTSTART;VALUE=DATE:20180607", "DTEND;VALUE=DATE:20180608"),
            "2018-06-07 (all day)",
        ),
        (
            ("DTSTART;VALUE=DATE:20180607", "DTEND;VALUE=DATE:20180610"),
            "2018-06-07 to 2018-06-09 (all day)",
        ),
        (("DTSTART:20180607",), "2018-06-07 (all day)"),
        (
            ("DTSTART;VALUE=DATE:20180607", "DURATION:P3D"),
            "2018-06-07 to 2018-06-09 (all day)",
        ),
    ],
)
def test_all_day_events_and_the_exclusive_end(tmp_path, timing, shown):
    """id: ADR-0006"""
    lines = rendered(tmp_path, event("SUMMARY:Urlaub", *timing))

    assert f"- When: {shown}" in lines


@pytest.mark.parametrize(
    ("duration", "shown"),
    [
        ("PT1H30M", "2018-10-27 10:00 – 11:30"),
        # The night of 27/28 October 2018 has 25 hours in Berlin: a day moves
        # the wall clock, 24 hours move the instant.
        ("P1D", "2018-10-27 10:00 – 2018-10-28 10:00"),
        ("PT24H", "2018-10-27 10:00 – 2018-10-28 09:00"),
    ],
)
def test_a_duration_gives_the_end(tmp_path, duration, shown):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Workshop",
            "DTSTART;TZID=Europe/Berlin:20181027T100000",
            f"DURATION:{duration}",
        ),
    )

    assert f"- When: {shown}" in lines


def test_an_unreadable_date_costs_only_its_own_line(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Termin",
            "DTSTART:20180230T100000",
            "DTEND:20180230T110000",
            "LOCATION:Raum 2",
        ),
    )

    assert "## Termin" in lines
    assert "- When: 20180230T100000 – 20180230T110000" in lines
    assert "- Where: Raum 2" in lines


# ---------------------------------------------------------------------------
# What an invitation says
# ---------------------------------------------------------------------------


def test_a_cancellation_says_so_even_without_a_status(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Projektbesprechung",
            "DTSTART;TZID=Europe/Berlin:20180607T100000",
            method="CANCEL",
        ),
    )

    assert lines[0] == "# Cancellation"
    assert "- Status: cancelled" in lines


def test_a_cancelled_status_is_stated_in_a_published_calendar(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event("SUMMARY:Sommerfest", "STATUS:CANCELLED", "DTSTART;VALUE=DATE:20180707"),
    )

    assert lines[0] == "# Calendar"
    assert "- Status: cancelled" in lines


def test_a_reply_names_the_answer_and_keeps_the_comment(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "ORGANIZER;CN=Max Müller:mailto:max@example.org",
            "ATTENDEE;PARTSTAT=DECLINED;CN=Anna Schmidt:mailto:anna@example.org",
            "COMMENT:Ich bin an dem Tag im Urlaub.",
            "SUMMARY:Projektbesprechung",
            "DTSTART;TZID=Europe/Berlin:20180607T100000",
            method="REPLY",
        ),
    )

    assert lines[0] == "# Reply"
    assert "- Organizer: Max Müller <max@example.org>" in lines
    assert "- Attendees: Anna Schmidt <anna@example.org> (declined)" in lines
    assert "Comment: Ich bin an dem Tag im Urlaub." in lines


@pytest.mark.parametrize(
    ("params", "shown"),
    [
        ("PARTSTAT=ACCEPTED", "Anna Schmidt <anna@example.org> (accepted)"),
        ("PARTSTAT=DECLINED", "Anna Schmidt <anna@example.org> (declined)"),
        ("PARTSTAT=TENTATIVE", "Anna Schmidt <anna@example.org> (tentative)"),
        ("PARTSTAT=DELEGATED", "Anna Schmidt <anna@example.org> (delegated)"),
        ("PARTSTAT=NEEDS-ACTION", "Anna Schmidt <anna@example.org> (no reply yet)"),
        (
            "PARTSTAT=TENTATIVE;ROLE=OPT-PARTICIPANT",
            "Anna Schmidt <anna@example.org> (tentative, optional)",
        ),
        # Nothing stated, nothing claimed: RFC 5545's default is not shown as a fact.
        ("ROLE=REQ-PARTICIPANT", "Anna Schmidt <anna@example.org>"),
    ],
)
def test_an_attendees_answer_is_what_the_line_states(tmp_path, params, shown):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            f"ATTENDEE;{params};CN=Anna Schmidt:mailto:anna@example.org",
            "SUMMARY:Abstimmung",
            "DTSTART;VALUE=DATE:20180607",
        ),
    )

    assert f"- Attendees: {shown}" in lines


def test_a_quoted_name_may_hold_a_comma_a_semicolon_and_a_colon(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            'ORGANIZER;CN="Dr. Weber; Leitung":MAILTO:weber@example.org',
            'ATTENDEE;CN="Schmidt, Anna: Büro";PARTSTAT=ACCEPTED:mailto:anna@example.org',
            "ATTENDEE;CN=Raum 4.12;CUTYPE=ROOM:invalid:nomail",
            "ATTENDEE:mailto:bob@example.org",
            "SUMMARY:Abstimmung",
            "DTSTART;VALUE=DATE:20180607",
        ),
    )

    assert "- Organizer: Dr. Weber; Leitung <weber@example.org>" in lines
    assert (
        "- Attendees: Schmidt, Anna: Büro <anna@example.org> (accepted); Raum 4.12; "
        "bob@example.org"
    ) in lines


def test_text_escapes_are_undone_once(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            r"SUMMARY:Budget\, Planung\; Q3",
            r"LOCATION:Raum 1\, Etage 2",
            r"DESCRIPTION:Zeile eins\nZeile zwei\NAblage: C:\\Daten\\neu",
            "DTSTART;VALUE=DATE:20180607",
        ),
    )

    assert "## Budget, Planung; Q3" in lines
    assert "- Where: Raum 1, Etage 2" in lines
    # `\\n` is an escaped backslash followed by "n", not a line break.
    assert lines[-3:] == ["Zeile eins", "Zeile zwei", r"Ablage: C:\Daten\neu"]


def test_a_series_is_described_and_its_changed_occurrence_follows(tmp_path):
    """id: ADR-0006"""
    text = text_of(convert(write(tmp_path, SERIES)))

    assert text == "\n".join(
        [
            "# Invitation",
            "",
            "Times are in Europe/Berlin unless marked otherwise.",
            "",
            "## Jour fixe",
            "",
            "- When: 2018-06-07 10:00 – 10:30",
            "- Repeats: weekly (FREQ=WEEKLY;BYDAY=TH;COUNT=10)",
            "- Link: https://example.org/termine/jour-fixe",
            "",
            "## Jour fixe (verschoben)",
            "",
            "- When: 2018-06-14 14:00 – 14:30",
            "- Changed occurrence of: 2018-06-14 10:00",
        ]
    )
    # Described, not expanded: no occurrence the file did not write.
    assert "2018-06-21" not in text


def test_an_alarm_does_not_lend_its_reminder_to_the_event(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Arzttermin",
            "DTSTART;TZID=Europe/Berlin:20180607T100000",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "DESCRIPTION:Reminder",
            "TRIGGER:-PT15M",
            "END:VALARM",
            "DESCRIPTION:Versichertenkarte mitbringen.",
            "LOCATION:Praxis Dr. Weber",
        ),
    )

    assert "Reminder" not in "\n".join(lines)
    assert "Versichertenkarte mitbringen." in lines
    assert "- Where: Praxis Dr. Weber" in lines


def test_a_description_written_in_html_is_read_as_html(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Abstimmung",
            "DTSTART:20181027T230000Z",
            'DESCRIPTION:Bitte <b>pünktlich</b> sein.<br>Unterlagen: <a href="https://ex'
            '.org/x">hier</a>\\n\\nPlease do not edit this section.',
        ),
    )

    # Google Calendar writes tags into DESCRIPTION; its own line breaks are
    # paragraphs, which reading the HTML must not run together.
    assert "Bitte pünktlich sein." in lines
    assert "Unterlagen: hier" in lines
    assert "Please do not edit this section." in lines
    assert not any("<" in line for line in lines)


def test_a_plain_description_with_angle_brackets_is_left_alone(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Zahlen",
            "DTSTART:20181027T230000Z",
            "DESCRIPTION:Wenn 3 < 4 und 5 > 2",
        ),
    )

    assert "Wenn 3 < 4 und 5 > 2" in lines


def test_a_task(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Bericht abgeben",
            "DUE;VALUE=DATE:20180615",
            "STATUS:COMPLETED",
            "COMPLETED:20180614T120000Z",
            kind="VTODO",
        ),
    )

    assert lines[4:] == [
        "## Task: Bericht abgeben",
        "",
        "- Due: 2018-06-15",
        "- Status: completed",
        "- Completed: 2018-06-14 14:00 (as written: 2018-06-14 12:00 UTC)",
    ]


def test_a_task_due_by_start_and_duration(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Angebot prüfen",
            "DTSTART;TZID=Europe/Berlin:20180611T090000",
            "DURATION:P4D",
            "STATUS:NEEDS-ACTION",
            kind="VTODO",
        ),
    )

    assert lines[6:] == [
        "- Starts: 2018-06-11 09:00",
        "- Due: 2018-06-15 09:00",
        "- Status: open",
    ]


def test_a_note(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        event(
            "SUMMARY:Protokoll",
            "DTSTART;VALUE=DATE:20180607",
            "DESCRIPTION:Beschlossen: Angebot annehmen.",
            kind="VJOURNAL",
        ),
    )

    assert lines[4:] == [
        "## Note: Protokoll",
        "",
        "- Date: 2018-06-07",
        "",
        "Beschlossen: Angebot annehmen.",
    ]


def test_components_keep_their_file_order(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        wrap(
            "BEGIN:VTODO",
            "SUMMARY:Erst die Aufgabe",
            "END:VTODO",
            "BEGIN:VEVENT",
            "SUMMARY:Dann der Termin",
            "END:VEVENT",
            "BEGIN:VJOURNAL",
            "SUMMARY:Zuletzt die Notiz",
            "END:VJOURNAL",
        ),
    )

    headings = [line for line in lines if line.startswith("## ")]
    assert headings == [
        "## Task: Erst die Aufgabe",
        "## Dann der Termin",
        "## Note: Zuletzt die Notiz",
    ]


def test_an_event_without_a_summary_still_has_a_heading(tmp_path):
    """id: ADR-0006"""
    lines = rendered(tmp_path, event("DTSTART;VALUE=DATE:20180607"))

    assert "## (no title)" in lines


def test_a_published_calendar_carries_its_name(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        wrap(
            "X-WR-CALNAME:Feiertage",
            "BEGIN:VEVENT",
            "SUMMARY:Fronleichnam",
            "DTSTART;VALUE=DATE:20180531",
            "END:VEVENT",
            method="PUBLISH",
        ),
    )

    assert lines[0] == "# Calendar: Feiertage"


def test_a_missing_or_stray_end_does_not_lose_the_next_event(tmp_path):
    """id: ADR-0006"""
    lines = rendered(
        tmp_path,
        wrap(
            "BEGIN:VEVENT",
            "SUMMARY:Erster Termin",
            "DTSTART;VALUE=DATE:20180607",
            "BEGIN:VALARM",
            "DESCRIPTION:Reminder",
            # Neither the alarm nor the event is closed.
            "BEGIN:VEVENT",
            "SUMMARY:Zweiter Termin",
            "DTSTART;VALUE=DATE:20180608",
            "END:VTODO",
            "END:VEVENT",
        ),
    )

    assert "## Erster Termin" in lines
    assert "## Zweiter Termin" in lines
    assert "- When: 2018-06-08 (all day)" in lines
    assert "Reminder" not in lines


# ---------------------------------------------------------------------------
# What must be refused, without raising
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        b"Hello, this is not a calendar.\n",
        b"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Anna Schmidt\r\nEND:VCARD\r\n",
    ],
)
def test_a_file_that_is_not_a_calendar_is_refused(tmp_path, content):
    """id: ADR-0006"""
    path = tmp_path / "invite.ics"
    path.write_bytes(content)

    result = convert(path)

    assert result.status == STATUS_FAILED
    assert result.error_message == "Not an iCalendar file"
    assert result.text == ""


@pytest.mark.parametrize(
    "inner",
    [
        (
            "BEGIN:VTIMEZONE",
            "TZID:W. Europe Standard Time",
            "BEGIN:STANDARD",
            "DTSTART:16010101T030000",
            "TZOFFSETFROM:+0200",
            "TZOFFSETTO:+0100",
            "END:STANDARD",
            "END:VTIMEZONE",
        ),
        (
            "BEGIN:VFREEBUSY",
            "DTSTART:20180607T080000Z",
            "DTEND:20180607T180000Z",
            "FREEBUSY:20180607T100000Z/PT1H",
            "END:VFREEBUSY",
        ),
        (
            "BEGIN:X-VENDOR-THING",
            "BEGIN:VEVENT-LIKE",
            "SUMMARY:Not an event",
            "END:VEVENT-LIKE",
            "END:X-VENDOR-THING",
        ),
        # What the exporter's own test writes for an Outlook invite with nothing in it.
        (),
    ],
)
def test_a_calendar_with_nothing_to_read_is_refused(tmp_path, inner):
    """id: ADR-0006"""
    result = convert(write(tmp_path, wrap(*inner, method="REQUEST")))

    assert result.status == STATUS_FAILED
    assert result.error_message == "Calendar file contains no events, tasks or notes"


def test_an_empty_file_is_refused(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "attachment_1.ics"
    path.write_bytes(b"")

    result = convert(path)

    assert result.status == STATUS_FAILED
    assert result.error_message == "Not an iCalendar file (the file is empty)"


def test_random_bytes_fail_without_raising(tmp_path):
    """id: ADR-0006"""
    rng = random.Random(5545)
    for size in (1, 64, 4096, 65536):
        path = tmp_path / f"noise_{size}.ics"
        path.write_bytes(rng.randbytes(size))

        result = convert(path)

        assert result.status == STATUS_FAILED
        assert result.error_message


def test_garbage_inside_a_calendar_fails_without_raising(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "invite.ics"
    noise = random.Random(5545).randbytes(4096)
    path.write_bytes(b"BEGIN:VCALENDAR\r\n" + noise + b"\r\nEND:VCALENDAR\r\n")

    result = convert(path)

    assert result.status == STATUS_FAILED
    assert result.error_message == "Calendar file contains no events, tasks or notes"


def test_a_missing_file_is_a_failure_not_an_exception(tmp_path):
    """id: ADR-0006"""
    result = convert(tmp_path / "gone.ics")

    assert result.status == STATUS_FAILED
    assert result.error_message.startswith("Could not read the file")


def test_the_converter_claims_ics_files_by_suffix():
    """id: ADR-0006"""
    converter = CalendarConverter()

    assert converter.name == "calendar"
    assert converter.suffixes == (".ics",)
    assert converter.handles(Path("invite.ICS"))
    assert not converter.handles(Path("invite.ics.md"))
