# Wave 0 (fixtures) and Wave 2a (LLM layer) dispatched

Full dispatch prompts for the synthetic-fixture generator (Wave 0) and the LLM provider layer (Wave 2a), run in parallel on disjoint files, plus the independently verified Wave 2a report: the local-only gate, retry policy, and chunking module. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

You are adding test fixtures to the Python project at /Users/rbe/project/EmailToDisk. Read the codebase before starting — especially `../src/email_to_disk/storage.py`, `mail_exporter.py`, `pdf_converter.py`, and `settings.py`.

# Context

`email_to_disk` is a general-purpose, **fully local** email + attachment extraction and analysis pipeline:
1. export mail from IMAP into `OUTPUT_DIR/YYYY-MM/<date>_<time>_<subject>_<id>/` (writes `email.eml`, `message_body.txt`, raw attachment files)
2. convert attachments to Markdown sidecars (MarkItDown, Tesseract OCR fallback)
3. summarize each email with a local Ollama LLM into `MASTER_TIMELINE.md`
4. translate Markdown via the same local LLM

HARD PROJECT CONSTRAINT: the real mail this tool processes is sensitive personal correspondence. Development and verification must NEVER run against a real mailbox — that is precisely why this task exists. Nothing you create may contact the network.

Note: `Organized_Mailbox/` in the project root is currently empty and must stay that way. Do not write into it, do not recreate content in it.

# Your task

Build a synthetic mailbox generator so every other part of the project can be developed and verified against realistic-but-fake data.

## 1. `../tests/fixtures` — a fixture factory package

Create a package (e.g. `tests/fixtures/__init__.py`, `mailbox.py`, `documents.py`) exposing a programmatic API, roughly:

```python
def build_mailbox(root: Path, spec: MailboxSpec | None = None) -> Path
def build_eml(**kwargs) -> bytes
```

Everything must be generated in code at call time into a caller-supplied directory (normally a pytest `tmp_path`). Do NOT commit large binary blobs to the repo; generate them.

## 2. Message coverage

Generate a mailbox whose messages exercise the parsing edge cases that actually exist in this codebase:

- plain `text/plain` single-part message
- `multipart/alternative` with both `text/plain` and `text/html`
- **HTML-only message with no `text/plain` part** — the current exporter produces an empty body for these; the fixture must make that failure visible
- multipart/mixed with several attachments
- **RFC 2047 encoded-word Subject headers** in both quoted-printable and base64, with German umlauts (e.g. `=?UTF-8?Q?Terminbest=C3=A4tigung?=`)
- non-UTF-8 body charsets (e.g. `iso-8859-1`, `windows-1252`) — the code decodes using the declared charset
- a message with a missing/unparseable `Date` header (exporter falls back to `datetime.now()`)
- a message with no Subject at all (sanitizer yields `"No_Subject"` / `"Untitled"`)
- attachment filenames that stress `EmailTools.sanitize_filename`: unicode/umlauts, spaces, path separators, a name longer than the 50/100-char truncation limits, and **two different attachments whose names collide after sanitization or after `.with_suffix('.md')`** (e.g. `report.pdf` and `report.docx` — this is a real known bug the fixture should expose)
- a thread of several replies with `In-Reply-To`/`References` and `Re:`/`AW:` subject prefixes, spread across at least two different `YYYY-MM` month folders
- mixed German and English content, since the pipeline is multilingual

## 3. Attachment/document coverage

Generate real, openable files:

- **PDF with a genuine text layer** — extractable directly, no OCR needed
- **image-only "scanned" PDF** — render text into a PIL image and save as PDF so MarkItDown finds no text and the Tesseract OCR fallback path triggers. Pillow (already a dependency) can do both.
- **a deliberately large document** — many pages / well over 100k characters — to exercise chunking. Generate it procedurally (deterministic lorem-style text with numbered, findable markers such as `MARKER-0001`, so tests can assert that content from the *middle and end* survived chunking, not just the first 4000 chars).
- `.docx` and `.xlsx` (add `python-docx` and `openpyxl` as **dev** dependencies only)
- a plain `.txt` and a `.html` attachment
- a corrupt/truncated PDF to exercise the error path
- a zero-byte attachment

## 4. Determinism

Seed all randomness. `build_mailbox` called twice with the same spec and the same seed must produce byte-identical output. Tests depend on this. Use fixed timestamps, not `datetime.now()`.

## 5. Wire it in

- pytest fixtures in `../tests/conftest.py`: e.g. `synthetic_mailbox` (built into `tmp_path`), and a `settings_for` helper returning a `PipelineSettings` pointing at it. Read `settings.py` to get the constructor right — it was just refactored into frozen nested dataclasses with a `PipelineSettings.resolve(...)` classmethod.
- a `make testdata` target that materializes a mailbox into a gitignored scratch directory (e.g. `../.testdata`, NOT `Organized_Mailbox/`) so the user can run pipeline commands by hand against fake data. Add that directory to `../.gitignore`.
- Write a handful of tests that assert the fixtures actually exercise what they claim: the collision case really collides, the scanned PDF really has no extractable text layer, the large document really exceeds the chunk threshold, the HTML-only message really yields an empty body under the current exporter. Mark known-buggy expectations with `pytest.mark.xfail(reason=...)` rather than asserting the buggy behaviour is correct — later waves will fix them and flip those to passing.

## Constraints

- Python >= 3.10, `uv` for dependency management, existing style: 4-space indent, double quotes, type hints on signatures, sparse comments, f-strings.
- Dev-only dependencies go in the dev dependency group in `../pyproject.toml`, never in the runtime `[project.dependencies]`.
- No network access anywhere in fixtures or tests. No Ollama calls. No IMAP.
- Do not modify `../src/email_to_disk` in this task — you are only adding fixtures and tests. If a fixture reveals a source bug, capture it as `xfail` and report it; do not fix it.
- Do not commit to git. The user manages their own commits.
- 29 tests already exist in `../tests/test_settings.py` and `../tests/test_secrets.py`; keep them passing.

## Verify

`cd /Users/rbe/project/EmailToDisk && uv run pytest -q` must pass (xfails are fine and expected). Confirm `make testdata` produces a browsable mailbox and that `Organized_Mailbox/` is still empty afterwards.

# Report back

The fixture API surface, what coverage you achieved, which real source bugs the fixtures expose (and how they're marked), the dev dependencies you added, and test results.

You are refactoring the LLM layer of the Python project at /Users/rbe/project/EmailToDisk. Read `src/email_to_disk/llm.py`, `settings.py`, `timeline_summarizer.py`, and `translator.py` before starting.

# Context

`email_to_disk` is a general-purpose, **fully local** email + attachment extraction and analysis pipeline. It exports mail from IMAP, converts attachments to Markdown, then uses an LLM to summarize each message and build a timeline, and optionally to translate Markdown output.

HARD PROJECT CONSTRAINT — this drives the whole task: the mail being processed is **sensitive personal correspondence, and no content may leave the machine.** Ollama-on-localhost is not a convenience default, it is a requirement. Your design must make it structurally difficult to accidentally ship a message body to a hosted API.

The project was just refactored: there is now a frozen `PipelineSettings` in `settings.py` with a nested `LLMSettings` (`provider`, `model`, `host`, `num_ctx`, `timeout`), resolved through layers defaults → config.json → env → CLI overrides. Every pipeline stage takes a single `PipelineSettings`.

Current state of `llm.py`: a `BaseLLMProvider` ABC with one `generate(prompt, system_prompt)` method, a working `OllamaProvider` that POSTs to `/api/generate` via `urllib`, and an `OpenAIProvider` stub that just raises `NotImplementedError`. Call sites construct `OllamaProvider(model=model_name)` directly (`timeline_summarizer.py:92`, `translator.py:71`).

# Your task

Turn this into a proper provider layer. Suggested package `../src/email_to_disk/llm` (`__init__.py`, `base.py`, `ollama.py`, `factory.py`, `chunking.py`) replacing the flat `llm.py` — keep `from email_to_disk.llm import ...` working for existing call sites.

## 1. Provider abstraction and factory

- Keep the `generate(prompt, system_prompt)` contract, and add a structured variant: `generate_structured(prompt, system_prompt, schema: dict) -> dict`. Ollama's `/api/generate` accepts a JSON Schema in its `format` field and constrains sampling to match it. Use that — it is the single biggest reliability win available here, and a later wave depends on it for typed fact extraction. Fall back gracefully (`format: "json"`, then a lenient parse that strips ```json fences) if the server is too old to honour a full schema.
- `create_provider(settings: LLMSettings) -> BaseLLMProvider` factory driven by a name→class registry, so adding a provider is one registration.
- **Local-only enforcement.** Add a setting such as `allow_remote_providers: bool = False` to `LLMSettings`. The factory must refuse to construct any provider not marked local unless that flag is explicitly enabled, raising an error that explains the privacy rationale. Mark providers with a class attribute (e.g. `is_local: bool`). Also treat an Ollama `host` that is not loopback as remote and subject to the same gate — a misconfigured `host` pointing at someone else's Ollama is exactly the leak this guards against. Keep the remote seam (the `OpenAIProvider` stub) present but disabled and clearly documented as opt-in; do NOT implement a working hosted client in this task.

## 2. Robustness

- Retry with exponential backoff and jitter for transient failures (connection refused, timeouts, HTTP 5xx). Do NOT retry deterministic failures — notably HTTP 404 "model not found", which currently raises a good actionable error telling the user to `ollama pull <model>`; preserve that message.
- Configurable `max_retries` (default ~3) on `LLMSettings`.
- Preflight/health check helper: verify Ollama is reachable and the requested model is present (`GET /api/tags`), so a long batch run fails in the first second with a clear message rather than on message 200. Wire this into the stages that use the LLM.
- Keep using `urllib` from the stdlib, or switch to `httpx` if you think it earns its keep — your call, but justify it in your report and add it as a real dependency if you use it.

## 3. Chunking (`chunking.py`)

This is the substantive piece. The pipeline must handle large documents — the current code just truncates attachments to the first 4000 characters (`timeline_summarizer.py:32`), silently losing everything after.

- A token-budget estimator. Do not pull in a heavy tokenizer; a calibrated chars-per-token heuristic is fine, but state the assumption in a docstring and leave the estimator swappable.
- `split_text(text, budget, overlap)` that splits on natural boundaries — prefer paragraph breaks, then sentence ends, then hard wrap — with configurable overlap so facts spanning a boundary are not lost. Must respect the model's `num_ctx` minus the prompt/system/response allowance rather than a magic constant.
- A **map-reduce** helper: `map_reduce(chunks, map_fn, reduce_fn)`. A later wave uses this to extract typed records per chunk and merge them, so keep the merge step pluggable rather than assuming string concatenation. Handle the recursive case where even the reduced set exceeds the budget.
- Markdown-aware splitting where cheap: avoid splitting inside fenced code blocks or tables.

## 4. Update call sites

`timeline_summarizer.py` and `translator.py` currently construct `OllamaProvider` directly. Switch them to the factory driven by `settings`. Do NOT otherwise change the summarization prompts or the translation logic — those are separate waves. Keep the change minimal and mechanical at those two sites.

## Constraints

- Python >= 3.10, `uv`. Existing style: 4-space indent, double quotes, type hints on signatures, sparse comments, f-strings, `print()` for user-facing output (no logging framework).
- Tests: `pytest` is already set up with 29 passing tests in `../tests`. Add focused unit tests for: the retry/backoff policy (including that 404 is NOT retried), the local-only gate (non-loopback Ollama host is refused unless the flag is set), token budgeting, chunk-boundary behaviour and overlap, and the recursive reduce. **Mock all HTTP — no test may contact a network or a real Ollama.**
- Another agent is concurrently adding test fixtures under `../tests/fixtures` and `../tests/conftest.py`. Do not create or edit those two paths; put your tests in your own files (e.g. `../tests/test_llm.py`, `../tests/test_chunking.py`) to avoid collisions.
- Do not touch `../src/email_to_disk/pdf_converter.py`, `mail_exporter.py`, or `storage.py` — other waves own those.
- `Organized_Mailbox/` in the project root is empty and must stay empty. Never write to it.
- Do not commit to git.

## Verify

`cd /Users/rbe/project/EmailToDisk && uv run pytest -q` must pass, including the 29 pre-existing tests. Also confirm `uv run email-pipeline --help` still works.

# Report back

The final module layout, how the local-only gate works and what it refuses, your retry policy and what is deliberately not retried, the chunking strategy and how the budget is derived, whether you kept urllib or moved to httpx and why, and test results.

Memory corrected — the incident entry is gone, replaced by the local-only constraint and "develop against synthetic fixtures."

Two agents now running on disjoint files:

**Wave 0 — synthetic fixtures** (`../tests/fixtures`, `conftest.py`). A seeded, deterministic mailbox generator covering the edge cases actually present in your parsing code: HTML-only messages, RFC 2047 encoded umlaut subjects, `iso-8859-1` bodies, unparseable `Date`, the `report.pdf`/`report.docx` → `report.md` collision, PDFs with and without a text layer, `.docx`/`.xlsx`, a corrupt PDF, and a 100k+ character document seeded with findable `MARKER-nnnn` strings so chunking tests can prove the *middle and end* survived — not just the first 4000 chars. Known bugs get marked `xfail` rather than asserted as correct, so later waves flip them green. Plus `make testdata` writing to a gitignored `../.testdata`, never `Organized_Mailbox/`.

**Wave 2a — LLM layer** (`llm/` package). Factory + registry, retry with backoff that deliberately does *not* retry the 404 "model not found" case, a preflight check so a 200-message batch fails in second one instead of message 200, and the chunking/map-reduce module with a pluggable merge step for wave 2c's typed records.

The local-only gate is worth being concrete about: providers carry an `is_local` flag, and the factory refuses anything else unless `allow_remote_providers` is explicitly set. It also treats a **non-loopback Ollama `host` as remote** and gates it the same way — a `host` pointing at another machine's Ollama is the leak that would otherwise slip through a "we only use Ollama" assumption.

Once these land I'll dispatch 2b (extractor registry) and 2c (fact extraction) — those two both touch `storage.py`, so I'll run them in sequence rather than racing them.

One thing I'd like your read on while they work: **should `analysis.json` be considered a cache or an artifact?** If it's a cache, a schema change invalidates it and everything gets re-extracted. If it's an artifact, it needs a `schema_version` field and a migration path, since re-running extraction over a large mailbox is hours of local inference. I lean artifact with a version stamp — the whole point of structured extraction is that the expensive part is done once. That does mean writing migration code when the schema evolves.

Wave 2a landed. Verifying the claims myself rather than taking the report at face value.

**Wave 2a verified** — 84 tests pass in 0.05s, and I checked the privacy gate directly rather than trusting a green test name:

| config | result |
|---|---|
| Ollama on `localhost` / `127.0.0.1` | allowed |
| Ollama on `192.168.1.50` | **refused** |
| same, with `allow_remote_providers=true` | allowed |
| `provider=openai`, default settings | **refused** |

So a LAN Ollama is treated as remote and blocked by default. One design detail I want to put in front of you because it's a deliberate tradeoff: the loopback check does **no DNS resolution**, so a hostname that resolves to `127.0.0.1` is still classified remote. Fail-closed, and I think correct — DNS can change under you, and a resolution-based check would be a way to smuggle content out. Costs you a rejected config if you ever alias localhost.

Also landed: retry with jittered backoff that skips 404 so the `ollama pull <model>` message survives intact; a preflight `check_health()` in both LLM stages, so a bad model name fails in second one instead of on message 200 of a long batch; `generate_structured()` with JSON-Schema-constrained sampling and a graceful degradation chain for older Ollama; and the chunking module — budget derived from `num_ctx` minus system/prompt/response allowance, splits on paragraph → sentence → hard wrap with overlap, keeps code fences and tables atomic, and `map_reduce` merges type-agnostically so 2c can hand it typed records instead of strings.

`llm.py` is now the `llm/` package with re-exports, so existing imports still work. urllib retained — reasonable, nothing here needs streaming or pooling.

Fixtures agent is still running. I'm holding 2b until it lands: 2b's extractor tests should run against the real fixture mailbox rather than inventing their own PDFs, and both would otherwise edit `../pyproject.toml` at the same time.

The `analysis.json` question from my last message is still open, and it's the one that gets expensive to change later — cache (cheap now, re-extract on every schema change) versus versioned artifact (migration code, but hours of local inference preserved). I'll default to versioned artifact if you don't have a preference.
