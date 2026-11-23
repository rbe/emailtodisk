# An empty archive path ran the wrong bench

Wave 121: an incident in step 7 of
[module 9's measurement](117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md#the-measurement)
on the owner's machine, 21 November, and its fix in `scripts/bench_prompt.py`. Instruments only.
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

Both `--relate .bench/reply-edges-archive.json` runs stopped at once: the file was not there, so
the dump before them had written nothing. The dump writes its file whenever it reads the index,
even with no pairs. So it either stopped on an error, or never ran as a dump.

The script made the second easy. The step reads `--dump-reply-edges "$ARCHIVE"`, and in a shell
where `ARCHIVE` is not set (a new terminal does not keep step 0's variable) that passes an empty
string. `main` tested the option for truth, so `""` read as "not given": the run fell through to an
ordinary extraction bench under the label `archive`, many minutes of inference, and wrote no dump.
The next step's message, "neither 'fixtures' nor a file from --dump-reply-edges", did not say that
the file was simply missing.

Which of the two happened on the owner's machine was not established from this end; the owner's
next run of the dump says which.

## What changed

- `--dump-reply-edges` is tested for being given, not for truth, and an empty or blank path is
  refused before anything is measured or written, asking whether `ARCHIVE` is set in this shell.
- `--relate FILE` for a file that does not exist says so, and names the command that writes it.

`tests/test_m9d_fixtures.py` gains a test for each; both fail on the old script.

## What it deliberately left alone

- **A record labelled `archive`** that such a run may have left in `.bench/` stays: it is a valid
  extraction record of the synthetic corpus, and no comparison in the measurement reads it.
- **The command list** in wave 117 is unchanged. It sets `ARCHIVE` in step 0, which holds in one
  terminal.
