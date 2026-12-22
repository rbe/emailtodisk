from __future__ import annotations

import json
import random
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .base import BaseLLMProvider, parse_object
from .debug import describe_payload
from .podman_host import is_this_machine
from .transport import urlopen

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings

# HTTP status codes worth retrying: connection-level issues raise URLError
# (handled separately); these are server-side errors that are plausibly
# transient (overloaded, restarting, out of memory momentarily).
_RETRYABLE_HTTP_STATUSES = range(500, 600)


def _backoff_delay(attempt: int, base: float = 0.5, cap: float = 20.0) -> float:
    """Exponential backoff with full jitter: uniform(0, min(cap, base * 2**attempt))."""
    return random.uniform(0, min(cap, base * (2**attempt)))


def _error_body(e: urllib.error.HTTPError) -> str:
    try:
        raw = e.read().decode("utf-8", errors="ignore")
    except Exception:
        return str(e)
    try:
        return json.loads(raw).get("error", raw)
    except Exception:
        return raw or str(e)


def _lenient_json_parse(raw: str, *, backend: str) -> dict:
    """Parse JSON, stripping a ```json ... ``` (or bare ```) fence if present."""
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```\s*$", "", text)
    text = text.strip()
    try:
        return parse_object(text, backend=backend)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"Could not parse a structured JSON response from {backend}: {e}\n"
            f"Raw response (truncated): {raw[:500]!r}"
        ) from e


class _SchemaFormatUnsupported(Exception):
    """Raised internally when the server rejects a JSON-Schema 'format' payload."""


class ResponseTruncated(RuntimeError):
    """Generation stopped because it hit ``num_predict``, not because it finished.

    Distinct from "the JSON did not parse" because the remedies are opposite.
    Malformed JSON from a *complete* response can be worth another attempt with
    a different format setting - the server may not support the one asked for.
    A response cut off at the token limit cannot be: the prompt and the model
    are unchanged, so a retry produces the same runaway and truncation again,
    only with less constraint each time.

    Observed costing 22 minutes per attempt on a real run before this existed,
    three times over for one chunk, because a truncated payload raised
    JSONDecodeError and the fallback ladder read that as a capability problem.
    """


@dataclass(frozen=True)
class Completion:
    """One /api/generate response, both channels kept apart.

    ``thinking`` exists because Ollama splits a thinking model's output in two
    and we spent a run reading only half of it. Production ignores it - the
    provider asks for ``think: false`` - but the field is here so that reading
    only ``text`` is a visible choice rather than an invisible assumption.

    ``field_lengths`` and ``usage_counts`` are the rest of the payload we were
    given, as numbers: every string (and nested) key's character length, and
    every token-count integer. They exist because ``text`` and ``thinking``
    are two names we chose; a third key holding 7000 characters of
    deliberation would otherwise look like 8192 tokens and a thousand
    characters of JSON.
    """

    text: str
    thinking: str
    done_reason: str
    eval_count: int = 0
    field_lengths: tuple[tuple[str, int], ...] = ()
    usage_counts: tuple[tuple[str, int], ...] = ()


#: A truncated completion shorter than this is printed in full. Chosen so a
#: ~1000-character partial JSON (8192 tokens, 988 characters — the shape that
#: could not be told from a long answer) is visible, while a 17k-character
#: runaway is clipped.
TRUNCATION_SNIPPET_LIMIT = 2000
_SNIPPET_HEAD = 800
_SNIPPET_TAIL = 400


def clip_truncation_text(text: str, *, limit: int = TRUNCATION_SNIPPET_LIMIT) -> str:
    """Bound a truncated completion for an error message.

    Head and tail both survive so a repeating tail is visible even when the
    opening keys already filled the budget.
    """
    if len(text) <= limit:
        return text
    omitted = len(text) - _SNIPPET_HEAD - _SNIPPET_TAIL
    return (
        f"{text[:_SNIPPET_HEAD]}\n"
        f"… [{omitted} characters omitted] …\n"
        f"{text[-_SNIPPET_TAIL:]}"
    )


#: Ollama's KV-cache token list. Serialising it on truncation would dwarf the
#: JSON we are trying to show; it is not a generation channel.
_SKIP_FIELD_LENGTH_KEYS = frozenset({"context"})


def payload_field_lengths(
    mapping: dict, *, prefix: str = ""
) -> tuple[tuple[str, int], ...]:
    """Character lengths of string and nested fields; never the bodies.

    Integers are not lengths — ``token_usage_fields`` counts those. Measured
    on the raw payload, before ``strip()``, so whitespace padding that
    ``text`` then drops still has a number.
    """
    rows: list[tuple[str, int]] = []
    for key in sorted(mapping, key=str):
        if str(key) in _SKIP_FIELD_LENGTH_KEYS:
            continue
        value = mapping[key]
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, str):
            rows.append((name, len(value)))
        elif isinstance(value, dict):
            rows.extend(payload_field_lengths(value, prefix=name))
        elif isinstance(value, list):
            rows.append((name, len(json.dumps(value, ensure_ascii=False))))
    return tuple(rows)


def token_usage_fields(mapping: dict) -> tuple[tuple[str, int], ...]:
    """Integer token-count fields as the server sent them, not only eval_count."""
    rows: list[tuple[str, int]] = []
    for key in sorted(mapping, key=str):
        value = mapping[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        key_s = str(key)
        if key_s.endswith(("_count", "_tokens")) or "token" in key_s.lower():
            rows.append((key_s, int(value)))
    return tuple(rows)


def _format_named_ints(label: str, pairs: tuple[tuple[str, int], ...]) -> str | None:
    if not pairs:
        return None
    body = " ".join(f"{name}={n}" for name, n in pairs)
    return f"{label}: {body}"


def truncated_payload_report(completion: Completion) -> str:
    """Reasoning length, unread-key lengths, and a bounded copy of the JSON.

    ``text`` is ``content`` / ``response``; ``thinking`` is ``reasoning_content``
    on oMLX and ``thinking`` on Ollama. The production parse reads only
    ``text``, so 8192 generated tokens with a thousand characters of JSON is
    undiagnosable until this third number is in the error: the tokens may have
    gone to a side channel that was captured and then ignored. ``field_lengths``
    is every message key, so a name we do not copy into ``thinking`` cannot
    hide 7000 characters; ``usage_counts`` is every token integer the server
    sent, so ``reasoning_tokens`` is visible even when the text field is empty.
    """
    n_json = len(completion.text)
    n_think = len(completion.thinking)
    lines = [
        f"{n_json} characters of partial JSON and {n_think} characters of reasoning."
    ]
    if completion.eval_count and n_json:
        ratio = completion.eval_count / n_json
        lines.append(
            f"{completion.eval_count} tokens / {n_json} chars = {ratio:.1f} tokens/char "
            f"(JSON costs ~0.3; a high ratio means the tokens did not land in the JSON)."
        )
    elif completion.eval_count and n_json == 0:
        lines.append(
            f"{completion.eval_count} tokens produced no JSON; look at the reasoning count."
        )
    fields = _format_named_ints("response fields", completion.field_lengths)
    if fields:
        lines.append(fields)
    usage = _format_named_ints("usage", completion.usage_counts)
    if usage:
        lines.append(usage)
    lines.append("Partial JSON:")
    lines.append(
        clip_truncation_text(completion.text) if completion.text else "(empty)"
    )
    if completion.thinking:
        lines.append("Reasoning:")
        lines.append(clip_truncation_text(completion.thinking))
    return "\n".join(lines)


class OllamaProvider(BaseLLMProvider):
    """Talks to a local Ollama server's /api/generate and /api/tags endpoints."""

    is_local = True
    # GBNF compiled from the `format` field.
    constrained_decoding = "grammar"
    # Ollama splits a thinking model's output into a separate "thinking" field
    # and leaves "response" empty until deliberation ends - bug 40, measured as
    # 4096 tokens producing zero characters. enable_thinking cannot be honoured
    # here without reading that field, so it is refused rather than ignored.
    thinking_channel = "separate_channel"

    def __init__(
        self,
        model: str = "gemma4:12b",
        host: str = "http://localhost:11434",
        timeout: int = 600,  # Increased default timeout to 10 minutes
        num_ctx: int = 16384,  # Reduced default context window for faster fit on 16GB RAM
        max_retries: int = 3,
        temperature: float = 0.0,
        top_p: float = 1.0,
        top_k: int = 0,
        seed: int | None = 0,
        num_predict: int = 8192,
        debug_payloads: bool = False,
    ):
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.max_retries = max_retries
        self.temperature = temperature
        self.top_p = top_p
        self.top_k = top_k
        self.seed = seed
        self.num_predict = num_predict
        self.debug_payloads = debug_payloads
        # Ollama routes a thinking model's chain-of-thought into a separate
        # "thinking" field and leaves "response" empty until the thinking ends.
        # qwen3.5 thinks by default, so an extraction call would spend its whole
        # num_predict budget reasoning and hand back zero characters of JSON.
        # We ask for the answer, not the deliberation. Cleared on the first
        # server that rejects the field, for models that have no thinking mode.
        self._send_think = True
        # Same memory as oMLX: a server that cannot take a JSON-Schema
        # `format` will keep rejecting it, and re-learning that on every
        # chunk costs a request each time.
        self._send_schema = True

    @classmethod
    def is_local_for(cls, settings: "LLMSettings") -> bool:
        return is_this_machine(settings.host)

    @classmethod
    def from_settings(cls, settings: "LLMSettings") -> "OllamaProvider":
        return cls(
            model=settings.model,
            host=settings.host,
            timeout=settings.timeout,
            num_ctx=settings.num_ctx,
            max_retries=settings.max_retries,
            temperature=settings.temperature,
            top_p=settings.top_p,
            top_k=settings.top_k,
            seed=settings.seed,
            num_predict=settings.num_predict,
            debug_payloads=settings.debug_payloads,
        )

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        # Prose tolerates truncation - a cut-off summary is degraded but usable,
        # unlike a cut-off JSON document, which is worthless.
        return self._call(
            prompt, system_prompt, format_spec=None, caller="generate"
        ).text

    def generate_structured(
        self, prompt: str, system_prompt: str = "", schema: dict | None = None
    ) -> dict:
        schema = schema or {}

        # Three tiers, for ONE failure: the server not understanding the format
        # asked for. Each retry re-runs the whole generation, so the ladder must
        # never be climbed for a reason a retry cannot fix.
        #
        # A response truncated at num_predict is exactly such a reason, and used
        # to climb it: the cut-off JSON raised JSONDecodeError, which read as
        # "this server dislikes my schema", so the same prompt ran again under a
        # *looser* format - more likely to run away, not less. Measured at 22
        # minutes per attempt on a real archive, three attempts per chunk.
        # ResponseTruncated now stops at the first one.

        # 1) Best case: constrain sampling with the full JSON Schema.
        if self._send_schema:
            try:
                done = self._call(
                    prompt,
                    system_prompt,
                    format_spec=schema,
                    caller="generate_structured[1/3 schema]",
                )
                return self._parsed_or_refuse(done)
            except _SchemaFormatUnsupported:
                self._send_schema = False
                print(
                    "   schema format rejected by the server, retrying in loose JSON mode"
                )
            except json.JSONDecodeError as e:
                # Worth saying out loud: sampling was grammar-constrained here, so
                # unparseable output means the grammar was not applied at all. The
                # ladder used to climb this silently, and one email paid for three
                # full generations with nothing on screen to say why.
                print(
                    f"   schema-constrained output did not parse ({e}), retrying in loose JSON mode"
                )

        # 2) Older servers / models that choke on a full schema: loose JSON mode.
        try:
            done = self._call(
                prompt,
                system_prompt,
                format_spec="json",
                caller="generate_structured[2/3 json]",
            )
            return self._parsed_or_refuse(done)
        except _SchemaFormatUnsupported:
            print("   loose JSON mode rejected too, retrying free-form")
        except json.JSONDecodeError as e:
            print(f"   loose JSON mode did not parse either ({e}), retrying free-form")

        # 3) Last resort: free-form generation, lenient parse (strip ```json fences).
        done = self._call(
            prompt,
            system_prompt,
            format_spec=None,
            caller="generate_structured[3/3 free-form]",
        )
        try:
            return _lenient_json_parse(done.text, backend="Ollama")
        except json.JSONDecodeError:
            self._refuse_if_truncated(done)
            raise

    def generate_explained(self, prompt: str, system_prompt: str = "") -> Completion:
        """Run a prompt with the thinking channel ON and no schema grammar.

        Diagnostic only, and deliberately not on the production path. Two
        measurements shaped it. With the grammar in force the model emits no
        deliberation at all - the answer is the entire output, and Ollama's
        parser merely mislabels which field it lands in - so a thinking capture
        there returns nothing worth reading. Drop the grammar and the model does
        reason at length, which is the trace worth having but is no longer the
        production path.

        So what this observes is the *prompt*, not the pipeline. That limit is
        the reason this is a separate method rather than a flag on the others.
        """
        return self._call(
            prompt,
            system_prompt,
            format_spec=None,
            think=True,
            caller="generate_explained",
        )

    def _parsed_or_refuse(self, completion: Completion) -> dict:
        """Parse first; a truncation that did not corrupt the answer is not a failure.

        See the note on the oMLX provider's copy: a response can hit the cap
        after closing its JSON, leaving text that is complete and parseable
        while eval_count says the budget ran out. Refusing before parsing threw
        away a good answer that had already been paid for.
        """
        try:
            return parse_object(completion.text, backend="Ollama")
        except json.JSONDecodeError:
            self._refuse_if_truncated(completion)
            raise

    def _refuse_if_truncated(self, completion: Completion) -> None:
        """Stop the fallback ladder when the response was cut off, not malformed."""
        # Two independent signals, because relying on the first alone let a
        # capped generation through on a real run: one message spent 385
        # seconds producing exactly num_predict tokens without done_reason
        # being set to "length", and the pipeline carried on to the next chunk
        # and spent another 370 seconds. eval_count is a count we can check
        # ourselves rather than a classification we have to trust.
        hit_the_cap = (
            bool(self.num_predict) and completion.eval_count >= self.num_predict
        )
        if completion.done_reason != "length" and not hit_the_cap:
            return
        if not completion.text:
            # Not a runaway: a thinking model that never reached its answer.
            # Ollama keeps chain-of-thought in a separate "thinking" field, so
            # the whole budget can burn with "response" still empty.
            cause = (
                "The response was EMPTY, which usually means a thinking model spent the "
                "whole budget reasoning and never started its answer. This provider sends "
                "'think': false to prevent that - if you are seeing this, the server "
                "ignored it. Check that your Ollama is recent enough to honour the field."
            )
        else:
            cause = (
                "Two causes, with opposite remedies. Either the model is repeating "
                "itself, in which case lowering llm.num_predict caps the waste - or the "
                "response was genuinely long, in which case the budget is simply smaller "
                "than a full response needs and RAISING llm.num_predict (with llm.timeout "
                "to match) is the fix. `summarize` warns at startup when the schema's own "
                "limits cannot fit the budget; if you saw that warning, it is the second."
            )
        raise ResponseTruncated(
            f"Ollama stopped at the num_predict limit ({self.num_predict} tokens) with "
            f"{truncated_payload_report(completion)} "
            f"The response is incomplete rather than merely unparseable. Not retrying: "
            f"the prompt and model are unchanged, so another attempt runs away the same "
            f"way under a looser format.\n"
            f"{cause}"
        )

    def unload(self) -> str:
        """Unload via ``keep_alive: 0``, which is Ollama's own idiom for it.

        An empty prompt with keep_alive 0 asks the server to drop the model
        rather than generate anything, so this costs no inference.
        """
        payload = {"model": self.model, "prompt": "", "keep_alive": 0, "stream": False}
        request = urllib.request.Request(
            f"{self.host}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=min(self.timeout, 30)) as response:
                response.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(
                f"Ollama refused to unload {self.model}: {_error_body(e)}"
            ) from e
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError(f"Could not reach Ollama at {self.host}: {e}") from e
        return f"Asked Ollama to release {self.model} (keep_alive 0)."

    def check_health(self) -> None:
        """Verify Ollama is reachable and the configured model is present.

        Meant to be called once before a batch run so a misconfiguration fails in
        the first second instead of on message 200.
        """
        url = f"{self.host}/api/tags"
        req = urllib.request.Request(url)
        try:
            with urlopen(req, timeout=min(self.timeout, 10)) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as e:
            raise RuntimeError(
                f"Failed to connect to Ollama at {self.host}. Is Ollama running?\nError: {e}"
            ) from e
        except (json.JSONDecodeError, OSError) as e:
            raise RuntimeError(
                f"Unexpected response from Ollama at {self.host}: {e}"
            ) from e

        available = {m.get("name", "") for m in data.get("models", [])}
        base_names = {name.split(":", 1)[0] for name in available}
        if (
            self.model not in available
            and self.model.split(":", 1)[0] not in base_names
        ):
            raise RuntimeError(
                f"Model '{self.model}' not found on Ollama at {self.host}.\n"
                f"Run 'ollama pull {self.model}' to download it."
            )

    def _call(
        self,
        prompt: str,
        system_prompt: str,
        format_spec,
        *,
        think: bool = False,
        caller: str = "?",
    ) -> Completion:
        options = {
            "num_ctx": self.num_ctx,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "top_k": self.top_k,
            # Pinned, not inherited. Ollama fills any option we omit from the
            # model's Modelfile, and qwen3.5 ships presence_penalty 1.5 with
            # repeat_penalty 1.1. Those are tuned for chat prose, where saying
            # the same thing twice is a flaw. We ask for grammar-constrained
            # JSON, where repetition is the format: every record repeats the
            # same keys, and the closing braces are the most-repeated tokens in
            # the document. Penalising them pushes probability away from the
            # structure the grammar demands and away from finishing at all.
            # Sampling belongs to this provider, so state all of it.
            "repeat_penalty": 1.0,
            "presence_penalty": 0.0,
            "frequency_penalty": 0.0,
        }
        if self.num_predict:
            options["num_predict"] = self.num_predict
        if self.seed is not None:
            options["seed"] = self.seed
        payload = {
            "model": self.model,
            "prompt": prompt,
            "system": system_prompt,
            "stream": False,
            "options": options,
        }
        if format_spec is not None:
            payload["format"] = format_spec
        if think:
            payload["think"] = True
        elif self._send_think:
            payload["think"] = False

        if self.debug_payloads:
            print(describe_payload(caller, payload), flush=True)

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._post(payload)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    # Deterministic, not transient - never retry, and preserve the actionable message.
                    raise RuntimeError(
                        f"Ollama returned 404 Not Found for model '{self.model}'.\n"
                        f"Run 'ollama pull {self.model}' to download it.\n"
                        f"Server response: {_error_body(e)}"
                    ) from e
                if e.code == 400:
                    body = _error_body(e)
                    if "think" in payload and "think" in body.lower():
                        # This model has no thinking mode to turn off. Drop the
                        # field for the rest of the session and retry at once -
                        # checked before the schema branch, because otherwise a
                        # rejected `think` reads as a rejected schema and sends
                        # the whole fallback ladder after a non-existent problem.
                        self._send_think = False
                        payload.pop("think")
                        continue
                    if isinstance(format_spec, dict):
                        # Likely an older Ollama that doesn't understand a full JSON-Schema 'format'.
                        raise _SchemaFormatUnsupported() from e
                    raise RuntimeError(f"Ollama HTTP 400 Error: {body}") from e
                if (
                    e.code not in _RETRYABLE_HTTP_STATUSES
                    or attempt == self.max_retries
                ):
                    raise RuntimeError(
                        f"Ollama HTTP {e.code} Error: {_error_body(e)}"
                    ) from e
                last_exc = e
            except urllib.error.URLError as e:
                if attempt == self.max_retries:
                    raise RuntimeError(
                        f"Failed to connect to Ollama at {self.host}. Is Ollama running on"
                        f" port 11434?\nError: {e}"
                    ) from e
                last_exc = e
            except TimeoutError as e:
                # MUST stay above the `except OSError` clause below.
                # TimeoutError subclasses OSError, so clause order is the only
                # thing keeping a timeout out of the retry ladder - swap these
                # two and the hours-long hang described below comes straight
                # back. test_read_phase_timeout_is_not_retried fails if they
                # are reordered; it is guarding this comment, not decorating it.
                #
                # Deliberately NOT retried. A read-phase timeout means the
                # generation exceeded its budget; running it again spends the
                # same budget on the same work, so max_retries turns one slow
                # message into timeout x (max_retries + 1) of wall clock. Seen
                # in practice: a single message held a run for hours.
                raise RuntimeError(
                    f"Ollama did not respond within {self.timeout}s. The model is "
                    f"generating too slowly for this budget, or has run away - raise "
                    f"llm.timeout, lower llm.num_ctx, or lower llm.num_predict."
                ) from e
            except OSError as e:
                # Connect-phase failures are already OSErrors wrapped as URLError by
                # urllib and handled above; this catches what urlopen does NOT wrap -
                # a timeout or a reset raised while reading the response body
                # (`response.read()` in _post), which is otherwise a bare exception
                # after exactly one attempt. Genuinely transient socket failures only:
                # if the model itself is just slow and legitimately exceeds
                # ``self.timeout``, retrying re-runs the same generation from scratch
                # and can only make a slow response slower.
                if attempt == self.max_retries:
                    raise RuntimeError(
                        f"Timed out or lost the connection while waiting for Ollama at "
                        f"{self.host} (timeout={self.timeout}s).\nError: {e}"
                    ) from e
                last_exc = e

            time.sleep(_backoff_delay(attempt))

        # Unreachable in practice (loop always returns or raises), but keeps mypy/readers happy.
        raise RuntimeError(
            f"Ollama request failed after {self.max_retries} retries"
        ) from last_exc

    def _post(self, payload: dict) -> Completion:
        """Ollama reports done_reason "length" when it hit num_predict."""
        url = f"{self.host}/api/generate"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(req, timeout=self.timeout) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            completion = Completion(
                text=(res_data.get("response") or "").strip(),
                thinking=(res_data.get("thinking") or "").strip(),
                done_reason=str(res_data.get("done_reason", "") or ""),
                eval_count=int(res_data.get("eval_count") or 0),
                field_lengths=payload_field_lengths(res_data),
                usage_counts=token_usage_fields(res_data),
            )
            self.last_completion_tokens = completion.eval_count
            # eval_duration is the generation alone, in nanoseconds; Ollama
            # reports the weight load separately as load_duration.
            self.last_generation_seconds = (
                float(res_data.get("eval_duration") or 0) / 1e9
            )
            # The `response` every tier parses (the free-form tier strips a
            # code fence first) and the `thinking` field beside it.
            self.last_response_text = completion.text
            self.last_thinking_text = completion.thinking
            return completion
