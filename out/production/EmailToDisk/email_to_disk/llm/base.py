from __future__ import annotations

from abc import ABC, abstractmethod
import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from email_to_disk.settings import LLMSettings


def parse_object(text: str, *, backend: str) -> dict:
    """``json.loads``, insisting on the object ``generate_structured`` promises.

    Valid JSON is not necessarily an extraction: a top-level array, string,
    number or ``null`` parses fine and satisfies nothing downstream. Every tier
    of every fallback ladder used to return it unchecked, and the chunk then
    contributed nothing - no exception, no warning, no counter (bug 29).
    ``parse_extraction`` now raises on the mismatch, which turned the silent
    loss into a counted failure; this closes the same hole one layer lower, at
    the boundary whose type annotation makes the promise.

    A ``TypeError`` rather than a ``JSONDecodeError`` on purpose, and the
    difference decides behaviour: a decode error means the server did not honour
    the format asked for, which is what the ladder exists to retry under a
    looser one. Well-formed JSON of the wrong shape is not that. Retrying it
    under a *looser* format is more likely to produce the wrong shape, not less
    - the same argument that stopped ``ResponseTruncated`` climbing the ladder.
    """
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise TypeError(
            f"{backend} returned a JSON {type(payload).__name__} where an object with "
            f"the extraction keys was required. The response parsed, so this is the "
            f"model answering the wrong shape rather than the server rejecting the "
            f"format - not retried, because a looser format makes that likelier, not "
            f"less. Received: {text[:200]!r}"
        )
    return payload


class BaseLLMProvider(ABC):
    """Contract every provider must satisfy.

    ``is_local`` is a privacy marker, not a technical one: it tells
    ``email_to_disk.llm.factory.create_provider`` whether this provider class can
    ever keep data on this machine. Subclasses default to False (untrusted) and
    must opt in explicitly. Providers whose locality also depends on runtime
    configuration (e.g. a configurable host) should override ``is_local_for``.
    """

    is_local: bool = False

    #: How this backend constrains output to a schema.
    #: "grammar"      - sampling is constrained; malformed output is impossible
    #: "best_effort"  - the schema is passed along and may be ignored
    #: "none"         - no constrained decoding at all
    constrained_decoding: str = "none"

    #: Tokens one call may generate. Declared here because a caller that wants
    #: a generation *timed* rather than read has to cap it: the budget probe
    #: inherits llm.num_predict otherwise, and with deliberation on that made
    #: the preflight cost minutes - more than the messages it was planning for.
    #: Providers with no such limit leave it 0.
    num_predict: int = 0

    #: Completion tokens the backend reported for the most recent call, 0 if it
    #: reported none. The run is charged for tokens, not for characters, and
    #: with deliberation enabled the two diverge by a lot - reading a rate off
    #: the visible answer alone is how a fast machine looks contended.
    last_completion_tokens: int = 0

    #: Where inference actually happened, stamped by ``create_provider`` at
    #: construction and copied onto every analysis this provider produces.
    #: Recorded because configuration changes and an artifact does not: the
    #: question asked afterwards is "which of my correspondence left this
    #: machine", it is asked once, after the fact, and only a value written at
    #: the time can answer it.
    inference_provider: str = ""
    inference_host: str = ""

    #: The privacy gate's verdict for the settings this was built from, or None
    #: when nothing recorded one. Deliberately the gate's own answer rather than
    #: a stronger claim: it means "the host was loopback", which a loopback
    #: proxy forwarding to a hosted API would also satisfy. ``inference_host``
    #: is stored beside it so a reader can judge rather than take it on trust.
    inference_local: bool | None = None

    #: Seconds the backend says the most recent generation took, excluding the
    #: time it spent loading weights - 0.0 when it reports nothing. A cold model
    #: costs ~5s to load here, which a wall-clock probe charges to decoding: a
    #: 120-token probe then measures 3.5 tokens/second on a machine doing 8, and
    #: `budget` advises raising a timeout that was never the problem.
    last_generation_seconds: float = 0.0

    #: Where a thinking model's deliberation goes, and therefore whether
    #: ``llm.enable_thinking`` means anything here.
    #: "in_content"       - deliberation lands in the answer; can be enabled
    #: "separate_channel" - it lands in a field we do not read, so enabling it
    #:                      empties the answer (see bug 40); must stay off
    #: "none"             - the backend has no thinking mode
    thinking_channel: str = "none"

    @classmethod
    def unsupported_settings(cls, settings: "LLMSettings") -> list[str]:
        """Configured values this provider will ignore, for the caller to report.

        A setting that silently does nothing is worse than one that is refused:
        ``llm.enable_thinking`` was measured to triple recall on one backend and
        is actively harmful on another, and nothing said which you had.
        """
        ignored: list[str] = []
        if getattr(settings, "enable_thinking", False) and cls.thinking_channel != "in_content":
            ignored.append(
                f"llm.enable_thinking is set, but {cls.__name__} keeps deliberation "
                f"in a {cls.thinking_channel!r} channel, so it is ignored"
            )
        return ignored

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

    def unload(self) -> str:
        """Ask the backend to release the model's memory. Returns a status line.

        Optional, like ``generate_explained``: releasing weights is a backend
        feature rather than a contract. Pausing a run frees the GPU but not the
        5-10 GB the weights hold, and "I need the machine back" usually means
        the memory - so this is the other half of ``control --pause``.
        """
        raise NotImplementedError(
            f"{type(self).__name__} cannot release a model. Stop the server itself "
            f"if you need its memory back."
        )

    def check_health(self) -> None:
        """Preflight check: verify the backend is reachable and configured correctly.

        Default is a no-op so stub/remote providers don't need one. Raises
        RuntimeError with an actionable message on failure. Intended to be called
        once before a batch run, not per-request.
        """
