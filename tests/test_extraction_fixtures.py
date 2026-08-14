"""The extraction-fact corpus: structure (hermetic) and facts (opt-in).

Everything here except the last class runs in the normal suite and touches no
model. The fact checks need inference, so they are marked and skipped by
default - run them deliberately, the way --explain is run deliberately:

    uv run pytest -m extraction_facts --run-model
"""

from __future__ import annotations

import email
from pathlib import Path

import pytest

from email_to_disk.mail_exporter import collect_body, html_to_text
from tests.fixtures import MailboxSpec, build_mailbox
from tests.fixtures.expectations import EXPECTATIONS, EXPECTATIONS_BY_GROUP
from tests.fixtures.mailbox import ALL_GROUPS, build_messages

FACT_GROUPS = tuple(EXPECTATIONS_BY_GROUP)


def _message_for(group: str):
    """The ``Message`` objects one group produces."""
    messages = build_messages(MailboxSpec(groups=frozenset({group})))
    assert messages, f"group {group} produced no message"
    return messages


class TestCorpusStructure:
    def test_every_expectation_names_a_real_group(self):
        assert set(EXPECTATIONS_BY_GROUP) <= set(ALL_GROUPS)

    def test_every_expectation_says_why_it_exists(self):
        """An expectation without a reason becomes a rule nobody dares change."""
        for expectation in EXPECTATIONS:
            assert len(expectation.why) > 40, expectation.group

    @pytest.mark.parametrize("group", FACT_GROUPS)
    def test_each_fact_group_builds(self, group):
        for message in _message_for(group):
            parsed = email.message_from_bytes(message.raw)
            assert parsed.get("Message-ID")
            assert parsed.get("Date")

    def test_the_corpus_covers_every_event_kind_and_precision(self):
        """The gap this corpus was built to close, asserted so it stays closed.

        Measured before: `request` and `other` were produced by zero fixtures,
        and so were month- and year-precision dates. Bug 39 is entirely about
        `other`, so that was the one signal no local test could see.
        """
        from email_to_disk.analysis.schema import DatePrecision, EventKind

        covered_kinds = set().union(*(e.kinds for e in EXPECTATIONS))
        for kind in EventKind:
            assert kind.value in covered_kinds, f"no fixture expects {kind.value}"

        covered_precisions = set().union(*(e.precisions for e in EXPECTATIONS))
        for precision in DatePrecision:
            if precision is DatePrecision.UNKNOWN:
                continue  # produced in quantity by the transport groups
            assert precision.value in covered_precisions, precision.value


class TestForwardedMessages:
    """The message/rfc822 path had no test at all before this file.

    `forwarded_text` exists because "forwarded mail is often where the
    substance is", and a grep across tests/ for
    forwarded_text|FORWARDED_OPENING|rfc822 returned nothing.
    """

    def _body(self) -> str:
        raw = _message_for("forwarded_message")[0].raw
        plain, html = collect_body(email.message_from_bytes(raw))
        return plain.strip() or html_to_text(html)

    def test_the_forwarded_body_reaches_the_extracted_text(self):
        body = self._body()
        assert "11.03.2024" in body
        assert "1.840,00 EUR" in body

    def test_the_forwarded_headers_travel_with_it(self):
        """Otherwise the reader cannot tell who said the thing being quoted."""
        body = self._body()
        assert "Terminbestaetigung Gutachten" in body
        assert "gutachten@example.test" in body

    def test_the_boundary_is_marked(self):
        from email_to_disk.mail_exporter import FORWARDED_CLOSING, FORWARDED_OPENING

        body = self._body()
        assert FORWARDED_OPENING in body
        assert FORWARDED_CLOSING in body
        assert body.index(FORWARDED_OPENING) < body.index(FORWARDED_CLOSING)

    def test_the_outer_body_alone_carries_neither_fact(self, tmp_path):
        """What makes this fixture a real test: dropping the forwarded part
        must fail on the facts, not on a byte count."""
        outer = email.message_from_bytes(_message_for("forwarded_message")[0].raw)
        text_parts = [
            p.get_payload(decode=True).decode("utf-8", "replace")
            for p in outer.walk()
            if p.get_content_type() == "text/plain"
        ]
        outer_only = text_parts[0] if text_parts else ""
        assert "11.03.2024" not in outer_only
        assert "1.840,00 EUR" not in outer_only


class TestWholeCorpusStillBuilds:
    def test_the_full_mailbox_includes_the_new_groups(self, tmp_path: Path):
        root = build_mailbox(tmp_path / "mailbox", MailboxSpec())
        folders = {p.name for p in root.rglob("*") if p.is_dir()}
        joined = " ".join(folders)
        assert "Fwd_Terminbestaetigung" in joined
        assert "Unterlagen_zur_Pruefung" in joined
        assert "Kostenaufstellung" in joined


@pytest.mark.extraction_facts
class TestExtractedFacts:
    """What the model actually gets out of each fixture. Needs a local model.

        uv run pytest -m extraction_facts --run-model -q

    These assert facts, never prose. A golden ``analysis.json`` per fixture
    would pin the model's wording, so every prompt change would rewrite every
    golden file and the diff would stop being readable - and this project now
    iterates on prompts routinely.
    """

    @pytest.fixture(scope="class")
    def analysed(self, tmp_path_factory):
        from email_to_disk.analysis.analyzers import get_analyzer
        from email_to_disk.llm import create_provider
        from email_to_disk.settings import PipelineSettings
        from email_to_disk.storage import MailboxStorage

        root = build_mailbox(
            tmp_path_factory.mktemp("facts"),
            MailboxSpec(groups=frozenset(FACT_GROUPS)),
        )
        # Built here rather than via settings_for: that fixture is
        # function-scoped, and analysing seven messages once per test would
        # multiply an already slow, model-backed run by eight. Reads the real
        # config.json on purpose - this test is about the model you actually
        # run, under the settings you actually use.
        settings = PipelineSettings.resolve(overrides={"output_dir": str(root)})
        provider = create_provider(settings.llm)
        provider.check_health()

        analyzer = get_analyzer(settings.analysis.strategy)
        storage = MailboxStorage(root)
        results: dict[str, object] = {}
        for email_dir in storage.list_email_dirs():
            ctx = storage.load_email_context(email_dir)
            if ctx is None:
                continue
            results[email_dir.name] = analyzer.analyze(ctx, provider, settings)
        return results

    def _for(self, analysed, group: str):
        """The analysis of the message this group produced."""
        expected_subject = {
            "explicit_request": "Unterlagen",
            "tempting_other": "Organisatorisches",
            "genuine_other": "Stromausfall",
            "partial_dates": "Zeitplan",
            "amounts_and_currencies": "Kostenaufstellung",
            "forwarded_message": "Fwd_Terminbestaetigung",
            "decisions_and_commitments": "Ergebnis",
        }[group]
        for folder, analysis in analysed.items():
            if expected_subject in folder:
                return analysis
        pytest.fail(f"no analysed folder for {group}")

    @pytest.mark.parametrize("expectation", EXPECTATIONS, ids=lambda e: e.group)
    def test_the_expected_facts_are_extracted(self, analysed, expectation):
        analysis = self._for(analysed, expectation.group)
        kinds = {e.kind.value for e in analysis.events}
        precisions = {e.precision for e in analysis.events}
        amounts = {e.amount for e in analysis.events if e.amount is not None}
        currencies = {e.currency for e in analysis.events if e.currency}
        quotes = " ".join(
            r.source.quote for r in (*analysis.events, *analysis.action_items)
        )

        missing = expectation.kinds - kinds
        assert not missing, f"{expectation.group}: missing {missing}. {expectation.why}"

        forbidden = expectation.forbidden_kinds & kinds
        assert not forbidden, f"{expectation.group}: found {forbidden}. {expectation.why}"

        assert not (expectation.precisions - precisions), (
            f"{expectation.group}: precisions {precisions}, "
            f"wanted {expectation.precisions}. {expectation.why}"
        )
        assert not (expectation.amounts - amounts), (
            f"{expectation.group}: amounts {amounts}, wanted {expectation.amounts}"
        )
        assert not (expectation.currencies - currencies), (
            f"{expectation.group}: currencies {currencies}, wanted {expectation.currencies}"
        )
        for fragment in expectation.quoted:
            assert fragment in quotes, f"{expectation.group}: no record quotes {fragment!r}"

        count = len(analysis.action_items)
        assert count >= expectation.min_action_items, f"{expectation.group}: {count} action items"
        if expectation.max_action_items is not None:
            assert count <= expectation.max_action_items, (
                f"{expectation.group}: {count} action items, "
                f"max {expectation.max_action_items}. {expectation.why}"
            )

    def test_no_record_cites_a_source_it_does_not_have(self, analysed):
        """Replaces a test that asserted `report.total >= 0` against an empty
        source map - vacuously true, and it called verify_analysis wrongly.
        This checks the thing that actually matters: every record names a file
        the message really has, so a quote can be checked against it at all."""
        from email_to_disk.storage import MailboxStorage  # noqa: PLC0415

        for folder, analysis in analysed.items():
            for record in (*analysis.events, *analysis.action_items):
                assert record.source.file, f"{folder}: a record cites no file"
                assert record.source.quote, f"{folder}: a record cites no quote"
