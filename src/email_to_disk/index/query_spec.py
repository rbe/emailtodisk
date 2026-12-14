"""The query as a value: ``QuerySpec``, its field parts, its checks and its command-line parsing."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import Field, dataclass, field, fields

from email_to_disk.analysis.schema import (
    parse_date,
)

#: The part a ``QuerySpec`` field plays, in its ``metadata["part"]``.
#: A question field asks something alone, and a saved question keeps it.
QUESTION = "question"
#: A qualifier field narrows or widens a question but asks none alone. A saved question keeps it.
QUALIFIER = "qualifier"
#: A setting field belongs to one invocation, like ``limit``. A saved question never keeps it.
SETTING = "setting"


def _spec_field(
    default,
    part: str,
    *,
    flag: str = "",
    record_only: bool = False,
    row: bool = False,
    date: str = "",
):
    """A ``QuerySpec`` field with the facts that the lists below are computed from.

    ``flag`` is the command-line option that the messages name. ``record_only``:
    a passage hit does not satisfy the filter alone (feature 42 §5). ``row``: a
    filter on a record's own roles or said-at time, which ``--text`` applies row
    by row (decision 3a). ``date`` is "day" for a filter that takes a date, and
    "time" for one that also takes a time of day (bug 128).
    """
    return field(
        default=default,
        metadata={
            "part": part,
            "flag": flag,
            "record_only": record_only,
            "row": row,
            "date": date,
        },
    )


@dataclass(frozen=True)
class QuerySpec:
    """One question. Every field is a filter; empty means "do not filter"."""

    person: tuple[str, ...] = _spec_field((), QUESTION)
    sender: tuple[str, ...] = _spec_field((), QUESTION)
    recipient: tuple[str, ...] = _spec_field((), QUESTION)
    #: Records, not units: whom a record's own roles name (`record_roles`).
    #: ``said_by`` reads the speaker and the signer.
    said_by: tuple[str, ...] = _spec_field((), QUESTION, row=True)
    said_to: tuple[str, ...] = _spec_field((), QUESTION, row=True)
    about: tuple[str, ...] = _spec_field((), QUESTION, row=True)
    #: A group of `people.json` (ADR-0016): a record matches when any member holds
    #: any of ``group_roles`` (``said_by``, ``said_to``, ``about``; empty is all three).
    group: str = _spec_field("", QUESTION, flag="--group", row=True)
    group_roles: tuple[str, ...] = _spec_field(
        (), QUALIFIER, flag="--group-role", row=True
    )
    text: str = _spec_field("", QUESTION)
    kinds: tuple[str, ...] = _spec_field((), QUESTION, flag="--kind", record_only=True)
    since: str = _spec_field("", QUESTION, flag="--since", record_only=True, date="day")
    until: str = _spec_field("", QUESTION, flag="--until", record_only=True, date="day")
    #: When a record was said (`statements.said_at`), not the date it is about.
    said_since: str = _spec_field(
        "", QUESTION, flag="--said-since", row=True, date="time"
    )
    said_until: str = _spec_field(
        "", QUESTION, flag="--said-until", row=True, date="time"
    )
    source_kinds: tuple[str, ...] = _spec_field((), QUESTION)
    registers: tuple[str, ...] = _spec_field((), QUESTION)
    #: Records whose date check (bug 107) is one of these: confirmed |
    #: contradicted | absent | unchecked.
    date_checks: tuple[str, ...] = _spec_field(
        (), QUESTION, flag="--date-check", record_only=True
    )
    verified_only: bool = _spec_field(
        False, QUALIFIER, flag="--verified-only", record_only=True
    )
    #: Also list records read from quoted history whose original is in the
    #: archive (decision 2). Like ``verified_only``, it is not a question alone.
    with_quoted_copies: bool = _spec_field(False, QUALIFIER)
    unanswered: bool = _spec_field(
        False, QUESTION, flag="--unanswered", record_only=True
    )
    says_attached: bool = _spec_field(False, QUESTION)
    unresolved_people: bool = _spec_field(False, QUESTION)
    # Weakest grade an unanswered finding may rest on. Empty means verified —
    # the feature 19 default. Ignored unless `unanswered` is set.
    grade: str = _spec_field("", QUALIFIER)
    as_of: str = _spec_field("", QUALIFIER, flag="--as-of", date="day")
    near_miss_threshold: float = _spec_field(0.8, SETTING)
    limit: int = _spec_field(25, SETTING)
    #: Skip this many matched units before filling ``limit``. Paging, not a
    #: filter: ``matched_units`` is still the full count. Empty means 0.
    offset: int = _spec_field(0, SETTING)
    #: Also the records a human correction hid (feature 41). Like
    #: ``verified_only``, it widens or narrows a question and is not one alone.
    #: A saved question does not keep it.
    include_hidden: bool = _spec_field(False, SETTING)
    #: How many matching passages to show under each unit, and whether units
    #: are ordered by their best passage. Invocation settings like ``limit``:
    #: never saved with the question (feature 42 §5).
    passages: int = _spec_field(3, SETTING)
    by_relevance: bool = _spec_field(False, SETTING)
    #: Feature 43: the word list's path (``search.word_list``, set by the command
    #: from settings, never by a saved question or a request) and whether to list
    #: the passages that hold the word inside a longer one by letters only.
    word_list: str = _spec_field("", SETTING)
    letters_only: bool = _spec_field(False, SETTING)
    #: Feature 43, module 4: also search the typed words' synonyms, read from the same list.
    #: Per run, like ``letters_only``: never saved with a question.
    synonyms: bool = _spec_field(False, SETTING)
    #: Feature 43, module 5: the word forms file's path (``search.word_forms``, set by the command
    #: from settings, never by a saved question or a request) and whether to also search the
    #: other forms of the typed words. Per run: never saved with a question.
    word_forms: str = _spec_field("", SETTING)
    forms: bool = _spec_field(False, SETTING)

    @property
    def uses_mentions(self) -> bool:
        """Whether a filter goes through name mentions: the unit-level person filters."""
        return bool(self.person or self.sender or self.recipient)

    @property
    def uses_roles(self) -> bool:
        """Whether a filter reads records' own roles: who said it, to whom, about whom."""
        return bool(self.said_by or self.said_to or self.about or self.group)

    @property
    def uses_people(self) -> bool:
        return self.uses_mentions or self.uses_roles

    @property
    def uses_said_at(self) -> bool:
        return bool(self.said_since or self.said_until)

    @property
    def uses_dates(self) -> bool:
        return bool(self.since or self.until)

    @property
    def reaches_recordless_units(self) -> bool:
        """Whether a unit with no records can still answer (bug 133).

        Only the date filters (by the unit's send date) and ``verified_only``
        (which narrows records, not the units a filter found) can be met by a
        unit holding no records. Any other record filter asks something only
        a record can answer.
        """
        return bool(self.uses_dates or self.verified_only) and not (
            self.kinds
            or self.unanswered
            or self.uses_roles
            or self.uses_said_at
            or self.date_checks
        )

    @property
    def is_empty(self) -> bool:
        """Whether no question field is set: the spec asks nothing."""
        return not any(getattr(self, f.name) for f in QUESTION_FIELDS)

    @property
    def holds_saved_field(self) -> bool:
        """Whether a field that a saved question keeps is set: a question or a qualifier."""
        return any(getattr(self, f.name) for f in SAVED_FIELDS)


def _fields_where(test: Callable[[Field], bool]) -> tuple[Field, ...]:
    return tuple(f for f in fields(QuerySpec) if test(f))


#: The fields of ``QuerySpec`` that ask something alone.
QUESTION_FIELDS = _fields_where(lambda f: f.metadata["part"] == QUESTION)
#: The fields that a saved question keeps, in declaration order.
SAVED_FIELDS = _fields_where(lambda f: f.metadata["part"] in (QUESTION, QUALIFIER))
#: The saved fields that hold a list of text; a single string is one item.
LIST_FIELD_NAMES = frozenset(
    f.name for f in SAVED_FIELDS if isinstance(f.default, tuple)
)
#: Who said a record, to whom, about whom, and when: ``--text`` applies these row by row.
_ROW_FIELDS = _fields_where(lambda f: f.metadata["row"])


#: The three flags that each answer a different absence question, with a
#: different denominator. Combining two would print one set of units under both
#: sets of notes, and the reader would have no way to tell which number belonged
#: to which question.
_ABSENCE_FLAGS = ("unanswered", "says_attached", "unresolved_people")


def combination_refusal(spec: QuerySpec) -> str:
    """Why this invocation is two questions, or '' when it is one."""
    asked = [name for name in _ABSENCE_FLAGS if getattr(spec, name)]
    if len(asked) < 2:
        return ""
    flags = " ".join("--" + name.replace("_", "-") for name in asked)
    return (
        f"{flags} are separate questions with separate denominators. "
        "Ask one per invocation."
    )


_QUERY_DATE = re.compile(r"\d{4}(?:-\d{2}(?:-\d{2})?)?")
#: ``--said-since``/``--said-until`` also take a time of day, to the second
#: (``said_bounds``): a chat line is said at a second, not only on a day.
_QUERY_TIME = re.compile(
    r"\d{4}(?:-\d{2}(?:-\d{2}(?:[T ]\d{2}(?::\d{2}(?::\d{2})?)?)?)?)?"
)
_TIME_FLAGS = tuple(f.name for f in fields(QuerySpec) if f.metadata["date"] == "time")
_DATE_FLAGS = tuple(
    (f.name, f.metadata["flag"]) for f in fields(QuerySpec) if f.metadata["date"]
)


def date_refusal(spec: QuerySpec) -> str:
    """Why a date filter is not a date, or '' when each is one (bug 128).

    Dates are compared as text, so ``05.03.2024`` as ``--since`` kept every
    unit and ``2024-02-30`` as ``--until`` kept every unit, without a word.
    ``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD`` naming a real period is the rule
    ``corpus annotate`` and the Query page (``badQueryDate``) apply.
    """
    for name, flag in _DATE_FLAGS:
        value = str(getattr(spec, name) or "").strip()
        # Second 60 (a leap second, which parse_date allows) is no time a bound can be built from.
        timed = (
            name in _TIME_FLAGS
            and value
            and _QUERY_TIME.fullmatch(value)
            and not value.endswith(":60")
        )
        if timed and parse_date(value) is not None:
            continue
        if name in _TIME_FLAGS and value:
            return (
                f"{flag} {value!r} is not a date or time this archive reads. Write YYYY, "
                "YYYY-MM, YYYY-MM-DD or a time such as 2024-03-05T14:41:30 "
                "(seconds and minutes optional). Nothing was asked."
            )
        if value and (
            _QUERY_DATE.fullmatch(value) is None or parse_date(value) is None
        ):
            return (
                f"{flag} {value!r} is not a date this archive reads. Write YYYY, "
                "YYYY-MM or YYYY-MM-DD (for example 2024-03-05). Nothing was asked."
            )
    return ""


def spec_from_args(args, *, near_miss_threshold: float = 0.8) -> QuerySpec:
    return QuerySpec(
        **{f.name: _arg_value(f, getattr(args, f.name, None)) for f in SAVED_FIELDS},
        near_miss_threshold=float(near_miss_threshold),
        limit=int(getattr(args, "limit", 25) or 25),
        offset=max(0, int(getattr(args, "offset", 0) or 0)),
        include_hidden=bool(getattr(args, "include_hidden", False)),
        passages=_passages_shown(getattr(args, "passages", None)),
        by_relevance=bool(getattr(args, "by_relevance", False)),
        letters_only=bool(getattr(args, "letters_only", False)),
        synonyms=bool(getattr(args, "synonyms", False)),
        forms=bool(getattr(args, "forms", False)),
    )


def _arg_value(spec_field: Field, value):
    """A saved field's value from a parsed command line, in the field's type: list, flag or text."""
    if isinstance(spec_field.default, tuple):
        return tuple(value or ())
    if isinstance(spec_field.default, bool):
        return bool(value)
    return str(value or "")


def _passages_shown(value) -> int:
    """``--passages``: how many to show under a unit; absent is the default, never below 0."""
    return QuerySpec.passages if value is None else max(0, int(value))
