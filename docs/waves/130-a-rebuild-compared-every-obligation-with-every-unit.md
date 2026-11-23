# A rebuild compared every obligation with every unit

Wave 130: the index build made faster without a cache and without changing a row, after
[wave 129](129-a-sentence-in-a-source-file-is-found-where-it-was-written.md)'s build-time gate
tripped. Part of the development log split described in [`docs/waves/README.md`](README.md).
Numbered 126 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (21 November).

---

[Feature 42](../features/42-voice-messages-and-every-sentence-findable.md) §4 makes build time a
gate, because the workshop rebuilds the whole index after every annotation. Wave 129 measured it
on the gate's own archive (`tests/fixtures/gate_archive.py`, 10,251 units, every second chat unit
analysed): 29 to 31 s after module 5, against 21 to 22 s before it and a bound of 10 s per 10,000
units. The largest single cost was not module 5's. Tier 2 of `relations.derive_relations` tested
every unanswered obligation against every analysed unit.

## What changed

- **Tier 2 of `derive_relations`** (`index/relations.py`). The walk over every unit is a map built
  once, keyed by person, kind and whether the unit is a chat, each entry a date-sorted list read
  with `bisect` for the 90-day window. Candidates are put back in the order the old walk took
  them (unit, then position in the unit), so the cap of three and the same-speaker count decide
  as before.
- **`_cut_unit`** (`index/build.py`) reads a unit's texts through the new
  `ArchiveStorage.source_documents` (`archive/storage.py`), which `load_unit` uses too, so there
  is one reading of the texts verification read. It no longer reads `unit_metadata.json` a second
  time or parses `email.eml`'s addresses.
- **`SpanIndex`** (`analysis/attribution.py`) normalises a file's spans for quote lookup on the
  first lookup, not when the file is cut. Only a file some record cites is ever looked up.
- **Chat addressees** (`archive/chat_spans.py`). "Everyone else in the conversation" is built
  once per speaker and shared by that speaker's lines.

Tests: `tests/test_relations_tier2_pin.py` pins 27 tier-2 rows over nine units and five people,
including a case where the cap must cut in unit order; it was seen passing on the old code first,
this being a change that must alter nothing. `tests/test_source_documents.py` holds the two
readings of a unit's texts equal.

## How it is known that no row changed

The builder and, independently, a second agent built the index with the earlier code (`041dcad`)
and with this change and compared every table row by row, FTS tables and their shadow tables
included, leaving out only the build time:

- the gate's archive, twice, on archives each agent generated itself: identical (31 tables,
  445,609 rows in the second agent's count);
- that archive holds no relations, so tier 2 was compared apart: the builder ran the old and the
  new function on 40 random cases (18,529 relation rows), and the second agent built ten
  adversarial archives of 120 to 300 units (groups of up to 15, owners, dates 89, 90 and 91 days
  apart, units without dates, broken metadata, translations): all identical.

One difference is on the terminal only: a warning about an unreadable `unit_metadata.json` is
printed once per unit, not twice.

## What it measured

Full `build_index_for` on the gate's archive, three alternating runs per arm, by the second agent
(the builder's figures agree within a second):

| code | mean | per 10,000 units |
|---|---|---|
| before module 5 (`a57d1bf`, two runs) | 20.1 s | 19.6 s |
| module 5 (`041dcad`) | 30.4 s | 29.7 s |
| this wave | 21.9 s | 21.4 s |

`derive_relations` went from about 5.6 s to 0.15 s, `_cut_unit` from about 7 s to 4.8 s.

- **The doubling bound holds on this archive:** 1.09 times the build before module 5.
- **The 10-second bound does not,** and did not before module 5.
- **Not measured again:** the archive with no chat unit analysed, where wave 129 measured 2.3
  times. `derive_relations` does no work there, so only `_cut_unit`'s gain applies.

`make test`, run by the main session: 5,099 passed, 31 skipped, 4 xfailed.

## What it deliberately left alone

- **The per-unit passage cache** (the page's remedy 2). It is the owner's choice and was not
  made.
- **Batching `write_unit`'s inserts.** Built, measured at no gain (2.7 to 3.0 s either way),
  and reverted: its time is in cutting and in the date columns, not in the inserts.
- **`chat_spans._minute`,** a `strptime` per chat line, the largest single cost left inside
  `_cut_unit`. Not on this wave's list.
- **Sharing `_insert_documents`' classification with the reading of the texts.** Its roles do
  not map one to one onto what verification read, so each Markdown file is still classified twice.
- **The owner's own archive.** Every figure is from generated archives.
