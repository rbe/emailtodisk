"""Mechanical hallucination filter.

Every ``Event`` and ``ActionItem`` carries a ``SourceRef`` with a verbatim
quote. This module checks that the quote actually occurs in the file it claims
to come from. A record whose quote is not there is, by construction, not
supported by the source - so by default it is dropped and counted.

The counting is the point as much as the dropping: a high drop rate is the
user's signal that the model or the prompt is bad, and it is visible per email
rather than buried.

Matching rules, in order. **Only the first one verifies.** The others say how a
failing quote failed, because that decides how it is graded and shown:

1. Exact substring **after normalisation**, **on word boundaries**.
   Normalisation is NFC, soft and line-break hyphens undone, whitespace
   collapsed, casefolded. This rule carries almost all of the traffic:
   reflowing and re-casing are the differences a model reliably introduces,
   and normalisation absorbs both. Where the quote begins with a letter or
   digit, the source must not continue that word before it; where it ends
   with one, the source must not continue it after. Every occurrence is
   tried, so one that sits inside a longer word does not hide a proper one.
   The source is the file's text and, when the caller passes them, its other
   ``readings``: a mail body's quoted blocks without the ``>`` markers, one
   block at a time, so a sentence that wraps across two quoted lines is
   found as a reader sees it (bug 91) and a quote joining the replier's line
   to the quoted one below it is not.
2. A quote present *only* inside longer words - "able to attend" in "unable
   to attend", "ja" in "Januar" - fails with reason ``partial-word``. Every
   character is there, so its measured overlap is 1.0 and it grades
   ``near_miss`` without any special case.
3. A deliberately narrow *near-miss* path for transcription noise (one dropped
   umlaut, one swapped character - the kind of damage OCR does to an
   attachment before the model ever sees it). It requires the quote and the
   candidate span to be **the same words in the same order**, differing in at
   most one word by at most one character, with **identical digits**. A quote
   found this way fails with reason ``near-miss`` and its measured overlap,
   and ``schema.grade_for`` grades it ``near_miss`` whatever that overlap is.
   Set ``fuzzy_threshold`` to 1.0 to switch the path off; such a quote then
   fails as a plain ``quote``.
4. Anything else fails with reason ``quote``, graded by its measured overlap.

Why a near miss is never verified
---------------------------------
One character is the whole difference between "keine" and "eine", "Juni" and
"Juli", "not" and "now", "He" and "She". The near-miss path cannot tell a
letter OCR damaged from one the model changed - nothing that does not know the
language can - and it used to store what it found as ``verified=True,
overlap=1.0``: an approximate match recorded as exact, with nothing on disk to
say otherwise (audit RV1). So it decides the *grade* - grounded, shown with a
caveat - and never the *verdict*. The same goes for a match inside a longer
word (RV6): "zumutbar" is in "unzumutbar", and it says the opposite.

Why the near-miss path is still this strict
-------------------------------------------
Since schema 2 an unverified record is *stored* with ``verified=False`` and
merely hidden at render time, so a false negative costs a line in the drop
count and nothing else - the record is still on disk and ``render
--include-unverified`` shows it. A false positive, by contrast, presents a
fabricated amount or date as a verified fact. The two errors are not
comparable, so this module is biased hard towards rejecting.

The path no longer verifies, but its reason now carries a grade on its own,
past the overlap cut - so a looser path would show inventions as grounded. The
rules in ``_near_miss_contains`` are what the ``near-miss`` reason promises,
and they stay.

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

from collections.abc import Mapping, Sequence
from dataclasses import replace
from difflib import SequenceMatcher
import re
import unicodedata

from email_to_disk.analysis.schema import (
    NEAR_MISS_REASON,
    ActionItem,
    EmailAnalysis,
    Event,
    Participant,
    ParticipantSource,
    SourceRef,
    VerificationSummary,
    precision_for,
)
from email_to_disk.analysis.quote_dates import date_check

_WHITESPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"\w+", re.UNICODE)
_DIGIT_RE = re.compile(r"\d")

# U+00AD marks where a word *may* break. It is invisible unless it does, so a
# PDF's text layer can carry it mid-word where no reader and no model sees it.
_SOFT_HYPHEN = "­"
# A soft hyphen the extractor left at a line end, with the break itself. It is
# inside a word by definition, so it joins unconditionally.
_SOFT_HYPHEN_BREAK_RE = re.compile("­[^\\S\\n]*\\n[^\\S\\n]*")
# A hyphen ending a line, directly after a letter or digit, with a word
# starting the next line: "Zahlungs-\nerinnerung", "E-\nMail". What the
# character after it is decides what the hyphen was; see `_rejoin`. Requiring a
# word character *before* it leaves a free-standing dash ("Unterlagen -\nwie")
# alone: that is punctuation, not hyphenation. One newline only - a blank line
# is a paragraph break, and nothing hyphenates across one.
_LINE_BREAK_HYPHEN_RE = re.compile(r"(?<=\w)-[^\S\n]*\n[^\S\n]*(?=\w)")

# Typographic punctuation and its plain spelling. A letter quotes with „…“ or
# »…«, types ’ for an apostrophe and – for a range or an aside; a model
# copying the sentence routinely writes " ' and -. The near-miss path used to
# absorb that as a one-character difference; now that a near miss is never
# verified, the fold has to happen here, where case and whitespace are
# folded, for the same reason: none of these changes what a sentence says.
_TYPOGRAPHIC = str.maketrans(
    {
        "„": '"',
        "“": '"',
        "”": '"',
        "‟": '"',
        "«": '"',
        "»": '"',
        "″": '"',
        "‚": "'",
        "‘": "'",
        "’": "'",
        "‛": "'",
        "‹": "'",
        "›": "'",
        "′": "'",
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "―": "-",
        "−": "-",
    }
)

# Why a record failed, as stored in `verification_reason`. NEAR_MISS_REASON
# lives in schema.py because `grade_for` reads it.
QUOTE_REASON = "quote"
PARTIAL_WORD_REASON = "partial-word"
MISSING_SOURCE_REASON = "missing-source"
LOW_CONFIDENCE_REASON = "confidence"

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
    """Normalisation used for quote comparison: NFC, hyphenation undone, typographic punctuation folded, whitespace-collapsed, casefolded.

    Case is folded because a model that re-cases a word has still pointed at
    the right span; whitespace is collapsed because reflowing is the single
    most common harmless difference between a quote and its source.

    Hyphenation is undone for the same reason as reflowing, one layer down
    (audit RV9): a letter that arrives as PDF breaks "Zahlungserinnerung" as
    "Zahlungs-\\nerinnerung", or carries invisible soft hyphens, and the
    model - which reads the word, not the layout - quotes it whole. Before
    this the correct quote measured 0.79, under the near-miss cut, and was
    hidden. It runs before whitespace is collapsed, because the newline is
    what says the hyphen was a line break, and before casefolding, because
    the case of the next letter is what says which kind.

    Applied to quote and source alike, and shared with `quote_overlap`, so
    the verdict and the measurement agree. Every caller compares normalised
    strings with each other; none maps a position back into the raw text,
    which is what makes it safe for this to change a string's length.
    """
    text = unicodedata.normalize("NFC", text or "")
    text = _SOFT_HYPHEN_BREAK_RE.sub("", text).replace(_SOFT_HYPHEN, "")
    text = _LINE_BREAK_HYPHEN_RE.sub(_rejoin, text)
    # After the rejoin, so a dash at a line end is never taken for hyphenation.
    text = text.translate(_TYPOGRAPHIC)
    return normalise_whitespace(text).casefold()


def _rejoin(match: re.Match[str]) -> str:
    """What a hyphen at a line end was, read off the character after the break.

    A lowercase letter continues the word the break split: the hyphen was the
    typesetter's and goes. An uppercase letter or a digit starts a part that
    keeps its hyphen in running text too - "E-Mail", "2023-2024" - so only
    the break goes. Anything else is left for whitespace collapse to handle.
    """
    following = match.string[match.end()]
    if following.islower():
        return ""
    if following.isupper() or following.isdigit():
        return "-"
    return match.group(0)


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


def quote_occurs(
    quote: str, source_text: str, *, fuzzy_threshold: float = DEFAULT_FUZZY_THRESHOLD
) -> bool:
    """True when ``quote`` verifies against ``source_text``: verbatim, on word boundaries.

    This is the gate, and nothing approximate passes it. ``fuzzy_threshold``
    is still accepted so existing callers keep working, but it cannot change
    the answer any more: it tunes the near-miss path, which since audit RV1
    grades a failing quote and never passes one. ``match_quote`` says *how* a
    quote failed.
    """
    return match_quote(quote, source_text, fuzzy_threshold=fuzzy_threshold) == ""


def match_quote(
    quote: str, source_text: str, *, fuzzy_threshold: float = DEFAULT_FUZZY_THRESHOLD
) -> str:
    """The ``verification_reason`` for ``quote`` against ``source_text``; "" when it verifies.

    Rules in the order the module docstring gives them: a verbatim match on
    word boundaries verifies; a verbatim match only inside longer words is
    ``PARTIAL_WORD_REASON``; a near miss (only tried when ``fuzzy_threshold``
    is below 1.0) is ``NEAR_MISS_REASON``; anything else is ``QUOTE_REASON``.
    """
    needle = normalise_for_matching(quote)
    if not needle:
        return QUOTE_REASON
    haystack = normalise_for_matching(source_text)
    if not haystack:
        return QUOTE_REASON
    if occurs_normalised(needle, haystack):
        return ""
    if needle in haystack:
        return PARTIAL_WORD_REASON
    if fuzzy_threshold >= 1.0:
        return QUOTE_REASON
    if _near_miss_contains(needle, haystack, fuzzy_threshold):
        return NEAR_MISS_REASON
    return QUOTE_REASON


def occurs_normalised(needle: str, haystack: str) -> bool:
    """True when ``needle`` occurs in ``haystack`` on word boundaries: the rule a verbatim quote verifies by.

    Both must already have been through `normalise_for_matching`; this does
    not normalise again, so a caller searching many texts for one quote pays
    for each normalisation once. `match_quote` decides with this, and so does
    anything that has to agree with it about where a quote is - attribution
    asks which stretch of a file holds a verified quote, and an answer that
    disagreed with the verifier would attribute a quote the verifier never
    found. An empty needle occurs nowhere.
    """
    if not needle or needle not in haystack:
        return False
    return _occurs_on_word_boundaries(needle, haystack)


def _occurs_on_word_boundaries(needle: str, haystack: str) -> bool:
    """True when some occurrence of ``needle`` does not continue a word on either side.

    Substring containment alone ignores where words end, so "able to attend"
    verified inside "unable to attend", "zumutbar" inside "unzumutbar" and
    "ja" inside "Januar" (audit RV6) - each a quote the source does not
    contain, and two of them its opposite. The boundary is only checked on a
    side where the needle itself begins or ends with a word character: a quote
    that ends on a full stop or starts after a comma has nothing to continue.

    Every occurrence is tried, not only the first, because the first may be
    the one inside a word and a later one the real quote. A scan rather than
    a regex built per quote: attribution asks this of every span of a file
    for every record citing it (feature 40), and a pattern per quote was a
    compile per call. ``_is_word_char`` is exactly what ``\\w`` matches.
    """
    guard_start = _is_word_char(needle[0])
    guard_end = _is_word_char(needle[-1])
    start = haystack.find(needle)
    while start != -1:
        end = start + len(needle)
        continues_before = (
            guard_start and start > 0 and _is_word_char(haystack[start - 1])
        )
        continues_after = (
            guard_end and end < len(haystack) and _is_word_char(haystack[end])
        )
        if not continues_before and not continues_after:
            return True
        start = haystack.find(needle, start + 1)
    return False


def _is_word_char(char: str) -> bool:
    """What ``\\w`` matches in a str pattern: an alphanumeric character or the underscore."""
    return char.isalnum() or char == "_"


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
            span = haystack[
                source_words[start].start() : source_words[start + width - 1].end()
            ]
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
    readings: Mapping[str, Sequence[str]] | None = None,
) -> EmailAnalysis:
    """Check every event and action item against ``sources`` and annotate them.

    ``sources`` maps a filename (as it appears in ``SourceRef.file``) to that
    file's text. A record naming a file that is not in ``sources`` cannot be
    supported and is marked unverified.

    ``readings`` maps a filename to further texts of that same file a quote
    may verify in: a mail body's quoted blocks without their ``>`` markers
    (`quoted_readings.marker_free_readings`, bug 91). The rule is unchanged -
    verbatim, on word boundaries - and only the verdict can come from a
    reading: a quote found in none of them keeps the reason and overlap the
    file itself gives. A file absent from ``sources`` stays missing whatever
    ``readings`` holds.

    Nothing is discarded: a failing record is stored with ``verified=False``
    and a ``verification_reason``, and filtered at render time instead. Local
    inference is expensive, so the artifact keeps everything the model produced
    and presentation decides what to show - which makes the decision revisitable
    for free rather than costing a full re-run.

    ``overlap=1.0`` is stamped on a verified record only, and only a verbatim
    match verifies, so the stamp is true. A near miss or a partial-word match
    fails like any other record and stores what was measured (audit RV1).

    Every event also gets its ``date_check``: whether a date its quote states
    agrees with ``date`` (bug 107). The forms of date read live in
    ``quote_dates.py``, so this module stays language-neutral. The check never
    changes the verdict - the quote is still in the source.
    """
    checked_events: list[Event] = []
    checked_items: list[ActionItem] = []
    total = verified = unverified = low_confidence = 0
    missing: set[str] = set()

    for event in analysis.events:
        total += 1
        event = _with_corrected_precision(event)
        # On every event, verified or not, and never part of the verdict: a
        # contradicted date stays on a verified record, filed as undated.
        event = replace(event, date_check=date_check(event.date, event.source.quote))
        ok, reason = _check(
            event.source.file,
            event.source.quote,
            sources,
            fuzzy_threshold,
            missing,
            readings,
        )
        if ok and event.confidence < min_confidence:
            ok, reason = False, LOW_CONFIDENCE_REASON
        if ok:
            verified += 1
            checked_events.append(
                replace(event, verified=True, verification_reason="", overlap=1.0)
            )
            continue
        if reason == LOW_CONFIDENCE_REASON:
            low_confidence += 1
        else:
            unverified += 1
        checked_events.append(
            replace(
                event,
                verified=False,
                verification_reason=reason,
                overlap=_overlap_for(event.source, sources),
            )
        )

    for item in analysis.action_items:
        total += 1
        ok, reason = _check(
            item.source.file,
            item.source.quote,
            sources,
            fuzzy_threshold,
            missing,
            readings,
        )
        if ok:
            verified += 1
            checked_items.append(
                replace(item, verified=True, verification_reason="", overlap=1.0)
            )
            continue
        unverified += 1
        checked_items.append(
            replace(
                item,
                verified=False,
                verification_reason=reason,
                overlap=_overlap_for(item.source, sources),
            )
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
        participants=_checked_participants(
            analysis, sources, fuzzy_threshold, missing, readings
        ),
        events=tuple(checked_events),
        action_items=tuple(checked_items),
        verification=summary,
    )


def _checked_participants(
    analysis: EmailAnalysis,
    sources: dict[str, str],
    fuzzy_threshold: float,
    missing: set[str],
    readings: Mapping[str, Sequence[str]] | None,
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
        if (
            participant.provenance != ParticipantSource.DOCUMENT.value
            or participant.source is None
        ):
            checked.append(participant)
            continue
        ok, reason = _check(
            participant.source.file,
            participant.source.quote,
            sources,
            fuzzy_threshold,
            missing,
            readings,
        )
        if ok:
            checked.append(
                replace(participant, verified=True, verification_reason="", overlap=1.0)
            )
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
    readings: Mapping[str, Sequence[str]] | None = None,
) -> tuple[bool, str]:
    """(verified, reason) for one quote. The only place records are matched,
    so events, action items and participants cannot drift apart on the rule.

    A quote the file's text does not hold verbatim is looked for, by the same
    rule (`occurs_normalised`), in the file's other ``readings`` - a quoted
    block without its ``>`` markers (bug 91). Found there, it verifies; found
    nowhere, it keeps the reason the file's text gave, so a near miss or a
    partial-word match is still graded as one."""
    text = sources.get(file)
    if text is None:
        if file:
            missing.add(file)
        return False, MISSING_SOURCE_REASON
    reason = match_quote(quote, text, fuzzy_threshold=fuzzy_threshold)
    if reason and readings and _occurs_in_a_reading(quote, readings.get(file, ())):
        return True, ""
    return reason == "", reason


def quote_occurs_in_file(quote: str, text: str, readings: Sequence[str] = ()) -> bool:
    """True when ``quote`` verifies against a file: its ``text``, or one of its ``readings``.

    The verdict `_check` gives a model's record, for a quote a person typed
    (`corpus correct --add`, and `review` checking that add again), so the
    operator and the verifier agree on what is verbatim.
    """
    return quote_occurs(quote, text) or _occurs_in_a_reading(quote, readings)


def _occurs_in_a_reading(quote: str, readings: Sequence[str]) -> bool:
    """True when ``quote`` is verbatim, on word boundaries, in one of ``readings``."""
    needle = normalise_for_matching(quote)
    if not needle:
        return False
    return any(
        occurs_normalised(needle, normalise_for_matching(text)) for text in readings
    )
