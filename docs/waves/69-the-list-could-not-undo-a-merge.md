# The list could not undo a merge

Wave 69: the people list is an editor — notes, identities, status, and
merge — so a mistaken queue write is not the last word. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

The queue writes `people.json`. After a merge the operator needed to
change ignore back to kept, add an address, or record why a spelling is
one person. Restore-from-ignore was the only reverse gear, and it
destroyed extra aliases.

## What changed

- **List editor** holds display name, status (kept / stub / ignore /
  review / distinct), address, aliases, and notes. Save writes the
  record. Apply status moves the spelling. Merge into… on the editor
  uses the same searchable list as the queue.
- **`notes`** is a plain string on the person row. The index ignores it.
  Ignore and review still store only the spelling.

## What it deliberately left alone

- **No free-form extra columns.** Aliases are identities; notes are
  prose. The index still joins on name and address only.
- **Ignore, review and distinct are still spellings**, not records.
  Notes do not survive those buckets.
