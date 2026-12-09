#!/usr/bin/env bash
# Handles PostToolUse (edit_file|write_file) and PostInvocation:
# - PostToolUse: formats an edited .nix file with nixfmt (what `nix fmt` runs)
#   and queues any parse error or untracked-file reminder for PostInvocation.
# - PostInvocation: drains queued notices and injects them as a systemMessage
#   so the agent sees parse errors and `git add` reminders immediately.
set -u

input=$(cat)
event=$(jq -r '.hookEventName // empty' <<<"$input")
conv_id=$(jq -r '.conversationId // "default"' <<<"$input" | tr -cd 'A-Za-z0-9_-')
queue="/tmp/agy-nix-post-edit-${conv_id:-default}.txt"

if [[ $event == "PostInvocation" ]]; then
  if [[ -s $queue ]]; then
    msg=$(cat "$queue")
    rm -f "$queue"
    jq -n --arg m "$msg" '{injectSteps: [{systemMessage: {systemMessage: $m}}]}'
  else
    printf '{}\n'
  fi
  exit 0
fi

# PostToolUse must output `{}` on stdout.
printf '{}\n'

# Skip if the edit/write tool itself failed.
err_field=$(jq -r '.error // empty' <<<"$input")
[[ -z $err_field ]] || exit 0

file=$(jq -r '.toolCall.args.Path // .toolCall.args.path // empty' <<<"$input")
[[ $file == *.nix && -f $file ]] || exit 0

repo=$(jq -r '.workspacePaths[0] // .cwd // empty' <<<"$input")
if [[ -z $repo ]]; then
  repo=$(cd .. && pwd)
fi
repo=${repo%/}
case $file in "$repo"/*) ;; *) exit 0 ;; esac
cd "$repo" || exit 0

if ! err=$(nixfmt "$file" 2>&1); then
  printf 'nixfmt failed on %s:\n%s\n' "$file" "$err" >>"$queue"
  exit 0
fi

rel=${file#"$repo"/}
if [[ -z $(git ls-files -- "$rel") ]] && ! git check-ignore -q -- "$rel"; then
  printf '%s is untracked: the flake will not see it until it is staged (git add %s).\n' "$rel" "$rel" >>"$queue"
fi
