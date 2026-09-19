# Merge jumped to the other person

Wave 75: a merge leaves you on the person you were filing; identities
are listed and can be taken off. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

[Wave 68](68-the-merge-jumped-to-the-next-name.md) held the merge
*target* until Next, so a queue write jumped to that person. The list
editor folded the open record *into* the name you clicked, so the
editor closed or switched. Aliases were a textarea: you could add an
identity and not see who already held an address, and taking one off
meant deleting a line and hoping Save did not put it back.

## What changed

- **Queue merge stays in the queue.** The card is the unknown; Merge
  still folds it into the person you pick. After the write the next
  queue card opens. The filter stays. The target is not shown as a
  held card.
- **List merge folds into the open record.** Merge next to a name
  absorbs that person into the one you are editing. The editor stays
  there. The new identities appear on that record.
- **Identities, with Remove.** The editor lists each name and address
  on the person. Remove calls `POST /api/people/detach`. A leftover
  name returns as a stub (back in the queue). An address is only
  dropped. The display name is not removable. On a review card, a
  mailbox already in `people.json` names that person and can be taken
  off them. Chips that already belong to someone else say so.

## What it deliberately left alone

- **One merge is still one source into one target.** The queue and the
  list only differ in which side is the source. The queue card is
  still the unknown. The open list record is the one you are filing.
- **Detach does not invent a person from an address.** A mailbox
  without a name is not a stub. Rebuild the index to see it as
  unresolved again. A name that is already ignore, review or distinct
  is not restored.
- **Save still writes display name and notes.** Add on the editor is
  the extra identity; it is the same `save` verb with one more alias.
