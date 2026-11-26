"""The owner's word list, read for ``query --text`` (feature 43, module 1).

``search.word_list`` names a file the owner supplies: the OpenThesaurus text
file (one line per set of synonyms, terms divided by ``;``, tags in
parentheses, ``#`` comment lines) or simply one word per line, which is the
same format with one term. Nothing is bundled, fetched or written: the file is
read where the query runs, folded as the index folds (`match_fold`), and only
its single, letters-only words are kept. A multi-word term, a hyphenated one,
a comment and a tag are not words of this list.

A list that cannot be used is never an error. `load` returns an empty list
with a ``note`` that says why, and the query says so beside its answer:
silence must not read as "no compound hits". A value containing ``://`` is
refused before anything is opened, as a speech model's is: a word list is a
local file, never a URL. Only a regular file of at most `MAXIMUM_BYTES` that
holds text is opened: a fifo would block the query, a device would never end.

A list is read once per process for as long as the file's size and time stay
the same: the workshop runs many queries, and the file is large.
"""

from __future__ import annotations

import hashlib
import re
import stat as stat_module
from dataclasses import dataclass, field
from pathlib import Path

from email_to_disk.index.search_fold import match_fold

#: Shorter words have no use: the shortest typed word that has a second pass is three letters.
MINIMUM_WORD = 3

#: A list larger than this is refused unread. The OpenThesaurus text is about 4 MB (82 MB of memory,
#: 0.3 s to read), so this is twice that. Memory is the bound: a list of nothing but distinct words
#: costs about 35 times its size (8 MiB: 285 MB, 1 s; 30 MB: 984 MB, 4.9 s), and every query pays it cold.
MAXIMUM_BYTES = 8 * 1024 * 1024

NOT_A_URL = (
    "search.word_list is a local file, never a URL: nothing was read, so every word found "
    "inside a longer one is listed by letters only."
)
_URL = "is a URL"

_TAG = re.compile(r"\([^)\n]*\)")
_COMMENT = re.compile(r"^[^\S\n]*#.*$", re.MULTILINE)
#: What the fold does to the German letters, done in one pass; anything else goes to `match_fold`.
_GERMAN = str.maketrans(
    {"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "Ä": "A", "Ö": "O", "Ü": "U"}
)


@dataclass(frozen=True)
class WordList:
    """The list as read. ``configured`` is whether the setting named anything at all."""

    #: The setting as written; never resolved or shortened.
    path: str = ""
    words: frozenset[str] = frozenset()
    #: SHA-256 of the file's bytes, so a saved answer can say which list it used.
    digest: str = ""
    #: Why the list is unusable, as a phrase after the path ("is not text"); empty for a usable one.
    reason: str = ""
    configured: bool = False
    #: The file as read (decoded, unparsed), kept for `synonym_sets`, which reads it only on a run
    #: that asks for synonyms. Holding the string costs a reference, not a parse.
    text: str = field(default="", repr=False, compare=False)

    @property
    def count(self) -> int:
        return len(self.words)

    @property
    def usable(self) -> bool:
        return bool(self.words)

    @property
    def is_url(self) -> bool:
        """Whether the setting was refused for being a URL (nothing was opened)."""
        return self.reason == _URL

    @property
    def note(self) -> str:
        return self.note_for(self.path)

    def note_for(self, shown: str) -> str:
        """The note for an unusable list, naming it as ``shown`` (the caller's display of the path)."""
        if not self.reason:
            return ""
        if self.reason == _URL:
            return NOT_A_URL
        return (
            f"search.word_list ({shown}) {self.reason}, so every word found inside a longer "
            "one is listed by letters only."
        )


_cache: dict[tuple[str, int, int], WordList] = {}


def parse(text: str) -> frozenset[str]:
    """The folded single words of ``text``, in the OpenThesaurus format or one word per line.

    Read in bulk, because a cold ``query`` pays it every time (about 0.3 s for
    95,000 words): the distinct terms are cut with C-level string methods, the
    plain ones are taken at once, only a tagged one is looked at singly, and a
    plain-ASCII word is folded by ``lower``.
    """
    text = text.removeprefix("﻿")
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("#") or "\n#" in text:
        text = _COMMENT.sub("", text)
    terms = set(map(str.strip, text.replace("\n", ";").split(";")))
    found = set(filter(str.isalpha, terms))
    # The tagged terms go through the tag pattern together, in one pass.
    tagged = _TAG.sub("", "\n".join(term for term in terms if "(" in term))
    found.update(filter(str.isalpha, map(str.strip, tagged.split("\n"))))
    words = {
        term.lower() for term in found if len(term) >= MINIMUM_WORD and term.isascii()
    }
    for term in found:
        if len(term) >= MINIMUM_WORD and not term.isascii():
            folded = term.translate(_GERMAN).lower()
            if not folded.isascii():
                folded = match_fold(term)
            if len(folded) >= MINIMUM_WORD and folded.isalpha():
                words.add(folded)
    return frozenset(words)


def _refused(value: str, reason: str) -> WordList:
    return WordList(path=value, configured=True, reason=reason)


@dataclass(frozen=True)
class Read:
    """What `read_text` found: the file's text and bytes, or why it was not read.

    ``key`` names the file as it stood (path, time, size) for a caller that keeps
    what it made of it; ``reason`` is a phrase after the path, or empty.
    """

    reason: str = ""
    raw: bytes = b""
    text: str = ""
    key: tuple[str, int, int] = ("", 0, 0)


def read_text(value: str, limit: int, too_big: str, *, cached=None) -> Read:
    """The text of the local file ``value`` names, read at most ``limit`` bytes of.

    A value holding ``://`` is refused before anything is opened; only a regular
    file is opened (a fifo would block, a device never end); the bytes must be
    UTF-8 text, a BOM tolerated by the callers. ``too_big`` is the phrase for a file over
    ``limit``. ``cached``, when given, is asked first, by the file's key, and a
    hit is returned as a `Read` with only the key set, so the file is not read twice.
    """
    if "://" in value:
        return Read(reason=_URL)
    try:
        path = Path(value).expanduser()
        info = path.stat()
        if not stat_module.S_ISREG(info.st_mode):
            return Read(reason="is not a regular file")
        if info.st_size > limit:
            return Read(reason=too_big)
        key = (str(path), info.st_mtime_ns, info.st_size)
        if cached is not None and cached(key) is not None:
            return Read(key=key)
        with path.open("rb") as handle:
            raw = handle.read(limit + 1)
    except (OSError, ValueError, RuntimeError):
        return Read(reason="is not a readable file")
    if len(raw) > limit:
        return Read(reason=too_big)
    if b"\x00" in raw:
        return Read(reason="is not text")
    try:
        # UTF-8 only: Latin-1 would accept any bytes, so a binary file would read as a list of noise.
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return Read(reason="is not UTF-8 text")
    return Read(raw=raw, text=text, key=key)


def load(value: str) -> WordList:
    """The list ``value`` names; an empty, unusable or refused one carries a note, never an exception."""
    value = (value or "").strip()
    if not value:
        return WordList()
    read = read_text(
        value, MAXIMUM_BYTES, f"is larger than {MAXIMUM_BYTES} bytes", cached=_cache.get
    )
    if read.reason:
        return _refused(value, read.reason)
    if read.key in _cache and not read.raw:
        return _cache[read.key]
    key, raw, text = read.key, read.raw, read.text
    words = parse(text)
    loaded = WordList(
        path=value,
        words=words,
        digest=hashlib.sha256(raw).hexdigest(),
        reason="" if words else "holds no usable word",
        configured=True,
        text=text,
    )
    _cache[key] = loaded
    return loaded
