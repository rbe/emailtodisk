# The hosted provider inherited a verdict about a request it never makes

Wave 108: `budget` stops failing the grammar check for `--remote openai` over a thinking switch that
provider never sends, and `docs/backends.md` names three backends and five checks. The 2 November
review's [N12](../AUDIT-2026-11-02.md#n12) closes. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`OpenAIProvider` subclasses `OMLXProvider`, and inherited its `effective_constrained_decoding`:
with `llm.enable_thinking` on, oMLX's deliberation lands in the one content channel and xgrammar
is silently dropped, so the method reports `none`. The hosted provider never asks for thinking —
its `from_settings` passes `enable_thinking=False` — and its own `unsupported_settings` says the
switch is ignored. So with thinking on in `config.json` and `--remote openai`, `budget` printed
both, one under the other:

```
Backend     constrained decoding: none (backend can do best_effort), thinking channel: none
⚠️  llm.enable_thinking is set, but OpenAIProvider keeps deliberation in a 'none' channel, so it is ignored
  ❌ constrained decoding is in force: the schema is NOT being applied - llm.enable_thinking is on, and deliberation defeats xgrammar on this backend …
    set llm.enable_thinking to false
```

Reproduced on 14 November, before the fix, with `corpus budget --remote openai --no-measure` against
an empty scratch archive and a scratch `config.json` holding only `{"llm": {"enable_thinking":
true}}` — no model call and no network. The failing check described a request the run does not
make, and its remedy changed nothing the provider sends.

`docs/backends.md` spoke of "this project's two backends" (`PROVIDER_REGISTRY` holds three, and the
hosted one was not mentioned), and of "four other" checks where `build_checks` makes five: `context
leaves room for a carried block` was missing.

## What changed

- **`llm/openai_provider.py`**: `OpenAIProvider.effective_constrained_decoding` returns its declared
  `best_effort` with no reason, because the thinking it would be defeated by is never sent.
- **`tests/test_budget.py`**: `test_the_hosted_provider_is_not_charged_with_a_thinking_switch_it_never_sends`
  asserts the provider's verdict, that `from_settings` sends thinking off, and that `build_checks`
  adds no grammar check. Seen failing before the fix (`'none' != 'best_effort'`).
- **The same command after the fix** prints `constrained decoding: best_effort`, the "ignored"
  warning, and no grammar check. The two checks it still fails (`schema fits num_predict`, `context
  reserves room for the answer`) fail on the default settings for every provider.
- **`docs/backends.md`**: section 3 names the third backend — hosted, only on `--remote openai`,
  thinking always off, `best_effort` decoding; section 5's table has its row; section 7 says five
  and describes the carried-block check (a chat burst carries the end of the one before it; the
  check sizes the largest such block in the archive, or a representative one).
- **The record**: N12 moves to Closed on the review's banner; module 7 of `DECISIONS.md` → Next
  marks it done.

## What it deliberately left alone

- **oMLX's verdict.** Unchanged, and still tested: thinking on oMLX does defeat the grammar.
- **The class hierarchy.** `OpenAIProvider` keeps subclassing `OMLXProvider` for the protocol;
  this overrides the one method whose answer depends on what is sent, as `is_local_for` already
  does for locality.
- **Whether a hosted model honours `json_schema`.** `best_effort` says it may not; measuring which
  hosted models do is a run with `--remote`, the operator's call.
- **A numbered bug.** N12 is recorded on the review and here; filing the review's findings into
  `docs/bugs/` is module 8.
