#!/bin/sh
# PostToolUse: when a read or a command misses a path, show what is there.
#
# Twelve path misses in the session history, and the shape is always the same:
# a filename guessed from a convention, a miss, then another guess. Three of
# them were three attempts at one ADR filename, the third repeating the first
# 7.5 hours later. One `ls` of the parent ends it, so this appends that listing
# to the failed result rather than leaving the next guess to be invented.
#
# Silent on success, and silent when there is no parent to list.
#
# "Success" has to mean the tool's own result, not the text it returned. The
# first version matched "no such file" anywhere in stdout, so `cat` of this
# file, or a grep hit in a log, was answered with "That path does not exist"
# and a listing of the wrong directory - a false statement put into the
# agent's context by the hook written to stop it guessing.

payload=$(cat)

# Where the tool itself complains: an error result, or stderr.
errors=$(printf '%s' "$payload" | jq -r '
  [ (.tool_response | select(type == "string"))
  , (.tool_response.stderr? // empty)
  , (.tool_response.error?  // empty)
  ] | map(select(type == "string")) | join("\n")' 2>/dev/null \
  | grep -Ei 'no such file|file does not exist|cannot find|ENOENT')

# stdout is the command's output, which may merely mention a missing file. Only
# a line in the shape a command prints when it misses counts there:
# `cat: x: No such file or directory`, `ls: cannot access 'x': No such file or directory`.
# The leading command name cannot hold a `/` or be followed by a line number,
# so `grep -n` hits and quoted source lines do not match.
misses=$(printf '%s' "$payload" | jq -r '.tool_response.stdout? // empty' 2>/dev/null \
  | grep -E '^[A-Za-z0-9_.+-]+: .*[Nn]o such file or directory$')

response=$(printf '%s\n%s' "$errors" "$misses" | sed '/^$/d')
[ -n "$response" ] || exit 0

# The tool's own argument is more reliable than parsing prose; fall back to the
# path the message names. Take the field immediately before the complaint rather
# than the first absolute-looking run: the common shell shape is
# `cat: docs/waves/x.md: No such file or directory`, whose path is relative, and
# an anchored /-pattern misses every one of them.
# grep -oE, not sed: a leading `.*` is greedy and eats through to the last colon,
# capturing the empty string on exactly the shape this is here to catch.
missing=$(printf '%s' "$payload" | jq -r '.tool_input.file_path // empty' 2>/dev/null)
[ -n "$missing" ] || missing=$(printf '%s' "$response" \
    | grep -oE "[^:[:space:]]+:[[:space:]]*[Nn]o such file" \
    | sed 's/:[[:space:]]*[Nn]o such file//' | head -1)
[ -n "$missing" ] || missing=$(printf '%s' "$response" \
    | grep -oE '(/[^ :"'"'"']+)+' | head -1)
[ -n "$missing" ] || exit 0
# `ls` quotes the name it could not access: 'x'.
missing=$(printf '%s' "$missing" | sed "s/^['\"]//; s/['\"]\$//")

parent=$(dirname "$missing")
[ -d "$parent" ] || exit 0

listing=$(ls -1A "$parent" 2>/dev/null | head -40)
[ -n "$listing" ] || exit 0
total=$(ls -1A "$parent" 2>/dev/null | wc -l | tr -d ' ')
[ "$total" -gt 40 ] && listing="$listing
… and $((total - 40)) more"

jq -n --arg p "$parent" --arg l "$listing" '{
  hookSpecificOutput: {
    hookEventName: "PostToolUse",
    additionalContext: ("That path does not exist. \($p) contains:\n\($l)\n\nUse a name from this listing rather than guessing again.")
  }
}'
