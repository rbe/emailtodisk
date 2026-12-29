"""The model of the AI service, as the pipeline asks it.

One class for each model, local or hosted: the AI service speaks to Ollama, to a
server with the API of OpenAI such as oMLX, and to Anthropic. ``corpus`` states
every sampling value itself, whoever answers.
"""

from __future__ import annotations

import json
import random
import time
from typing import TYPE_CHECKING

from .ai_service import (
    AiService,
    AiServiceError,
    AiServiceRefusal,
    AiServiceTimeout,
    AiServiceUnreachable,
    ModelInUse,
)
from .base import BaseLLMProvider, SchemaFormatUnsupported, parse_object
from .capabilities import can_think
from .completion import (
    Completion,
    ResponseTruncated,
    lenient_json_parse,
    payload_field_lengths,
    token_usage_fields,
    truncated_payload_report,
)
from .debug import describe_payload
from .thinking import ask_as_configured, check_thinking, hit_the_cap

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings

HEALTH_PROMPT = "Answer with the one word: OK"
HEALTH_TOKENS = 16

_THINKING_REMEDY = (
    "Ollama: use 0.34.4 or newer, and a model that can think. 'ollama show MODEL' "
    "lists 'thinking' under Capabilities. oMLX: open the settings of the model on its "
    "admin page, choose its Reasoning Parser, for example qwen_3_5 or gemma_4, and "
    "restart oMLX."
)


def _backoff_delay(attempt: int, base: float = 0.5, cap: float = 20.0) -> float:
    """Exponential backoff with full jitter: uniform(0, min(cap, base * 2**attempt))."""
    return random.uniform(0, min(cap, base * (2**attempt)))


def _schema_format(schema: dict) -> dict:
    return {
        "type": "json_schema",
        "json_schema": {"name": "extraction", "strict": True, "schema": schema},
    }


class ModelChanged(RuntimeError):
    """The AI settings changed while a run was asking."""


class AiServiceProvider(BaseLLMProvider):
    """Asks the model that the AI service had for ``corpus`` when the run began."""

    def __init__(self, service: AiService, in_use: ModelInUse, settings: "LLMSettings"):
        self.service = service
        self.in_use = in_use
        #: The settings of the run with the provider, model, and host of the service.
        self.settings = settings
        self.model = in_use.model
        self.timeout = settings.timeout
        self.num_ctx = settings.num_ctx
        self.max_retries = settings.max_retries
        self.temperature = settings.temperature
        self.top_p = settings.top_p
        self.top_k = settings.top_k
        self.seed = settings.seed
        self.num_predict = settings.num_predict
        self.debug_payloads = settings.debug_payloads
        self.enable_thinking = settings.enable_thinking and can_think(settings)
        # Cleared on the first server that rejects the field, for models that
        # have no thinking mode.
        self._send_think = True
        # A server that cannot take a JSON Schema keeps rejecting it, and
        # learning that again on every chunk costs a request each time.
        self._send_schema = True

    # -- public interface ---------------------------------------------------

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        # Prose tolerates truncation: a cut-off summary is degraded but usable,
        # unlike a cut-off JSON document, which is worthless.
        return self._ask(prompt, system_prompt, None, caller="generate").text

    def generate_structured(
        self, prompt: str, system_prompt: str = "", schema: dict | None = None
    ) -> dict:
        # Three tiers, for ONE failure: the server not understanding the format
        # asked for. Each step runs the whole generation again, so the ladder
        # must never be climbed for a reason another step cannot fix. A response
        # cut off at num_predict is such a reason: ResponseTruncated stops at
        # the first tier. Measured before that at 22 minutes per attempt.
        if schema and self._send_schema:
            try:
                done = self._ask(
                    prompt,
                    system_prompt,
                    _schema_format(schema),
                    caller="generate_structured[1/3 json_schema]",
                )
                return self._parsed_or_refuse(done)
            except SchemaFormatUnsupported:
                self._send_schema = False
                print(
                    "   schema format rejected by the model server, retrying in JSON mode"
                )
            except json.JSONDecodeError as e:
                # Sampling was constrained here, so output that does not parse
                # means that the grammar was not applied. Said out loud: one
                # email once paid for three generations with nothing on screen.
                print(
                    f"   schema-constrained output did not parse ({e}), retrying in JSON mode"
                )

        try:
            done = self._ask(
                prompt,
                system_prompt,
                {"type": "json_object"},
                caller="generate_structured[2/3 json_object]",
            )
            return self._parsed_or_refuse(done)
        except SchemaFormatUnsupported:
            print("   JSON mode rejected too, retrying free-form")
        except json.JSONDecodeError as e:
            print(f"   JSON mode did not parse either ({e}), retrying free-form")

        done = self._ask(
            prompt, system_prompt, None, caller="generate_structured[3/3 free-form]"
        )
        try:
            return lenient_json_parse(done.text, backend=self._name)
        except RuntimeError:
            self._refuse_if_truncated(done)
            raise

    def generate_explained(self, prompt: str, system_prompt: str = "") -> Completion:
        """Run a prompt with thinking ON and no schema grammar, for ``--explain``.

        Diagnostic only, and not on the production path. What it observes is the
        prompt and not the pipeline, which is why it is a method of its own.

        A server without a reasoning parser leaves the deliberation in the
        answer. It is reported as the reasoning, because that is what it is.
        """
        done = self._call(
            prompt, system_prompt, None, think=True, caller="generate_explained"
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
        """Have the model server release the model. Costs no inference."""
        if self.in_use.external:
            raise NotImplementedError(
                f"{self.in_use} is a cloud AI, which holds no memory of this machine."
            )
        return f"Asked {self.in_use.provider} to release {self.service.unload()}."

    def check_health(self) -> None:
        """Ask one small question, so that a run fails in the first second.

        The AI service cannot say whether the model server runs, so only an
        answer proves it. The model that this loads is the one the run needs.
        """
        if self.enable_thinking:
            check_thinking(
                self,
                lambda prompt, schema: self._call(
                    prompt,
                    "",
                    _schema_format(schema),
                    think=True,
                    caller="check_health[thinking]",
                ),
                _THINKING_REMEDY,
            )
            return
        configured, self.num_predict = self.num_predict, HEALTH_TOKENS
        try:
            self._call(HEALTH_PROMPT, "", None, caller="check_health")
        finally:
            self.num_predict = configured

    # -- internals ----------------------------------------------------------

    @property
    def _name(self) -> str:
        return str(self.in_use)

    def _ask(
        self, prompt: str, system_prompt: str, response_format, *, caller: str
    ) -> Completion:
        """One call with ``llm.enable_thinking`` applied."""
        return ask_as_configured(
            self,
            lambda think: self._call(
                prompt, system_prompt, response_format, think=think, caller=caller
            ),
        )

    def _question(
        self, prompt: str, system_prompt: str, response_format, think: bool
    ) -> dict:
        messages = [{"role": "user", "content": prompt}]
        if system_prompt:
            messages.insert(0, {"role": "system", "content": system_prompt})
        question: dict = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "num_ctx": self.num_ctx,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "top_k": self.top_k,
            # Pinned, not inherited. Ollama fills any option we omit from the
            # model's Modelfile, and qwen3.5 ships presence_penalty 1.5 with
            # repeat_penalty 1.1. Those are tuned for chat prose. We ask for
            # JSON, where repetition is the format: every record repeats the
            # same keys, and penalising the closing braces pushes the model
            # away from finishing at all. So corpus states all of the sampling.
            "repeat_penalty": 1.0,
            "presence_penalty": 0.0,
            "frequency_penalty": 0.0,
        }
        if self.num_predict:
            question["max_tokens"] = self.num_predict
        if self.seed is not None:
            question["seed"] = self.seed
        if response_format is not None:
            question["response_format"] = response_format
        # Always stated, never left to the model: qwen3.5 reasons by default and
        # can spend the whole num_predict budget on it.
        if think or self._send_think:
            question["think"] = think
        return question

    def _call(
        self,
        prompt: str,
        system_prompt: str,
        response_format,
        *,
        think: bool = False,
        caller: str = "?",
    ) -> Completion:
        question = self._question(prompt, system_prompt, response_format, think)
        if self.debug_payloads:
            print(describe_payload(caller, question), flush=True)
        try:
            return self._send(question)
        except AiServiceRefusal as e:
            if e.provider_status != 400:
                raise
            refused = e
        # The service does not repeat what the model server said, so which field
        # it refused is found by leaving one out. `think` first: read as a
        # refused schema, it would send the whole ladder after a schema that the
        # server was happy with.
        if question.get("think") is False:
            without = {k: v for k, v in question.items() if k != "think"}
            try:
                done = self._send(without)
            except AiServiceRefusal as e:
                if e.provider_status != 400:
                    raise
            else:
                self._send_think = False
                return done
        if response_format is not None:
            raise SchemaFormatUnsupported() from refused
        raise refused

    def _send(self, question: dict) -> Completion:
        """One question, asked again only after a failure that can pass."""
        for attempt in range(self.max_retries + 1):
            try:
                self._require_same_model()
                return self._completion(
                    self.service.answer(
                        question, by_owner=self.in_use.external, timeout=self.timeout
                    )
                )
            except AiServiceTimeout as e:
                # NOT asked again. The generation used up its budget, and the
                # same work would use up the same budget once more: a single
                # message once held a run for hours.
                raise RuntimeError(
                    f"{self._name} did not answer within {self.timeout}s. The model is "
                    f"generating too slowly for this budget, or has run away - raise "
                    f"llm.timeout, lower llm.num_ctx, or lower llm.num_predict."
                ) from e
            except AiServiceUnreachable:
                if attempt == self.max_retries:
                    raise
            except AiServiceRefusal as e:
                if not e.is_transient or attempt == self.max_retries:
                    raise
            time.sleep(_backoff_delay(attempt))
        raise AssertionError("the loop returns or raises")

    def _require_same_model(self) -> None:
        """What a unit records about its model must be true for each question of it."""
        try:
            now = self.service.model_in_use()
        except AiServiceTimeout as e:
            # No question was sent, so this one can be asked again.
            raise AiServiceUnreachable(str(e)) from e
        if now != self.in_use:
            raise ModelChanged(
                f"The AI settings changed during this run: it began with {self.in_use}, "
                f"and now {now} would answer. Run the command again."
            )

    def _completion(self, answer: dict) -> Completion:
        choices = answer.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            raise AiServiceError("The AI service sent an answer without a message.")
        if answer.get("model") != self.model:
            raise ModelChanged(
                f"{answer.get('model')} answered, and this run began with {self.in_use}. "
                "Run the command again."
            )
        usage = answer.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        completion = Completion(
            text=str(message.get("content") or "").strip(),
            thinking=str(message.get("reasoning_content") or "").strip(),
            done_reason=str(choice.get("finish_reason") or ""),
            eval_count=int(usage.get("completion_tokens") or 0),
            field_lengths=payload_field_lengths(message),
            usage_counts=token_usage_fields(usage),
        )
        self.last_completion_tokens = completion.eval_count
        # The generation alone, without the time that the model took to load.
        self.last_generation_seconds = float(usage.get("generation_seconds") or 0.0)
        self.last_response_text = completion.text
        self.last_thinking_text = completion.thinking
        return completion

    def _parsed_or_refuse(self, completion: Completion) -> dict:
        """Parse first; a truncation that did not corrupt the answer is not a failure.

        A response can hit the cap *after* closing its JSON, padding to the limit
        with whitespace, so the text is complete while the token count says that
        the budget ran out. Refusing before parsing once threw away an answer
        that had cost 37 minutes.
        """
        try:
            return parse_object(completion.text, backend=self._name)
        except json.JSONDecodeError:
            self._refuse_if_truncated(completion)
            raise

    def _refuse_if_truncated(self, completion: Completion) -> None:
        """Stop the fallback ladder when the response was cut off, not malformed."""
        if not hit_the_cap(completion, self.num_predict):
            return
        if completion.text:
            cause = (
                "Two causes, with opposite remedies. Either the model is repeating "
                "itself, in which case lowering llm.num_predict caps the waste - or the "
                "response was genuinely long, in which case RAISING llm.num_predict (with "
                "llm.timeout to match) is the fix. `summarize` warns at startup when the "
                "schema's own limits cannot fit the budget; if you saw that warning, it "
                "is the second."
            )
        else:
            cause = (
                "The response was EMPTY, which usually means a thinking model spent the "
                "whole budget reasoning and never started its answer. The request said "
                "that the model must not think, so the model server ignored that. Check "
                "that it is recent enough."
            )
        raise ResponseTruncated(
            f"{self._name} stopped at the num_predict limit ({self.num_predict} tokens) "
            f"after {completion.eval_count} generated token(s), finish_reason="
            f"{completion.done_reason or 'unset'!r}, with "
            f"{truncated_payload_report(completion)}\n"
            f"Not retrying: the prompt and model are unchanged, so another attempt runs "
            f"away the same way under a looser format.\n"
            f"{cause}"
        )
