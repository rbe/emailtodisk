#!/bin/sh
# PreToolUse/Bash: refuse `git add` that stages everything.
#
# The working copy can hold real mail folders, so a bare `git add -A` (or
# `git add .`) can commit correspondence that must never enter history.
# Staging explicit paths is the rule; `git add -A src/ tests/` is fine because
# the pathspec bounds it. Ran 78 times before this hook existed.

command=$(jq -r '.tool_input.command // ""')

# A `git add` whose arguments are only stage-everything flags, up to the next
# shell separator, has no pathspec to bound it.
bare='(^|[;&|(]|&&|\|\|)[[:space:]]*(sudo[[:space:]]+)?git[[:space:]]+add([[:space:]]+(-A|--all|-u|--update|\.))+[[:space:]]*($|[;&|)])'

if printf '%s' "$command" | grep -Eq "$bare"; then
  jq -n '{
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      permissionDecision: "deny",
      permissionDecisionReason: "Bare `git add -A` / `git add .` stages the whole working copy, which in this repo can hold real mail folders. Stage explicit paths instead — e.g. `git add src/ tests/` or `git add -A src/ tests/` (a pathspec bounds it). See .claude/memory/never-stage-the-whole-working-copy.md"
    }
  }'
fi
exit 0
