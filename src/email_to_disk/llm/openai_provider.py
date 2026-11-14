"""Hosted OpenAI-compatible API. Always remote; the gate opens per run.

This class exists to talk to api.openai.com (or another OpenAI-compatible
host the operator named). Locality is not decided by the host: even a
loopback URL is treated as remote, because a loopback proxy forwarding to a
hosted API is exactly the leak ``is_loopback_host`` cannot see. oMLX stays a
separate class so a local MLX server does not have to open that gate.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from .omlx import API_KEY_ENV, KEYCHAIN_ACCOUNT, OMLXProvider, resolve_api_key

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings

#: Used when ``--remote openai`` is passed and the host is still Ollama's
#: default. A custom ``--host`` (local proxy, Together, Groq, …) is kept.
DEFAULT_OPENAI_HOST = "https://api.openai.com/v1"
_OLLAMA_DEFAULT_HOST = "http://localhost:11434"


def hosted_openai_host(configured: str) -> str:
    """Rewrite the Ollama default to api.openai.com; keep any host the operator named."""
    host = (configured or "").rstrip("/")
    if not host or host == _OLLAMA_DEFAULT_HOST.rstrip("/"):
        return DEFAULT_OPENAI_HOST
    return host


def resolve_openai_api_key() -> str:
    """``OPENAI_API_KEY`` first (the hosted convention), then the project's own slot."""
    return os.environ.get("OPENAI_API_KEY", "").strip() or resolve_api_key()


class OpenAIProvider(OMLXProvider):
    """OpenAI chat-completions protocol against a hosted endpoint.

    ``is_local`` is False at class level and ``is_local_for`` never consults
    the host. Constrained decoding is ``best_effort``: some hosted models
    honour ``json_schema``, some ignore it, and the existing three-tier
    ladder already handles both. Thinking is ignored — hosted reasoning
    models are a different protocol, not this one.
    """

    is_local = False
    constrained_decoding = "best_effort"
    thinking_channel = "none"
    unreachable_hint = "Is the host reachable, and is the API key valid?"

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("host", DEFAULT_OPENAI_HOST)
        super().__init__(*args, **kwargs)
        # oMLX's chat_template_kwargs are a local-server switch. A hosted API
        # 400s on them; do not send, and do not spend a request learning that.
        self._send_template_kwargs = False

    @classmethod
    def is_local_for(cls, settings: "LLMSettings") -> bool:
        return False

    @classmethod
    def effective_constrained_decoding(cls, settings: "LLMSettings") -> tuple[str, str]:
        # oMLX's verdict (thinking defeats xgrammar) is about a request this
        # class never makes: `from_settings` forces enable_thinking off, and
        # `unsupported_settings` reports the switch as ignored (audit N12).
        return cls.constrained_decoding, ""

    @classmethod
    def from_settings(cls, settings: "LLMSettings") -> "OpenAIProvider":
        return cls(
            model=settings.model,
            host=hosted_openai_host(settings.host),
            timeout=settings.timeout,
            max_retries=settings.max_retries,
            temperature=settings.temperature,
            top_p=settings.top_p,
            seed=settings.seed,
            num_predict=settings.num_predict,
            api_key=resolve_openai_api_key(),
            debug_payloads=settings.debug_payloads,
            enable_thinking=False,
        )

    def unload(self) -> str:
        raise NotImplementedError(
            f"{type(self).__name__} cannot release a hosted model. There is no "
            "local server holding weights; --unload does nothing here."
        )

    def check_health(self) -> None:
        if not self.api_key:
            raise RuntimeError(
                f"No API key for {self.host}. Correspondence would be sent with "
                "nothing to authenticate it, so this run stops before the first "
                f"request.\nSet OPENAI_API_KEY or {API_KEY_ENV}, or store it in "
                f"the Keychain under account '{KEYCHAIN_ACCOUNT}'."
            )
        super().check_health()
