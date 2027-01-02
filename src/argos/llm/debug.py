"""One-line request summaries for `llm.debug_payloads`.

Why this exists. A payload arrived with no ``response_format`` and no
``chat_template_kwargs`` and the question "which code path sent this?" took a
mock harness and a table of three callers to answer. The payload itself could
not say, because nothing in it names its origin. It does now.

Why it does NOT print the messages. This pipeline processes sensitive personal
correspondence, and a debug flag whose output is a terminal scrollback or a
redirected log file is exactly the wrong place for a message body. Content is
reduced to a role and a character count, which is what a routing question needs
anyway - the body is already on disk if you want to read it.
"""

from __future__ import annotations

from typing import Any

#: Payload keys whose value is content rather than configuration.
_CONTENT_KEYS = ("messages", "prompt", "system")


def _describe_messages(value: Any) -> str:
    if isinstance(value, str):
        return f"{len(value)} chars"
    if not isinstance(value, list):
        return type(value).__name__
    parts = [
        f"{m.get('role', '?')}:{len(str(m.get('content', '')))}"
        for m in value
        if isinstance(m, dict)
    ]
    return f"[{', '.join(parts)}] chars"


def describe_payload(caller: str, payload: dict[str, Any]) -> str:
    """A single line naming the caller and every non-content field.

    ``caller`` is the thing the payload cannot tell you: which method, and for
    the structured ladder, which tier.
    """
    fields: list[str] = []
    for key in sorted(payload):
        if key in _CONTENT_KEYS:
            fields.append(f"{key}={_describe_messages(payload[key])}")
            continue
        value = payload[key]
        if key == "response_format" and isinstance(value, dict):
            kind = value.get("type", "?")
            # The schema itself is large and unchanging; its presence is the
            # fact worth reporting, not its body.
            fields.append(f"response_format={kind}")
            continue
        fields.append(f"{key}={value!r}")
    return f"  → {caller}: " + " ".join(fields)
