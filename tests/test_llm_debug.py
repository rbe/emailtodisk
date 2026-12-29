"""Tests for `llm.debug_payloads`.

Written because a captured payload could not say which of three callers sent
it, and answering that took a mock harness and a table. The first test is the
one that matters most, though: a debug flag whose output lands in a terminal
scrollback or a redirected log must not carry message bodies.
"""

from __future__ import annotations

import pytest

from email_to_disk.llm.debug import describe_payload
from tests.fixtures.ai_service import answer, provider_with


def test_message_content_is_never_printed():
    """This pipeline processes sensitive correspondence. A body reaching a log
    because someone wanted to know which code path ran is not a trade to make.

    id: ADR-0011
    """
    secret = "Betreff: Kündigung. Sehr geehrte Frau Petersen, hiermit..."
    line = describe_payload(
        "generate",
        {
            "model": "m",
            "messages": [{"role": "user", "content": secret}],
            "max_tokens": 10,
        },
    )
    assert secret not in line
    assert "Petersen" not in line
    assert f"user:{len(secret)}" in line, "the size should still be reported"


def test_a_bare_prompt_field_is_also_reduced():
    """id: ADR-0011"""
    line = describe_payload("generate", {"prompt": "x" * 900, "system": "y" * 40})
    assert "x" * 20 not in line
    assert "900 chars" in line and "40 chars" in line


def test_the_schema_body_is_not_dumped():
    """It is large, it never changes, and its presence is the fact of interest.

    id: ADR-0011
    """
    line = describe_payload(
        "g",
        {
            "response_format": {
                "type": "json_schema",
                "json_schema": {"schema": {"k": "v"}},
            }
        },
    )
    assert "response_format=json_schema" in line
    assert '"k"' not in line and "'k'" not in line


def test_the_caller_is_named():
    """id: ADR-0011"""
    line = describe_payload("generate_structured[2/3 json_object]", {"model": "m"})
    assert "generate_structured[2/3 json_object]" in line


@pytest.mark.parametrize(
    "call,expected",
    [
        (lambda p: p.generate("u"), "generate"),
        (
            lambda p: p.generate_structured("u", schema={"type": "object"}),
            "generate_structured[1/3 json_schema]",
        ),
        (lambda p: p.generate_explained("u"), "generate_explained"),
        (lambda p: p.check_health(), "check_health"),
    ],
)
def test_the_line_names_the_path_that_sent_the_request(call, expected, capsys):
    """id: ADR-0011"""
    call(provider_with(answer('{"a": 1}'), debug_payloads=True))

    assert f"→ {expected}:" in capsys.readouterr().out


def test_nothing_is_printed_when_the_flag_is_off(capsys):
    """id: ADR-0011"""
    provider_with(answer("ok")).generate("u")

    assert capsys.readouterr().out == ""


def test_an_absent_field_is_visible_by_its_absence(capsys):
    """The line shows that generate_explained sends no response_format.

    id: ADR-0011
    """
    provider_with(answer("ok"), debug_payloads=True).generate_explained("u")

    line = capsys.readouterr().out
    assert "generate_explained" in line
    assert "response_format" not in line
