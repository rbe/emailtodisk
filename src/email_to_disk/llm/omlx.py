"""Provider for a local OpenAI-compatible server (oMLX / MLX on Apple silicon).

Why this is a separate class rather than a setting on ``OpenAIProvider``. That
class is ``is_local = False`` and carries no base URL: it exists to talk to
api.openai.com. Bending it toward localhost would mean the one guard that keeps
correspondence on this machine - ``create_provider``'s locality gate - had to be
switched off to reach a server that is *more* local than Ollama. Pointing a
mailbox at oMLX would then have required ``allow_remote_providers=true``, which
is precisely the flag that also permits a hosted API. The gate stays on; this
class satisfies it honestly, by host.

So locality is decided the same way Ollama decides it: ``is_local_for`` returns
whether the configured host is this machine (``podman_host.py``). A misconfigured host still
fails closed, and nothing about that check is weakened by this file existing.

The API key is read from the environment or the Keychain and never from
config.json. A local server's key is usually a placeholder, but "usually" is not
a reason to teach the project to keep credentials in a file that gets copied,
diffed and pasted into bug reports.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

from .base import BaseLLMProvider, parse_object
from .debug import describe_payload
from .ollama import (
    Completion,
    ResponseTruncated,
    _backoff_delay,
    _lenient_json_parse,
    payload_field_lengths,
    token_usage_fields,
    truncated_payload_report,
)
from .podman_host import is_this_machine
from .transport import urlopen

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings

_RETRYABLE_HTTP_STATUSES = range(500, 600)

#: Environment variable holding the key, checked before the Keychain.
API_KEY_ENV = "EMAIL_TO_DISK_LLM_API_KEY"
#: Keychain account under the project's existing service name.
KEYCHAIN_ACCOUNT = "llm-api-key"


class _SchemaFormatUnsupported(Exception):
    """The server rejected a response_format it does not implement."""


def _error_body(e: urllib.error.HTTPError) -> str:
    try:
        raw = e.read().decode("utf-8", errors="ignore")
    except Exception:
        return str(e)
    try:
        payload = json.loads(raw)
    except Exception:
        return raw or str(e)
    error = payload.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or raw)
    return str(error or raw)


def resolve_api_key() -> str:
    """Environment first, then Keychain. Empty string when neither has one."""
    from_env = os.environ.get(API_KEY_ENV, "").strip()
    if from_env:
        return from_env
    try:
        from email_to_disk.secrets import SERVICE_NAME, KeychainSecretProvider

        stored = KeychainSecretProvider().get(SERVICE_NAME, KEYCHAIN_ACCOUNT)
    except Exception:
        return ""
    return (stored or "").strip()


class OMLXProvider(BaseLLMProvider):
    """OpenAI chat-completions protocol against a local server."""

    # False at class level so the default is untrusted; is_local_for decides.
    is_local = False
    # xgrammar, when the install is intact. It was "best_effort" in practice
    # until the native library was repaired - the server accepted a schema and
    # silently did not apply it - which is why enable_thinking must not be
    # turned on without checking that the grammar is real.
    constrained_decoding = "grammar"
    # No reasoning field in the OpenAI protocol: deliberation arrives in
    # `content`, which is why it can be enabled here and pays for itself.
    thinking_channel = "in_content"
    unreachable_hint = "Is oMLX running?"

    def __init__(
        self,
        model: str = "Qwen3.5-9B-8bit",
        host: str = "http://localhost:8000/v1",
        timeout: int = 600,
        max_retries: int = 3,
        temperature: float = 0.0,
        top_p: float = 1.0,
        seed: int | None = 0,
        num_predict: int = 4096,
        api_key: str = "",
        debug_payloads: bool = False,
        enable_thinking: bool = False,
    ):
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.temperature = temperature
        self.top_p = top_p
        self.seed = seed
        self.num_predict = num_predict
        self.api_key = api_key or resolve_api_key()
        self.debug_payloads = debug_payloads
        self.enable_thinking = enable_thinking
        self._send_schema = True
        # oMLX has no `think` parameter and no separate reasoning field: a
        # thinking model's deliberation lands in `content`, and - measured - it
        # also DEFEATS xgrammar, so response_format is accepted and silently not
        # applied. Same prompt, same schema, 400 max_tokens: thinking on gave
        # "Okay, let us tackle this task..." and finish_reason=length; thinking
        # off gave valid JSON carrying every schema-required key in 420 tokens.
        # Qwen's chat template takes the switch as a template kwarg.
        self._send_template_kwargs = True

    @classmethod
    def effective_constrained_decoding(cls, settings: "LLMSettings") -> tuple[str, str]:
        """Thinking defeats xgrammar here, so the grammar is not in force.

        Measured, and recorded in ``__init__`` above: a thinking model's
        deliberation lands in ``content`` on this backend, and with it enabled
        the server accepts ``response_format`` and silently does not apply it.
        The declaration says "grammar" because the backend can do that; this
        says whether *these settings* will get it.

        The consequence is not academic. Without the grammar the top-level shape
        is unconstrained, so the model can return a bare array - in practice the
        participants array, finished and ended as if it were the whole answer -
        and deliberation can spend the entire token budget before any JSON
        appears.
        """
        if settings.enable_thinking:
            return (
                "none",
                "llm.enable_thinking is on, and deliberation defeats xgrammar on this "
                "backend: response_format is accepted and not applied",
            )
        return cls.constrained_decoding, ""

    @classmethod
    def unsupported_settings(cls, settings: "LLMSettings") -> list[str]:
        ignored = super().unsupported_settings(settings)
        # OpenAI chat-completions has no top_k. Default 0 is "no cutoff" on
        # Ollama, so a quiet default is the same on both; a non-zero value is
        # a knob only Ollama turns.
        if settings.top_k:
            ignored.append(
                f"llm.top_k is {settings.top_k}, but {cls.__name__} speaks the "
                "OpenAI chat-completions protocol, which has no top_k field, so it is ignored"
            )
        return ignored

    @classmethod
    def is_local_for(cls, settings: "LLMSettings") -> bool:
        return is_this_machine(settings.host)

    @classmethod
    def from_settings(cls, settings: "LLMSettings") -> "OMLXProvider":
        return cls(
            model=settings.model,
            host=settings.host,
            timeout=settings.timeout,
            max_retries=settings.max_retries,
            temperature=settings.temperature,
            top_p=settings.top_p,
            seed=settings.seed,
            num_predict=settings.num_predict,
            debug_payloads=settings.debug_payloads,
            enable_thinking=settings.enable_thinking,
        )

    # -- public interface ---------------------------------------------------

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        return self._call(
            prompt, system_prompt, response_format=None, caller="generate"
        ).text

    def generate_structured(
        self, prompt: str, system_prompt: str = "", schema: dict | None = None
    ) -> dict:
        schema = schema or {}

        if schema and self._send_schema:
            spec = {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "strict": True, "schema": schema},
            }
            try:
                done = self._call(
                    prompt,
                    system_prompt,
                    response_format=spec,
                    caller="generate_structured[1/3 json_schema]",
                )
                return self._parsed_or_refuse(done)
            except _SchemaFormatUnsupported:
                # Remembered for the session: the server will keep rejecting it,
                # and re-learning that on every chunk costs a request each time.
                self._send_schema = False
                print(
                    "   server does not support json_schema, falling back to JSON mode"
                )
            except json.JSONDecodeError as e:
                print(
                    f"   schema-constrained output did not parse ({e}), retrying in JSON mode"
                )

        try:
            done = self._call(
                prompt,
                system_prompt,
                response_format={"type": "json_object"},
                caller="generate_structured[2/3 json_object]",
            )
            return self._parsed_or_refuse(done)
        except _SchemaFormatUnsupported:
            print("   JSON mode rejected too, retrying free-form")
        except json.JSONDecodeError as e:
            print(f"   JSON mode did not parse either ({e}), retrying free-form")

        done = self._call(
            prompt,
            system_prompt,
            response_format=None,
            caller="generate_structured[3/3 free-form]",
        )
        try:
            return _lenient_json_parse(done.text, backend=self.host)
        except json.JSONDecodeError:
            self._refuse_if_truncated(done)
            raise

    def generate_explained(self, prompt: str, system_prompt: str = "") -> Completion:
        """Unconstrained AND thinking on, for the --explain diagnostic.

        oMLX returns no separate reasoning field, so the deliberation arrives in
        ``content``. It is reported as the reasoning here because that is what it
        is - a trace that files the model's thinking under "Answer" tells the
        reader the opposite of the truth.
        """
        done = self._call(
            prompt,
            system_prompt,
            response_format=None,
            think=True,
            caller="generate_explained",
        )
        if done.thinking or not done.text:
            return done
        return Completion(
            text="",
            thinking=done.text,
            done_reason=done.done_reason,
            eval_count=done.eval_count,
        )

    def unload(self) -> str:
        """``POST /v1/models/{id}/unload``, which oMLX exposes for exactly this."""
        url = f"{self.host}/models/{self.model}/unload"
        try:
            with urlopen(
                self._request(url, payload={}), timeout=min(self.timeout, 60)
            ) as response:
                response.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(
                f"{self.host} refused to unload {self.model}: {_error_body(e)}"
            ) from e
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError(f"Could not reach {self.host}: {e}") from e
        return f"Asked oMLX to release {self.model}."

    def check_health(self) -> None:
        url = f"{self.host}/models"
        try:
            with urlopen(self._request(url), timeout=min(self.timeout, 10)) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError(
                    f"{self.host} rejected the API key ({e.code}).\n"
                    f"Set it with:  export {API_KEY_ENV}=...\n"
                    f"or store it in the Keychain under service 'email-to-disk', "
                    f"account '{KEYCHAIN_ACCOUNT}'. A container reads only the variable."
                ) from e
            raise RuntimeError(f"HTTP {e.code} from {url}: {_error_body(e)}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(
                f"Failed to connect to an OpenAI-compatible server at {self.host}.\n"
                f"{self.unreachable_hint} Error: {e}"
            ) from e
        except (json.JSONDecodeError, OSError) as e:
            raise RuntimeError(f"Unexpected response from {url}: {e}") from e

        available = [str(m.get("id", "")) for m in data.get("data", [])]
        if self.model not in available:
            raise RuntimeError(
                f"Model '{self.model}' is not served by {self.host}.\n"
                f"Available: {', '.join(available) or '(none)'}"
            )

    # -- internals ----------------------------------------------------------

    def _request(self, url: str, payload: dict | None = None) -> urllib.request.Request:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        return urllib.request.Request(url, data=data, headers=headers)

    def _call(
        self,
        prompt: str,
        system_prompt: str,
        response_format,
        *,
        think: bool = False,
        caller: str = "?",
    ) -> Completion:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload: dict = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "stream": False,
        }
        if self.num_predict:
            payload["max_tokens"] = self.num_predict
        if self.seed is not None:
            payload["seed"] = self.seed
        if response_format is not None:
            payload["response_format"] = response_format
        if not think and self.enable_thinking:
            # Deliberation costs tokens and buys recall - only safe where the
            # grammar is genuinely enforced. See LLMSettings.enable_thinking.
            think = True
        if not think and self._send_template_kwargs:
            payload["chat_template_kwargs"] = {"enable_thinking": False}

        if self.debug_payloads:
            print(describe_payload(caller, payload), flush=True)

        url = f"{self.host}/chat/completions"
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._post(url, payload)
            except urllib.error.HTTPError as e:
                body = _error_body(e)
                if (
                    e.code == 400
                    and "chat_template_kwargs" in payload
                    and "chat_template" in body.lower()
                ):
                    # Checked BEFORE the schema branch, or a server that dislikes
                    # the template kwarg sends the whole fallback ladder after a
                    # schema it was perfectly happy with - the same ordering trap
                    # the Ollama provider hit with `think`.
                    self._send_template_kwargs = False
                    payload.pop("chat_template_kwargs")
                    continue
                if e.code == 400 and response_format is not None:
                    raise _SchemaFormatUnsupported() from e
                if e.code in (401, 403):
                    raise RuntimeError(
                        f"{self.host} rejected the API key ({e.code}): {body}"
                    ) from e
                if e.code == 404:
                    raise RuntimeError(
                        f"Model '{self.model}' not found at {self.host}: {body}"
                    ) from e
                if (
                    e.code not in _RETRYABLE_HTTP_STATUSES
                    or attempt == self.max_retries
                ):
                    raise RuntimeError(f"HTTP {e.code} from {url}: {body}") from e
                last_exc = e
            except urllib.error.URLError as e:
                if attempt == self.max_retries:
                    raise RuntimeError(
                        f"Failed to connect to {self.host}. {self.unreachable_hint}\nError: {e}"
                    ) from e
                last_exc = e
            except TimeoutError as e:
                # MUST stay above `except OSError` - TimeoutError subclasses it.
                # Not retried, for the same reason as in ollama.py: a read-phase
                # timeout means the generation exceeded its budget, and running
                # it again spends the same budget on the same work.
                raise RuntimeError(
                    f"{self.host} did not respond within {self.timeout}s. Raise "
                    f"llm.timeout, or lower llm.num_predict."
                ) from e
            except OSError as e:
                if attempt == self.max_retries:
                    raise RuntimeError(
                        f"Lost the connection to {self.host} (timeout={self.timeout}s).\n"
                        f"Error: {e}"
                    ) from e
                last_exc = e

            time.sleep(_backoff_delay(attempt))

        raise RuntimeError(
            f"Request to {self.host} failed after {self.max_retries} retries"
        ) from last_exc

    def _post(self, url: str, payload: dict) -> Completion:
        with urlopen(self._request(url, payload), timeout=self.timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        choices = data.get("choices") or [{}]
        choice = choices[0] if isinstance(choices[0], dict) else {}
        message = choice.get("message") or {}
        if not isinstance(message, dict):
            message = {}
        usage = data.get("usage") or {}
        if not isinstance(usage, dict):
            usage = {}
        completion = Completion(
            text=(message.get("content") or "").strip(),
            # Some OpenAI-compatible servers expose a thinking model's
            # deliberation here; kept for the same reason ollama.py keeps it.
            thinking=(message.get("reasoning_content") or "").strip(),
            done_reason=str(choice.get("finish_reason") or ""),
            eval_count=int(usage.get("completion_tokens") or 0),
            field_lengths=payload_field_lengths(message),
            usage_counts=token_usage_fields(usage),
        )
        self.last_completion_tokens = completion.eval_count
        # `total_time` is generation only; the server reports the weight load
        # separately as `model_load_duration`, and a cold call is dominated by it.
        self.last_generation_seconds = float(usage.get("total_time") or 0.0)
        # `content` as parsed, and `reasoning_content` when the server split
        # the deliberation out. With thinking enabled here it stays inside
        # `content` instead, so it is part of the response text.
        self.last_response_text = completion.text
        self.last_thinking_text = completion.thinking
        return completion

    def _parsed_or_refuse(self, completion: Completion) -> dict:
        """Parse first; a truncation that did not corrupt the answer is not a failure.

        The guard used to run before the parse, and that threw away good work: a
        response can hit the cap *after* closing its JSON - padding to the limit
        with whitespace, which `_post` then strips - so the text is complete and
        parseable while eval_count says the budget ran out. Measured on a real
        run: 8192 tokens yielding 1277 characters, 6.4 tokens per character
        against the ~0.3 that JSON actually costs, discarded after 37 minutes.

        Truncation only matters if it damaged the output. If the JSON parses, we
        have the answer no matter why generation stopped.
        """
        try:
            return parse_object(completion.text, backend=f"{self.host}")
        except json.JSONDecodeError:
            self._refuse_if_truncated(completion)
            raise

    def _refuse_if_truncated(self, completion: Completion) -> None:
        """Same two-signal guard as ollama.py, for the same measured reason."""
        hit_the_cap = (
            bool(self.num_predict) and completion.eval_count >= self.num_predict
        )
        if completion.done_reason != "length" and not hit_the_cap:
            return
        # Both numbers, not just the configured one. The message used to name
        # only `num_predict`, so a failure reporting "the 8192 limit" with a
        # thousand characters of output was undiagnosable: it could not be told
        # apart from a server stopping at a limit of its own, and four of six
        # failures on a real 422-message run looked exactly like that.
        raise ResponseTruncated(
            f"{self.host} stopped at the max_tokens limit ({self.num_predict}) after "
            f"{completion.eval_count} generated token(s), finish_reason="
            f"{completion.done_reason or 'unset'!r}, with "
            f"{truncated_payload_report(completion)}\n"
            f"Not retrying: the prompt and model are unchanged, so another attempt "
            f"runs away the same way under a looser format.\n"
            f"Two causes, with opposite remedies. Either the model is repeating itself, "
            f"in which case lowering llm.num_predict caps the waste - or the response was "
            f"genuinely long, in which case RAISING llm.num_predict (with llm.timeout to "
            f"match) is the fix. `summarize` warns at startup when the schema's own limits "
            f"cannot fit the budget; if you saw that warning, it is the second."
        )
