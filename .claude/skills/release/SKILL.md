---
name: release
description: >-
  Placeholder — the release procedure is not defined yet. Use when asked to
  cut, tag or prepare a release: it lists what is known and what the owner has
  still to decide, and stops before any tag, version bump or push.
---

**The owner has not defined a release yet.** Do not invent one: no tag, no
version bump, no changelog file, no push of a release, until the owner has
written the procedure into this file.

## What is true today

- `pyproject.toml` says `version = "0.1.0"`. The repository has no tags and no
  CI configuration.
- The record of what changed is the wave log,
  [`docs/waves/README.md`](../../../docs/waves/README.md); there is no
  changelog.
- Several names are "kept for one release" with no release defined to end
  them: the console script `email-pipeline` and the aliases `export`, `import`
  and `--dir` (`README.md`, `pyproject.toml`). Retiring the legacy console
  scripts is queued as decided in
  [`DECISIONS.md` → Next](../../../docs/DECISIONS.md#next), module 7.

## Open for the owner

What a release is (a tag on `main`, a version bump, a build); the gate before
it; where its notes come from; which aliases it retires; who pushes it.

When asked to release before this is filled in, report the state above and
ask; tagging and pushing are outbound and wait for the owner's confirmation
regardless.
