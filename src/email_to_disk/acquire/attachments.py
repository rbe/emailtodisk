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
"""

from __future__ import annotations

import mimetypes
from email.message import Message
from pathlib import Path

from email_to_disk.archive.email_tools import _EXTENSION_PATTERN, EmailTools

#: The longest single path component, in bytes of UTF-8. The strictest common
#: volume decides: a name that fits here fits on the others.
MAX_FILENAME_BYTES = 255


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


def _generated_attachment_name(part: Message, index: int) -> str:
    """Name a part that declares itself an attachment but carries no filename."""
    extension = mimetypes.guess_extension(part.get_content_type()) or ".bin"
    return f"attachment_{index}{extension}"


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


def _unique_capped_path(target_dir: Path, name: str) -> Path:
    """A path in ``target_dir`` that does not collide, no name over the byte cap.

    ``EmailTools.unique_path`` appends ``_2`` to the whole name, which is enough
    to push one that sits at the limit over it. The suffix has to be paid for
    out of the stem, so the stem is re-cut for every candidate.
    """
    candidate = target_dir / name
    if not candidate.exists():
        return candidate
    stem, extension = _split_extension(name)
    counter = 2
    while True:
        tail = f"_{counter}{extension}"
        room = MAX_FILENAME_BYTES - len(_utf8(tail))
        candidate = target_dir / (_truncate_utf8(stem, room) + tail)
        if not candidate.exists():
            return candidate
        counter += 1


def write_attachment(part: Message, target_dir: Path, index: int) -> str | None:
    payload = part.get_payload(decode=True)
    if payload is None and part.get_content_maintype() == "message":
        inner = part.get_payload()
        if isinstance(inner, list) and inner:
            payload = inner[0].as_bytes()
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
    name = cap_filename_bytes(name)

    # A re-export (--full) writes into the same folder, so an identical file
    # already sitting there is this same attachment - overwrite it instead of
    # letting the collision suffix pile up name_2, name_3, ... on every run.
    existing = target_dir / name
    if existing.is_file() and existing.stat().st_size == len(payload) and existing.read_bytes() == payload:
        return existing.name

    destination = _unique_capped_path(target_dir, name)

    # Defence in depth: sanitize_filename already strips separators and leading
    # dots, so a "../../etc/passwd" payload cannot escape - refuse to write if
    # that ever stops holding rather than trusting it.
    if destination.resolve().parent != target_dir.resolve():
        print(f"WARNING: refusing to write attachment outside its folder: {raw_name!r}")
        return None

    destination.write_bytes(payload)
    return destination.name
