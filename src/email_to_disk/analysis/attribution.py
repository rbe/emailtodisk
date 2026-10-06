"""Which stretch of a file a record's quote lies in, and so who said it, to whom and when.

[Feature 40](../../../docs/features/40-who-said-it-and-when.md): each cited file
is cut into spans, each with one envelope (``archive/envelope.py``), and a
record takes the envelope of the span its quote lies in. This module is that
step and nothing else. It reads spans a source's own module cut, and it decides
no identity: the names it returns are resolved by the index, by the rules the
person model applies to every other string that names someone.

**A quote from someone else's text is attributed to its own author or to
nobody, never to the person quoting it.** Each location says how a record's
envelope was found, and each is one way of keeping that rule:

- ``quote``: the quote is in the file, by the verifier's own rule
  (`verify.occurs_normalised`), and every span holding it has the same authors.
- ``citation``: it is not there verbatim - a paraphrase, a quote running
  across two messages - but every statement in the file has the same authors,
  so whoever wrote the file wrote it.
- ``ambiguous``: it is in spans whose authors differ: the replier repeating a
  sentence that also sits in the quoted history, or a chat system note holding
  the same words as a person (review RQ5). Choosing one is a guess, so the
  envelope is unknown.
- ``unlocated``: it is not there verbatim, and the file holds more than one
  author's text or none; or it is there only in ``other`` text.
- ``no-source``: the cited file has no spans: missing, unreadable, or not cut.

``other`` spans - a chat's header lines, a context marker - are nobody's
statement. They are never a location and never count as an author, and a quote
found only there was written by the pipeline, not by the file's author, so the
citation rule does not hand it to them: it is attributed to nobody.

**Authors are compared as people, not as objects.** Two spans by one speaker at
different minutes carry different cues and different times, and one speaker
saying it twice is still one speaker. A party is its casefolded,
whitespace-collapsed name and its casefolded address; nothing more is folded,
for the person model's reason: "Anna" and "Anna <anna@example.test>" may be two
people, and only the index can say they are one. No author at all (a system
note) is a value of its own, never a match for a named one.

**Several holding spans merge**, and a citation merges every statement in its
file the same way. The authors are kept. Every other field is kept only where
all of them agree, compared as people and as stated times the same way; a
field they disagree on becomes unknown, because the two copies state two
different things. The record is read from the first holding span that is the
writer's own text - neither quoted history nor reference-only context - so the
replier repeating a sentence that also sits in quoted history is not a copy of
it.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
import re

from email_to_disk.analysis.verify import (
    normalise_for_matching,
    normalise_whitespace,
    occurs_normalised,
)
from email_to_disk.archive.envelope import (
    UNKNOWN_ENVELOPE,
    Envelope,
    Moment,
    Party,
    Span,
    SpanKind,
)

LOCATION_QUOTE = "quote"
LOCATION_CITATION = "citation"
LOCATION_AMBIGUOUS = "ambiguous"
LOCATION_UNLOCATED = "unlocated"
LOCATION_NO_SOURCE = "no-source"

#: Every location, in the order the module docstring gives them.
LOCATIONS: tuple[str, ...] = (
    LOCATION_QUOTE,
    LOCATION_CITATION,
    LOCATION_AMBIGUOUS,
    LOCATION_UNLOCATED,
    LOCATION_NO_SOURCE,
)


@dataclass(frozen=True)
class Attribution:
    """Where a record's quote lies, and the envelope it takes from there.

    ``envelope`` is ``UNKNOWN_ENVELOPE`` for ``ambiguous``, ``unlocated`` and
    ``no-source``. ``span`` is the span the record is read from: the chosen
    holding span for a ``quote``, the file's first statement span for a
    ``citation``, and None otherwise, because no one span is it.
    """

    location: str
    envelope: Envelope
    span: Span | None


class SpanIndex:
    """One file's spans, with the texts a quote is looked for in normalised once.

    A file is searched once per record citing it, and a chat burst or a long
    letter is cited by many records; normalising per search would redo the
    same work for each.
    """

    def __init__(self, spans: Sequence[Span]) -> None:
        self.spans: tuple[Span, ...] = tuple(spans)
        #: Every span that is someone's text: all but ``other``.
        self.statements: tuple[Span, ...] = tuple(
            span for span in self.spans if _is_statement(span)
        )
        self._texts: tuple[tuple[str, ...], ...] = tuple(
            tuple(normalise_for_matching(text) for text in span.searchable())
            for span in self.spans
        )

    def holding(self, quote: str) -> list[Span]:
        """Every span holding ``quote`` verbatim, ``other`` spans included, in text order.

        A span holds the quote when its text or its ``plain`` form does, so a
        quote running across two ``>``-quoted lines is found without the
        markers between its words.
        """
        needle = normalise_for_matching(quote or "")
        if not needle:
            return []
        return [
            span
            for span, texts in zip(self.spans, self._texts)
            if any(occurs_normalised(needle, text) for text in texts)
        ]

    def locate(self, quote: str) -> list[Span]:
        """The statement spans holding ``quote`` verbatim, in text order. Never an ``other`` span."""
        return [span for span in self.holding(quote) if _is_statement(span)]


def attribute(quote: str, spans: SpanIndex | None) -> Attribution:
    """Where ``quote`` lies in the cited file's ``spans``, and the envelope it takes.

    ``spans`` is None when the cited file was never cut. An empty quote is
    located nowhere, so the citation rule decides it. Never raises on any
    quote, None and empty included.
    """
    if spans is None or not spans.spans:
        return Attribution(LOCATION_NO_SOURCE, UNKNOWN_ENVELOPE, None)
    holding = spans.holding(quote)
    located = [span for span in holding if _is_statement(span)]
    if located:
        if not _one_author(located):
            return Attribution(LOCATION_AMBIGUOUS, UNKNOWN_ENVELOPE, None)
        chosen = _read_from(located)
        return Attribution(LOCATION_QUOTE, _merged(chosen, located), chosen)
    if holding:
        # Verbatim, but only in text nobody wrote: a header, a marker.
        return Attribution(LOCATION_UNLOCATED, UNKNOWN_ENVELOPE, None)
    if spans.statements and _one_author(spans.statements):
        chosen = spans.statements[0]
        return Attribution(LOCATION_CITATION, _merged(chosen, spans.statements), chosen)
    return Attribution(LOCATION_UNLOCATED, UNKNOWN_ENVELOPE, None)


def same_statement(a: str, b: str) -> bool:
    """True when two quotes are the same statement: equal once normalised, or one inside the other.

    Inside means on word boundaries, by the verifier's rule: "zahlen" is not
    inside "bezahlen". This is how a record read from quoted history is
    recognised as a copy of one its original's own message holds - the model
    quotes the same sentence a little longer or shorter in each, never
    reworded. An empty quote is no statement and is the same as nothing.
    """
    first = normalise_for_matching(a or "")
    second = normalise_for_matching(b or "")
    if not first or not second:
        return False
    return first == second or occurs_normalised(first, second) or occurs_normalised(second, first)


def _is_statement(span: Span) -> bool:
    return span.kind != SpanKind.OTHER.value


def _read_from(holding: Sequence[Span]) -> Span:
    """The first holding span that is the writer's own text, else the first one."""
    for span in holding:
        if span.kind != SpanKind.QUOTED.value and not span.reference_only:
            return span
    return holding[0]


def _one_author(spans: Sequence[Span]) -> bool:
    return len({_authors_key(span.envelope) for span in spans}) == 1


def _party_key(party: Party | None) -> tuple[str, str] | None:
    """A party as a person: casefolded, whitespace-collapsed name and address. None names nobody."""
    if party is None:
        return None
    name = normalise_whitespace(party.name).casefold()
    address = normalise_whitespace(party.address).casefold()
    if not name and not address:
        return None
    return name, address


def _parties_key(parties: Iterable[Party]) -> frozenset[tuple[str, str]]:
    return frozenset(key for key in (_party_key(p) for p in parties) if key is not None)


def _authors_key(envelope: Envelope) -> frozenset[tuple[str, str]]:
    return _parties_key(envelope.authors)


def _moment_key(moment: Moment | None) -> tuple[str, ...] | None:
    """A time as stated: its stamp and precision, or its text when it did not parse."""
    if moment is None:
        return None
    if moment.stamp.strip():
        return ("stamp", moment.stamp.strip(), moment.precision)
    text = normalise_whitespace(moment.text)
    return ("text", text) if text else None


def _merged(chosen: Span, spans: Sequence[Span]) -> Envelope:
    """``chosen``'s envelope, keeping each field all of ``spans`` agree on and no other."""
    own = chosen.envelope
    if len(spans) == 1:
        return own
    envelopes = [span.envelope for span in spans]

    def agreed(key: Callable[[Envelope], Hashable]) -> bool:
        return len({key(envelope) for envelope in envelopes}) == 1

    return Envelope(
        authors=own.authors,
        addressees=own.addressees if agreed(lambda e: _parties_key(e.addressees)) else (),
        passed_on_by=own.passed_on_by if agreed(lambda e: _party_key(e.passed_on_by)) else None,
        passed_on_at=own.passed_on_at if agreed(lambda e: _moment_key(e.passed_on_at)) else None,
        signed_by=own.signed_by if agreed(lambda e: _party_key(e.signed_by)) else None,
        said_at=own.said_at if agreed(lambda e: _moment_key(e.said_at)) else None,
        public=own.public if agreed(lambda e: bool(e.public)) else False,
        disputed=own.disputed if agreed(lambda e: frozenset(e.disputed)) else frozenset(),
    )


# ---------------------------------------------------------------------------
# About whom: the people a quote names
# ---------------------------------------------------------------------------

ALIAS_ADDRESS = "address"
ALIAS_NAME = "name"

#: An address-shaped token in normalised text: one ``@`` with the characters an
#: address is made of on both sides, cut at whitespace, brackets and the
#: punctuation that sits around an address in prose.
_ADDRESS_TOKEN = re.compile(r"[^\s@<>()\[\]{},;:\"'`|]+@[^\s@<>()\[\]{},;:\"'`|]+")
_WORD = re.compile(r"\w+")
_WORD_CHAR = re.compile(r"\w")

#: One alias entry: (alias, person id, kind, conversation scope, from people.json).
AliasEntry = tuple[str, int, str, str, bool]

#: Where an alias is known: (kind, scope, normalised alias). The empty scope is
#: corpus-wide.
_Key = tuple[str, str, str]


class AliasMatcher:
    """The people a quote names, found by exact occurrence of an alias the person model holds.

    Decision 5's first source of ``about``, with no model run. Every rule is a
    refusal; a name it misses is a person query's known gap, a name it matches
    wrongly is a fact the archive asserts:

    - **An address** matches anywhere in the quote, casefolded, but only as a
      whole address: ``anna@example.test`` is not found in
      ``hanna@example.test`` or ``anna@example.test.de``.
    - **A name** matches on word boundaries after the normalisation quotes are
      verified under, so "Anna Schmidt" is not found in "Johanna Schmidtke".
      No fuzzy matching, no stripped honorific, no expanded initial.
    - **A one-word name** matches only when it is scoped to this conversation
      or comes from ``people.json``. A one-word display name from mail
      headers - "Buchhaltung", "Anna" - is too often a role, or a first name
      many people share, for a sentence that mentions it to be about the one
      person whose header happened to carry it.
    - **A conversation's display name** matches only in that conversation, and
      there it is decided before any corpus-wide alias, as ``people.py``
      resolves it.
    - **A string claimed by more than one person, or listed in
      ``shared_names``,** never matches.
    - **The longer occurrence decides.** An alias found inside a longer
      alias's occurrence does not match: "Maria Schmidt" inside "Anna Maria
      Schmidt" is part of a longer name, and when that longer name is
      ambiguous the quote names one of its claimants, not whoever owns the
      shorter string. Nor does a name inside an address-shaped token.

    Aliases are indexed by their first word, so a quote is checked against the
    aliases that start with one of its own words, not against every alias.
    """

    def __init__(self, entries: Iterable[AliasEntry], *, shared: Iterable[str] = ()) -> None:
        """``entries`` are ``(alias, person id, kind, scope, manual)``.

        ``kind`` is ``address`` or ``name``; any other entry is ignored.
        ``scope`` is "" for a corpus-wide alias, else the conversation it is a
        display name in. ``manual`` says the alias came from ``people.json``.
        ``shared`` holds the strings ``shared_names`` lists.
        """
        shared_texts = {normalise_for_matching(value) for value in shared} - {""}
        claims: dict[_Key, dict[int, tuple[str, bool]]] = {}
        for alias, person_id, kind, scope, manual in entries:
            if kind not in (ALIAS_ADDRESS, ALIAS_NAME):
                continue
            text = normalise_for_matching(alias)
            if not text:
                continue
            owners = claims.setdefault((kind, _scope_key(scope), text), {})
            given, from_people_json = owners.get(person_id, (alias, False))
            owners[person_id] = (given, from_people_json or bool(manual))

        #: Every known alias, with the person it names or None when it is refused.
        self._known: dict[_Key, tuple[int, str] | None] = {}
        #: First word -> {normalised name alias: where that word starts in it}.
        self._by_first_word: dict[str, dict[str, int]] = {}
        for key, owners in claims.items():
            kind, scope, text = key
            self._known[key] = _winner(kind, scope, text, owners, shared_texts)
            if kind == ALIAS_NAME:
                first = _WORD.search(text)
                if first is not None:
                    self._by_first_word.setdefault(first.group(0), {})[text] = first.start()

    def people_in(self, quote: str, *, conversation: str = "") -> list[tuple[int, str]]:
        """``(person id, alias as the entry gave it)`` for each person ``quote`` names, in text order.

        One pair per person, however often or under however many aliases the
        quote names them. ``conversation`` is the unit's conversation, "" for
        anything that is not a chat.
        """
        text = normalise_for_matching(quote or "")
        if not text:
            return []
        scope = _scope_key(conversation)
        found: list[tuple[int, int, tuple[int, str] | None]] = []

        addresses = _address_tokens(text)
        for start, end in addresses:
            known, winner = self._lookup(ALIAS_ADDRESS, text[start:end], scope)
            if known:
                found.append((start, end, winner))

        for word in _WORD.finditer(text):
            for alias, offset in self._by_first_word.get(word.group(0), {}).items():
                start = word.start() - offset
                end = start + len(alias)
                if start < 0 or not text.startswith(alias, start):
                    continue
                if not _on_word_boundaries(text, start, end):
                    continue
                if any(a < end and start < b for a, b in addresses):
                    continue
                known, winner = self._lookup(ALIAS_NAME, alias, scope)
                if known:
                    found.append((start, end, winner))

        people: list[tuple[int, str]] = []
        seen: set[int] = set()
        for _start, _end, winner in sorted(_outermost(found), key=lambda hit: (hit[0], hit[1])):
            if winner is None or winner[0] in seen:
                continue
            seen.add(winner[0])
            people.append(winner)
        return people

    def _lookup(self, kind: str, text: str, scope: str) -> tuple[bool, tuple[int, str] | None]:
        """Whether ``text`` is an alias here, and whom it names. This conversation's names first."""
        if scope and (kind, scope, text) in self._known:
            return True, self._known[(kind, scope, text)]
        if (kind, "", text) in self._known:
            return True, self._known[(kind, "", text)]
        return False, None


def _scope_key(conversation: str) -> str:
    """A conversation as ``people.normalise`` keys it: casefolded, whitespace collapsed."""
    return normalise_whitespace(conversation or "").casefold()


def _winner(
    kind: str,
    scope: str,
    text: str,
    owners: dict[int, tuple[str, bool]],
    shared: set[str],
) -> tuple[int, str] | None:
    """The one person an alias names, or None when the matcher's rules refuse it."""
    if len(owners) != 1 or text in shared:
        return None
    [(person_id, (given, manual))] = owners.items()
    if kind == ALIAS_NAME and not scope and not manual and len(text.split()) == 1:
        return None
    return person_id, given


def _address_tokens(text: str) -> list[tuple[int, int]]:
    """``(start, end)`` of each address-shaped token, without the punctuation around it.

    Only a leading dot is trimmed (an ellipsis; no address starts with one)
    and trailing characters no domain ends in, so a longer address stays
    longer: ``-anna@example.test`` is not ``anna@example.test``.
    """
    tokens: list[tuple[int, int]] = []
    for match in _ADDRESS_TOKEN.finditer(text):
        start, end = match.span()
        while start < end and text[start] == ".":
            start += 1
        while end > start and not _WORD_CHAR.match(text[end - 1]):
            end -= 1
        if "@" in text[start:end]:
            tokens.append((start, end))
    return tokens


def _on_word_boundaries(text: str, start: int, end: int) -> bool:
    """The verifier's boundary rule at one position: a word is not continued on either side."""
    if _WORD_CHAR.match(text[start]) and start > 0 and _WORD_CHAR.match(text[start - 1]):
        return False
    if _WORD_CHAR.match(text[end - 1]) and end < len(text) and _WORD_CHAR.match(text[end]):
        return False
    return True


def _outermost(
    found: list[tuple[int, int, tuple[int, str] | None]],
) -> list[tuple[int, int, tuple[int, str] | None]]:
    """Every occurrence not lying inside a strictly longer one."""
    return [
        hit
        for hit in found
        if not any(
            other[0] <= hit[0] and hit[1] <= other[1] and other[1] - other[0] > hit[1] - hit[0]
            for other in found
        )
    ]
