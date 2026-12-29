"""The parts under the provider: which address is this machine, what a cut-off
answer reports, and which JSON counts as an extraction. The provider itself is in
``test_service_provider.py``.
"""

import json

import pytest

from email_to_disk.llm.completion import (
    TRUNCATION_SNIPPET_LIMIT,
    Completion,
    clip_truncation_text,
    payload_field_lengths,
    token_usage_fields,
    truncated_payload_report,
)
from email_to_disk.llm.transport import is_loopback_host


class TestIsLoopbackHost:
    @pytest.mark.parametrize(
        "host",
        [
            "http://localhost:11434",
            "http://127.0.0.1:11434",
            "127.0.0.1",
            "localhost",
            "http://[::1]:11434",
        ],
    )
    def test_loopback_hosts_are_recognised(self, host):
        """id: ADR-0011"""
        assert is_loopback_host(host) is True

    @pytest.mark.parametrize(
        "host",
        [
            "http://example.com:11434",
            "http://192.168.1.50:11434",
            "http://ollama.internal.company.com",
            "",
        ],
    )
    def test_non_loopback_hosts_are_rejected(self, host):
        """id: ADR-0011"""
        assert is_loopback_host(host) is False


def test_malformed_bracketed_host_is_refused_not_raised():
    """Bug 15: urlparse raises on "http://[::1", and that ValueError escaped
    the privacy gate as a raw urllib traceback - from the one component whose
    job is to answer a yes/no question and explain a "no". Unparseable must
    read as "not loopback", so the gate keeps failing closed.

    id: ADR-0011
    """
    assert is_loopback_host("http://[::1") is False
    assert is_loopback_host("[[[[") is False
    assert is_loopback_host("http://[") is False


def test_valid_bracketed_ipv6_loopback_still_recognised():
    # The fix must not turn a legitimate IPv6 loopback into a refusal.
    """id: ADR-0011"""
    assert is_loopback_host("http://[::1]:11434") is True
    assert is_loopback_host("[::1]") is True
    assert is_loopback_host("localhost") is True
    assert is_loopback_host("127.0.0.1") is True
    assert is_loopback_host("example.com") is False


def test_a_short_truncated_payload_is_shown_in_full():
    """id: ADR-0011"""
    text = '{"gist": "' + ("x" * 900)
    assert clip_truncation_text(text) == text
    report = truncated_payload_report(
        Completion(text=text, thinking="", done_reason="length", eval_count=8192)
    )
    assert text in report
    assert "0 characters of reasoning" in report
    assert f"{8192 / len(text):.1f} tokens/char" in report


def test_truncation_report_names_unread_keys_without_printing_them():
    """id: ADR-0011"""
    hidden = "x" * 7000
    report = truncated_payload_report(
        Completion(
            text='{"gist": "',
            thinking="",
            done_reason="length",
            eval_count=8192,
            field_lengths=(("content", 11), ("hidden_channel", 7000)),
            usage_counts=(("completion_tokens", 8192), ("prompt_tokens", 21)),
        )
    )
    assert "hidden_channel=7000" in report
    assert "content=11" in report
    assert "prompt_tokens=21" in report
    assert "completion_tokens=8192" in report
    assert hidden not in report


def test_payload_field_lengths_count_raw_strings():
    """id: ADR-0011"""
    padded = '{"gist": "ok"}' + (" " * 100)
    lengths = payload_field_lengths(
        {
            "response": padded,
            "thinking": "",
            "eval_count": 8192,
        }
    )
    assert ("response", len(padded)) in lengths
    assert ("thinking", 0) in lengths
    usage = token_usage_fields(
        {"eval_count": 8192, "prompt_eval_count": 21, "eval_duration": 1_000_000}
    )
    assert ("eval_count", 8192) in usage
    assert ("prompt_eval_count", 21) in usage
    assert all(name != "eval_duration" for name, _ in usage)


def test_clip_keeps_head_and_tail_of_a_runaway():
    """id: ADR-0011"""
    text = "HEAD" + ("x" * (TRUNCATION_SNIPPET_LIMIT + 1000)) + "TAIL"
    clipped = clip_truncation_text(text)
    assert clipped.startswith("HEAD")
    assert clipped.endswith("TAIL")
    assert "characters omitted" in clipped
    assert len(clipped) < len(text)


# --------------------------------------------------------------------------
# A provider must return the object its signature promises (bug 29)
# --------------------------------------------------------------------------


class TestParseObject:
    """Valid JSON is not necessarily an extraction. Every tier of every fallback
    ladder used to return a list or a string unchecked, and the chunk then
    contributed nothing - no exception, no warning, no counter."""

    def test_an_object_passes_through(self):
        """id: ADR-0011"""
        from email_to_disk.llm.base import parse_object

        assert parse_object('{"events": []}', backend="X") == {"events": []}

    @pytest.mark.parametrize(
        "payload", ["[1, 2, 3]", '"a string"', "42", "null", "true"]
    )
    def test_valid_json_that_is_not_an_object_is_refused(self, payload):
        """id: ADR-0011"""
        from email_to_disk.llm.base import parse_object

        with pytest.raises(TypeError) as excinfo:
            parse_object(payload, backend="X")
        assert "extraction keys" in str(excinfo.value)

    def test_the_refusal_is_not_a_decode_error(self):
        """The distinction decides behaviour: a decode error climbs the fallback
        ladder because the server did not honour the format, and well-formed
        JSON of the wrong shape is not that. Retrying it under a looser format
        makes the wrong shape likelier, not less.

        id: ADR-0011
        """
        import json

        from email_to_disk.llm.base import parse_object

        with pytest.raises(TypeError):
            parse_object("[]", backend="X")
        with pytest.raises(json.JSONDecodeError):
            parse_object("{not json", backend="X")

    def test_the_message_names_the_backend_and_the_shape_that_came_back(self):
        """id: ADR-0011"""
        from email_to_disk.llm.base import parse_object

        with pytest.raises(TypeError) as excinfo:
            parse_object('["nope"]', backend="http://localhost:8000/v1")
        message = str(excinfo.value)
        assert "http://localhost:8000/v1" in message
        assert "array of 1 element" in message

    def test_the_message_never_quotes_the_model_back(self):
        """It used to print the first 200 characters verbatim. On the owner's
        archive that put a person's name, postal address and phone number on the
        terminal and into the run's log - out of a pipeline whose whole premise
        is that this correspondence is handled carefully on one machine.

        id: ADR-0011
        """
        from email_to_disk.llm.base import parse_object

        payload = json.dumps(
            [{"name": "Ein Name", "address": "Strasse 1, Stadt", "role": "sender"}]
        )
        with pytest.raises(TypeError) as excinfo:
            parse_object(payload, backend="X")
        message = str(excinfo.value)

        assert "Ein Name" not in message
        assert "Strasse 1" not in message

    def test_the_field_names_are_shown_because_they_identify_the_mistake(self):
        """Structure is the diagnosis: these four keys say 'this is the
        participants array' at a glance, and none of them is message content.

        id: ADR-0011
        """
        from email_to_disk.llm.base import parse_object

        payload = json.dumps(
            [{"name": "x", "address": "y", "role": "sender", "source": {}}]
        )
        with pytest.raises(TypeError) as excinfo:
            parse_object(payload, backend="X")

        assert "['address', 'name', 'role', 'source']" in str(excinfo.value)

    def test_a_key_that_is_not_a_field_name_is_counted_not_printed(self):
        """An unconstrained model can put message text in a key. Field names are
        lowercase identifiers this project chose; anything else is content until
        proven otherwise.

        id: ADR-0011
        """
        from email_to_disk.llm.base import parse_object

        payload = json.dumps([{"Betreff: etwas Privates": 1, "name": "x"}])
        with pytest.raises(TypeError) as excinfo:
            parse_object(payload, backend="X")
        message = str(excinfo.value)

        assert "Privates" not in message
        assert "1 key(s) not shown" in message

    def test_a_huge_wrong_payload_cannot_bloat_the_message(self):
        """id: ADR-0011"""
        from email_to_disk.llm.base import parse_object

        with pytest.raises(TypeError) as excinfo:
            parse_object(json.dumps(["x" * 5000]), backend="X")
        assert len(str(excinfo.value)) < 800
