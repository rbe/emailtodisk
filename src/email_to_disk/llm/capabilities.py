"""What each kind of model server can do, by the provider that the AI service names.

Read from resolved settings (`factory.resolve_model`). An empty provider means
that nobody asked the service, and then nothing is claimed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings

OLLAMA = "ollama"
OPENAI_COMPAT = "openai-compat"
ANTHROPIC = "anthropic"


def constrained_decoding(settings: "LLMSettings") -> str:
    """How the server holds an answer to a schema, at its best.

    "grammar"      - sampling is constrained; malformed output is impossible
    "best_effort"  - the schema is passed along and may be ignored
    "none"         - nothing is known about the server
    """
    if not settings.provider:
        return "none"
    return "best_effort" if settings.allow_remote_providers else "grammar"


def can_think(settings: "LLMSettings") -> bool:
    """Whether ``llm.enable_thinking`` reaches the model.

    A cloud provider with the API of OpenAI has no common field for it, so the
    AI service sends none.
    """
    return not (settings.provider == OPENAI_COMPAT and settings.allow_remote_providers)


def ignored_settings(settings: "LLMSettings") -> list[str]:
    """Configured values that do not reach this model, for the caller to report.

    A setting that silently does nothing is worse than one that is refused.
    """
    ignored: list[str] = []
    if settings.enable_thinking and not can_think(settings):
        ignored.append(
            "llm.enable_thinking is set, but this cloud AI has no switch for "
            "reasoning, so it is ignored"
        )
    if settings.provider == ANTHROPIC:
        ignored.append(
            "Anthropic takes no llm.temperature, llm.top_p, llm.top_k, or llm.seed, "
            "so two runs can give different records"
        )
    elif settings.provider == OPENAI_COMPAT and settings.top_k:
        ignored.append(
            f"llm.top_k is {settings.top_k}, but the API of OpenAI has no top_k "
            "field, so it is ignored"
        )
    return ignored
