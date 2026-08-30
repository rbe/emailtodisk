#!/bin/sh
# PreToolUse/Bash: refuse hand-rolled Python patching of src/ or docs/.
#
# The pattern is read_text() -> assert s.count(old) == 1 -> replace -> write_text(),
# which is Edit's unique-match-or-fail contract rebuilt without its atomicity.
# Twice it wrote successfully and then crashed on the verification import,
# leaving a module unimportable. Edit fails BEFORE touching the file.
#
# Read-only probing with a heredoc stays allowed — only writes are refused.

command=$(jq -r '.tool_input.command // ""')

is_python=$(printf '%s' "$command" | grep -Eqi '(^|[[:space:]])(python3?|uv[[:space:]]+run[[:space:]]+python3?)([[:space:]]|$)' && echo yes)
[ "$is_python" = yes ] || exit 0

# A write call, and a quoted path rooted at src/ or docs/.
writes=$(printf '%s' "$command" | grep -Eq 'write_text\(|writelines\(|\.write\(|open\([^)]*["'"'"'][wa]\+?["'"'"']' && echo yes)
targets=$(printf '%s' "$command" | grep -Eq '["'"'"'](\./)?(src|docs)/' && echo yes)

if [ "$writes" = yes ] && [ "$targets" = yes ]; then
  jq -n '{
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      permissionDecision: "deny",
      permissionDecisionReason: "This rewrites a file under src/ or docs/ from a Python heredoc. Use Edit (or Write for a whole new file) instead: Edit fails before writing when the old string is missing or ambiguous, where this script can write and then crash half-applied. Reading files with a heredoc is still fine."
    }
  }'
fi
exit 0
