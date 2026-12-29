"""The AI service for tests, without a network and without a model.

``FakeAiService`` stands in for ``llm.ai_service.AiService``: it says which model
answers, gives the replies it was built with, and keeps each question.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import Any

from email_to_disk.analysis.analyzers.structured import system_prompt_for
from email_to_disk.analysis.prompts import prompt_id
from email_to_disk.llm.ai_service import AiServiceRefusal, ModelInUse
from email_to_disk.llm.service_provider import AiServiceProvider
from email_to_disk.settings import LLMSettings, PipelineSettings

LOCAL_OLLAMA = ModelInUse("ollama", "qwen3:8b", "127.0.0.1:11434", external=False)
LOCAL_OMLX = ModelInUse("openai-compat", "qwen", "127.0.0.1:8000", external=False)
CLOUD_OPENAI = ModelInUse("openai-compat", "gpt", "api.openai.com", external=True)
CLOUD_ANTHROPIC = ModelInUse("anthropic", "claude", "api.anthropic.com", external=True)


def answer(
    text: str,
    reasoning: str = "",
    tokens: int = 5,
    finish: str = "stop",
    model: str = LOCAL_OLLAMA.model,
    **usage: Any,
) -> dict:
    """The body of one answer of ``POST /v1/chat/completions``."""
    message = {"role": "assistant", "content": text}
    if reasoning:
        message["reasoning_content"] = reasoning
    return {
        "model": model,
        "choices": [{"message": message, "finish_reason": finish}],
        "usage": {"completion_tokens": tokens, "generation_seconds": 1.0, **usage},
    }


def refusal(provider_status: int | None, code: str = "provider-error") -> Exception:
    """The model server refused with ``provider_status``."""
    return AiServiceRefusal(
        f"The model server refused. Its HTTP status is {provider_status}.",
        status=502,
        code=code,
        provider_status=provider_status,
    )


class FakeAiService:
    """Answers with ``replies`` in order; the last one stays. An exception is raised."""

    def __init__(
        self,
        replies: Iterable[dict | Exception] = (),
        in_use: ModelInUse = LOCAL_OLLAMA,
    ):
        self.replies = list(replies)
        self.in_use = in_use
        self.questions: list[dict] = []
        self.owner_actions: list[bool] = []

    def model_in_use(self) -> ModelInUse:
        return self.in_use

    def answer(self, question: dict, *, by_owner: bool, timeout: int) -> dict:
        self.questions.append(question)
        self.owner_actions.append(by_owner)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def unload(self) -> str:
        return self.in_use.model


def provider_with(
    *replies: dict | Exception, in_use: ModelInUse = LOCAL_OLLAMA, **llm: Any
) -> AiServiceProvider:
    """A provider that asks a fake service. ``provider.service`` keeps the questions."""
    settings = replace(
        LLMSettings(**{"timeout": 5, **llm}),
        provider=in_use.provider,
        model=in_use.model,
        host=in_use.host,
        allow_remote_providers=in_use.external,
    )
    return AiServiceProvider(FakeAiService(replies, in_use), in_use, settings)


def stored_prompt_id(settings: PipelineSettings) -> str:
    """The id that ``summarize`` stores with a unit when a model of Ollama answers."""
    return prompt_id(
        system_prompt_for(settings),
        settings.analysis.prompt_dir or None,
        settings=settings,
    )
