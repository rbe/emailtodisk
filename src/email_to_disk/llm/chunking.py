"""Token-budget-aware text chunking and map-reduce merging.

Used to feed documents (email bodies + attachment Markdown) that are larger
than a model's context window through the LLM in pieces, instead of silently
truncating them.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")

# Default assumption for estimate_tokens: ~4 characters per token. This is a
# rough calibration for English/German prose mixed with occasional code or
# tabular data (typical of OCR'd attachments and email bodies in this
# pipeline) - it is NOT tied to any specific model's tokenizer. The estimator
# is intentionally simple (no tiktoken/sentencepiece dependency) since it only
# needs to keep us safely under a context window, not match a byte-exact
# count. Pass a different `chars_per_token` (or swap in a real tokenizer
# behind the same signature) if a particular model needs tighter accuracy.
DEFAULT_CHARS_PER_TOKEN = 4.0


def estimate_tokens(text: str, chars_per_token: float = DEFAULT_CHARS_PER_TOKEN) -> int:
    """Estimate the token count of `text`. See module docstring for the assumption."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / chars_per_token))


def compute_chunk_budget(
        num_ctx: int,
        *,
        system_prompt: str = "",
        prompt_overhead_tokens: int = 200,
        response_reserve_tokens: int = 1024,
        extra_input_tokens: int = 0,
        chars_per_token: float = DEFAULT_CHARS_PER_TOKEN,
) -> int:
    """Token budget left over for the variable "document" part of a prompt.

    budget = num_ctx - tokens(system_prompt) - prompt_overhead_tokens
             - response_reserve_tokens - extra_input_tokens

    ``prompt_overhead_tokens`` covers the fixed instructional wrapper text
    around the document (headers, section instructions, etc). ``response_reserve_tokens``
    reserves room for the model's own output so the full context window isn't
    consumed by input alone. ``extra_input_tokens`` is anything else that is
    attached to every chunk after the body is split — a carried-context
    block, in this pipeline — so filling the budget with body and then
    re-attaching it cannot overflow the window. Raises ValueError if num_ctx
    is too small for the requested overhead - that's a configuration error,
    not something to silently clamp to zero.
    """
    used = (
        estimate_tokens(system_prompt, chars_per_token)
        + prompt_overhead_tokens
        + response_reserve_tokens
        + extra_input_tokens
    )
    budget = num_ctx - used
    if budget <= 0:
        raise ValueError(
            f"num_ctx={num_ctx} is too small for the requested overhead ({used} tokens); "
            "increase num_ctx or reduce prompt_overhead_tokens/response_reserve_tokens."
        )
    return budget


def _split_into_blocks(text: str) -> list[str]:
    """Split text into paragraph-level blocks.

    Fenced code blocks (``` or ~~~) and consecutive Markdown table rows are
    kept together as a single atomic block each, even if they contain blank
    lines internally, so downstream splitting never cuts through one.
    """
    lines = text.split("\n")
    blocks: list[str] = []
    buf: list[str] = []
    in_fence = False
    fence_marker = ""
    in_table = False

    def flush() -> None:
        if buf:
            joined = "\n".join(buf).strip("\n")
            if joined.strip():
                blocks.append(joined)
            buf.clear()

    for line in lines:
        stripped = line.strip()

        if in_fence:
            buf.append(line)
            if stripped.startswith(fence_marker):
                in_fence = False
                flush()
            continue

        if stripped.startswith("```") or stripped.startswith("~~~"):
            flush()
            in_fence = True
            fence_marker = stripped[:3]
            buf.append(line)
            continue

        is_table_row = stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 1
        if is_table_row:
            in_table = True
            buf.append(line)
            continue
        elif in_table:
            in_table = False
            flush()

        if not stripped:
            flush()
        else:
            buf.append(line)

    flush()
    return blocks


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _split_oversized_block(block: str, budget_chars: int) -> list[str]:
    """Break a single block that exceeds budget_chars into smaller pieces.

    Plain prose is split on sentence boundaries; fenced code / table blocks are
    split line by line instead, so a fragment is at least whole rows rather
    than half a row. Anything still too large after that is hard-wrapped as a
    last resort. Every returned piece is within budget_chars.
    """
    is_atomic = block.lstrip().startswith(("```", "~~~", "|"))
    units = block.split("\n") if is_atomic else _SENTENCE_SPLIT_RE.split(block)
    joiner = "\n" if is_atomic else " "

    pieces: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}{joiner}{unit}" if current else unit
        if len(candidate) <= budget_chars:
            current = candidate
            continue
        if current:
            pieces.append(current)
        if len(unit) <= budget_chars:
            current = unit
        else:
            pieces.extend(_hard_wrap(unit, budget_chars))
            current = ""
    if current:
        pieces.append(current)
    return pieces


def _hard_wrap(text: str, budget_chars: int) -> list[str]:
    budget_chars = max(1, budget_chars)
    return [text[i:i + budget_chars] for i in range(0, len(text), budget_chars)]


def _segments_within_budget(text: str, budget_chars: int) -> list[str]:
    segments: list[str] = []
    for block in _split_into_blocks(text):
        if len(block) <= budget_chars:
            # Fenced code and table blocks arrive here whole, so as long as one
            # fits nothing downstream will cut through it.
            segments.append(block)
        else:
            # Keeping a fence or a table intact is a preference, not an
            # invariant, and it loses to the budget. A single unterminated
            # fence makes _split_into_blocks swallow the entire rest of the
            # document into one block; honouring that block's "integrity"
            # builds a prompt several times the model's context window, which
            # the runtime truncates without telling anyone - so the tail of the
            # document contributes nothing while the summary still looks whole.
            segments.extend(_split_oversized_block(block, budget_chars))
    return segments


def _enforce_budget(chunks: list[str], budget_chars: int) -> list[str]:
    """Post-condition: no chunk leaves this module larger than ``budget_chars``.

    Every path above tries to respect the budget, but "tries" is not good
    enough for a limit whose breach is silent: an over-budget prompt is
    truncated by the runtime, not rejected. So the guarantee is re-established
    here unconditionally, splitting whatever is still too large. That covers
    paths other than packing: an oversized fence, a hard-wrapped word, a join
    that still overflowed. Packing itself re-checks overlap before it seeds,
    so this is a backstop, not the overlap repair.
    """
    safe: list[str] = []
    for chunk in chunks:
        if len(chunk) <= budget_chars:
            safe.append(chunk)
            continue
        for piece in _split_oversized_block(chunk, budget_chars):
            if not piece.strip():
                continue
            if len(piece) <= budget_chars:
                safe.append(piece)
            else:
                safe.extend(_hard_wrap(piece, budget_chars))
    return safe


def _tail_overlap(text: str, overlap_chars: int) -> str:
    """Return the trailing `overlap_chars` characters of `text`, snapped forward
    to the nearest clean boundary (paragraph, then sentence, then word) so the
    overlap doesn't start mid-word."""
    if overlap_chars <= 0 or not text:
        return ""
    tail = text[-overlap_chars:]
    for boundary in ("\n\n", ". ", " "):
        idx = tail.find(boundary)
        if idx != -1:
            snapped = tail[idx + len(boundary):].lstrip()
            if snapped:
                return snapped
    return tail


def split_text(
        text: str,
        budget_tokens: int,
        overlap_tokens: int = 0,
        *,
        chars_per_token: float = DEFAULT_CHARS_PER_TOKEN,
) -> list[str]:
    """Split `text` into chunks that each fit within `budget_tokens`.

    Prefers splitting on paragraph breaks, then sentence ends, then a hard
    character wrap as a last resort. Fenced code blocks and Markdown tables are
    kept intact where they fit, and split like anything else where they do not.
    `overlap_tokens` repeats a trailing slice of each chunk at the start of the
    next one, so facts that straddle a chunk boundary aren't lost to either
    side alone.

    Every returned chunk is within budget. That is a guaranteed post-condition
    (see `_enforce_budget`), not a best effort, because the failure mode of
    breaking it is silent truncation rather than an error.
    """
    if not text or not text.strip():
        return []

    budget_chars = max(1, int(budget_tokens * chars_per_token))
    overlap_chars = max(0, int(overlap_tokens * chars_per_token))
    if overlap_chars >= budget_chars:
        overlap_chars = budget_chars // 4  # guard against a nonsensical overlap >= budget

    if len(text) <= budget_chars:
        return [text]

    segments = _segments_within_budget(text, budget_chars)

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    def flush_chunk() -> None:
        if current:
            chunks.append("\n\n".join(current).strip())

    for seg in segments:
        sep_len = 2 if current else 0  # accounts for the "\n\n" joiner
        if current and current_len + sep_len + len(seg) > budget_chars:
            flush_chunk()
            overlap_text = _tail_overlap(chunks[-1], overlap_chars) if overlap_chars else ""
            # Re-check: a near-budget segment plus the overlap can still
            # overflow. The previous chunk already holds that tail, so dropping
            # the overlap keeps both pieces in budget rather than assembling an
            # over-long prompt and splitting it after the fact.
            join = 2 if overlap_text else 0
            if overlap_text and join + len(overlap_text) + len(seg) > budget_chars:
                current = []
                current_len = 0
            else:
                current = [overlap_text] if overlap_text else []
                current_len = len(overlap_text)

        current.append(seg)
        current_len += (2 if len(current) > 1 else 0) + len(seg)

    flush_chunk()
    return _enforce_budget(chunks, budget_chars)


def reduce_all(
        items: list[T],
        reduce_fn: Callable[[list[T]], T],
        *,
        budget: int | None = None,
        size_fn: Callable[[T], int] | None = None,
) -> T:
    """Merge `items` with `reduce_fn`, recursing (tree reduction) if needed.

    `reduce_fn` takes a list of items and returns a single merged item of the
    SAME type, so it can be fed back into itself - this is what keeps the
    merge step pluggable: string concatenation, list-merging of typed records,
    dict-merging, and so on all work as long as the output can be re-reduced.

    Without `budget`/`size_fn`, this is just `reduce_fn(items)`. With them,
    items are grouped into budget-sized batches (by cumulative `size_fn`),
    each batch is reduced, and the partial results are reduced again -
    recursively - until one item remains. If a full pass makes no progress
    (e.g. every item already exceeds budget on its own), it reduces once more
    flatly and stops, rather than recursing forever.
    """
    if not items:
        return reduce_fn([])
    if len(items) == 1:
        return items[0]
    if budget is None or size_fn is None:
        return reduce_fn(items)

    batches = _batch_by_size(items, budget, size_fn)
    if len(batches) == 1:
        return reduce_fn(batches[0])

    partials = [reduce_fn(batch) for batch in batches]
    if len(partials) == len(items):
        # No batching progress was possible - stop here to avoid infinite recursion.
        return reduce_fn(partials)
    return reduce_all(partials, reduce_fn, budget=budget, size_fn=size_fn)


def _batch_by_size(items: list[T], budget: int, size_fn: Callable[[T], int]) -> list[list[T]]:
    batches: list[list[T]] = []
    current: list[T] = []
    current_size = 0
    for item in items:
        item_size = size_fn(item)
        if current and current_size + item_size > budget:
            batches.append(current)
            current = []
            current_size = 0
        current.append(item)
        current_size += item_size
    if current:
        batches.append(current)
    return batches


def map_reduce(
        chunks: Sequence[str],
        map_fn: Callable[[str], T],
        reduce_fn: Callable[[list[T]], T],
        *,
        budget: int | None = None,
        size_fn: Callable[[T], int] | None = None,
) -> T:
    """Apply `map_fn` to each chunk, then merge the results with `reduce_fn`.

    A later wave uses this to run typed-record extraction per chunk and merge
    the records; `reduce_fn` is deliberately generic (not string
    concatenation) so that works. See `reduce_all` for the recursive-merge
    behaviour when the mapped results themselves would exceed a downstream
    budget.
    """
    mapped = [map_fn(c) for c in chunks]
    return reduce_all(mapped, reduce_fn, budget=budget, size_fn=size_fn)
