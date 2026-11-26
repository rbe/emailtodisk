"""Join the conversation graph to the extracted facts.

``threads.py`` answers "who replied to whom" from headers. ``analysis.json``
answers "what was said" from the model. Neither alone can answer the questions
worth asking, which are almost all about **absence**:

- a deadline nobody ever acknowledged,
- a request that got no reply,
- a commitment made in the last message of a thread that then went silent.

Absence is the hardest thing to ask a pile of documents, because the evidence is
a thing that is *not* there, and nothing in a message says "no answer came".
It falls out of the join: the thread edges say what came after a message, the
facts say what that message asked for, and an obligation in a message with
nothing after it is a row rather than a judgement call.

**Two rules keep this honest.**

*A finding is only as good as the record under it.* An event whose quote could
not be found in the file it cites is not evidence that anything was promised,
so it cannot be evidence that a promise went unanswered either. Absence queries
therefore take a minimum grade and default to VERIFIED only - the alternative
is manufacturing alarm out of a hallucination, which is worse than silence.

*A gap in the archive is not silence.* A thread whose later messages live in a
folder this pipeline never exported looks exactly like a thread that went quiet.
Where the graph knows it is incomplete - a dangling parent, a missing ancestor -
the finding is marked uncertain rather than dropped or asserted, because the
pipeline cannot tell the difference and should not pretend to.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from email_to_disk.analysis import review, store
from email_to_disk.archive import time_frame
from email_to_disk.analysis.schema import (
    CONTRADICTED_DATE_MARKER,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    VerificationGrade,
    exclusive_after,
    filed_date,
    grade_for,
    parse_date,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.analysis.threads import ThreadGraph

# Kinds that create an expectation of a response. An absence question only
# makes sense about one of these: nobody owes a reply to a statement.
OBLIGATION_KINDS = frozenset(
    {EventKind.DEADLINE, EventKind.REQUEST, EventKind.COMMITMENT, EventKind.PAYMENT}
)

# Grades an absence finding may rest on, weakest first.
GRADE_ORDER = (
    VerificationGrade.UNSUPPORTED,
    VerificationGrade.NEAR_MISS,
    VerificationGrade.VERIFIED,
)

# Why a finding might be an artifact of an incomplete archive rather than silence.
# The strings are the user-facing reason; the index stores them on `threads`.
UNCERTAIN_DANGLING_PARENT = "this message replies to something outside the archive"
UNCERTAIN_MISSING_ANCESTORS = (
    "this thread references messages the archive does not hold"
)


def gap_reason(*, dangling_parent: bool, thread_incomplete: bool) -> str:
    """Why "nothing came after this" might be an artifact rather than a fact.

    Most specific reason first. A dangling parent is *also* a missing ancestor
    of its thread, so checking the thread first would make the message-level
    reason unreachable and report the vaguer of two true statements.
    """
    if dangling_parent:
        return UNCERTAIN_DANGLING_PARENT
    if thread_incomplete:
        return UNCERTAIN_MISSING_ANCESTORS
    return ""


@dataclass(frozen=True)
class Finding:
    """One obligation with nothing after it, and how much to trust that."""

    thread_id: str
    message_key: str
    subject: str
    sent_at: str
    kind: str
    description: str
    #: The date the obligation is filed under: None when it has none, or when
    #: its own quote contradicts it (``schema.filed_date``, bug 107).
    date: str | None
    amount: float | None
    currency: str
    grade: str
    uncertain_because: str = ""  # "" when the graph is intact here
    #: The archive's declared zone: the day ``sent_at`` is reported under.
    zone: str = time_frame.DEFAULT_TIME_ZONE
    #: The model's date when its quote contradicts it: shown, marked, and
    #: never used to file or to decide overdue. "" otherwise.
    contradicted_date: str = ""

    @property
    def certain(self) -> bool:
        return not self.uncertain_because


@dataclass
class AnalysedConversation:
    """One thread, with every message's facts attached in order."""

    thread_id: str
    message_keys: list[str] = field(default_factory=list)
    analyses: dict[str, EmailAnalysis] = field(default_factory=dict)
    missing_ancestors: set[str] = field(default_factory=set)

    def last_message(self) -> str:
        return self.message_keys[-1] if self.message_keys else ""


def _grade(record: Event | ActionItem, near_miss_threshold: float) -> VerificationGrade:
    return grade_for(
        record.verified,
        record.overlap,
        near_miss_threshold,
        verification_reason=record.verification_reason,
    )


def _meets(grade: VerificationGrade, minimum: VerificationGrade) -> bool:
    return GRADE_ORDER.index(grade) >= GRADE_ORDER.index(minimum)


def _sort_key(graph: ThreadGraph, key: str) -> tuple:
    """Chronological by the instant where dates allow, stable by folder where they do not."""
    message = graph.messages.get(key)
    stamp = message.timestamp() if message is not None else None
    return (stamp is None, stamp.timestamp() if stamp is not None else 0.0, key)


def build_conversations(
    graph: ThreadGraph,
    storage: ArchiveStorage,
) -> list[AnalysedConversation]:
    """Attach each message's stored analysis to its thread, in time order.

    Messages with no ``analysis.json`` stay in the conversation - they are real
    messages and dropping them would silently shorten a thread, which is exactly
    the error an absence query cannot afford.
    """
    by_key: dict[str, EmailAnalysis] = {}
    for unit_dir in storage.list_unit_dirs():
        analysis = store.load_quietly(unit_dir, archive_root=storage.archive_root)
        if analysis is not None:
            by_key[storage.relative_dir(unit_dir)] = review.reviewed(
                unit_dir, analysis, archive_root=storage.archive_root
            )

    conversations = []
    for thread in graph.threads:
        ordered = sorted(thread.message_keys, key=lambda k: _sort_key(graph, k))
        conversations.append(
            AnalysedConversation(
                thread_id=thread.thread_id,
                message_keys=ordered,
                analyses={k: by_key[k] for k in ordered if k in by_key},
                missing_ancestors=set(thread.missing_ancestors),
            )
        )
    return conversations


def _uncertainty(
    graph: ThreadGraph, conversation: AnalysedConversation, message_key: str
) -> str:
    """Why "nothing came after this" might be an artifact rather than a fact."""
    link = graph.parents.get(message_key)
    dangling = link is not None and not link.present and bool(link.parent_id)
    return gap_reason(
        dangling_parent=dangling,
        thread_incomplete=bool(conversation.missing_ancestors),
    )


def unanswered_obligations(
    graph: ThreadGraph,
    conversations: list[AnalysedConversation],
    *,
    near_miss_threshold: float,
    minimum_grade: VerificationGrade = VerificationGrade.VERIFIED,
    kinds: frozenset[EventKind] = OBLIGATION_KINDS,
) -> list[Finding]:
    """Obligations stated in a message that nothing in the archive answers.

    "Nothing answers it" is precisely: the message has no children in the reply
    graph. That is a fact about the headers, not a guess about intent - which is
    the whole reason this is worth building on the deterministic tier.
    """
    answered = {link.parent_key for link in graph.parents.values() if link.parent_key}
    wanted = {k.value if isinstance(k, EventKind) else str(k) for k in kinds}

    findings = []
    for conversation in conversations:
        for message_key in conversation.message_keys:
            if message_key in answered:
                continue
            analysis = conversation.analyses.get(message_key)
            if analysis is None:
                continue
            message = graph.messages.get(message_key)
            for event in analysis.events:
                # A hidden record says there was never an obligation.
                if event.kind not in wanted or review.is_hidden(event):
                    continue
                grade = _grade(event, near_miss_threshold)
                if not _meets(grade, minimum_grade):
                    continue
                findings.append(
                    Finding(
                        thread_id=conversation.thread_id,
                        message_key=message_key,
                        subject=analysis.subject
                        or (message.subject if message else ""),
                        sent_at=analysis.sent_at
                        or (message.sent_at if message else ""),
                        # .value, not the member: EventKind is a str-Enum, so an
                        # f-string or json.dumps of the member itself yields
                        # "EventKind.PAYMENT" rather than "payment".
                        kind=EventKind.coerce(event.kind).value,
                        description=event.description,
                        date=filed_date(event),
                        contradicted_date=(
                            (event.date or "") if filed_date(event) is None else ""
                        ),
                        amount=event.amount,
                        currency=event.currency,
                        grade=grade.value,
                        uncertain_because=_uncertainty(
                            graph, conversation, message_key
                        ),
                        zone=message.zone if message else time_frame.DEFAULT_TIME_ZONE,
                    )
                )
    return sorted(
        findings,
        key=lambda f: (
            time_frame.instant_key(f.sent_at, f.zone),
            f.thread_id,
            f.description,
        ),
    )


def overdue_obligations(
    findings: list[Finding],
    *,
    as_of: str,
) -> list[Finding]:
    """The unanswered obligations whose own date has already passed.

    Only dates the pipeline can actually read are compared. An unparseable or
    absent date means "cannot tell", and cannot-tell is not overdue - guessing
    at an ambiguous date is the one thing the date handling here refuses to do,
    and an alarm is a poor place to start guessing.
    """
    now = parse_date(as_of)
    if now is None:
        return []
    return [f for f in findings if period_over(f.date, now[:3])]


def period_over(date: str | None, today: tuple[int, int, int]) -> bool:
    """True once the whole period ``date`` names has ended by ``today`` (bug 108).

    A partial date names a period, not its first day: ``2024-07`` is due by the
    end of July, so it is overdue from 1 August, and ``2024`` from 1 January
    2025. Compared by day, because ``as_of`` is a day: a time on the date does
    not make it overdue the same afternoon.
    """
    stamp = parse_date(date)
    if stamp is None:
        return False
    year, month, day, _ = stamp
    period = (
        f"{year:04d}"
        + (f"-{month:02d}" if month else "")
        + (f"-{day:02d}" if day else "")
    )
    after = parse_date(exclusive_after(period))
    return after is not None and after[:3] <= today


def summarise_absence(
    graph: ThreadGraph,
    conversations: list[AnalysedConversation],
    *,
    near_miss_threshold: float,
    minimum_grade: VerificationGrade = VerificationGrade.VERIFIED,
    as_of: str = "",
) -> dict:
    findings = unanswered_obligations(
        graph,
        conversations,
        near_miss_threshold=near_miss_threshold,
        minimum_grade=minimum_grade,
    )
    overdue = overdue_obligations(findings, as_of=as_of) if as_of else []
    by_kind: dict[str, int] = {}
    for finding in findings:
        by_kind[finding.kind] = by_kind.get(finding.kind, 0) + 1

    return {
        "minimum_grade": minimum_grade.value,
        "unanswered": {
            "total": len(findings),
            "certain": sum(1 for f in findings if f.certain),
            "uncertain": sum(1 for f in findings if not f.certain),
            "by_kind": by_kind,
        },
        "overdue": {"as_of": as_of, "total": len(overdue)},
        "conversations_with_facts": sum(1 for c in conversations if c.analyses),
        "messages_without_analysis": sum(
            len(c.message_keys) - len(c.analyses) for c in conversations
        ),
    }


def format_absence(findings: list[Finding], *, limit: int = 15, as_of: str = "") -> str:
    """The absence report: obligations with nothing after them.

    ``as_of`` marks the ones already past their own date. It has to be threaded
    through here rather than only into the JSON summary: a flag that changes
    nothing a reader can see is indistinguishable from a flag that is broken.
    """
    if not findings:
        return (
            "\n Unanswered obligations: none at this grade.\n"
            " (Nothing here means nothing *verified* went unanswered - lower the\n"
            "  grade to include records whose quote could not be confirmed.)\n"
        )

    overdue = (
        {id(f) for f in overdue_obligations(findings, as_of=as_of)} if as_of else set()
    )

    lines = ["", f" Unanswered obligations: {len(findings)}"]
    if as_of:
        lines.append(
            f" Of those, already past their own date as of {as_of}: {len(overdue)}"
        )
    lines.append(" " + "-" * 44)
    for finding in findings[:limit]:
        money = ""
        if finding.amount is not None:
            money = f" [{finding.amount:g} {finding.currency}]".rstrip()
        mark = "" if finding.certain else "  ⚠️ uncertain"
        if id(finding) in overdue:
            mark += "  ⏰ overdue"
        day = time_frame.day_of(finding.sent_at, finding.zone) or finding.sent_at[:10]
        lines.append(f"   {day}  {finding.kind:<11}{money}{mark}")
        lines.append(f"     {finding.description[:70]}")
        if finding.date:
            lines.append(f"     due/dated: {finding.date}")
        elif finding.contradicted_date:
            lines.append(
                f"     due/dated: {finding.contradicted_date} {CONTRADICTED_DATE_MARKER}"
            )
        if not finding.certain:
            lines.append(f"     {finding.uncertain_because}")
    if len(findings) > limit:
        lines.append(f"   ... and {len(findings) - limit} more")
    lines.append("")
    return "\n".join(lines)
