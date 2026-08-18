"""Mechanical hallucination filter.

Every ``Event`` and ``ActionItem`` carries a ``SourceRef`` with a verbatim
quote. This module checks that the quote actually occurs in the file it claims
to come from. A record whose quote is not there is, by construction, not
supported by the source - so by default it is dropped and counted.

The counting is the point as much as the dropping: a high drop rate is the
user's signal that the model or the prompt is bad, and it is visible per email
rather than buried.

Matching rules, in order:

1. Exact substring **after normalisation** - NFC, whitespace collapsed,
   casefolded. This is the primary rule and carries almost all of the traffic:
   reflowing and re-casing are the only differences a model reliably
   introduces, and normalisation already absorbs both.
2. A deliberately narrow *near-miss* path for transcription noise (one dropped
   umlaut, one swapped character - the kind of damage OCR does to an
   attachment before the model ever sees it). It requires the quote and the
   candidate span to be **the same words in the same order**, differing in at
   most one word by at most one character, with **identical digits**. Set
   ``fuzzy_threshold`` to 1.0 to switch it off entirely.

Why the near-miss path is this strict
-------------------------------------
Since schema 2 an unverified record is *stored* with ``verified=False`` and
merely hidden at render time, so a false negative costs a line in the drop
count and nothing else - the record is still on disk and ``render
--include-unverified`` shows it. A false positive, by contrast, presents a
fabricated amount or date as a verified fact. The two errors are not
comparable, so this module is biased hard towards rejecting.

The predecessor scored *scattered character coverage* over a window three
times the quote's width and accepted at 0.92. Meaning-carrying edits are tiny
in character terms, so it certified an altered amount (1.250,00 -> 9.250,00),
an altered date (15. Juli -> 16. Juli), an inserted negation, and even two
words stitched together from different sentences. A filter that certifies
those is worse than no filter.

Records below ``min_confidence`` are flagged too, and counted separately, so a
low-confidence guess and a hallucinated quote are distinguishable in the
report. ``min_confidence`` applies to events only, because ``ActionItem``
carries no confidence field to compare.
"""

from __future__ import annotations

from dataclasses import replace
from difflib import SequenceMatcher
import re
import unicodedata

from email_to_disk.analysis.schema import (
    ActionItem,
    EmailAnalysis,
    Event,
    Participant,
    ParticipantSource,
    SourceRef,
    VerificationSummary,
    precision_for,
)

_WHITESPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"\w+", re.UNICODE)
_DIGIT_RE = re.compile(r"\d")

DEFAULT_FUZZY_THRESHOLD = 0.92

# A near miss must be *at most* this many words away from the source span.
# One: transcription noise damages a word, it does not rewrite a sentence.
_MAX_DIFFERING_WORDS = 1

# Below this length a quote carries too little evidence to be worth
# approximating - short spans are exactly where words stitched from unrelated
# sentences look convincing. Short quotes can still verify *exactly*.
_MIN_NEAR_MISS_LENGTH = 24

# Guard rails so the near-miss search stays O(document) and not O(n*m).
# An alignment attempt is a word-by-word walk that stops at the second
# mismatch, so it is cheap enough for the budget to be generous - and it should
# be, because exhausting it rejects a record that might well be genuine.
_ANCHOR_CANDIDATES = 3
_MAX_ALIGNMENTS = 1000


def normalise_whitespace(text: str) -> str:
    """Collapse every run of whitespace to a single space and strip the ends."""
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def normalise_for_matching(text: str) -> str:
    """Normalisation used for quote comparison: NFC, whitespace-collapsed, casefolded.

    Case is folded because a model that re-cases a word has still pointed at
    the right span; whitespace is collapsed because reflowing is the single
    most common harmless difference between a quote and its source.
    """
    return normalise_whitespace(unicodedata.normalize("NFC", text or "")).casefold()


def quote_overlap(quote: str, source_text: str) -> float:
    """Longest contiguous run of ``quote`` present in ``source_text``, as a fraction.

    Measures *how far* a failing quote is from its source, which the boolean
    verdict cannot express: 0.9 is a paraphrase, 0.2 is an invention. Uses the
    same normalisation as matching so the two agree, and the longest single
    block rather than a sum of scattered ones - words lifted from different
    sentences and stitched together must not score highly.
    """
    needle = normalise_for_matching(quote)
    haystack = normalise_for_matching(source_text)
    if not needle or not haystack:
        return 0.0
    match = SequenceMatcher(None, needle, haystack, autojunk=False).find_longest_match(
        0, len(needle), 0, len(haystack)
    )
    return match.size / len(needle)


def quote_occurs(quote: str, source_text: str, *, fuzzy_threshold: float = DEFAULT_FUZZY_THRESHOLD) -> bool:
    """True when ``quote`` is present in ``source_text``.

    Exact-after-normalisation first; the near-miss path only runs if that fails
    and ``fuzzy_threshold`` is below 1.0.
    """
    needle = normalise_for_matching(quote)
    if not needle:
        return False
    haystack = normalise_for_matching(source_text)
    if not haystack:
        return False
    if needle in haystack:
        return True
    if fuzzy_threshold >= 1.0:
        return False
    return _near_miss_contains(needle, haystack, fuzzy_threshold)


def _near_miss_contains(needle: str, haystack: str, threshold: float) -> bool:
    """Bounded search for a span that is the same words as ``needle``.

    A candidate span is accepted only when *every one* of these holds:

    * the quote is at least ``_MIN_NEAR_MISS_LENGTH`` characters long;
    * the span has exactly as many words as the quote, in the same order - no
      word may be inserted or deleted;
    * at most ``_MAX_DIFFERING_WORDS`` of those aligned words differ, and a
      differing pair must be within a single character edit of each other;
    * no differing word contains a digit, and the quote and the span have the
      **same digits in the same order**;
    * the span, which is the same width as the quote rather than three times
      it, is at least ``threshold`` similar to the quote character for
      character.

    The word-alignment rule is doing most of the work, and it is deliberately
    the whole mechanism rather than a list of dangerous words: "no word may be
    inserted or deleted" rejects an interpolated negation in any language,
    without this domain-neutral module knowing any language's negation
    particles. It is also a stronger contiguity guarantee than a longest-run
    threshold would be, and unlike a longest run it does not collapse when the
    one damaged character happens to sit in the middle of the quote.
    """
    quote_words = list(_WORD_RE.finditer(needle))
    if not quote_words:
        return False
    # Compare from the first word to the last, so leading/trailing punctuation
    # on either side cannot skew the similarity ratio.
    core = needle[quote_words[0].start() : quote_words[-1].end()]
    if len(core) < _MIN_NEAR_MISS_LENGTH:
        return False

    tokens = [m.group(0) for m in quote_words]
    source_words = list(_WORD_RE.finditer(haystack))
    source_tokens = [m.group(0) for m in source_words]

    positions: dict[str, list[int]] = {}
    for index, token in enumerate(source_tokens):
        positions.setdefault(token, []).append(index)

    core_digits = "".join(_DIGIT_RE.findall(core))
    width = len(tokens)
    alignments = 0

    for anchor in _anchor_indices(tokens, positions):
        for found in positions[tokens[anchor]]:
            if alignments >= _MAX_ALIGNMENTS:
                return False
            alignments += 1
            start = found - anchor
            if start < 0 or start + width > len(source_tokens):
                continue
            if not _words_align(tokens, source_tokens[start : start + width]):
                continue
            span = haystack[source_words[start].start() : source_words[start + width - 1].end()]
            # Digits are inviolable. Amounts, dates, invoice and reference
            # numbers are the highest-value facts this tool extracts and the
            # least tolerable to approximate, so any difference at all rejects.
            if "".join(_DIGIT_RE.findall(span)) != core_digits:
                continue
            if SequenceMatcher(None, core, span, autojunk=False).ratio() >= threshold:
                return True
    return False


def _words_align(quote_tokens: list[str], span_tokens: list[str]) -> bool:
    """Same words, same order, at most one of them a single character out."""
    differing = 0
    for mine, theirs in zip(quote_tokens, span_tokens):
        if mine == theirs:
            continue
        differing += 1
        if differing > _MAX_DIFFERING_WORDS:
            return False
        if _DIGIT_RE.search(mine) or _DIGIT_RE.search(theirs):
            return False
        if not _within_one_edit(mine, theirs):
            return False
    return True


def _within_one_edit(first: str, second: str) -> bool:
    """True when one insertion, deletion or substitution turns one into the other."""
    if abs(len(first) - len(second)) > 1:
        return False
    if len(first) > len(second):
        first, second = second, first
    i = j = edits = 0
    while i < len(first) and j < len(second):
        if first[i] == second[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(first) == len(second):
            i += 1  # substitution
        j += 1  # insertion into `second`
    return True


def _anchor_indices(tokens: list[str], positions: dict[str, list[int]]) -> list[int]:
    """Positions in the quote to try aligning from, rarest word in the source first.

    Rarest, not longest. A long word can still be the commonest word in the
    document - "Vereinbarung" occurs 303 times in one of this project's own
    fixtures - and anchoring on it spends the entire search budget on unrelated
    paragraphs before ever reaching the real match, which made verification a
    function of document length rather than of the quote.

    Words absent from the source are skipped: those are the damaged ones, and a
    word that is not there cannot locate anything.
    """
    scored = sorted(
        (len(positions[token]), -len(token), index)
        for index, token in enumerate(tokens)
        if token in positions
    )
    return [index for _count, _length, index in scored[:_ANCHOR_CANDIDATES]]


def summary_line(summary: VerificationSummary) -> str:
    """One-line console description of a verification pass."""
    if summary.total == 0:
        return "no records to verify"
    parts = [f"{summary.verified}/{summary.total} records verified"]
    if summary.unverified:
        parts.append(f"{summary.unverified} unsupported quote(s)")
    if summary.low_confidence:
        parts.append(f"{summary.low_confidence} below min_confidence")
    if summary.missing_sources:
        parts.append(f"missing source file(s): {', '.join(summary.missing_sources)}")
    kept = summary.unverified + summary.low_confidence
    if kept:
        parts.append(f"{kept} kept but flagged")
    return f"{', '.join(parts)} (drop rate {summary.drop_rate:.0%})"


def verify_analysis(
    analysis: EmailAnalysis,
    sources: dict[str, str],
    *,
    min_confidence: float = 0.0,
    fuzzy_threshold: float = DEFAULT_FUZZY_THRESHOLD,
) -> EmailAnalysis:
    """Check every event and action item against ``sources`` and annotate them.

    ``sources`` maps a filename (as it appears in ``SourceRef.file``) to that
    file's text. A record naming a file that is not in ``sources`` cannot be
    supported and is marked unverified.

    Nothing is discarded: a failing record is stored with ``verified=False``
    and a ``verification_reason``, and filtered at render time instead. Local
    inference is expensive, so the artifact keeps everything the model produced
    and presentation decides what to show - which makes the decision revisitable
    for free rather than costing a full re-run.
    """
    checked_events: list[Event] = []
    checked_items: list[ActionItem] = []
    total = verified = unverified = low_confidence = 0
    missing: set[str] = set()

    for event in analysis.events:
        total += 1
        event = _with_corrected_precision(event)
        ok, reason = _check(event.source.file, event.source.quote, sources, fuzzy_threshold, missing)
        if ok and event.confidence < min_confidence:
            ok, reason = False, "confidence"
        if ok:
            verified += 1
            checked_events.append(replace(event, verified=True, verification_reason="", overlap=1.0))
            continue
        if reason == "confidence":
            low_confidence += 1
        else:
            unverified += 1
        checked_events.append(
            replace(event, verified=False, verification_reason=reason, overlap=_overlap_for(event.source, sources))
        )

    for item in analysis.action_items:
        total += 1
        ok, reason = _check(item.source.file, item.source.quote, sources, fuzzy_threshold, missing)
        if ok:
            verified += 1
            checked_items.append(replace(item, verified=True, verification_reason="", overlap=1.0))
            continue
        unverified += 1
        checked_items.append(
            replace(item, verified=False, verification_reason=reason, overlap=_overlap_for(item.source, sources))
        )

    summary = VerificationSummary(
        total=total,
        verified=verified,
        unverified=unverified,
        low_confidence=low_confidence,
        missing_sources=tuple(sorted(missing)),
    )
    return replace(
        analysis,
        participants=_checked_participants(analysis, sources, fuzzy_threshold, missing),
        events=tuple(checked_events),
        action_items=tuple(checked_items),
        verification=summary,
    )


def _checked_participants(
    analysis: EmailAnalysis,
    sources: dict[str, str],
    fuzzy_threshold: float,
    missing: set[str],
) -> tuple[Participant, ...]:
    """Verify the participants the model read out of the text; pass the rest through.

    A ``document`` participant is a claim about what a file says, so it is
    checked exactly like an event's quote - same matcher, same threshold, same
    overlap measurement. A ``headers`` participant is not a claim about any file
    and has no quote to check; an ``unrecorded`` one comes from before schema 7
    and cannot be checked after the fact without inventing which kind it was.
    Both are returned untouched rather than marked either way.

    **They are deliberately not added to ``VerificationSummary``.** That summary
    counts events and action items, and every stored drop rate in the archive -
    and every figure `report` prints about them - was computed on that
    denominator. Folding a new record type in would silently change what the
    number means and make it incomparable with every one already written down.
    `report` counts participants separately instead.
    """
    checked: list[Participant] = []
    for participant in analysis.participants:
        if participant.provenance != ParticipantSource.DOCUMENT.value or participant.source is None:
            checked.append(participant)
            continue
        ok, reason = _check(
            participant.source.file, participant.source.quote, sources, fuzzy_threshold, missing
        )
        if ok:
            checked.append(replace(participant, verified=True, verification_reason="", overlap=1.0))
            continue
        checked.append(
            replace(
                participant,
                verified=False,
                verification_reason=reason,
                overlap=_overlap_for(participant.source, sources),
            )
        )
    return tuple(checked)


def _with_corrected_precision(event: Event) -> Event:
    """Replace a ``precision`` that its own ``date`` does not support.

    ``precision`` and ``date`` are two separate model-authored fields, and
    ``DatePrecision.coerce`` only ever checked that ``precision`` is one of the
    four enum members - never that it agrees with the date beside it. So a
    stored record could claim ``date="2024-07"`` with ``precision="day"``, an
    invented day that no text supports, or ``date="2024-07-15"`` with
    ``precision="year"``, which throws away a day the model did read.

    The date string is the better witness of the two: it is what the renderer
    sorts by and prints, and it is what a reader sees. So precision is derived
    from it rather than trusted alongside it. This is the same move verification
    makes everywhere else - prefer the checkable artifact to the model's claim
    about it - applied to a field that had been exempt from it.

    Downgrading here cannot invent precision: an unreadable or absent date
    yields ``unknown``.
    """
    derived = precision_for(event.date)
    if derived == event.precision:
        return event
    return replace(event, precision=derived)


def _overlap_for(source: SourceRef, sources: dict[str, str]) -> float:
    """How much of a failing record's quote is in the file it cited."""
    text = sources.get(source.file)
    if text is None:
        return 0.0
    return quote_overlap(source.quote, text)


def _check(
    file: str,
    quote: str,
    sources: dict[str, str],
    fuzzy_threshold: float,
    missing: set[str],
) -> tuple[bool, str]:
    text = sources.get(file)
    if text is None:
        if file:
            missing.add(file)
        return False, "missing-source"
    if quote_occurs(quote, text, fuzzy_threshold=fuzzy_threshold):
        return True, ""
    return False, "quote"
