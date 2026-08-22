"""Attachment extraction and writing from MIME messages.

Traversal guards and generated names for parts that declare themselves
attachments but carry no filename. The path-traversal defence is independent
of ``EmailTools.sanitize_filename`` - if that ever stops stripping separators,
this refuses to write rather than trusting it.
"""

from __future__ import annotations

import mimetypes
from email.message import Message
from pathlib import Path

from email_to_disk.archive.email_tools import EmailTools


def is_attachment_part(part: Message) -> bool:
    disposition = (part.get_content_disposition() or "").lower()
    if disposition == "attachment":
        return True
    if part.get_filename():
        return True
    return disposition == "inline" and part.get_content_maintype() != "text"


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

    # A re-export (--full) writes into the same folder, so an identical file
    # already sitting there is this same attachment - overwrite it instead of
    # letting the collision suffix pile up name_2, name_3, ... on every run.
    existing = target_dir / name
    if existing.is_file() and existing.stat().st_size == len(payload) and existing.read_bytes() == payload:
        return existing.name

    destination = EmailTools.unique_path(target_dir, name)

    # Defence in depth: sanitize_filename already strips separators and leading
    # dots, so a "../../etc/passwd" payload cannot escape - refuse to write if
    # that ever stops holding rather than trusting it.
    if destination.resolve().parent != target_dir.resolve():
        print(f"WARNING: refusing to write attachment outside its folder: {raw_name!r}")
        return None

    destination.write_bytes(payload)
    return destination.name
