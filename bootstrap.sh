#!/usr/bin/env bash
# Idempotent setup for agentic development on macOS or Linux.
#   ./bootstrap.sh            install tools, link Claude config, wire up shell
#   ./bootstrap.sh --no-brew  skip package installs
# Existing files are backed up (*.bak-<timestamp>), never silently overwritten.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_DIR="${CLAUDE_DIR:-$HOME/.claude}"
STAMP=$(date +%Y%m%d%H%M%S)
USE_BREW=1
[ "${1:-}" = "--no-brew" ] && USE_BREW=0

say() { printf '==> %s\n' "$*"; }

link() { # link <source> <target>
  local src=$1 dst=$2
  mkdir -p "$(dirname "$dst")"
  if [ -L "$dst" ] && [ "$(readlink "$dst")" = "$src" ]; then return; fi
  if [ -e "$dst" ] || [ -L "$dst" ]; then mv "$dst" "$dst.bak-$STAMP"; say "backed up $dst"; fi
  ln -s "$src" "$dst"; say "linked $dst"
}

# 1. Homebrew and packages
if [ "$USE_BREW" = 1 ]; then
  if ! command -v brew >/dev/null 2>&1; then
    say "installing Homebrew"
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    for p in /opt/homebrew/bin/brew /usr/local/bin/brew /home/linuxbrew/.linuxbrew/bin/brew; do
      [ -x "$p" ] && eval "$("$p" shellenv)" && break
    done
  fi
  say "brew bundle"
  brew bundle --file="$REPO/Brewfile"
fi

# 2. Claude Code itself
if ! command -v claude >/dev/null 2>&1; then
  say "installing Claude Code"
  curl -fsSL https://claude.ai/install.sh | bash
fi

# 3. Claude config
mkdir -p "$CLAUDE_DIR"
link "$REPO/claude/CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md"
for s in "$REPO"/skills/*/; do link "${s%/}" "$CLAUDE_DIR/skills/$(basename "$s")"; done
for a in "$REPO"/agents/*.md; do link "$a" "$CLAUDE_DIR/agents/$(basename "$a")"; done

# settings.json is machine-owned (hooks, theme, ...), so merge instead of replacing:
# repo keys fill gaps, existing scalars win, permission lists are unioned.
SETTINGS="$CLAUDE_DIR/settings.json"
if [ -f "$SETTINGS" ]; then cp "$SETTINGS" "$SETTINGS.bak-$STAMP"; else echo '{}' > "$SETTINGS"; fi
tmp=$(mktemp)
jq -s '
  . as [$repo, $user]
  | ($repo * $user)
  | .permissions.allow = ((($repo.permissions.allow // []) + ($user.permissions.allow // [])) | unique)
  | .permissions.ask   = ((($repo.permissions.ask   // []) + ($user.permissions.ask   // [])) | unique)
  | .permissions.deny  = ((($repo.permissions.deny  // []) + ($user.permissions.deny  // [])) | unique)
' "$REPO/claude/settings.json" "$SETTINGS" > "$tmp"
mv "$tmp" "$SETTINGS"; say "merged settings into $SETTINGS (backup: settings.json.bak-$STAMP)"

# 4. Shell hook (appended once)
RC="$HOME/.zshrc"; [ -n "${BASH_VERSION:-}" ] && [ "$(basename "${SHELL:-}")" = bash ] && RC="$HOME/.bashrc"
LINE="source \"$REPO/shell/agentic.sh\""
if ! grep -qsF "$LINE" "$RC"; then
  printf '\n# agentic-workflows\n%s\n' "$LINE" >> "$RC"; say "added source line to $RC"
fi

say "done. Open a new shell, then run: $REPO/scripts/doctor.sh"
