"""What makes two exported folders the same message.

Why this exists. A folder is named `(timestamp, subject, uid)`, and none of the
three is stable: the UID belongs to the server's namespace and is reissued when
UIDVALIDITY changes, and a message with no `Date` header gets a timestamp
invented from the clock. Both have forked this mailbox into two copies of one
message that every later stage then read as two ([bug 7](../../../docs/bugs/export.md)
and [bug 26](../../../docs/bugs/export.md) are the same bug from two angles).

Feature 5's answer: keep the readable folder name, and key *identity* on
something belonging to the message. Two signals, in the order they are trusted:

1. **`Message-ID`**, normalised. It is what the standard provides for exactly
   this, and it survives re-export, a UID reissue and a missing `Date`.
2. **A digest of the readable text**, when there is no usable `Message-ID` -
   absent or malformed often enough in the wild that the fallback is mandatory.

**A matching `Message-ID` alone is never enough to act on.** It is trivially
forgeable and some mailers reuse it, so a reader deciding "same message" must
check the content digest too. That is the rule `dedupe` already applies after
the fact; this applies it at export, before a duplicate exists.

**The digest is over the readable text, not the raw bytes.** Feature 5's page
proposed raw bytes; `duplicates.py` had already found why that is wrong, and the
shipped decision wins: two deliveries of one message routinely differ in
`Received` and `X-` headers, so hashing the envelope would make every real
duplicate look like a conflict.
"""

from __future__ import annotations

from collections.abc import Iterable
import hashlib
from pathlib import Path
import re

#: A Message-ID that is present but cannot mean anything. Some mailers emit a
#: literal placeholder rather than omitting the header.
_UNUSABLE_MESSAGE_IDS = {"", "<>", "<none>", "none", "null", "unknown"}

_ANGLE_BRACKETS = re.compile(r"^<(.*)>$", re.DOTALL)


def normalise_message_id(raw: str | None) -> str:
    """A comparable `Message-ID`, or "" when the header cannot carry identity.

    Angle brackets and surrounding whitespace are stripped, and case is left
    alone: the domain half is case-insensitive but the local half is not, and
    lowercasing the whole thing would merge two messages that differ only there.
    """
    text = (raw or "").strip()
    if not text:
        return ""
    match = _ANGLE_BRACKETS.match(text)
    if match:
        text = match.group(1).strip()
    if not text or text.lower() in _UNUSABLE_MESSAGE_IDS or " " in text:
        return ""
    return text


def digest_text(text: str) -> str:
    """A whitespace-normalised digest of readable text.

    Normalised because the same message re-fetched can differ in line wrapping
    and trailing space without differing in what it says.
    """
    return hashlib.sha256(" ".join((text or "").split()).encode("utf-8")).hexdigest()


def identity_for(
    message_id: str | None,
    body_text: str,
    *,
    subject: str = "",
    date_header: str = "",
    sender: str = "",
) -> str:
    """A stable key for this message: ``mid:...`` or ``sha256:...``.

    Prefixed so a reader of `export_metadata.json` can see which of the two
    signals was available without having to infer it from the shape of the
    value - the fallback is much weaker than the header, and a bare string would
    hide which one is in play.

    **The fallback digests more than the body, and the reason is a measured
    near-miss.** Hashing the body alone merged every message sharing one, which
    the export tests caught immediately: distinct messages with no `Message-ID`
    and a common body ("Danke", "OK", an identical notification under two
    subjects) became one folder, and the other was lost. The two failure
    directions are not symmetric - under-merging costs a duplicate that `dedupe`
    can find later, over-merging destroys a message - so the fallback errs
    towards distinct.

    ``date_header`` must be the header as sent, never a timestamp synthesised
    for a message that had none: that is unstable between runs and is the exact
    instability this identity exists to route around (bug 7).
    """
    normalised = normalise_message_id(message_id)
    if normalised:
        return f"mid:{normalised}"
    material = "\n".join(
        (subject or "", date_header or "", sender or "", body_text or "")
    )
    return f"sha256:{digest_text(material)}"


def digest_attachments(attachments: Iterable[tuple[str, bytes]]) -> str:
    """A digest of a message's attachments: each one's name and bytes, order ignored.

    Separate from the content digest on purpose (audit ACQ-3). Two invoices
    sent with one `Message-ID` and one covering text differ only by the PDF,
    and with attachments outside every signal the second overwrote the first.
    Folding attachments into ``content_digest`` would have redefined a value
    every existing export already stores, so that each one's next re-export
    read as "same identity, different content" and forked. An additional field
    leaves those values alone.

    Order-independent because the order of MIME parts says nothing about which
    message this is, and a repeated attachment counts twice: the entries are
    sorted, not de-duplicated. Name and bytes are hashed separately before they
    are joined, so neither can be shifted into the other.

    No attachments digests to a value, never "": "this message has none" is a
    recorded fact, and reading it as *unknown* would let a message without
    attachments match one with them.
    """
    entries = sorted(
        f"{hashlib.sha256(name.encode('utf-8', 'surrogatepass')).hexdigest()}"
        f":{hashlib.sha256(payload).hexdigest()}"
        for name, payload in attachments
    )
    return hashlib.sha256("\n".join(entries).encode("ascii")).hexdigest()


def same_message(
    identity: str,
    digest: str,
    other_identity: str,
    other_digest: str,
    *,
    attachments: str = "",
    other_attachments: str = "",
) -> bool:
    """Whether two exported messages may be treated as one.

    Both signals must agree. An identity match with a differing digest is the
    interesting finding rather than an obstacle - it means a `Message-ID` was
    reused or forged - and the caller is expected to keep both copies and say
    so, which is the same refusal `dedupe` makes.

    An unknown digest on either side (an older export that recorded none) does
    not block the match: the identity is the stronger signal and refusing every
    pre-feature-5 folder would make the index useless on exactly the archives
    that need it.

    ``attachments`` (``digest_attachments``) follows the same rule: it must
    agree when both sides recorded one, and an export written before the field
    existed is matched as it was before.
    """
    if not identity or identity != other_identity:
        return False
    if attachments and other_attachments and attachments != other_attachments:
        return False
    if not digest or not other_digest:
        return True
    return digest == other_digest


def digest_file(path: Path) -> str:
    """A digest of one file's bytes, read in chunks.

    Bytes, not text, because this has to work for a scan and a spreadsheet as
    well as a note - and unlike a mail body, an imported file has no envelope
    around it whose per-delivery headers would make two copies of one document
    differ. That was the reason `digest_text` normalises whitespace instead of
    hashing raw bytes; it does not apply here.

    An unreadable file digests to "", which callers must treat as *no signal*
    rather than as a value that can match another unreadable file.
    """
    digest = hashlib.sha256()
    try:
        with Path(path).open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
    except OSError:
        return ""
    return digest.hexdigest()


def identity_for_documents(files: dict[str, str]) -> str:
    """A stable key for a group of documents: ``sha256:...``, or "" for nothing.

    ``files`` maps filename to that file's digest. Both halves are folded in:
    the same bytes filed under a different name are a different unit (a folder
    is identified by what it holds *and* what those things are called), while
    reordering the files changes nothing, since the names are sorted first.

    Returns "" when no file could be read. An empty identity is refused by
    ``same_message`` and so can never merge two units - which is the behaviour
    wanted here, because "we could not read any of it" is not evidence that two
    folders are the same folder.
    """
    readable = {name: value for name, value in files.items() if value}
    if not readable:
        return ""
    material = "\n".join(f"{name}\n{readable[name]}" for name in sorted(readable))
    return f"sha256:{digest_text(material)}"
