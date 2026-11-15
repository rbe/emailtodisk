# The tracker said "open" and meant "filed here"

Wave 110: the dated registers' open and partly closed findings become bugs 100–135, and bug 99
files `budget` failing on the built-in defaults. `docs/bugs/` now counts 29 open and 11 partly
fixed, where it counted 2 and 1. Module 8 of `DECISIONS.md` → Next is done. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

`docs/bugs/README.md` showed 2 open entries. Its own paragraph said why that was not the answer:
three dated registers held findings "not yet folded in", so "0 open" in an area meant "none filed
here", not "none known". The real list was spread across three status banners, each in a different
form, and a reader who wanted "what is still wrong with the code" had to read all three and the
work queue, and add them up.

The 22 August audit had planned this as its last step, "because the tracker's numbering is
load-bearing and should be extended deliberately rather than by an outside pass". The owner queued
it as module 8 on 9 November.

Bug 99 was found on 15 November, while asking what this session had left unrecorded:
`corpus budget --no-measure` with no `config.json` fails `schema fits num_predict` (about 5450
against 4096) and `context reserves room for the answer` (1024 against 4096). It was mentioned in
passing on [wave 108](108-the-hosted-provider-inherited-a-verdict-about-a-request-it-never-makes.md)
and filed nowhere.

## What changed

- **37 entries, bugs 99–135**, in the house form: severity and status first, the location, and the
  finding they came from, linked. Each says what is wrong in a few sentences, what is fixed so far
  where it is partly fixed, and where it is queued. The reproductions stay in the registers, which
  each entry links. Severity is the register's own; a partly closed finding keeps its severity and
  becomes **Partially fixed**.
- **Where they went.** Export: ACQ-3, RC19, RC24. Extraction: RC17, EXT-3. Analysis: RV2, RV4, RV5,
  RV7, RV8, RV10. Config & CLI: bug 99, C10's remainder, L9. Index & chat: I2, the relation, query
  and timeline findings (RQ2–RQ12), the chat importer's (A4-chat, RC18 with A5-chat, RC22), and the
  workshop's (RC16, RW5–RW11). The workshop has no area file. `tests/test_bugs_tally.py` fixes the
  list of seven, so its findings sit beside the index they read, and `index-and-chat.md` says so.
- **Two findings already had entries.** C10's fixed half is [bug 66](../bugs/config-cli.md), so its
  remainder is a new Open entry rather than a second copy. EXT-3's check produced
  [bug 97](../bugs/export.md), fixed; EXT-3 itself is bug 104.
- **`docs/bugs/README.md`**: both tables recounted, 135 entries (10 Critical, 39 High, 68 Medium,
  18 Low). The "not the whole list" paragraph now says the registers are folded, and points to
  module 7 and the waves for the smaller limits a wave left on purpose, which are not bugs.
- **The banners**: the 22 August audit and the 28 September review each map every folded finding
  to its bug, and are brought forward to this wave. The 2 November review has no open finding
  and is unchanged.
- **`DECISIONS.md` → Next**: module 8 is done. Bug 99 joins module 9, because choosing the defaults
  needs the measured response sizes, and modules 1–8 are the ones that need no model.

## How the states were checked

The open and partly closed states are the banners', which were checked against the code on
9 November. Waves 103–109 cite none of these findings. On 15 November three were re-read in the
code, and each still held:

- ACQ-3: `acquire/imap.py` still digests `body_text` alone.
- RQ3: tier 2 skips chat pairs and not mail.
- RC17: the chat importer still reads with `errors="ignore"`.

Bug 99 was run, with no model call. The other entries were not re-run, and each says which register
holds its reproduction.

## What it deliberately left alone

- **The registers' findings.** They stay as written; only the banners changed.
- **Closed findings.** A finding a wave closed is not filed: the wave and the banner already record
  it, and an entry would be a second copy of a closed thing.
- **[L15](../AUDIT-2026-08-22.md#l15).** It does not list its claims, so there is nothing to file.
- **The queue's wording.** Modules 3–7 still name findings by register id, and each banner maps the
  ids to bug numbers. Renaming every reference would be churn.
- **Two partial findings nobody has scheduled**: RC24's remainder (bug 102: `decode_header_str`
  drops bytes on purpose, because identities depend on it) and A4-chat's (bug 116: whether WhatsApp
  messages should be sorted). Both entries say "Not queued"; deciding is the owner's.
- **The bug 99 fix.** The defaults are a measurement, not a typo; module 9 measures them.
