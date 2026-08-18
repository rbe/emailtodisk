from __future__ import annotations

import os
from typing import TYPE_CHECKING

from .base import BaseLLMProvider

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings


class OpenAIProvider(BaseLLMProvider):
    """Disabled-by-default seam for a hosted provider. NOT implemented.

    This exists only to demonstrate that the provider registry is open for
    extension. It is marked ``is_local = False``, so
    ``email_to_disk.llm.factory.create_provider`` refuses to construct it unless
    ``LLMSettings.allow_remote_providers`` is explicitly set - and even then it
    raises NotImplementedError on use. Sending sensitive mail content to a
    hosted API is opt-in and out of scope for this project; do not implement a
    working client here without deliberately revisiting that decision.
    """

    is_local = False

    def __init__(self, api_key: str = "", model: str = "gpt-4o"):
        self.api_key = api_key
        self.model = model

    @classmethod
    def from_settings(cls, settings: "LLMSettings") -> "OpenAIProvider":
        return cls(api_key=os.environ.get("OPENAI_API_KEY", ""), model=settings.model)

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        raise NotImplementedError(
            "OpenAI provider configured, but API client not implemented."
        )

    def generate_structured(self, prompt: str, system_prompt: str = "", schema: dict | None = None) -> dict:
        raise NotImplementedError(
            "OpenAI provider configured, but API client not implemented."
        )
