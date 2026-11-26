"""Can tier 3 recognise an answer it is *known* to be looking at?

The question this exists for: `relate` confirmed **none** of 260 real candidate
pairs, and three explanations for that were tested and eliminated - the "unsure"
wording, edges pointing backwards in time, and the assumption that a
reply-derived pair is ground truth (it is not: the edge is a header fact, the
pairing is a kind rule). What was left is a fork nothing in the corpus could
settle:

- the machinery cannot see an answer in pipeline-shaped records, or
- this archive simply holds few pairs that stand in an answer relation.

Only a case with a *known* correct verdict tells those apart, which is
[feature 23](../docs/features/23-fixtures-covering-every-fact.md)'s argument one
layer up. `answered_request` is that case: an explicit request, and a reply that
names the same document and says it has been sent.

Marked `relation_facts` and skipped unless ``--run-model`` is passed, for the
same reason the extraction fact tests are: the hermetic suite runs in seconds
and must keep doing so.
"""

from __future__ import annotations

import sqlite3

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.analyzers import get_analyzer
from email_to_disk.index.adjudicate import (
    ADJUDICATION_SCHEMA,
    build_prompt,
    candidates,
)
from email_to_disk.index.build import build_index
from email_to_disk.index.schema import index_path
from email_to_disk.llm import create_provider
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive.storage import ArchiveStorage
from tests.fixtures.mailbox import build_answered_thread


@pytest.fixture(scope="module")
def answered_thread(tmp_path_factory):
    """The fixture pair, analysed by the real model and indexed."""
    # Between two people, each unit with its export metadata (wave 124): the
    # pinned `answered_request` group shares one sender and has no unit date,
    # so the index rightly paired nothing in it. `tests/test_answered_thread.py`
    # pins both without a model.
    root = build_answered_thread(tmp_path_factory.mktemp("relations") / "mailbox")
    settings = PipelineSettings.resolve(
        config_file="config.json", env={}, overrides={"output_dir": str(root)}
    )
    provider = create_provider(settings.llm)
    analyzer = get_analyzer(settings.analysis.strategy)
    storage = ArchiveStorage(root)
    for unit_dir in storage.list_unit_dirs():
        ctx = storage.load_unit(unit_dir)
        if ctx is not None:
            store.save(unit_dir, analyzer.analyze(ctx, provider, settings))
    build_index(storage)
    return root, settings, provider


@pytest.mark.relation_facts
def test_the_request_and_its_answer_are_both_extracted(answered_thread):
    """id: ADR-0002"""
    root, _settings, _provider = answered_thread
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    try:
        kinds = {r["kind"] for r in conn.execute("SELECT kind FROM events")}
    finally:
        conn.close()

    # Nothing below can be judged if the two records are not there to pair.
    # Which kind the request carries is not this fixture's business: "bitte
    # senden Sie ... bis zum 20.03." is honestly both a request and a deadline,
    # and both create the expectation an answer would discharge.
    assert kinds & {"request", "deadline"}
    # The reply reports the document sent. By the vocabulary that is an
    # occurrence reported for the record, `other`, or a `statement`; this test
    # wanted a commitment, decision or payment until wave 123, which the
    # vocabulary never prescribed for such a sentence, and failed on both arms
    # of module 9's measurement for that reason. Since wave 123 an `other` or
    # `statement` in a reply is put to `relate` as the request's candidate.
    assert kinds & {"commitment", "decision", "payment", "other", "statement"}


@pytest.mark.relation_facts
def test_a_pair_is_produced_for_the_request(answered_thread):
    """id: ADR-0002"""
    root, _settings, _provider = answered_thread
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    try:
        rows = list(
            conn.execute(
                """
                SELECT fe.kind AS from_kind, te.kind AS to_kind, r.derivation AS derivation
                FROM relations r
                JOIN events fe ON fe.id = r.from_event
                JOIN events te ON te.id = r.to_event
                """
            )
        )
    finally:
        conn.close()

    assert rows, "no relation was produced for a request answered in its own reply"
    assert any(r["from_kind"] in {"request", "deadline"} for r in rows)


@pytest.mark.relation_facts
def test_tier_three_confirms_an_answer_it_is_known_to_be_looking_at(answered_thread):
    """The fork this fixture exists to settle.

    A rejection here says the adjudicator cannot recognise an answer in records
    of the shape this pipeline produces - a description and one quote - and that
    tier 3 should be retired rather than tuned. A confirmation says the
    machinery works and the 260 real rejections were about the candidates.

    id: ADR-0002
    """
    root, settings, provider = answered_thread
    conn = sqlite3.connect(index_path(root))
    try:
        pairs = candidates(conn)
        reply_pairs = list(
            conn.execute(
                """
                SELECT fu.path AS from_path, fu.date AS from_unit_date,
                       fe.ordinal AS from_ordinal, fe.kind AS from_kind,
                       fe.date AS from_date, fe.date_filed AS from_date_filed,
                       fe.date_check AS from_date_check, fe.description AS from_description,
                       fe.quote AS from_quote,
                       tu.path AS to_path, te.ordinal AS to_ordinal, te.kind AS to_kind,
                       te.date AS to_date, te.date_filed AS to_date_filed,
                       te.date_check AS to_date_check, te.description AS to_description,
                       te.quote AS to_quote
                FROM relations r
                JOIN events fe ON fe.id = r.from_event
                JOIN events te ON te.id = r.to_event
                JOIN units fu ON fu.id = fe.unit_id
                JOIN units tu ON tu.id = te.unit_id
                WHERE fe.kind IN ('request', 'deadline')
                """
            )
        )
    finally:
        conn.close()

    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in reply_pairs] or [dict(r) for r in pairs]
    finally:
        conn.close()
    assert rows, "nothing to adjudicate"

    answers = [
        provider.generate_structured(build_prompt(row), schema=ADJUDICATION_SCHEMA)
        for row in rows
    ]
    verdicts = [a.get("answers") for a in answers]

    assert any(v is True for v in verdicts), (
        "tier 3 rejected an answer relation built to be unambiguous: the reply "
        "names the same document and says it has been sent"
    )
    # Wave 114 made `outcome` required. A yes without a usable one is stored as
    # "" and read from the kind instead, so it is not wrong - but it is the
    # field costing something, which is what module 9 measures.
    from email_to_disk.index.relations import OUTCOMES

    yeses = [a for a in answers if a.get("answers") is True]
    assert all(a.get("outcome") in OUTCOMES for a in yeses), (
        f"a confirmed answer without an outcome: {[a.get('outcome') for a in yeses]}"
    )
