# The bench read the operator's mail account

Wave 119: an incident in module 9's measurement on the owner's machine, 18 November, and its fix in
the instruments. No change under `src/`. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

Step 4 of [wave 117's measurement](117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md#the-measurement)
stopped before its first model call:

```
ERROR: this configuration would relocate the mail already exported here.
  Exported mail lives in: the archive root
  ...
  Refusing to import. Run 'corpus nest --dry-run' to see what would move, ...
```

The archive it named was the bench's own synthetic corpus, `.bench/corpus-before-m9`, not the
owner's: `measure()` points `output_dir` there. The bench and the fact tests read `config.json` on
purpose, to measure the model the owner actually runs, and with it came the owner's IMAP account.
`materialise_fact_corpus` writes the synthetic mail at the corpus root, then imports the chat and
directory fixtures; since [wave 102](102-an-import-took-whatever-its-source-pointed-at.md) every
import first checks that no mail sits outside its configured stream's `<account>/<folder>/` tree,
and mail at the root of an archive whose config names an account is exactly that. Every hermetic
test builds the corpus with no account configured, so the suite never saw it. The extraction fact
tests (step 5) build the same corpus and would have stopped the same way. The relation fact tests
(step 8) build only mail and import nothing, so they were not affected.

## What changed

`tests/fixtures/corpus.materialise_fact_corpus` builds the corpus as if no mail account were
configured: `imap` and `accounts` are reset to their defaults for the imports, and nothing else in
the settings changes. The corpus has no IMAP stream, so there is nothing for the check to protect.
The bench's `--src` arm takes its fixtures from this checkout, so the before package gets the same
fix; it was checked against a copy of `f40ddd0`'s `src/` with an account configured (23 units
built).

`tests/test_m9d_fixtures.py` gains two tests, both written to fail first with the owner's
`RelocationRefused`: the corpus builds under settings that name an account, and a second bench run
of one label, over the corpus the first left behind, measures the same units. The owner's
half-built `.bench/corpus-before-m9` therefore needs no cleanup.

## What it deliberately left alone

- **The import check itself.** It refused correctly: by the configuration it was given, that mail
  was in the wrong place. The fault was handing a synthetic corpus the operator's account.
- **The owner's real archive.** The run never touched it. Whether it still needs `nest` is
  [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md)'s step 2, run after the measurement.
- **The other settings `config.json` brings into the bench** (model, decoding, time zone, owner
  addresses) stay: they are what the measurement is about.
