"""Tier 3: asking the model whether one record answers another.

Feature 17 puts three
tiers under its relation stack, and this is the last of them. The first two are
in `relations.py` and run inside `index` with no model calls: reply edges are a
header fact, and structural heuristics are cheap SQL that **generates candidates
and does not decide them**. This decides them.

**It only ever sees what the cheap tiers could not resolve.** That is not an
optimisation, it is what makes the thing possible at all: 3,778 events pair into
14 million combinations, and the candidate set is in the low thousands. A design
that asks a model about every pair is not a slower version of this one; it is
one that does not finish.

**Its output is durable, not derived.** The index is rebuilt from the tree in
seconds and may be deleted at will; an adjudication costs local inference and
cannot be. So verdicts live in `relations.json` at the archive root - the same
category as `people.json`, and the exception to "everything in the index is
derived" that feature 14
already carved out. `index` reads them back rather than regenerating them.

**Keys are archive-relative, not index row ids.** A row id is assigned by the
order a rebuild happened to walk the tree, so storing one would make the file
meaningless after the next `index`. A record is identified by its unit's path
and its position in that unit's analysis, which is stable across a rebuild.
The ordinal is a position, though, and a re-summarise reshuffles it — so the
file also stores each record's kind and quote, and a verdict whose descriptor
no longer matches is not applied.

**Unsure is a "no".** The prompt says so and the reader is told so: an obligation
left open is a question someone can still look at; one closed wrongly is a
question they will never ask again. That asymmetry is the same one running
through feature 19.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from email_to_disk.archive import timestamps
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import atomic_write_text
from email_to_disk.index.dates import CONTRADICTED
from email_to_disk.index.relations import OUTCOME_REFUSED, OUTCOMES

#: User-visible, hand-editable, and read back by every later `index`. Not a
#: dotfile: unlike the index this is a durable artifact a person may want to
#: read, correct, or delete a wrong verdict from.
RELATIONS_FILENAME = "relations.json"

#: Not bumped for ``outcome``: a verdict without one reads as "" and `index`
#: falls back to the kind rule, so an old file means what it meant, and an older
#: reader ignores the extra key.
FILE_VERSION = 1

#: What the model says when its answer is no: it closes nothing, so it has no
#: outcome. Never stored; read as "".
NO_OUTCOME = "none"

#: What the model is allowed to say. Every field bounded - the same discipline
#: bug 54 imposed on extraction. ``outcome``
#: is required rather than conditional on ``answers``: an if/then is not
#: something every constrained-decoding backend honours, and a field the model
#: may skip is one it skips. With a false answer it is ``none`` and ignored.
#: ``reason`` comes first because the order of the properties is the order the
#: model writes them in: a reason after the verdict only defends it.
ADJUDICATION_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "reason": {"type": "string", "maxLength": 300},
        "answers": {"type": "boolean"},
        "outcome": {"type": "string", "enum": [*OUTCOMES, NO_OUTCOME]},
    },
    "required": ["reason", "answers", "outcome"],
}


@dataclass(frozen=True)
class Verdict:
    """One decided pair, as stored."""

    from_key: str
    to_key: str
    answers: bool
    reason: str
    model: str
    decided_at: str
    #: Which question produced this verdict. Stored for the same reason
    #: `analysis.json` stores `prompt_hash`: 240 verdicts on the owner's archive
    #: were decided under a prompt that told the model the answer had arrived
    #: before the obligation, and without this field "are these still valid?"
    #: is a question only memory can answer. A decided pair is never re-asked,
    #: so a stale verdict is sticky.
    prompt: str = ""
    #: Kind and quote of each record at the time of asking. The ordinal key
    #: locates a slot; these say what sat in it. Empty on verdicts written
    #: before this field existed — those still apply, because there is nothing
    #: to disagree with.
    from_kind: str = ""
    from_quote: str = ""
    to_kind: str = ""
    to_quote: str = ""
    #: Where the model that decided it ran, stamped by ``create_provider`` as
    #: on every ``analysis.json`` (schema 6). ``relate --remote`` sends both
    #: quotes to a hosted model, so the verdict has to say so (bug
    #: 94). ``None`` is unrecorded: a verdict
    #: written before this field, never one known to be local.
    inference_provider: str = ""
    inference_host: str = ""
    inference_local: bool | None = None
    #: How a "yes" discharged the obligation: responded | fulfilled | refused
    #: (review RQ2, decided 16 November). "" on a no, and on every verdict
    #: decided before the field: `index` then reads the answer's kind instead
    #: (`relations.relation_outcome`), and nothing is re-asked.
    outcome: str = ""

    def has_descriptor(self) -> bool:
        return bool(self.from_kind or self.to_kind)


@dataclass
class AdjudicationStats:
    considered: int = 0
    asked: int = 0
    confirmed: int = 0
    rejected: int = 0
    #: Confirmed, and answered by a refusal: closed, and never "answered".
    refused: int = 0
    reused: int = 0
    failed: int = 0
    candidates_remaining: int = 0
    errors: list[str] = field(default_factory=list)


def relations_path(archive_root) -> Path:
    return Path(archive_root) / RELATIONS_FILENAME


def event_key(unit_path: str, ordinal: int) -> str:
    """``<unit path>#<ordinal>`` - stable across an index rebuild.

    Not stable across a re-summarise: the ordinal is a position. Pair with
    kind and quote (``Verdict.from_kind`` / ``from_quote``) so a reshuffle
    cannot silently re-attach a decision.
    """
    return f"{unit_path}#{ordinal}"


def pair_key(row) -> tuple[str, str]:
    return (
        event_key(row["from_path"], row["from_ordinal"]),
        event_key(row["to_path"], row["to_ordinal"]),
    )


def verdict_holds_for(verdict: Verdict | None, row) -> bool:
    """True when this stored decision is still about the records under those keys."""
    if verdict is None:
        return False
    if not verdict.has_descriptor():
        return True
    return (
        verdict.from_kind == str(row["from_kind"] or "")
        and verdict.from_quote == str(row["from_quote"] or "")
        and verdict.to_kind == str(row["to_kind"] or "")
        and verdict.to_quote == str(row["to_quote"] or "")
    )


def read_verdicts(archive_root) -> dict[tuple[str, str], Verdict]:
    """Every decision already made, or nothing when the file says nothing usable.

    Unreadable, not JSON, or the wrong shape all return empty - the same rule
    the sidecar manifest and `people.json` use, and for the same reason: a
    broken file is a thing to fix, not a reason to re-spend hours of inference.
    """
    path = relations_path(archive_root)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:  # ValueError: not JSON, or not UTF-8
        print(f"⚠️  Ignoring {RELATIONS_FILENAME}: {e}")
        return {}
    rows = data.get("relations") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return {}

    verdicts: dict[tuple[str, str], Verdict] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        from_key = str(row.get("from") or "")
        to_key = str(row.get("to") or "")
        if not from_key or not to_key:
            continue
        verdicts[(from_key, to_key)] = Verdict(
            from_key=from_key,
            to_key=to_key,
            answers=bool(row.get("answers")),
            reason=str(row.get("reason") or ""),
            model=str(row.get("model") or ""),
            decided_at=str(row.get("decided_at") or ""),
            prompt=str(row.get("prompt") or ""),
            from_kind=str(row.get("from_kind") or ""),
            from_quote=str(row.get("from_quote") or ""),
            to_kind=str(row.get("to_kind") or ""),
            to_quote=str(row.get("to_quote") or ""),
            inference_provider=str(row.get("inference_provider") or ""),
            inference_host=str(row.get("inference_host") or ""),
            inference_local=_recorded_locality(row.get("inference_local")),
            outcome=_stated_outcome(row.get("outcome")) if row.get("answers") else "",
        )
    return verdicts


def _recorded_locality(value) -> bool | None:
    """A stored ``inference_local``: only a real boolean counts; anything else is unrecorded."""
    return value if isinstance(value, bool) else None


def _stated_outcome(value) -> str:
    """One of `relations.OUTCOMES`, or "" for anything else - ``none``, a typo, absent."""
    text = str(value or "").strip().lower()
    return text if text in OUTCOMES else ""


def write_verdicts(archive_root, verdicts: dict[tuple[str, str], Verdict]) -> Path:
    """Sorted, so a rewrite is a real diff rather than a reshuffle."""
    payload = {
        "file_version": FILE_VERSION,
        "relations": [
            {
                "from": v.from_key,
                "to": v.to_key,
                "answers": v.answers,
                "outcome": v.outcome,
                "reason": v.reason,
                "model": v.model,
                "decided_at": v.decided_at,
                "prompt": v.prompt,
                "from_kind": v.from_kind,
                "from_quote": v.from_quote,
                "to_kind": v.to_kind,
                "to_quote": v.to_quote,
                "inference_provider": v.inference_provider,
                "inference_host": v.inference_host,
                "inference_local": v.inference_local,
            }
            for _, v in sorted(verdicts.items())
        ],
    }
    path = relations_path(archive_root)
    atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False))
    return path


CANDIDATE_SQL = """
    SELECT
        r.id            AS relation_id,
        fu.path         AS from_path,
        fu.date         AS from_unit_date,
        fe.ordinal      AS from_ordinal,
        fe.kind         AS from_kind,
        fe.date         AS from_date,
        fe.date_filed   AS from_date_filed,
        fe.date_check   AS from_date_check,
        fe.description  AS from_description,
        fe.quote        AS from_quote,
        tu.path         AS to_path,
        te.ordinal      AS to_ordinal,
        te.kind         AS to_kind,
        te.date         AS to_date,
        te.date_filed   AS to_date_filed,
        te.date_check   AS to_date_check,
        te.description  AS to_description,
        te.quote        AS to_quote,
        r.detail        AS detail
    FROM relations r
    JOIN events fe ON fe.id = r.from_event
    JOIN events te ON te.id = r.to_event
    JOIN units  fu ON fu.id = fe.unit_id
    JOIN units  tu ON tu.id = te.unit_id
    WHERE r.derivation = 'heuristic'
"""


def candidates(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """The pairs tiers 1 and 2 surfaced and could not decide, in sampling order.

    Only `heuristic` rows: a reply edge is a header fact and there is nothing
    for a model to adjudicate about it.

    **Ordered by a digest of the pair, not by path.** Path order looks stable and
    tidy and makes ``--limit`` sample the *beginning of the archive* rather than
    the archive: the first hundred candidates on the owner's corpus were 100
    chat-to-chat pairs, because the chat imports start in 2018 and the mail does
    not, so a result that read as "tier 2 produces noise" was really "tier 2
    produces noise **in chat**", with the mail half unmeasured. A digest order is
    just as stable - the same pairs come back in the same order on any machine,
    so a resumed run is not re-asking anything - and it makes a limited run a
    sample instead of a prefix.
    """
    conn.row_factory = sqlite3.Row
    rows = list(conn.execute(CANDIDATE_SQL))
    return sorted(rows, key=_sampling_key)


def _sampling_key(row) -> bytes:
    pair = (
        f"{row['from_path']}#{row['from_ordinal']}|{row['to_path']}#{row['to_ordinal']}"
    )
    return hashlib.blake2b(pair.encode("utf-8"), digest_size=8).digest()


def _gap_days(stated_on: str | None, answer_date: str | None) -> str:
    """Days from when the obligation was *stated* to when the answer happened.

    Measured from the obligation's unit date, not its event date, and the
    difference is not cosmetic. A `deadline`'s event date is when it falls
    *due*, so an action that satisfies it is dated **before** it - and this line
    was rendering that as "-6 days later". The model read the negative number
    as the answer arriving before the request and rejected the pair citing "das
    falsche Datum", on a fixture built to be unambiguous.

    Third place the same confusion appeared: the tier-1 date guard, this gap,
    and the reasoning that first left tier 1 graph-only. An event's date is when
    the *thing* happens; a unit's date is when it was *said*. Only the second
    orders a conversation.
    """
    from datetime import date

    try:
        a = date.fromisoformat((stated_on or "")[:10])
        b = date.fromisoformat((answer_date or "")[:10])
    except ValueError:
        return "an unknown number of"
    return str((b - a).days)


def _column(row, name: str, default=None):
    """``row[name]``, or ``default`` for a row built before the column existed."""
    try:
        return row[name]
    except (IndexError, KeyError):
        return default


def _filed(row, side: str) -> str | None:
    """The date that files one side of the pair (`index/dates.py`), or None.

    A row without the filed column - one built by hand, or before wave 113 -
    falls back to the raw date, which is what it showed before.
    """
    return _column(row, f"{side}_date_filed", row[f"{side}_date"])


def _unit_date_of(row) -> str | None:
    """The obligation's unit date when the row carries one, else its filed event date."""
    return _column(row, "from_unit_date") or _filed(row, "from")


def shown_date(raw: str | None, filed: str | None, check: str = "") -> str:
    """A record's date as `relate` shows it: the filed date, a problem marked.

    Decided for module 5 (recommended, adopted): the model is shown the date
    the archive files, so it is not asked to weigh one the archive itself
    files as undated. A date that does not file is still shown, marked, rather
    than hidden: "Anfang März" is information, and a contradicted date says the
    record's own quote names another day.
    """
    if filed:
        return filed
    text = str(raw or "").strip()
    if not text:
        return "undated"
    if check == CONTRADICTED:
        return f"{text}, which its own quote contradicts, so treat it as undated"
    return f'"{text}" as written, not a date the archive can file'


def build_prompt(row, prompt_dir: str | None = None) -> str:
    from email_to_disk.analysis.prompts import render_prompt

    return render_prompt(
        "relation_adjudication",
        prompt_dir,
        first_kind=row["from_kind"],
        first_date=shown_date(
            row["from_date"], _filed(row, "from"), _column(row, "from_date_check", "")
        ),
        first_description=row["from_description"],
        first_quote=row["from_quote"],
        second_kind=row["to_kind"],
        second_date=shown_date(
            row["to_date"], _filed(row, "to"), _column(row, "to_date_check", "")
        ),
        second_description=row["to_description"],
        second_quote=row["to_quote"],
        # From the unit date, as tier 1 and tier 2 measure; to the answer's
        # filed date, so a date its quote contradicts gives no number.
        gap=_gap_days(_unit_date_of(row), _filed(row, "to")),
    )


def adjudicate(
    conn: sqlite3.Connection,
    llm,
    archive_root,
    *,
    model: str = "",
    limit: int | None = None,
    prompt_dir: str | None = None,
) -> AdjudicationStats:
    """Decide as many undecided candidates as ``limit`` allows, and store them.

    Resumable by construction: every pair already in `relations.json` is skipped,
    so a run interrupted after 200 of 1,700 pairs costs 200 fewer calls next
    time. The file is written after every decision rather than at the end - the
    same reasoning as `export_state.json` being saved per message, and for the
    same price, which at this size is nothing.
    """
    from email_to_disk.analysis.prompts import load_template, prompt_id
    from email_to_disk.llm import ModelChanged

    template, _source = load_template("relation_adjudication", prompt_dir)
    question = prompt_id(template.strip(), prompt_dir)

    stats = AdjudicationStats()
    verdicts = read_verdicts(archive_root)
    rows = candidates(conn)
    stats.considered = len(rows)

    undecided = [r for r in rows if not verdict_holds_for(verdicts.get(pair_key(r)), r)]
    stats.reused = len(rows) - len(undecided)

    todo = undecided if limit is None else undecided[:limit]
    stats.candidates_remaining = len(undecided) - len(todo)

    for position, row in enumerate(todo):
        key = pair_key(row)
        try:
            answer = llm.generate_structured(
                build_prompt(row, prompt_dir), schema=ADJUDICATION_SCHEMA
            )
        except ModelChanged as e:  # true for every pair that follows
            stats.candidates_remaining += len(todo) - position
            stats.errors.insert(0, str(e))
            break
        except Exception as e:  # a provider failure must not lose the decided ones
            stats.failed += 1
            stats.errors.append(str(e)[:200])
            continue
        if not isinstance(answer, dict):
            stats.failed += 1
            stats.errors.append(
                f"model returned {type(answer).__name__}, not an object"
            )
            continue

        # Anything that is not an explicit true is a no. The prompt says to
        # say false when unsure; this makes a malformed answer say it too.
        answers = answer.get("answers") is True
        verdict = Verdict(
            from_key=key[0],
            to_key=key[1],
            answers=answers,
            # A yes without a usable outcome stores "", and `index` reads the
            # answer's kind instead - the same as a verdict from before the field.
            outcome=_stated_outcome(answer.get("outcome")) if answers else "",
            reason=str(answer.get("reason") or "")[:300],
            model=model,
            decided_at=timestamps.now(),
            prompt=question,
            from_kind=str(row["from_kind"] or ""),
            from_quote=str(row["from_quote"] or ""),
            to_kind=str(row["to_kind"] or ""),
            to_quote=str(row["to_quote"] or ""),
            inference_provider=str(getattr(llm, "inference_provider", "") or ""),
            inference_host=str(getattr(llm, "inference_host", "") or ""),
            inference_local=_recorded_locality(getattr(llm, "inference_local", None)),
        )
        verdicts[key] = verdict
        stats.asked += 1
        if verdict.answers:
            stats.confirmed += 1
            stats.refused += verdict.outcome == OUTCOME_REFUSED
        else:
            stats.rejected += 1
        write_verdicts(archive_root, verdicts)

    if stats.asked:
        write_verdicts(archive_root, verdicts)
    return stats


def format_stats(stats: AdjudicationStats, path: Path | str | None) -> str:
    lines = [
        f"  candidates       {stats.considered:>6}",
        f"    already decided{stats.reused:>5}",
        f"    asked          {stats.asked:>5}  "
        f"({stats.confirmed} confirmed"
        f"{f', {stats.refused} of them by a refusal' if stats.refused else ''}, "
        f"{stats.rejected} rejected)",
    ]
    if stats.failed:
        lines.append(f"    failed         {stats.failed:>5}")
    if stats.candidates_remaining:
        lines.append(
            f"    left to ask    {stats.candidates_remaining:>5}  "
            "(raise --limit, or run again - decided pairs are never re-asked)"
        )
    if path is not None and stats.asked:
        lines.append("")
        lines.append(f"Written to {path}. Run `index` to apply the verdicts.")
    for error in stats.errors[:3]:
        lines.append(f"  ⚠️  {error}")
    return "\n".join(lines)


def run_relate(settings, args=None) -> None:
    """``corpus relate``. Costs model calls; nothing else here does.

    A separate command rather than a flag on `index` for the reason `report`
    is separate from `render`: `index` is declared to make no model calls and
    to be safe to run at any time, and a command that sometimes spends an hour
    of local inference is not that command.
    """
    from email_to_disk.index.query_command import open_index
    from email_to_disk.llm import create_provider, settings_of
    from email_to_disk.archive.storage import ArchiveStorage

    from email_to_disk.archive.move_journal import pending_refusal

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    journal = pending_refusal(storage.base_path, "relate")
    if journal:
        print("\n".join(journal))
        raise SystemExit(1)
    conn = open_index(storage.base_path)
    if conn is None:
        return

    limit = getattr(args, "limit", None)
    limit = None if limit in (0, None) else int(limit)

    try:
        stored = read_verdicts(storage.base_path)
        pending = [
            row
            for row in candidates(conn)
            if not verdict_holds_for(stored.get(pair_key(row)), row)
        ]
        if not pending:
            print("No undecided candidates. Nothing to ask.")
            return
        asking = len(pending) if limit is None else min(limit, len(pending))
        try:
            llm = create_provider(settings.llm)
            settings = settings_of(llm, settings)
            print(
                f"{len(pending)} undecided candidate(s); asking about {asking} "
                f"with {settings.llm.provider} ({settings.llm.model}).\n"
            )
            llm.check_health()
        except RuntimeError as e:
            print(f"❌ Preflight check failed, asking nothing: {e}")
            return

        stats = adjudicate(
            conn,
            llm,
            storage.base_path,
            model=settings.llm.model,
            limit=limit,
            prompt_dir=settings.analysis.prompt_dir or None,
        )
    finally:
        conn.close()

    print(
        format_stats(
            stats, shown_path(relations_path(storage.base_path), storage.archive_root)
        )
    )
