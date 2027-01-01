"""Analysis-unit types, archive filename constants, and file-classification helpers.

An analysis unit is a group of related documents plus the metadata that
identifies it.  This module holds the types (``AnalysisUnit``, ``UnitKind``),
the filename constants the rest of the pipeline references, and the free
functions that decide what is an input versus what this pipeline wrote.
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from email.parser import BytesParser
from enum import Enum
import json
import os
from pathlib import Path
import email.policy
import email.utils
import re
import shutil
import uuid

from email_to_disk.archive.display import shown_path
from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.archive import timestamps
from email_to_disk.archive.conversion import HISTORY_FILENAME, LEGACY_HISTORY_FILENAME
from email_to_disk.archive.provenance import is_heard_name
from email_to_disk.archive.translation_record import parse_front_matter, read_provenance

# ---------------------------------------------------------------------------
# Filename constants
# ---------------------------------------------------------------------------

BODY_FILENAME = "message_body.txt"
#: The raw message as the server sent it. Its presence makes a unit a mail.
EML_FILENAME = "email.eml"

#: What acquisition recorded about one unit. `export` is to IMAP what `import`
#: is to a directory (feature 11),
#: so the file that records what either of them did is named after neither.
UNIT_METADATA_FILENAME = "unit_metadata.json"
#: The name every mail export wrote before there was anything but mail. Never
#: created: renaming files in an existing archive would be a migration with
#: nothing to gain, and this costs one `exists()` on a path already stat-ed. Where
#: it is a unit's only metadata, `ArchiveStorage.unit_metadata_path` returns it, so
#: a rewrite (`refile`, `nest`, the threading backfill) keeps the old name.
LEGACY_UNIT_METADATA_FILENAME = "export_metadata.json"

ANALYSIS_FILENAME = "analysis.json"
#: Human-authored off-channel notes, keyed on ``(source_file, quote)``. Lives
#: beside ``analysis.json`` so a re-analysis cannot destroy it, and is *not*
#: an analysis output: the model never writes this file.
ANNOTATIONS_FILENAME = "annotations.json"
#: Human corrections to the unit's records (feature 41). Its sibling: beside
#: ``analysis.json``, never inside it, and never written by the model.
CORRECTIONS_FILENAME = "corrections.json"
#: The per-unit summary a human reads. Named for the unit, to pair with
#: ``unit_metadata.json``: a WhatsApp burst and a folder of scanned invoices
#: are both summarised here, and neither is mail
#: (feature 29).
EMAIL_SUMMARY_FILENAME = "unit_summary.md"
#: What render wrote before the pipeline grew past mail. Read, never written -
#: the same read-old/write-new migration ``export_metadata.json`` got, so an
#: existing archive needs no migration command. A leftover copy is ignored,
#: not deleted, and stays on ANALYSIS_OUTPUT_NAMES below so it can never be
#: read back in as an input.
LEGACY_EMAIL_SUMMARY_FILENAME = "email_summary.md"
MASTER_TIMELINE_FILENAME = "MASTER_TIMELINE.md"
# Where the per-month timeline shards live, under the archive root. No
# underscore in the name on purpose: `list_unit_dirs` matches any directory
# with one, so `timeline_shards` would be walked as though it were a unit.
TIMELINE_DIRNAME = "timeline"
# Written by `summarize --explain`. The JSON is the record; the Markdown is
# rendered from it. Both names live in a unit folder (beside `analysis.json`)
# and `EXPLAIN.md` is also the run report at the archive root. They are on
# this list so a second run cannot feed a trace back to the model - the
# "summarized its own summary" failure recorded below.
EXPLAIN_FILENAME = "EXPLAIN.md"
EXPLAIN_RECORD_FILENAME = "EXPLAIN.json"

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
        EXPLAIN_RECORD_FILENAME,
        # Names earlier versions of this pipeline used. They are on this list
        # for exactly the reason the list exists: an archive summarised before
        # a rename still holds the file, and it must not become an input.
        LEGACY_EMAIL_SUMMARY_FILENAME,
        "summary.md",
    }
)
ANALYSIS_OUTPUT_PREFIXES = ("summary_",)

# Files this pipeline writes into a mailbox. They are never attachments, so
# extraction must never treat one as an input - see is_pipeline_output below.
PIPELINE_OUTPUT_NAMES = frozenset(
    {
        EML_FILENAME,
        BODY_FILENAME,
        "message_body.html",
        UNIT_METADATA_FILENAME,
        LEGACY_UNIT_METADATA_FILENAME,
        "export_state.json",
        # Retired (bug 52) and kept here on
        # purpose: nothing writes either name any more, but an archive
        # converted by an older version still has the file in it, and dropping
        # the name would offer that leftover to an extractor as an attachment.
        HISTORY_FILENAME,
        LEGACY_HISTORY_FILENAME,
        ANNOTATIONS_FILENAME,
        CORRECTIONS_FILENAME,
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
# claims them anyway. ``.sqlite3`` is defence in depth: both databases this
# pipeline writes are dotfiles and already excluded by name, and the suffix
# covers whatever a later rename does to that.
PIPELINE_OUTPUT_SUFFIXES = frozenset({".md", ".json", ".eml", ".tmp", ".sqlite3"})

# Attachments that carry no document, so no extractor is missing for them: an
# S/MIME signature (``smime.p7s``) signs the message it came with, and an icon
# is a logo a mailer embedded. They are still counted, on a line of their own,
# so "No Extractor For Format" names only real gaps (wave 94). ``.p7m`` is not
# here: an opaque-signed or encrypted S/MIME message *is* its content. A
# ``.tgs`` is a Telegram animated sticker: a compressed animation, no text and
# no sound.
NOT_DOCUMENT_SUFFIXES = frozenset({".p7s", ".ico", ".tgs"})

# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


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
    #: A page that ``import-url`` fetched (ADR-0005). A unit imported before
    #: this member existed says ``document``; ``corpus upgrade`` rewrites it.
    WEBPAGE = "webpage"


#: What the unit is *for*, not where it came from. ``UnitKind`` is the
#: acquisition source (mail / document / chat). Register is the job: a letter
#: is correspondence; a handbook is knowledge. Missing on every unit written
#: before this field, and that silence reads as correspondence — the archive
#: was built for conversations.
REGISTER_CORRESPONDENCE = "correspondence"
REGISTER_KNOWLEDGE = "knowledge"
REGISTERS = (REGISTER_CORRESPONDENCE, REGISTER_KNOWLEDGE)


def unit_register(metadata: dict | None) -> str:
    """``correspondence`` or ``knowledge``, from recorded metadata.

    An absent or unrecognised value is correspondence: every unit written
    before the field existed was filed as a conversation, and inventing
    knowledge from silence would skip obligation extraction on mail that
    still needs it.
    """
    value = str((metadata or {}).get("register") or REGISTER_CORRESPONDENCE)
    return value if value in REGISTERS else REGISTER_CORRESPONDENCE


@dataclass
class AnalysisUnit:
    """Everything the analysis stage reads for one unit of work.

    A unit is a group of related documents plus the metadata that identifies it:
    an exported message and its attachments, or an imported folder of files. The
    analysis stage never asks which - it reads ``source_documents()`` and the
    fields below, and both are populated the same way whatever acquired them.
    This is the type feature 9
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
    #: Speakers acquisition recorded on the unit (chat: the export's speaker
    #: list). Empty for mail — those come from ``email.eml``. ``header_participants``
    #: reads this when there is no envelope, so a re-index of an existing
    #: archive does not wait on ``summarize``.
    recorded_participants: tuple[str, ...] = ()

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
        """Who was involved, as ``Participant`` records, from ground truth.

        Ground truth, and free - so it is never left to the model. Stamped
        ``headers`` rather than left to the default, because the default is
        ``unrecorded`` and a reader must be able to tell "read off an envelope"
        from "we no longer know" (see ``ParticipantSource``).

        An envelope (``email.eml``) wins when one exists. A chat unit has none;
        acquisition already wrote the export's speaker list onto this unit, and
        that list is the same class of fact as From:/To:. A directory unit has
        neither, and this returns nothing: its documents may still name people,
        and the model may report those - with a quote.
        """
        # Imported lazily: the analysis package imports this module.
        from email_to_disk.analysis.schema import (
            Participant,
            ParticipantRole,
            ParticipantSource,
        )

        headers = ParticipantSource.HEADERS.value
        if self.sender or self.recipients:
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
        return _participants_from_names(self.recorded_participants)


# ---------------------------------------------------------------------------
# General helpers
# ---------------------------------------------------------------------------


@contextmanager
def whole_or_removed(unit_dir: Path) -> Iterator[None]:
    """Remove a folder that was empty before the block when the block fails.

    Half a unit has no metadata that says so, and the next import would file
    the whole one beside it. A folder that held something before is left alone.
    """
    was_empty = not any(unit_dir.iterdir())
    try:
        yield
    except BaseException:
        if was_empty:
            shutil.rmtree(unit_dir, ignore_errors=True)
        raise


def atomic_write_text(path: Path, content: str) -> Path:
    """Write ``content`` to ``path`` so an interrupt cannot leave it truncated.

    Every artifact this pipeline writes is a file some later run reads back, and
    a run over thousands of messages is interrupted routinely - by a timeout, a
    lid closing, a Ctrl-C when a generation is taking too long. A bare
    ``write_text`` that is cut halfway leaves valid-looking JSON prefix or half a
    Markdown document; the temp-file-and-rename below leaves either the old file
    or the new one, never a blend of the two.

    The temp file is a sibling so the rename stays on one filesystem, where it
    is atomic; ``/tmp`` would not be. The name includes the pid and a random
    suffix so two concurrent writes to the same destination cannot share one
    ``.tmp`` and crash with ``FileNotFoundError`` (audit ACQ-6).
    """
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return path


def write_json_document(path: Path, document: object) -> Path:
    """Write a file the operator may edit by hand: indented, UTF-8 as is, newline at the end."""
    return atomic_write_text(
        path, json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    )


def load_json_document(path: Path) -> dict | None:
    """A JSON object file as a mapping: empty when missing, None when unusable.

    Unusable is unreadable, not UTF-8, not JSON, or not an object. None lets
    the caller refuse rather than overwrite a hand-edit it could not parse.
    """
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # ValueError: not JSON, or not UTF-8
        return None
    return data if isinstance(data, dict) else None


def _split_address(value: str) -> tuple[str, str]:
    name, address = email.utils.parseaddr(value)
    return (name or address or value).strip(), address.strip()


# ---------------------------------------------------------------------------
# Pipeline-output classification
# ---------------------------------------------------------------------------


def is_pipeline_output(path: Path) -> bool:
    """True when ``path`` is something this pipeline wrote, rather than an attachment."""
    path = Path(path)
    name = path.name
    if name.startswith("."):
        return True
    if name in PIPELINE_OUTPUT_NAMES:
        return True
    return path.suffix.lower() in PIPELINE_OUTPUT_SUFFIXES


def is_not_document(path: Path | str) -> bool:
    """True for an attachment that is no document at all: a signature, an icon."""
    return Path(path).suffix.lower() in NOT_DOCUMENT_SUFFIXES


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
       feature 12: in a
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
       ``unit_summary.md`` and the legacy ``email_summary.md`` /
       ``summary.md`` do), or a legacy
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
        return False
    if name in set(recorded_names):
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
    return (
        bool(separator)
        and source in sibling_names
        and bool(_sidecar_sources(source, sibling_names))
    )


def is_recorded_translation(
    name: str,
    text: str,
    recorded_names: Iterable[str] = (),
    input_names: Iterable[str] = (),
) -> bool:
    """True when a Markdown file says the translate stage wrote it (review RV3).

    The record the name rules above could not be. They know a translation by
    ``_<Language>`` in its name, and only for a language still configured, so
    a translation into a language no longer configured read as an input: the
    model extracted from its own translation, and those quotes "verified"
    against it. The front matter the translator writes says so whatever the
    name or the configuration. Asked after ``is_generated_markdown`` and behind
    the same two records it puts first: a file acquisition brought in is the
    user's document, whoever once wrote it, and a sidecar the manifest claims
    was written by ``convert``, not by the translator.

    ``text`` is the file's content, or at least its head.
    """
    if name in set(input_names) or name in set(recorded_names):
        return False
    return parse_front_matter(text) is not None


def carries_translation_record(
    path: Path,
    recorded_names: Iterable[str] = (),
    input_names: Iterable[str] = (),
) -> bool:
    """``is_recorded_translation`` for a file not otherwise read: its head only."""
    if path.name in set(input_names) or path.name in set(recorded_names):
        return False
    return read_provenance(path) is not None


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

    Audio has the current naming only: it became convertible after the legacy
    name was retired, so ``memo.md`` beside ``memo.ogg`` is another file's text.
    """
    stem = name[:-3]
    return {
        other
        for other in sibling_names
        if not other.endswith(".md")
        and (
            other == stem
            or (
                not is_heard_name(other) and Path(other).with_suffix(".md").name == name
            )
        )
    }


def _is_superseded_legacy_sidecar(name: str, sibling_names: set[str]) -> bool:
    """``letter.md`` is superseded when ``letter.docx`` and ``letter.docx.md`` both exist."""
    stem = name[:-3]
    if "." in stem:
        return False  # already a new-style X.ext.md sidecar
    prefix = f"{stem}."
    # Not an audio file and its transcript: `memo.ogg.md` supersedes nothing,
    # because `memo.md` was never `memo.ogg`'s sidecar.
    return any(
        other.startswith(prefix)
        and not other.endswith(".md")
        and not is_heard_name(other)
        and f"{other}.md" in sibling_names
        for other in sibling_names
    )


# ---------------------------------------------------------------------------
# Unit-metadata helpers
# ---------------------------------------------------------------------------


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


def _identify_message(
    folder_name: str, metadata: dict | None
) -> tuple[str, str, str, str]:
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


def recorded_transcripts(metadata: dict | None) -> dict[str, str]:
    """Transcript file -> the audio or video file of this unit that it is the text of.

    Written by ``serve.subsystem_import`` when another subsystem hands a
    recording over with its transcript (ADR-2026-12-18-65v). An entry counts
    only when ``convert`` transcribes the named file: the text of any other
    file has no other way to be read.
    """
    found = (metadata or {}).get("transcripts")
    if not isinstance(found, dict):
        return {}
    return {
        text: recording
        for text, recording in found.items()
        if isinstance(recording, str)
        and is_heard_name(recording)
        # Both are plain file names; a person can edit the file.
        and Path(text).name == text
    }


def recorded_origin(metadata: dict | None) -> dict[str, str]:
    """Where a record that a subsystem handed over comes from: ``url``, ``author``, ``published``."""
    found = (metadata or {}).get("origin")
    if not isinstance(found, dict):
        return {}
    origin = {
        key: found[key]
        for key in ("url", "author", "published")
        if isinstance(found.get(key), str) and found[key]
    }
    # The page links to it, and a person can edit the file.
    if not origin.get("url", "").startswith(("http://", "https://")):
        origin.pop("url", None)
    return origin


def recorded_input_names(metadata: dict | None) -> frozenset[str]:
    """Files acquisition recorded as documents it brought into this unit.

    The one list of declared inputs: the stages (``analysable_inputs``) and
    the index (``index.build``, ``index.unit_view``) both read it.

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


def read_unit_kind(metadata: dict | None) -> UnitKind:
    """What acquired this unit, from its recorded metadata.

    An absent or unrecognised value reads as MAIL rather than raising: every
    unit written before this field existed is mail, and a kind this version has
    never heard of is a unit written by a later one - in which case the mail
    fields it does understand are still the ones it will read. Refusing the
    folder outright would make a newer archive unreadable to answer a question
    that has a safe answer.
    """
    return UnitMetadata.from_dict(metadata).kind


def _text(data: dict, key: str) -> str:
    return str(data.get(key) or "")


@dataclass(frozen=True)
class UnitMetadata:
    """``unit_metadata.json`` as the readers share it, each default held once.

    ``kind_recorded`` says whether the file named a kind this version knows.
    ``read_unit_kind`` reads an unrecorded kind as MAIL; ``nest`` needs the
    difference, because it reports a unit it cannot place rather than guess.
    ``raw`` keeps every key, for a field that only one reader needs. Writers
    keep writing a ``dict``.
    """

    kind: UnitKind = UnitKind.MAIL
    kind_recorded: bool = False
    conversation: str = ""
    conversation_fingerprint: str = ""
    platform: str = ""
    source_url: str = ""
    source_path: str = ""
    raw: dict = field(default_factory=dict, compare=False, repr=False)

    @classmethod
    def from_dict(cls, data: dict | None) -> "UnitMetadata":
        data = data if isinstance(data, dict) else {}
        recorded = _text(data, "kind").strip()
        try:
            kind, known = UnitKind(recorded), True
        except ValueError:
            kind, known = UnitKind.MAIL, False
        return cls(
            kind=kind,
            kind_recorded=known,
            conversation=_text(data, "conversation"),
            conversation_fingerprint=_text(data, "conversation_fingerprint"),
            platform=_text(data, "platform"),
            source_url=_text(data, "source_url"),
            source_path=_text(data, "source_path"),
            raw=data,
        )


def _read_threading(
    metadata: dict | None,
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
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


def _read_recorded_participants(metadata: dict | None) -> tuple[str, ...]:
    """Speakers acquisition wrote into ``unit_metadata.json["participants"]``.

    Chat writes this from the export. Mail does not: those speakers live on
    ``email.eml``. A missing or malformed list is not a speaker list.
    """
    if not metadata:
        return ()
    names = metadata.get("participants")
    if not isinstance(names, list):
        return ()
    seen: dict[str, str] = {}
    for name in names:
        if not isinstance(name, str):
            continue
        text = name.strip()
        if text:
            seen.setdefault(text, text)
    return tuple(seen.values())


def recorded_header_participants(metadata: dict | None) -> tuple:
    """The export's speaker list as header ``Participant`` records.

    Used by ``index`` so a re-index of an already-analysed chat archive picks
    the speakers up without a model call. Same records ``header_participants``
    would return after ``load_unit``.
    """
    return _participants_from_names(_read_recorded_participants(metadata))


def _participants_from_names(names: tuple[str, ...]) -> tuple:
    from email_to_disk.analysis.schema import (
        Participant,
        ParticipantRole,
        ParticipantSource,
    )

    headers = ParticipantSource.HEADERS.value
    role = ParticipantRole.SENDER.value
    return tuple(
        Participant(name=name, address="", role=role, provenance=headers)
        for name in names
    )


def _read_addresses(
    eml_path: Path, archive_root: str | Path | None = None
) -> tuple[str, tuple[str, ...]]:
    """Sender and recipients from the stored ``.eml``, headers only.

    Headers are ground truth for who wrote to whom, so they are read from the
    message rather than left to the model to guess at.

    Each header is split into addresses *before* a name is decoded (review
    RC9). Decoding first turned
    ``=?utf-8?q?Schmidt=2C_Anna?= <anna@x>`` into ``Schmidt, Anna <anna@x>``,
    whose comma the address parser then read as a list separator: the sender
    kept a name and lost the address, and a recipient became two people.
    """
    if not eml_path.exists():
        return "", ()
    try:
        with eml_path.open("rb") as handle:
            msg = BytesParser(policy=email.policy.default).parse(
                handle, headersonly=True
            )
    except (OSError, ValueError) as e:
        where = (
            shown_path(eml_path, archive_root)
            if archive_root is not None
            else eml_path.name
        )
        print(f"Warning: failed to read headers from {where}: {e}")
        return "", ()

    senders = _header_addresses(msg, "From")
    recipients: list[str] = []
    for header in ("To", "Cc"):
        for entry in _header_addresses(msg, header):
            if entry not in recipients:
                recipients.append(entry)
    return (senders[0] if senders else ""), tuple(recipients)


#: What makes a display name need quotes to be read back as one name: the
#: RFC 5322 specials, less the dot an obsolete phrase may carry ("Dr. Klee").
_NEEDS_QUOTES = re.compile(r'[()<>\[\]:;@\\,"]')


def format_address(name: str, address: str) -> str:
    """``Name <address>``, quoting a name that would otherwise split on re-reading.

    ``_split_address`` parses the entry again, so "Schmidt, Anna" is written
    ``"Schmidt, Anna" <anna@x>`` - the form every mail client writes it in.
    """
    name, address = name.strip(), address.strip()
    if not (name and address):
        return address or name
    if _NEEDS_QUOTES.search(name):
        name = '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f"{name} <{address}>"


def _header_addresses(msg, header: str) -> list[str]:
    """Every address in one header, as ``format_address`` writes it, in order."""
    try:
        value = msg[header]
        addresses = list(value.addresses) if value is not None else []
    except Exception:  # a header the address parser cannot read at all
        text = EmailTools.decode_header_str(str(msg.get(header) or ""))
        return [text] if text else []
    pairs = [
        (_readable(address.display_name), _readable(address.addr_spec).strip("<>"))
        for address in addresses
    ]
    entries: list[str] = []
    for name, address in _rejoin_split_names(pairs):
        entry = format_address(name, address)
        if entry and entry not in entries:
            entries.append(entry)
    return entries


def _readable(text: str) -> str:
    """Undo the surrogates a raw 8-bit header is parsed into.

    RFC 2047 names arrive decoded. A client that wrote UTF-8 straight into the
    header is read as bytes the parser could not name, which the text carries
    as surrogates; they are the header's own bytes, and UTF-8 reads them back.
    """
    try:
        return text.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    except UnicodeEncodeError:
        return text.encode("utf-8", "replace").decode("utf-8")


def _rejoin_split_names(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Put back a "Nachname, Vorname" a malformed header split at its comma.

    A client that writes ``Müller, Jörg <j@x>`` unquoted and unencoded sends
    what the standard reads as two addresses: ``Müller``, then ``Jörg <j@x>``.
    The first cannot be an address - no ``@``, no name of its own - so when a
    named address follows it, the two are one person. Nothing else is merged:
    a name that was quoted or encoded never reaches this split.
    """
    rejoined: list[tuple[str, str]] = []
    index = 0
    while index < len(pairs):
        name, address = pairs[index]
        following = pairs[index + 1] if index + 1 < len(pairs) else None
        if (
            not name
            and address
            and "@" not in address
            and following is not None
            and following[0]
            and "@" in following[1]
        ):
            rejoined.append((f"{address}, {following[0]}", following[1]))
            index += 2
            continue
        rejoined.append((name, address))
        index += 1
    return rejoined
