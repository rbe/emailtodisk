# A date in a file name was counted as copies

Wave 145: the leftovers scan in `corpus report` looks for an attachment's earlier copies in the
folder, not by counting up to the number in its name. Part of the development log split described
in [`docs/waves/README.md`](README.md).

---

[Wave 116](116-what-each-module-left-was-still-on-the-list.md) added the leftovers section to
`report`: attachment copies an earlier `--full` re-export wrote (`scan_2.pdf` with the same bytes as
`scan.pdf`). To decide whether `stem_N.ext` was such a copy, `_reexport_copies` built every name an
earlier export could have written before it, `stem.ext`, then `stem_2.ext` up to `stem_<N-1>.ext`,
and looked each one up in the folder.

On 26 November 2026 the owner ran `corpus report` on his archive. It grew past 25 GB and never
finished; his Ctrl-C traceback ended in `_reexport_copies`, line 121. The pattern that decides
whether a name is a numbered copy matches any name ending in `_<digits>`, and real attachments end
that way for other reasons: `Rechnung_20240115.pdf` carries a date. For such a file the list held
about 20 million strings. The cost followed the number in the name, not the folder, which is why the
synthetic mailbox, whose copies are `_2`, never showed it. It was written in wave 116 and found by
the first run on a real archive. `corpus report` is the only command that reaches the scan
(`build_report` is its only caller), so it was the only command affected; the failure was
[bug 144](../bugs/analysis.md).

## What changed

- `_earlier_names` replaces the list. It returns the unnumbered name if the folder has it, then every
  file of the folder named `stem_K` + extension with 2 <= K < N, in ascending K, spelled as the writer
  spells it (decimal, no leading zeros, ASCII digits). Cost is one pass over the folder's names per
  numbered file.
- For every case the old code could finish the result is the same: the candidates are the same names
  in the same order, minus names that do not exist in the folder, which the lookup skipped anyway.
- `tests/test_m7d_leftovers.py`: a date, a twelve-digit number and a camera timestamp in names do not
  slow the scan (5-second budget; under the old code the test raised `MemoryError` under a 4 GB limit),
  while copies whose earlier file has the same bytes are still named; and a numbered copy is compared
  against the earlier numbered files only (`a_02`, `a_10` and a missing `_1` are not mistaken for
  copies).

## What it deliberately left alone

- **The pattern for what counts as a numbered name.** `_COPY_NAME` still matches any `_<digits>`
  ending. A date-named file is now cheap and, having no earlier file of the same bytes, is not named;
  narrowing the pattern would have changed which files the scan considers, which is a decision about
  what a copy is, not about this failure.
- **What the report says.** The leftovers section, its `--json` keys and `README.md`'s description of
  it are unchanged; nothing an archive needs to run follows from this.
- **Other scans over file names.** Not audited here; this wave fixed the one the traceback named.
