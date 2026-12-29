"""LLM provider layer: the AI service, local-only enforcement, and chunking."""

from .base import BaseLLMProvider
from .chunking import (
    compute_chunk_budget,
    estimate_tokens,
    map_reduce,
    reduce_all,
    split_text,
)
from .factory import (
    RemoteProviderNotAllowedError,
    RemoteProviderNotSetUpError,
    create_provider,
    resolve_model,
    settings_of,
)
from .service_provider import AiServiceProvider, ModelChanged
from .transport import is_loopback_host

__all__ = [
    "AiServiceProvider",
    "BaseLLMProvider",
    "ModelChanged",
    "RemoteProviderNotAllowedError",
    "RemoteProviderNotSetUpError",
    "compute_chunk_budget",
    "create_provider",
    "estimate_tokens",
    "is_loopback_host",
    "map_reduce",
    "reduce_all",
    "resolve_model",
    "settings_of",
    "split_text",
]
