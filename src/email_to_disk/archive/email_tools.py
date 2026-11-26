from datetime import datetime, timezone, tzinfo
import email

# Imported explicitly because the signatures below name `email.message.Message`:
# `import email` alone does not load the submodule, and before Python 3.14 an
# annotation is evaluated when the class is defined, so every console script
# crashed on import. pytest loads it first, which is why only a fresh process
# (tests/test_entry_points.py) could see it.
import email.message
from email.header import decode_header
from email.utils import parsedate_to_datetime
from pathlib import Path
import re
import unicodedata

from email_to_disk.archive import time_frame

# RFC 5322 §3.3: "-0000" is Universal Time stamped by a system that would not
# say where it was. `parsedate_to_datetime` returns it naive, exactly like a
# header with no zone at all, so it has to be told apart from the raw text.
_MINUS_ZERO = re.compile(r"-0000\s*(?:\([^)]*\)\s*)?$")


def _raw_header(msg: email.message.Message, name: str) -> str:
    """A header's text as it arrived, before the email package re-renders it.

    Reading a Date through ``policy.default`` turns a header with no zone, or
    with a zone name it does not know, into ``-0000`` - which means something
    else (Universal Time). Only the arriving text can tell the two apart. A
    message built in memory rather than parsed has no such text; "" then.
    """
    raw_items = getattr(msg, "raw_items", None)
    if raw_items is None:
        return ""
    for key, value in raw_items():
        # A parsed message keeps the source text as a plain str; a header set
        # in memory is a header object (a str subclass) already re-rendered.
        if key.lower() == name.lower() and type(value) is str:
            return value.strip()
    return ""


# A byte the parser could not decode survives in the raw text as a lone
# surrogate (``surrogateescape``): U+DC80 to U+DCFF stand for bytes 0x80-0xFF.
_ESCAPED_BYTE = re.compile("[\udc80-\udcff]")


def _undeclared_8bit(raw: str) -> str | None:
    """Raw header text whose 8-bit bytes no charset declared, decoded; None if it has none.

    UTF-8 when the bytes are valid UTF-8, else cp1252, which reads latin-1's
    letters and the curly quotes and euro sign latin-1 lacks, else latin-1,
    which cannot fail. Folding line breaks are removed, as unfolding does.
    """
    if not _ESCAPED_BYTE.search(raw):
        return None
    try:
        data = raw.encode("utf-8", errors="surrogateescape")
    except UnicodeEncodeError:
        return None
    for charset in ("utf-8", "cp1252", "latin-1"):
        try:
            text = data.decode(charset)
            break
        except UnicodeDecodeError:
            continue
    return re.sub(r"\r?\n(?=[ \t])", "", text).strip()


# A trailing ".ext" is only treated as a file extension when it looks like one.
# This keeps subjects such as "budget v1.2 final" from having "_final" mistaken
# for an extension while still protecting real suffixes like ".pdf"/".tar.gz".
_EXTENSION_PATTERN = re.compile(r"\.[A-Za-z0-9]{1,8}$")

# Characters that are illegal or hostile in a path component. Note that "/"
# and "\" are removed rather than replaced, so a payload named
# "../../etc/passwd" collapses to "....etcpasswd" - a plain, harmless name.
_ILLEGAL_CHARS = re.compile(r'[\\/*?:"<>|\x00-\x1f]')

# Stem given to an attachment whose name is nothing but an extension (".pdf"),
# so that stripping the leading dot cannot cost it its suffix.
EXTENSION_ONLY_STEM = "attachment"


def normalise_filename(name: str) -> str:
    """One canonical Unicode spelling for a filename: NFC.

    ``Café.pdf`` has two byte sequences - one precomposed (NFC), one with a
    combining acute (NFD) - and both name the same file on APFS, which is why
    the *writes* here were never at risk. What breaks is *lookup*: a manifest
    keyed one way is checked against a ``path.name`` from ``iterdir`` spelled
    the other, the strings differ, and the record silently does not apply
    ([bug 64](../../../docs/bugs/extraction.md)). Normalising at the filename
    boundary makes the two comparable.

    Deliberately not a casefold. ``Rechnung`` and ``rechnung`` stay distinct
    strings: on a case-insensitive volume ``unique_path`` then suffixes ``_2``,
    which is the conservative outcome. Nothing already on disk is renamed.
    """
    return unicodedata.normalize("NFC", name or "")


class EmailTools:
    """Utility functions for decoding headers, sanitizing paths, and parsing email dates."""

    # Folder names need *something* when a message carries no Subject; no other
    # header does, so the placeholder belongs to that call site alone.
    MISSING_SUBJECT = "No_Subject"

    @staticmethod
    def decode_header_str(header_value: str | None, default: str = "") -> str:
        """Decode encoded MIME email headers (e.g., UTF-8 / Subject lines).

        An absent header decodes to ``default``, which is empty by default: a
        subject-shaped placeholder returned for every header turned each missing
        ``Cc`` into a recipient literally named ``No_Subject``. Callers that
        need a placeholder pass their own.
        """
        if not header_value:
            return default
        try:
            decoded_fragments = decode_header(header_value)
        except Exception:
            return str(header_value)
        result = []
        for bytes_or_str, encoding in decoded_fragments:
            if isinstance(bytes_or_str, bytes):
                # Dropping what does not decode is kept on purpose (bug 102,
                # closed by decision): this also decodes the Message-ID behind
                # the `mid:` identity and the forwarded headers in the content
                # digest, so a change here re-identifies exported messages.
                # The Subject is read from its raw bytes by `decode_subject`.
                try:
                    result.append(
                        bytes_or_str.decode(encoding or "utf-8", errors="ignore")
                    )
                except LookupError:
                    # Bogus charset label in the header - fall back rather than raise.
                    result.append(bytes_or_str.decode("utf-8", errors="ignore"))
            else:
                result.append(str(bytes_or_str))
        return "".join(result)

    @staticmethod
    def decode_subject(msg: email.message.Message, default: str = "") -> str:
        """A message's Subject as the sender wrote it, undeclared 8-bit bytes included.

        A Subject sent as raw latin-1, with no encoded word to say so, reached
        ``decode_header_str`` already broken: the parser turns each byte it
        cannot read into U+FFFD (``policy.default``) or drops it (``compat32``),
        and ``Kündigung`` became ``K�ndigung`` (review
        [RC24](../../../docs/AUDIT-2026-09-28.md#rc24)). This reads the arriving
        bytes instead. It is for the folder name and the stored subject only:
        ``decode_header_str`` also decodes the Message-ID behind the ``mid:``
        identity and the forwarded headers inside the content digest, so
        changing what it returns would give exported messages a new identity.
        """
        decoded = _undeclared_8bit(_raw_header(msg, "Subject"))
        if decoded is not None:
            return decoded or default
        return EmailTools.decode_header_str(msg.get("Subject"), default=default)

    @staticmethod
    def sanitize_filename(
        name: str, max_length: int = 50, keep_extension: bool = True
    ) -> str:
        """Sanitize a string into a single safe path component.

        The result can never contain a path separator, and can never be
        "." or ".." - so it always stays inside the directory it is joined
        to. When the name has to be truncated the extension is preserved
        (the downstream converter dispatches on the file suffix).

        The result is NFC (see ``normalise_filename``), normalised *before* the
        length check so a decomposed umlaut is not charged two characters for
        one letter.
        """
        clean = _ILLEGAL_CHARS.sub("", name or "")
        clean = re.sub(r"\s+", "_", clean).strip("_")
        # Leading dots would produce hidden files or "."/".." traversal.
        stripped = clean.lstrip(". ").rstrip(" .")

        # Stripping those dots can eat the very thing that makes the name an
        # extension: ".pdf" becomes the extensionless "pdf", and since
        # find_convertible_attachments dispatches on Path.suffix, the file is
        # then never handed to any extractor - a silent skip, not an error.
        # Give it a stem instead of letting it lose its suffix.
        if (
            clean.startswith(".")
            and "." not in stripped
            and _EXTENSION_PATTERN.fullmatch(f".{stripped}")
        ):
            stripped = f"{EXTENSION_ONLY_STEM}.{stripped}"

        clean = normalise_filename(stripped)
        if not clean:
            return "Untitled"
        if len(clean) <= max_length:
            return clean

        if keep_extension:
            match = _EXTENSION_PATTERN.search(clean)
            if match:
                extension = match.group(0)
                stem = clean[: match.start()]
                budget = max_length - len(extension)
                if budget >= 1:
                    return stem[:budget] + extension

        return clean[:max_length]

    @staticmethod
    def parse_header_date(
        msg: email.message.Message, zone: tzinfo | str
    ) -> datetime | None:
        """The Date header as an aware moment keeping the sender's own offset, or None.

        ``+0100`` stays ``+01:00``: which clock the sender stamped the message
        with is part of what it says, and the owner settled that it is kept
        (DECISIONS #32). It used to be converted to the exporting machine's
        local time and stripped, so one archive filed differently on two
        machines. ``-0000`` is Universal Time (RFC 5322 §3.3). A header with no
        zone, or a zone name the parser does not know, is read in ``zone``, the
        archive's declared zone - the same rule every offset-less source follows.
        """
        date_header = msg.get("Date")
        if not date_header:
            return None
        raw = _raw_header(msg, "Date") or str(date_header)
        try:
            parsed = parsedate_to_datetime(raw)
        except Exception:
            return None
        if parsed is None:
            return None
        if parsed.tzinfo is not None:
            return parsed
        if _MINUS_ZERO.search(raw.strip()):
            return parsed.replace(tzinfo=timezone.utc)
        return time_frame.read_in(parsed, zone)

    @staticmethod
    def parse_email_date(
        msg: email.message.Message,
        zone: tzinfo | str,
        default: datetime | None = None,
    ) -> datetime:
        """The message date, falling back to ``default`` when there is none; aware.

        The fallback is explicit and injectable so exports are reproducible;
        when ``default`` is None this instant is used, which makes the export
        non-deterministic - callers that care should pass a value and record
        that the date was synthesised (see ``imap.process_single_email``). A
        naive ``default`` is read in ``zone``.
        """
        parsed = EmailTools.parse_header_date(msg, zone)
        if parsed is not None:
            return parsed
        if default is not None:
            return time_frame.read_in(default, zone)
        return time_frame.now(zone)

    @staticmethod
    def unique_path(target_dir: Path, filename: str) -> Path:
        """Return a path inside target_dir that does not collide with an existing file.

        ``report.pdf`` becomes ``report_2.pdf``, ``report_3.pdf``, ... The
        extension is preserved so downstream suffix dispatch keeps working.

        The name is NFC-normalised first, so the path returned for a decomposed
        name is the one a later lookup will be spelled with - and so a volume
        that does *not* fold the two spellings cannot end up with two visually
        identical files.
        """
        filename = normalise_filename(filename)
        candidate = target_dir / filename
        if not candidate.exists():
            return candidate

        match = _EXTENSION_PATTERN.search(filename)
        if match:
            stem, extension = filename[: match.start()], match.group(0)
        else:
            stem, extension = filename, ""

        counter = 2
        while True:
            candidate = target_dir / f"{stem}_{counter}{extension}"
            if not candidate.exists():
                return candidate
            counter += 1
