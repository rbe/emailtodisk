"""The text output of a query result."""

from __future__ import annotations

from collections.abc import Sequence

from email_to_disk.analysis.schema import (
    VerificationGrade,
)
from email_to_disk.index.dates import (
    date_problem_text,
)
from email_to_disk.index.passage_hits import (
    PassageHit,
)
from email_to_disk.index.query import (
    _EXPANSIONS,
    _INSIDE_HEADINGS,
    _ROLE_NOUNS,
    _UNLOCATED,
    ClosedBy,
    Coverage,
    EventHit,
    NoteHit,
    PartyHit,
    QueryResult,
    RecordRef,
    RoleCoverage,
    _Expansion,
    _expansion_of,
    _ExpansionCount,
)
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.relations import (
    DERIVATION_MODEL,
    DERIVATION_REPLY,
)
from email_to_disk.index.stated import OWNER_SIDE_WORDS
from email_to_disk.index.text_query import marked


def _amount(hit: EventHit) -> str:
    if hit.amount is None:
        return ""
    return f"{hit.currency} {hit.amount:,.2f}".strip()


#: Why a party names no one person, as a reader is told it.
_UNRESOLVED_WORDS = {"ambiguous": "ambiguous", "shared": "shared name"}


def _parties_text(parties: Sequence[PartyHit], most: int = 4) -> str:
    """``Anna Beispiel, Bob [headers]``: names, each run sharing one bracket of how known.

    A resolved party is shown by its person's name; any other by the string as
    stated, with why it names no one person. Past ``most`` names the rest are
    counted, so a chat with forty members stays one line.
    """
    seen: set[tuple[str, str]] = set()
    groups: list[tuple[str, list[str]]] = []
    for party in parties:
        label = party.person or party.value or "unknown"
        how = [party.evidence or "unknown"]
        if not party.resolved:
            how.append(_UNRESOLVED_WORDS.get(party.resolution, "unresolved"))
        if party.disputed:
            how.append("disputed")
        bracket = ", ".join(how)
        if (label, bracket) in seen:
            continue
        seen.add((label, bracket))
        if groups and groups[-1][0] == bracket:
            groups[-1][1].append(label)
        else:
            groups.append((bracket, [label]))
    total = sum(len(labels) for _, labels in groups)
    parts: list[str] = []
    left = most
    for bracket, labels in groups:
        if left <= 0:
            break
        parts.append(f"{', '.join(labels[:left])} [{bracket}]")
        left -= len(labels)
    text = ", ".join(parts)
    if total > most:
        text += f" and {total - most} more"
    return text


def _who_line(hit: EventHit | PassageHit) -> str:
    """Who said a record or a passage, to whom and when, and how each was known: one line."""
    reason = f" ({hit.location})" if hit.location in _UNLOCATED else ""
    said_by = f"by {_parties_text(hit.party('speaker')) or 'unknown' + reason}"
    if hit.party("signer"):
        said_by += f", signed {_parties_text(hit.party('signer'))}"
    # A web page is addressed to the public, which is not unknown; the
    # workshop and render say the same.
    nobody = "the public" if hit.span_kind == "page" else "unknown"
    segments = [said_by, f"to {_parties_text(hit.party('addressee')) or nobody}"]
    if hit.said_at_shown:
        evidence = f" [{hit.said_at_evidence}]" if hit.said_at_evidence else ""
        segments.append(f"{hit.said_at_shown}{evidence}")
    elif hit.said_at_original:
        # What the source wrote, when it was not a date this archive can read.
        segments.append(f'when unknown ("{hit.said_at_original[:40]}")')
    else:
        segments.append("when unknown")
    if hit.party("passed_on_by"):
        segments.append(f"passed on by {_parties_text(hit.party('passed_on_by'))}")
    if hit.copy_of and hit.span_kind != "quoted":
        segments.append(f"copy of {hit.copy_of}, read from the same attachment")
    elif hit.copy_of:
        segments.append(f"quoted copy of {hit.copy_of}")
    elif hit.quoted_from:
        segments.append(f"quoted from {hit.quoted_from}")
    elif hit.span_kind == "quoted":
        segments.append("from quoted history")
    return " · ".join(segments)


def _role_coverage_line(flag: str, found: RoleCoverage) -> str:
    name = "--" + flag.replace("_", "-")
    return (
        f"{name}: {found.resolved} of {found.records} record(s) in scope name a resolved "
        f"person as {_ROLE_NOUNS[flag]}; {found.unreachable} cannot match a person: "
        f"{found.unknown} unknown (nothing states one), {found.unresolved} unresolved, "
        f"{found.ambiguous} ambiguous, {found.shared} naming an organisation or role."
    )


def _people_line(c: Coverage) -> str:
    """How much of the corpus a person query can reach: printed with every answer, empty too."""
    share = 100.0 * c.resolved / c.mentions if c.mentions else 0.0
    return (
        f"People: {c.resolved} of {c.mentions} name mentions resolved ({share:.1f}%); "
        f"{c.ambiguous} ambiguous, {c.shared} naming an organisation or role, "
        f"{c.unresolved} unresolved and unreachable by this query."
    )


def render_text(result: QueryResult, spec: QuerySpec, width: int = 96) -> str:
    if not result.matched_units:
        if spec.unanswered:
            grade = VerificationGrade.coerce(spec.grade or "verified").value
            lines = [
                f"Nothing matched at grade {grade}.",
                "(Nothing here means nothing at this grade went unanswered - "
                "lower --grade to include records whose quote could not be confirmed.)",
            ]
        elif spec.says_attached:
            lines = [
                "Nothing matched.",
                "(Nothing here means no unit that recorded an attachments list claims "
                "an attachment the list does not hold.)",
            ]
        else:
            lines = ["Nothing matched."]
        # A filter that found nothing says what it could not look at: "no one
        # said this" and "this person was never resolved" read the same
        # otherwise (bug 113).
        if spec.uses_mentions:
            lines.append(_people_line(result.coverage))
        lines += [
            _role_coverage_line(flag, found)
            for flag, found in result.role_coverage.items()
        ]
        if result.refused:
            lines += [""] + _refused_lines(result, width)
        return "\n".join(lines + [""] + [f"note: {n}" for n in result.notes]).rstrip()

    lines: list[str] = []
    for unit in result.units:
        head = f"{unit.date[:10] or '(undated)':<12} {unit.source_kind:<9} {unit.path}"
        lines.append(head)
        if unit.sent_as:
            # The day above is the archive's; this is what the message itself said.
            lines.append(f"             sent {unit.sent_as} by the sender's clock")
        if unit.subject:
            lines.append(f"             {unit.subject[: width - 13]}")
        if unit.attachment_claim:
            lines.append(
                f'             claims: "{unit.attachment_claim}" - nothing recorded'
            )
        if unit.matched_by_send_date:
            lines.append(
                "             matched by its send date: no record in it is dated"
            )
        if unit.found_only_by_letters:
            lines.append(
                "             found only inside a longer word, by letters: "
                + ", ".join(unit.found_only_by_letters)
            )
        found_only = [
            (kind, unit.found_only_by[kind.key])
            for kind in _EXPANSIONS
            if unit.found_only_by.get(kind.key)
        ]
        if found_only:
            # Found by more than one: no "only" is true of one alone, so all are named together.
            lines.append(
                "             found only "
                + " and ".join(f"by {kind.holding}" for kind, _ in found_only)
                + ": "
                + "; ".join(kind.pair_names(named) for kind, named in found_only)
            )
        if spec.verified_only and unit.no_records:
            # Kept: --verified-only narrows records, and this hit has none.
            lines.append("             no records: found by its own text or metadata")
        for hit in unit.events:
            # An unverified record is shown and marked. Dropping it would make
            # the corpus look emptier than it is.
            mark = " " if hit.verified else "~"
            label = hit.subtype if hit.kind == "other" and hit.subtype else hit.kind
            money = _amount(hit)
            body = f"{hit.description} ({money})" if money else hit.description
            extra = ""
            if spec.unanswered:
                if hit.uncertain_because:
                    extra += "  ⚠️ uncertain"
                if hit.overdue:
                    extra += "  ⏰ overdue"
                if hit.owner_side in OWNER_SIDE_WORDS:
                    extra += f"  · {OWNER_SIDE_WORDS[hit.owner_side]}"
                if hit.possibly_answered:
                    extra += "  · possibly answered"
            lines.append(
                f"  {mark} {hit.date[:10] or '?':<10} {label:<11} {body[: width - 28]}{extra}"
            )
            if hit.date_problem:
                lines.append(
                    f"             {date_problem_text(hit.date, hit.date_problem)}"
                )
            # Only where the index states it: an index built before records had
            # roles prints what it always printed.
            if hit.location or hit.roles:
                lines.append(f"             {_who_line(hit)}")
            if hit.party("about"):
                lines.append(f"             about {_parties_text(hit.party('about'))}")
            if spec.uses_roles and hit.quote:
                quote = " ".join(hit.quote.split())
                lines.append(f'             "{quote[: width - 28]}"')
            if spec.unanswered and hit.uncertain_because:
                lines.append(f"             {hit.uncertain_because}")
            for candidate in hit.candidates:
                lines.append(
                    f"             candidate, not adjudicated: {_record_ref_text(candidate, width)}"
                )
            for written in hit.notes:
                lines.append(f"             {_note_text(written)} - outcome not stated")
            marks = _review_marks(hit)
            if marks:
                lines.append(f"             {marks[: width - 13]}")
        weaker_heading: str | None = None
        for passage in unit.passages:
            by_kind = _expansion_of(passage)
            if by_kind is not None:
                held = by_kind.held(passage)
                shown_heading = (
                    by_kind.heading(held) if held else f"by {by_kind.holding}"
                )
            elif passage.inside_word:
                shown_heading = _INSIDE_HEADINGS[passage.inside_kind]
            else:
                shown_heading = None
            if shown_heading is not None and shown_heading != weaker_heading:
                lines.append(f"  {shown_heading}:")
                weaker_heading = shown_heading
            lines.append(
                f"  » {passage.file} · {_who_line(passage)}{_passage_marks(passage)}"
            )
            lines.append(f'    "{marked(passage.snippet, passage.highlights)}"')
        lines.append("")

    if result.refused:
        lines += _refused_lines(result, width) + [""]

    summary = f"{result.matched_units} unit(s) matched"
    if result.shown_units < result.matched_units:
        paging = f"--limit {spec.limit}"
        if spec.offset:
            paging += f", --offset {spec.offset}"
        summary += f", {result.shown_units} shown ({paging})"
    summary += f" · {result.matched_events} record(s)"
    if spec.text:
        summary += f" · {result.matched_passages} passage(s)"
        if result.inside_split is not None:
            for count, words in (
                (result.matched_passages_as_part, "as a compound part"),
                (
                    result.matched_passages_by_letters_only,
                    "inside a longer word by letters only",
                ),
            ):
                if count:
                    summary += f" + {count} {words}"
        elif result.matched_passages_inside:
            summary += f" + {result.matched_passages_inside} inside a longer word"
        for kind in _EXPANSIONS:
            counted = result.expansions.get(kind.key)
            if counted is not None and counted.matched:
                summary += f" + {counted.matched} by {kind.holding}"
        if result.matched_passages_in_synonym_and_form_lists:
            summary += (
                f" ({result.matched_passages_in_synonym_and_form_lists} of them in both the synonym list "
                "and the forms list, counted in each)"
            )
        honesty = [
            f"{count} {words}"
            for count, words in (
                (result.passage_copies_hidden, "quoted copies hidden"),
                (result.passages_speaker_unknown, "with no known speaker"),
                (
                    result.passages_suspect,
                    "from a transcript flagged as possibly not speech",
                ),
                (result.passages_said_at_unknown, "left out with no known said_at"),
            )
            if count
        ]
        if honesty:
            summary += f" ({'; '.join(honesty)})"
    lines.append(summary)
    if spec.text and result.matched_passages_by_letters_only:
        named = ", ".join(
            f"{word} {count}" for word, count in result.letters_only_words
        )
        if result.letters_only_more_words:
            floor = "at least " if result.letters_only_more_capped else ""
            named += f" and {floor}{result.letters_only_more_words} more word(s)"
        lines.append(
            f"Inside longer words by letters only, {result.matched_passages_by_letters_only} "
            f"passage(s): {named}."
            + ("" if spec.letters_only else " --letters-only lists them.")
        )
    for kind in _EXPANSIONS:
        counted = result.expansions.get(kind.key)
        if spec.text and kind.asked(spec) and counted is not None:
            lines += _expansion_lines(kind, counted)
    if spec.says_attached:
        audit = result.attachments
        lines.append(
            f"Of {audit.recorded} unit(s) that recorded an attachments list, "
            f"{audit.findings} unit(s) claim a file the list does not hold "
            f"({audit.unknown} more recorded no list and cannot say)."
        )
    if spec.unanswered and spec.as_of:
        lines.append(
            f"Of those, already past their own date as of {spec.as_of}: {result.overdue}"
        )
    if spec.unanswered and result.uncertain:
        lines.append(
            f"{result.uncertain} marked uncertain because the thread graph is incomplete."
        )
    if any(not hit.verified for unit in result.units for hit in unit.events) or any(
        not item.hit.verified for item in result.refused
    ):
        lines.append(
            "~ marks a record whose quote did not verify. --verified-only excludes them."
        )

    if spec.uses_mentions:
        lines.append(_people_line(result.coverage))
    for flag, found in result.role_coverage.items():
        lines.append(_role_coverage_line(flag, found))
    for note in result.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines).rstrip()


def _expansion_lines(kind: _Expansion, counted: _ExpansionCount) -> list[str]:
    """One expansion's count, each word's share, and what an earlier list already shows."""
    lines: list[str] = []
    by_word = counted.counts.by_synonym
    new = counted.matched
    above = counted.listed_above
    if new:
        named = kind.shares(counted.rows, by_word)
        overlap = sum(number for _, _, number in by_word) > new
        lines.append(
            f"By {kind.holding}, {new} passage(s): {named}."
            + (
                " (a passage holding more than one is counted under each)"
                if overlap
                else ""
            )
        )
    if above:
        lead = "" if new else f"By {kind.holding}, none that no earlier list holds. "
        more = "more " if new else ""
        lines.append(
            f"{lead}{above} {more}passage(s) holding {kind.holding} are already listed above, in the list of "
            "words found inside longer words, and not repeated."
        )
    return lines


#: Where a refusal was found, by the derivation of the relation that carries it.
_REFUSED_WORDS = {
    DERIVATION_REPLY: "refused in a reply",
    DERIVATION_MODEL: "refused, `relate` judged",
}


def _record_ref_text(ref: RecordRef, width: int) -> str:
    """``<unit path>#<ordinal> kind "description" (detail)``, the description cut to fit."""
    head = f"{ref.record} {ref.label} "
    tail = f" ({ref.detail})" if ref.detail else ""
    room = max(width - 13 - 28 - len(head) - len(tail), 24)
    description = " ".join(ref.description.split())
    if len(description) > room:
        description = description[: room - 3] + "..."
    return f'{head}"{description}"{tail}'


def _note_text(written: NoteHit) -> str:
    """``note (on, medium): "text"``, whole: the owner's words are what an outcome is judged from."""
    when = ", ".join(value for value in (written.on, written.medium) if value)
    head = f"note ({when}): " if when else "note: "
    return f'{head}"{" ".join(written.note.split())}"'


def _closed_by_text(closed: ClosedBy, width: int) -> str:
    """What refused an obligation: the owner's note, or the record a closing relation names."""
    if closed.note is not None:
        return f"refused in an off-channel {_note_text(closed.note)}"
    words = _REFUSED_WORDS.get(closed.derivation, f"refused ({closed.derivation})")
    if closed.record is None:
        return words
    return f"{words}: {_record_ref_text(closed.record, width)}"


def _refused_lines(result: QueryResult, width: int) -> list[str]:
    """Refused obligations, apart from the list: closed, and never answered."""
    lines = [
        f"Refused - closed by a refusal, not answered: {len(result.refused)} obligation(s)"
    ]
    for item in result.refused:
        hit = item.hit
        lines.append(
            f"{item.date[:10] or '(undated)':<12} {item.source_kind:<9} {item.path}"
        )
        mark = " " if hit.verified else "~"
        label = hit.subtype if hit.kind == "other" and hit.subtype else hit.kind
        money = _amount(hit)
        body = f"{hit.description} ({money})" if money else hit.description
        lines.append(
            f"  {mark} {hit.date[:10] or '?':<10} {label:<11} {body[: width - 28]}"
        )
        if hit.location or hit.roles:
            lines.append(f"             {_who_line(hit)}")
        if hit.closed_by is not None:
            lines.append(f"             {_closed_by_text(hit.closed_by, width)}")
    return lines


def _review_marks(hit: EventHit) -> str:
    """What a human did to this record, and whether its text was corrected by hand."""
    marks: list[str] = []
    if hit.review == "hidden":
        marks.append("hidden by review")
    elif hit.review == "added":
        marks.append("added by review")
    elif hit.review == "amended":
        was = "; ".join(
            f"{name} {', '.join(map(str, value)) if isinstance(value, list) else value}"
            for name, value in sorted(hit.review_was.items())
        )
        marks.append(f"amended by review (was: {was})" if was else "amended by review")
    if hit.from_edited_text:
        marks.append("from hand-corrected text")
    if hit.from_transcript:
        marks.append("from a transcript")
    elif hit.may_be_transcript:
        marks.append("may be from a transcript")
    return " · ".join(marks)


def _passage_marks(passage: PassageHit) -> str:
    """`` · from a transcript`` (and `` · possibly not speech``) after a passage's who-line."""
    marks = []
    if passage.from_edited_text:
        marks.append("from hand-corrected text")
    if passage.from_transcript:
        marks.append("from a transcript")
        if passage.suspect:
            marks.append("possibly not speech")
    elif passage.may_be_transcript:
        marks.append("may be from a transcript")
    return "".join(f" · {mark}" for mark in marks)
