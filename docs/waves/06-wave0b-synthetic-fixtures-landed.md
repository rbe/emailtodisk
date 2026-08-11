# Wave 0b landed — synthetic fixtures finished

The synthetic mailbox generator (`tests/fixtures/mailbox.py`) and `make testdata` land, plus a real zero-byte-attachment bug found and fixed in the course of building the fixtures. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

### Wave 0b landed — synthetic fixtures

`../tests/fixtures/mailbox.py` (`build_eml`, `build_messages`, `build_mailbox`, `eml_bytes`,
`MailboxSpec`, 21 message groups / 24 messages), `tests/fixtures/__init__.py`,
`../tests/conftest.py` (`synthetic_mailbox`, `settings_for` — always `config_file=None, env={}`
so tests can never pick up the real `../config.json`), `../tests/test_fixtures.py`, plus a
`make testdata` target writing to a gitignored `../.testdata`.

The fixture builder calls the real `MailboxStorage.create_email_dir` and
`mail_exporter.extract_body_and_attachments` rather than re-implementing their rules,
so the corpus tracks the code under test. Pillow stamps `/CreationDate` into the
scanned-PDF fixture, which is neutralised in `mailbox.py` to keep builds byte-identical.

Bug found and fixed here (mine, not an agent's): `write_attachment` used
`if not payload: return None`, so a zero-byte attachment was silently dropped instead
of written as an empty file. Now only an undecodable part (`payload is None`) is
skipped. The `xfail(strict=True)` guarding it is flipped to a plain assertion.

No xfails remain in the suite.
