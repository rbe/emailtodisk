# Model default change, and token-count shorthand

The default model moves to `gemma4:12b` once newer model cards became known, `num_ctx`/token-budget settings gain `16k`/`256k`/`1m`-style shorthand, and a five-file broken-string-literal regression introduced by an earlier find-and-replace is repaired. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## Model default → gemma4:12b, and token-count shorthand

Gemma 4 shipped 2026-04-02 (after my knowledge cutoff); Qwen 3.5 likewise. The
earlier gemma3/qwen3 recommendations were stale. For a 16GB M4 Air: `gemma4:12b`
is 7.6GB with a 256K context; `qwen3.5:9b` is 6.6GB. `gemma4:26b` (the A4B MoE)
is 18GB — MoE saves compute, not memory, so it does not fit.

- Default model is now `gemma4:12b` (`LLMSettings`, `_default_layer`, the
  `OllamaProvider` constructor default, CLI help, README).
- `parse_token_count()` accepts `16k` / `256k` / `1m` / plain ints, with a 1024
  multiplier (context windows are powers of two, and that is how model cards
  label them). Applied at the single coercion point in `_layer_to_settings`, so
  it works identically from config.json, env, and CLI. Bad values raise naming
  the offending key (`llm.num_ctx: cannot read 'lots' as a token count`).
- Also applied to the `analysis.*_tokens` budgets, which are token counts too.
- New `--num-ctx` flag, wired through `CLI_ARG_MAPPING`.
- `../config.json` gained an `llm` section next to the existing flat legacy keys.

Repaired along the way: a find-and-replace had left five unterminated string
literals across `test_analysis.py`, `test_analysis_render.py`, and
`test_settings.py` (`model="qwen3:8b,`), which broke collection in three files.

Why `num_ctx` is a quality setting: a 120k-char document needs ~5 chunks at 8k,
3 at 16k, and exactly 1 at 32k — at which point the map-reduce merge, and the
whole class of cross-chunk dedupe errors, disappears.

371 tests pass.
