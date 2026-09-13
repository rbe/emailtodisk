from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
import unicodedata

import pytest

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


# --------------------------------------------------------------------------
# sanitize_filename
# --------------------------------------------------------------------------


def test_sanitize_filename_preserves_extension_when_truncating():
    name = "a" * 200 + ".pdf"
    result = EmailTools.sanitize_filename(name, max_length=100)
    assert len(result) == 100
    assert result.endswith(".pdf")


def test_sanitize_filename_preserves_extension_at_the_default_length():
    result = EmailTools.sanitize_filename("b" * 80 + ".docx")
    assert len(result) == 50
    assert result.endswith(".docx")


def test_sanitize_filename_leaves_short_names_alone():
    assert EmailTools.sanitize_filename("report.pdf") == "report.pdf"


def test_sanitize_filename_does_not_invent_an_extension_from_a_subject():
    # "_final" is not extension-shaped, so the whole tail is truncated normally.
    result = EmailTools.sanitize_filename("budget v1.2 " + "z" * 60 + "_final", max_length=20)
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
    result = EmailTools.sanitize_filename(raw)
    assert forbidden not in result
    assert not result.startswith(".")


@pytest.mark.parametrize("raw", ["..", ".", "...", "   ", "", "///"])
def test_sanitize_filename_never_yields_a_traversal_component(raw):
    result = EmailTools.sanitize_filename(raw)
    assert result not in (".", "..", "")
    assert "/" not in result and "\\" not in result


def test_sanitize_filename_removes_illegal_characters():
    assert EmailTools.sanitize_filename('a:b*c?d"e<f>g|h') == "abcdefgh"


# --------------------------------------------------------------------------
# unique_path
# --------------------------------------------------------------------------


def test_unique_path_suffixes_collisions_and_keeps_the_extension(tmp_path):
    first = EmailTools.unique_path(tmp_path, "report.pdf")
    first.write_bytes(b"1")
    second = EmailTools.unique_path(tmp_path, "report.pdf")
    second.write_bytes(b"2")
    third = EmailTools.unique_path(tmp_path, "report.pdf")

    assert first.name == "report.pdf"
    assert second.name == "report_2.pdf"
    assert third.name == "report_3.pdf"


def test_unique_path_handles_extensionless_names(tmp_path):
    (tmp_path / "notes").write_bytes(b"x")
    assert EmailTools.unique_path(tmp_path, "notes").name == "notes_2"


# --------------------------------------------------------------------------
# Unicode normalisation (bug 64)
# --------------------------------------------------------------------------


def test_sanitize_filename_settles_on_one_normalisation():
    """A name arriving decomposed and a record keyed composed are the same file
    and different strings, which is a lookup that misses in silence."""
    assert NFD_NAME != NFC_NAME, "the fixture must be two distinct strings"
    assert EmailTools.sanitize_filename(NFD_NAME) == NFC_NAME


def test_unique_path_does_not_hand_back_the_file_that_is_already_there(tmp_path):
    """On a normalising volume both spellings open the same file, so returning
    the decomposed path unchanged would be an overwrite dressed as a new name."""
    existing = tmp_path / NFC_NAME
    existing.write_bytes(b"1")

    candidate = EmailTools.unique_path(tmp_path, NFD_NAME)

    assert not (candidate.exists() and candidate.samefile(existing))
    assert candidate.name == NFC_SECOND


def test_unique_path_composes_a_name_nothing_collides_with(tmp_path):
    """A volume that does *not* fold the two spellings would otherwise end up
    holding two visually identical files."""
    assert EmailTools.unique_path(tmp_path, NFD_NAME).name == NFC_NAME


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------


def test_parse_email_date_reads_the_header():
    parsed = EmailTools.parse_email_date(message("Mon, 03 Mar 2025 10:00:00 +0000"))
    assert parsed.tzinfo is None
    assert parsed.year == 2025 and parsed.month == 3


def test_parse_email_date_with_injected_default_is_deterministic():
    default = datetime(1999, 1, 2, 3, 4, 5)
    assert EmailTools.parse_email_date(message(None), default=default) == default
    assert EmailTools.parse_email_date(message("not a date"), default=default) == default


def test_parse_email_date_normalises_aware_defaults():
    default = datetime(2020, 6, 1, 12, 0, tzinfo=timezone.utc)
    result = EmailTools.parse_email_date(message(None), default=default)
    assert result.tzinfo is None
    assert result == default.astimezone().replace(tzinfo=None)


def test_parse_header_date_returns_none_when_unparseable():
    assert EmailTools.parse_header_date(message(None)) is None
    assert EmailTools.parse_header_date(message("gibberish")) is None


def test_dates_with_and_without_timezone_are_comparable():
    """The whole point of the naive-local convention: no TypeError on compare."""
    with_tz = EmailTools.parse_email_date(message("Mon, 03 Mar 2025 10:00:00 +0100"))
    without_tz = EmailTools.parse_email_date(message("Mon, 03 Mar 2025 10:00:00 -0000"))
    assert isinstance(with_tz < without_tz or with_tz >= without_tz, bool)
    assert sorted([with_tz, without_tz])


def test_normalize_datetime_converts_aware_to_local_naive():
    aware = datetime(2025, 3, 3, 9, 0, tzinfo=timezone(timedelta(hours=2)))
    result = EmailTools.normalize_datetime(aware)
    assert result.tzinfo is None
    assert result == aware.astimezone().replace(tzinfo=None)


def test_normalize_datetime_leaves_naive_alone():
    naive = datetime(2025, 3, 3, 9, 0)
    assert EmailTools.normalize_datetime(naive) is naive


# --------------------------------------------------------------------------
# Header decoding
# --------------------------------------------------------------------------


def test_decode_header_str_decodes_encoded_words():
    assert EmailTools.decode_header_str("=?utf-8?q?Gr=C3=BC=C3=9Fe?=") == "Grüße"


def test_decode_header_str_survives_a_bogus_charset():
    assert "abc" in EmailTools.decode_header_str("=?x-bogus-charset?q?abc?=")


def test_decode_header_str_handles_missing_header():
    # A missing header decodes to nothing. It used to decode to the subject
    # placeholder whatever header it was, which gave every message without a Cc
    # a recipient literally named "No_Subject".
    assert EmailTools.decode_header_str(None) == ""
    assert EmailTools.decode_header_str("") == ""


def test_decode_header_str_placeholder_is_the_callers_choice():
    assert EmailTools.decode_header_str(None, default="No_Subject") == "No_Subject"
    assert EmailTools.decode_header_str("Betreff", default="No_Subject") == "Betreff"


def test_extension_only_filename_keeps_its_suffix():
    """Bug 9: stripping the leading dot that guards against hidden files and
    ".."-traversal also ate the dot that made the name an extension, so ".pdf"
    became the extensionless "pdf". Discovery dispatches on Path.suffix, so the
    attachment was then never handed to any extractor - a silent skip."""
    assert EmailTools.sanitize_filename(".pdf") == "attachment.pdf"
    assert EmailTools.sanitize_filename("..pdf") == "attachment.pdf"
    assert Path(EmailTools.sanitize_filename(".docx")).suffix == ".docx"


def test_extension_only_repair_does_not_touch_ordinary_names():
    # A file genuinely named "pdf", with no leading dot, is not an extension.
    assert EmailTools.sanitize_filename("pdf") == "pdf"
    assert EmailTools.sanitize_filename("report.pdf") == "report.pdf"
    # Already has a stem once the dots come off.
    assert EmailTools.sanitize_filename(".tar.gz") == "tar.gz"
    # Too long to be an extension - left alone rather than given a stem.
    assert EmailTools.sanitize_filename(".verylongextension") == "verylongextension"


def test_name_of_only_dots_is_still_untitled():
    assert EmailTools.sanitize_filename(".....") == "Untitled"
    assert EmailTools.sanitize_filename("...") == "Untitled"
