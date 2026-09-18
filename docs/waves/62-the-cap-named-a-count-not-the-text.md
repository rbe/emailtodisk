# The cap named a count, not the text

Wave 62: a truncated generation now reports reasoning length and a bounded
copy of the JSON. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

A unit failed at the 8192-token cap with 988 characters of unparseable JSON.
The error named those two numbers and stopped. 988 characters is not a full
extraction; 8192 tokens is not a short one. JSON costs about 0.3 tokens per
character, so most of the generation did not land in `content` — or the
model was repeating inside a grammar-valid string. The error could not say
which, because it never printed the JSON and never counted the other
channel (`reasoning_content` on oMLX, `thinking` on Ollama). The production
parse reads only `text`. A second generation (`--explain`) showed the model
looping on a prompt contradiction; it still could not show what the
*grammar-on* call had emitted.

`--debug-payloads` does not help: it redacts message bodies on purpose, and
it describes the *request*, not the completion.

## What changed

- **`truncated_payload_report`** is shared by both providers. The truncation
  error now names characters of JSON *and* of reasoning, the tokens-per-character
  ratio when both exist, and a bounded copy of each channel that was non-empty.
- **A payload at or under 2000 characters is printed in full**, so the 988-character
  case is visible. Longer runaways keep the first 800 and last 400 characters,
  with the omitted count in between — a repeating tail survives the clip.
- **Ollama's empty-response branch** still names thinking as the cause, and
  now shows the thinking field when the server filled it.

## What it deliberately left alone

- **No file on disk.** The snippet is the model's attempt to quote the unit,
  so a durable copy beside `analysis.json` would be a second copy of
  correspondence in a failed folder. The error is already tied to that unit
  in the terminal for this run.
- **`--debug-payloads` still never prints request bodies.** This report is the
  *completion*, and only on the path that already refused it.
- **No prompt or schema edit.** The `--explain` trace found a three-way fight
  over `file` (chunk prompt requires it, STRICT SCHEMA forbids it, the grammar
  requires nested `source.file`). That is a `prompt_id` change and wants a
  bench, not this instrument.
- **`diag` still scans two levels.** A nested `account/folder/date/unit` archive
  undercounts here; `report` walks real units. Out of scope.
