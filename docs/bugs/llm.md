# Bugs — LLM provider layer

Findings scoped to the local LLM provider layer — the `llm/` package (`ollama.py`, `chunking.py`, `openai_provider.py`, the local-only gate, retry policy, and structured-generation interface). Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Open: 2 · Partially fixed: 1 · Fixed: 2 · **Total: 5**

---

## Open

### Medium

#### 31. Read-phase timeouts and connection resets are not retried and escape as bare exceptions

**Severity:** Medium · **Location:** `src/email_to_disk/llm/ollama.py:178-226` (`_call`, catches only `HTTPError` at `:201` and `URLError` at `:215`), `:228-237` (`_post`)

`_call` catches `HTTPError`/`URLError` only. `urllib` wraps connect-phase `OSError`s in `URLError`, but an error raised while reading the response body is not wrapped — it propagates as a bare `TimeoutError` or `ConnectionResetError`. With a 600-second timeout against a busy local Ollama, a read-phase timeout is the *most likely* transient failure, and it's the one case with no retry.

```
retry matrix (max_retries=2): 500/503/URLError all retry correctly, 404 correctly does not —
  read TimeoutError            attempts=1  -> TimeoutError: timed out          (should retry)
  socket read error mid-body   attempts=1  -> ConnectionResetError: reset by peer  (should retry)
```

**Re-verified today** against current `_call`/`_post` — no `except (TimeoutError, OSError)` clause exists; both failures still escape after a single attempt.

**Fix:** add `except (TimeoutError, OSError)` to the retry ladder in `_call`. Probe: `probe-analysis/p9_llm.py`.

### Low

#### 15. `is_loopback_host` raises `ValueError` instead of returning `False`

**Severity:** Low (crashes with an unrelated traceback; fails closed, not a leak) · **Location:** `src/email_to_disk/llm/ollama.py:24-42`, specifically `:36` (bare `urlparse` call) vs `:39-42` (the `try/except ValueError` that only wraps `ipaddress.ip_address`)

The `try/except ValueError` covers `ipaddress.ip_address` but not `urlparse`. A malformed bracketed host makes `urlsplit` raise, and that escapes the privacy gate's careful error message as a raw `urllib` traceback.

```
'http://[::1'  -> RAISED ValueError: Invalid IPv6 URL   (instead of the gate's own message)
```

**Re-verified today**, reproduces identically — the `try` block still opens after the `urlparse` call, not before it.

**Fix:** wrap the `urlparse` call in the same `except ValueError` and return `False`. Probe: `probe-analysis/p9_llm.py`.

## Partially fixed

### High

#### 29. `generate_structured` can return a non-dict, and the chunk's records vanish without an error or a counter

**Severity:** High · **Status:** Partially fixed · **Location (fixed):** `src/email_to_disk/analysis/analyzers/structured.py:111-127` (`parse_extraction`) · **Location (still open):** `src/email_to_disk/llm/ollama.py:129-150` (`generate_structured`), `:61` (`_lenient_json_parse`), `src/email_to_disk/llm/openai_provider.py:39` (same interface, same gap)

Originally: all three tiers of the JSON-parsing fallback chain returned `json.loads(...)` unchecked, though the type signature promises `dict`. A top-level array, string, number, or `null` passed through silently; `parse_extraction` used to do `payload if isinstance(payload, dict) else {}`, so the chunk contributed nothing — no exception, warning, or counter.

**What's fixed:** `parse_extraction` now does `if not isinstance(payload, dict): raise TypeError(...)` instead of swallowing the mismatch. This propagates up through `map_reduce`/`extract` (`structured.py:328-332`, uncaught there) to `analysis/pipeline.py`'s `_analyze_one`, which has a broad `except Exception` and counts the chunk in `failed` rather than losing it silently.

```
generate_structured returns a list -> parse_extraction -> RAISED TypeError: Model returned a
  JSON list for a.md, expected an object with the extraction keys.
same for a bare string / number / null -> all four now raise instead of returning {}
```

**What's still open:** the fix landed one layer up, at the sole real consumer, not at the
function whose docstring and type signature promise `dict`. `generate_structured` in both
`llm/ollama.py` and `llm/openai_provider.py` still returns whatever `json.loads` produced with no
`isinstance` check — the interface itself still lies about its return type. Today this is
harmless because `analyzers/structured.py` is the only caller in the codebase, but any future
caller of `generate_structured` that trusts its declared `-> dict` return type (the same
reasonable assumption the original `parse_extraction` made) would reproduce the exact silent-loss
bug this entry describes.

**Fix:** have `generate_structured` itself raise (or unwrap a single-element array) when the
parsed payload isn't a dict, so the contract holds at the boundary and not just at today's one
caller. Probe: `probe-analysis/p9_llm.py`.

## Fixed

### Critical

#### 21. An unclosed code fence or a large Markdown table bypassed chunking entirely; the prompt exceeded `num_ctx`

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

Atomic blocks (fenced code, tables) used to be appended whole under an "integrity wins over strict budget" rule and never split afterward, even though `_split_oversized_block` already had a line-by-line branch for exactly this case — the caller's `is_atomic` short-circuit made it dead code.

Current source (`llm/chunking.py:158`, `_segments_within_budget`) drops that short-circuit: an oversized block is unconditionally passed to `_split_oversized_block` (`:122`), and `_enforce_budget` (`:177`) is now a hard post-condition applied to every chunk `split_text` (`:218`) returns.

```
unterminated fence:  input=31,777 chars, budget=2,000 -> 20 chunks, max chunk = 1,657 chars
large table:          input=20,215 chars, budget=2,000 -> 12 chunks, max chunk = 2,000 chars
```

No chunk exceeds budget in either case (previously the fence case produced a single 31,741-char chunk — 15.9x budget). Note `split_text`'s signature changed since the original audit: `split_text(text, budget_tokens, overlap_tokens=0, *, chars_per_token=...)`. Probe: `probe-analysis/p5_chunking.py`, `p6_e2e.py`, `p6b_table.py` (adapted for the new signature).

### Low

#### 35. No sampling parameters were sent to Ollama, so `temperature=1` applied to a verbatim-quote transcription task

**Severity:** Low (was) · **Status:** Fixed, verified in current source

`generate_structured`/`generate` sent no `options` to Ollama, so the model's own defaults (`temperature=1, top_k=64, top_p=0.95`) governed a task whose entire value proposition is exact, checkable transcription of quotes from source text.

Current source (`llm/ollama.py:93-106, 179-192`) sends `temperature=0.0, top_p=1.0, top_k=0, seed=0` by default, configurable via `LLMSettings`. Re-verified today by reading the current constructor defaults and the `options` dict built in `_call`; unchanged since it was already fixed when this document was first written.
