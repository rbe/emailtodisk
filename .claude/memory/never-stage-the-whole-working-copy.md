---
name: never-stage-the-whole-working-copy
description: Stage explicit paths; never `git add -A`/`.`/`-u` — the working copy can hold real mail
type: feedback
---

Stage the paths you changed (`git add src/... tests/... docs/...`). Never a bare
`git add -A`, `git add .`, or `git add -u`. A pathspec is what makes it safe, so
`git add -A src/ tests/` is fine.

**Why:** on 2026-08-18 a bare `git add -A` swept `to_analyze/<message folder>/` — a
real exported message, `email.eml` and all — into a commit. The repo has no remote,
so nothing left the machine, and the commit was reset and re-made from explicit
paths. Real exports sit in or beside the repo root, so this is a standing hazard.
It ran 78 times before it was written down.

**How to apply:** name the paths. `.gitignore` also ignores mail by the filenames the
export stage writes (`email.eml`, `message_body.*`, `export_metadata.json`,
`unit_metadata.json`) plus `to_analyze/` — a backstop for a historical name the
owner has removed, not a licence, since a new artifact name would slip straight
through it. After any accidental staging of mail,
check `git log --all --name-only` and tell the owner the objects survive in
`.git/objects` until the reflog is expired and gc'd; that cleanup is theirs to
authorise.

Enforced, not just written down: `.claude/hooks/block-bare-git-add.sh` refuses the
bare forms via a `PreToolUse` hook in `.claude/settings.json`. The rule previously
lived only in machine-local memory, where worktree sessions never saw it.

Related: [[local-only-processing-constraint]], [[verify-agent-claims-independently]].
