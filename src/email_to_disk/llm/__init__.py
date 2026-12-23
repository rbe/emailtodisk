"""LLM provider layer: abstraction, local-only enforcement, and chunking.

Kept as a package (rather than a single llm.py) so the concerns are
separable, but `from email_to_disk.llm import X` keeps working for every name
that existed on the old flat module plus the new factory/chunking additions.
"""

from .base import BaseLLMProvider
from .chunking import (
    compute_chunk_budget,
    estimate_tokens,
    map_reduce,
    reduce_all,
    split_text,
)
from .factory import (
    PROVIDER_REGISTRY,
    RemoteProviderNotAllowedError,
    UnknownProviderError,
    create_provider,
)
from .ollama import OllamaProvider
from .transport import is_loopback_host
from .omlx import OMLXProvider
from .openai_provider import OpenAIProvider

__all__ = [
    "BaseLLMProvider",
    "OllamaProvider",
    "OMLXProvider",
    "OpenAIProvider",
    "create_provider",
    "is_loopback_host",
    "PROVIDER_REGISTRY",
    "RemoteProviderNotAllowedError",
    "UnknownProviderError",
    "estimate_tokens",
    "compute_chunk_budget",
    "split_text",
    "map_reduce",
    "reduce_all",
]
