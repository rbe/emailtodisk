import io
import json
import urllib.error
from unittest.mock import MagicMock, patch

import pytest

from email_to_disk.llm.factory import (
    RemoteProviderNotAllowedError,
    UnknownProviderError,
    create_provider,
)
from email_to_disk.llm.ollama import (
    OllamaProvider,
    ResponseTruncated,
    _backoff_delay,
)
from email_to_disk.llm.transport import is_loopback_host
from email_to_disk.llm.openai_provider import OpenAIProvider
from email_to_disk.settings import LLMSettings


def _ok_response(payload: dict) -> MagicMock:
    """A mock object usable as `with urllib.request.urlopen(...) as response:`."""
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def _http_error(code: int, body: dict | str = "") -> urllib.error.HTTPError:
    raw = (
        json.dumps(body).encode("utf-8")
        if isinstance(body, dict)
        else str(body).encode("utf-8")
    )
    return urllib.error.HTTPError(
        url="http://localhost:11434/api/generate",
        code=code,
        msg="error",
        hdrs=None,
        fp=io.BytesIO(raw),
    )


def _provider(**kwargs) -> OllamaProvider:
    defaults = dict(
        model="qwen3:8b",
        host="http://localhost:11434",
        timeout=5,
        num_ctx=8192,
        max_retries=3,
    )
    defaults.update(kwargs)
    return OllamaProvider(**defaults)


class TestGenerate:
    def test_generate_returns_stripped_response_text(self):
        """id: ADR-0011"""
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "  hello world  "})
            result = provider.generate("prompt", system_prompt="sys")

        assert result == "hello world"

    def test_generate_sends_model_prompt_and_num_ctx(self):
        """id: ADR-0011"""
        provider = _provider(num_ctx=4096)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("the prompt", system_prompt="the system")

        req = mock_urlopen.call_args[0][0]
        sent = json.loads(req.data.decode("utf-8"))
        assert sent["model"] == "qwen3:8b"
        assert sent["prompt"] == "the prompt"
        assert sent["system"] == "the system"
        assert sent["options"]["num_ctx"] == 4096
        assert "format" not in sent

    def test_generate_sends_configured_sampling_options(self):
        """id: ADR-0011"""
        provider = _provider(temperature=0.3, top_p=0.9, top_k=40, seed=42)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("prompt")

        req = mock_urlopen.call_args[0][0]
        sent = json.loads(req.data.decode("utf-8"))
        assert sent["options"] == {
            "num_ctx": 8192,
            "temperature": 0.3,
            "top_p": 0.9,
            "top_k": 40,
            "seed": 42,
            # A cap on generation length, so an unbounded array in the schema
            # cannot let a repeating model run until the timeout.
            "num_predict": 8192,
            # Neutral and always sent: anything omitted here is filled in from
            # the model's own Modelfile, and chat-tuned repetition penalties
            # wreck grammar-constrained JSON.
            "repeat_penalty": 1.0,
            "presence_penalty": 0.0,
            "frequency_penalty": 0.0,
        }

    def test_repetition_penalties_are_pinned_not_inherited(self):
        """Never leave these to the model. qwen3.5 ships presence_penalty 1.5,
        which penalises the repeated keys and closing braces that valid JSON is
        made of - and penalises finishing.

        id: ADR-0011
        """
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("prompt")

        options = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))[
            "options"
        ]
        assert options["repeat_penalty"] == 1.0
        assert options["presence_penalty"] == 0.0
        assert options["frequency_penalty"] == 0.0

    def test_thinking_is_switched_off(self):
        """A thinking model puts its chain-of-thought in a separate field and
        can burn the whole num_predict budget with "response" still empty.

        id: ADR-0011
        """
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("prompt")

        sent = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
        assert sent["think"] is False

    def test_model_without_thinking_mode_drops_the_field_and_retries(self):
        """id: ADR-0011"""
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = [
                _http_error(400, {"error": "model does not support thinking"}),
                _ok_response({"response": "ok"}),
            ]
            assert provider.generate("prompt") == "ok"

        retried = json.loads(mock_urlopen.call_args_list[1][0][0].data.decode("utf-8"))
        assert "think" not in retried
        # And the whole session stops asking, rather than paying a wasted 400 per call.
        assert provider._send_think is False

    def test_rejected_think_does_not_read_as_a_rejected_schema(self):
        """The thinking 400 must be checked before the schema 400. Otherwise the
        ladder abandons a schema the server was perfectly happy with.

        id: ADR-0011
        """
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = [
                _http_error(400, {"error": "model does not support thinking"}),
                _ok_response({"response": '{"events": []}'}),
            ]
            result = provider.generate_structured("prompt", schema={"type": "object"})

        assert result == {"events": []}
        # Two calls, not four: it retried in place instead of climbing the ladder.
        assert mock_urlopen.call_count == 2
        assert json.loads(mock_urlopen.call_args_list[1][0][0].data.decode("utf-8"))[
            "format"
        ] == {"type": "object"}

    def test_hitting_num_predict_is_caught_even_without_done_reason(self):
        """Measured on a real run: a call produced exactly num_predict tokens with
        done_reason unset, so the guard passed it and the pipeline paid for the
        next chunk too - 385s plus 370s on one message before it failed.

        id: ADR-0011
        """
        provider = _provider(num_predict=4096)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {"response": '{"events": [', "done_reason": "stop", "eval_count": 4096}
            )
            with pytest.raises(ResponseTruncated):
                provider.generate_structured("prompt", schema={"type": "object"})

        assert mock_urlopen.call_count == 1, (
            "the ladder must not be climbed after a cap"
        )

    def test_a_response_below_the_cap_is_not_treated_as_truncated(self):
        """id: ADR-0011"""
        provider = _provider(num_predict=4096)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {
                    "response": '{"events": []}',
                    "done_reason": "stop",
                    "eval_count": 4095,
                }
            )
            assert provider.generate_structured("p", schema={"type": "object"}) == {
                "events": []
            }

    def test_empty_response_at_the_limit_names_thinking_as_the_cause(self):
        """id: ADR-0011"""
        provider = _provider(num_predict=4096)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {"response": "", "done_reason": "length"}
            )
            with pytest.raises(ResponseTruncated) as excinfo:
                provider.generate_structured("prompt", schema={"type": "object"})

        message = str(excinfo.value)
        assert "EMPTY" in message
        assert "thinking model" in message
        assert "0 characters of reasoning" in message
        assert "(empty)" in message
        # The literal backslash-n that used to land in the user's terminal.
        assert "\\n" not in message

    def test_empty_response_shows_the_thinking_channel_when_it_was_filled(self):
        """id: ADR-0011"""
        provider = _provider(num_predict=4096)
        thinking = "Thinking Process:\n1. Analyze the request..."
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {
                    "response": "",
                    "thinking": thinking,
                    "done_reason": "length",
                    "eval_count": 4096,
                }
            )
            with pytest.raises(ResponseTruncated) as excinfo:
                provider.generate_structured("prompt", schema={"type": "object"})

        message = str(excinfo.value)
        assert f"{len(thinking)} characters of reasoning" in message
        assert thinking in message
        assert "produced no JSON" in message

    def test_generate_defaults_are_deterministic_and_unfiltered(self):
        """Constructor defaults: temperature 0, no nucleus/top-k filtering, fixed seed.

        id: ADR-0011
        """
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("prompt")

        sent = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
        assert sent["options"]["temperature"] == 0.0
        assert sent["options"]["top_p"] == 1.0
        assert sent["options"]["top_k"] == 0
        assert sent["options"]["seed"] == 0

    def test_seed_none_is_omitted_from_payload_rather_than_sent_as_null(self):
        """id: ADR-0011"""
        provider = _provider(seed=None)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("prompt")

        sent = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
        assert "seed" not in sent["options"]

    def test_from_settings_threads_sampling_fields(self):
        """id: ADR-0011"""
        settings = LLMSettings(
            model="qwen3:8b",
            host="http://localhost:11434",
            num_ctx=8192,
            timeout=5,
            max_retries=3,
            temperature=0.6,
            top_p=0.85,
            top_k=64,
            seed=None,
        )
        provider = OllamaProvider.from_settings(settings)

        assert provider.temperature == 0.6
        assert provider.top_p == 0.85
        assert provider.top_k == 64
        assert provider.seed is None

        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("prompt")

        sent = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
        assert sent["options"]["temperature"] == 0.6
        assert sent["options"]["top_p"] == 0.85
        assert sent["options"]["top_k"] == 64
        assert "seed" not in sent["options"]

    def test_single_global_sampling_config_applies_uniformly_regardless_of_caller(self):
        """Per-stage decision: there is one llm.temperature (etc.) knob, not a
        per-stage override. Both an 'extraction-shaped' call (default temperature
        0 for verbatim-quote transcription) and a 'translation-shaped' call (a
        provider built with a warmer temperature for fluency) just reflect
        whatever LLMSettings the provider was constructed with - the options
        dict sent to Ollama does not vary by which stage is calling.

        id: ADR-0011
        """
        extraction_provider = OllamaProvider.from_settings(
            LLMSettings()
        )  # defaults: temperature 0
        translation_provider = OllamaProvider.from_settings(
            LLMSettings(temperature=0.4)
        )

        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            extraction_provider.generate("extract a quote")
            translation_provider.generate("translate this")

        first_sent = json.loads(
            mock_urlopen.call_args_list[0][0][0].data.decode("utf-8")
        )
        second_sent = json.loads(
            mock_urlopen.call_args_list[1][0][0].data.decode("utf-8")
        )
        assert first_sent["options"]["temperature"] == 0.0
        assert second_sent["options"]["temperature"] == 0.4


class TestRetryPolicy:
    def test_404_is_not_retried_and_preserves_pull_message(self):
        """id: ADR-0011"""
        provider = _provider(max_retries=3)
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.side_effect = _http_error(404, {"error": "model not found"})
            with pytest.raises(RuntimeError, match="ollama pull qwen3:8b"):
                provider.generate("prompt")

        assert mock_urlopen.call_count == 1  # never retried
        mock_sleep.assert_not_called()

    def test_5xx_is_retried_then_succeeds(self):
        """id: ADR-0011"""
        provider = _provider(max_retries=3)
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.side_effect = [
                _http_error(500, "boom"),
                _http_error(503, "still down"),
                _ok_response({"response": "recovered"}),
            ]
            result = provider.generate("prompt")

        assert result == "recovered"
        assert mock_urlopen.call_count == 3
        assert mock_sleep.call_count == 2

    def test_5xx_exhausts_retries_and_raises(self):
        """id: ADR-0011"""
        provider = _provider(max_retries=2)
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.side_effect = _http_error(500, "boom")
            with pytest.raises(RuntimeError, match="HTTP 500"):
                provider.generate("prompt")

        assert mock_urlopen.call_count == 3  # initial attempt + 2 retries
        assert mock_sleep.call_count == 2

    def test_connection_refused_is_retried_then_succeeds(self):
        """id: ADR-0011"""
        provider = _provider(max_retries=3)
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.side_effect = [
                urllib.error.URLError("connection refused"),
                _ok_response({"response": "back up"}),
            ]
            result = provider.generate("prompt")

        assert result == "back up"
        assert mock_sleep.call_count == 1

    def test_connection_refused_exhausts_retries_and_raises(self):
        """id: ADR-0011"""
        provider = _provider(max_retries=1)
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep"),
        ):
            mock_urlopen.side_effect = urllib.error.URLError("connection refused")
            with pytest.raises(RuntimeError, match="Failed to connect to Ollama"):
                provider.generate("prompt")

        assert mock_urlopen.call_count == 2  # initial attempt + 1 retry

    def test_read_phase_timeout_is_not_retried(self):
        """A read-phase timeout means the generation exceeded its budget.

        Retrying spends the same budget on the same work, so `max_retries` turns
        one slow message into timeout x (max_retries + 1) of wall clock. Observed
        in practice: a single two-page document held a real run for hours. Bug 31
        was right that a bare TimeoutError escaped the ladder; retrying it was the
        wrong remedy. A connection reset mid-read is still retried below - that
        one really is transient.

        id: ADR-0011
        """
        provider = _provider(max_retries=3)
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.side_effect = TimeoutError("timed out")
            with pytest.raises(RuntimeError, match="did not respond within"):
                provider.generate("prompt")

        assert mock_urlopen.call_count == 1, "a timeout must cost one attempt, not four"
        assert mock_sleep.call_count == 0

    def test_read_phase_timeout_class_including_connection_reset_is_retried(self):
        """Not just TimeoutError specifically - any bare OSError from the read
        phase (e.g. a connection reset mid-body) must retry the same way.

        id: ADR-0011
        """
        provider = _provider(max_retries=3)
        ok_response = _ok_response({"response": "recovered"})
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.side_effect = [
                ConnectionResetError("reset by peer"),
                ok_response,
            ]
            result = provider.generate("prompt")

        assert result == "recovered"
        assert mock_urlopen.call_count == 2
        assert mock_sleep.call_count == 1

    def test_404_still_not_retried_alongside_the_new_timeout_handling(self):
        """The deliberate exclusion (bug 31's own caution): adding a broad
        OSError/TimeoutError retry clause must not loosen the still-explicit
        'model not found' case, which stays non-retryable to preserve its
        actionable message.

        id: ADR-0011
        """
        provider = _provider(max_retries=3)
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.side_effect = _http_error(404, {"error": "model not found"})
            with pytest.raises(RuntimeError, match="ollama pull qwen3:8b"):
                provider.generate("prompt")

        assert mock_urlopen.call_count == 1
        mock_sleep.assert_not_called()

    def test_400_client_error_without_schema_is_not_retried(self):
        """id: ADR-0011"""
        provider = _provider(max_retries=3)
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.side_effect = _http_error(400, "bad request")
            with pytest.raises(RuntimeError, match="HTTP 400"):
                provider.generate("prompt")

        assert mock_urlopen.call_count == 1
        mock_sleep.assert_not_called()

    def test_backoff_delay_is_bounded_and_grows_with_attempt(self):
        """id: ADR-0011"""
        for attempt in range(6):
            delay = _backoff_delay(attempt, base=0.5, cap=20.0)
            assert 0 <= delay <= min(20.0, 0.5 * (2**attempt))


class TestGenerateStructured:
    def test_schema_format_success(self):
        """id: ADR-0011"""
        provider = _provider()
        schema = {"type": "object", "properties": {"x": {"type": "string"}}}
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {"response": json.dumps({"x": "y"})}
            )
            result = provider.generate_structured("prompt", schema=schema)

        assert result == {"x": "y"}
        req = mock_urlopen.call_args[0][0]
        sent = json.loads(req.data.decode("utf-8"))
        assert sent["format"] == schema

    def test_falls_back_to_json_mode_when_schema_format_rejected(self):
        """id: ADR-0011"""
        provider = _provider()
        schema = {"type": "object"}
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = [
                _http_error(400, "unknown field 'format' schema"),
                _ok_response({"response": json.dumps({"ok": True})}),
            ]
            result = provider.generate_structured("prompt", schema=schema)

        assert result == {"ok": True}
        assert mock_urlopen.call_count == 2
        second_req = mock_urlopen.call_args_list[1][0][0]
        sent = json.loads(second_req.data.decode("utf-8"))
        assert sent["format"] == "json"

    def test_a_rejected_schema_is_remembered_for_the_session(self):
        """oMLX already remembered this. Ollama re-probed every chunk.

        id: ADR-0011
        """
        provider = _provider()
        schema = {"type": "object"}
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = [
                _http_error(400, "unknown field 'format' schema"),
                _ok_response({"response": json.dumps({"a": 1})}),
                _ok_response({"response": json.dumps({"a": 2})}),
            ]
            assert provider.generate_structured("p", schema=schema) == {"a": 1}
            assert provider.generate_structured("p", schema=schema) == {"a": 2}

        second = json.loads(mock_urlopen.call_args_list[2][0][0].data.decode("utf-8"))
        assert second["format"] == "json", "schema was retried"
        assert mock_urlopen.call_count == 3, (
            "the second call must not re-probe the schema"
        )

    def test_falls_back_to_lenient_parse_stripping_code_fence(self):
        """id: ADR-0011"""
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = [
                _http_error(400, "no schema support"),
                _ok_response({"response": "not json at all"}),
                _ok_response({"response": '```json\n{"a": 1}\n```'}),
            ]
            result = provider.generate_structured("prompt", schema={"type": "object"})

        assert result == {"a": 1}
        assert mock_urlopen.call_count == 3

    def test_bad_json_everywhere_raises_with_actionable_message(self):
        """id: ADR-0011"""
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {"response": "definitely not json"}
            )
            with pytest.raises(RuntimeError, match="Could not parse"):
                provider.generate_structured("prompt", schema={"type": "object"})


class TestCheckHealth:
    def test_health_ok_when_model_present(self):
        """id: ADR-0011"""
        provider = _provider(model="qwen3:8b")
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"models": [{"name": "qwen3:8b"}]})
            provider.check_health()  # must not raise

    def test_health_raises_when_model_missing(self):
        """id: ADR-0011"""
        provider = _provider(model="qwen3:8b")
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {"models": [{"name": "llama3:latest"}]}
            )
            with pytest.raises(RuntimeError, match="ollama pull qwen3:8b"):
                provider.check_health()

    def test_health_raises_when_unreachable(self):
        """id: ADR-0011"""
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = urllib.error.URLError("connection refused")
            with pytest.raises(RuntimeError, match="Failed to connect"):
                provider.check_health()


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


class TestLocalOnlyGate:
    def test_default_ollama_on_loopback_is_allowed(self):
        """id: ADR-0011"""
        settings = LLMSettings(provider="ollama", host="http://localhost:11434")
        provider = create_provider(settings)
        assert isinstance(provider, OllamaProvider)

    def test_ollama_on_remote_host_is_refused_by_default(self):
        """id: ADR-0011"""
        settings = LLMSettings(provider="ollama", host="http://192.168.1.50:11434")
        with pytest.raises(
            RemoteProviderNotAllowedError, match="never leave the machine"
        ):
            create_provider(settings)

    def test_ollama_on_remote_host_allowed_with_explicit_flag(self):
        """id: ADR-0011"""
        settings = LLMSettings(
            provider="ollama",
            host="http://192.168.1.50:11434",
            allow_remote_providers=True,
        )
        provider = create_provider(settings)
        assert isinstance(provider, OllamaProvider)
        assert provider.host == "http://192.168.1.50:11434"

    def test_openai_provider_is_refused_by_default(self):
        """id: ADR-0011"""
        settings = LLMSettings(provider="openai")
        with pytest.raises(RemoteProviderNotAllowedError, match="--remote"):
            create_provider(settings)

    def test_openai_provider_allowed_with_the_per_run_flag(self, capsys):
        """id: ADR-0011"""
        settings = LLMSettings(provider="openai", allow_remote_providers=True)
        provider = create_provider(settings)
        assert isinstance(provider, OpenAIProvider)
        assert provider.host == "https://api.openai.com/v1"
        assert provider.inference_local is False
        assert provider.inference_host == "https://api.openai.com/v1"
        out = capsys.readouterr().out
        assert "REMOTE INFERENCE" in out
        assert "api.openai.com" in out

    def test_unknown_provider_name_raises(self):
        """id: ADR-0011"""
        settings = LLMSettings(provider="does-not-exist")
        with pytest.raises(UnknownProviderError):
            create_provider(settings)


class TestGenerationCap:
    """Constrained decoding bounds the output's shape, never its length."""

    def test_num_predict_is_sent_so_a_runaway_generation_is_bounded(self):
        """id: ADR-0011"""
        provider = _provider(num_predict=2048)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("prompt")

        sent = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
        assert sent["options"]["num_predict"] == 2048

    def test_zero_means_uncapped_and_sends_nothing(self):
        """id: ADR-0011"""
        provider = _provider(num_predict=0)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response({"response": "ok"})
            provider.generate("prompt")

        sent = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
        assert "num_predict" not in sent["options"]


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


class TestTruncatedResponses:
    """A response cut off at num_predict must not climb the fallback ladder.

    The ladder exists for one failure - the server not understanding the format
    asked for - and every rung re-runs the whole generation. A truncated payload
    raised JSONDecodeError, which read as a capability problem, so the same
    prompt ran again under a *looser* format: more likely to run away, not less.
    Measured on a real archive at 22 minutes per attempt, three attempts for one
    chunk.
    """

    def test_a_truncated_structured_response_is_not_retried(self):
        """id: ADR-0011"""
        provider = _provider(max_retries=3)
        truncated = _ok_response(
            {
                "response": '{"language": "German", "events": [{"date": "2024',
                "done_reason": "length",
            }
        )
        with (
            patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen,
            patch("email_to_disk.llm.ollama.time.sleep") as mock_sleep,
        ):
            mock_urlopen.return_value = truncated
            with pytest.raises(ResponseTruncated, match="num_predict"):
                provider.generate_structured("prompt", schema={"type": "object"})

        assert mock_urlopen.call_count == 1, (
            "a truncated response must cost one generation, not three"
        )
        assert mock_sleep.call_count == 0

    def test_the_error_names_the_cause_and_the_lever(self):
        """id: ADR-0011"""
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {"response": "{", "done_reason": "length"}
            )
            with pytest.raises(ResponseTruncated) as excinfo:
                provider.generate_structured("prompt", schema={"type": "object"})

        message = str(excinfo.value)
        # Both causes must be named, because the remedies are opposite and the
        # message used to give only the one that is wrong when the schema's own
        # limits exceed the budget - measured at 4330 tokens against 4096.
        assert "repeating itself" in message
        assert "lowering llm.num_predict" in message
        assert "RAISING llm.num_predict" in message
        assert "{" in message
        assert "characters of partial JSON" in message
        assert "characters of reasoning" in message

    def test_a_complete_but_malformed_response_still_climbs_the_ladder(self):
        """The distinction that matters: malformed-but-complete may genuinely be
        a format the server mishandled, and a different format setting can fix
        it. Truncated cannot be.

        id: ADR-0011
        """
        provider = _provider()
        malformed = _ok_response({"response": "not json at all", "done_reason": "stop"})
        recovered = _ok_response(
            {"response": '{"language": "German"}', "done_reason": "stop"}
        )
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = [malformed, recovered]
            result = provider.generate_structured("prompt", schema={"type": "object"})

        assert result == {"language": "German"}
        assert mock_urlopen.call_count == 2

    def test_prose_generation_keeps_a_truncated_answer(self):
        """A cut-off summary is degraded but usable; a cut-off JSON document is
        worthless. Only the structured path refuses.

        id: ADR-0011
        """
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {
                    "response": "Eine abgeschnittene Zusammenfassung",
                    "done_reason": "length",
                }
            )
            assert provider.generate("prompt") == "Eine abgeschnittene Zusammenfassung"

    def test_a_normal_completion_is_unaffected(self):
        """id: ADR-0011"""
        provider = _provider()
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {"response": '{"language": "German"}', "done_reason": "stop"}
            )
            assert provider.generate_structured("p", schema={"type": "object"}) == {
                "language": "German"
            }
        assert mock_urlopen.call_count == 1


def test_a_short_truncated_payload_is_shown_in_full():
    """id: ADR-0011"""
    from email_to_disk.llm.ollama import (
        Completion,
        clip_truncation_text,
        truncated_payload_report,
    )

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
    from email_to_disk.llm.ollama import Completion, truncated_payload_report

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


def test_payload_field_lengths_skips_context_and_counts_raw_strings():
    """id: ADR-0011"""
    from email_to_disk.llm.ollama import payload_field_lengths, token_usage_fields

    padded = '{"gist": "ok"}' + (" " * 100)
    lengths = payload_field_lengths(
        {
            "response": padded,
            "thinking": "",
            "context": [1, 2, 3, 4],
            "eval_count": 8192,
        }
    )
    assert ("response", len(padded)) in lengths
    assert ("thinking", 0) in lengths
    assert all(name != "context" for name, _ in lengths)
    usage = token_usage_fields(
        {"eval_count": 8192, "prompt_eval_count": 21, "eval_duration": 1_000_000}
    )
    assert ("eval_count", 8192) in usage
    assert ("prompt_eval_count", 21) in usage
    assert all(name != "eval_duration" for name, _ in usage)


def test_clip_keeps_head_and_tail_of_a_runaway():
    """id: ADR-0011"""
    from email_to_disk.llm.ollama import TRUNCATION_SNIPPET_LIMIT, clip_truncation_text

    text = "HEAD" + ("x" * (TRUNCATION_SNIPPET_LIMIT + 1000)) + "TAIL"
    clipped = clip_truncation_text(text)
    assert clipped.startswith("HEAD")
    assert clipped.endswith("TAIL")
    assert "characters omitted" in clipped
    assert len(clipped) < len(text)


class TestTruncationDoesNotDiscardGoodAnswers:
    """Measured on a real run: 8192 tokens produced 1277 characters - 6.4 tokens
    per character against the ~0.3 that JSON costs. The model closed its JSON
    and then padded to the cap; `_post` strips that padding, so the text was
    complete and parseable while eval_count said the budget ran out. Refusing
    before parsing threw the answer away after 37 minutes of generation."""

    def test_complete_json_is_returned_even_when_the_cap_was_hit(self):
        """id: ADR-0011"""
        provider = _provider(num_predict=8192)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {
                    "response": '{"events": [], "gist": "ok"}',
                    "done_reason": "length",
                    "eval_count": 8192,
                }
            )
            result = provider.generate_structured("prompt", schema={"type": "object"})

        assert result == {"events": [], "gist": "ok"}
        assert mock_urlopen.call_count == 1, "and it must not climb the ladder either"

    def test_incomplete_json_at_the_cap_still_refuses(self):
        """The guard's actual job, unchanged: a cut-off document is not an answer.

        id: ADR-0011
        """
        provider = _provider(num_predict=8192)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {
                    "response": '{"events": [{"kind": "pay',
                    "done_reason": "length",
                    "eval_count": 8192,
                }
            )
            with pytest.raises(ResponseTruncated):
                provider.generate_structured("prompt", schema={"type": "object"})

        assert mock_urlopen.call_count == 1

    def test_an_empty_response_at_the_cap_still_refuses(self):
        """id: ADR-0011"""
        provider = _provider(num_predict=8192)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.return_value = _ok_response(
                {"response": "", "done_reason": "length", "eval_count": 8192}
            )
            with pytest.raises(ResponseTruncated):
                provider.generate_structured("prompt", schema={"type": "object"})

    def test_malformed_json_below_the_cap_still_climbs_the_ladder(self):
        """Not truncated, just unparseable - the case the ladder exists for.

        id: ADR-0011
        """
        provider = _provider(num_predict=8192)
        with patch("email_to_disk.llm.ollama.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = [
                _ok_response(
                    {"response": "not json", "done_reason": "stop", "eval_count": 12}
                ),
                _ok_response(
                    {"response": '{"ok": 1}', "done_reason": "stop", "eval_count": 12}
                ),
            ]
            assert provider.generate_structured("p", schema={"type": "object"}) == {
                "ok": 1
            }

        assert mock_urlopen.call_count == 2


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
