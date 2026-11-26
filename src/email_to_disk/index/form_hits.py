"""``query --text --forms``: the other forms of the typed words, searched in a list of their own (feature 43, module 5).

The forms come only from the local file ``search.word_forms`` names
(`word_forms`): nothing is fetched and no model is asked. A typed word, folded as
the index folds it, is looked up as a lemma and as a form; its family is every
form of every lemma it belongs to, and those lemmas. Each member other than the
typed word is searched as a **whole word**: "zahlte" is found as a word, never
inside "bezahlte". A word with several lemmas expands to all of them and each
form names its lemma. Passages found only that way are a list of their own,
each naming the form and its lemma ("by another form: zahlte (zahlen)"), never
in the first list and never counted as a hit for the typed word.

The same two clauses as the synonym list keep every count exact (`synonym_hits.rows_for`):
the passage is matched by the expanded query, the typed words alone do not match it, and the
second pass did not find it. The synonym list's counts and unit naming are reused as they stand.

The index folds diacritics, so "zählte" and "zahlte" are one word to it. A form
is left out, and named, only where its spelling really collides (the rule of
wave 140): a form spelled with an accent when the file also spells another term
with that fold; any form, accented or not, when this archive holds a word under
that fold whose spelling is another. The archive is read for every form it
holds, bounded as the synonym list's spelling checks are, because the file need
not know the twin (UniMorph deu has zahlen but no zählen); what cannot be read
to the end is left out and said. The typed word is looked up by its own
spelling where the file has it (zählte is a form of zählen only, zahlte of
zahlen only); an accented typed word is said to be searched as its fold.

At most `MAXIMUM_FORMS` forms per typed word are searched, in the file's order, among
those the archive holds; a cut is said in a note.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from email_to_disk.index import synonym_hits
from email_to_disk.index.search_fold import match_fold
from email_to_disk.index.stop_words import is_stop_word
from email_to_disk.index.text_query import Term, TextQuery
from email_to_disk.index.word_forms import WordForms, spelled

#: How many forms one typed word searches at most.
MAXIMUM_FORMS = 40

#: What the German accented letters fold to (a, o, u, ss), read from the fold itself. A form
#: holding none of these has no umlaut twin, so the archive is not read for it. The limit: other
#: accented letters (é, ñ) are not in this set; a plain form whose only twin has one of those is
#: searched without a scan, and an accented form is always scanned.
TWIN_LETTERS = tuple(sorted({match_fold(char) for char in "äöüß"}))


def may_have_twin(folded: str, written: str) -> bool:
    """Whether another spelling could fold onto ``folded``: ``written`` has an accent, or the fold holds a twin letter."""
    return spelled(written) != folded or any(
        letter in folded for letter in TWIN_LETTERS
    )


NO_FILE = "--forms: no word forms file is set (search.word_forms), so no other form was added."

_TOKEN = synonym_hits._TOKEN


def label(written: str, lemmas: tuple[str, ...], is_lemma: bool) -> str:
    """``zahlte (zahlen)``, ``zahlen (the lemma)`` or ``leitet (leiten, geleiten)``."""
    names = (["the lemma"] if is_lemma else []) + list(lemmas)
    return f"{written} ({', '.join(names)})"


@dataclass(frozen=True)
class Form:
    """One member of a family searched: ``of`` is the word as typed, ``written`` the form as the file spells it."""

    of: str
    folded: str
    written: str
    lemmas: tuple[str, ...] = ()
    is_lemma: bool = False

    @property
    def term(self) -> Term:
        return Term(self.written)

    @property
    def named(self) -> tuple[str, tuple[str, ...], bool]:
        return (self.written, self.lemmas, self.is_lemma)

    @property
    def label(self) -> str:
        return label(*self.named)


@dataclass(frozen=True)
class Word:
    """What became of one typed word."""

    word: str
    folded: str
    #: Why no form was looked for or found, as a phrase after the word; empty where some were.
    reason: str = ""
    #: The lemmas the word stands for, as the file writes them, and in which role.
    lemmas: tuple[str, ...] = ()
    as_lemma: bool = False
    as_form: bool = False
    #: Members of the family that are searchable words (not the word, its own forms or function words).
    in_file: int = 0
    #: Forms the archive holds (searched or left out), and how many of them were searched.
    in_archive: int = 0
    searched: int = 0
    used: tuple[Form, ...] = ()
    left_out_by_bound: tuple[str, ...] = ()
    function_words: int = 0
    own_forms: int = 0
    #: Forms left out because searching their fold would find another word, and for each, why.
    ambiguous: tuple[str, ...] = ()
    ambiguous_why: tuple[str, ...] = ()
    #: Internal, not reported: a spelling that collided with a left-out form is written with ß.
    collides_eszett: bool = False
    #: Forms whose spelling in the archive could not be read to the end, and for each, why.
    unchecked: tuple[str, ...] = ()
    unchecked_why: tuple[str, ...] = ()
    #: Lemmas reached only through the index's fold of the word, not by its own spelling in the file.
    lemmas_by_fold: tuple[str, ...] = ()
    #: A typed word with an accent is searched by the index as its fold, which may be another word:
    #: what it is searched as, the other spellings of that fold, and where they were seen.
    searched_as: str = ""
    same_fold_as: tuple[str, ...] = ()
    same_fold_where: str = ""


def _eszett(term: Term) -> bool:
    """A word typed with ß: an accent to the index, though `spelled` folds ß to ss."""
    return not term.phrase and "ß" in synonym_hits._strict(term.text)


def _warn_typed(
    conn: sqlite3.Connection,
    forms: WordForms,
    term: Term,
    folded: str,
    budget: synonym_hits._Budget,
) -> dict:
    """What `Word` says of an accented typed word (as wave 140 says it for synonyms), or nothing."""
    mine = spelled(term.text)
    eszett = _eszett(term)
    if term.phrase or (mine == folded and not eszett):
        return {}
    others = (
        forms.sz_twins(folded, synonym_hits._strict(term.text))
        if eszett
        else forms.same_fold_as(folded, mine)
    )
    if others:
        return {
            "searched_as": folded,
            "same_fold_as": others,
            "same_fold_where": "list",
        }
    other, complete = synonym_hits._archive_other(
        conn, term.text, budget, keep_eszett=eszett
    )
    if other:
        return {
            "searched_as": folded,
            "same_fold_as": (other,),
            "same_fold_where": "archive",
        }
    if not complete:
        return {"searched_as": folded, "same_fold_where": "unchecked"}
    return {}


def _typed_warning(word: Word) -> str:
    folds = (
        "accents, umlauts and ß"
        if "ß" in synonym_hits._strict(word.word)
        else "accents and umlauts"
    )
    head = f"--forms: {word.word} is searched as {word.searched_as} (the index folds {folds})"
    if word.same_fold_where == "list":
        return f"{head}; the file also spells {', '.join(word.same_fold_as)}, so a hit may be that word."
    if word.same_fold_where == "archive":
        return f"{head}; this archive holds {', '.join(word.same_fold_as)}, so a hit may be that word."
    return f"{head}; its spelling in this archive was not checked to the end, so a hit may be another word."


@dataclass(frozen=True)
class Expansion(synonym_hits.Expansion):
    """The synonym list's expansion, over `Word`s of forms; a passage names the forms it holds."""

    def found_in(self, text: str) -> list[tuple[str, tuple[str, ...], bool]]:  # type: ignore[override]
        """The forms ``text`` holds as whole words, in search order, each once."""
        tokens = {match_fold(token) for token in _TOKEN.findall(text or "")}
        seen: list[tuple[str, tuple[str, ...], bool]] = []
        for form in self.used:
            if form.folded in tokens and form.named not in seen:
                seen.append(form.named)
        return seen


def heading(named: list[tuple[str, tuple[str, ...], bool]]) -> str:
    """``by another form: zahlte (zahlen)`` or ``by other forms: A (x), B (y)``."""
    text = ", ".join(label(*one) for one in named)
    return f"by {'another form' if len(named) == 1 else 'other forms'}: {text}"


def pair_names(named: list[tuple[str, tuple[str, ...], bool]]) -> str:
    return ", ".join(label(*one) for one in named)


def resolve(conn: sqlite3.Connection, query: TextQuery, forms: WordForms) -> Expansion:
    """Each typed word of ``query`` with the family ``forms`` gives it."""
    typed: dict[str, Term] = {}
    for term in query.terms:
        typed.setdefault(match_fold(term.text), term)
    budget = synonym_hits._Budget(synonym_hits.SPELLING_BUDGET)
    words: list[Word] = []
    for folded, term in typed.items():
        reason = synonym_hits._eligible(term)
        if reason:
            words.append(Word(word=term.text, folded=folded, reason=reason))
            continue
        warned = _warn_typed(conn, forms, term, folded, budget)
        # An accent typed on purpose is that spelling only; a plain word stands for its fold, as the
        # index searches it (the file's umlaut twins are then named where they collide).
        exact = spelled(term.text) if spelled(term.text) != folded else None
        look = forms.lookup(
            folded,
            exact,
            synonym_hits._strict(term.text) if exact is None or _eszett(term) else None,
        )
        if not look.lemmas:
            words.append(
                Word(
                    word=term.text,
                    folded=folded,
                    reason="in no lemma or form of the file",
                    **warned,
                )
            )
            continue
        lemmas = tuple(written for _, written in look.lemmas)
        function_words = own_forms = 0
        candidates: list[tuple[Form, object]] = []
        # A typed ß is held to its own lemmas as an accent is, though `spelled` folds it to ss.
        # That holds with an umlaut or accent too: `exact` then names the spelling, `own` keeps the ß.
        own = synonym_hits._strict(term.text) if _eszett(term) else None
        for member in forms.family(folded, exact, own):
            if member.folded.startswith(folded):
                # The typed word, a prefix of it, already finds this one in the first list.
                own_forms += 1
            elif is_stop_word(member.written):
                function_words += 1
            else:
                candidates.append(
                    (
                        Form(
                            of=term.text,
                            folded=member.folded,
                            written=member.written,
                            lemmas=member.lemmas,
                            is_lemma=member.is_lemma,
                        ),
                        member,
                    )
                )
        present: list[Form] = []
        ambiguous: list[str] = []
        why: list[str] = []
        unchecked: list[str] = []
        unchecked_why: list[str] = []
        collides_eszett = False
        held = 0  # forms the archive holds, searched or left out
        for form, member in candidates:
            accented = member.spelled != member.folded
            others = forms.other_spellings(member)
            twins = forms.case_twins(member)
            if (accented and others) or twins:
                # The index folds case: stand the verb form finds Stand the noun.
                ambiguous.append(form.written)
                collides_eszett |= any(
                    "ß" in synonym_hits._strict(name) for name in (*others, *twins)
                )
                why.append(
                    f"the file also spells {others[0] if accented and others else twins[0]}"
                )
                held += synonym_hits._present(conn, form)
                continue
            if not synonym_hits._present(conn, form):
                continue
            held += 1
            # The archive is read for a form another spelling could fold onto, even one whose twin the
            # file lacks: the file need not know zählte for this archive to hold it (UniMorph deu has
            # no zählen). A form with no such twin is searched without a scan and spends no budget.
            if may_have_twin(member.folded, member.written):
                scan = synonym_hits.SPELLING_SCAN
                left = budget.left
                other, complete = synonym_hits._archive_other(
                    conn, form.written, budget, whole=True, keep_eszett=True
                )
                if other:
                    ambiguous.append(form.written)
                    why.append(f"this archive holds {other}")
                    continue
                if not complete:
                    unchecked.append(form.written)
                    unchecked_why.append(
                        f"held in more than {scan} passages"
                        if left >= scan
                        else f"the run's reading budget of {synonym_hits.SPELLING_BUDGET} passages was spent"
                    )
                    continue
            present.append(form)
        words.append(
            Word(
                word=term.text,
                folded=folded,
                lemmas=lemmas,
                as_lemma=look.as_lemma,
                as_form=look.as_form,
                in_file=len(candidates),
                in_archive=held,
                searched=min(len(present), MAXIMUM_FORMS),
                used=tuple(present[:MAXIMUM_FORMS]),
                left_out_by_bound=tuple(f.written for f in present[MAXIMUM_FORMS:]),
                function_words=function_words,
                own_forms=own_forms,
                ambiguous=tuple(ambiguous),
                ambiguous_why=tuple(why),
                collides_eszett=collides_eszett,
                unchecked=tuple(unchecked),
                unchecked_why=tuple(unchecked_why),
                lemmas_by_fold=look.by_fold,
                **warned,
            )
        )
    return Expansion(words=tuple(words), query=query)  # type: ignore[arg-type]


def _standing(word: Word) -> str:
    """How the word stands in the file: a lemma, a form of lemmas, or both."""
    own = [name for name in word.lemmas if name not in word.lemmas_by_fold]
    count, names = len(own), ", ".join(own)
    if word.as_lemma and word.as_form:
        return f"both a lemma and a form, of {synonym_hits._plural(count, 'lemma')} in all ({names})"
    if word.as_form:
        return f"a form of {synonym_hits._plural(count, 'lemma')} ({names})"
    if word.as_lemma:
        return (
            f"the lemma {names}"
            if count == 1
            else f"{count} lemmas ({names}), which the index cannot tell apart"
        )
    return "not in the file as spelled"


def _by_fold(word: Word) -> str:
    """Lemmas the file does not list the word under, reached through the index's fold of it."""
    if not word.lemmas_by_fold:
        return ""
    noun = "lemma" if len(word.lemmas_by_fold) == 1 else "lemmas"
    reached = "also reaches" if word.as_lemma or word.as_form else "reaches"
    return f" The index's fold of {word.word} {reached} the {noun} {', '.join(word.lemmas_by_fold)}."


def notes(expansion: Expansion) -> list[str]:
    """What the run did for each typed word, so that no word and no cut goes unsaid."""
    plural, names = synonym_hits._plural, synonym_hits._names
    lines: list[str] = []
    none = [word for word in expansion.words if word.reason]
    if none:
        lines.append(
            "--forms: no other form was added for "
            + ", ".join(f"{word.word} ({word.reason})" for word in none)
            + "."
        )
    for word in expansion.words:
        if word.reason:
            continue
        text = f"--forms: {word.word} is {_standing(word)}"
        if len([name for name in word.lemmas if name not in word.lemmas_by_fold]) > 1:
            text += (
                ": the family of each lemma is searched and each form names its lemma"
            )
        text += "." + _by_fold(word)
        text += f" {plural(word.in_file, 'other form')} in the file, "
        if not word.in_archive:
            text += "none of them in this archive."
        elif word.left_out_by_bound:
            text += (
                f"{word.in_archive} of them in this archive, {word.searched} searched; the bound of "
                f"{MAXIMUM_FORMS} forms per word "
                f"left out {len(word.left_out_by_bound)}: {names(word.left_out_by_bound)}. "
                f"Searched, in the file's order: {names([f.label for f in word.used])}."
            )
        elif word.searched == word.in_archive:
            text += f"{word.in_archive} of them in this archive, all searched: {names([f.label for f in word.used])}."
        else:
            text += (
                f"{word.in_archive} of them in this archive, {word.searched} searched"
            )
            text += f": {names([f.label for f in word.used])}." if word.used else "."
        extra = [
            f"{count} {what}"
            for count, what in (
                (word.function_words, "function word(s)"),
                (word.own_forms, "form(s) the word itself finds"),
            )
            if count
        ]
        if extra:
            text += f" Not searched: {', '.join(extra)}."
        if word.ambiguous:
            # The reason names ß when the typed word or any collision left out is spelled with one.
            spelled = (
                synonym_hits._strict(word.word),
                *word.ambiguous,
                *word.ambiguous_why,
            )
            folds = (
                "case, accents, umlauts and ß"
                if word.collides_eszett
                or any("ß" in synonym_hits._strict(text_) for text_ in spelled)
                else "case, accents and umlauts"
            )
            text += " " + synonym_hits._ambiguous(word, "form", folds)
        if word.unchecked:
            shown = ", ".join(
                f"{form} ({why})"
                for form, why in zip(
                    word.unchecked[: synonym_hits.NAMED], word.unchecked_why
                )
            )
            more = (
                f" and {len(word.unchecked) - synonym_hits.NAMED} more"
                if len(word.unchecked) > synonym_hits.NAMED
                else ""
            )
            text += (
                f" {plural(len(word.unchecked), 'form')} left out, because this archive's spelling of "
                f"{'it' if len(word.unchecked) == 1 else 'them'} could not be read to the end: {shown}{more}."
            )
        if word.used:
            text += " A form is found as a whole word, never inside a longer one."
        lines.append(text)
    lines.extend(
        _typed_warning(word) for word in expansion.words if word.same_fold_where
    )
    return lines


def search(
    conn: sqlite3.Connection,
    query: TextQuery,
    loaded: WordForms,
    shown: str,
    scope: tuple[list[str], list],
    second: tuple[str, list] | None,
    out: list[str],
) -> synonym_hits.Rows | None:
    """The other-forms list for ``query``, or None with the reason said in ``out``.

    ``scope`` and ``second`` are as for `synonym_hits.search`.
    """
    if not loaded.configured:
        out.append(NO_FILE)
        return None
    if not loaded.usable:
        out.append(f"--forms: {loaded.note_for(shown)}")
        return None
    expansion = resolve(conn, query, loaded)
    out.extend(notes(expansion))
    identity = {
        "path": shown,
        "digest": loaded.digest,
        "pairs": loaded.pairs,
        "lemmas": loaded.lemmas,
    }
    return synonym_hits.rows_for(conn, expansion, query, identity, scope, second)


def report(rows: synonym_hits.Rows | None, counts: synonym_hits.Counts | None) -> dict:
    """The run's forms as JSON: what was searched, what was cut, what was found."""
    if rows is None:
        return {"searched": False}
    each = counts.each if counts is not None else {}
    by_name = {(form.of, form.written): form for form in rows.expansion.used}
    return {
        "searched": True,
        "word_forms": dict(rows.word_list or {}),
        "bound": MAXIMUM_FORMS,
        "passage_copies_hidden": counts.copies_hidden if counts is not None else 0,
        "words": [
            {
                "word": word.word,
                "reason": word.reason,
                "lemmas": list(word.lemmas),
                "is_lemma": word.as_lemma,
                "is_form": word.as_form,
                "in_file": word.in_file,
                "in_archive": word.in_archive,
                "searched": word.searched,
                "used": [
                    {
                        "form": f.written,
                        "lemmas": list(f.lemmas),
                        "is_lemma": f.is_lemma,
                        "passages": each.get((f.of, f.folded), 0),
                    }
                    for f in word.used
                ],
                "left_out_by_bound": list(word.left_out_by_bound),
                "function_words": word.function_words,
                "own_forms": word.own_forms,
                "ambiguous": list(word.ambiguous),
                "ambiguous_why": list(word.ambiguous_why),
                "unchecked": list(word.unchecked),
                "unchecked_why": list(word.unchecked_why),
                "lemmas_by_fold": list(word.lemmas_by_fold),
                "searched_as": word.searched_as,
                "same_fold_as": list(word.same_fold_as),
                "same_fold_where": word.same_fold_where,
            }
            for word in rows.expansion.words
        ],
        "passages": [
            {
                "of": of,
                "form": written,
                "lemmas": list(by_name[(of, written)].lemmas)
                if (of, written) in by_name
                else [],
                "is_lemma": by_name[(of, written)].is_lemma
                if (of, written) in by_name
                else False,
                "passages": number,
            }
            for of, written, number in (counts.by_synonym if counts is not None else [])
        ],
    }
