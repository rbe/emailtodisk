from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from .base import BaseLLMProvider
from .ollama import OllamaProvider
from .omlx import OMLXProvider
from .openai_provider import OpenAIProvider
from .podman_host import url_from_here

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
    call. Feature 35 opens the gate only on ``--remote PROVIDER``, a per-run
    flag; a config.json value or environment variable cannot.
    """


def create_provider(settings: "LLMSettings") -> BaseLLMProvider:
    """Build the configured provider, enforcing the local-only privacy gate.

    Refuses to construct any provider that isn't local for these settings
    (either the provider class itself is inherently remote, like OpenAI, or -
    for Ollama - the configured host isn't this machine) unless
    ``settings.allow_remote_providers`` is explicitly True. That flag is set
    only by ``--remote`` for a single invocation: it is not a default, not a
    config.json value, and not an environment variable.

    A local failure does not retry hosted. Escalating because something broke
    would send the archive off-machine as a consequence of an error.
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
            "This pipeline processes sensitive personal correspondence that must "
            "never leave the machine unless this run asks otherwise. Local inference "
            "is the default: Ollama on localhost is not a convenience, it is the "
            "requirement.\n"
            "If you understand and accept that correspondence will leave this machine, "
            f"pass --remote {settings.provider} on this command. That flag is per-run: "
            "it is not a default and will not stick. A config.json or environment "
            "value cannot open this gate."
        )

    if is_local:
        settings = replace(settings, host=url_from_here(settings.host))
    provider = provider_cls.from_settings(settings)
    # Stamped here rather than recomputed at analysis time, so what lands in
    # analysis.json is the verdict this gate actually reached for the settings
    # that built this provider - not what configuration claims later.
    # ``inference_host`` is the URL the provider will call, which can differ
    # from ``settings.host`` when ``--remote openai`` rewrites the Ollama
    # default to api.openai.com.
    provider.inference_provider = settings.provider
    provider.inference_host = getattr(provider, "host", None) or settings.host
    provider.inference_local = is_local
    if not is_local:
        _announce_remote(provider.inference_provider, provider.inference_host)
    return provider


def _announce_remote(provider: str, host: str) -> None:
    """Loud, naming the host, un-suppressible. Opening the gate must be at
    least as legible as refusing it. ``print`` is the project's user-output
    channel; there is no quiet flag, and this must not grow one."""
    print(
        "⚠️  REMOTE INFERENCE: correspondence will leave this machine.\n"
        f"    provider={provider}  host={host}\n"
        "    This run asked for a remote provider; that is not a default and will not stick.\n"
        "    Every analysis.json records inference_local=false for this run.\n"
        "    Scope it: --archive-dir for one folder, --only-kind for units holding a given kind.",
        flush=True,
    )
