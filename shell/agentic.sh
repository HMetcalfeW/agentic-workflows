# Source from ~/.zshrc or ~/.bashrc:  source /path/to/agentic-workflows/shell/agentic.sh
# Safe to source repeatedly. Defines only functions and aliases.

command -v direnv >/dev/null 2>&1 && eval "$(direnv hook "$(basename "${SHELL:-zsh}")")"
command -v mise   >/dev/null 2>&1 && eval "$(mise activate "$(basename "${SHELL:-zsh}")")"

# wt <branch> [base]  create (or reuse) a worktree at ../<repo>-wt/<branch> and cd into it.
# One worktree per agent keeps parallel sessions from stepping on each other.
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

# wtl: list worktrees.   wtrm <branch>: remove one (refuses if dirty).
wtl()  { git worktree list; }
wtrm() {
  [ -n "$1" ] || { echo "usage: wtrm <branch>" >&2; return 2; }
  local root repo
  root=$(git rev-parse --show-toplevel) || return
  repo=$(basename "$root")
  git worktree remove "$(dirname "$root")/${repo}-wt/${1//\//-}"
}

# cc: claude in the current dir.  ccp: print-mode one-shot, e.g.  ccp "summarise this repo"
alias cc='claude'
ccp() { claude -p "$@"; }
