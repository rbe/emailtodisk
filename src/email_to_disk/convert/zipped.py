"""ZIP attachments: every document inside, read by this pipeline's own converters.

`convert` listed `.zip` among the formats no extractor reads, so whatever a ZIP
carried - a scanned contract, a letter as `.odt` - never reached analysis. This
reads the members with the standard library and returns their text as **one**
sidecar for the ZIP, `Unterlagen.zip` -> `Unterlagen.zip.md`, which the driver
writes like any other.

**Nothing is unpacked into the unit folder.** `convert` writes sidecars and only
sidecars; what a folder holds as input is acquisition's to record
(`unit_metadata.json`), and `ArchiveStorage.load_unit` reads only the folder's
top-level `*.md`. So each member is written to a private temporary directory,
converted and deleted, one at a time, and the folder gains exactly one file.

**Why not MarkItDown's own `ZipConverter`.** It is installed and would take one
line. It reads every member fully into memory with no size limit, converts with
MarkItDown's converters - so a scan inside a ZIP gets no OCR fallback and an
`.odt` no reader at all - and drops a member it cannot read without a word. This
project's rule (RC8) is that nothing an
email carried disappears without a count. Here a member goes to the converter
registered for its suffix (`ConverterRegistry.for_suffix`, without the
pipeline-output rule: inside a ZIP, a `notes.md` is the sender's document), so a
PDF inside a ZIP is read exactly as an attached one is, and every member that is
not read is listed with its reason - in the sidecar, and on the console.

**Limits, because a ZIP is the classic decompression bomb.** The constants below
bound the files opened, one member's size, the bytes of the whole attachment
(nested archives included), the compression ratio and the nesting depth. Declared
sizes are checked before a member is opened, and the real bytes are counted again
while it streams to disk, because declared sizes can lie. A member over a limit
is listed as not read; it does not fail the archive.

**A member's name is display text, never a path.** `../../x.txt` and `/etc/x.txt`
are names someone chose. The file in the temporary directory is
`<n>/<ZIP name>/<member basename>`, both sanitised and the suffix kept for
dispatch. That copy lies outside the archive, so while a member is read the ZIP
names it for progress lines (`base.shown_as`) by the ZIP's own place in the
archive plus the member's name as the sidecar heads it:
`work/INBOX/2021-08-11/2021-08-11_1258_Auftrag_11/Unterlagen.zip/Scan.pdf`. A name
without the UTF-8 flag is read as UTF-8 when it decodes as such (macOS tools write
UTF-8 without setting the flag), else as cp437.

**File-system noise is skipped and counted, not listed:** folder entries, anything
under `__MACOSX/`, dotfiles such as `.DS_Store`, `Thumbs.db` and `desktop.ini`. So
is what is no document at all (`NOT_DOCUMENT_SUFFIXES`: a signature, an icon), as
it is in the archive itself: a "Not read" line is for a gap.

**It never raises and holds no state.** The driver calls one instance from several
worker threads at once; everything a call accumulates lives in that call. The name
a member is shown under is kept per thread by `shown_as`, for that member's read.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
from typing import TYPE_CHECKING
import unicodedata
import zipfile

from email_to_disk.archive.email_tools import EmailTools
from email_to_disk.archive.provenance import TranscriptRecord
from email_to_disk.archive.units import NOT_DOCUMENT_SUFFIXES
from email_to_disk.convert import limits
from email_to_disk.convert.base import (
    Converter,
    ConversionResult,
    display_path,
    emit,
    shown_as,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    # registry.py imports the converters, so importing it here at runtime
    # would be circular.
    from email_to_disk.convert.registry import ConverterRegistry
    from email_to_disk.settings import PipelineSettings

#: Files one attachment may have opened, nested archives and their contents
#: included; noise does not count. A file past it is counted, not opened. The
#: refused files count too, which is what keeps the "Not read" list bounded.
MAX_MEMBERS = 500

#: A member larger than this uncompressed is not read.
MAX_MEMBER_BYTES = 256 * 1024 * 1024

#: Uncompressed bytes one attachment may produce in all, nested archives included.
MAX_TOTAL_BYTES = 1024 * 1024 * 1024

#: A member declaring more than RATIO_CHECKED_ABOVE_BYTES that expands to more
#: than MAX_COMPRESSION_RATIO times its compressed size is not read. Small members
#: are left to the other limits: text legitimately compresses well.
MAX_COMPRESSION_RATIO = 200
RATIO_CHECKED_ABOVE_BYTES = 16 * 1024 * 1024

#: ZIPs in one chain, the attachment itself counted: a ZIP inside a ZIP inside
#: the attachment is read, one more level down is not.
MAX_DEPTH = 3

_CHUNK_BYTES = 1024 * 1024
_ENCRYPTED_FLAG = 0x1
_UTF8_FLAG = 0x800
_SYSTEM_FILES = frozenset({"thumbs.db", "desktop.ini"})
_ENCRYPTED = "encrypted; no password is tried"
#: Entries named in one console line or failure message; the sidecar lists all.
_LISTED = 20
#: One reason as the sidecar shows it. A converter's error can carry a traceback.
_REASON_CHARS = 500
#: One name as the sidecar shows it, its middle elided past this. A ZIP can give
#: a member a 64 KiB name, and the name is display text.
_NAME_CHARS = 300
#: Characters that would break a name out of its heading or list line.
_LINE_BREAKING = frozenset({"Cc", "Zl", "Zp"})
#: Bidirectional embeddings, overrides and isolates: invisible, and able to make
#: a name display in another order than the one stored (`abc<RLO>fdp.exe` reads
#: as `abcexe.pdf`).
_BIDI_CONTROLS = frozenset(
    {"LRE", "RLE", "PDF", "LRO", "RLO", "LRI", "RLI", "FSI", "PDI"}
)
_SEPARATORS = re.compile(r"[/\\]")


@dataclass(frozen=True)
class _Read:
    label: str
    text: str
    used_ocr: bool
    #: Set for an audio member: which engine and model heard it.
    transcript: TranscriptRecord | None = None


@dataclass(frozen=True)
class _NotRead:
    label: str
    reason: str
    count: int = 1


@dataclass(frozen=True)
class _Level:
    """One open archive in the chain: where its members are written, how deep it is."""

    archive: zipfile.ZipFile
    folder: Path
    depth: int


@dataclass
class _Walk:
    """Everything one call accumulates, kept in the call rather than the converter."""

    settings: "PipelineSettings"
    scratch: Path
    #: The ZIP as progress lines name it; each member is shown under it.
    shown: str
    members: int = 0
    total_bytes: int = 0
    archives: int = 0
    folders: int = 0
    system_files: int = 0
    not_documents: int = 0
    attempted_ocr: bool = False
    #: For each converter, its members that ran into the time limit of a program.
    timed_out: Counter[str] = field(default_factory=Counter)
    read: list[_Read] = field(default_factory=list)
    not_read: list[_NotRead] = field(default_factory=list)

    @property
    def not_read_count(self) -> int:
        return sum(entry.count for entry in self.not_read)

    @property
    def file_count(self) -> int:
        return len(self.read) + self.not_read_count

    def tidy(self, reason: str, label: str, target: Path | None = None) -> str:
        """``reason`` as the sidecar shows it: no temporary path, one line, bounded.

        A converter's error names the file it was handed, and here that is a path
        under a randomly named temporary directory. Left in, the sidecar's bytes
        would differ on every run - and an unchanged sidecar keeping its mtime is
        the whole signal `summarize --redo-changed-sources` runs on.
        """
        names = {str(self.scratch): "<temp>", os.path.realpath(self.scratch): "<temp>"}
        if target is not None:
            names[str(target)] = label
            names[os.path.realpath(target)] = label
        for raw in sorted(names, key=len, reverse=True):
            reason = reason.replace(raw, names[raw])
        reason = " ".join(reason.split())
        if len(reason) > _REASON_CHARS:
            reason = reason[: _REASON_CHARS - 1] + "…"
        return reason


class ZipConverter(Converter):
    """A `.zip` attachment, read member by member through ``registry``."""

    name = "zip"
    suffixes = (".zip",)

    def __init__(self, registry: "ConverterRegistry") -> None:
        self._registry = registry

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        path = Path(path)
        try:
            with tempfile.TemporaryDirectory(prefix="email-to-disk-zip-") as scratch:
                return self._convert(path, settings, Path(scratch))
        except Exception as e:
            # Every step below handles its own failures; this is the contract's
            # last line, for the one nobody foresaw.
            return ConversionResult.failure(self.name, f"ZIP extraction failed: {e}")

    def _convert(
        self, path: Path, settings: "PipelineSettings", scratch: Path
    ) -> ConversionResult:
        try:
            archive = zipfile.ZipFile(path)
        except Exception as e:
            return ConversionResult.failure(
                self.name, f"Not a readable ZIP archive: {e}"
            )

        walk = _Walk(
            settings=settings, scratch=scratch, shown=display_path(path, settings)
        )
        with archive:
            files = self._walk_archive(archive, path.name, "", 1, walk)

        if files == 0:
            ignored = " and ".join(_ignored(walk))
            detail = f": it holds only {ignored}" if ignored else ""
            return ConversionResult.failure(self.name, f"ZIP archive is empty{detail}")
        if not walk.read:
            return ConversionResult.failure(
                self.name, _nothing_read(walk), used_ocr=walk.attempted_ocr
            )

        if walk.not_read:
            # Inside a ZIP that now has an extractor, these files no longer show
            # in convert's "No Extractor For Format" count, so they are named here.
            emit(
                f" ⚠️  {walk.shown}: {walk.not_read_count:,} of"
                f" {_count(walk.file_count, 'file')} inside not read - {_listing(walk.not_read)}"
            )
        scanned = sum(1 for member in walk.read if member.used_ocr)
        heard = tuple(
            member.transcript for member in walk.read if member.transcript is not None
        )
        of_files = f" of {_count(walk.file_count, 'file')}"
        # "OCR" alone read as if the archive itself had been OCR'd.
        how = [f"OCR in {scanned:,}{of_files}"] if scanned else []
        if heard:
            how.append(f"transcribed {len(heard):,}{of_files}")
        return replace(
            ConversionResult.success(
                _render(path.name, walk),
                self.name,
                used_ocr=scanned > 0,
                detail=", ".join(how),
            ),
            # One sidecar and one manifest row for the whole archive, so its
            # members' provenance travels in that row.
            transcribed_members=heard,
        )

    def _walk_archive(
        self,
        archive: zipfile.ZipFile,
        zip_name: str,
        prefix: str,
        depth: int,
        walk: _Walk,
    ) -> int:
        """Read one open archive's members into ``walk``. Returns how many files it holds."""
        walk.archives += 1
        folder = (
            walk.scratch
            / str(walk.archives)
            / EmailTools.sanitize_filename(_basename(zip_name))
        )
        folder.mkdir(parents=True)
        level = _Level(archive=archive, folder=folder, depth=depth)

        files = overflow = 0
        for info in archive.infolist():
            name = _member_name(info)
            if _is_folder(info, name):
                walk.folders += 1
                continue
            if _is_system_file(name):
                walk.system_files += 1
                continue
            if self._is_not_document(name):
                walk.not_documents += 1
                continue
            files += 1
            if walk.members >= MAX_MEMBERS:
                overflow += 1
                continue
            walk.members += 1
            label = prefix + _shown(name)
            try:
                self._member(level, info, name, label, walk)
            except Exception as e:
                # One member's surprise costs that member, not the archive.
                walk.not_read.append(
                    _NotRead(label, walk.tidy(f"could not be read: {e}", label))
                )

        if overflow:
            walk.not_read.append(
                _NotRead(
                    f"{prefix}({_count(overflow, 'more file')})",
                    f"not opened, over the limit of {MAX_MEMBERS:,} files per attachment",
                    overflow,
                )
            )
        return files

    def _is_not_document(self, name: str) -> bool:
        """A signature or an icon, unless a converter has since been registered for it."""
        suffix = PurePosixPath(_basename(name)).suffix.lower()
        return (
            suffix in NOT_DOCUMENT_SUFFIXES
            and self._registry.for_suffix(suffix) is None
        )

    def _member(
        self, level: _Level, info: zipfile.ZipInfo, name: str, label: str, walk: _Walk
    ) -> None:
        base = _basename(name)
        suffix = PurePosixPath(base).suffix.lower()
        nested = suffix == ".zip"
        converter = None if nested or not suffix else self._registry.for_suffix(suffix)

        if stat.S_ISLNK(info.external_attr >> 16):
            reason = "symbolic link, not followed"
        elif info.flag_bits & _ENCRYPTED_FLAG:
            reason = _ENCRYPTED
        elif nested and level.depth >= MAX_DEPTH:
            reason = f"a ZIP nested more than {MAX_DEPTH} deep is not opened"
        elif converter is None and not nested:
            reason = f"no extractor for {suffix or '(no suffix)'}"
        elif (
            converter is not None
            and walk.timed_out[converter.name] >= limits.MAX_TIMED_OUT_MEMBERS
        ):
            reason = (
                "not tried, because other files of this kind in this ZIP took too long"
            )
        else:
            reason = _declared_over_limit(info, walk.total_bytes)
        if reason:
            walk.not_read.append(_NotRead(label, reason))
            return

        target = level.folder / _scratch_name(base, suffix)
        try:
            failure = _extract(level.archive, info, target, walk)
            if failure:
                walk.not_read.append(_NotRead(label, walk.tidy(failure, label, target)))
            elif nested:
                self._nested(target, label, level.depth + 1, walk)
            else:
                self._convert_member(converter, target, label, walk)
        finally:
            target.unlink(missing_ok=True)

    def _nested(self, target: Path, label: str, depth: int, walk: _Walk) -> None:
        """A ZIP inside the ZIP. Recursed into directly, not through the registry,
        so the depth and the byte budget carry over; its members join this one's
        under its path."""
        try:
            inner = zipfile.ZipFile(target)
        except Exception as e:
            reason = walk.tidy(f"Not a readable ZIP archive: {e}", label, target)
            walk.not_read.append(_NotRead(label, reason))
            return
        with inner:
            if self._walk_archive(inner, label, f"{label}/", depth, walk) == 0:
                walk.not_read.append(_NotRead(label, "ZIP archive is empty"))

    def _convert_member(
        self, converter: Converter, target: Path, label: str, walk: _Walk
    ) -> None:
        try:
            with shown_as(target, f"{walk.shown}/{label}"):
                result = converter.to_markdown(target, walk.settings)
        except Exception as e:
            reason = walk.tidy(f"Unhandled extractor error: {e}", label, target)
            walk.not_read.append(_NotRead(label, reason))
            return
        walk.attempted_ocr = walk.attempted_ocr or result.used_ocr
        if result.ok:
            heard = result.transcript
            walk.read.append(
                _Read(
                    label,
                    result.text,
                    result.used_ocr,
                    replace(heard, member=label) if heard is not None else None,
                )
            )
        else:
            reason = result.error_message or "Extraction produced no text"
            walk.timed_out[converter.name] += limits.DID_NOT_FINISH in reason
            walk.not_read.append(_NotRead(label, walk.tidy(reason, label, target)))


def _extract(
    archive: zipfile.ZipFile, info: zipfile.ZipInfo, target: Path, walk: _Walk
) -> str | None:
    """Stream one member to ``target`` in chunks. Returns why it was not, or None.

    The declared sizes were checked before this. The bytes are counted again
    here because a header can say anything; CPython's reader happens to stop at
    the declared size, and the limits should not rest on that.
    """
    written = 0
    try:
        with archive.open(info) as source, target.open("wb") as sink:
            while chunk := source.read(_CHUNK_BYTES):
                written += len(chunk)
                if written > MAX_MEMBER_BYTES:
                    return (
                        f"more than {_size(MAX_MEMBER_BYTES)} uncompressed,"
                        f" though it declared {_size(info.file_size)}"
                    )
                if walk.total_bytes + written > MAX_TOTAL_BYTES:
                    return _total_limit()
                sink.write(chunk)
    except Exception as e:
        return f"could not be extracted: {e}"
    finally:
        walk.total_bytes += written
    return None


def _declared_over_limit(info: zipfile.ZipInfo, used: int) -> str | None:
    """Why the sizes the archive declares for ``info`` rule it out, or None."""
    declared = info.file_size
    if declared > MAX_MEMBER_BYTES:
        return (
            f"{_size(declared)} uncompressed, over the limit of"
            f" {_size(MAX_MEMBER_BYTES)} per file"
        )
    if (
        declared > RATIO_CHECKED_ABOVE_BYTES
        and declared > MAX_COMPRESSION_RATIO * info.compress_size
    ):
        ratio = declared // max(info.compress_size, 1)
        return f"compression ratio of {ratio:,}:1, over the limit of {MAX_COMPRESSION_RATIO}:1"
    if used + declared > MAX_TOTAL_BYTES:
        return _total_limit()
    return None


def _total_limit() -> str:
    return (
        f"over the limit of {_size(MAX_TOTAL_BYTES)} uncompressed per attachment,"
        " nested archives included"
    )


def _member_name(info: zipfile.ZipInfo) -> str:
    """The name as the archiving tool meant it, NFC. Display text, never a path."""
    name = info.filename
    if not info.flag_bits & _UTF8_FLAG:
        # Without the flag the format says cp437, which is how zipfile decoded
        # it. Re-encoding gives back the stored bytes exactly.
        try:
            name = name.encode("cp437").decode("utf-8")
        except UnicodeError:
            pass
    return unicodedata.normalize("NFC", name)


def _shown(name: str) -> str:
    """A name fit for one heading or list line; anything that would break out of
    the line, or reorder how it displays, becomes "?"."""
    shown = "".join(
        "?"
        if unicodedata.category(char) in _LINE_BREAKING
        or unicodedata.bidirectional(char) in _BIDI_CONTROLS
        else char
        for char in name
    )
    if len(shown) > _NAME_CHARS:
        keep = (_NAME_CHARS - 1) // 2
        shown = f"{shown[:keep]}…{shown[-keep:]}"
    return shown or "(unnamed)"


def _basename(name: str) -> str:
    return _SEPARATORS.split(name)[-1]


def _is_folder(info: zipfile.ZipInfo, name: str) -> bool:
    if name.endswith(("/", "\\")):
        return True
    return stat.S_ISDIR(info.external_attr >> 16) and info.file_size == 0


def _is_system_file(name: str) -> bool:
    *folders, base = _SEPARATORS.split(name)
    return (
        "__MACOSX" in folders or base.startswith(".") or base.lower() in _SYSTEM_FILES
    )


def _scratch_name(base: str, suffix: str) -> str:
    """The member's file name in scratch: one sanitised component, its suffix kept."""
    name = EmailTools.sanitize_filename(base)
    if name.lower().endswith(suffix) and len(name) > len(suffix):
        return name
    return f"member{suffix}"


def _count(n: int, singular: str, plural: str | None = None) -> str:
    word = singular if n == 1 else (plural or f"{singular}s")
    return f"{n:,} {word}"


def _size(n: int) -> str:
    for unit, scale in (("GiB", 1 << 30), ("MiB", 1 << 20), ("KiB", 1 << 10)):
        if n >= scale:
            return f"{n / scale:.1f}".rstrip("0").rstrip(".") + f" {unit}"
    return _count(n, "byte")


def _ignored(walk: _Walk) -> list[str]:
    parts: list[str] = []
    if walk.folders:
        parts.append(_count(walk.folders, "folder entry", "folder entries"))
    if walk.system_files:
        parts.append(_count(walk.system_files, "system file"))
    if walk.not_documents:
        parts.append(
            _count(
                walk.not_documents,
                "file that is not a document",
                "files that are not documents",
            )
        )
    return parts


def _summary(walk: _Walk) -> str:
    line = (
        f"{_count(walk.file_count, 'file')}: {len(walk.read):,} read,"
        f" {walk.not_read_count:,} not read."
    )
    ignored = _ignored(walk)
    return f"{line} Ignored: {', '.join(ignored)}." if ignored else line


def _listing(entries: list[_NotRead]) -> str:
    shown = "; ".join(f"{entry.label}: {entry.reason}" for entry in entries[:_LISTED])
    if len(entries) > _LISTED:
        shown += f"; and {len(entries) - _LISTED:,} more"
    return shown


def _nothing_read(walk: _Walk) -> str:
    if walk.not_read and all(entry.reason == _ENCRYPTED for entry in walk.not_read):
        return (
            f"ZIP archive is password-protected"
            f" ({_count(walk.not_read_count, 'encrypted file')}); no password is tried"
        )
    return f"Nothing in the ZIP archive could be read: {_listing(walk.not_read)}"


def _render(zip_name: str, walk: _Walk) -> str:
    blocks = [f"# ZIP archive: {_shown(zip_name)}", _summary(walk)]
    for member in walk.read:
        # Verbatim apart from surrounding blank lines: the OCR page markers inside
        # are what `provenance.sidecar_shows_ocr` reads when a later run skips it.
        text = member.text.strip("\r\n")
        blocks.append(f"## {member.label}\n\n{text}")
    if walk.not_read:
        lines = "\n".join(f"- {entry.label}: {entry.reason}" for entry in walk.not_read)
        blocks.append(f"## Not read\n\n{lines}")
    return "\n\n".join(blocks) + "\n"
