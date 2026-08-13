from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings


class BaseLLMProvider(ABC):
    """Contract every provider must satisfy.

    ``is_local`` is a privacy marker, not a technical one: it tells
    ``email_to_disk.llm.factory.create_provider`` whether this provider class can
    ever keep data on this machine. Subclasses default to False (untrusted) and
    must opt in explicitly. Providers whose locality also depends on runtime
    configuration (e.g. a configurable host) should override ``is_local_for``.
    """

    is_local: bool = False

    @classmethod
    def is_local_for(cls, settings: "LLMSettings") -> bool:
        """Per-configuration locality check, used by the factory's privacy gate.

        Default just returns the class-level ``is_local`` flag. Override this
        when locality depends on settings (see OllamaProvider, which is only
        local when ``settings.host`` is a loopback address).
        """
        return cls.is_local

    @classmethod
    def from_settings(cls, settings: "LLMSettings") -> "BaseLLMProvider":
        """Build a provider instance from resolved LLMSettings."""
        raise NotImplementedError(f"{cls.__name__} does not implement from_settings()")

    @abstractmethod
    def generate(self, prompt: str, system_prompt: str = "") -> str:
        """Free-form text generation."""

    @abstractmethod
    def generate_structured(self, prompt: str, system_prompt: str = "", schema: dict | None = None) -> dict:
        """Generation constrained to a JSON Schema, returned as a parsed dict.

        Implementations should make a best effort to honour ``schema`` and fall
        back gracefully (looser JSON mode, then lenient parsing) if the backend
        can't constrain sampling to the full schema.
        """

    def generate_explained(self, prompt: str, system_prompt: str = ""):
        """Run a prompt with the backend's thinking channel on, for diagnosis.

        Not part of the pipeline: nothing in ``export -> convert -> summarize``
        may call this. It exists so a prompt can be debugged by reading the
        model's own reasoning instead of inferring it from output statistics.

        Optional, because a thinking channel is a backend feature rather than a
        contract. Providers that have none should leave this alone; the caller
        is expected to catch NotImplementedError and say so.
        """
        raise NotImplementedError(
            f"{type(self).__name__} does not expose a thinking channel, so there is "
            "no reasoning to capture. This is a diagnostic for local Ollama models."
        )

    def check_health(self) -> None:
        """Preflight check: verify the backend is reachable and configured correctly.

        Default is a no-op so stub/remote providers don't need one. Raises
        RuntimeError with an actionable message on failure. Intended to be called
        once before a batch run, not per-request.
        """
