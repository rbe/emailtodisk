"""An answer of the model: its two channels, and what a cut-off one reports."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .base import parse_object


def lenient_json_parse(raw: str, *, backend: str) -> dict:
    """Parse JSON, stripping a ```json ... ``` (or bare ```) fence if present."""
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```\s*$", "", text)
    text = text.strip()
    try:
        return parse_object(text, backend=backend)
    except json.JSONDecodeError as e:
        # Not the answer itself: it quotes the mail, and this text is printed.
        raise RuntimeError(
            f"Could not parse a structured JSON response from {backend}: {e}. "
            "Run summarize with --show-output to see the answer."
        ) from e


class ResponseTruncated(RuntimeError):
    """Generation stopped because it hit ``num_predict``, not because it finished.

    Distinct from "the JSON did not parse" because the remedies are opposite.
    Malformed JSON from a *complete* response can be worth another attempt with
    a different format setting - the server may not support the one asked for.
    A response cut off at the token limit cannot be: the prompt and the model
    are unchanged, so a retry produces the same runaway and truncation again,
    only with less constraint each time.

    Observed costing 22 minutes per attempt on a real run before this existed,
    three times over for one chunk, because a truncated payload raised
    JSONDecodeError and the fallback ladder read that as a capability problem.
    """


@dataclass(frozen=True)
class Completion:
    """One answer of the model, both channels kept apart.

    ``thinking`` exists because a model server splits a thinking model's output in two
    and we spent a run reading only half of it. Only ``text`` is parsed; the
    field is here so that this is a visible choice rather than an invisible
    assumption.

    ``field_lengths`` and ``usage_counts`` are the rest of the payload we were
    given, as numbers: every string (and nested) key's character length, and
    every token-count integer. They exist because ``text`` and ``thinking``
    are two names we chose; a third key holding 7000 characters of
    deliberation would otherwise look like 8192 tokens and a thousand
    characters of JSON.
    """

    text: str
    thinking: str
    done_reason: str
    eval_count: int = 0
    field_lengths: tuple[tuple[str, int], ...] = ()
    usage_counts: tuple[tuple[str, int], ...] = ()


#: A truncated completion shorter than this is printed in full. Chosen so a
#: ~1000-character partial JSON (8192 tokens, 988 characters — the shape that
#: could not be told from a long answer) is visible, while a 17k-character
#: runaway is clipped.
TRUNCATION_SNIPPET_LIMIT = 2000
_SNIPPET_HEAD = 800
_SNIPPET_TAIL = 400


def clip_truncation_text(text: str, *, limit: int = TRUNCATION_SNIPPET_LIMIT) -> str:
    """Bound a truncated completion for an error message.

    Head and tail both survive so a repeating tail is visible even when the
    opening keys already filled the budget.
    """
    if len(text) <= limit:
        return text
    omitted = len(text) - _SNIPPET_HEAD - _SNIPPET_TAIL
    return (
        f"{text[:_SNIPPET_HEAD]}\n"
        f"… [{omitted} characters omitted] …\n"
        f"{text[-_SNIPPET_TAIL:]}"
    )


def payload_field_lengths(
    mapping: dict, *, prefix: str = ""
) -> tuple[tuple[str, int], ...]:
    """Character lengths of string and nested fields; never the bodies.

    Integers are not lengths — ``token_usage_fields`` counts those. Measured
    on the raw payload, before ``strip()``, so whitespace padding that
    ``text`` then drops still has a number.
    """
    rows: list[tuple[str, int]] = []
    for key in sorted(mapping, key=str):
        value = mapping[key]
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, str):
            rows.append((name, len(value)))
        elif isinstance(value, dict):
            rows.extend(payload_field_lengths(value, prefix=name))
        elif isinstance(value, list):
            rows.append((name, len(json.dumps(value, ensure_ascii=False))))
    return tuple(rows)


def token_usage_fields(mapping: dict) -> tuple[tuple[str, int], ...]:
    """Integer token-count fields as the server sent them, not only eval_count."""
    rows: list[tuple[str, int]] = []
    for key in sorted(mapping, key=str):
        value = mapping[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        key_s = str(key)
        if key_s.endswith(("_count", "_tokens")) or "token" in key_s.lower():
            rows.append((key_s, int(value)))
    return tuple(rows)


def _format_named_ints(label: str, pairs: tuple[tuple[str, int], ...]) -> str | None:
    if not pairs:
        return None
    body = " ".join(f"{name}={n}" for name, n in pairs)
    return f"{label}: {body}"


def truncated_payload_report(completion: Completion) -> str:
    """Reasoning length, unread-key lengths, and a bounded copy of the JSON.

    ``text`` is ``content`` and ``thinking`` is ``reasoning_content`` of the
    answer of the AI service. The production parse reads only
    ``text``, so 8192 generated tokens with a thousand characters of JSON is
    undiagnosable until this third number is in the error: the tokens may have
    gone to a side channel that was captured and then ignored. ``field_lengths``
    is every message key, so a name we do not copy into ``thinking`` cannot
    hide 7000 characters; ``usage_counts`` is every token integer the server
    sent, so ``reasoning_tokens`` is visible even when the text field is empty.
    """
    n_json = len(completion.text)
    n_think = len(completion.thinking)
    lines = [
        f"{n_json} characters of partial JSON and {n_think} characters of reasoning."
    ]
    if completion.eval_count and n_json:
        ratio = completion.eval_count / n_json
        lines.append(
            f"{completion.eval_count} tokens / {n_json} chars = {ratio:.1f} tokens/char "
            f"(JSON costs ~0.3; a high ratio means the tokens did not land in the JSON)."
        )
    elif completion.eval_count and n_json == 0:
        lines.append(
            f"{completion.eval_count} tokens produced no JSON; look at the reasoning count."
        )
    fields = _format_named_ints("response fields", completion.field_lengths)
    if fields:
        lines.append(fields)
    usage = _format_named_ints("usage", completion.usage_counts)
    if usage:
        lines.append(usage)
    lines.append("Partial JSON:")
    lines.append(
        clip_truncation_text(completion.text) if completion.text else "(empty)"
    )
    if completion.thinking:
        lines.append("Reasoning:")
        lines.append(clip_truncation_text(completion.thinking))
    return "\n".join(lines)
