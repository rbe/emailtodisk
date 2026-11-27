"""Attachment extraction and writing from MIME messages.

Traversal guards and generated names for parts that declare themselves
attachments but carry no filename. The path-traversal defence is independent
of ``EmailTools.sanitize_filename`` - if that ever stops stripping separators,
this refuses to write rather than trusting it.

A file name is limited in *bytes*, not characters. ``sanitize_filename`` caps
at 100 characters, which is 300 bytes of CJK, and ext4, APFS and NTFS all
refuse a component over 255 bytes with ``OSError``. That one exception used to
leave the message unexported on every run, so every name written here goes
through ``cap_filename_bytes`` last - including the ``_2``, ``_3`` collision
suffixes, which are the one thing that can push a name back over the limit.

Two rules decide the name a part is stored under. One that the pipeline itself
writes into a unit (``analysis.json``, ``unit_metadata.json``, ...), or that
``convert`` would write beside another file (``scan.pdf.md``), is stored as
``imported_<name>`` (``clear_of_pipeline_names``, which ``import-files`` and
``import-url`` follow too). And a re-export into the folder it wrote last time
reuses a file already holding the part's bytes rather than adding a suffixed
copy.
"""

from __future__ import annotations

import mimetypes
from collections.abc import Iterator
from email.message import Message
from functools import lru_cache
from pathlib import Path

from email_to_disk.archive.email_tools import _EXTENSION_PATTERN, EmailTools
from email_to_disk.archive.units import PIPELINE_OUTPUT_NAMES

#: The longest single path component, in bytes of UTF-8. The strictest common
#: volume decides: a name that fits here fits on the others.
MAX_FILENAME_BYTES = 255

# Compared without case: APFS and NTFS are case-insensitive as installed, and
# there ``Analysis.json`` and ``analysis.json`` are one file.
_RESERVED_NAMES = frozenset(name.casefold() for name in PIPELINE_OUTPUT_NAMES)


def is_attachment_part(part: Message) -> bool:
    """Whether ``part`` is written to disk as a file of its own.

    A named part or one marked ``attachment`` always is. One that says neither
    is a file when it is not a body a reader sees: anything but ``text/plain``
    and ``text/html``. Only an *inline* non-text part used to count, so a
    scanner's PDF sent with neither header, an image in ``multipart/related``
    or a ``text/calendar`` invite was neither body nor attachment and vanished
    at export (review [RC8](../../../docs/AUDIT-2026-09-28.md#rc8)). A
    forwarded message is read into the body (``mime.collect_body``) and is a
    file only when inline or named, as before.
    """
    disposition = (part.get_content_disposition() or "").lower()
    if disposition == "attachment" or part.get_filename():
        return True
    maintype = part.get_content_maintype()
    if maintype == "multipart":
        return False
    if maintype == "message":
        return disposition == "inline"
    return part.get_content_type() not in ("text/plain", "text/html")


def attachment_parts(msg: Message) -> list[Message]:
    return [
        part
        for part in msg.walk()
        if part.get_content_maintype() != "multipart" and is_attachment_part(part)
    ]


#: The extension of a part with no file name, for the types that the standard
#: library's own table names wrongly or not at all. Each type that `convert`
#: reads is here, so such a part is converted on every machine. The values are
#: the ones of the Debian package `media-types`.
_EXTENSIONS = {
    "text/calendar": ".ics",
    "text/vcard": ".vcf",
    "application/rtf": ".rtf",
    "application/pkcs7-signature": ".p7s",
    "application/pkcs7-mime": ".p7m",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/vnd.oasis.opendocument.spreadsheet": ".ods",
    "application/vnd.oasis.opendocument.presentation": ".odp",
    "audio/ogg": ".oga",
    "audio/opus": ".opus",
    "audio/flac": ".flac",
    "audio/amr": ".amr",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
}

#: The standard library's own table, without the mime table of the machine:
#: `mimetypes.guess_extension` reads `/etc/mime.types` where it exists, so the
#: same message got another file name on a machine without that file.
_BUILT_IN_TYPES = mimetypes.MimeTypes(filenames=())


def extension_for(content_type: str) -> str:
    """The extension of a part with no file name: the same on every machine, ``.bin`` when unknown."""
    return (
        _EXTENSIONS.get(content_type)
        or _BUILT_IN_TYPES.guess_extension(content_type)
        or ".bin"
    )


def _generated_attachment_name(part: Message, index: int) -> str:
    """Name a part that declares itself an attachment but carries no filename."""
    return f"attachment_{index}{extension_for(part.get_content_type())}"


@lru_cache(maxsize=1)
def _convertible_suffixes() -> frozenset[str]:
    # Imported here: the registry pulls in every converter, which acquisition
    # needs only for this one question.
    from email_to_disk.convert.registry import default_registry

    return default_registry().suffixes()


def is_sidecar_shaped(name: str) -> bool:
    """Whether ``name`` is the one ``convert`` writes beside a file: ``scan.pdf`` -> ``scan.pdf.md``.

    Without case, like the reserved names, and whether or not that file is
    in the unit: a part written before its sibling cannot know.
    """
    if not name.lower().endswith(".md"):
        return False
    return Path(name[: -len(".md")]).suffix.lower() in _convertible_suffixes()


def clear_of_pipeline_names(name: str) -> str:
    """``name``, or ``imported_<name>`` when the pipeline may write a file of that name.

    Two kinds. A name the pipeline writes into every unit (``analysis.json``),
    compared without case because APFS and NTFS are case-insensitive as
    installed. A collision suffix is no defence there: it resolves a clash with
    a file already on disk, and ``unit_metadata.json`` and ``analysis.json``
    are written *after* the attachments, over them (review
    [RC13](../../../docs/AUDIT-2026-09-28.md#rc13)). And a name ``convert``
    writes beside a file (``is_sidecar_shaped``): recorded as a document, it
    stopped that file being converted at all, so its text never reached the
    model; unrecorded, it was taken for that text.

    The one rule for all three importers: mail here, ``import-files``
    (``importer._safe_name``) and ``import-url`` (``import_url.filename_for``).
    """
    if name.casefold() in _RESERVED_NAMES or is_sidecar_shaped(name):
        return f"imported_{name}"
    return name


def _split_extension(name: str) -> tuple[str, str]:
    """``(stem, extension)``, with the extension defined as ``sanitize_filename`` does."""
    match = _EXTENSION_PATTERN.search(name)
    if match:
        return name[: match.start()], match.group(0)
    return name, ""


def _utf8(text: str) -> bytes:
    # "surrogatepass": a lone surrogate in a decoded header would otherwise make
    # measuring the name raise, which is the failure this module exists to avoid.
    # It counts three bytes, so the length is over- and never under-estimated.
    return text.encode("utf-8", errors="surrogatepass")


def _truncate_utf8(text: str, max_bytes: int) -> str:
    """The longest prefix of ``text`` that fits in ``max_bytes``, cut between characters."""
    encoded = _utf8(text)
    if len(encoded) <= max_bytes:
        return text
    cut = max(max_bytes, 0)
    # The first byte dropped being a continuation byte (10xxxxxx) means the cut
    # is inside a character; back up to the start of it.
    while cut > 0 and encoded[cut] & 0xC0 == 0x80:
        cut -= 1
    return encoded[:cut].decode("utf-8", errors="surrogatepass")


def cap_filename_bytes(name: str, max_bytes: int = MAX_FILENAME_BYTES) -> str:
    """``name`` cut to ``max_bytes`` of UTF-8: the stem shortens, the extension stays.

    The extension is kept because the converters dispatch on the suffix; a
    truncated ``.pd`` would be silently skipped rather than converted.
    """
    if len(_utf8(name)) <= max_bytes:
        return name
    stem, extension = _split_extension(name)
    budget = max_bytes - len(_utf8(extension))
    if budget < 1:  # an extension that alone fills the limit: cut the name as a whole
        return _truncate_utf8(name, max_bytes)
    return _truncate_utf8(stem, budget) + extension


def _holds(path: Path, payload: bytes) -> bool:
    return (
        path.is_file()
        and path.stat().st_size == len(payload)
        and path.read_bytes() == payload
    )


def _destination(target_dir: Path, name: str, payload: bytes) -> tuple[Path, bool]:
    """Where ``payload`` goes in ``target_dir``, and whether a file there already holds it.

    Walks ``name``, ``stem_2.ext``, ``stem_3.ext`` ... to the first free name.
    A file on the way holding exactly these bytes is this attachment, written
    by an earlier export into the same folder (``--full``, or a message fetched
    again into its own folder), and is reused. Comparing with ``name`` alone
    was not enough. The second of two different ``scan.pdf`` parts lives at
    ``scan_2.pdf``, so every re-export gave it another ``scan_N.pdf`` (review
    [RC15](../../../docs/AUDIT-2026-09-28.md#rc15)).

    ``EmailTools.unique_path`` appends ``_2`` to the whole name, which is enough
    to push one that sits at the limit over it. The suffix has to be paid for
    out of the stem, so the stem is re-cut for every candidate.
    """
    for candidate_name in collision_candidates(name):
        candidate = target_dir / candidate_name
        if not candidate.exists():
            return candidate, False
        if _holds(candidate, payload):
            return candidate, True
    raise AssertionError("collision_candidates never ends")  # pragma: no cover


def collision_candidates(name: str) -> Iterator[str]:
    """``name``, ``stem_2.ext``, ``stem_3.ext`` ...: the names a clash is resolved through.

    One order for every importer that walks it: ``_destination`` here, and
    ``import-chat``'s media copy, which compares files rather than payloads.
    Endless; the caller stops at the first free name.
    """
    yield name
    stem, extension = _split_extension(name)
    counter = 1
    while True:
        counter += 1
        tail = f"_{counter}{extension}"
        room = MAX_FILENAME_BYTES - len(_utf8(tail))
        yield _truncate_utf8(stem, room) + tail


def attachment_payload(part: Message) -> bytes | None:
    """The bytes stored for ``part``; None when it has none that can be decoded.

    One rule for what is written and what ``imap.attachments_digest`` hashes,
    so the digest describes the files that are actually in the folder.
    """
    payload = part.get_payload(decode=True)
    if payload is None and part.get_content_maintype() == "message":
        inner = part.get_payload()
        if isinstance(inner, list) and inner:
            payload = inner[0].as_bytes()
    return payload


def write_attachment(part: Message, target_dir: Path, index: int) -> str | None:
    payload = attachment_payload(part)
    # A zero-byte attachment is still an attachment: write the empty file so it
    # is visible on disk rather than vanishing. Only an undecodable part (None)
    # is skipped.
    if payload is None:
        return None

    raw_name = part.get_filename()
    if raw_name:
        name = EmailTools.sanitize_filename(
            EmailTools.decode_header_str(raw_name), max_length=100
        )
    else:
        name = _generated_attachment_name(part, index)
    as_named = cap_filename_bytes(name)
    name = cap_filename_bytes(clear_of_pipeline_names(name))

    if (
        name != as_named
        and is_sidecar_shaped(as_named)
        and _holds(target_dir / as_named, payload)
    ):
        # An export before the sidecar rule wrote this part under its own name.
        # A second copy as `imported_<name>` would leave that one unrecorded
        # beside its namesake, where convert takes it for that file's text.
        destination, already_there = target_dir / as_named, True
    else:
        destination, already_there = _destination(target_dir, name, payload)

    # Defence in depth: sanitize_filename already strips separators and leading
    # dots, so a "../../etc/passwd" payload cannot escape - refuse to write if
    # that ever stops holding rather than trusting it.
    if destination.resolve().parent != target_dir.resolve():
        print(f"WARNING: refusing to write attachment outside its folder: {raw_name!r}")
        return None

    if not already_there:
        destination.write_bytes(payload)
    return destination.name
