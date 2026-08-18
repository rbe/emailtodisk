from __future__ import annotations

from typing import TYPE_CHECKING

from .base import BaseLLMProvider
from .ollama import OllamaProvider
from .omlx import OMLXProvider
from .openai_provider import OpenAIProvider

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings

# Name -> provider class. Adding a new provider is one line here (plus the
# class itself); it still goes through the local-only gate in create_provider.
PROVIDER_REGISTRY: dict[str, type[BaseLLMProvider]] = {
    "ollama": OllamaProvider,
    "omlx": OMLXProvider,
    "openai": OpenAIProvider,
}


class UnknownProviderError(ValueError):
    pass


class RemoteProviderNotAllowedError(RuntimeError):
    """Raised when a non-local provider is requested without an explicit opt-in.

    This is the structural guard against accidentally shipping sensitive mail
    content to a hosted API: it fires at construction time, before any prompt
    is built, so there is no code path that silently "falls back" to a remote
    call.
    """


def create_provider(settings: "LLMSettings") -> BaseLLMProvider:
    """Build the configured provider, enforcing the local-only privacy gate.

    Refuses to construct any provider that isn't local for these settings
    (either the provider class itself is inherently remote, like OpenAI, or -
    for Ollama - the configured host isn't loopback) unless
    ``settings.allow_remote_providers`` is explicitly True. This is deliberately
    a hard error, not a warning: this pipeline processes sensitive personal
    correspondence that must never leave the machine, and a misconfigured
    ``host`` pointing at someone else's Ollama is exactly the leak this guards
    against.
    """
    provider_cls = PROVIDER_REGISTRY.get(settings.provider)
    if provider_cls is None:
        raise UnknownProviderError(
            f"Unknown LLM provider '{settings.provider}'. Available: {sorted(PROVIDER_REGISTRY)}"
        )

    is_local = provider_cls.is_local_for(settings)

    if not is_local and not settings.allow_remote_providers:
        raise RemoteProviderNotAllowedError(
            f"Refusing to construct provider '{settings.provider}' (host={settings.host!r}): "
            "it is not local to this machine.\n"
            "This pipeline processes sensitive personal correspondence, and the hard project "
            "requirement is that content must never leave the machine - Ollama on "
            "localhost is not a convenience default, it is a requirement.\n"
            "If you understand and accept the risk of a remote/hosted provider, set "
            "llm.allow_remote_providers=true in config.json (or "
            "EMAIL_TO_DISK_LLM_ALLOW_REMOTE=1) explicitly."
        )

    provider = provider_cls.from_settings(settings)
    # Stamped here rather than recomputed at analysis time, so what lands in
    # analysis.json is the verdict this gate actually reached for the settings
    # that built this provider - not what configuration claims later.
    provider.inference_provider = settings.provider
    provider.inference_host = settings.host
    provider.inference_local = is_local
    return provider
