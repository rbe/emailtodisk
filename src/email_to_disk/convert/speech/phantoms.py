"""Phrases Whisper produces on silence, kept as data.

Whisper was trained on subtitled video, so on silence or noise it writes what
subtitles say there. On 301,317 non-speech files, large-v3 produced text for
40.3 % (Barański et al. 2025, arXiv 2501.11378).

Two lists, matched per segment on normalised text. A match never deletes a
word: a false flag costs a label, a false deletion would drop something a
person said. Only a file in which *every* segment is a ``CERTAIN`` credit is
refused, as nothing heard.

Typed by hand, one credit per entry. The published arrays these come from
(openai/whisper discussions 928 and 2608) miss commas, so copying them joins
neighbouring entries silently; ``tests/test_speech.py`` holds the lengths.
"""

from __future__ import annotations

import re
import unicodedata

#: Subtitle credits. Never speech in a voice message.
CERTAIN: tuple[str, ...] = (
    "Untertitel im Auftrag des ZDF",
    "Untertitelung im Auftrag des ZDF",
    "Untertitel der Amara.org-Community",
    "Untertitelung aufgrund der Amara.org-Community",
    "Untertitel von Stephanie Geiges",
    "Transcribed by https://otter.ai",
    "Untertitelung des ZDF",
    "Subtitles by the Amara.org community",
)

#: Sometimes real speech: a voice note can thank someone, or name a broadcaster.
SUSPECT: tuple[str, ...] = (
    "Vielen Dank",
    "Vielen Dank fürs Zuschauen",
    "Thanks for watching",
    "Thank you for watching",
    "Copyright WDR",
    "SWR",
)

# What may follow a credit and still be the same credit: "für funk", a year.
_TAIL_WORDS = frozenset({"für", "funk"})
_NOT_A_WORD = re.compile(r"[^\w]+", re.UNICODE)


def normalised(text: str) -> tuple[str, ...]:
    """Lowercase words, punctuation dropped: ``"ZDF für funk, 2017."`` -> zdf für funk 2017."""
    folded = unicodedata.normalize("NFC", text).casefold()
    return tuple(word for word in _NOT_A_WORD.sub(" ", folded).split() if word)


_CERTAIN = tuple(normalised(entry) for entry in CERTAIN)
_SUSPECT = tuple(normalised(entry) for entry in SUSPECT)


def _is_one_of(words: tuple[str, ...], entries: tuple[tuple[str, ...], ...]) -> bool:
    for entry in entries:
        if words[: len(entry)] != entry:
            continue
        tail = words[len(entry) :]
        if all(word.isdigit() or word in _TAIL_WORDS for word in tail):
            return True
    return False


def is_certain(text: str) -> bool:
    """Whether this segment is a subtitle credit and nothing else."""
    words = normalised(text)
    return bool(words) and _is_one_of(words, _CERTAIN)


def is_suspect(text: str) -> bool:
    """Whether this segment is a phrase from either list and nothing else."""
    words = normalised(text)
    return bool(words) and (_is_one_of(words, _CERTAIN) or _is_one_of(words, _SUSPECT))
