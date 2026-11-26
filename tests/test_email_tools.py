from datetime import datetime, timedelta, timezone
import email
import email.policy
from email.message import EmailMessage
from pathlib import Path
import time
import unicodedata
from zoneinfo import ZoneInfo

import pytest

from email_to_disk.acquire.mime import MESSAGE_POLICY
from email_to_disk.archive.email_tools import EmailTools

# Two byte sequences for one visible name: precomposed, and a bare "e" followed
# by a combining acute. Built rather than typed, so the encoding this file
# happens to be saved in cannot make the pair equal.
NFC_NAME = unicodedata.normalize("NFC", "Café.pdf")
NFD_NAME = unicodedata.normalize("NFD", "Café.pdf")
NFC_SECOND = NFC_NAME.replace(".pdf", "_2.pdf")


def message(date: str | None) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = "Subject"
    if date:
        msg["Date"] = date
    msg.set_content("body")
    return msg


def arrived(date: str) -> EmailMessage:
    """A message parsed from bytes, as the exporter reads one.

    Not interchangeable with ``message``: a Date set in memory is re-rendered at
    once, and a header with no zone comes back as ``-0000``.
    """
    raw = f"Subject: Subject\r\nDate: {date}\r\n\r\nbody\r\n".encode("utf-8")
    return email.message_from_bytes(raw, policy=email.policy.default)


# --------------------------------------------------------------------------
# sanitize_filename
# --------------------------------------------------------------------------


def test_sanitize_filename_preserves_extension_when_truncating():
    """id: ADR-0005"""
    name = "a" * 200 + ".pdf"
    result = EmailTools.sanitize_filename(name, max_length=100)
    assert len(result) == 100
    assert result.endswith(".pdf")


def test_sanitize_filename_preserves_extension_at_the_default_length():
    """id: ADR-0005"""
    result = EmailTools.sanitize_filename("b" * 80 + ".docx")
    assert len(result) == 50
    assert result.endswith(".docx")


def test_sanitize_filename_leaves_short_names_alone():
    """id: ADR-0005"""
    assert EmailTools.sanitize_filename("report.pdf") == "report.pdf"


def test_sanitize_filename_does_not_invent_an_extension_from_a_subject():
    # "_final" is not extension-shaped, so the whole tail is truncated normally.
    """id: ADR-0005"""
    result = EmailTools.sanitize_filename(
        "budget v1.2 " + "z" * 60 + "_final", max_length=20
    )
    assert len(result) == 20
    assert not result.endswith("_final")


@pytest.mark.parametrize(
    "raw, forbidden",
    [
        ("../../etc/passwd", "/"),
        ("..\\..\\windows\\system32", "\\"),
        ("/absolute/path.txt", "/"),
    ],
)
def test_sanitize_filename_strips_path_separators(raw, forbidden):
    """id: ADR-0005"""
    result = EmailTools.sanitize_filename(raw)
    assert forbidden not in result
    assert not result.startswith(".")


@pytest.mark.parametrize("raw", ["..", ".", "...", "   ", "", "///"])
def test_sanitize_filename_never_yields_a_traversal_component(raw):
    """id: ADR-0005"""
    result = EmailTools.sanitize_filename(raw)
    assert result not in (".", "..", "")
    assert "/" not in result and "\\" not in result


def test_sanitize_filename_removes_illegal_characters():
    """id: ADR-0005"""
    assert EmailTools.sanitize_filename('a:b*c?d"e<f>g|h') == "abcdefgh"


# --------------------------------------------------------------------------
# unique_path
# --------------------------------------------------------------------------


def test_unique_path_suffixes_collisions_and_keeps_the_extension(tmp_path):
    """id: ADR-0005"""
    first = EmailTools.unique_path(tmp_path, "report.pdf")
    first.write_bytes(b"1")
    second = EmailTools.unique_path(tmp_path, "report.pdf")
    second.write_bytes(b"2")
    third = EmailTools.unique_path(tmp_path, "report.pdf")

    assert first.name == "report.pdf"
    assert second.name == "report_2.pdf"
    assert third.name == "report_3.pdf"


def test_unique_path_handles_extensionless_names(tmp_path):
    """id: ADR-0005"""
    (tmp_path / "notes").write_bytes(b"x")
    assert EmailTools.unique_path(tmp_path, "notes").name == "notes_2"


# --------------------------------------------------------------------------
# Unicode normalisation (bug 64)
# --------------------------------------------------------------------------


def test_sanitize_filename_settles_on_one_normalisation():
    """A name arriving decomposed and a record keyed composed are the same file
    and different strings, which is a lookup that misses in silence.

    id: ADR-0005
    """
    assert NFD_NAME != NFC_NAME, "the fixture must be two distinct strings"
    assert EmailTools.sanitize_filename(NFD_NAME) == NFC_NAME


def test_unique_path_does_not_hand_back_the_file_that_is_already_there(tmp_path):
    """On a normalising volume both spellings open the same file, so returning
    the decomposed path unchanged would be an overwrite dressed as a new name.

    id: ADR-0005
    """
    existing = tmp_path / NFC_NAME
    existing.write_bytes(b"1")

    candidate = EmailTools.unique_path(tmp_path, NFD_NAME)

    assert not (candidate.exists() and candidate.samefile(existing))
    assert candidate.name == NFC_SECOND


def test_unique_path_composes_a_name_nothing_collides_with(tmp_path):
    """A volume that does *not* fold the two spellings would otherwise end up
    holding two visually identical files.

    id: ADR-0005
    """
    assert EmailTools.unique_path(tmp_path, NFD_NAME).name == NFC_NAME


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------


BERLIN = ZoneInfo("Europe/Berlin")


def test_parse_email_date_keeps_the_senders_own_offset():
    """DECISIONS #32: the offset is part of what the message says, and is kept.

    id: ADR-0005
    """
    parsed = EmailTools.parse_email_date(
        message("Mon, 03 Mar 2025 23:30:00 +0000"), BERLIN
    )
    assert parsed.isoformat() == "2025-03-03T23:30:00+00:00"
    parsed = EmailTools.parse_email_date(
        message("Mon, 03 Mar 2025 10:00:00 +0530"), BERLIN
    )
    assert parsed.isoformat() == "2025-03-03T10:00:00+05:30"


def test_minus_zero_is_universal_time_not_the_archive_zone():
    """RFC 5322 3.3: -0000 is UTC from a system that would not say where it was.
    Python returns it naive, exactly like a header with no zone at all.

    id: ADR-0005
    """
    parsed = EmailTools.parse_header_date(
        arrived("Mon, 03 Mar 2025 10:00:00 -0000"), BERLIN
    )
    assert parsed.isoformat() == "2025-03-03T10:00:00+00:00"
    parsed = EmailTools.parse_header_date(
        arrived("Mon, 03 Mar 2025 10:00:00 -0000 (unknown zone)"), BERLIN
    )
    assert parsed.isoformat() == "2025-03-03T10:00:00+00:00"


def test_a_header_without_a_zone_is_read_in_the_archive_zone():
    """DECISIONS #32 (a): a time that states no offset is read in the declared
    zone. Asked of the arriving text, because the email package re-renders a
    zone-less Date as -0000 the moment it is read.

    id: ADR-0005
    """
    no_zone = EmailTools.parse_header_date(arrived("Mon, 03 Mar 2025 10:00:00"), BERLIN)
    assert no_zone.isoformat() == "2025-03-03T10:00:00+01:00"
    summer = EmailTools.parse_header_date(arrived("Mon, 14 Jul 2025 10:00:00"), BERLIN)
    assert summer.isoformat() == "2025-07-14T10:00:00+02:00"
    unknown_name = EmailTools.parse_header_date(
        arrived("Mon, 03 Mar 2025 10:00:00 CEST"), BERLIN
    )
    assert unknown_name.isoformat() == "2025-03-03T10:00:00+01:00"
    other_zone = EmailTools.parse_header_date(
        arrived("Mon, 03 Mar 2025 10:00:00"), "America/New_York"
    )
    assert other_zone.isoformat() == "2025-03-03T10:00:00-05:00"
    # A named zone the parser does know keeps its offset.
    named = EmailTools.parse_header_date(
        arrived("Mon, 03 Mar 2025 10:00:00 EST"), BERLIN
    )
    assert named.isoformat() == "2025-03-03T10:00:00-05:00"


def test_parse_email_date_with_injected_default_is_deterministic():
    """id: ADR-0005"""
    default = datetime(1999, 1, 2, 3, 4, 5)
    expected = default.replace(tzinfo=BERLIN)
    assert (
        EmailTools.parse_email_date(message(None), BERLIN, default=default) == expected
    )
    assert (
        EmailTools.parse_email_date(message("not a date"), BERLIN, default=default)
        == expected
    )


def test_an_aware_default_keeps_its_instant():
    """id: ADR-0005"""
    default = datetime(2020, 6, 1, 12, 0, tzinfo=timezone.utc)
    result = EmailTools.parse_email_date(message(None), BERLIN, default=default)
    assert result == default
    assert result.utcoffset() == timedelta(0)


def test_parse_header_date_returns_none_when_unparseable():
    """id: ADR-0005"""
    assert EmailTools.parse_header_date(message(None), BERLIN) is None
    assert EmailTools.parse_header_date(message("gibberish"), BERLIN) is None


def test_dates_with_and_without_timezone_compare_as_instants():
    """No TypeError on compare, and the order is the instants' order.

    id: ADR-0005
    """
    with_tz = EmailTools.parse_email_date(
        message("Mon, 03 Mar 2025 10:00:00 +0100"), BERLIN
    )
    without_tz = EmailTools.parse_email_date(
        message("Mon, 03 Mar 2025 10:00:00 -0000"), BERLIN
    )
    assert sorted([without_tz, with_tz]) == [
        with_tz,
        without_tz,
    ]  # 09:00Z before 10:00Z


def test_the_machines_own_zone_changes_nothing(monkeypatch):
    """The same header gives the same moment whoever runs the export.

    id: ADR-0005
    """
    results = []
    for machine_zone in ("Europe/Berlin", "UTC", "America/New_York", "Asia/Kathmandu"):
        monkeypatch.setenv("TZ", machine_zone)
        time.tzset()
        results.append(
            EmailTools.parse_header_date(
                arrived("Mon, 03 Mar 2025 10:00:00"), BERLIN
            ).isoformat()
        )
    monkeypatch.undo()
    time.tzset()
    assert set(results) == {"2025-03-03T10:00:00+01:00"}


# --------------------------------------------------------------------------
# Header decoding
# --------------------------------------------------------------------------


def test_decode_header_str_decodes_encoded_words():
    """id: ADR-0005"""
    assert EmailTools.decode_header_str("=?utf-8?q?Gr=C3=BC=C3=9Fe?=") == "Grüße"


def test_decode_header_str_survives_a_bogus_charset():
    """id: ADR-0005"""
    assert "abc" in EmailTools.decode_header_str("=?x-bogus-charset?q?abc?=")


def test_decode_header_str_handles_missing_header():
    # A missing header decodes to nothing. It used to decode to the subject
    # placeholder whatever header it was, which gave every message without a Cc
    # a recipient literally named "No_Subject".
    """id: ADR-0005"""
    assert EmailTools.decode_header_str(None) == ""
    assert EmailTools.decode_header_str("") == ""


def test_decode_header_str_placeholder_is_the_callers_choice():
    """id: ADR-0005"""
    assert EmailTools.decode_header_str(None, default="No_Subject") == "No_Subject"
    assert EmailTools.decode_header_str("Betreff", default="No_Subject") == "Betreff"


def subject_as_parsed(raw_subject: bytes, policy: email.policy.Policy):
    """The Subject value a caller hands over: ``MESSAGE_POLICY`` is the exporter's."""
    raw = b"From: a@example.invalid\r\nSubject: " + raw_subject + b"\r\n\r\nbody\r\n"
    return email.message_from_bytes(raw, policy=policy).get("Subject")


_POLICIES = [
    pytest.param(MESSAGE_POLICY, id="exporter-policy"),
    pytest.param(email.policy.compat32, id="compat32"),
]


# RC24 is fixed for the Subject by decode_subject (below), and held here.
# decode_header_str also decodes the Message-ID that
# becomes the `mid:` identity (acquire/mime.parse_message_ids) and the forwarded
# message's headers that go into body_text, the content digest. Decoding those
# bytes differently gives an exported message a new identity or digest, and
# the next export writes it again beside itself. strict: a change that makes
# these pass has changed identity too, and must answer for it.
_RC24_HELD = pytest.mark.xfail(
    strict=True,
    reason="RC24 held: decode_header_str feeds the mid: identity and the content digest",
)


@_RC24_HELD
@pytest.mark.parametrize("policy", _POLICIES)
def test_decode_header_str_reads_a_raw_latin1_subject(policy):
    """RC24: an undeclared 8-bit subject is UTF-8 when it is valid UTF-8, else cp1252.

    id: ADR-0005
    """
    value = subject_as_parsed("Kündigung".encode("latin-1"), policy)

    assert EmailTools.decode_header_str(value) == "Kündigung"


@_RC24_HELD
@pytest.mark.parametrize("charset", ["utf-8", "x-bogus-charset"])
def test_decode_header_str_falls_back_when_the_declared_charset_fails(charset):
    """Latin-1 bytes under a label that cannot read them: fall back, do not drop.

    id: ADR-0005
    """
    assert EmailTools.decode_header_str(f"=?{charset}?q?K=FCndigung?=") == "Kündigung"


@pytest.mark.parametrize("policy", _POLICIES)
def test_decode_header_str_keeps_a_raw_utf8_subject(policy):
    """id: ADR-0005"""
    value = subject_as_parsed("Kündigung".encode("utf-8"), policy)

    assert EmailTools.decode_header_str(value) == "Kündigung"


@pytest.mark.parametrize("policy", _POLICIES)
@pytest.mark.parametrize(
    "encoded",
    [
        b"=?utf-8?q?K=C3=BCndigung?=",
        b"=?iso-8859-1?q?K=FCndigung?=",
        b"=?utf-8?b?S8O8bmRpZ3VuZw==?=",
    ],
)
def test_decode_header_str_keeps_an_encoded_word_subject(policy, encoded):
    """id: ADR-0005"""
    assert (
        EmailTools.decode_header_str(subject_as_parsed(encoded, policy)) == "Kündigung"
    )


def message_with_subject(raw_subject: bytes | None, policy: email.policy.Policy):
    header = b"" if raw_subject is None else b"Subject: " + raw_subject + b"\r\n"
    raw = b"From: a@example.invalid\r\n" + header + b"\r\nbody\r\n"
    return email.message_from_bytes(raw, policy=policy)


@pytest.mark.parametrize("policy", _POLICIES)
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Kündigung".encode("latin-1"), "Kündigung"),
        ("Kündigung".encode("utf-8"), "Kündigung"),
        ("Rechnung 12 €".encode("cp1252"), "Rechnung 12 €"),
        (b"=?iso-8859-1?q?K=FCndigung?=", "Kündigung"),
        (b"=?utf-8?b?S8O8bmRpZ3VuZw==?=", "Kündigung"),
        (
            "Ihre Kündigung\r\n vom 3. März".encode("latin-1"),
            "Ihre Kündigung vom 3. März",
        ),
        (b"plain ascii", "plain ascii"),
    ],
)
def test_decode_subject_reads_what_the_sender_wrote(policy, raw, expected):
    """RC24, on the one path no identity reads: the folder name and the stored subject.

    id: ADR-0005
    """
    assert EmailTools.decode_subject(message_with_subject(raw, policy)) == expected


@pytest.mark.parametrize("policy", _POLICIES)
def test_decode_subject_of_a_message_without_one_is_the_default(policy):
    """id: ADR-0005"""
    message = message_with_subject(None, policy)

    assert EmailTools.decode_subject(message, default="No_Subject") == "No_Subject"


def test_decode_subject_of_a_message_built_in_memory():
    """id: ADR-0005"""
    message = email.message.EmailMessage()
    message["Subject"] = "Kündigung"

    assert EmailTools.decode_subject(message) == "Kündigung"


def test_extension_only_filename_keeps_its_suffix():
    """Bug 9: stripping the leading dot that guards against hidden files and
    ".."-traversal also ate the dot that made the name an extension, so ".pdf"
    became the extensionless "pdf". Discovery dispatches on Path.suffix, so the
    attachment was then never handed to any extractor - a silent skip.

    id: ADR-0005
    """
    assert EmailTools.sanitize_filename(".pdf") == "attachment.pdf"
    assert EmailTools.sanitize_filename("..pdf") == "attachment.pdf"
    assert Path(EmailTools.sanitize_filename(".docx")).suffix == ".docx"


def test_extension_only_repair_does_not_touch_ordinary_names():
    # A file genuinely named "pdf", with no leading dot, is not an extension.
    """id: ADR-0005"""
    assert EmailTools.sanitize_filename("pdf") == "pdf"
    assert EmailTools.sanitize_filename("report.pdf") == "report.pdf"
    # Already has a stem once the dots come off.
    assert EmailTools.sanitize_filename(".tar.gz") == "tar.gz"
    # Too long to be an extension - left alone rather than given a stem.
    assert EmailTools.sanitize_filename(".verylongextension") == "verylongextension"


def test_name_of_only_dots_is_still_untitled():
    """id: ADR-0005"""
    assert EmailTools.sanitize_filename(".....") == "Untitled"
    assert EmailTools.sanitize_filename("...") == "Untitled"
