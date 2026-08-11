# 6. Disambiguate `dd.mm.yyyy` dates using the analysis's own detected `language`

One design idea from the audits, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

> **No longer motivated.** This idea existed to repair a cost that
> [entry 36](../bugs/analysis.md) predicted and the owner's completed run over 419 analysed
> messages did not find: of 1025 extracted events, **1014 dates are parseable ISO 8601, 1 is
> unparseable, and 10 are missing**. There is no meaningful population of `dd.mm.yyyy` dates
> being routed to Undated Events, so there is nothing here to recover. Entry 36 is closed as
> *not observed in practice* — not fixed, because nothing changed — and this idea closes with
> it.
>
> The reasoning below is kept rather than deleted, because it stays correct and stays cheap.
> It becomes worth building again only if a measurement changes: a different model, a
> reworded extraction prompt, or a corpus in a language whose date convention the current
> model does not already normalise. The diagnostic is the same one entry 36 used — the ratio
> of parseable to unparseable `date` values across a run — and it should be re-run before this
> is picked up, not assumed.

---

**What it is.** `EmailAnalysis` already stores `language` — the detected source language of the
message, filled in by every analyzer strategy. When `language` is German, a `date`/`due` string
matching `dd.mm.yyyy` is unambiguous: day-month order is what German locale convention means by
that shape, so it can be converted to ISO `yyyy-mm-dd` without guessing. This is different from
guessing at `03/04/2024`, which stays refused either way — slash-separated dates aren't
disambiguated by language the way a dotted German date is; only the one shape whose reading is
actually settled by the source language would be converted.

**Problem it solves.** [entry 33](../bugs/analysis.md) made date parsing strict ISO-8601-only, which is the
right call in general — a sort key is the wrong place to gamble on day-month vs. month-day order.
The cost it was expected to carry against a German mailbox ([entry 36](../bugs/analysis.md)) was
that `dd.mm.yyyy`, never actually ambiguous to the reader, would land in the Undated Events
section instead of the chronology. Measured, that cost is 1 event in 1025 — see the note above;
the model emits ISO essentially always. This feature would close that gap for the one case where
disambiguation is genuinely safe, licensed by data already
on the record — not by locale-sniffing the host machine, not by a configured default, and not by
guessing at the cases that are still genuinely ambiguous.

**Cost.** Small. The regex and the conversion are a handful of lines; `language` already exists on
every stored `EmailAnalysis` and needs no new extraction work to populate.

**Open question.** Where does the conversion happen?

- **At extraction time** (`analyzers/structured.py`, before the record is stored) — `analysis.json`
  ends up holding ISO throughout, so every downstream consumer (render, a future export, a
  hand-written script reading the JSON directly) sees a self-consistent artifact. Costs nothing
  extra for a fresh run; an already-analysed mailbox only picks this up on re-inference, or with a
  one-time migration pass rewriting stored `date`/`due` strings.
- **At render time** (`render.py`, alongside `parse_date`) — nothing already on disk has to be
  rewritten or migrated, and an existing mailbox benefits immediately on the next `render`, no
  re-inference needed. Costs a language check at every render call site, and leaves `analysis.json`
  itself holding a still-ambiguous-looking string for anyone who reads the stored artifact directly
  rather than through the renderer.

No new dependency either way — this is a regex and an enum/string comparison against a field
already on the record.
