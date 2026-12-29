"""Module 9's fact fixtures and the bench changes that measure them, offline.

What a model run cannot tell anyone, because by then it is six minutes too
late: that every new fixture builds, joins its expectation, and states the
thing its expectation asserts; that the shared rule fails a wrong value and a
missing field rather than skipping them; that a before record from main and an
after record from this branch are compared on the fixtures they share and no
others; and that response sizes and `relate` verdicts are recorded.
"""

from __future__ import annotations

import collections
import copy
import email
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from email_to_disk.archive.envelope import UNKNOWN_ENVELOPE
from email_to_disk.archive.quoted_history import mail_spans
from email_to_disk.archive.storage import ArchiveStorage
from tests.fixtures import MailboxSpec, materialise_fact_corpus
from tests.fixtures.corpus import fixture_fingerprints, group_for_folder
from tests.fixtures.directory import fact_mentioned_person_letter
from tests.fixtures.expectations import (
    DECISION_OUTCOMES,
    EXPECTATIONS,
    EXPECTATIONS_BY_GROUP,
    NOT_IN_SCHEMA,
    PAYMENT_DIRECTIONS,
    PAYMENT_STATES,
    SUBJECT_FOR,
    Observed,
    problems,
)
from tests.fixtures.mailbox import ALL_GROUPS, build_messages
from tests.fixtures.relations import RELATION_PAIRS

MODULE_9_GROUPS = (
    "fee_received",
    "invoice_due",
    "deposit_refund_promised",
    "refund_sent",
    "decision_refused",
    "decision_accepted",
    "quoted_original_in_archive",
    "quoted_original_absent",
    "document_mentioned_person",
)

#: The fact fixtures main (f40ddd0) has, and the digest of each one's input
#: there - measured against a `git archive` of main's tests/. A before record
#: taken on main is comparable to an after record from this branch only on
#: these, and only while they stay byte-identical: editing one of them is a
#: decision to give up its before/after, so it should fail here first.
SHARED_WITH_MAIN = {
    "amounts_and_currencies": "0eb773e5454cf158",
    "answered_request": "78a7291b665182d5",
    "chat_telegram_payment": "80c4c5e22abe64b4",
    "chat_whatsapp_request": "347df6a3d65d44af",
    "decisions_and_commitments": "2c308299833842d1",
    "explicit_request": "4c51f24ad332a797",
    "forwarded_message": "a108e0f10df3b66f",
    "genuine_other": "63ba3bd1d7c9aafa",
    "imported_directory_invoice": "476ba8bf9ee392e5",
    "named_times": "0627f3b00596dac2",
    "partial_dates": "cb2d66c319d33da8",
    "tempting_other": "8549d7014f4d30f8",
}


def _bench():
    if "bench_prompt" in sys.modules:
        return sys.modules["bench_prompt"]
    path = Path(__file__).resolve().parent.parent / "scripts" / "bench_prompt.py"
    spec = importlib.util.spec_from_file_location("bench_prompt", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bench = _bench()


def _body(group: str, index: int = -1) -> str:
    raw = build_messages(MailboxSpec(groups=frozenset({group})))[index].raw
    parsed = email.message_from_bytes(raw)
    return parsed.get_payload(decode=True).decode("utf-8")


def _spans(text: str) -> dict[str, str]:
    by_kind: dict[str, str] = collections.defaultdict(str)
    for span in mail_spans(text, UNKNOWN_ENVELOPE, zone="UTC"):
        by_kind[span.kind] += text[span.start : span.end]
    return by_kind


# ---------------------------------------------------------------------------
# The corpus: every new fixture is there, joined, and says what it claims
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    from email_to_disk.settings import PipelineSettings

    root = tmp_path_factory.mktemp("m9d")
    archive = root / "archive"
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(archive)}
    )
    materialise_fact_corpus(archive, root / "sources", settings)
    return archive, settings


def test_every_module_9_group_has_an_expectation_and_a_folder_fragment():
    """id: ADR-0002"""
    assert set(MODULE_9_GROUPS) <= set(SUBJECT_FOR)
    assert set(MODULE_9_GROUPS) <= set(EXPECTATIONS_BY_GROUP)


def test_every_group_joins_exactly_the_units_it_should(corpus):
    """id: ADR-0002"""
    archive, _ = corpus
    joined = collections.defaultdict(list)
    unjoined = []
    for unit_dir in ArchiveStorage(archive).list_unit_dirs():
        group = group_for_folder(unit_dir.name)
        (
            joined[group].append(unit_dir.name)
            if group
            else unjoined.append(unit_dir.name)
        )

    assert set(joined) == set(SUBJECT_FOR)
    for group, folders in joined.items():
        # answered_request is a request and its reply under one subject.
        assert len(folders) == (2 if group == "answered_request" else 1), (
            group,
            folders,
        )
    # The original the RV4 reply quotes is in the archive and measured by nothing.
    assert [name for name in unjoined if "Wasserschaden_Kueche" in name]


def test_new_groups_are_appended_so_older_folders_keep_their_numbers():
    """id: ADR-0002"""
    old = [g for g in ALL_GROUPS if g not in (*MODULE_9_GROUPS, "unsigned_payment")]
    assert list(ALL_GROUPS[: len(old)]) == old
    before = {
        m.raw: m.msg_id_str for m in build_messages(MailboxSpec(groups=frozenset(old)))
    }
    after = {m.raw: m.msg_id_str for m in build_messages(MailboxSpec())}
    assert all(after[raw] == number for raw, number in before.items())


def test_the_fixtures_main_has_are_byte_identical_here():
    """id: ADR-0002"""
    prints = fixture_fingerprints()
    assert {g: prints[g] for g in SHARED_WITH_MAIN} == SHARED_WITH_MAIN
    assert set(prints) == set(SUBJECT_FOR)


def test_expected_values_are_values_the_fields_can_take():
    """id: ADR-0002"""
    for e in EXPECTATIONS:
        assert e.payment_direction in PAYMENT_DIRECTIONS | {""}, e.group
        assert e.payment_state in PAYMENT_STATES | {""}, e.group
        assert e.decision_outcome in DECISION_OUTCOMES | {""}, e.group
        if e.payment_direction or e.payment_state:
            assert "payment" in e.kinds, (
                f"{e.group}: a direction needs a payment to sit on"
            )
        if e.decision_outcome:
            assert "decision" in e.kinds, (
                f"{e.group}: an outcome needs a decision to sit on"
            )


def test_the_four_payment_fixtures_cover_every_pairing():
    """id: ADR-0002"""
    pairings = {
        (e.payment_direction, e.payment_state)
        for e in EXPECTATIONS
        if e.payment_direction and e.payment_state
    }
    assert pairings == {
        ("sender_receives", "paid"),
        ("sender_receives", "due"),
        ("sender_pays", "due"),
        ("sender_pays", "paid"),
    }
    assert {e.decision_outcome for e in EXPECTATIONS if e.decision_outcome} == {
        "accepted",
        "refused",
    }


@pytest.mark.parametrize(
    "group", [g for g in MODULE_9_GROUPS if EXPECTATIONS_BY_GROUP[g].source == "mail"]
)
def test_each_quoted_fragment_is_in_its_fixture(group):
    """An expectation on a string the message lacks fails forever, or - for
    ``not_quoted`` - passes forever; both are a broken fixture, not a result.

    id: ADR-0002
    """
    text = _body(group)
    expected = EXPECTATIONS_BY_GROUP[group]
    for fragment in (*expected.quoted, *expected.not_quoted):
        assert fragment in text, (group, fragment)


def test_rv4_reply_quotes_an_original_that_is_in_the_corpus():
    """id: ADR-0002"""
    messages = build_messages(
        MailboxSpec(groups=frozenset({"quoted_original_in_archive"}))
    )
    original, reply = (email.message_from_bytes(m.raw) for m in messages)
    assert reply["In-Reply-To"] == original["Message-ID"]

    spans = _spans(_body("quoted_original_in_archive"))
    original_text = original.get_payload(decode=True).decode("utf-8")
    expected = EXPECTATIONS_BY_GROUP["quoted_original_in_archive"]
    for fragment in expected.not_quoted:
        assert fragment in original_text
        assert fragment in spans["quoted"] and fragment not in spans["own"], fragment
    for fragment in expected.quoted:
        assert fragment in spans["own"], fragment


def test_rv4_twin_quotes_an_original_the_corpus_does_not_have():
    """id: ADR-0002"""
    reply = email.message_from_bytes(
        build_messages(MailboxSpec(groups=frozenset({"quoted_original_absent"})))[0].raw
    )
    every_id = {
        email.message_from_bytes(m.raw)["Message-ID"]
        for m in build_messages(MailboxSpec())
    }
    assert reply["In-Reply-To"] not in every_id

    spans = _spans(_body("quoted_original_absent"))
    for fragment in EXPECTATIONS_BY_GROUP["quoted_original_absent"].quoted:
        assert fragment in spans["quoted"] and fragment not in spans["own"]


def test_the_mentioned_person_is_named_in_the_letter_and_signs_nothing():
    """id: ADR-0002"""
    (text,) = fact_mentioned_person_letter().files.values()
    expected = EXPECTATIONS_BY_GROUP["document_mentioned_person"]
    closing = text.split("Mit freundlichen Gruessen", 1)[1]
    for fragment in expected.mentioned:
        assert fragment in text
        assert fragment not in closing and fragment not in text.split("\n\n", 1)[0]


# ---------------------------------------------------------------------------
# The rule: a wrong value and a missing field fail; neither is skipped
# ---------------------------------------------------------------------------


def _seen(**fields) -> Observed:
    return Observed(**fields)


def test_the_right_direction_and_state_pass():
    """id: ADR-0002"""
    expected = EXPECTATIONS_BY_GROUP["fee_received"]
    seen = _seen(
        kinds=frozenset({"payment"}),
        amounts=frozenset({120.0}),
        currencies=frozenset({"EUR"}),
        payment_directions=("sender_receives",),
        payment_states=("paid",),
    )
    assert problems(expected, seen) == []


def _promised_refund(kind: str, **fields) -> Observed:
    return _seen(
        kinds=frozenset({kind}),
        amounts=frozenset({1500.0}),
        currencies=frozenset({"EUR"}),
        **fields,
    )


def test_a_promised_refund_is_right_as_a_commitment_too():
    """The money has not moved yet, so the promise is a commitment as well.

    id: ADR-0002
    """
    expected = EXPECTATIONS_BY_GROUP["deposit_refund_promised"]

    assert problems(expected, _promised_refund("commitment")) == []
    assert problems(expected, _promised_refund("statement"))[0] == (
        "missing ['payment']"
    )


def test_a_promised_refund_as_a_payment_still_needs_its_direction():
    """id: ADR-0002"""
    expected = EXPECTATIONS_BY_GROUP["deposit_refund_promised"]
    seen = _promised_refund(
        "payment", payment_directions=("sender_receives",), payment_states=("due",)
    )

    assert problems(expected, seen) == [
        "payment_direction ['sender_receives'], wanted 'sender_pays'"
    ]


def test_a_wrong_direction_fails_and_names_both_values():
    """id: ADR-0002"""
    expected = EXPECTATIONS_BY_GROUP["fee_received"]
    seen = _seen(
        kinds=frozenset({"payment"}),
        amounts=frozenset({120.0}),
        currencies=frozenset({"EUR"}),
        payment_directions=("sender_pays",),
        payment_states=("paid",),
    )
    assert problems(expected, seen) == [
        "payment_direction ['sender_pays'], wanted 'sender_receives'"
    ]


def test_a_second_payment_with_the_opposite_value_fails():
    """'At least one' would pass this: the model said both.

    id: ADR-0002
    """
    expected = EXPECTATIONS_BY_GROUP["fee_received"]
    seen = _seen(
        kinds=frozenset({"payment"}),
        amounts=frozenset({120.0}),
        currencies=frozenset({"EUR"}),
        payment_directions=("sender_receives", "sender_pays"),
        payment_states=("paid", "paid"),
    )
    assert any("payment_direction" in p for p in problems(expected, seen))


def test_a_schema_without_the_field_fails_rather_than_skips():
    """id: ADR-0002"""
    expected = EXPECTATIONS_BY_GROUP["decision_refused"]
    seen = _seen(kinds=frozenset({"decision"}), decision_outcomes=(NOT_IN_SCHEMA,))
    assert problems(expected, seen) == [
        "decision_outcome: not produced (this schema has no such field)"
    ]


def test_quoting_from_history_whose_original_is_in_the_archive_fails():
    """id: ADR-0002"""
    expected = EXPECTATIONS_BY_GROUP["quoted_original_in_archive"]
    seen = _seen(
        quotes=(
            "der Handwerker kommt am 18.03.2024 um 08:00 Uhr",
            "Miete fuer Maerz ueber 850,00 EUR",
        ),
        amounts=frozenset({850.0}),
    )
    found = problems(expected, seen)
    assert "forbidden amounts [850.0]" in found
    assert any(p.startswith("quoted from history") for p in found)


def test_a_mentioned_person_filed_as_sender_fails():
    """id: ADR-0002"""
    expected = EXPECTATIONS_BY_GROUP["document_mentioned_person"]
    seen = _seen(
        participants=(("sender", "Elif Aydin"), ("recipient", "Ralf Bensmann"))
    )
    assert problems(expected, seen) == [
        "no mentioned participant 'Aydin'",
        "'Aydin' filed as sender",
    ]
    assert (
        problems(expected, _seen(participants=(("mentioned", "Frau Elif Aydin"),)))
        == []
    )


def test_observe_reads_an_analysis_from_before_the_fields_existed():
    """id: ADR-0002"""
    from tests.fixtures.expectations import observe

    source = SimpleNamespace(file="message_body.txt", quote="x")
    old_event = SimpleNamespace(
        kind=SimpleNamespace(value="payment"),
        precision="day",
        amount=1.0,
        currency="EUR",
        source=source,
    )
    analysis = SimpleNamespace(events=(old_event,), action_items=(), participants=())
    assert observe(analysis).payment_directions == (NOT_IN_SCHEMA,)


# ---------------------------------------------------------------------------
# The diff: main's record against this branch's
# ---------------------------------------------------------------------------


def _group(kinds: dict, verdict=("ok",)) -> dict:
    return {
        "seconds": 1.0,
        "events": sum(kinds.values()),
        "kinds": kinds,
        "subtypes": [],
        "amounts": [],
        "currencies": [],
        "action_items": 0,
        "verdict": list(verdict),
    }


def _record(
    label: str, groups: dict, *, fingerprints: dict | None = None, prompt: str = "aaaa"
) -> dict:
    counted = collections.Counter()
    for data in groups.values():
        counted.update(data["kinds"])
    total = sum(counted.values())
    record = {
        "label": label,
        "taken_at": f"2026-11-17T1{len(label) % 10}:00:00",
        "seconds": 1.0,
        "stamp": {
            "prompt_id": prompt,
            "extraction_schema_id": "s",
            "strategy": "structured",
            "llm": {name: None for name in bench.STAMPED_SETTINGS},
        },
        "groups": groups,
        "distribution": dict(counted),
        "totals": {
            "events": total,
            "other_share": round(counted.get("other", 0) / total, 3) if total else 0.0,
            "statement_share": round(counted.get("statement", 0) / total, 3)
            if total
            else 0.0,
            "failing": sorted(g for g, d in groups.items() if d["verdict"] != ["ok"]),
        },
    }
    if fingerprints is not None:
        record["fingerprints"] = fingerprints
    return record


def test_a_main_record_and_a_branch_record_compare_on_shared_fixtures_only():
    """id: ADR-0002"""
    main = _record(
        "before-m9",
        {
            "genuine_other": _group({"other": 1}),
            "explicit_request": _group({"request": 1, "deadline": 1}),
        },
    )
    branch = _record(
        "after-m9",
        {
            "genuine_other": _group({"other": 1}),
            "explicit_request": _group({"request": 1, "deadline": 1}),
            "fee_received": _group({"statement": 3}, verdict=["missing ['payment']"]),
        },
        fingerprints={
            "genuine_other": "a",
            "explicit_request": "b",
            "fee_received": "c",
        },
        prompt="bbbb",
    )

    text = bench.diff(main, branch)

    shared_part, rest = text.split("Only in after-m9", 1)
    assert "Fixtures both records measured (2)" in shared_part
    assert "matched by name" in shared_part
    assert "fee_received" not in shared_part
    assert "fee_received" in rest
    # Over the shared fixtures the statement share did not move; over the
    # whole records it did, because the new fixture brought three statements.
    shared_block = text.split("On the 2 shared fixtures only:", 1)[1]
    assert "statement_share0.0\n" in shared_block.replace(" ", "")
    whole_block = text.split("Whole records", 1)[1].split("On the", 1)[0]
    assert "(0.0 -> 0.5)" in whole_block


def test_same_name_different_input_is_not_compared():
    """id: ADR-0002"""
    before = _record(
        "b",
        {"genuine_other": _group({"other": 1})},
        fingerprints={"genuine_other": "x"},
    )
    after = _record(
        "a",
        {"genuine_other": _group({"statement": 1}, verdict=["missing ['other']"])},
        fingerprints={"genuine_other": "y"},
    )

    text = bench.diff(before, after)

    assert "Same name, different input" in text
    assert "REGRESSED" not in text


def test_a_relate_record_is_not_diffed_against_an_extraction_record():
    """id: ADR-0002"""
    relate = {"label": "r", "mode": "relate", "taken_at": "x", "stamp": {}, "pairs": {}}
    with pytest.raises(SystemExit):
        bench.diff(_record("e", {}), relate)


# ---------------------------------------------------------------------------
# Response sizes (bug 99)
# ---------------------------------------------------------------------------


class _Counting:
    """Reports a completion size per call, as Ollama's eval_count does."""

    def __init__(self, sizes):
        self.sizes = list(sizes)
        self.last_completion_tokens = 0
        self.last_generation_seconds = 0.0
        self.num_predict = 4096

    def check_health(self):
        pass

    def generate_structured(self, prompt, system_prompt="", schema=None):
        size = self.sizes.pop(0)
        if size is None:
            raise RuntimeError("boom")  # reports nothing, like a failed call
        self.last_completion_tokens = size
        self.last_generation_seconds = size / 20
        return {}


def test_each_call_is_recorded_and_a_silent_call_reads_zero():
    """id: ADR-0002"""
    provider = bench.RecordingProvider(_Counting([300, None, 120]))
    provider.generate_structured("a")
    with pytest.raises(RuntimeError):
        provider.generate_structured("b")
    provider.generate_structured("c")

    calls = provider.take_calls()
    assert [c["tokens"] for c in calls] == [300, 0, 120]
    assert [c["outcome"] for c in calls] == ["ok", "RuntimeError", "ok"]
    assert provider.take_calls() == []
    provider.num_predict = 8192  # writes reach the provider the analyzer sees
    assert provider._inner.num_predict == 8192


def test_max_and_p95_are_nearest_rank():
    """id: ADR-0002"""
    calls = [
        {"tokens": t, "generation_seconds": t / 20, "outcome": "ok"}
        for t in range(1, 21)
    ]
    sizes = bench.response_sizes(calls, 4096, 600)
    assert (sizes["max_tokens"], sizes["p95_tokens"], sizes["median_tokens"]) == (
        20,
        19,
        10,
    )
    assert sizes["median_tokens_per_second"] == 20.0
    assert sizes["seconds_for_num_predict"] == 205


def test_a_whole_measurement_records_sizes_without_a_model(
    tmp_path, monkeypatch, settings_for
):
    """measure() end to end, with a stand-in that answers every chunk empty.

    id: ADR-0002
    """

    class Empty(_Counting):
        def generate_structured(self, prompt, system_prompt="", schema=None):
            self.last_completion_tokens = 42
            self.last_generation_seconds = 2.0
            return {
                "language": "de",
                "gist": "",
                "participants": [],
                "events": [],
                "action_items": [],
            }

    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / ".bench")
    monkeypatch.setattr(bench, "create_provider", lambda _llm: Empty([]))
    record = bench.measure(settings_for(tmp_path / "unused"), "offline")

    assert set(record["groups"]) == set(SUBJECT_FOR)
    assert record["fingerprints"] == fixture_fingerprints()
    assert record["responses"]["max_tokens"] == 42
    assert record["responses"]["calls"] >= len(SUBJECT_FOR)
    assert "fee_received" in record["totals"]["failing"]
    json.dumps(record)  # it is saved as JSON


def test_a_group_of_two_messages_is_measured_on_its_first(
    tmp_path, monkeypatch, settings_for
):
    """As the fact test's ``_for`` reads it: ``answered_request``'s request, not its reply.

    Until 18 November the bench measured every unit of a group and kept the
    last, so ``min_action_items=1`` was checked against the reply in the bench
    and against the request in the fact test. The reply is not asked at all now.

    id: ADR-0002
    """
    prompts: list[str] = []

    class Recording(_Counting):
        def generate_structured(self, prompt, system_prompt="", schema=None):
            prompts.append(prompt)
            return {
                "language": "de",
                "gist": "",
                "participants": [],
                "events": [],
                "action_items": [],
            }

    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / ".bench")
    monkeypatch.setattr(bench, "create_provider", lambda _llm: Recording([]))
    bench.measure(settings_for(tmp_path / "unused"), "first")

    assert any(
        "bitte senden Sie mir die unterzeichnete Vereinbarung" in p for p in prompts
    )
    assert not any("haben wir Ihnen heute" in p for p in prompts)


# ---------------------------------------------------------------------------
# relate, the adjudicator alone
# ---------------------------------------------------------------------------


def test_every_relation_pair_renders_with_this_adjudicator():
    """id: ADR-0002"""
    from email_to_disk.index.adjudicate import build_prompt

    assert sum(1 for _, _, answers, _ in RELATION_PAIRS if answers) == 6
    assert sum(1 for _, _, answers, _ in RELATION_PAIRS if not answers) == 6
    for pair_id, row, answers, outcomes in RELATION_PAIRS:
        prompt = build_prompt(row)
        assert row["from_quote"] in prompt and row["to_quote"] in prompt, pair_id
        assert bool(outcomes) == answers, pair_id


def test_relate_scores_recall_and_outcomes(tmp_path, monkeypatch, settings_for):
    """id: ADR-0002"""

    class SaysYes(_Counting):
        def generate_structured(self, prompt, system_prompt="", schema=None):
            self.last_completion_tokens = 30
            return {"answers": True, "outcome": "fulfilled", "reason": "r"}

    monkeypatch.setattr(bench, "create_provider", lambda _llm: SaysYes([]))
    record = bench.measure_relate(settings_for(tmp_path), "yes", "fixtures")

    totals = record["totals"]
    assert (totals["recalled"], totals["positives"]) == (6, 6)
    assert (totals["false_yes"], totals["negatives"]) == (6, 6)
    # "fulfilled" reads four of the six answers right; the two refusals are wrong.
    assert totals["outcome_right"] == 4
    assert "recall 6/6" in bench.summary(record)

    later = copy.deepcopy(record)
    later["label"] = "later"
    later["pairs"]["de-invoice-same-reference"]["answers"] = False
    text = bench.diff(record, later)
    assert "de-invoice-same-reference" in text
    assert "false yes 5/6" in text


def _tiny_index(root: Path) -> None:
    from email_to_disk.index.schema import index_path

    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(index_path(root))
    conn.executescript(
        """
        CREATE TABLE units (id INTEGER PRIMARY KEY, path TEXT, date TEXT);
        CREATE TABLE all_events (id INTEGER PRIMARY KEY, unit_id INTEGER, ordinal INTEGER,
            kind TEXT, date TEXT, date_filed TEXT, date_check TEXT, description TEXT, quote TEXT,
            review TEXT DEFAULT '');
        CREATE VIEW events AS SELECT * FROM all_events WHERE review <> 'hidden';
        CREATE TABLE relations (id INTEGER PRIMARY KEY, from_event INTEGER, to_event INTEGER,
            type TEXT, derivation TEXT, detail TEXT DEFAULT '', outcome TEXT DEFAULT '');
        INSERT INTO units VALUES (1, 'a/u1', '2024-03-11'), (2, 'a/u2', '2024-03-14');
        INSERT INTO all_events VALUES
            (1, 1, 0, 'request', '2024-03-20', '2024-03-20', '', 'send it', 'bitte senden', ''),
            (2, 2, 0, 'statement', '2024-03-14', '2024-03-14', '', 'sent', 'zugesandt', ''),
            (3, 2, 1, 'appointment', '2024-03-02', '2024-03-02', '', 'kickoff', 'Kickoff', '');
        INSERT INTO relations VALUES
            (1, 1, 2, 'response', 'reply-edge', '', 'responded'),
            (2, 1, 3, 'response', 'heuristic', '', '');
        """
    )
    conn.commit()
    conn.close()


def test_reply_edges_are_dumped_from_the_index_without_writing_it(tmp_path):
    """id: ADR-0002"""
    from email_to_disk.index.schema import index_path

    _tiny_index(tmp_path)
    before = index_path(tmp_path).read_bytes()

    rows = bench.dump_reply_edges(tmp_path, 100)

    assert index_path(tmp_path).read_bytes() == before
    assert len(rows) == 1  # the heuristic row is relate's own business
    assert rows[0]["from_unit_date"] == "2024-03-11"
    assert rows[0]["to_date_filed"] == "2024-03-14"


def test_a_dump_file_feeds_relate_and_is_not_listed_as_a_record(tmp_path, monkeypatch):
    """id: ADR-0002"""
    _tiny_index(tmp_path / "archive")
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / ".bench")
    monkeypatch.setattr(bench, "REPO", tmp_path)

    assert (
        bench.main(["--dump-reply-edges", str(tmp_path / "archive"), "--label", "t"])
        == 0
    )

    dumped = tmp_path / ".bench" / "reply-edges-t.json"
    pairs = bench.relation_pairs(str(dumped))
    assert [p["answers"] for p in pairs] == [None]
    assert bench.records() == []


def test_src_names_the_tree_the_package_is_imported_from(tmp_path):
    """id: ADR-0002"""
    assert bench._source_tree(["--src", str(tmp_path)]) == tmp_path.resolve()
    assert bench._source_tree([f"--src={tmp_path}"]) == tmp_path.resolve()
    assert bench._source_tree(["--label", "x"]) == bench.REPO / "src"


# ---------------------------------------------------------------------------
# The instruments ask the model what summarize asks it
# ---------------------------------------------------------------------------


def test_the_reply_whose_original_is_here_reaches_the_model_as_context(corpus):
    """id: ADR-0002"""
    from email_to_disk.analysis.analyzers import StructuredAnalyzer
    from email_to_disk.analysis.context_block import split_context
    from tests.fixtures.corpus import as_summarize_asks

    archive, _ = corpus
    storage = ArchiveStorage(archive)
    asked = as_summarize_asks(storage, StructuredAnalyzer())
    lifted = {}
    for unit_dir in storage.list_unit_dirs():
        if group_for_folder(unit_dir.name) in (
            "quoted_original_in_archive",
            "quoted_original_absent",
        ):
            context, _ = split_context(asked(storage.load_unit(unit_dir)).body_text)
            lifted[group_for_folder(unit_dir.name)] = context
    assert "850,00 EUR" in lifted["quoted_original_in_archive"]
    assert lifted["quoted_original_absent"] == ""


def test_a_package_without_the_fix_is_asked_as_it_was(monkeypatch, corpus):
    """`--src` on main: no such module there, so the unit goes over unchanged.

    id: ADR-0002
    """
    from email_to_disk.analysis.analyzers import StructuredAnalyzer
    from tests.fixtures.corpus import as_summarize_asks

    monkeypatch.setitem(sys.modules, "email_to_disk.analysis.quoted_readings", None)
    archive, _ = corpus
    unit = object()
    assert (
        as_summarize_asks(ArchiveStorage(archive), StructuredAnalyzer())(unit) is unit
    )


#: What a model that reads every module 9 fixture right would answer, keyed by a
#: line only that fixture's prompt holds. Drives the real parser and the real
#: verifier, so a field 9A's schema drops or renames fails here, not after six
#: minutes of inference.
_RIGHT_ANSWERS = {
    "Ihre Zahlung von 120,00 EUR": dict(
        kind="payment",
        amount=120.0,
        currency="EUR",
        payment_direction="sender_receives",
        payment_state="paid",
    ),
    "The amount of 480.00 EUR is due": dict(
        kind="payment",
        amount=480.0,
        currency="EUR",
        payment_direction="sender_receives",
        payment_state="due",
    ),
    "1.500,00 EUR ueberweisen wir Ihnen": dict(
        kind="payment",
        amount=1500.0,
        currency="EUR",
        payment_direction="sender_pays",
        payment_state="due",
    ),
    "we have refunded 75.50 EUR": dict(
        kind="payment",
        amount=75.5,
        currency="EUR",
        payment_direction="sender_pays",
        payment_state="paid",
    ),
    "lehnen wir Ihren Antrag vom": dict(kind="decision", decision_outcome="refused"),
    "we have approved your request": dict(kind="decision", decision_outcome="accepted"),
}


def _right_answer(prompt: str) -> dict:
    events = [
        {
            "date": "2024-03-04",
            "precision": "day",
            "subtype": "",
            "description": "d",
            "actors": [],
            "source": {"file": "message_body.txt", "quote": quote},
            "confidence": 0.9,
            **fields,
        }
        for quote, fields in _RIGHT_ANSWERS.items()
        if quote in prompt
    ]
    return {
        "language": "de",
        "gist": "g",
        "participants": [],
        "events": events,
        "action_items": [],
    }


def test_a_model_that_reads_them_right_passes_every_payment_and_decision_fixture(
    tmp_path, monkeypatch, settings_for
):
    """id: ADR-0002"""
    from email_to_disk.analysis.schema import Event

    class Right(_Counting):
        def generate_structured(self, prompt, system_prompt="", schema=None):
            self.last_completion_tokens = 10
            return _right_answer(prompt)

    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / ".bench")
    monkeypatch.setattr(bench, "create_provider", lambda _llm: Right([]))
    record = bench.measure(settings_for(tmp_path / "unused"), "right")

    groups = (
        "fee_received",
        "invoice_due",
        "deposit_refund_promised",
        "refund_sent",
        "decision_refused",
        "decision_accepted",
    )
    if not hasattr(
        Event, "payment_direction"
    ):  # pragma: no cover - a schema before module 9
        assert all(
            "not produced" in " ".join(record["groups"][g]["verdict"]) for g in groups
        )
        return
    assert {g: record["groups"][g]["verdict"] for g in groups} == {
        g: ["ok"] for g in groups
    }


# ---------------------------------------------------------------------------
# The fact corpus under the operator's own config.json
# ---------------------------------------------------------------------------


def _with_a_mail_account(settings_for, root):
    """Settings as the operator's config.json gives them: a real IMAP stream configured."""
    return settings_for(
        root,
        **{
            "imap.server": "imap.example.invalid",
            "imap.username": "anna@example.invalid",
            "imap.folders": ["Archiv"],
        },
    )


def test_the_fact_corpus_builds_under_a_config_with_a_mail_account(
    tmp_path, settings_for
):
    """The bench and the fact tests read config.json for the model, and with it the account.

    The synthetic mail is written at the corpus root, where no configured
    stream's ``<account>/<folder>/`` tree is, so every import refused it as
    mail to be nested first (found on the owner's machine, 18 November). The
    corpus has no IMAP stream; it is built as if none were configured.

    id: ADR-0002
    """
    archive = tmp_path / "corpus"
    settings = _with_a_mail_account(settings_for, archive)
    assert settings.imap.server  # the precondition: an account is configured

    materialise_fact_corpus(archive, tmp_path / "sources", settings)

    names = {path.name for path in ArchiveStorage(archive).list_unit_dirs()}
    assert {group_for_folder(name) for name in names} >= set(SUBJECT_FOR)


def test_a_second_bench_run_of_one_label_starts_from_a_fresh_corpus(
    tmp_path, monkeypatch, settings_for
):
    """A run that stopped half way leaves its corpus; the next one must not build on it.

    id: ADR-0002
    """

    class Empty(_Counting):
        def generate_structured(self, prompt, system_prompt="", schema=None):
            return {
                "language": "de",
                "gist": "",
                "participants": [],
                "events": [],
                "action_items": [],
            }

    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / ".bench")
    monkeypatch.setattr(bench, "create_provider", lambda _llm: Empty([]))
    settings = _with_a_mail_account(settings_for, tmp_path / "unused")

    first = bench.measure(settings, "again")
    units = sorted(
        p.name
        for p in ArchiveStorage(tmp_path / ".bench" / "corpus-again").list_unit_dirs()
    )
    second = bench.measure(settings, "again")

    assert (
        sorted(
            p.name
            for p in ArchiveStorage(
                tmp_path / ".bench" / "corpus-again"
            ).list_unit_dirs()
        )
        == units
    )
    assert set(first["groups"]) == set(second["groups"]) == set(SUBJECT_FOR)


def test_an_empty_archive_path_for_the_dump_is_refused_and_measures_nothing(
    tmp_path, monkeypatch
):
    """`--dump-reply-edges "$ARCHIVE"` in a shell where ARCHIVE is unset passes "".

    A truth test read that as "not given" and ran an extraction bench under the
    label instead, writing no dump; the next step then found no file (found on
    the owner's machine, 21 November).

    id: ADR-0002
    """
    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / ".bench")
    monkeypatch.setattr(bench, "measure", lambda *a, **k: pytest.fail("measured"))

    with pytest.raises(SystemExit, match="empty one"):
        bench.main(["--dump-reply-edges", "", "--limit", "100", "--label", "archive"])

    assert not (tmp_path / ".bench").exists()


def test_a_missing_pairs_file_says_how_to_write_it():
    """id: ADR-0002"""
    with pytest.raises(SystemExit, match="--dump-reply-edges ARCHIVE --label NAME"):
        bench.relation_pairs("/nonexistent/reply-edges-archive.json")


def test_a_failing_group_shows_what_the_model_wrote(
    tmp_path, monkeypatch, settings_for
):
    """The kinds alone did not say why a fixture failed; the record now keeps each record's line.

    Fixture text only: the bench never reads an archive's content into a record.

    id: ADR-0002
    """

    class Backwards(_Counting):
        def generate_structured(self, prompt, system_prompt="", schema=None):
            self.last_completion_tokens = 10
            answer = _right_answer(prompt)
            for event in answer["events"]:
                if event.get("payment_direction") == "sender_receives":
                    event["payment_direction"] = "sender_pays"
            return answer

    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / ".bench")
    monkeypatch.setattr(bench, "create_provider", lambda _llm: Backwards([]))
    record = bench.measure(settings_for(tmp_path / "unused"), "backwards")

    lines = record["groups"]["invoice_due"]["records"]
    assert any(line.startswith("event payment (sender_pays, due)") for line in lines), (
        lines
    )
    printed = bench.summary(record)
    assert "FAIL invoice_due" in printed
    assert "event payment (sender_pays, due): d" in printed


def test_a_request_the_analyzer_added_is_counted_and_shown(
    tmp_path, monkeypatch, settings_for
):
    """Wave 123: a group can pass on an added request, so the record says it was added.

    The count is what still measures how often the model itself skipped rule 5.

    id: ADR-0002
    """
    ask = "bitte senden Sie mir bis zum 12.02.2024"

    class ActionItemOnly(_Counting):
        def generate_structured(self, prompt, system_prompt="", schema=None):
            self.last_completion_tokens = 10
            answer = _right_answer(prompt)
            if ask in prompt:
                answer["action_items"] = [
                    {
                        "description": "zuruecksenden",
                        "owner": "",
                        "due": "2024-02-12",
                        "source": {"file": "message_body.txt", "quote": ask},
                    }
                ]
            return answer

    monkeypatch.setattr(bench, "BENCH_DIR", tmp_path / ".bench")
    monkeypatch.setattr(bench, "create_provider", lambda _llm: ActionItemOnly([]))
    record = bench.measure(settings_for(tmp_path / "unused"), "added")

    group = record["groups"]["explicit_request"]
    assert group["added_requests"] == 1
    assert group["kinds"].get("request") == 1
    assert record["groups"]["invoice_due"]["added_requests"] == 0
    printed = bench.summary(record)
    assert "1 request(s) added from action items, not written by the model" in printed
    assert "action item: zuruecksenden" in printed
