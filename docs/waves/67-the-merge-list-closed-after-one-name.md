# The merge list closed after one name

Wave 67: the merge picker stays open with its filter, so several queue
cards can use the same short list. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

[Wave 66](66-merge-into-was-a-combo-box.md) replaced the combo box with a
searchable list, then closed that list whenever the card changed. A merge
loads the next spelling, so the filter of five Schmidts vanished and three
applicable rows had to be found again. The next card is often the same
kind of decision.

## What changed

- **The picker stays open** across Keep, Ignore, Distinct and Merge, and
  across Previous / Next. The search string and the last chosen person
  remain. Enter repeats that person for the new card. Closing Merge into…
  is still how the list goes away.

## What it deliberately left alone

- **One merge is still one source into one target.** The list does not
  check several rows at once. Three applicable people are three clicks,
  on three cards or on three targets, not a bulk tick.
- **No fuzzy match.** The filter is still a substring.
