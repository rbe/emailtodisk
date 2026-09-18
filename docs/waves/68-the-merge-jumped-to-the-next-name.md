# The merge jumped to the next name

Wave 68: Merge sits next to the person, and the card stays on that
person until Next. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

[Wave 67](67-the-merge-list-closed-after-one-name.md) kept the merge list
open so several queue cards could use the same filter, then advanced the
queue as soon as the source spelling left it. The next stub occupied the
same slot. The operator was still looking at the person they had just
built. The Merge button sat at the far edge of a wide row.

## What changed

- **Merge is next to the name**, not at the right edge of the list.
- **A merge holds the target person** until Next. The filter stays. Next
  opens the next queue card; Merge then writes that card.

## What it deliberately left alone

- **One merge is still one source into one target.** Holding the card is
  not a bulk tick.
- **The picker still stays open.** Closing Merge into… is still how the
  list goes away.
