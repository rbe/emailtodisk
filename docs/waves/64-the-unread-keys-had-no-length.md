# The unread keys had no length

Wave 64: a truncated generation now names every completion-field length and
every token-count the server sent, and a one-unit nested-quote mailbox lives
under `.bench/quote-stall/`. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

Wave 62 named two channels: `content`/`response` and `reasoning_content`/
`thinking`. A real unit then failed at 8192 tokens with 977 characters of
JSON, 0 characters of `reasoning_content`, and a cut inside
`„…finden"`. That still could not answer whether a *third* key held the
missing tokens, or whether `usage` carried `reasoning_tokens` the parse
never read. The production code copies two names; any other name was
invisible.

The nested quote itself lived only in a 2599-unit archive. Re-running
`--only-repair` there is the wrong experiment: it spends eight minutes per
failure and cannot isolate the quote from the rest of the message.

## What changed

- **`truncated_payload_report`** prints `response fields: name=N …` for every
  string (and nested) key on the completion object, as lengths, never as
  bodies. A 7000-character field we do not copy into `thinking` is now a
  line, not a mystery. Lengths are taken from the raw payload, before
  `strip()`, so whitespace padding that the parse then drops still has a
  number.
- **`usage: name=N …`** prints every integer token-count the server sent
  (`completion_tokens`, `prompt_tokens`, `reasoning_tokens`, `eval_count`,
  …), not only the one copied into `eval_count`.
- **`make quote-stall`** writes one synthetic booking-confirmation unit to
  `.bench/quote-stall/`. The body carries the mixed quotes
  (`„Faszination Fastfood … finden"`) that cut the real generation. It is
  not in `ALL_GROUPS` and `make testdata` does not build it.

## What it deliberately left alone

- **No prompt or schema edit.** The `--explain` trace still shows a fight
  over `file`; that is a `prompt_id` change and wants a bench, not this
  instrument. Production JSON already emits `source.file`.
- **`num_predict` stays 8192.** Raising the cap would hide a stall rather
  than name it.
- **Truncated JSON is still refused, not salvaged.** A cut-off document is
  not an answer.
- **The default corpus is unchanged.** Adding this unit to `make testdata`
  would make every coverage walk pay for a stall fixture.
- **No file on disk.** Same as wave 62: the snippet is the model's attempt
  to quote the unit.
- **`--debug-payloads` still never prints request bodies.**
