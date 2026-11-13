"""IMAP session, UID-based export driver, and backfill commands.

Everything here either opens an IMAP connection or orchestrates the
per-message loop. The MIME body and attachment halves live in ``mime.py``
and ``attachments.py``.

**This module never changes what the server holds.** The mailbox is opened
with EXAMINE (``select(..., readonly=True)``), messages are fetched with
``BODY.PEEK[]``, and the session ends with LOGOUT - never CLOSE. CLOSE on a
read-write selection permanently expunges every message flagged ``\\Deleted``
(RFC 3501 6.4.2), which is a delete an export tool has no business being able
to do. EXAMINE forbids any change to the mailbox's permanent state, and SELECT,
EXAMINE and LOGOUT all leave the selected state *without* an expunge. No
STORE, EXPUNGE, APPEND, COPY or MOVE is issued anywhere in the acquire package.

**One message cannot stall the stream.** A message that cannot be written (a
file name the volume refuses, a full disk, a header the parser chokes on) is
recorded as a failed UID, reported in one line, and the loop moves on. The
failed UID is retried on every later run until it succeeds; see
``export_one_stream``. Only Ctrl-C aborts the stream.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, tzinfo

from email_to_disk.archive import control, time_frame, timestamps
import base64
import email
from email.message import Message
import imaplib
import json
from pathlib import Path
import re
import sys
import unicodedata

from email_to_disk.acquire.attachments import attachment_parts, attachment_payload
from email_to_disk.acquire.mime import (
    MESSAGE_POLICY,
    MimeBody,
    ThreadingHeaders,
    collect_body,
    extract_body_and_attachments,
    extract_threading_headers,
    readable_body_text,
)
from email_to_disk.archive.body_outcome import ALARMING, BodyOutcome, parse_outcome
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.secrets import get_imap_password
from email_to_disk.settings import (
    DEFAULT_CONFIG_FILE,
    ImapSettings,
    PipelineSettings,
    build_overrides,
    resolve_or_exit,
)
from email_to_disk.archive.identity import (
    digest_attachments,
    digest_text,
    identity_for,
    same_message,
)
from email_to_disk.archive.nest_mail import (
    RelocationRefused,  # noqa: F401 - re-exported: callers import it from here
    mail_lives_at,
    refuse_until_nested,
)
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    EXPORT_STATE_SCHEMA_VERSION,
    UNIT_METADATA_FILENAME,
    UnitKind,
    ExportState,
    ArchiveStorage,
)

_UIDVALIDITY_PATTERN = re.compile(rb"UIDVALIDITY\s+(\d+)", re.IGNORECASE)
# IMAP modified UTF-7 shift sequences (RFC 3501 §5.1.3): "&-" is a literal
# ampersand; "&" + modified base64 + "-" is a run of non-ASCII.
_IMAP_UTF7_SHIFT = re.compile(r"&([^-]*)-")


def decode_imap_utf7(name: str) -> str:
    """Mailbox name from the IMAP wire (modified UTF-7) to Unicode."""

    def repl(match: re.Match[str]) -> str:
        body = match.group(1)
        if body == "":
            return "&"
        padded = body.replace(",", "/")
        padded += "=" * ((-len(padded)) % 4)
        try:
            return base64.b64decode(padded).decode("utf-16-be")
        except (ValueError, UnicodeDecodeError):
            return match.group(0)

    return _IMAP_UTF7_SHIFT.sub(repl, name)


def encode_imap_utf7(name: str) -> str:
    """Unicode mailbox name to the IMAP wire (RFC 3501 modified UTF-7).

    Printable US-ASCII except ``&`` is left alone, so ``INBOX`` and
    ``Tom-Fiete/Tiete_RA`` are unchanged. ``&`` becomes ``&-``. Everything
    else (German umlauts included) is a UTF-16BE + modified-base64 run.
    imaplib then encodes the command as ASCII; without this step a folder
    named with ``ö`` raises ``UnicodeEncodeError``.
    """
    human = decode_imap_utf7(name)
    out: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        if not buf:
            return
        raw = "".join(buf).encode("utf-16-be")
        token = base64.b64encode(raw).decode("ascii").rstrip("=").replace("/", ",")
        out.append("&" + token + "-")
        buf.clear()

    for ch in human:
        code = ord(ch)
        if 0x20 <= code <= 0x7E:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            buf.append(ch)
    flush()
    return "".join(out)


def mailbox_from_list_line(line: str) -> str | None:
    """Mailbox name from one IMAP LIST line, or None if the line is unreadable.

    ``(flags) delim name`` — delim is ``NIL`` or a quoted character. The name
    may be quoted. Modified UTF-7 in the name is decoded.
    """
    text = line.strip()
    if not text.startswith("("):
        return None
    depth = 0
    close = None
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                close = index
                break
    if close is None:
        return None
    rest = text[close + 1 :].strip()
    if rest[:3].upper() == "NIL":
        rest = rest[3:].strip()
    elif rest.startswith('"'):
        cursor = 1
        while cursor < len(rest):
            if rest[cursor] == "\\" and cursor + 1 < len(rest):
                cursor += 2
                continue
            if rest[cursor] == '"':
                rest = rest[cursor + 1 :].strip()
                break
            cursor += 1
        else:
            return None
    else:
        parts = rest.split(None, 1)
        if len(parts) < 2:
            return None
        rest = parts[1]
    if len(rest) >= 2 and rest.startswith('"') and rest.endswith('"'):
        rest = rest[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return decode_imap_utf7(rest) if rest else None


def _decode_list_item(item: object) -> str | None:
    if item is None:
        return None
    if isinstance(item, (bytes, bytearray)):
        raw = bytes(item).decode("utf-8", errors="replace")
    else:
        raw = str(item)
    return raw


def listed_mailbox_lines(mail: imaplib.IMAP4) -> list[str]:
    """LIST response lines for this connection, cached for the session."""
    cached = getattr(mail, "_etd_list_lines", None)
    if cached is not None:
        return cached
    try:
        status, data = mail.list()
    except Exception:
        lines = []
    else:
        lines = []
        if status == "OK" and data:
            for item in data:
                decoded = _decode_list_item(item)
                if decoded:
                    lines.append(decoded)
    mail._etd_list_lines = lines  # type: ignore[attr-defined]
    return lines


def resolve_mailbox(mail: imaplib.IMAP4, wanted: str) -> str:
    """The server's spelling of ``wanted``, matched by NFC identity.

    Config.json is typically NFC (``ö`` as one character). Apple IMAP often
    lists NFD (``o`` plus combining diaeresis). Those are the same mailbox;
    SELECT of the NFC form returns NO. Use the LIST name on the wire.
    """
    key = unicodedata.normalize("NFC", wanted)
    for line in listed_mailbox_lines(mail):
        name = mailbox_from_list_line(line)
        if name is not None and unicodedata.normalize("NFC", name) == key:
            return name
    return wanted


# --------------------------------------------------------------------------
# Connection
# --------------------------------------------------------------------------


def quote_folder(folder: str) -> str:
    """Quote a mailbox name for SELECT/STATUS so imaplib can send it as ASCII.

    Config.json holds the name the mail client shows (Unicode is fine). This
    is the wire form: modified UTF-7, then IMAP quoting. Quotes already in
    the config value are stripped first so the name is not double-quoted.
    """
    name = encode_imap_utf7(folder.strip().strip("\"'"))
    escaped = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def connect_and_select_folder(
    settings: PipelineSettings, account=None, folder: str | None = None
) -> imaplib.IMAP4:
    """Connect to one account and open one named mailbox, read-only.

    ``folder`` is required: there is no default mailbox. Callers that walk
    ``account.folders`` pass each name in.

    The mailbox is opened with EXAMINE, not SELECT. The reply carries the same
    untagged UIDVALIDITY, so ``read_uidvalidity`` is unaffected; what changes is
    that the server itself refuses any change to the mailbox, so nothing that
    happens later in the session can delete or flag mail (RFC 3501 6.3.2).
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

    if not (folder or "").strip():
        print("ERROR: no IMAP folder named. INBOX is not assumed.")
        sys.exit(1)
    target_folder = folder.strip("\"'")
    wire_name = resolve_mailbox(mail, target_folder)
    mail._etd_mailbox = wire_name  # type: ignore[attr-defined]
    status, _ = mail.select(quote_folder(wire_name), readonly=True)

    if status != "OK":
        print(
            f"ERROR: Could not select folder '{target_folder}' (Server returned:"
            f" {status})"
        )
        print("\nAvailable folders on your server:")
        for raw in listed_mailbox_lines(mail):
            name = mailbox_from_list_line(raw)
            print("  ", raw if name is None else decode_imap_utf7(raw))
        mail.logout()
        sys.exit(1)

    return mail


def read_uidvalidity(mail: imaplib.IMAP4, folder: str) -> int | None:
    """Read UIDVALIDITY for the selected folder, or None if the server withheld it.

    Prefers the untagged response left behind by SELECT (no extra round trip)
    and falls back to an explicit STATUS.
    """
    folder = getattr(mail, "_etd_mailbox", folder)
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
    non-peeking BODY[] fallback exists purely for servers that reject PEEK.

    BODY[] sets \\Seen as a side effect of the fetch, but the mailbox is open
    read-only (EXAMINE), and a server that honours that leaves every flag
    alone. So the fallback marks the user's mail as read only on a server that
    ignores the read-only selection - which is why it still warns, and why the
    warning says "would" rather than "does".
    """
    for command, fallback in (("(BODY.PEEK[])", False), ("(BODY[])", True)):
        if fallback:
            print(
                f"WARNING: server rejected BODY.PEEK[] for UID {uid}; retrying with "
                "BODY[]. The mailbox is open read-only, so a compliant server leaves "
                "the message unread, but one that ignores the read-only selection "
                "WOULD MARK THE MESSAGE AS READ."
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
    result: MimeBody,
    threading: ThreadingHeaders | None = None,
    message_identity: str = "",
    content_digest: str = "",
    account: str = "",
    server: str = "",
    attachments_digest: str = "",
) -> None:
    threading = threading or ThreadingHeaders()
    metadata = {
        "schema_version": EXPORT_STATE_SCHEMA_VERSION,
        "kind": UnitKind.MAIL.value,
        "account": account,
        "uid": uid,
        "uidvalidity": uidvalidity,
        # The one field the acquisition store needs that this file did not
        # carry. Added without bumping the version: a unit written before it
        # existed is still a valid unit, and rebuilding from such an archive
        # yields an empty server, which `state_is_reusable` reads as no claim.
        "server": server,
        "folder": folder,
        "subject": subject,
        # With the sender's own offset (`+00:00` for a `+0000` header), never
        # converted to this machine's clock: DECISIONS #32. The folder name is
        # the declared zone's day; this is what the message itself said.
        "date": timestamps.stamp(msg_date),
        "date_synthesised": date_synthesised,
        "has_html_body": result.has_html_body,
        "body_from_html": result.body_from_html,
        "body_chars": result.body_chars,
        "body_outcome": result.body_outcome.value,
        "attachments": result.attachments,
        "message_id": threading.message_id,
        "in_reply_to": threading.in_reply_to,
        "references": threading.references,
        "message_identity": message_identity,
        "content_digest": content_digest,
        # Added without bumping the version, like `server`: an export written
        # before it has none, and `same_message` reads that as no claim.
        "attachments_digest": attachments_digest,
    }
    (target_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )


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


def _folder_holding(
    storage: ArchiveStorage,
    identity_index: dict[str, str] | None,
    identity: str,
    digest: str,
    attachments: str = "",
) -> Path | None:
    """The folder already holding this message, if the index knows one.

    The attachments must agree too: recorded, or read from the folder's
    ``email.eml`` when it predates the field (``folder_attachments_digest``).
    Only when neither can be read is the folder reused on the other signals.
    """
    if not identity_index:
        return None
    relative = identity_index.get(identity)
    if not relative:
        return None
    folder = storage.existing_unit_dir(relative)
    if folder is None:
        return None
    stored = ArchiveStorage.load_unit_metadata(folder, archive_root=storage.archive_root) or {}
    if not same_message(
        identity,
        digest,
        str(stored.get("message_identity", "") or ""),
        str(stored.get("content_digest", "") or ""),
        attachments=attachments,
        other_attachments=folder_attachments_digest(folder, stored),
    ):
        print(
            f"⚠️  {shown_path(folder, storage.archive_root)} claims the same identity but different content "
            f"(body or attachments). Keeping both: a Message-ID can be reused or forged."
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
        stored = ArchiveStorage.load_unit_metadata(folder, archive_root=storage.archive_root) or {}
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


def recorded_synthesised_date(
    unit_dir: Path | None, zone: tzinfo | str, archive_root: str | Path | None = None
) -> datetime | None:
    """The invented timestamp a previous export of this message settled on, aware.

    A stamp written before DECISIONS #32 is naive, and is read in ``zone``.
    """
    if unit_dir is None:
        return None
    metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root)
    if not metadata or not metadata.get("date_synthesised"):
        return None
    return time_frame.parse(metadata.get("date"), zone)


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
    server: str = "",
) -> Path | None:
    """Fetch, parse, and write one message. Returns its folder, or None on failure.

    Failure is a return value, not an exception. Any ``Exception`` while parsing
    or writing this one message - a file name the volume refuses, a full disk, a
    header the parser cannot read - is reported in one line and returned as None,
    so the caller records the UID as failed and carries on with the next. Before
    this, the exception left the loop: the UID was never recorded, every rerun
    raised on it again, and no later UID was ever exported (audit RC11).
    ``KeyboardInterrupt`` is not an ``Exception`` and still aborts the stream.
    """
    raw_email = fetch_raw_email_bytes(mail, uid)
    if not raw_email:
        print(f"Skipping UID {uid}: server returned an empty payload.")
        return None

    unit_dir: Path | None = None
    created_here = False
    try:
        msg = email.message_from_bytes(raw_email, policy=MESSAGE_POLICY)
        threading_headers = extract_threading_headers(msg)

        body_text = readable_body_text(msg)
        message_identity = identity_for(
            threading_headers.message_id,
            body_text,
            subject=str(msg.get("Subject") or ""),
            date_header=str(msg.get("Date") or ""),
            sender=str(msg.get("From") or ""),
        )
        content_digest = digest_text(body_text)
        attachments = attachments_digest(msg)

        reused = storage.existing_unit_dir(reuse_dir) if reuse_dir else None
        if reused is None:
            reused = _folder_holding(
                storage, identity_index, message_identity, content_digest, attachments
            )
            if reused is not None:
                print(
                    f"UID {uid} is a message already exported as "
                    f"{shown_path(reused, storage.archive_root)}; writing back into it."
                )

        header_date = EmailTools.parse_header_date(msg, storage.zone)
        date_synthesised = header_date is None
        msg_date = (
            header_date
            if header_date is not None
            else EmailTools.parse_email_date(
                msg,
                storage.zone,
                default=date_default
                or recorded_synthesised_date(reused, storage.zone, storage.archive_root),
            )
        )
        subject = EmailTools.decode_subject(msg, default=EmailTools.MISSING_SUBJECT)

        unit_dir = reused or storage.create_unit_dir(msg_date, subject, str(uid))
        # `create_unit_dir` does not say whether it made the folder or found it,
        # and the name is derived (date, subject, UID), so it can already exist.
        # An empty folder is the only one this call can claim: whatever is in it
        # later, this call wrote.
        created_here = reused is None and not any(unit_dir.iterdir())
        (unit_dir / "email.eml").write_bytes(raw_email)

        result = extract_body_and_attachments(msg, unit_dir, storage.archive_root)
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
            server=server,
            attachments_digest=attachments,
        )
    except Exception as error:
        outcome = _discard_half_written(unit_dir, created_here, storage.archive_root)
        print(f"Failed UID {uid}: {_one_line(error)} - {outcome}; retried on the next run.")
        return None

    suffix = "  (date synthesised - no usable Date header)" if date_synthesised else ""
    print(f"Processed UID {uid}: {shown_path(unit_dir, storage.archive_root)}{suffix}")
    return unit_dir


def _one_line(error: Exception, limit: int = 200) -> str:
    """``ExceptionName: message`` on one line.

    An ``OSError`` prints the whole absolute path, which pushes the file name -
    the part that says what went wrong - off the end; keep the name only.
    """
    if isinstance(error, OSError) and error.strerror:
        text = f"{type(error).__name__}: [Errno {error.errno}] {error.strerror}"
        if error.filename:
            text += f": {Path(str(error.filename)).name}"
    else:
        text = f"{type(error).__name__}: {error}"
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _discard_half_written(
    unit_dir: Path | None, created_here: bool, archive_root: str | Path
) -> str:
    """Remove what a failed write left behind, when all of it is this call's; say what was done.

    ``created_here`` means this call started with an empty folder, so every file
    now in it is one this call wrote and nothing else is lost by removing it. A
    folder that existed before the call - the message's own from an earlier
    export (``--full``, a UID re-fetched into it) or one that already held
    files - may be a complete earlier export and is never touched. Returns the
    phrase for the one-line failure report, naming the folder from
    ``archive_root``.
    """
    if unit_dir is None:
        return "nothing had been written"
    label = shown_path(unit_dir, archive_root)
    if not created_here:
        return f"left {label} in place, it existed before this call"
    try:
        entries = list(unit_dir.iterdir())
        if not all(entry.is_file() for entry in entries):
            return f"left {label} in place, it holds more than the files this call wrote"
        for entry in entries:
            entry.unlink()
        unit_dir.rmdir()
    except OSError as error:
        return f"could not remove the half-written folder {label} ({error.strerror or error})"
    return f"removed the half-written folder {label}"


# --------------------------------------------------------------------------
# Export driver
# --------------------------------------------------------------------------


def state_is_reusable(
    state: ExportState, server: str, folder: str, uidvalidity: int | None
) -> tuple[bool, str]:
    """Decide whether stored UIDs still describe this mailbox. Returns (reusable, reason).

    A *blank* stored server or folder is not a mismatch. That is the shape a
    state rebuilt from the tree has: ``server`` is only on units exported since
    it was written into ``unit_metadata.json``, so demanding a match there would
    make ``reorganize`` hand the export a UID map it then threw away and
    re-fetched the whole folder behind. A non-empty value still has to agree.
    """
    is_empty = not state.messages and not state.highest_uid_seen
    if is_empty or state.schema_version != EXPORT_STATE_SCHEMA_VERSION:
        return False, ""
    if (state.server and state.server != server) or (state.folder and state.folder != folder):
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
    """True when this state describes the same folder under a *previous* UID namespace."""
    return (
        state.schema_version == EXPORT_STATE_SCHEMA_VERSION
        and state.server == server
        and state.folder == folder
        and uidvalidity is not None
        and state.uidvalidity is not None
        and state.uidvalidity != uidvalidity
    )


#: How each outcome reads in the run summary.
_OUTCOME_LINES: dict[BodyOutcome, str] = {
    BodyOutcome.ATTACHMENTS_ONLY: "carried attachments but no body text (normal for a forward)",
    BodyOutcome.EMPTY: "carried no body, no HTML and no attachments",
    BodyOutcome.HTML_UNREADABLE: "had an HTML body that produced no text",
}


def summarise_body_outcomes(
    outcomes: Counter, alarming_uids: dict[str, list[int]]
) -> list[str]:
    """The run-level extraction summary, as lines. Empty when nothing was exported."""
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


def mail_lives_at_single_stream_root(output_dir: Path) -> bool:
    """Whether a single-stream mail export already occupies ``output_dir`` itself."""
    return mail_lives_at(output_dir, output_dir)


def refuse_relocating_existing_mail(settings: PipelineSettings) -> None:
    """``import-imap``'s refusal under its old name: it is ``refuse_until_nested``.

    Every stream lives at ``<account>/<folder>/`` from its first export, so
    the mail half catches an archive written under the old rule (the root, a
    folder directory with no account level, an account directory with no
    folder level) or an account renamed since: ``export_one_stream`` loads the
    store from ``tree_for`` only, so exporting now would start that stream
    again from UID 1 beside the copy already on disk. The other half is chat,
    files and web units still at the archive root, which every import refuses
    alike until ``corpus nest`` has filed them.
    """
    refuse_until_nested(settings)


def export_emails(settings: PipelineSettings) -> list[str]:
    """Export every configured account, and every *named* folder within each.

    Returns archive-relative paths of units this run wrote, for ``--process``.
    """
    refuse_until_nested(settings)

    streams: list[tuple[ImapSettings, str]] = []
    for account in settings.mail_accounts:
        if not account.server:
            continue
        folders = account.folders
        if not folders:
            print(
                f"Skipping {account.name}: no folder named. "
                "Set imap.folders in config.json; INBOX is not assumed."
            )
            continue
        streams.extend((account, named) for named in folders)

    if not streams:
        print(
            "ERROR: no IMAP folders named. Set imap.folders "
            "(and the same key on each extra account). INBOX is not assumed."
        )
        raise SystemExit(1)

    created: list[str] = []
    for index, (account, folder) in enumerate(streams, 1):
        if len(streams) > 1:
            print(f"\n=== [{index}/{len(streams)}] {account.name} / {folder} ===")
        created.extend(export_one_stream(settings, account, folder))
    return created


def export_one_stream(settings: PipelineSettings, account, folder: str) -> list[str]:
    storage = ArchiveStorage(
        settings.tree_for(account, folder),
        zone=settings.time_zone,
        archive_root=settings.output_dir,
    )
    account_name = account.name

    mail = connect_and_select_folder(settings, account, folder)
    server = account.server
    folder = folder.strip("\"'")
    uidvalidity = read_uidvalidity(mail, folder)

    state = storage.load_export_state()
    reusable, reason = state_is_reusable(state, server, folder, uidvalidity)
    if reason:
        print(reason)

    if settings.force:
        print("Full re-export requested (--full/--force): ignoring stored export state.")

    superseding = not reusable and uidvalidity_changed(state, server, folder, uidvalidity)

    reusable_paths: dict[int, str] = {}
    if not superseding and state.server == server and state.folder == folder:
        reusable_paths = {
            int(recorded): path for recorded, path in state.messages.items() if recorded.isdigit()
        }

    if not reusable or settings.force:
        if superseding:
            storage.supersede_unit_dirs(
                sorted(state.messages.values()), f"uidvalidity-{state.uidvalidity}"
            )
        state = ExportState(server=server, folder=folder, uidvalidity=uidvalidity)
    else:
        state.uidvalidity = uidvalidity if uidvalidity is not None else state.uidvalidity

    if state.messages:
        backfill_identities(storage, state)

    # One full sync, here, so the store agrees with the state the run decided on
    # - a discarded UID namespace, a fresh --full, an identity index just
    # backfilled. Everything after this is per message.
    storage.save_export_state(state)
    acquisition = storage.acquisition_store()

    start_uid = state.highest_uid_seen + 1 if state.highest_uid_seen else None
    uids = search_uids(mail, start_uid)

    retry_uids = [uid for uid in state.failed_uids if start_uid is None or uid < start_uid]
    if retry_uids:
        print(f"Retrying {len(retry_uids)} message(s) that failed on a previous run.")
        uids = sorted(set(uids) | set(retry_uids))

    if start_uid is not None:
        print(f"Resuming from UID {start_uid} (highest previously seen: {state.highest_uid_seen}).")
    print(
        f"Found {len(uids)} message(s) to export into "
        f"'{shown_path(storage.base_path, storage.archive_root)}'."
    )
    if len(uids) > 1:
        # Ascending UIDs are what makes resuming safe (highest_uid_seen is
        # the cursor), and the server numbers mail by when it entered the
        # folder, not by its Date header. Said once, because the log and the
        # day folders disagreeing reads like a bug.
        print(
            "In UID order, which is the order the server stored them in. Each is "
            "filed under its own Date, so the day folders can come out in another order."
        )
    print()

    processed = skipped = failed = 0
    interrupted = False
    outcomes: Counter = Counter()
    alarming_uids: dict[str, list[int]] = {}
    created: list[str] = []
    archive = ArchiveStorage(settings.output_dir, zone=settings.time_zone)

    try:
        for uid in uids:
            if control.wait_while_paused(settings.output_dir).is_stopping:
                print("\n⏹  Stopped early. Export state is saved; re-run to continue.")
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
                server=server,
            )
            # Two writes per message, not one: the in-memory state is what
            # path_for and the identity index are read from for the rest of the
            # run, and the store is what survives a kill. Neither is a rewrite
            # of the other's contents - that was the quadratic part.
            #
            # A failed UID (an empty fetch, or any error writing it) moves the
            # cursor past itself, so it never holds back the mail after it, and
            # is kept in failed_uids: the retry_uids above put it back in the
            # list on every later run until one succeeds, which clears it.
            if unit_dir is None:
                state.record_failure(uid)
                acquisition.record_failure(uid, state.highest_uid_seen)
                failed += 1
            else:
                relative = storage.relative_dir(unit_dir)
                stored = ArchiveStorage.load_unit_metadata(
                    unit_dir, archive_root=storage.archive_root
                ) or {}
                identity = str(stored.get("message_identity", "") or "")
                state.record_success(uid, relative)
                state.record_identity(identity, relative)
                acquisition.record_success(
                    uid, relative, state.highest_uid_seen, identity
                )
                outcome = parse_outcome(stored.get("body_outcome"))
                if outcome is not None:
                    outcomes[outcome.value] += 1
                    if outcome in ALARMING:
                        alarming_uids.setdefault(outcome.value, []).append(uid)
                processed += 1
                created.append(archive.relative_dir(unit_dir))
    except KeyboardInterrupt:
        interrupted = True
        print("\nInterrupted - progress has been saved; re-run to resume.")
    finally:
        # Belt and braces, and the one place the skip path's advanced cursor is
        # written down: skipping an already-populated folder moves
        # highest_uid_seen in memory only, so without this a run of nothing but
        # skips would resume from where it started.
        storage.save_export_state(state)
        # Closing checkpoints the write-ahead log, so a finished run leaves one
        # file behind rather than three.
        storage.close_acquisition_store()
        # LOGOUT alone, never CLOSE: CLOSE on a read-write selection expunges
        # every message flagged \Deleted (RFC 3501 6.4.2). The mailbox is open
        # read-only, so it would remove nothing here - but this is the line
        # that would delete a user's mail if the selection ever stopped being
        # read-only, and LOGOUT already leaves the selected state without one.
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
    return created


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
    """Add message_id/in_reply_to/references to every export_metadata.json missing them."""
    stats = BackfillStats()
    for unit_dir in storage.list_unit_dirs():
        metadata_path = ArchiveStorage.unit_metadata_path(unit_dir)
        if not metadata_path.exists():
            continue
        stats.scanned += 1

        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"Warning: failed to parse {shown_path(metadata_path, storage.archive_root)}: {e}")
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
            print(f"Warning: failed to read {shown_path(eml_path, storage.archive_root)}: {e}")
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
    from email_to_disk.secrets import migrate_plaintext_password

    migrate_plaintext_password(DEFAULT_CONFIG_FILE)

    parser = argparse.ArgumentParser(description="Export emails from IMAP into OUTPUT_DIR.")
    parser.add_argument(
        "--archive-dir",
        "--dir",
        dest="dir",
        type=str,
        default=None,
        help="The archive this pipeline owns: where units are written and analysed",
    )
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

    settings = resolve_or_exit(overrides=build_overrides(args))

    if args.backfill_threading_headers:
        storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
        stats = backfill_threading_headers(storage)
        print(
            f"Backfilled threading headers: {stats.updated} updated, "
            f"{stats.already_present} already had them, {stats.missing_eml} missing "
            f"email.eml, {stats.unreadable} unreadable ({stats.scanned} scanned)."
        )
        return

    export_emails(settings)
