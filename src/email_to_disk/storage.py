from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from email.parser import BytesParser
import email.utils
import fnmatch
import json
import os
from pathlib import Path

from email_to_disk.email_tools import EmailTools
from email_to_disk.provenance import read_manifest
from email_to_disk import timestamps

BODY_FILENAME = "message_body.txt"

#: What acquisition recorded about one unit. `export` is to IMAP what `import`
#: is to a directory ([feature 11](../../docs/features/11-directory-as-input-source.md)),
#: so the file that records what either of them did is named after neither.
UNIT_METADATA_FILENAME = "unit_metadata.json"
#: The name every mail export wrote before there was anything but mail. Read,
#: never written: renaming files in an existing archive would be a migration
#: with nothing to gain, and this costs one `exists()` on a path already stat-ed.
LEGACY_UNIT_METADATA_FILENAME = "export_metadata.json"


class UnitKind(str, Enum):
    """Where a unit came from.

    Recorded rather than inferred, but with a default that is safe *here* and
    would not be elsewhere: a unit with no recorded kind is MAIL, because until
    this field existed nothing but the mail exporter could create one. That is a
    fact about the history of this codebase, not a guess about the folder - which
    is why it is a default and not an UNKNOWN member.
    """

    MAIL = "mail"
    DOCUMENT = "document"
    CHAT = "chat"


@dataclass
class AnalysisUnit:
    """Everything the analysis stage reads for one unit of work.

    A unit is a group of related documents plus the metadata that identifies it:
    an exported message and its attachments, or an imported folder of files. The
    analysis stage never asks which - it reads ``source_documents()`` and the
    fields below, and both are populated the same way whatever acquired them.
    This is the type [feature 9](../../docs/features/09-source-abstraction.md)
    calls an analysis unit; it was already one, under a name that said mail.

    ``uid``/``subject``/``sent_at`` come from the recorded unit metadata when it
    exists (it is authoritative) and only fall back to parsing the folder name
    for archives written before that file did - see ``load_unit``.
    """

    unit_dir: Path
    unit_name: str
    date_str: str
    subject: str
    body_text: str
    documents: dict[str, str]
    uid: str = ""
    sent_at: str = ""
    sender: str = ""
    recipients: tuple[str, ...] = ()
    # RFC 5322 threading identifiers, normalised by mail_exporter (angle
    # brackets stripped - see mail_exporter.ThreadingHeaders). Empty when the
    # export predates this field, or when the message itself carried no such
    # header - both cases look identical here on purpose: neither is ever
    # fabricated, so "absent" always means the same thing.
    message_id: str = ""
    in_reply_to: tuple[str, ...] = ()
    references: tuple[str, ...] = ()
    #: What acquired this unit. Everything above is populated for mail; a unit
    #: from any other source leaves the mail-only fields empty rather than
    #: inventing them, and this field is how a reader tells "no header" from
    #: "no such thing as a header here".
    kind: UnitKind = UnitKind.MAIL

    def source_documents(self) -> dict[str, str]:
        """Filename -> text for every source a claim may be attributed to.

        The keys are exactly the values allowed in a ``SourceRef.file``, and
        the same mapping is what quote verification checks against, so a record
        can never cite something the model was not shown.
        """
        documents: dict[str, str] = {}
        if self.body_text:
            documents[BODY_FILENAME] = self.body_text
        documents.update(self.documents)
        return documents

    def header_participants(self) -> tuple:
        """Sender and recipients as ``Participant`` records, from the real headers.

        Ground truth, and free - so it is never left to the model. Stamped
        ``headers`` rather than left to the default, because the default is
        ``unrecorded`` and a reader must be able to tell "read off an envelope"
        from "we no longer know" (see ``ParticipantSource``).

        A unit with no envelope returns nothing here, which is correct and is
        not the end of the answer: its documents may still name people, and the
        model may report those - with a quote.
        """
        # Imported lazily: the analysis package imports this module.
        from email_to_disk.analysis.schema import (
            Participant,
            ParticipantRole,
            ParticipantSource,
        )

        headers = ParticipantSource.HEADERS.value
        participants = []
        if self.sender:
            name, address = _split_address(self.sender)
            participants.append(
                Participant(
                    name=name,
                    address=address,
                    role=ParticipantRole.SENDER.value,
                    provenance=headers,
                )
            )
        for recipient in self.recipients:
            name, address = _split_address(recipient)
            participants.append(
                Participant(
                    name=name,
                    address=address,
                    role=ParticipantRole.RECIPIENT.value,
                    provenance=headers,
                )
            )
        return tuple(participants)


def _split_address(value: str) -> tuple[str, str]:
    name, address = email.utils.parseaddr(value)
    return (name or address or value).strip(), address.strip()


EXPORT_STATE_SCHEMA_VERSION = 1


@dataclass
class ExportState:
    """Persisted IMAP export bookkeeping, stored as OUTPUT_DIR/export_state.json.

    ``uidvalidity`` is the server's UIDVALIDITY for ``folder`` at the time the
    UIDs below were recorded. If the server reports a different value, every
    stored UID refers to a different message and the whole state must be
    discarded (see ``mail_exporter.export_emails``).

    ``messages`` maps a UID (as a string, because JSON object keys are always
    strings) to the exported folder path *relative to* the mailbox root, so the
    mailbox stays movable.
    """

    schema_version: int = EXPORT_STATE_SCHEMA_VERSION
    server: str = ""
    folder: str = ""
    uidvalidity: int | None = None
    highest_uid_seen: int = 0
    messages: dict[str, str] = field(default_factory=dict)
    #: Message identity -> exported folder, relative to the mailbox root. The
    #: UID map above answers "have I fetched this UID", which is a question
    #: about the server; this answers "do I already have this message", which is
    #: a question about the message and survives a UID namespace being reissued
    #: or a Date-less message being re-exported (feature 5, bugs 7 and 26).
    #:
    #: Not covered by ``schema_version``: it defaults to empty, an older state
    #: file loads without it, and it fills in as messages are exported. Bumping
    #: the version would invalidate the whole state and force a full re-export
    #: to gain an index that can be rebuilt from the folders themselves.
    identities: dict[str, str] = field(default_factory=dict)
    failed_uids: list[int] = field(default_factory=list)
    last_run: str | None = None

    def matches(self, server: str, folder: str, uidvalidity: int | None) -> bool:
        """True when this state was recorded for the same mailbox and UID namespace."""
        return (
            self.schema_version == EXPORT_STATE_SCHEMA_VERSION
            and self.server == server
            and self.folder == folder
            and uidvalidity is not None
            and self.uidvalidity == uidvalidity
        )

    def record_success(self, uid: int, relative_dir: str) -> None:
        self.messages[str(uid)] = relative_dir
        self.highest_uid_seen = max(self.highest_uid_seen, uid)
        if uid in self.failed_uids:
            self.failed_uids.remove(uid)

    def record_failure(self, uid: int) -> None:
        self.messages.pop(str(uid), None)
        self.highest_uid_seen = max(self.highest_uid_seen, uid)
        if uid not in self.failed_uids:
            self.failed_uids.append(uid)

    def path_for(self, uid: int) -> str | None:
        return self.messages.get(str(uid))

    def record_identity(self, identity: str, relative_dir: str) -> None:
        if identity:
            self.identities[identity] = relative_dir

    def path_for_identity(self, identity: str) -> str | None:
        return self.identities.get(identity) if identity else None


CONVERSION_HISTORY_SCHEMA_VERSION = 1

HISTORY_FILENAME = "conversion_history.json"
LEGACY_HISTORY_FILENAME = "pdf_conversion_history.json"

ANALYSIS_FILENAME = "analysis.json"
EMAIL_SUMMARY_FILENAME = "email_summary.md"
MASTER_TIMELINE_FILENAME = "MASTER_TIMELINE.md"
# Where the per-month timeline shards live, under the archive root. No
# underscore in the name on purpose: `list_unit_dirs` matches any directory
# with one, so `timeline_shards` would be walked as though it were a unit.
TIMELINE_DIRNAME = "timeline"
# Written by `summarize --explain`, at the mailbox root and never inside an
# email folder: a .md file next to the sources becomes a source on the next run,
# which is the "summarized its own summary" failure recorded below.
EXPLAIN_FILENAME = "EXPLAIN.md"

# Everything the analysis stage itself writes. This is the single list the
# input-exclusion rules are derived from, so there is no second place to update
# when a stage starts writing something new.
#
# Getting this wrong is not cosmetic: the summarizer used to exclude
# ``summary.md``/``summary_*`` while writing ``email_summary.md``, so a second
# run fed the model its own previous summary and summarized the summary.
ANALYSIS_OUTPUT_NAMES = frozenset(
    {
        ANALYSIS_FILENAME,
        EMAIL_SUMMARY_FILENAME,
        MASTER_TIMELINE_FILENAME,
        EXPLAIN_FILENAME,
        # Names earlier versions of this pipeline used.
        "summary.md",
    }
)
ANALYSIS_OUTPUT_PREFIXES = ("summary_",)

# Files this pipeline writes into a mailbox. They are never attachments, so
# extraction must never treat one as an input - see is_pipeline_output below.
PIPELINE_OUTPUT_NAMES = frozenset(
    {
        "email.eml",
        BODY_FILENAME,
        "message_body.html",
        UNIT_METADATA_FILENAME,
        LEGACY_UNIT_METADATA_FILENAME,
        "export_state.json",
        HISTORY_FILENAME,
        LEGACY_HISTORY_FILENAME,
        *ANALYSIS_OUTPUT_NAMES,
    }
)

# Whole extensions the pipeline owns.
#
# ``.md`` is the important one: every Markdown file inside a mailbox is
# something we wrote (an ``X.pdf.md`` sidecar, a summary, a translation), and a
# genuine Markdown *attachment* is indistinguishable from one by name. Excluding
# the extension wholesale is what makes "a sidecar can never be re-converted
# into a sidecar of a sidecar" true by construction rather than by luck, and it
# also covers whatever the later analysis waves decide to name their output.
# ``.json`` and ``.eml`` are likewise pipeline bookkeeping, and no extractor
# claims them anyway.
PIPELINE_OUTPUT_SUFFIXES = frozenset({".md", ".json", ".eml", ".tmp"})


def atomic_write_text(path: Path, content: str) -> Path:
    """Write ``content`` to ``path`` so an interrupt cannot leave it truncated.

    Every artifact this pipeline writes is a file some later run reads back, and
    a run over thousands of messages is interrupted routinely - by a timeout, a
    lid closing, a Ctrl-C when a generation is taking too long. A bare
    ``write_text`` that is cut halfway leaves valid-looking JSON prefix or half a
    Markdown document; the temp-file-and-rename below leaves either the old file
    or the new one, never a blend of the two.

    The temp file is a sibling so the rename stays on one filesystem, where it
    is atomic; ``/tmp`` would not be.
    """
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)
    return path


def is_broken_symlink(path: Path) -> bool:
    """A symlink whose target does not exist."""
    return path.is_symlink() and not path.exists()


def _is_convertible_entry(path: Path) -> bool:
    """A regular file, or a dangling symlink that is shaped like one.

    ``Path.is_file()`` follows a symlink and answers False for a broken one, so
    a bare ``is_file()`` filter drops it before any extractor sees it: not
    converted, not counted in ``total_found``, and - unlike every other failure
    in this pipeline, which produces a failed ``ConversionRecord`` - not
    reported either. It is the one way an attachment can go missing in silence.
    Admitting it here lets it travel the normal path and be recorded as the
    failure it is.
    """
    return path.is_file() or is_broken_symlink(path)


def _stable_path(path: Path) -> Path:
    """``resolve()`` for a real file; the link's own path for a broken symlink.

    Resolving a dangling link would report the *target* it points at, which is
    a name that exists nowhere - the useful thing to name in an error is the
    entry actually sitting in the mailbox.
    """
    return path.absolute() if is_broken_symlink(path) else path.resolve()


def is_pipeline_output(path: Path) -> bool:
    """True when ``path`` is something this pipeline wrote, rather than an attachment."""
    path = Path(path)
    name = path.name
    if name.startswith("."):
        return True
    if name in PIPELINE_OUTPUT_NAMES:
        return True
    return path.suffix.lower() in PIPELINE_OUTPUT_SUFFIXES


def is_generated_markdown(
        name: str,
        sibling_names: Iterable[str] = (),
        translation_languages: Iterable[str] = (),
        recorded_names: Iterable[str] = (),
        input_names: Iterable[str] = (),
) -> bool:
    """True when a Markdown file in an email folder is pipeline output, not input.

    The rules, in order. **Records first, guesses after** - a record says where
    the file came from, and no amount of name-shape resemblance outranks that:

    1c. A name acquisition recorded as a document it *brought in* is an input,
       whatever it is named. This is what unblocks
       [feature 12](../../docs/features/12-text-and-markdown-as-input.md): in a
       mailbox, whether a `.md` is ours can only be guessed from its name; at
       import time it is simply known. It is checked before the reserved names
       below because import copies a user's file in under whatever name it had -
       an imported ``summary_2021.md`` is that user's document, and reading it
       as ours dropped it from the analysis in silence.
    1b. A name the folder's own sidecar manifest claims (see ``provenance.py``)
       is rule 2 with longer reach: a recorded sidecar is an *input*, and the
       record recognises one whose attachment has since been deleted, which
       rule 2 cannot. Its absence settles nothing - an archive converted before
       the manifest existed has none, so the rules below decide exactly what
       they decided before. Behind 1c because a manifest row can itself be
       wrong: it is written by inference over an existing folder, whereas
       acquisition wrote down what it copied.
    1. A known generated name (``analysis.json`` never reaches here, but
       ``email_summary.md`` and the legacy ``summary.md`` do), or a legacy
       ``summary_*`` name. These are ours by construction - but only for a file
       no record accounts for, which is why the two record rules come first.
    2. A file that is the sidecar of an attachment sitting in the same folder is
       an *input*, full stop - the only thing that can still disqualify it is
       being a *superseded legacy sidecar*: after a re-conversion a folder can
       hold both ``report.md`` (old naming) and ``report.pdf.md`` (new), which
       would feed the model the same text twice, and the new name wins.
    3. A translation: ``translator`` writes ``<stem>_<Language>.md``, so a file
       whose stem ends in ``_<configured language>``, or whose stem minus its
       last ``_segment`` names a sibling that is itself a sidecar, is derived
       output.

    Rule 2 comes before rule 3 on purpose. Inferring "this markdown is a
    translation of that one" from name shape alone declared ``Angebot_final.md``
    a translation of ``Angebot.md`` and ``Rechnung_2.md`` - a name the exporter
    itself produces for the second same-named attachment - a translation of
    ``Rechnung.md``, dropping a whole document from the analysis without a word.
    A file that demonstrably belongs to an attachment on disk is never derived
    output, and the shape rule now additionally requires its supposed source to
    be a sidecar rather than any sibling that happens to end in ``.md``.

    With neither record supplied - every caller reading an archive written
    before they existed - the name rules decide exactly what they always did.
    """
    if not name.endswith(".md"):
        return False
    sibling_names = set(sibling_names)
    if name in set(input_names):
        # Recorded by acquisition as a document it copied in, so this is not a
        # judgement about the name at all - it is a fact about where the file
        # came from. Nothing below can reach it: `Angebot_final.md` beside
        # `Angebot.md` looks exactly like a translation, which is how bug 19
        # dropped a real document, and an imported `summary_2021.md` looks
        # exactly like one of ours.
        return False
    if name in set(recorded_names):
        # A recorded sidecar is an INPUT - it holds the extracted text of an
        # attachment, which is the only form in which that attachment ever
        # reaches the model. The record adds nothing to rule 2 except reach: it
        # recognises a sidecar whose attachment has since been deleted, which
        # rule 2 cannot see. The superseded-legacy exception still applies, for
        # the same reason it applies there - two sidecars of one attachment
        # would feed the model the same text twice.
        return _is_superseded_legacy_sidecar(name, sibling_names)
    if name in ANALYSIS_OUTPUT_NAMES or name.startswith(ANALYSIS_OUTPUT_PREFIXES):
        return True

    if _sidecar_sources(name, sibling_names):
        return _is_superseded_legacy_sidecar(name, sibling_names)

    stem = name[:-3]
    for language in translation_languages:
        if language and stem.endswith(f"_{language}"):
            return True

    base, separator, _suffix = stem.rpartition("_")
    source = f"{base}.md"
    return bool(separator) and source in sibling_names and bool(
        _sidecar_sources(source, sibling_names)
    )


def is_attachment_sidecar(name: str, sibling_names: Iterable[str] = ()) -> bool:
    """True when this Markdown file holds the extracted text of an attachment on disk.

    The public form of rule 2 above, for callers that need the rule on its own
    rather than as part of the "is this generated?" verdict - the translator
    uses it to refuse to write over extracted text, where a *superseded* legacy
    sidecar still counts as extracted text even though ``is_generated_markdown``
    is willing to drop it as a duplicate input.
    """
    if not name.endswith(".md"):
        return False
    return bool(_sidecar_sources(name, set(sibling_names)))


def _sidecar_sources(name: str, sibling_names: set[str]) -> set[str]:
    """The attachments in this folder that ``name`` is the sidecar of.

    Both namings count: the current ``report.pdf`` -> ``report.pdf.md`` and the
    legacy ``report.pdf`` -> ``report.md`` that existing mailboxes are full of.
    """
    stem = name[:-3]
    return {
        other
        for other in sibling_names
        if not other.endswith(".md")
        and (other == stem or Path(other).with_suffix(".md").name == name)
    }


def _is_superseded_legacy_sidecar(name: str, sibling_names: set[str]) -> bool:
    """``letter.md`` is superseded when ``letter.docx`` and ``letter.docx.md`` both exist."""
    stem = name[:-3]
    if "." in stem:
        return False  # already a new-style X.ext.md sidecar
    prefix = f"{stem}."
    return any(
        other.startswith(prefix) and not other.endswith(".md") and f"{other}.md" in sibling_names
        for other in sibling_names
    )


def _parse_folder_name(folder_name: str) -> tuple[str, str, str, str]:
    """Best-effort ``(uid, subject, sent_at, date_str)`` from a folder name.

    Only a fallback for archives exported before ``export_metadata.json``
    existed. It cannot be made correct: the folder name is
    ``<date>_<time>_<subject>_<uid>`` and a subject containing an underscore is
    indistinguishable from the separators around it.
    """
    parts = folder_name.split("_")
    if len(parts) >= 2 and len(parts[1]) >= 4:
        date_str = f"{parts[0]} {parts[1][:2]}:{parts[1][2:]}"
        sent_at = f"{parts[0]}T{parts[1][:2]}:{parts[1][2:]}"
    else:
        date_str = "Unknown Date"
        sent_at = ""
    subject = " ".join(parts[2:-1]) if len(parts) >= 4 else folder_name
    uid = parts[-1] if len(parts) >= 4 else ""
    return uid, subject, sent_at, date_str


def _display_date(sent_at: str) -> str:
    try:
        return timestamps.readable(datetime.fromisoformat(sent_at))
    except ValueError:
        return sent_at


def _identify_message(folder_name: str, metadata: dict | None) -> tuple[str, str, str, str]:
    """``(uid, subject, sent_at, date_str)``, preferring ``export_metadata.json``.

    The metadata file carries the authoritative uid, subject and date, so a
    subject containing an underscore (or a ``_`` inside a sanitised filename)
    survives intact instead of being shredded by folder-name splitting.
    """
    uid, subject, sent_at, date_str = _parse_folder_name(folder_name)
    if not metadata:
        return uid, subject, sent_at, date_str

    meta_uid = metadata.get("uid")
    if meta_uid not in (None, ""):
        uid = str(meta_uid)
    meta_subject = metadata.get("subject")
    if meta_subject not in (None, ""):
        subject = str(meta_subject)
    meta_date = metadata.get("date")
    if meta_date not in (None, ""):
        sent_at = str(meta_date)
        date_str = _display_date(sent_at)
    return uid, subject, sent_at, date_str


#: The keys acquisition writes its file list under. ``import``/``import-chat``
#: record ``documents``; the mail exporter has always recorded ``attachments``,
#: and it is the same fact about the same kind of file - so the write path can
#: no longer claim a user's attachment just because the importers happened to
#: be the ones whose key was read.
RECORDED_INPUT_KEYS = ("documents", "attachments")


def _recorded_input_names(metadata: dict | None) -> frozenset[str]:
    """Files acquisition recorded as documents it brought into this unit.

    Only a positive record counts, as everywhere else in this codebase: a unit
    with neither list makes no claim, and every mail folder exported before
    ``attachments`` was recorded is exactly that - so nothing about how such an
    archive is read changes by adding this.
    """
    if not metadata:
        return frozenset()
    found: set[str] = set()
    for key in RECORDED_INPUT_KEYS:
        names = metadata.get(key)
        if not isinstance(names, list):
            continue
        for name in names:
            if isinstance(name, str) and name:
                # A record may carry a relative path; what every caller matches
                # against is a sibling's name.
                found.add(Path(name).name)
    return frozenset(found)


def _read_unit_kind(metadata: dict | None) -> UnitKind:
    """What acquired this unit, from its recorded metadata.

    An absent or unrecognised value reads as MAIL rather than raising: every
    unit written before this field existed is mail, and a kind this version has
    never heard of is a unit written by a later one - in which case the mail
    fields it does understand are still the ones it will read. Refusing the
    folder outright would make a newer archive unreadable to answer a question
    that has a safe answer.
    """
    if not metadata:
        return UnitKind.MAIL
    try:
        return UnitKind(str(metadata.get("kind", "")) or UnitKind.MAIL.value)
    except ValueError:
        return UnitKind.MAIL


def _read_threading(metadata: dict | None) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """``(message_id, in_reply_to, references)`` from ``export_metadata.json``.

    Absent for every archive exported before this field existed, and for any
    message that genuinely carried no such header - both read back as "" /
    () here, never as an error. A value of the wrong JSON type (a hand-edited
    or corrupted file) is treated the same way rather than raised: this is
    read-only display/join data, not something worth failing an export over.
    """
    if not metadata:
        return "", (), ()
    message_id = metadata.get("message_id")
    message_id = message_id if isinstance(message_id, str) else ""
    in_reply_to = metadata.get("in_reply_to")
    in_reply_to = tuple(in_reply_to) if isinstance(in_reply_to, list) else ()
    references = metadata.get("references")
    references = tuple(references) if isinstance(references, list) else ()
    return message_id, in_reply_to, references


def _read_addresses(eml_path: Path) -> tuple[str, tuple[str, ...]]:
    """Sender and recipients from the stored ``.eml``, headers only.

    Headers are ground truth for who wrote to whom, so they are read from the
    message rather than left to the model to guess at.
    """
    if not eml_path.exists():
        return "", ()
    try:
        with eml_path.open("rb") as handle:
            msg = BytesParser().parse(handle, headersonly=True)
    except (OSError, ValueError) as e:
        print(f"Warning: failed to read headers from {eml_path.name}: {e}")
        return "", ()

    sender = EmailTools.decode_header_str(msg.get("From"))
    recipients: list[str] = []
    for header in ("To", "Cc"):
        decoded = EmailTools.decode_header_str(msg.get(header))
        if not decoded:
            continue
        for name, address in email.utils.getaddresses([decoded]):
            entry = f"{name} <{address}>" if name and address else (address or name)
            if entry and entry not in recipients:
                recipients.append(entry)
    return sender, tuple(recipients)


@dataclass
class ConversionRecord:
    """One attachment's conversion outcome.

    ``extractor`` names the extractor that ran (see
    ``email_to_disk.extractors.registry``) and ``used_ocr`` says whether the
    text came from OCR rather than a real text layer - later stages care,
    because OCR output is much less trustworthy.

    The field order matches the legacy ``PDFConversionRecord`` so positional
    construction still works; ``pdf_path``/``md_path`` remain readable as
    deprecated properties.
    """

    source_path: str
    sidecar_path: str
    status: str  # 'converted', 'skipped', 'failed'
    timestamp: str
    error_message: str | None = None
    extractor: str | None = None
    used_ocr: bool = False
    page_count: int | None = None

    @property
    def pdf_path(self) -> str:
        """Deprecated alias for ``source_path``."""
        return self.source_path

    @property
    def md_path(self) -> str:
        """Deprecated alias for ``sidecar_path``."""
        return self.sidecar_path

    @classmethod
    def from_dict(cls, data: dict) -> "ConversionRecord":
        """Build a record from either the current or the legacy JSON shape."""
        return cls(
            source_path=str(data.get("source_path") or data.get("pdf_path") or ""),
            sidecar_path=str(data.get("sidecar_path") or data.get("md_path") or ""),
            status=str(data.get("status", "failed")),
            timestamp=str(data.get("timestamp", "")),
            error_message=data.get("error_message"),
            extractor=data.get("extractor"),
            used_ocr=bool(data.get("used_ocr", False)),
            page_count=data.get("page_count"),
        )


@dataclass
class ConversionHistory:
    schema_version: int = CONVERSION_HISTORY_SCHEMA_VERSION
    last_run: str | None = None
    total_found: int = 0
    converted: int = 0
    skipped: int = 0
    failed: int = 0
    records: list[ConversionRecord] = field(default_factory=list)

    def counts_by_extractor(self) -> dict[str, dict[str, int]]:
        """Per-extractor tallies: ``{name: {converted, skipped, failed, ocr}}``."""
        totals: dict[str, dict[str, int]] = {}
        for rec in self.records:
            name = rec.extractor or "unknown"
            bucket = totals.setdefault(
                name, {"converted": 0, "skipped": 0, "failed": 0, "ocr": 0}
            )
            if rec.status in bucket:
                bucket[rec.status] += 1
            if rec.used_ocr:
                bucket["ocr"] += 1
        return totals


# Deprecated aliases kept so existing imports keep working.
PDFConversionRecord = ConversionRecord
PDFHistory = ConversionHistory


class ArchiveStorage:

    def __init__(self, base_dir: str | Path):
        self.base_path = Path(base_dir).resolve()
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.history_file = self.base_path / HISTORY_FILENAME
        self.legacy_history_file = self.base_path / LEGACY_HISTORY_FILENAME
        self.export_state_file = self.base_path / "export_state.json"

    def load_export_state(self) -> ExportState:
        """Load the IMAP export state, returning an empty one if absent or unreadable."""
        if not self.export_state_file.exists():
            return ExportState()
        try:
            data = json.loads(self.export_state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"Warning: failed to parse {self.export_state_file.name}: {e}")
            return ExportState()
        if not isinstance(data, dict):
            return ExportState()

        messages = data.get("messages")
        identities = data.get("identities")
        failed = data.get("failed_uids")
        return ExportState(
            schema_version=int(data.get("schema_version", 0)),
            server=str(data.get("server", "")),
            folder=str(data.get("folder", "")),
            uidvalidity=data.get("uidvalidity"),
            highest_uid_seen=int(data.get("highest_uid_seen", 0)),
            messages={str(k): str(v) for k, v in messages.items()} if isinstance(messages, dict) else {},
            identities=(
                {str(k): str(v) for k, v in identities.items()}
                if isinstance(identities, dict)
                else {}
            ),
            failed_uids=[int(u) for u in failed] if isinstance(failed, list) else [],
            last_run=data.get("last_run"),
        )

    def save_export_state(self, state: ExportState) -> Path:
        """Write the export state atomically so an interrupt cannot truncate it."""
        state.schema_version = EXPORT_STATE_SCHEMA_VERSION
        state.last_run = timestamps.now()
        return atomic_write_text(self.export_state_file, json.dumps(asdict(state), indent=2))

    def clear_export_state(self) -> None:
        self.export_state_file.unlink(missing_ok=True)

    def relative_dir(self, path: Path) -> str:
        """Path relative to the mailbox root, for storage in export_state.json."""
        try:
            return str(Path(path).resolve().relative_to(self.base_path))
        except ValueError:
            return str(path)

    def unit_dir_is_populated(self, relative_dir: str) -> bool:
        """True when a previously exported message directory still exists and has content."""
        candidate = self.base_path / relative_dir
        return candidate.is_dir() and any(candidate.iterdir())

    def existing_unit_dir(self, relative_dir: str) -> Path | None:
        """The folder a message was exported into last time, if it is still there.

        Used to re-export a message *into its own folder* rather than deriving
        a fresh name. The derived name embeds a timestamp, and a message with
        no Date header has one synthesised from the clock, so re-deriving gives
        the same message a second folder every minute (bug 7).
        """
        candidate = self.base_path / relative_dir
        return candidate if candidate.is_dir() else None

    def create_unit_dir(
            self, msg_date: datetime, subject: str, msg_id_str: str
    ) -> Path:
        month_folder = msg_date.strftime("%Y-%m")
        time_stamp = msg_date.strftime("%Y-%m-%d_%H%M")
        sanitized_subj = EmailTools.sanitize_filename(subject)

        email_folder = (
                self.base_path
                / month_folder
                / f"{time_stamp}_{sanitized_subj}_{msg_id_str}"
        )
        email_folder.mkdir(parents=True, exist_ok=True)
        return email_folder

    SUPERSEDED_DIR_PREFIX = ".superseded-"

    def supersede_unit_dirs(self, relative_dirs: Iterable[str], label: str) -> Path | None:
        """Move already-exported message folders into a hidden holding area.

        Used when the UIDs those folders were named after stop meaning anything
        (a UIDVALIDITY change): the same messages are about to be re-exported
        under new names, and the old folders would otherwise stay on disk as a
        second, invisible copy of the mailbox that every later stage still reads
        - so every event in it would be counted twice.

        Only folders this pipeline recorded in ``export_state.json`` are moved,
        and nothing is ever deleted. Hidden directories are skipped by
        ``list_unit_dirs`` and ``find_convertible_attachments``, so the copy is
        out of the pipeline while staying available to the user.

        Returns the holding directory, or None when there was nothing to move.
        """
        holding = self.base_path / f"{self.SUPERSEDED_DIR_PREFIX}{label}"
        moved = 0
        for relative in relative_dirs:
            source = self.base_path / relative
            if not source.is_dir():
                continue
            destination = holding / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                destination = EmailTools.unique_path(destination.parent, destination.name)
            try:
                source.rename(destination)
            except OSError as e:
                print(f"Warning: could not move {relative} aside: {e}")
                continue
            moved += 1
        if not moved:
            return None
        print(f"Moved {moved} superseded message folder(s) into {holding.name}/.")
        return holding

    def _is_hidden(self, path: Path) -> bool:
        """True when any component below the mailbox root starts with a dot."""
        try:
            relative = Path(path).resolve().relative_to(self.base_path)
        except ValueError:
            return False
        return any(part.startswith(".") for part in relative.parts)

    def list_unit_dirs(self) -> list[Path]:
        """Every exported message folder, without walking what is inside them.

        A message folder holds attachments, converted Markdown and sidecars,
        and none of those can contain another message - so the walk stops at
        each match instead of descending. ``rglob("*_*")`` did descend, which
        cost a full enumeration of the archive at the start of every stage that
        calls this; on a synced volume that is minutes before any work begins,
        and it also returned attachment subfolders whose names happen to carry
        an underscore.

        Still a walk rather than a fixed two-level scan: the layout is
        ``<root>/<YYYY-MM>/<message>`` today, and finding messages should not
        be the thing that breaks if that ever changes.
        """
        found: list[Path] = []
        for dirpath, dirnames, _ in os.walk(self.base_path):
            # Hidden directories are the superseded holding areas; skipping
            # them here also keeps os.walk out of them entirely.
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            matched = [d for d in dirnames if "_" in d]
            for name in matched:
                found.append(Path(dirpath) / name)
            dirnames[:] = [d for d in dirnames if d not in set(matched)]
        return sorted(found)

    def load_unit(
            self,
            unit_dir: Path,
            translation_languages: Iterable[str] = (),
    ) -> AnalysisUnit | None:
        """Load one message's analysable text, metadata, and headers.

        Only genuine *inputs* are collected: attachment sidecars and the message
        body. Anything this pipeline generated - ``analysis.json``,
        ``email_summary.md``, translations - is excluded, so a second run can
        never analyse its own output (see ``is_generated_markdown``).

        ``translation_languages`` names the configured translation languages so
        ``report.pdf_German.md`` is recognised even when its source sidecar has
        since been deleted.
        """
        if not unit_dir.is_dir():
            return None

        body_file = unit_dir / BODY_FILENAME
        body_text = (
            body_file.read_text(encoding="utf-8", errors="ignore")
            if body_file.exists()
            else ""
        )

        sibling_names = {p.name for p in unit_dir.iterdir()}
        recorded = read_manifest(unit_dir)
        metadata = self.load_unit_metadata(unit_dir)
        brought_in = _recorded_input_names(metadata)
        documents = {}
        for md_file in sorted(unit_dir.glob("*.md")):
            if is_generated_markdown(
                md_file.name, sibling_names, translation_languages, recorded, brought_in
            ):
                continue
            documents[md_file.name] = md_file.read_text(
                encoding="utf-8", errors="ignore"
            )

        if not body_text and not documents:
            return None

        folder_name = unit_dir.name
        uid, subject, sent_at, date_str = _identify_message(folder_name, metadata)
        sender, recipients = _read_addresses(unit_dir / "email.eml")
        message_id, in_reply_to, references = _read_threading(metadata)
        kind = _read_unit_kind(metadata)

        return AnalysisUnit(
            unit_dir=unit_dir,
            unit_name=folder_name,
            date_str=date_str,
            subject=subject,
            body_text=body_text,
            documents=documents,
            uid=uid,
            sent_at=sent_at,
            sender=sender,
            recipients=recipients,
            message_id=message_id,
            in_reply_to=in_reply_to,
            references=references,
            kind=kind,
        )

    @staticmethod
    def unit_metadata_path(unit_dir: Path) -> Path:
        """Where this unit's metadata is, preferring the current name.

        Returns the current name when neither file exists, so a caller writing
        metadata writes the new one and a caller reading gets a path whose
        ``exists()`` is the honest answer.
        """
        current = unit_dir / UNIT_METADATA_FILENAME
        if current.exists():
            return current
        legacy = unit_dir / LEGACY_UNIT_METADATA_FILENAME
        return legacy if legacy.exists() else current

    @staticmethod
    def load_unit_metadata(unit_dir: Path) -> dict | None:
        path = ArchiveStorage.unit_metadata_path(unit_dir)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            print(f"Warning: failed to parse {path.name} in {unit_dir.name}: {e}")
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def recorded_input_names(unit_dir: Path) -> frozenset[str]:
        """What acquisition recorded as files it brought into ``unit_dir``.

        The write paths need this as well as the read path: a name in here is a
        user's document, so it is neither a sidecar of anything nor a legal
        target to write a sidecar onto. Empty when the folder has no metadata,
        which is the "no claim" case every rule that consults it falls back from.
        """
        return _recorded_input_names(ArchiveStorage.load_unit_metadata(Path(unit_dir)))

    def find_convertible_attachments(
            self, suffixes: Iterable[str] | None = None
    ) -> list[Path]:
        """Every attachment under the mailbox that some extractor can convert.

        ``suffixes`` defaults to the suffix set of the default extractor
        registry, so registering a new extractor is enough to make its format
        discoverable - there is no second list to update.

        Pipeline outputs (``*.md`` sidecars, ``email.eml``, ``export_state.json``,
        ``conversion_history.json``, ``MASTER_TIMELINE.md``, dotfiles, ...) are
        excluded unconditionally; see ``is_pipeline_output``.
        """
        if suffixes is None:
            # Imported lazily: the extractors package imports this module, so a
            # module-level import here would be circular.
            from email_to_disk.extractors.registry import default_registry

            suffixes = default_registry().suffixes()
        wanted = {s.lower() for s in suffixes}

        found = [
            _stable_path(p)
            for p in self.base_path.rglob("*")
            if _is_convertible_entry(p)
            and p.suffix.lower() in wanted
            and not is_pipeline_output(p)
            # A hidden *directory* hides its contents too, which is what keeps a
            # superseded export from being converted a second time.
            and not self._is_hidden(p)
        ]
        return sorted(found)

    def find_pdf_attachments(self) -> list[Path]:
        """Deprecated: use ``find_convertible_attachments``. PDFs only."""
        return self.find_convertible_attachments(suffixes={".pdf"})

    def find_markdown_files(
            self,
            patterns: list[str] | None = None,
            exclude_patterns: list[str] | None = None,
    ) -> list[Path]:
        """Find Markdown files matching glob patterns and excluding specified patterns.

        Hidden paths are skipped, so a superseded export parked in
        ``.superseded-<label>/`` stays out of the pipeline (see
        ``supersede_unit_dirs``) instead of being translated a second time.
        This matched ``find_convertible_attachments``, which has always excluded
        them; the asymmetry meant a UIDVALIDITY change quietly doubled the
        translate stage's work and wrote new output into a folder meant to be
        inert.
        """
        all_md = sorted(
            p.resolve()
            for p in self.base_path.rglob("*.md")
            if not self._is_hidden(p)
        )
        if not patterns and not exclude_patterns:
            return all_md

        matched = []
        for p in all_md:
            # Check inclusion filters
            if patterns:
                is_match = any(
                    fnmatch.fnmatch(p.name, pat) or fnmatch.fnmatch(p.name.lower(), pat.lower())
                    for pat in patterns
                )
            else:
                is_match = True

            # Check exclusion filters
            if is_match and exclude_patterns:
                is_excluded = any(
                    fnmatch.fnmatch(p.name, pat) or fnmatch.fnmatch(p.name.lower(), pat.lower())
                    for pat in exclude_patterns
                )
                if is_excluded:
                    is_match = False

            if is_match:
                matched.append(p)
        return matched

    def get_unconverted_or_failed_attachments(
            self, suffixes: Iterable[str] | None = None
    ) -> list[Path]:
        """Attachments with no usable sidecar yet (new or legacy name)."""
        return [
            path
            for path in self.find_convertible_attachments(suffixes)
            if self.existing_sidecar_for(path) is None
        ]

    def get_unconverted_or_failed_pdfs(self) -> list[Path]:
        """Deprecated: use ``get_unconverted_or_failed_attachments``."""
        return self.get_unconverted_or_failed_attachments(suffixes={".pdf"})

    def resolve_full_path(self, record_path: str) -> Path:
        p = Path(record_path)
        if p.is_absolute():
            return p
        return (self.base_path / p).resolve()

    def resolve_full_pdf_path(self, record_path: str) -> Path:
        """Deprecated alias for ``resolve_full_path``."""
        return self.resolve_full_path(record_path)

    @staticmethod
    def sidecar_path_for(attachment_path: Path) -> Path:
        """Markdown sidecar name for an attachment: ``report.pdf`` -> ``report.pdf.md``.

        The suffix is *appended*, not replaced. Replacing it (the old
        ``with_suffix('.md')`` behaviour) collapsed ``report.pdf`` and
        ``report.docx`` in the same folder onto a single ``report.md``, so
        whichever converted second silently destroyed the other's text.
        """
        attachment_path = Path(attachment_path)
        return attachment_path.with_name(attachment_path.name + ".md")

    @staticmethod
    def legacy_sidecar_path_for(attachment_path: Path) -> Path:
        """The pre-fix sidecar name: ``report.pdf`` -> ``report.md``.

        Only ever *read*, never written - see ``existing_sidecar_for``.
        """
        return Path(attachment_path).with_suffix(".md")

    @staticmethod
    def get_md_path_for_pdf(pdf_path: Path) -> Path:
        """Deprecated alias for ``sidecar_path_for``."""
        return ArchiveStorage.sidecar_path_for(pdf_path)

    @staticmethod
    def existing_sidecar_for(attachment_path: Path) -> Path | None:
        """The sidecar already on disk for this attachment, or None.

        Checks the current ``X.pdf.md`` name first, then falls back to the
        legacy ``X.md`` name. An existing mailbox is full of legacy sidecars,
        and treating them as already-converted is what stops an upgrade from
        re-running OCR over somebody's whole archive. Legacy files are left
        exactly where they are - nothing is auto-renamed.

        A zero-byte sidecar does not count as converted, matching the previous
        behaviour.

        A candidate acquisition recorded as a document it brought in is not a
        sidecar of anything, however its name reads. The legacy name is the one
        this matters for: a user's own ``report.md`` beside ``report.pdf`` was
        accepted as that PDF's extracted text, so ``convert`` reported a skip
        and wrote a manifest row saying the user's document was our output -
        after which ``--force`` was entitled to drop it as a superseded legacy
        sidecar. Without unit metadata nothing is claimed and the answer is
        exactly what it was before.
        """
        attachment_path = Path(attachment_path)
        brought_in = ArchiveStorage.recorded_input_names(attachment_path.parent)
        for candidate in (
            ArchiveStorage.sidecar_path_for(attachment_path),
            ArchiveStorage.legacy_sidecar_path_for(attachment_path),
        ):
            if candidate.name in brought_in:
                continue
            if candidate.exists() and candidate.stat().st_size > 0:
                return candidate
        return None

    def load_history(self) -> ConversionHistory:
        """Load the conversion history, migrating the legacy file if needed.

        Order: the current ``conversion_history.json``, then a transparent
        migration of a legacy ``pdf_conversion_history.json``, then a dynamic
        scan of what is already on disk.
        """
        if self.history_file.exists():
            history = self._read_history_file(self.history_file)
            if history is not None:
                return history

        if self.legacy_history_file.exists():
            history = self._read_history_file(self.legacy_history_file)
            if history is not None:
                self.save_history(history)
                print(
                    f"Migrated {len(history.records)} record(s) from"
                    f" {LEGACY_HISTORY_FILENAME} to {HISTORY_FILENAME}."
                    f" The old file is kept as a backup and can be deleted once"
                    f" you are happy with the new one."
                )
                return history

        return self._scan_history_from_disk()

    def _read_history_file(self, path: Path) -> ConversionHistory | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            records = [ConversionRecord.from_dict(r) for r in data.get("records", [])]
            return ConversionHistory(
                schema_version=int(data.get("schema_version", 0)),
                last_run=data.get("last_run"),
                total_found=data.get("total_found", 0),
                converted=data.get("converted", 0),
                skipped=data.get("skipped", 0),
                failed=data.get("failed", 0),
                records=records,
            )
        except Exception as e:
            print(f"Warning: Failed to parse {path.name}: {e}")
            return None

    def _scan_history_from_disk(self) -> ConversionHistory:
        attachments = self.find_convertible_attachments()
        converted_count = 0
        failed_count = 0
        records = []

        for p in attachments:
            existing = self.existing_sidecar_for(p)
            if existing is not None:
                status, err_msg = "converted", None
                sidecar = existing
                converted_count += 1
            else:
                status = "failed"
                err_msg = "No valid Markdown sidecar found"
                sidecar = self.sidecar_path_for(p)
                failed_count += 1

            records.append(
                ConversionRecord(
                    source_path=str(p),
                    sidecar_path=str(sidecar),
                    status=status,
                    timestamp="Dynamic Scan",
                    error_message=err_msg,
                )
            )

        return ConversionHistory(
            last_run="Dynamic Disk Scan",
            total_found=len(attachments),
            converted=converted_count,
            skipped=0,
            failed=failed_count,
            records=records,
        )

    def load_pdf_history(self) -> ConversionHistory:
        """Deprecated alias for ``load_history``."""
        return self.load_history()

    def save_history(self, history: ConversionHistory) -> None:
        history.schema_version = CONVERSION_HISTORY_SCHEMA_VERSION
        history.last_run = timestamps.now()
        data = asdict(history)
        atomic_write_text(self.history_file, json.dumps(data, indent=2))

    def save_pdf_history(self, history: ConversionHistory) -> None:
        """Deprecated alias for ``save_history``."""
        self.save_history(history)

    def write_master_timeline(self, content: str) -> Path:
        timeline_file = self.base_path / MASTER_TIMELINE_FILENAME
        return atomic_write_text(timeline_file, content)

    @property
    def timeline_dir(self) -> Path:
        return self.base_path / TIMELINE_DIRNAME

    def write_timeline_shard(self, filename: str, content: str) -> Path:
        directory = self.timeline_dir
        directory.mkdir(parents=True, exist_ok=True)
        return atomic_write_text(directory / filename, content)

    def prune_timeline_shards(
        self, keep: set[str], owned: Callable[[str], bool]
    ) -> list[Path]:
        """Remove shards that no longer have content, and only those.

        A re-render after messages were removed must not leave a stale month
        behind claiming events that are gone - the timeline is derived, and a
        derived artifact that outlives its source is a lie with a timestamp.
        ``owned`` decides what this module wrote: anything else a user put in
        the directory is left exactly where it is.
        """
        directory = self.timeline_dir
        if not directory.exists():
            return []
        removed: list[Path] = []
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.name not in keep and owned(path.name):
                path.unlink()
                removed.append(path)
        return removed

    @staticmethod
    def write_email_summary(unit_dir: Path, content: str) -> Path:
        summary_file = Path(unit_dir) / EMAIL_SUMMARY_FILENAME
        return atomic_write_text(summary_file, content)
