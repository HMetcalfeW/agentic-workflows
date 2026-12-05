# Source this from your shell rc (bootstrap.sh adds the line):
#   source /path/to/agentic-workflows/shell/agentic.sh
# zsh and bash only; other shells get nothing. Safe to source twice.

# hook direnv and mise for the running shell, not $SHELL (the login shell can differ)
if [ -n "${ZSH_VERSION:-}" ]; then
  command -v direnv >/dev/null 2>&1 && eval "$(direnv hook zsh)"
  command -v mise   >/dev/null 2>&1 && eval "$(mise activate zsh)"
elif [ -n "${BASH_VERSION:-}" ]; then
  command -v direnv >/dev/null 2>&1 && eval "$(direnv hook bash)"
  command -v mise   >/dev/null 2>&1 && eval "$(mise activate bash)"
else
  return 0 2>/dev/null
fi

# wt <branch> [base]: create or reuse a worktree at ../<repo>-wt/<branch> and cd into it.
# One worktree per agent keeps parallel sessions apart.
wt() {
  [ -n "$1" ] || { echo "usage: wt <branch> [base]" >&2; return 2; }
  local root repo dir
  root=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "not in a git repo" >&2; return 1; }
  repo=$(basename "$root")
  dir="$(dirname "$root")/${repo}-wt/${1//\//-}"
  if [ ! -d "$dir" ]; then
    if git show-ref --verify --quiet "refs/heads/$1"; then
      git worktree add "$dir" "$1" || return
    else
      git worktree add -b "$1" "$dir" "${2:-HEAD}" || return
    fi
  fi
  cd "$dir" || return
}

# wtl lists worktrees; wtrm <branch> removes one (git refuses if it is dirty).
wtl()  { git worktree list; }
wtrm() {
  [ -n "$1" ] || { echo "usage: wtrm <branch>" >&2; return 2; }
  local root repo
  root=$(git rev-parse --show-toplevel) || return
  repo=$(basename "$root")
  git worktree remove "$(dirname "$root")/${repo}-wt/${1//\//-}"
}

# ccp runs claude in one-shot print mode, e.g. ccp "summarise this repo"
ccp() { claude -p "$@"; }
