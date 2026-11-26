"""The owner's file of word forms, read for ``query --text --forms`` (feature 43, module 5).

``search.word_forms`` names a file the owner supplies: one pair per line,
``lemma<TAB>form``, any further columns ignored. That is the shape of a
UniMorph table (``lemma form features``) and of a lemmatization list. Nothing
is bundled, fetched or written; a value holding ``://`` is refused before
anything is opened, as ``search.word_list`` is.

A line is usable when its first two TAB-separated fields are single words
(letters only, of the list's minimum length). A line without a TAB, with an
empty field or with a space or a hyphen in one is skipped; the skips are
counted in the note only when nothing usable remains. A pair whose lemma and
form are spelled alike adds nothing.

The typed word is looked up *folded as the index folds it* (`match_fold`),
because that is how the first list searches it: as a lemma, and as a form.
Its family is every form of every lemma it belongs to, and those lemmas. A form
with several lemmas expands to all of them; each is named. Spellings are kept
as the file writes them (`synonym_sets.spelled`: case and ß/ss folded,
diacritics kept), because the index folds diacritics and the file does not:
`other_spellings` says which other terms of the file the index cannot tell from
one (zählte beside zahlte).

A file is read once per process for as long as its size and time stay the
same, and parsed once. The cap is 64 MiB (the UniMorph German table is 19 MB).
"""

from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass, field

from email_to_disk.index import word_list
from email_to_disk.index.search_fold import match_fold
from email_to_disk.index.word_list import MINIMUM_WORD

#: A file larger than this is refused unread.
MAXIMUM_BYTES = 64 * 1024 * 1024

_MIB = 1024 * 1024
_URL = word_list._URL

NOT_A_URL = "search.word_forms is a local file, never a URL: nothing was read, so no other form was added."


def _cap(limit: int) -> str:
    return f"{limit // _MIB} MiB" if limit % _MIB == 0 else f"{limit} bytes"


def spelled(text: str) -> str:
    """``text`` as the file spells it, compared alike: case and ß/ss folded, diacritics kept."""
    return (
        text.casefold()
        if text.isascii()
        else unicodedata.normalize("NFC", text).casefold()
    )


@dataclass(frozen=True)
class Member:
    """One word of a family: a form, or the lemma itself."""

    written: str
    spelled: str
    folded: str
    #: The lemmas it is a form of, as the file writes them (several where the file says so).
    lemmas: tuple[str, ...] = ()
    #: It is a lemma of the family (the typed word's own, or one it belongs to).
    is_lemma: bool = False


@dataclass(frozen=True)
class Lookup:
    """What the file says of one typed word: the lemmas it stands for and in which role."""

    #: ``(spelled, as written)`` of each lemma, in file order. Lemmas that differ only by case
    #: (Zahlen, zahlen) are looked up as one and named apart.
    lemmas: tuple[tuple[str, str], ...] = ()
    #: In which role the typed word's own spelling stands in the file (not its fold's other spellings).
    as_lemma: bool = False
    as_form: bool = False
    #: Lemmas, as written, reached only through the index's fold of the word (zählen for zahlen).
    by_fold: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Index:
    #: spelled lemma -> {spelled form: ...}, in file order.
    forms_of: dict[str, dict[str, None]]
    #: spelled form -> {spelled lemma: ...}.
    lemmas_of: dict[str, dict[str, None]]
    #: spelled term (lemma or form) -> as first written.
    written: dict[str, str]
    #: spelled lemma -> every spelling the lemma column gives it (Zahlen the noun, zahlen the verb).
    lemma_spellings: dict[str, tuple[str, ...]]
    #: (spelled lemma, spelled form) -> the lemma spellings written on that pair's own lines. Only
    #: where it is not just the spelled lemma, so a plain pair costs nothing.
    pair_names: dict[tuple[str, str], tuple[str, ...]]
    #: The same for the form column: (spelled lemma, spelled form) -> the form spellings written on
    #: that pair's own lines, where not just the spelled form (Zahlen, the noun plural, is not zahlen).
    pair_forms: dict[tuple[str, str], tuple[str, ...]]
    #: spelled term -> the spellings other than ``written`` the file gives it, in either column (a
    #: case or ß/ss twin: Stand the noun, stand the verb form). Only where there are any.
    variants: dict[str, tuple[str, ...]]
    #: (spelled lemma, spelled form) -> the (lemma, form) spellings of that pair's own lines, kept
    #: together (``pair_names`` and ``pair_forms`` keep the columns apart). Only where a line is not
    #: just the spelled pair, so a plain pair costs nothing.
    pair_lines: dict[tuple[str, str], tuple[tuple[str, str], ...]]
    #: fold -> the spelled terms whose spelling is not their fold (the others are their own fold).
    accented: dict[str, list[str]]
    lemma_count: int
    pair_count: int


@dataclass(frozen=True)
class WordForms:
    """The file as read. ``configured`` is whether the setting named anything at all."""

    #: The setting as written; never resolved or shortened.
    path: str = ""
    #: SHA-256 of the file's bytes, so a saved answer can say which file it used.
    digest: str = ""
    #: Why the file is unusable, as a phrase after the path; empty for a usable one.
    reason: str = ""
    configured: bool = False
    index: _Index | None = field(default=None, repr=False, compare=False)

    @property
    def usable(self) -> bool:
        return self.index is not None and not self.reason

    @property
    def is_url(self) -> bool:
        return self.reason == _URL

    @property
    def pairs(self) -> int:
        return self.index.pair_count if self.index else 0

    @property
    def lemmas(self) -> int:
        return self.index.lemma_count if self.index else 0

    def note_for(self, shown: str) -> str:
        """Why the file was not used, naming it as ``shown`` (the caller's display of the path)."""
        if not self.reason:
            return ""
        if self.is_url:
            return NOT_A_URL
        return f"search.word_forms ({shown}) {self.reason}, so no other form was added."

    # -- what the file says of a typed word ---------------------------------

    def _spellings(self, folded: str) -> list[str]:
        """The terms of the file (lemma or form) whose index fold is ``folded``, spelled as `spelled`."""
        index = self.index
        if index is None:
            return []
        found = (
            [folded] if folded in index.forms_of or folded in index.lemmas_of else []
        )
        found.extend(
            term for term in index.accented.get(folded, ()) if term not in found
        )
        return found

    def _pair_lemma_names(self, lemma: str, form: str) -> tuple[str, ...]:
        """The spellings of ``lemma`` written on the lines that pair it with ``form``."""
        index = self.index
        assert index is not None
        return index.pair_names.get((lemma, form), (lemma,))

    def _pair_form_names(self, lemma: str, form: str) -> tuple[str, ...]:
        """The spellings of ``form`` written on the lines that pair it with ``lemma``."""
        index = self.index
        assert index is not None
        return index.pair_forms.get((lemma, form), (form,))

    def _own_form_name(
        self, lemma: str, form: str, own_names: set[str], typed: str | None
    ) -> str:
        """How ``form`` is named: as its own line writes it; for a typed ß word, as a line of its own lemma spelling does."""
        names = self._pair_form_names(lemma, form)
        if typed is not None:
            index = self.index
            assert index is not None
            lines = index.pair_lines.get((lemma, form), ())
            mine = [written for lemma_name, written in lines if lemma_name in own_names]
            return mine[0] if mine else names[0]
        return names[0]

    def case_twins(self, member: Member) -> tuple[str, ...]:
        """The other spellings the file gives ``member``'s term, in either column (Stand beside stand).

        The index folds case, so a search for ``stand`` finds ``Stand`` too: they are one word to it.
        """
        index = self.index
        if index is None:
            return ()
        every = (index.written[member.spelled], *index.variants.get(member.spelled, ()))
        return tuple(
            dict.fromkeys(spelling for spelling in every if spelling != member.written)
        )

    def _terms(self, folded: str, exact: str | None) -> list[str]:
        """The file's terms a typed word stands for: its own spelling where the file has it.

        The index cannot tell zahlte from zählte, but the file can: a word the file spells exactly
        as typed is that word only. A plain word the file spells only with an umlaut is looked up
        by its fold (the index finds that spelling for it); an accented one the file does not
        spell is in no lemma or form, never the plain twin's.
        """
        terms = self._spellings(folded)
        if exact is None:
            return terms
        if exact in terms:
            return [exact]
        return [] if exact != folded else terms

    def lookup(
        self, folded: str, exact: str | None = None, typed: str | None = None
    ) -> Lookup:
        """The lemmas ``folded`` stands for, as a lemma of its own and as a form of others.

        ``exact`` is the typed word as `spelled`; without it every term of the file with that fold counts.
        ``typed`` is a plain typed word with ß kept (case aside): only the lines that spell it so are
        its own, as the lines that spell an umlaut twin are not; ß and ss are one `spelled` term.
        """
        index = self.index
        if index is None:
            return Lookup()
        #: (spelled, written) -> reached through a term spelled as typed.
        lemmas: dict[tuple[str, str], bool] = {}
        terms = self._terms(folded, exact)
        as_lemma = as_form = False

        def alike(name: str) -> bool:
            return typed is None or unicodedata.normalize("NFC", name).lower() == typed

        # (lemma, as written, the term is the typed word's own, the word is the lemma)
        entries: list[tuple[str, str, bool, bool]] = []
        for term in terms:
            base = exact is not None or term == folded
            if term in index.forms_of:
                for written in index.lemma_spellings[term]:
                    entries.append((term, written, base and alike(written), True))
            for lemma in index.lemmas_of.get(term, ()):
                for lemma_name, form_name in index.pair_lines.get(
                    (lemma, term), ((lemma, term),)
                ):
                    entries.append(
                        (lemma, lemma_name, base and alike(form_name), False)
                    )
        for own in (True, False):
            for lemma, written, flag, is_lemma in entries:
                if flag != own:
                    continue
                lemmas.setdefault((lemma, written), own)
                if is_lemma:
                    as_lemma = as_lemma or own
                else:
                    as_form = as_form or own
        reached_own = {written for (_, written), own in lemmas.items() if own}
        by_fold = tuple(
            written
            for (_, written), own in lemmas.items()
            if not own and written not in reached_own
        )
        return Lookup(tuple(lemmas), as_lemma, as_form, by_fold)

    def same_fold_as(self, folded: str, typed: str) -> tuple[str, ...]:
        """The other terms of the file the index cannot tell from ``typed`` (spelled), as written."""
        index = self.index
        if index is None:
            return ()
        return tuple(
            index.written[term] for term in self._spellings(folded) if term != typed
        )

    def sz_twins(self, folded: str, typed: str) -> tuple[str, ...]:
        """The spellings of the file with this fold that differ from ``typed`` (case aside, ß kept)."""
        index = self.index
        if index is None:
            return ()
        names = (
            name
            for term in self._spellings(folded)
            for name in (index.written[term], *index.variants.get(term, ()))
        )
        return tuple(
            dict.fromkeys(
                name
                for name in names
                if unicodedata.normalize("NFC", name).lower() != typed
            )
        )

    def family(
        self, folded: str, exact: str | None = None, typed: str | None = None
    ) -> list[Member]:
        """Every form of every lemma ``folded`` belongs to, and those lemmas, other than ``folded`` itself.

        A word the index cannot tell from ``folded`` is not another word to it, so it is left
        out here (the caller counts what the first list already finds). A member two lemmas
        share names both. With ``typed`` (a word typed with ß, case aside) only the lemmas its own
        spelling stands for count, not those reached through the fold (Strass for Straße).
        """
        index = self.index
        if index is None:
            return []
        #: spelled term -> (it is a lemma of the family, how it is named).
        members: dict[str, tuple[bool, str]] = {}
        look = self.lookup(folded, exact, typed)
        own_names = {name for _, name in look.lemmas if name not in look.by_fold}
        for lemma, name in look.lemmas:
            if typed is not None and name in look.by_fold:
                continue
            if not members.get(lemma, (False, ""))[0]:
                members[lemma] = (True, name)
            for form in index.forms_of[lemma]:
                # A lemma key holds the ß and ss spellings of one lemma: a form the file states only
                # under the spelling reached through the fold is not the typed word's own.
                if typed is not None and own_names.isdisjoint(
                    self._pair_lemma_names(lemma, form)
                ):
                    continue
                # A form is named as its own line writes it (stand, not the noun Stand).
                members.setdefault(
                    form, (False, self._own_form_name(lemma, form, own_names, typed))
                )
        family = []
        for term, (is_lemma, written) in members.items():
            fold = match_fold(written)
            if fold == folded:
                continue
            # Every lemma the file gives the form, as that form's own lines write it, not only the
            # one it was reached by; but only where those lines spell the form as it is named here.
            names: dict[str, None] = {}
            for lemma in index.lemmas_of.get(term, ()):
                if written in self._pair_form_names(lemma, term):
                    names.update(dict.fromkeys(self._pair_lemma_names(lemma, term)))
            lemmas = tuple(names)
            family.append(Member(written, term, fold, lemmas, is_lemma))
        return family

    def other_spellings(self, member: Member) -> tuple[str, ...]:
        """The other terms of the file that fold like ``member`` but are spelled differently, as written."""
        index = self.index
        if index is None:
            return ()
        return tuple(
            index.written[term]
            for term in self._spellings(member.folded)
            if term != member.spelled
        )


def _refused(value: str, reason: str) -> WordForms:
    return WordForms(path=value, configured=True, reason=reason)


def parse(text: str, *, path: str = "", digest: str = "") -> WordForms:
    """The pairs of ``text``: ``lemma<TAB>form`` per line, further columns ignored."""
    text = text.removeprefix("﻿")
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    forms_of: dict[str, dict[str, None]] = {}
    lemmas_of: dict[str, dict[str, None]] = {}
    written: dict[str, str] = {}
    folds: dict[str, str] = {}
    spellings: dict[str, dict[str, None]] = {}
    pair_spelled: dict[tuple[str, str], dict[str, None]] = {}
    pair_form_spelled: dict[tuple[str, str], dict[str, None]] = {}
    variants: dict[str, dict[str, None]] = {}
    pair_line_spelled: dict[tuple[str, str], dict[tuple[str, str], None]] = {}
    skipped = pairs = 0

    def keep(term: str) -> str:
        key = spelled(term)
        if key not in written:
            written[key] = term
            if not key.isascii():
                folds[key] = match_fold(term)
        elif term != written[key]:
            variants.setdefault(key, {})[term] = None
        return key

    for line in text.split("\n"):
        if not line.strip():
            continue
        fields = line.split("\t", 2)
        if len(fields) < 2:
            skipped += 1
            continue
        lemma, form = fields[0].strip(), fields[1].strip()
        if not lemma.isascii():
            lemma = unicodedata.normalize("NFC", lemma)
        if not form.isascii():
            form = unicodedata.normalize("NFC", form)
        if not (lemma.isalpha() and form.isalpha()):
            skipped += 1
            continue
        if len(lemma) < MINIMUM_WORD or len(form) < MINIMUM_WORD:
            continue
        lemma_key, form_key = spelled(lemma), spelled(form)
        if lemma_key == form_key:
            continue
        lemma_key, form_key = keep(lemma), keep(form)
        spellings.setdefault(lemma_key, {})[lemma] = None
        seen = form_key in forms_of.setdefault(lemma_key, {})
        if not seen:
            forms_of[lemma_key][form_key] = None
            pairs += 1
        pair = (lemma_key, form_key)
        if lemma != lemma_key or seen or pair in pair_spelled:
            # An earlier line of a pair not stored wrote the spelled lemma itself.
            pair_spelled.setdefault(pair, {lemma_key: None} if seen else {})[lemma] = (
                None
            )
        if form != form_key or seen or pair in pair_form_spelled:
            pair_form_spelled.setdefault(pair, {form_key: None} if seen else {})[
                form
            ] = None
        if lemma != lemma_key or form != form_key or seen or pair in pair_line_spelled:
            lines = pair_line_spelled.setdefault(
                pair, {(lemma_key, form_key): None} if seen else {}
            )
            lines[(lemma, form)] = None
        lemmas_of.setdefault(form_key, {})[lemma_key] = None
    accented: dict[str, list[str]] = {}
    for term, fold in folds.items():
        accented.setdefault(fold, []).append(term)
    if not pairs:
        extra = (
            f" ({skipped} line(s) skipped: no tab, an empty field, or a space or hyphen in one)"
            if skipped
            else ""
        )
        return WordForms(
            path=path,
            configured=True,
            reason=f"holds no usable lemma and form pair{extra}",
        )
    index = _Index(
        forms_of=forms_of,
        lemmas_of=lemmas_of,
        written=written,
        lemma_spellings={key: tuple(names) for key, names in spellings.items()},
        pair_names={pair: tuple(names) for pair, names in pair_spelled.items()},
        pair_forms={pair: tuple(names) for pair, names in pair_form_spelled.items()},
        variants={key: tuple(names) for key, names in variants.items()},
        pair_lines={pair: tuple(lines) for pair, lines in pair_line_spelled.items()},
        accented=accented,
        lemma_count=len(forms_of),
        pair_count=pairs,
    )
    return WordForms(path=path, digest=digest, configured=True, index=index)


_cache: dict[tuple[str, int, int], WordForms] = {}


def load(value: str) -> WordForms:
    """The file ``value`` names; an empty, unusable or refused one carries a note, never an exception."""
    value = (value or "").strip()
    if not value:
        return WordForms()
    read = word_list.read_text(
        value, MAXIMUM_BYTES, f"is larger than {_cap(MAXIMUM_BYTES)}", cached=_cache.get
    )
    if read.reason:
        return _refused(value, read.reason)
    if read.key in _cache and not read.raw:
        return _cache[read.key]
    loaded = parse(read.text, path=value, digest=hashlib.sha256(read.raw).hexdigest())
    _cache[read.key] = loaded
    return loaded
