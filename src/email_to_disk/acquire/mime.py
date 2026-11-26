"""MIME body extraction, charset decode, and threading-header parsing.

Everything that reads the structure of a parsed ``email.message.Message``
and decides what goes into ``message_body.txt`` lives here. The attachment
half lives in ``attachments.py``; the IMAP half in ``imap.py``.

Nothing here opens a connection or imports ``imaplib``: ``threads`` and
``dedupe`` read mail already on disk and import from this module, not from
the ``mail_exporter`` facade (audit L9).

``MimeBody`` (formerly ``ExtractionResult``) carries the four facts the
exporter records about a single extraction: attachment list, HTML flags,
and body character count.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from email.message import Message
from pathlib import Path

import email
import email.policy

from email_to_disk.acquire.attachments import (
    attachment_parts,
    attachment_payload,
    is_attachment_part,
    write_attachment,
)
from email_to_disk.archive.body_outcome import BodyOutcome, classify_body
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.archive.html_text import html_to_text
from email_to_disk.archive.identity import digest_attachments
from email_to_disk.archive.storage import BODY_FILENAME

# Every message is parsed with this policy, never the ``email`` package's
# default (Compat32). The difference that matters is RFC 2231 parameter
# handling: a filename sent as raw 8-bit bytes - common from older and
# misconfigured clients - reaches Compat32 already mangled to U+FFFD, and
# U+FFFD is lossy, so by the time ``get_filename()`` returns there is nothing
# left to repair. ``policy.default`` decodes those bytes and returns the real
# name, which is what ``SourceRef.file`` ends up citing.
#
# Verified not to be a stricter-parser trade: neither policy raises on any of
# the malformed shapes this pipeline must survive (no headers, unterminated
# boundary, unknown charset, null bytes, empty input), and subjects, dates,
# addresses and decoded payloads come back identical under both.
MESSAGE_POLICY = email.policy.default

# Matches one RFC 5322 angle-bracket-delimited identifier, e.g. "<abc@host>".
_MESSAGE_ID_TOKEN = re.compile(r"<([^<>]+)>")

# Charset labels that mail routinely gets wrong: us-ascii (the RFC default, so
# it is often just never set correctly) and the single-byte legacy sets, which
# clients keep declaring long after they switched their output to UTF-8.
_UNRELIABLE_CHARSET = re.compile(
    r"(us[-_]?ascii|ansi_x3\.4-1968|iso[-_]?8859-\d+|latin[-_]?\d+|(windows|cp)[-_]?125\d)$",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------
# MimeBody (the extraction record for one message)
# --------------------------------------------------------------------------


@dataclass
class MimeBody:
    """What a single MIME extraction produced.

    Renamed from ``ExtractionResult`` to kill the homonym with the LLM chunk
    record in ``analyzers/structured.py``.
    """

    attachments: list[str] = field(default_factory=list)
    has_html_body: bool = False
    body_from_html: bool = False
    body_chars: int = 0

    @property
    def body_outcome(self) -> BodyOutcome:
        """What this extraction produced - see ``body_outcome.classify_body``.

        Derived rather than stored, so it cannot disagree with the four fields
        it is a reading of.
        """
        return classify_body(
            body_chars=self.body_chars,
            has_html_body=self.has_html_body,
            body_from_html=self.body_from_html,
            attachment_count=len(self.attachments),
        )


# --------------------------------------------------------------------------
# Charset decode
# --------------------------------------------------------------------------


def _decode_candidates(declared: str) -> list[tuple[str, str]]:
    """(charset, error handler) pairs to try, in order, for a declared charset.

    Every candidate is tried *strictly* first. The old ladder decoded with
    ``errors="ignore"`` straight away, so the first charset always "succeeded"
    - a body labelled us-ascii that actually carried UTF-8 simply lost every
    accented character and currency symbol, silently and unrecoverably.

    UTF-8 goes first whenever the declared label is one of the charsets real
    mail lies about (us-ascii and the single-byte legacy sets): UTF-8 is
    self-validating, so bytes that decode cleanly as UTF-8 essentially never
    were anything else. Multi-byte labels are trusted first instead, because
    their byte stream can look like valid UTF-8 by accident.
    """
    candidates: list[tuple[str, str]] = []
    trust_declared_first = bool(declared) and not _UNRELIABLE_CHARSET.match(declared)
    if declared and trust_declared_first:
        candidates.append((declared, "strict"))
    candidates.append(("utf-8", "strict"))
    if declared and not trust_declared_first:
        candidates.append((declared, "strict"))
    if declared:
        # The label may still be right about a payload with a few bad bytes;
        # "replace" keeps the rest of the text instead of deleting it.
        candidates.append((declared, "replace"))
    # latin-1 maps every byte, so the ladder always terminates.
    candidates.append(("latin-1", "strict"))
    return candidates


def decode_part_text(part: Message) -> str:
    """Decode a text part, tolerating bogus and dishonest charset labels."""
    payload = part.get_payload(decode=True)
    if not payload:
        return ""
    declared = (part.get_content_charset() or "").strip()
    for charset, errors in _decode_candidates(declared):
        try:
            return _strip_bom(payload.decode(charset, errors=errors))
        except (LookupError, UnicodeDecodeError, ValueError):
            continue
    return _strip_bom(payload.decode("utf-8", errors="replace"))


def _strip_bom(text: str) -> str:
    """Drop a leading byte-order mark, which is encoding noise, not content."""
    return text[1:] if text.startswith("\ufeff") else text


# --------------------------------------------------------------------------
# Forwarded messages
# --------------------------------------------------------------------------


FORWARDED_OPENING = "--- Forwarded message ---"
FORWARDED_CLOSING = "--- End of forwarded message ---"
_FORWARDED_HEADERS = ("From", "To", "Cc", "Date", "Subject")


def sub_message(part: Message) -> Message | None:
    """The message carried inside a ``message/rfc822`` part, if there is one."""
    payload = part.get_payload()
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, Message):
                return item
    return None


def forwarded_text(part: Message) -> str:
    """Render a ``message/rfc822`` part as plain text, headers included.

    Forwarded mail is often where the substance is - "Fwd: contract" says
    nothing by itself - and its body used to reach disk only inside
    ``email.eml``, which no later stage parses. It is inlined into
    ``message_body.txt`` behind a delimiter rather than written as a file of its
    own so the message stays one readable narrative for the analysis stage, and
    so the forwarded headers (otherwise lost completely) travel with the text
    they belong to. The forwarded message's own attachments are written to disk
    separately, as ordinary attachments.
    """
    inner = sub_message(part)
    if inner is None:
        return ""

    plain, html = collect_body(inner)
    body = plain.strip() or html_to_text(html).strip()

    lines = [FORWARDED_OPENING]
    for header in _FORWARDED_HEADERS:
        value = EmailTools.decode_header_str(inner.get(header)).strip()
        if value:
            lines.append(f"{header}: {value}")
    if body:
        lines.extend(("", body))
    lines.append(FORWARDED_CLOSING)
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Body collection
# --------------------------------------------------------------------------


def collect_body(part: Message) -> tuple[str, str]:
    """Return (plain_text, html) for a MIME (sub)tree.

    multipart/alternative holds several renderings of the *same* content, so
    exactly one plain and one HTML representation is taken from such a group.
    Walking the whole tree and appending every text/plain part it meets is
    what made alternative bodies appear twice, concatenated.
    """
    if part.get_content_maintype() == "multipart":
        payload = part.get_payload()
        children = (
            [p for p in payload if isinstance(p, Message)]
            if isinstance(payload, list)
            else []
        )

        if part.get_content_subtype().lower() == "alternative":
            plain = html = ""
            for child in children:
                child_plain, child_html = collect_body(child)
                if child_plain.strip():
                    plain = child_plain
                if child_html.strip():
                    html = child_html
            return plain, html

        plain_parts: list[str] = []
        html_parts: list[str] = []
        for child in children:
            child_plain, child_html = collect_body(child)
            if child_plain.strip():
                plain_parts.append(child_plain)
            if child_html.strip():
                html_parts.append(child_html)
        return "\n\n".join(plain_parts), "\n".join(html_parts)

    # Checked before the attachment test on purpose: a forwarded message is
    # carried both with and without a filename, and its content has to be
    # readable either way. The part is still written as a .eml when it names
    # itself one - see write_attachment.
    if part.get_content_type() == "message/rfc822":
        return forwarded_text(part), ""

    if is_attachment_part(part):
        return "", ""

    content_type = part.get_content_type()
    if content_type == "text/plain":
        return decode_part_text(part), ""
    if content_type == "text/html":
        return "", decode_part_text(part)
    return "", ""


# A text/plain part that only says "view this in an HTML reader" is always
# short; a real body that the sender bothered to write twice is not.
_PLACEHOLDER_BODY_LIMIT = 400

# Below this share of its words appearing in the HTML rendering, the plain part
# is not the same content rendered differently - it is something else.
_SAME_CONTENT_OVERLAP = 0.6

_WORD_PATTERN = re.compile(r"\w+", re.UNICODE)


def _shared_word_fraction(text: str, other: str) -> float:
    """How much of ``text``'s vocabulary also occurs in ``other`` (0.0 - 1.0)."""
    words = set(_WORD_PATTERN.findall(text.lower()))
    if not words:
        return 0.0
    return len(words & set(_WORD_PATTERN.findall(other.lower()))) / len(words)


def prefer_html_rendering(plain: str, from_html: str) -> bool:
    """Whether the HTML rendering, not the text/plain part, is the real body.

    The two parts of a ``multipart/alternative`` are meant to be the same
    content twice, and when they are, the plain one wins - it needs no
    conversion. The check is therefore whether the plain part actually *is* that
    same content: a mailer that emits a placeholder ("please view this in an
    HTML-capable mail reader") shares no vocabulary with the message it stands
    in for, and used to win outright, keeping the real content out of every
    later stage. Length alone cannot tell the two apart - a placeholder
    sentence is easily longer than a short offer - so the words decide, with
    length only breaking the case where the HTML carries substantially more.
    """
    if not from_html:
        return False
    if not plain:
        return True
    if len(from_html) > len(plain) * 1.5:
        return True
    return (
        len(plain) < _PLACEHOLDER_BODY_LIMIT
        and _shared_word_fraction(plain, from_html) < _SAME_CONTENT_OVERLAP
    )


def readable_body_text(msg: Message) -> str:
    """The body text a reader of this message would see, as a single string.

    The same choice ``extract_body_and_attachments`` makes when it decides what
    goes into ``message_body.txt``, hoisted out so identity and the content
    digest are taken from the body that is *kept* rather than from the part that
    is discarded. A multipart/alternative whose text/plain half is only "please
    view this in an HTML-capable mail reader" is the case that matters: two
    different mailings from one bulk sender share that placeholder, and with no
    usable Message-ID to tell them apart they used to share an identity and a
    digest too - so the second was written into the first one's folder and the
    first body was gone (identity.py: "over-merging destroys a message").
    """
    plain, html = collect_body(msg)
    if not html.strip():
        html = ""
    from_html = html_to_text(html).strip() if html else ""
    plain = plain.strip()
    return from_html if prefer_html_rendering(plain, from_html) else plain


def extract_body_and_attachments(
    msg: Message, target_dir: Path, archive_root: str | Path | None = None
) -> MimeBody:
    """Write the body and attachments into ``target_dir``.

    ``archive_root`` is only what the one warning below is relative to.
    """
    plain, html = collect_body(msg)
    if not html.strip():
        html = ""

    body = plain.strip()
    result = MimeBody(has_html_body=bool(html))

    from_html = html_to_text(html).strip() if html else ""
    if prefer_html_rendering(body, from_html):
        body = from_html
        # Only now: recording an HTML-derived body of length zero was how a
        # total conversion failure managed to look like a successful export.
        result.body_from_html = True

    if body:
        (target_dir / "message_body.txt").write_text(body, encoding="utf-8")
    elif result.has_html_body:
        where = (
            shown_path(target_dir, archive_root)
            if archive_root is not None
            else target_dir.name
        )
        print(
            "WARNING: message has an HTML body but no readable text could be "
            f"extracted from it - no {BODY_FILENAME} written in {where}."
        )
    if result.has_html_body:
        # Keep the original markup so nothing is lost by the text conversion.
        (target_dir / "message_body.html").write_text(html, encoding="utf-8")
    result.body_chars = len(body)

    for index, part in enumerate(attachment_parts(msg), start=1):
        written = write_attachment(part, target_dir, index)
        if written:
            result.attachments.append(written)

    return result


# --------------------------------------------------------------------------
# Threading headers (Message-ID / In-Reply-To / References)
# --------------------------------------------------------------------------
#
# RFC 5322 already encodes conversation structure for free: a reply carries
# its parent's identifier in In-Reply-To, and the whole ancestor chain in
# References. Capturing it turns a flat pile of exported messages into a
# graph, with zero inference and zero LLM cost - the headers just have to be
# read and normalised consistently.
#
# Normalisation decision: every identifier stored or compared here has its
# RFC 5322 angle brackets ("<...>") stripped. The brackets are header syntax,
# not part of the identifier, and stripping them once - in _strip_id_brackets
# - and never re-adding them means a stored message_id and an entry in some
# other message's references/in_reply_to compare equal with a plain string
# equality check. That is the only property that matters for these fields:
# they exist to be join keys.


def _strip_id_brackets(value: str) -> str:
    """Normalise one message identifier: trim whitespace, its "<" ">", and U+FFFD.

    A message identifier is opaque - its only job is to equal another one - so
    a replacement character in it carries no information and is dropped rather
    than kept. Undecodable bytes in a Message-ID are dropped by Compat32 and
    turned into U+FFFD by ``policy.default``; stripping them here means the id
    is the same either way, and that In-Reply-To and References are normalised
    identically to Message-ID, which is what makes threading match at all.

    This cannot merge two ids that were distinct in readable text: only the
    unreadable bytes go. Two ids differing *solely* in undecodable bytes do
    collapse together, but they collapsed under Compat32's dropping too.
    """
    return value.strip().strip("<>").replace("\ufffd", "").strip()


def parse_message_ids(header_value: str | None) -> list[str]:
    """Every identifier in a header value, normalised, in the order they appear.

    Handles the two shapes these headers take: References is a
    whitespace-separated, possibly line-folded, list, and a nominally
    single-valued In-Reply-To sometimes carries more than one identifier in
    real mail. Both are, once folding is undone, just "however many <id>
    tokens are in this header" - so one parser covers both, and the caller
    decides how many of the result to keep.

    ``EmailTools.decode_header_str`` absorbs header-level decode failures
    (bogus encodings, stray non-ASCII bytes) and returns a clean string
    rather than raising, which is what keeps a malformed header from
    aborting the export - see module docstring convention of degrade-and-
    continue. A missing header, or one that decodes to nothing usable,
    produces an empty list; no identifier is ever fabricated here.
    """
    decoded = EmailTools.decode_header_str(header_value)
    if not decoded:
        return []
    ids = [_strip_id_brackets(token) for token in _MESSAGE_ID_TOKEN.findall(decoded)]
    ids = [i for i in ids if i]
    if ids:
        return ids
    # Not spec-conformant (no angle brackets), but some servers/clients emit
    # bare identifiers. Recovering them is better than silently dropping the
    # header, so fall back to whitespace-splitting.
    return [i for i in (_strip_id_brackets(t) for t in decoded.split()) if i]


def parse_message_id(header_value: str | None) -> str:
    """The single identifier a Message-ID header carries, or "" when absent.

    Message-ID is defined as exactly one identifier. When a message violates
    that and carries more than one, only the first is kept - one canonical id
    is the whole point of this field. This never invents an id: a message
    with no Message-ID header stays "" all the way through export, on
    purpose (see ``ThreadingHeaders`` docstring).
    """
    ids = parse_message_ids(header_value)
    return ids[0] if ids else ""


@dataclass
class ThreadingHeaders:
    """RFC 5322 threading identifiers for one message, normalised.

    ``in_reply_to`` is a list even though the header is nominally
    single-valued: real mail sometimes carries several identifiers in it, and
    keeping all of them is safer than arbitrarily discarding data a future
    reader might need. ``references`` is a list because the header always is
    one; order is preserved and is meaningful - root first, immediate parent
    last, per RFC 5322 SS 3.6.4.

    All three fields default to "absent" (``""`` / ``[]``), which is the only
    value ever produced when a header is missing. A synthetic Message-ID is
    deliberately never fabricated here: content-addressed identity for
    messages that have none is a separate, later feature
    (docs/features/05-content-addressed-message-identity.md), and inventing
    one in this layer would collide with it.
    """

    message_id: str = ""
    in_reply_to: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)


def extract_threading_headers(msg: Message) -> ThreadingHeaders:
    """Read and normalise Message-ID/In-Reply-To/References from a parsed message.

    Never raises: a header so malformed that ``msg.get`` hands back something
    unparseable still degrades to an empty value via
    ``EmailTools.decode_header_str``, matching the rest of this module's
    convention that a bad header must not abort the export.
    """
    return ThreadingHeaders(
        message_id=parse_message_id(msg.get("Message-ID")),
        in_reply_to=parse_message_ids(msg.get("In-Reply-To")),
        references=parse_message_ids(msg.get("References")),
    )


# --------------------------------------------------------------------------
# Attachment identity (audit ACQ-3). Here rather than in ``imap.py`` so that
# ``dedupe``, which reads folders already on disk, does not load imaplib (L9).
# --------------------------------------------------------------------------


def attachments_digest(msg: Message) -> str:
    """``digest_attachments`` over the parts export writes as files (audit ACQ-3).

    The parts are ``attachment_parts``'s, so whatever lands on disk as a file
    counts, an inline image in ``multipart/related`` included: a logo swapped
    for another is a different file in the folder, and a folder holds one
    message's files. The name is the one the part declares, decoded but not
    sanitised, and "" for a part that declares none; generated names
    (``attachment_2.png``) are positional and would make the digest depend on
    part order. Bytes are the decoded payload, so a server re-wrapping base64
    on a second delivery changes nothing.
    """
    found: list[tuple[str, bytes]] = []
    for part in attachment_parts(msg):
        payload = attachment_payload(part)
        if payload is None:
            continue
        found.append((str(part.get_filename() or "").strip(), payload))
    return digest_attachments(found)


def folder_attachments_digest(folder: Path, stored: dict) -> str:
    """An exported folder's attachments digest; "" when it cannot be known.

    ``stored`` is the folder's metadata. Its ``attachments_digest`` wins; a
    folder exported before the field existed has none, and the digest is read
    from its ``email.eml`` instead - offline, one parse. That costs a genuine
    re-export nothing (the same bytes give the same digest) and is what stops
    an old folder's ``.eml`` being replaced by a message with other attachments.
    A missing or unparseable ``.eml`` gives "", and what "" means is the
    caller's decision: export reuses (``same_message``), ``dedupe`` refuses.
    """
    recorded = stored.get("attachments_digest") if isinstance(stored, dict) else None
    if recorded:
        return str(recorded)
    try:
        message = email.message_from_bytes(
            (folder / "email.eml").read_bytes(), policy=MESSAGE_POLICY
        )
        return attachments_digest(message)
    except Exception:  # unknown, never a failed export or a crash mid-report
        return ""
