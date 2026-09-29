# A re-import copied the history it meant to correct

Wave 88: [bug 86](../bugs/index-and-chat.md) and review [RC6](../AUDIT-2026-09-28.md#rc6)
fixed, [DECISIONS #33](../DECISIONS.md) (a) built, and chat joins
[wave 87](87-a-day-belonged-to-whoever-ran-the-import.md)'s time frame
([RC21](../AUDIT-2026-09-28.md#rc21), `--zone`). Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

A second import of one conversation could go wrong in three ways:

- **RC6.** Every body's header said `Segment 3 of 5`, and the body was the unit's identity. When
  the conversation grew, every body changed, so a plain re-import added a second copy of the
  whole history ("adding one day took 5 units to 11"). `--refresh` rewrote every body instead,
  so all of them were re-analysed.
- **Bug 86.** Wave 86's parser fixes changed what the opening messages parse to, and the
  conversation fingerprint is a digest of exactly those. So `--refresh` refused the same export
  as "a different conversation". The stale digest in `chat_state.json` outlived even a deletion
  of every unit, and bursts made of misread lines stayed behind.
- **RC21.** Telegram titles state their UTC offset, and the parser dropped it. Inside the autumn's
  repeated hour, the wall clock alone put the messages in the wrong order.

## What changed

**A burst is found by where it begins** (RC6).

- The header is `# Segment 3: 2024-03-14 09:00 to 2024-03-14 11:12`, with no total.
  `segments_total` stays in the metadata.
- A stored burst is matched to a new one by the minute its first own message was sent, on the
  declared zone's clock (`burst_anchor`).
- Two bodies are the same burst when everything below their headers agrees
  (`message_lines`). A body written under the old header is therefore not new either.
- A plain import never makes a second copy. A matched burst whose messages changed is counted as
  `changed` and left for `--refresh`.
- Stored units that match no burst are counted, and so are those among them that are a second
  copy of one that did match.
- Of two copies of one burst, the one whose messages read the same is kept, then the one
  already analysed.
- The test the review called vacuous (`first_pass <= second_pass`) now also counts the new
  units. On the old importer it finds 4 new units where one burst was added; now it finds 1.

**`--refresh --reparse`** (DECISIONS #33 (a), bug 86). It is the operator saying the export is
the conversation already imported under its name.

- **The plan.** It prints both digests, then each burst: `unchanged`, `1 -> 2 message(s),
  rewritten in place`, or `new`. It lists every unit to be moved aside and whether its analysis
  goes with it, and marks the ones that begin outside the export's first-to-last span.
- **The writes.**
  - Matched bursts are rewritten in place. Each keeps its folder and its analysis, and
    `summarize --redo-changed-sources` re-runs the ones whose body moved.
  - Every other unit of the conversation moves to `.superseded-reparse-<key>-<digest>/`, with
    its analysis. Nothing is deleted.
  - The digest in `chat_state.json` is replaced, with the old one kept as
    `replaced_fingerprint` beside `reparsed_at`. Every remaining unit's metadata carries the new
    digest.
- `--dry-run` prints the plan and writes nothing. `--reparse` without `--refresh` is refused.
- A refused `--refresh` now says that a changed parser is the likely cause, and names
  `--refresh --reparse` and `--dry-run`.
- **It still refuses another conversation**, in two cases:
  - nobody who spoke in the stored units speaks in the export;
  - the export begins bursts of one stored parse and none of another's. That is the state the
    refusal's own advice creates, when another conversation was imported under the same
    folder name.
- **Bug 86's acceptance check** is `tests/test_chat_reparse.py::TestBug86`, on the bug's own
  export, whose digests are the ones in its evidence (`b21c2bd293c1`, then `03124e386631`):
  - (a) `--refresh` alone still refuses, now naming the re-parse;
  - (b) the re-parse moves exactly the two misdated units aside, with their analyses;
  - (c) a following `--refresh` has nothing to change.

  The bug's fourth step is covered too: a digest that outlived its deleted units is replaced.

**Times** (DECISIONS #32 for chat).

- **WhatsApp.** Lines are read in the zone the exporting phone showed: `time_zone`, or `--zone`
  for an export made abroad. `--zone` is not remembered. A phone writes every time in the zone
  it is in when the export is made, so the zone belongs to the export, not the conversation.
- **Telegram.** Each title's stated offset is kept, and messages sort by the instant (RC21).
- **What is written.** Bodies, anchors, fingerprints, subjects and folder names use the declared
  zone. `date` and `ended_at` carry its offset, and `source_zone` records the export's clock.
- **Unchanged output.** A Berlin export still renders byte-identical message lines and
  identical fingerprints. Only the header changed. This was checked on a WhatsApp and a Telegram
  export that span the March clock change.
- **Two exports, one conversation.** The same chat exported in New York (read with `--zone`) and
  in Berlin makes one set of bursts. The second import finds everything already present.

## What it deliberately left alone

- **The threshold** stays frozen under `--reparse`. A re-parse corrects how messages were read.
  Re-deriving the silence threshold would move boundaries that did not need to move, and lose
  the analyses behind them.
- **Folder names** of rewritten bursts. A folder keeps its date, time and segment number even
  when its burst's position changed. The name is a label; `segment` in the metadata is current.
- **Headers of unchanged bodies** keep `Segment i of N`. Rewriting them would move the body's
  mtime, and `--redo-changed-sources` would re-analyse text that did not change.
- **A plain import after a parser change.** Changed bursts are skipped and counted. But a burst
  that begins where no stored burst does is still imported, so it can sit beside an old burst
  holding the same messages until `--reparse` is run. The printed summary says so.
- **What `--reparse` cannot know.** It cannot tell a correction from a shorter export. The plan
  marks units outside the export's span, and `--dry-run` shows the plan before anything moves.
  Two conversations under one name that share a speaker are refused only once this export
  begins some stored burst.
- **A `--zone` correction** shifts every anchor, so nothing matches: every burst is replaced and
  its analysis moved aside, to be paid for again. Matching by content across a shift was not
  built.
- **The size cap.** When it splits a long paste inside its first minute, two bursts share an
  anchor. They are told apart by their messages, then by order.
- **The workshop's import** passes neither `--zone` nor `--reparse`.
