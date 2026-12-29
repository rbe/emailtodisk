from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from .ai_service import AiService, ModelInUse
from .base import BaseLLMProvider
from .service_provider import AiServiceProvider

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings, PipelineSettings


class RemoteProviderNotAllowedError(RuntimeError):
    """The model of the AI service is not on this machine, and the run did not ask for that.

    The structural guard against sending correspondence to a hosted model: it
    fires before any prompt is built. ``--remote`` opens it for one run. A
    config.json value or an environment variable cannot.
    """


class RemoteProviderNotSetUpError(RuntimeError):
    """``--remote`` was passed, and the model of the AI service is on this machine."""


def resolve_model(
    settings: "LLMSettings", service: AiService | None = None
) -> "LLMSettings":
    """``settings`` with the provider, the model, and the host that the AI service uses.

    Asks for the status only and enforces the local-only privacy gate on it. The
    answer ``external`` of the service decides, never the look of an address: the
    service is on this machine whoever answers behind it.
    """
    in_use = (service or AiService.from_environment()).model_in_use()
    _enforce_gate(settings, in_use)
    return _with_model(settings, in_use)


def create_provider(settings: "LLMSettings") -> BaseLLMProvider:
    """The model of the AI service for one run, behind the local-only privacy gate.

    A failure of a local model is never answered by a hosted one, here or in the
    service: that would send the archive off the machine because of an error.
    """
    service = AiService.from_environment()
    in_use = service.model_in_use()
    _enforce_gate(settings, in_use)
    provider = AiServiceProvider(service, in_use, _with_model(settings, in_use))
    # Stamped here rather than worked out at analysis time, so what lands in
    # analysis.json is the verdict that this gate reached.
    provider.inference_provider = in_use.provider
    provider.inference_host = in_use.host
    provider.inference_local = not in_use.external
    if in_use.external:
        _announce_remote(in_use)
    return provider


def settings_of(llm: object, settings: "PipelineSettings") -> "PipelineSettings":
    """``settings`` with the model that ``llm`` asks, for what a run prints and stores."""
    resolved = getattr(llm, "settings", None)
    return settings if resolved is None else replace(settings, llm=resolved)


def _with_model(settings: "LLMSettings", in_use: ModelInUse) -> "LLMSettings":
    return replace(
        settings, provider=in_use.provider, model=in_use.model, host=in_use.host
    )


def _enforce_gate(settings: "LLMSettings", in_use: ModelInUse) -> None:
    if in_use.external and not settings.allow_remote_providers:
        raise RemoteProviderNotAllowedError(
            f"Refusing to ask {in_use}: it is not on this machine.\n"
            "The AI service uses the cloud AI for corpus. This pipeline processes "
            "sensitive personal correspondence that must never leave the machine unless "
            "this run asks otherwise.\n"
            "Turn off the cloud AI for emailtodisk in the AI settings to use the local "
            "model. If you accept that correspondence will leave this machine, pass "
            "--remote on this command. That flag is per-run: it is not a default and "
            "will not stick. A config.json or environment value cannot open this gate."
        )
    if settings.allow_remote_providers and not in_use.external:
        raise RemoteProviderNotSetUpError(
            f"--remote was passed, and the AI service uses {in_use} on this machine.\n"
            "Turn on the cloud AI for emailtodisk in the AI settings, or leave out "
            "--remote."
        )


def _announce_remote(in_use: ModelInUse) -> None:
    """Loud, naming the host, un-suppressible. Opening the gate must be at
    least as legible as refusing it. ``print`` is the project's user-output
    channel; there is no quiet flag, and this must not grow one."""
    print(
        "⚠️  REMOTE INFERENCE: correspondence will leave this machine.\n"
        f"    provider={in_use.provider}  model={in_use.model}  host={in_use.host}\n"
        "    This run asked for it with --remote; that is not a default and will not stick.\n"
        "    Every analysis.json records inference_local=false for this run.\n"
        "    Scope it: --archive-dir for one folder, --only-kind for units holding a given kind.",
        flush=True,
    )
