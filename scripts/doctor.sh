#!/usr/bin/env bash
# Verify the machine matches this repo's expectations. Exits non-zero on any failure.
set -u
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLAUDE_DIR="${CLAUDE_DIR:-$HOME/.claude}"
fail=0
ok()   { printf '  ok    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; fail=1; }
warn() { printf '  warn  %s\n' "$1"; }

echo "tools"
for t in git gh jq rg fd fzf tmux direnv mise uv go node claude; do
  command -v "$t" >/dev/null 2>&1 && ok "$t" || bad "$t missing (brew bundle --file=$REPO/Brewfile)"
done

echo "claude"
if command -v claude >/dev/null 2>&1; then
  v=$(claude --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
  need=2.1.269
  if [ -n "$v" ] && [ "$(printf '%s\n%s\n' "$need" "$v" | sort -V | head -1)" = "$need" ]; then
    ok "claude $v (>= $need, has plugin eval)"
  else
    warn "claude ${v:-unknown} < $need: run 'claude update' to use plugin eval"
  fi
fi
jq -e . "$CLAUDE_DIR/settings.json" >/dev/null 2>&1 && ok "settings.json valid JSON" || bad "$CLAUDE_DIR/settings.json missing or invalid"
jq -e '.permissions.deny | length > 0' "$CLAUDE_DIR/settings.json" >/dev/null 2>&1 && ok "permission denylist present" || warn "no permission denylist merged"
[ -L "$CLAUDE_DIR/CLAUDE.md" ] && ok "CLAUDE.md linked" || warn "CLAUDE.md not linked"
for s in "$REPO"/skills/*/; do
  n=$(basename "$s"); [ -L "$CLAUDE_DIR/skills/$n" ] && ok "skill $n" || bad "skill $n not linked"
done
for a in "$REPO"/agents/*.md; do
  n=$(basename "$a"); [ -L "$CLAUDE_DIR/agents/$n" ] && ok "agent ${n%.md}" || bad "agent ${n%.md} not linked"
done

echo "git"
[ "$(git config --global commit.gpgsign)" = "true" ] && ok "commit signing on" || warn "commit signing off"
gh auth status >/dev/null 2>&1 && ok "gh authenticated" || warn "gh not authenticated (gh auth login)"

exit $fail
