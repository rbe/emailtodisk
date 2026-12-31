---
id: H-2026-12-31-automatic-version-tags
title: CI tags a new version after the merge
adrs: []
skills: [r-plan, r-develop, r-review]
roadmap: []
proposals: []
---

# CI tags a new version after the merge

## Plan

After a merge that raises the version in `package.json`, CI creates the tag `vX.Y.Z`. Out of scope: a new version, a publish, and the pins of other repositories.

The owner chose on 2026-12-31 that every subsystem of OrgMe is pinned by a tag and that the tags are automatic.

- size: small, because one Makefile setting and its description change.

## Develop

`TAG_VERSION_FILE = package.json` stands in the `Makefile` before the include of `sdlc.mk`. `docs/pipeline-rules.md` says how a tag is made. The pull request also moves the pin of RalfSkills to v0.51.0, because the setting needs that version. `pyproject.toml` repeats the version, and both files say 0.12.0. The newest tag equals the version now, so the merge of this change creates no tag. The tag starts no workflow and publishes nothing.

Decided: nothing without the owner.

## Review

- Gates: `make gates` passed in Podman in a cloud session. The tool image had no Tesseract and no Poppler, and 34 tests were skipped. They need a local model, OCR, or a speech tool. GitHub may start no CI job here.
- Checks (r-security r-privacy r-ux-ui-design r-api-design r-observability r-performance): the change has no listener, no input, no personal data, no screen, and no log line. The secret and the rights of the job `release-tag` come from the shared workflow and do not change here.
- plan: proven: the setting names the file with the version, `make -s release-tag` reads `package.json` at v0.12.0.
- plan: proven: this merge creates no tag, the version in `package.json` equals the newest tag v0.12.0.
- regression: none, this change fixes no fault.
