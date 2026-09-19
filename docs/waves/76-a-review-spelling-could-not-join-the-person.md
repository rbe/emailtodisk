# A review spelling could not join the person

Wave 76: List merge folds a stub or review into the kept person;
Apply status can make a stub of a review. Part of the development log
split described in [`docs/waves/README.md`](README.md).

---

[Wave 75](75-merge-jumped-to-the-other-person.md) listed identities and
stopped the editor jumping to the merge target. The merge *list* still
hid review rows (`kind !== "person"`), and Merge always folded the
clicked name into the open record. Opening a review and clicking the
kept person therefore asked `merge_names` to use the review as the
target, which it refuses. Apply status from review to stub only
cleared `kept` on a people row, then tried to lift a topic, and
returned "That name is not in people.json." After a status that *did*
write, the editor matched on the old status and closed, so the change
looked unsaved. [Bug 85](../bugs/index-and-chat.md).

## What changed

- **Review spellings are merge sources.** The list picker includes
  stubs and review rows. Queue merge is unchanged: the card is still
  the unknown, and the picker is still kept people.
- **The kept person survives.** If one side is kept, that record is
  the target, whichever side is open. The editor stays on the kept
  person. Two stubs still fold the clicked name into the open record.
- **Review can become a stub.** Apply status (and Save, on a
  non-person row) lifts the spelling into `people` as an unedited
  stub. The editor keeps that row instead of closing.

## What it deliberately left alone

- **Keep still refuses a review row.** Ambiguous names need an
  address (or Merge into someone already kept). Status `kept` on a
  review is still that refusal.
- **Queue merge direction is unchanged.** The card folds into the
  person you pick. Reviews never become merge *targets*.
- **Detach, notes and identities are unchanged.** This wave is the
  list merge pair and the status lift.
