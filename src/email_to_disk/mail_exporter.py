"""Stage 1: export messages from an IMAP folder onto disk.

Everything here is UID-based. Message sequence numbers shift whenever a
message is expunged, so an export keyed on them cannot be resumed, cannot
be made incremental, and produces folder names whose id component means
nothing on the next run. UIDs are stable for the lifetime of a mailbox's
UIDVALIDITY, which is exactly the guarantee this stage needs.

Per-message output layout (unchanged from before, except that the trailing
id is now the UID):

    OUTPUT_DIR/YYYY-MM/<date>_<time>_<subject>_<uid>/
        email.eml
        message_body.txt
        message_body.html      (only when the message had an HTML part)
        export_metadata.json
        <attachments...>
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from email_to_disk import control
import email
from email.message import Message
import email.policy
import imaplib
import json
import mimetypes
from pathlib import Path
import re
import sys

from email_to_disk.body_outcome import ALARMING, BodyOutcome, classify_body, parse_outcome
from email_to_disk.email_tools import EmailTools
from email_to_disk.html_text import html_to_text
from email_to_disk.secrets import get_imap_password, migrate_plaintext_password
from email_to_disk.settings import DEFAULT_CONFIG_FILE, PipelineSettings, build_overrides
from email_to_disk.identity import digest_text, identity_for, same_message
from email_to_disk.storage import (
    BODY_FILENAME,
    EXPORT_STATE_SCHEMA_VERSION,
    UNIT_METADATA_FILENAME,
    UnitKind,
    ExportState,
    ArchiveStorage,
)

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

_UIDVALIDITY_PATTERN = re.compile(rb"UIDVALIDITY\s+(\d+)", re.IGNORECASE)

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
# Connection
# --------------------------------------------------------------------------


def quote_folder(folder: str) -> str:
    """Quote a mailbox name so folders with spaces and hierarchy separators work.

    Handles both "Sent Items" and hierarchical names such as
    "Tom-Fiete/Tiete_RA"; any quotes the user already put in config.json are
    stripped first so the name is not double-quoted.
    """
    name = folder.strip().strip("\"'")
    escaped = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def connect_and_select_folder(
    settings: PipelineSettings, account=None, folder: str | None = None
) -> imaplib.IMAP4:
    """Connect to one account and select one of its folders.

    ``account``/``folder`` default to the primary account's configured folder,
    which is every call site that existed before several of either did.
    """
    account = account if account is not None else settings.imap
    password = get_imap_password(account.username)

    if account.use_ssl:
        imap_class: type[imaplib.IMAP4] = imaplib.IMAP4_SSL
        port = account.port or imaplib.IMAP4_SSL_PORT
    else:
        imap_class = imaplib.IMAP4
        port = account.port or imaplib.IMAP4_PORT
        print(
            "WARNING: imap.use_ssl is disabled - the connection (including your "
            "password) is not encrypted."
        )

    mail = imap_class(account.server, port)
    mail.login(account.username, password)

    target_folder = (folder if folder is not None else account.folder).strip("\"'")
    status, _ = mail.select(quote_folder(target_folder))

    if status != "OK":
        print(
            f"ERROR: Could not select folder '{target_folder}' (Server returned:"
            f" {status})"
        )
        print("\nAvailable folders on your server:")
        _, folders = mail.list()
        if folders:
            for f in folders:
                print("  ", f.decode("utf-8", errors="ignore"))
        mail.logout()
        sys.exit(1)

    return mail


def read_uidvalidity(mail: imaplib.IMAP4, folder: str) -> int | None:
    """Read UIDVALIDITY for the selected folder, or None if the server withheld it.

    Prefers the untagged response left behind by SELECT (no extra round trip)
    and falls back to an explicit STATUS.
    """
    try:
        _, data = mail.response("UIDVALIDITY")
    except Exception:
        data = None
    value = _first_int(data)
    if value is not None:
        return value

    try:
        status, data = mail.status(quote_folder(folder), "(UIDVALIDITY)")
    except Exception:
        return None
    if status != "OK" or not data:
        return None
    for item in data:
        raw = item if isinstance(item, (bytes, bytearray)) else str(item).encode()
        match = _UIDVALIDITY_PATTERN.search(bytes(raw))
        if match:
            return int(match.group(1))
    return None


def _first_int(data: object) -> int | None:
    if not isinstance(data, (list, tuple)):
        return None
    for item in data:
        if item is None:
            continue
        raw = item if isinstance(item, (bytes, bytearray)) else str(item).encode()
        match = re.search(rb"\d+", bytes(raw))
        if match:
            return int(match.group(0))
    return None


# --------------------------------------------------------------------------
# UID search / fetch
# --------------------------------------------------------------------------


def search_uids(mail: imaplib.IMAP4, start_uid: int | None) -> list[int]:
    """Return the UIDs to consider, ascending.

    With ``start_uid`` set, the server is asked for ``UID <start>:*``. That
    idiom has a well-known trap: RFC 3501 requires the range to be non-empty,
    so a server returns the message with the *highest* UID even when that UID
    is below ``start`` - i.e. an unchanged mailbox reports its last message
    forever and it would be re-imported on every single run. The returned
    UIDs are therefore filtered client-side against ``start_uid``.
    """
    criterion = "ALL" if start_uid is None or start_uid <= 1 else f"UID {start_uid}:*"

    status, data = mail.uid("SEARCH", None, criterion)
    if status != "OK" or not data:
        return []

    uids: set[int] = set()
    for chunk in data:
        if chunk is None:
            continue
        raw = chunk if isinstance(chunk, (bytes, bytearray)) else str(chunk).encode()
        for token in bytes(raw).split():
            try:
                uids.add(int(token))
            except ValueError:
                continue

    if start_uid is not None:
        uids = {uid for uid in uids if uid >= start_uid}
    return sorted(uids)


def fetch_raw_email_bytes(mail: imaplib.IMAP4, uid: int) -> bytes | None:
    """Fetch one message by UID without setting the \\Seen flag.

    BODY.PEEK[] is the only form used against a healthy server. The
    non-peeking BODY[] fallback exists purely for servers that reject PEEK,
    and it *does* mark the user's mail as read - hence the loud warning.
    """
    for command, marks_read in (("(BODY.PEEK[])", False), ("(BODY[])", True)):
        if marks_read:
            print(
                f"WARNING: server rejected BODY.PEEK[] for UID {uid}; retrying with "
                "BODY[], WHICH MARKS THE MESSAGE AS READ on the server."
            )
        try:
            status, data = mail.uid("FETCH", str(uid), command)
        except Exception as e:
            print(f"Error fetching UID {uid}: {e}")
            return None
        if status == "OK" and data:
            for response_part in data:
                if isinstance(response_part, tuple) and len(response_part) > 1:
                    if isinstance(response_part[1], (bytes, bytearray)):
                        return bytes(response_part[1])
    return None


# --------------------------------------------------------------------------
# Body / attachment extraction
# --------------------------------------------------------------------------


@dataclass
class ExtractionResult:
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
            # LookupError: invented charset name. UnicodeDecodeError: the label
            # is real but the bytes are not what it claims.
            continue
    return _strip_bom(payload.decode("utf-8", errors="replace"))


def _strip_bom(text: str) -> str:
    """Drop a leading byte-order mark, which is encoding noise, not content."""
    return text[1:] if text.startswith("\ufeff") else text


def is_attachment_part(part: Message) -> bool:
    disposition = (part.get_content_disposition() or "").lower()
    if disposition == "attachment":
        return True
    if part.get_filename():
        return True
    # Inline images and similar: no filename, but definitely not body text.
    return disposition == "inline" and part.get_content_maintype() != "text"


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


def collect_body(part: Message) -> tuple[str, str]:
    """Return (plain_text, html) for a MIME (sub)tree.

    multipart/alternative holds several renderings of the *same* content, so
    exactly one plain and one HTML representation is taken from such a group.
    Walking the whole tree and appending every text/plain part it meets is
    what made alternative bodies appear twice, concatenated.
    """
    if part.get_content_maintype() == "multipart":
        payload = part.get_payload()
        children = [p for p in payload if isinstance(p, Message)] if isinstance(payload, list) else []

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


def extract_body_and_attachments(msg: Message, target_dir: Path) -> ExtractionResult:
    plain, html = collect_body(msg)
    if not html.strip():
        html = ""

    body = plain.strip()
    result = ExtractionResult(has_html_body=bool(html))

    from_html = html_to_text(html).strip() if html else ""
    if prefer_html_rendering(body, from_html):
        body = from_html
        # Only now: recording an HTML-derived body of length zero was how a
        # total conversion failure managed to look like a successful export.
        result.body_from_html = True

    if body:
        (target_dir / "message_body.txt").write_text(body, encoding="utf-8")
    elif result.has_html_body:
        print(
            "WARNING: message has an HTML body but no readable text could be "
            f"extracted from it - no {BODY_FILENAME} written in {target_dir.name}."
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
    return value.strip().strip("<>").replace("�", "").strip()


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
# Per-message export
# --------------------------------------------------------------------------


def write_export_metadata(
    target_dir: Path,
    uid: int,
    uidvalidity: int | None,
    folder: str,
    subject: str,
    msg_date: datetime,
    date_synthesised: bool,
    result: ExtractionResult,
    threading: ThreadingHeaders | None = None,
    message_identity: str = "",
    content_digest: str = "",
    account: str = "",
) -> None:
    threading = threading or ThreadingHeaders()
    metadata = {
        "schema_version": EXPORT_STATE_SCHEMA_VERSION,
        # What acquired this unit. Written even though mail is the default a
        # reader assumes, because the default is a fact about this codebase's
        # history and a record should not lean on one.
        "kind": UnitKind.MAIL.value,
        "account": account,
        "uid": uid,
        "uidvalidity": uidvalidity,
        "folder": folder,
        "subject": subject,
        "date": msg_date.isoformat(),
        # True means the message had no usable Date header and the timestamp in
        # the folder name was invented - downstream stages must not treat it as
        # evidence of when anything happened.
        "date_synthesised": date_synthesised,
        "has_html_body": result.has_html_body,
        "body_from_html": result.body_from_html,
        # What the extraction produced, and how much of it. A reader can derive
        # the same verdict from the files in this folder (see body_outcome.py),
        # which is what makes an archive exported before this field auditable -
        # but the extractor is the one that knows, so it says so.
        "body_chars": result.body_chars,
        "body_outcome": result.body_outcome.value,
        "attachments": result.attachments,
        # Threading headers, normalised - see ThreadingHeaders docstring. All
        # three are "" / [] when the message carried no such header; never
        # fabricated.
        "message_id": threading.message_id,
        "in_reply_to": threading.in_reply_to,
        "references": threading.references,
        # What makes this folder *this message* rather than this UID at this
        # timestamp - see identity.py. Written here so a later export can find
        # the folder again without depending on either (feature 5).
        "message_identity": message_identity,
        "content_digest": content_digest,
    }
    (target_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )


def _folder_holding(
    storage: ArchiveStorage,
    identity_index: dict[str, str] | None,
    identity: str,
    digest: str,
) -> Path | None:
    """The folder already holding this message, if the index knows one.

    Both signals have to agree (see ``identity.same_message``). When they do
    not - a reused or forged Message-ID - this returns None and the message
    gets its own folder, which keeps the disagreement visible instead of
    overwriting one message with another.
    """
    if not identity_index:
        return None
    relative = identity_index.get(identity)
    if not relative:
        return None
    folder = storage.existing_unit_dir(relative)
    if folder is None:
        return None
    stored = ArchiveStorage.load_unit_metadata(folder) or {}
    if not same_message(
        identity,
        digest,
        str(stored.get("message_identity", "") or ""),
        str(stored.get("content_digest", "") or ""),
    ):
        print(
            f"⚠️  {relative} claims the same identity but different content. "
            f"Keeping both: a Message-ID can be reused or forged."
        )
        return None
    return folder


def backfill_identities(storage: ArchiveStorage, state: ExportState) -> int:
    """Give an already-exported mailbox the identity index it predates.

    Reads ``export_metadata.json`` first, which is cheap and already holds the
    identity for anything exported since feature 5. Only a folder without one
    costs an ``email.eml`` parse. Returns how many were added.
    """
    added = 0
    computed = 0
    for relative in sorted(set(state.messages.values())):
        if relative in state.identities.values():
            continue
        folder = storage.existing_unit_dir(relative)
        if folder is None:
            continue
        stored = ArchiveStorage.load_unit_metadata(folder) or {}
        identity = str(stored.get("message_identity", "") or "")
        if not identity:
            eml = folder / "email.eml"
            if not eml.is_file():
                continue
            try:
                message = email.message_from_bytes(eml.read_bytes(), policy=MESSAGE_POLICY)
            except (OSError, ValueError):
                continue
            identity = identity_for(
                extract_threading_headers(message).message_id,
                readable_body_text(message),
                subject=str(message.get("Subject") or ""),
                date_header=str(message.get("Date") or ""),
                sender=str(message.get("From") or ""),
            )
            computed += 1
        state.record_identity(identity, relative)
        added += 1
    if added:
        source = f", {computed} read from email.eml" if computed else ""
        print(f"Indexed {added} already-exported message(s) by identity{source}.")
    return added


def recorded_synthesised_date(unit_dir: Path | None) -> datetime | None:
    """The invented timestamp a previous export of this message settled on.

    Only meaningful for a message with no Date header. Reusing it keeps
    ``export_metadata.json`` agreeing with the folder name it sits in - a later
    stage reads the metadata and a human reads the name, and they should not
    tell different stories about when the message is filed.
    """
    if unit_dir is None:
        return None
    metadata = ArchiveStorage.load_unit_metadata(unit_dir)
    if not metadata or not metadata.get("date_synthesised"):
        return None
    try:
        return EmailTools.normalize_datetime(datetime.fromisoformat(str(metadata["date"])))
    except (KeyError, TypeError, ValueError):
        return None


def process_single_email(
    mail: imaplib.IMAP4,
    uid: int,
    storage: ArchiveStorage,
    folder: str = "",
    uidvalidity: int | None = None,
    date_default: datetime | None = None,
    reuse_dir: str | None = None,
    identity_index: dict[str, str] | None = None,
    account: str = "",
) -> Path | None:
    """Fetch, parse, and write one message. Returns its folder, or None on failure.

    ``reuse_dir`` is the folder a previous export of this UID wrote into. When
    it is still on disk the message is written back into it instead of into a
    freshly derived name - see ``export_emails`` for why (bug 7).
    """
    raw_email = fetch_raw_email_bytes(mail, uid)
    if not raw_email:
        print(f"Skipping UID {uid}: server returned an empty payload.")
        return None

    msg = email.message_from_bytes(raw_email, policy=MESSAGE_POLICY)
    threading_headers = extract_threading_headers(msg)

    # Computed before any folder is created, because it is what decides which
    # folder to use. The body is re-derived below via
    # extract_body_and_attachments; it is pure and cheap, and paying for it
    # twice is better than deriving a folder name we may not want.
    body_text = readable_body_text(msg)
    message_identity = identity_for(
        threading_headers.message_id,
        body_text,
        subject=str(msg.get("Subject") or ""),
        # The header as sent. A synthesised date would put the instability this
        # identity exists to route around back into the identity itself.
        date_header=str(msg.get("Date") or ""),
        sender=str(msg.get("From") or ""),
    )
    content_digest = digest_text(body_text)

    reused = storage.existing_unit_dir(reuse_dir) if reuse_dir else None
    if reused is None:
        reused = _folder_holding(storage, identity_index, message_identity, content_digest)
        if reused is not None:
            print(
                f"UID {uid} is a message already exported as "
                f"{storage.relative_dir(reused)}; writing back into it."
            )

    header_date = EmailTools.parse_header_date(msg)
    date_synthesised = header_date is None
    msg_date = (
        header_date
        if header_date is not None
        else EmailTools.parse_email_date(
            msg, default=date_default or recorded_synthesised_date(reused)
        )
    )
    subject = EmailTools.decode_header_str(
        msg.get("Subject"), default=EmailTools.MISSING_SUBJECT
    )

    unit_dir = reused or storage.create_unit_dir(msg_date, subject, str(uid))
    (unit_dir / "email.eml").write_bytes(raw_email)

    result = extract_body_and_attachments(msg, unit_dir)
    write_export_metadata(
        unit_dir,
        uid=uid,
        uidvalidity=uidvalidity,
        folder=folder,
        subject=subject,
        msg_date=msg_date,
        date_synthesised=date_synthesised,
        result=result,
        threading=threading_headers,
        message_identity=message_identity,
        content_digest=content_digest,
        account=account,
    )

    suffix = "  (date synthesised - no usable Date header)" if date_synthesised else ""
    print(f"Processed UID {uid}: {unit_dir.parent.name}/{unit_dir.name}{suffix}")
    return unit_dir


# --------------------------------------------------------------------------
# Export driver
# --------------------------------------------------------------------------


def state_is_reusable(
    state: ExportState, server: str, folder: str, uidvalidity: int | None
) -> tuple[bool, str]:
    """Decide whether stored UIDs still describe this mailbox. Returns (reusable, reason)."""
    is_empty = not state.messages and not state.highest_uid_seen
    if is_empty or state.schema_version != EXPORT_STATE_SCHEMA_VERSION:
        return False, ""
    if state.server != server or state.folder != folder:
        return False, (
            f"Export state was recorded for {state.server or '?'}/{state.folder or '?'}, "
            f"now exporting {server}/{folder} - starting a fresh export."
        )
    if uidvalidity is None:
        return True, (
            "Warning: server did not report UIDVALIDITY; resuming on server+folder "
            "alone. If the mailbox was recreated, re-run with --full."
        )
    if state.uidvalidity != uidvalidity:
        return False, (
            f"WARNING: UIDVALIDITY changed ({state.uidvalidity} -> {uidvalidity}). "
            "Every stored UID now refers to a different message, so the export "
            "state is being discarded and the folder re-exported in full."
        )
    return True, ""


def uidvalidity_changed(
    state: ExportState, server: str, folder: str, uidvalidity: int | None
) -> bool:
    """True when this state describes the same folder under a *previous* UID namespace.

    Distinguishes "the UIDs are stale" from the other reasons a state is not
    reusable (empty, different mailbox, old schema), because only this one
    leaves a full export on disk whose folder names are about to be reissued.
    """
    return (
        state.schema_version == EXPORT_STATE_SCHEMA_VERSION
        and state.server == server
        and state.folder == folder
        and uidvalidity is not None
        and state.uidvalidity is not None
        and state.uidvalidity != uidvalidity
    )


#: How each outcome reads in the run summary. Phrased so a reader can tell at a
#: glance which lines are findings and which are just what mail looks like.
_OUTCOME_LINES: dict[BodyOutcome, str] = {
    BodyOutcome.ATTACHMENTS_ONLY: "carried attachments but no body text (normal for a forward)",
    BodyOutcome.EMPTY: "carried no body, no HTML and no attachments",
    BodyOutcome.HTML_UNREADABLE: "had an HTML body that produced no text",
}


def summarise_body_outcomes(
    outcomes: Counter, alarming_uids: dict[str, list[int]]
) -> list[str]:
    """The run-level extraction summary, as lines. Empty when nothing was exported.

    Separated from the export loop because it is the part worth testing: the
    whole value of this summary is that the alarming class is stated as a fault
    and the benign ones are not, and that distinction is a wording decision, not
    an IMAP one.

    UIDs are printed only for the alarming class. For the benign classes they
    would be a list of things to go and look at that are fine, which is how a
    summary teaches its reader to skip it.
    """
    total = sum(outcomes.values())
    if not total:
        return []

    text = outcomes.get(BodyOutcome.TEXT.value, 0)
    from_html = outcomes.get(BodyOutcome.FROM_HTML.value, 0)
    lines = [
        f"Body text recovered from {text + from_html} of {total} message(s): "
        f"{text} plain, {from_html} from HTML."
    ]

    for outcome, phrase in _OUTCOME_LINES.items():
        count = outcomes.get(outcome.value, 0)
        if not count:
            continue
        if outcome in ALARMING:
            uids = alarming_uids.get(outcome.value, [])
            listed = ", ".join(str(uid) for uid in uids[:20])
            more = f" (+{len(uids) - 20} more)" if len(uids) > 20 else ""
            lines.append(f"  WARNING: {count} message(s) {phrase}.")
            lines.append(
                "           That is a conversion failure, not a property of the mail."
            )
            if listed:
                lines.append(f"           UID(s): {listed}{more}")
        else:
            lines.append(f"  {count} message(s) {phrase}.")
    return lines


#: A single-stream archive files its units as ``<output_dir>/YYYY-MM/<unit>``.
_MONTH_DIR_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]"


def mail_lives_at_single_stream_root(output_dir: Path) -> bool:
    """Whether a single-stream mail export already occupies ``output_dir`` itself.

    ``export_state.json`` at the root settles it: nothing but the mail exporter
    writes one. Failing that, a unit directory at single-stream depth counts
    when it holds mail - an ``email.eml``, or metadata whose kind is mail, which
    includes metadata recording no kind at all (see ``UnitKind``).

    Chat and directory-import units at the root deliberately do not count.
    Nesting *mail* under an account slug does not move them and cannot fork
    them, so their presence is not a reason to refuse a configuration.
    """
    if (output_dir / "export_state.json").exists():
        return True
    if not output_dir.is_dir():
        return False
    for month_dir in sorted(output_dir.glob(_MONTH_DIR_GLOB)):
        if not month_dir.is_dir():
            continue
        for unit_dir in sorted(month_dir.iterdir()):
            if not unit_dir.is_dir() or unit_dir.name.startswith("."):
                continue
            if (unit_dir / "email.eml").is_file():
                return True
            metadata = ArchiveStorage.load_unit_metadata(unit_dir)
            if metadata is None:
                continue
            if str(metadata.get("kind") or UnitKind.MAIL.value) == UnitKind.MAIL.value:
                return True
    return False


def refuse_relocating_existing_mail(settings: PipelineSettings) -> None:
    """Refuse a configuration that would move an existing mail archive sideways.

    ``tree_for`` files a single stream straight into ``output_dir`` and a
    multi-stream one under a slug per account (and per folder). The predicate
    for the *primary* stream is therefore whether a second stream exists at
    all - so appending one entry to ``imap.accounts``, or one folder to
    ``imap.folders``, relocates the primary tree. Nothing migrates with it: the
    cursor, the UID map and the identity index stay behind, every message is
    re-fetched from UID 1, and ``list_unit_dirs`` then finds each of them twice.
    ``tree_for``'s own docstring promises that cannot happen, so the run is
    refused before a single message is fetched.

    Deliberately not a migration: moving a user's archive is a larger decision
    than the one they made by editing config.json, and doing it silently on
    their behalf is how the guarantee would be broken in the other direction.
    """
    primary = settings.imap
    folders = primary.all_folders
    destination = settings.tree_for(primary, folders[0] if folders else primary.folder)
    if destination == settings.output_dir:
        return
    if not mail_lives_at_single_stream_root(settings.output_dir):
        return

    print(
        "ERROR: this configuration would relocate the mail already exported here.\n"
        f"  Exported mail lives directly in: {settings.output_dir}\n"
        f"  Adding an account or a folder moves the primary stream to: {destination}\n"
        "  Nothing is migrated with it: export_state.json, the UID map and the "
        "identity index stay behind, so every message would be re-fetched from "
        "UID 1 and the units already on disk would be left in place as "
        "duplicates that every later stage reads twice.\n"
        "  Refusing to export. Either keep a single-account, single-folder "
        "configuration, or move export_state.json and the YYYY-MM mail folders "
        f"into {destination} yourself, then re-run."
    )
    raise SystemExit(1)


def export_emails(settings: PipelineSettings) -> None:
    """Export every configured account, and every folder within each.

    One account exporting one folder is the whole of what existed before
    [feature 10](../../docs/features/10-multiple-accounts-and-folders.md), and
    it still runs exactly one stream into exactly the directory it used to -
    see ``PipelineSettings.tree_for``. Each stream keeps its own
    ``export_state.json`` inside its own tree, which is what stops two accounts
    colliding on UID 4711 without the state file having to learn about accounts
    at all: the UID namespace is separated by the directory, not by the key.
    """
    # Before the streams are built, and so before any connection: a config that
    # would move an existing archive is refused rather than performed.
    refuse_relocating_existing_mail(settings)

    streams = [
        (account, folder)
        for account in settings.mail_accounts
        if account.server
        for folder in account.all_folders
    ]
    if not streams:
        streams = [(settings.imap, settings.imap.folder)]

    for index, (account, folder) in enumerate(streams, 1):
        if len(streams) > 1:
            print(f"\n=== [{index}/{len(streams)}] {account.name} / {folder} ===")
        export_one_stream(settings, account, folder)


def export_one_stream(settings: PipelineSettings, account, folder: str) -> None:
    storage = ArchiveStorage(settings.tree_for(account, folder))
    account_name = account.name

    mail = connect_and_select_folder(settings, account, folder)
    server = account.server
    folder = folder.strip("\"'")
    uidvalidity = read_uidvalidity(mail, folder)

    state = storage.load_export_state()
    reusable, reason = state_is_reusable(state, server, folder, uidvalidity)
    if reason:
        print(reason)

    # settings.force is the "--full" path: it discards the incremental cursor
    # and re-exports every message, overwriting what is already on disk. A
    # separate flag would have duplicated it, so --full is an alias for --force.
    if settings.force:
        print("Full re-export requested (--full/--force): ignoring stored export state.")

    superseding = not reusable and uidvalidity_changed(state, server, folder, uidvalidity)

    # A folder name embeds a timestamp, and a message with no Date header has
    # one synthesised from the clock - so re-deriving the name for a UID
    # already on disk puts the same message in a second folder, which every
    # later stage then reads as two messages (bug 7). The recorded names are
    # kept across the --force reset below and written back into.
    #
    # Not kept when those folders were just moved aside, or when the state
    # describes a different mailbox: a UIDVALIDITY change means these UIDs no
    # longer identify those messages, which is the whole point of superseding
    # them.
    reusable_paths: dict[int, str] = {}
    if not superseding and state.server == server and state.folder == folder:
        reusable_paths = {
            int(recorded): path for recorded, path in state.messages.items() if recorded.isdigit()
        }

    if not reusable or settings.force:
        # The messages already on disk were named after UIDs that no longer
        # identify anything. Re-exporting on top of them would leave both
        # copies for the analysis stage to read, so the old one is moved aside
        # (never deleted) before the new names are issued.
        if superseding:
            storage.supersede_unit_dirs(
                sorted(state.messages.values()), f"uidvalidity-{state.uidvalidity}"
            )
        state = ExportState(server=server, folder=folder, uidvalidity=uidvalidity)
    else:
        state.uidvalidity = uidvalidity if uidvalidity is not None else state.uidvalidity

    # An archive exported before feature 5 has no index; build it once from
    # what is already on disk, so the very first run after this change can
    # already recognise a message it has seen.
    if state.messages:
        backfill_identities(storage, state)

    start_uid = state.highest_uid_seen + 1 if state.highest_uid_seen else None
    uids = search_uids(mail, start_uid)

    # Messages that failed on an earlier run sit below the cursor, so they are
    # never returned by the incremental search - add them back explicitly.
    retry_uids = [uid for uid in state.failed_uids if start_uid is None or uid < start_uid]
    if retry_uids:
        print(f"Retrying {len(retry_uids)} message(s) that failed on a previous run.")
        uids = sorted(set(uids) | set(retry_uids))

    if start_uid is not None:
        print(f"Resuming from UID {start_uid} (highest previously seen: {state.highest_uid_seen}).")
    print(f"Found {len(uids)} message(s) to export into '{storage.base_path}'.\n")

    processed = skipped = failed = 0
    interrupted = False
    # What the export actually recovered, tallied as it goes so an interrupted
    # run still reports on the messages it did write. Skipped messages are not
    # counted: they were exported by an earlier run and this run learned
    # nothing about them - `report` reads those off disk (feature 4).
    outcomes: Counter = Counter()
    alarming_uids: dict[str, list[int]] = {}

    try:
        for uid in uids:
            # Checked before the fetch, so a pause holds the IMAP connection
            # open rather than mid-download. Export is the one stage where
            # stopping also costs a reconnect on resume.
            if control.wait_while_paused(settings.output_dir).is_stopping:
                print("\n⏹  Stopped early. Export state is saved; re-run to continue.")
                # The stop has been honoured, so the file that asked for it is
                # spent: leaving it would stop the very next run before it
                # fetched anything, which reads as the export being broken.
                control.clear(settings.output_dir)
                interrupted = True
                break

            existing = None if settings.force else state.path_for(uid)
            if existing and storage.unit_dir_is_populated(existing):
                skipped += 1
                state.highest_uid_seen = max(state.highest_uid_seen, uid)
                continue

            unit_dir = process_single_email(
                mail,
                uid,
                storage,
                folder=folder,
                uidvalidity=uidvalidity,
                date_default=None,
                reuse_dir=reusable_paths.get(uid),
                identity_index=state.identities,
                account=account_name,
            )
            if unit_dir is None:
                state.record_failure(uid)
                failed += 1
            else:
                relative = storage.relative_dir(unit_dir)
                state.record_success(uid, relative)
                # Read back rather than recomputed: the identity that matters is
                # the one written into this folder's metadata, so the index and
                # the folder can never disagree about what is in it.
                stored = ArchiveStorage.load_unit_metadata(unit_dir) or {}
                state.record_identity(str(stored.get("message_identity", "") or ""), relative)
                # Read back from the record rather than recomputed, for the same
                # reason as the identity above: the summary should report what
                # was written, not what this run believes it wrote.
                outcome = parse_outcome(stored.get("body_outcome"))
                if outcome is not None:
                    outcomes[outcome.value] += 1
                    if outcome in ALARMING:
                        alarming_uids.setdefault(outcome.value, []).append(uid)
                processed += 1

            # Written after every message so a Ctrl-C cannot cost more than the
            # message in flight. Raw messages are never accumulated in memory.
            storage.save_export_state(state)
    except KeyboardInterrupt:
        interrupted = True
        print("\nInterrupted - progress has been saved; re-run to resume.")
    finally:
        storage.save_export_state(state)
        try:
            mail.close()
        except Exception:
            pass
        try:
            mail.logout()
        except Exception:
            pass

    print(
        f"\nFinished{' (interrupted)' if interrupted else ''}. "
        f"Exported {processed}, skipped {skipped} already present, {failed} failed."
    )
    for line in summarise_body_outcomes(outcomes, alarming_uids):
        print(line)


# --------------------------------------------------------------------------
# Backfill: threading headers for exports written before this feature existed
# --------------------------------------------------------------------------


@dataclass
class BackfillStats:
    scanned: int = 0
    updated: int = 0
    already_present: int = 0
    missing_eml: int = 0
    unreadable: int = 0


def backfill_threading_headers(storage: ArchiveStorage) -> BackfillStats:
    """Add message_id/in_reply_to/references to every export_metadata.json missing them.

    Re-reads each message's already-stored ``email.eml`` - no IMAP connection,
    no network - and merges the three threading keys into the existing
    ``export_metadata.json``. Every other key, including ones this version of
    the pipeline does not know about, is left exactly as it was; only the
    three threading keys are ever written.

    Idempotent: a metadata file that already has a ``message_id`` key (even
    one that is ``""``, meaning "checked, header absent") is left untouched,
    so re-running costs nothing and can never clobber a hand-edited value.

    Only ever reads and writes inside ``storage.base_path`` - the mailbox
    directory the caller constructed ``storage`` with - by construction:
    every path here comes from ``storage.list_unit_dirs()``.
    """
    stats = BackfillStats()
    for unit_dir in storage.list_unit_dirs():
        metadata_path = ArchiveStorage.unit_metadata_path(unit_dir)
        if not metadata_path.exists():
            continue
        stats.scanned += 1

        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"Warning: failed to parse {metadata_path}: {e}")
            stats.unreadable += 1
            continue
        if not isinstance(metadata, dict):
            stats.unreadable += 1
            continue

        if "message_id" in metadata:
            stats.already_present += 1
            continue

        eml_path = unit_dir / "email.eml"
        if not eml_path.exists():
            stats.missing_eml += 1
            continue

        try:
            raw = eml_path.read_bytes()
        except OSError as e:
            print(f"Warning: failed to read {eml_path}: {e}")
            stats.unreadable += 1
            continue

        threading = extract_threading_headers(email.message_from_bytes(raw, policy=MESSAGE_POLICY))
        metadata["message_id"] = threading.message_id
        metadata["in_reply_to"] = threading.in_reply_to
        metadata["references"] = threading.references
        metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        stats.updated += 1

    return stats


def main() -> None:
    migrate_plaintext_password(DEFAULT_CONFIG_FILE)

    parser = argparse.ArgumentParser(description="Export emails from IMAP into OUTPUT_DIR.")
    parser.add_argument("--dir", type=str, default=None, help="The archive this pipeline owns: where units are written and analysed")
    parser.add_argument(
        "--full",
        "--force",
        dest="force",
        action="store_true",
        default=None,
        help="Discard the stored export state and re-export the whole folder",
    )
    parser.add_argument(
        "--backfill-threading-headers",
        action="store_true",
        help=(
            "Update every existing export_metadata.json with message_id/in_reply_to/"
            "references read from the email.eml already on disk, then exit. Makes no "
            "IMAP connection."
        ),
    )
    args = parser.parse_args()

    settings = PipelineSettings.resolve(overrides=build_overrides(args))

    if args.backfill_threading_headers:
        storage = ArchiveStorage(settings.output_dir)
        stats = backfill_threading_headers(storage)
        print(
            f"Backfilled threading headers: {stats.updated} updated, "
            f"{stats.already_present} already had them, {stats.missing_eml} missing "
            f"email.eml, {stats.unreadable} unreadable ({stats.scanned} scanned)."
        )
        return

    export_emails(settings)


if __name__ == "__main__":
    main()
