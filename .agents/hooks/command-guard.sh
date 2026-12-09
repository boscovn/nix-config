#!/usr/bin/env bash
# PreToolUse hook (run_command): enforces repo command policy (deny > ask > allow):
# - deny: bulk git staging/committing (`git add -A/-u/.`, `git commit -a`)
# - force_ask: system switches, sudo, sops, tack update, destructive git ops
# - allow: simple read-only/build/format nix, nh build, nixfmt, and git queries
# - default: ask (respects Antigravity's "Always Allow" cache)
set -u

cmd=$(jq -r '.toolCall.args.CommandLine // empty')
# Normalize leading/trailing whitespace.
trimmed=$(sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' <<<"$cmd")

deny() {
  jq -n --arg r "$1" '{decision: "deny", reason: $r}'
  exit 0
}

force_ask() {
  jq -n --arg r "$1" '{decision: "force_ask", reason: $r}'
  exit 0
}

allow() {
  printf '{"decision":"allow"}\n'
  exit 0
}

ask() {
  printf '{"decision":"ask"}\n'
  exit 0
}

# Match a command prefix at the start of the string or after a shell separator
# (;, &&, ||, |, newline).
sep='(^|[;|&[:cntrl:]])[[:space:]]*'

# 1. Deny bulk staging/committing (user often has uncommitted edits in the tree).
if grep -Eq "${sep}git[[:space:]]+add([[:space:]]+[^;|&[:cntrl:]]*)?[[:space:]]+(-[A-Za-z]*[Au][A-Za-z]*|--all|--update|\.)([[:space:]]|[;|&[:cntrl:]]|$)" <<<"$cmd"; then
  deny "Bulk git add (-A/-u/.) is blocked: stage files by name instead."
fi
if grep -Eq "${sep}git[[:space:]]+commit([[:space:]]+[^;|&[:cntrl:]]*)?[[:space:]]+(-[A-Za-z]*a[A-Za-z]*|--all)([[:space:]]|[;|&[:cntrl:]]|$)" <<<"$cmd"; then
  deny "Bulk git commit (-a/--all) is blocked: stage and commit files by name instead."
fi

# 2. Always ask before switching systems, running sudo/sops, updating pins, or
#    mutating git state destructively.
if grep -Eq "${sep}(nh[[:space:]]+(os[[:space:]]+(switch|boot|test)|home[[:space:]]+switch|clean)|nixos-rebuild|sudo|home-manager[[:space:]]+switch|tack[[:space:]]+update|sops|git[[:space:]]+(push|stash|restore|reset|checkout[[:space:]]+--))([[:space:]]|[;|&[:cntrl:]]|$)" <<<"$cmd"; then
  force_ask "Requires explicit confirmation by repo command policy."
fi

# 3. Auto-allow only simple commands (no chaining, pipes, subshells, redirections,
#    or newlines) matching the read-only / build / format allowlist.
if [[ $trimmed != *$'\n'* ]] && ! grep -Eq '[;|&`<>]|\$\(' <<<"$trimmed"; then
  if grep -Eq '^(nix[[:space:]]+(eval|build|flake[[:space:]]+(check|show|metadata)|fmt|log|path-info|why-depends|derivation[[:space:]]+show|store[[:space:]]+diff-closures)|nh[[:space:]]+(os|home)[[:space:]]+build|nixfmt|git[[:space:]]+(status|diff|log|show|ls-files|blame))([[:space:]]|$)' <<<"$trimmed"; then
    allow
  fi
fi

# 4. Default to ask (never empty, since PreToolUse fails closed).
ask
