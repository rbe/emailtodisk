from datetime import datetime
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
                try:
                    result.append(bytes_or_str.decode(encoding or "utf-8", errors="ignore"))
                except LookupError:
                    # Bogus charset label in the header - fall back rather than raise.
                    result.append(bytes_or_str.decode("utf-8", errors="ignore"))
            else:
                result.append(str(bytes_or_str))
        return "".join(result)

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
    def normalize_datetime(value: datetime) -> datetime:
        """Normalise to the project-wide convention: naive datetimes in local time.

        ``parsedate_to_datetime`` returns an aware datetime for headers that
        carry a numeric timezone and a naive one for those that do not (e.g.
        the ``-0000`` "no timezone information" form). Mixing the two raises
        ``TypeError`` on comparison and makes sorting exports impossible, so
        every datetime leaving this module is naive local time: aware values
        are converted with ``astimezone()`` and then stripped of their tzinfo;
        already-naive values are assumed to be local and returned unchanged.
        """
        if value.tzinfo is None:
            return value
        return value.astimezone().replace(tzinfo=None)

    @staticmethod
    def parse_header_date(msg: email.message.Message) -> datetime | None:
        """Parse the Date header, normalised to naive local time, or None."""
        date_header = msg.get("Date")
        if not date_header:
            return None
        try:
            parsed = parsedate_to_datetime(date_header)
        except Exception:
            return None
        if parsed is None:
            return None
        return EmailTools.normalize_datetime(parsed)

    @staticmethod
    def parse_email_date(
        msg: email.message.Message, default: datetime | None = None
    ) -> datetime:
        """Extract the message date, falling back to ``default`` when unparseable.

        The fallback is explicit and injectable so exports are reproducible;
        when ``default`` is None the current local time is used, which makes
        the export non-deterministic - callers that care should pass a value
        and record that the date was synthesised (see
        ``mail_exporter.process_single_email``).

        Returns a naive local datetime (see ``normalize_datetime``).
        """
        parsed = EmailTools.parse_header_date(msg)
        if parsed is not None:
            return parsed
        return EmailTools.normalize_datetime(default if default is not None else datetime.now())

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
