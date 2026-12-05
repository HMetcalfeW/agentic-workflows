#!/usr/bin/env bash
# Set up Claude Code config and shell wiring on macOS or Linux; safe to rerun.
#   ./bootstrap.sh [--no-brew] [--skip-claude-install]
# Installs the Brewfile and Claude Code, links CLAUDE.md, skills/ and agents/ into
# $CLAUDE_DIR, merges claude/settings.json into its settings.json, and adds a source
# line to your shell rc. Anything it replaces is moved to $CLAUDE_DIR/agentic-backups/<stamp>/.
# A rerun with nothing to change creates and modifies nothing.
#
# CLAUDE_DIR           Claude config directory (default ~/.claude)
# AGENTIC_OS           test only: stands in for `uname -s` (Darwin or Linux)
# AGENTIC_BREW_PATHS   test only: colon-separated brew paths for the rc's shellenv line
#                      (may be empty); the install step still uses PATH.
set -euo pipefail

# The builtin `pwd -P` keeps the case it was given; /bin/pwd returns the stored case,
# so Projects vs projects (or a symlinked checkout) yields the same links and rc line.
canon_dir() { # canon_dir <dir>
  (cd -P "$1" 2>/dev/null && { /bin/pwd -P 2>/dev/null || pwd -P; })
}
REPO="$(canon_dir "$(dirname "${BASH_SOURCE[0]}")")"
CLAUDE_DIR="${CLAUDE_DIR:-$HOME/.claude}"
STAMP=$(date +%Y%m%d%H%M%S)
MARKER="# agentic-workflows"
UNCHANGED="Nothing was changed."
USE_BREW=1
SKIP_CLAUDE=0
RC_NEW=""
LINK_SRC=()
LINK_DST=()

say() { printf '==> %s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Usage: bootstrap.sh [--no-brew] [--skip-claude-install] [-h|--help]

  --no-brew              skip Homebrew and Brewfile installs (jq must already be
                         installed). Claude Code is still installed from claude.ai
                         unless --skip-claude-install is also given.
  --skip-claude-install  do not run the remote Claude Code installer
  -h, --help             show this help

Packages are installed with `brew bundle install --no-upgrade`: formulae you
already have are not upgraded.
EOF
}

for arg in "$@"; do
  case "$arg" in
    --no-brew) USE_BREW=0 ;;
    --skip-claude-install) SKIP_CLAUDE=1 ;;
    -h | --help) usage; exit 0 ;;
    *) printf 'error: unknown argument: %s\n\n' "$arg" >&2; usage >&2; exit 2 ;;
  esac
done

require_jq() { # require_jq <hint>
  command -v jq >/dev/null 2>&1 || die "jq is required to merge settings.json but was not found; $1"
}

# phys <path>: physical path, resolving symlinks in the deepest existing ancestor.
# "." and ".." in the missing part are refused: mkdir -p would resolve them
# differently from the checks below.
phys() {
  local p=$1 rest="" b n=0
  while [ ! -d "$p" ]; do
    # a dangling symlink still says where it would go: follow its text
    if [ -L "$p" ]; then
      n=$((n + 1))
      [ "$n" -le 40 ] || die "refusing $1: too many levels of symbolic links. $UNCHANGED"
      p=$(resolve_link "$p")
      continue
    fi
    b=$(basename "$p")
    case "$b" in
      . | ..) die "refusing $1: '.' or '..' after a missing path component; use a path without them. $UNCHANGED" ;;
    esac
    rest="/$b$rest"; p=$(dirname "$p")
  done
  printf '%s%s\n' "$(cd -P "$p" && pwd -P)" "$rest"
}

# in_repo <dir>: true if the dir or any ancestor is the repo root. -ef compares
# inodes, so a different case or a symlink cannot hide the repo.
in_repo() {
  local a=$1
  while :; do
    if [ -e "$a" ] && [ "$a" -ef "$REPO" ]; then return 0; fi
    if [ "$a" = / ] || [ "$a" = . ]; then return 1; fi
    a=$(dirname "$a")
  done
}

# resolve_link <path>: follow symlinks to the final path (readlink -f is not portable).
resolve_link() {
  local p=$1 t n=0
  while [ -L "$p" ]; do
    n=$((n + 1)); [ "$n" -le 40 ] || break
    t=$(readlink "$p")
    case "$t" in /*) p=$t ;; *) p="$(dirname "$p")/$t" ;; esac
  done
  printf '%s\n' "$p"
}

# guard <target> [<expected-source>]: refuse to write through the repo, via a parent
# directory, a symlink or a hard link. A link already pointing at its source is fine.
guard() {
  local t=$1 expect=${2:-} where
  where=$(phys "$(dirname "$t")")
  in_repo "$where" \
    && die "refusing to touch $t: its parent $where is inside the repo $REPO. $UNCHANGED"
  if [ -L "$t" ]; then
    where=$(resolve_link "$t")
    if [ -n "$expect" ] && [ -e "$where" ] && [ "$where" -ef "$expect" ]; then return; fi
    in_repo "$(phys "$where")" \
      && die "refusing to touch $t: it is a symlink into the repo ($where). Replace it with a regular file first. $UNCHANGED"
  elif [ -f "$t" ]; then
    shares_repo_inode "$t" \
      && die "refusing to touch $t: it is a hard link to a file in the repo. Replace it with a regular copy first. $UNCHANGED"
  fi
  return 0
}

# shares_repo_inode <file>: true if the file is a hard link to a file in the repo.
# Only files with a link count above 1 can be, so most calls skip the scan.
shares_repo_inode() {
  local f=$1 r
  [ -n "$(find "$f" -maxdepth 0 -links +1 2>/dev/null)" ] || return 1
  while IFS= read -r r; do
    if [ "$f" -ef "$r" ]; then return 0; fi
  done < <(find "$REPO" -path "$REPO/.git" -prune -o -type f -links +1 -print)
  return 1
}

validate_settings() {
  local f="$CLAUDE_DIR/settings.json"
  [ -s "$f" ] || return 0
  jq -e 'type == "object"' "$f" >/dev/null 2>&1 \
    || die "$f is not a valid JSON object; fix or move it, then rerun. $UNCHANGED"
  jq -e '
    (has("permissions") | not)
    or (.permissions | . as $p | type == "object"
        and (["allow", "ask", "deny"] | all(. as $k | ($p | has($k) | not) or ($p[$k] | type == "array" and all(type == "string")))))
  ' "$f" >/dev/null 2>&1 \
    || die "$f: \"permissions\" must be an object whose allow, ask and deny are arrays of strings; fix it, then rerun. $UNCHANGED"
}

# Older bootstraps left *.bak-* copies in skills/ and agents/, where Claude loads them.
park_legacy() {
  local d=$1 e dest
  for e in "$d"/*.bak-*; do
    [ -e "$e" ] || [ -L "$e" ] || continue
    dest=$(backup_dest "legacy/$(basename "$d")/$(basename "$e")")
    mv "$e" "$dest"; say "moved legacy backup $e to $dest"
  done
}

add_link() { LINK_SRC+=("$1"); LINK_DST+=("$2"); }

# Backups go under $CLAUDE_DIR/agentic-backups/<stamp>/: outside the folders Claude loads,
# and not in backups/, which Claude Code keeps for itself.
backup_dest() { # backup_dest <relative-name>
  local dest="$CLAUDE_DIR/agentic-backups/$STAMP/$1" n=1
  while [ -e "$dest" ] || [ -L "$dest" ]; do dest="$CLAUDE_DIR/agentic-backups/$STAMP/$1.$n"; n=$((n + 1)); done
  mkdir -p "$(dirname "$dest")"
  printf '%s\n' "$dest"
}
backup_copy() { local d; d=$(backup_dest "$2"); cp -p "$1" "$d"; say "backed up $1 to $d"; }
backup_move() { local d; d=$(backup_dest "${1#"$CLAUDE_DIR"/}"); mv "$1" "$d"; say "backed up $1 to $d"; }

link() { # link <source> <target>
  local src=$1 dst=$2
  mkdir -p "$(dirname "$dst")"
  if [ -L "$dst" ] && { [ "$(readlink "$dst")" = "$src" ] || [ "$dst" -ef "$src" ]; }; then return; fi
  if [ -e "$dst" ] || [ -L "$dst" ]; then backup_move "$dst"; fi
  ln -s "$src" "$dst"; say "linked $dst"
}

# Repo keys fill gaps and existing values win. The permission lists are unioned, then
# rules in retired-permissions.json (and not shipped now) are dropped by exact match.
merge_settings() { # merge_settings <repo> <existing|/dev/null> <retired|/dev/null>
  jq -n --slurpfile repo "$1" --slurpfile user "$2" --slurpfile ret "$3" '
    $repo[0] as $r | ($user[0] // {}) as $u | ($ret[0] // {}) as $x
    | def gone($k): (($x[$k] // []) - ($r.permissions[$k] // []));
      ($r * $u)
    | .permissions.allow = ((($r.permissions.allow // []) + ($u.permissions.allow // [])) | unique - gone("allow"))
    | .permissions.ask   = ((($r.permissions.ask   // []) + ($u.permissions.ask   // [])) | unique - gone("ask"))
    | .permissions.deny  = ((($r.permissions.deny  // []) + ($u.permissions.deny  // [])) | unique - gone("deny"))
  '
}

count_retired() {
  jq -n --slurpfile repo "$1" --slurpfile user "$2" --slurpfile ret "$3" '
    $repo[0] as $r | ($user[0] // {}) as $u | ($ret[0] // {}) as $x
    | [("allow", "ask", "deny") as $k
       | (($u.permissions[$k] // []) | unique) as $have
       | ($have - ($have - (($x[$k] // []) - ($r.permissions[$k] // []))))
       | length] | add'
}

# settings.json also holds the user's own keys, so merge rather than replace, and
# write (after a backup) only when the result differs.
apply_settings() {
  local settings="$CLAUDE_DIR/settings.json" user_src=/dev/null retired=/dev/null merged n
  [ -f "$settings" ] && user_src=$settings
  [ -f "$REPO/claude/retired-permissions.json" ] && retired="$REPO/claude/retired-permissions.json"
  # in memory, not a temp file: a no-change run must not create anything
  merged=$(merge_settings "$REPO/claude/settings.json" "$user_src" "$retired") \
    || die "could not merge settings; is $settings valid JSON?"
  if [ -f "$settings" ]; then
    if [ "$(jq -S . "$settings")" = "$(printf '%s\n' "$merged" | jq -S .)" ]; then
      say "settings already up to date: $settings"; return
    fi
    n=$(count_retired "$REPO/claude/settings.json" "$settings" "$retired")
    backup_copy "$settings" "settings.json"
    [ "$n" -gt 0 ] && say "removed $n retired permission rules"
  fi
  printf '%s\n' "$merged" > "$settings"; say "merged settings into $settings"
}

is_agentic_source() { # is_agentic_source <line>
  case "$1" in 'source "'*'/shell/agentic.sh"') return 0 ;; esac
  return 1
}

# build_rc fills RC_NEW with the rc plus one marker block (optional brew line, then the
# source line). A source line under the marker pointing at another path is replaced.
emit() { RC_NEW="$RC_NEW$1"$'\n'; }

build_rc() {
  local rc=$1 line=$2 brew=$3 l in_block=0 found=0 wired=0 nonempty=0
  RC_NEW=""
  if [ -f "$rc" ]; then
    if grep -Eq 'brew"? shellenv' "$rc"; then wired=1; fi
    while IFS= read -r l || [ -n "$l" ]; do
      nonempty=1
      if [ "$l" = "$MARKER" ]; then in_block=1; emit "$l"; continue; fi
      if [ "$l" = "$line" ] || { [ "$in_block" = 1 ] && is_agentic_source "$l"; }; then
        found=1; in_block=0
        if [ -n "$brew" ] && [ "$wired" = 0 ]; then emit "$brew"; wired=1; fi
        emit "$line"
        continue
      fi
      if [ -z "$l" ]; then in_block=0; fi
      emit "$l"
    done < "$rc"
  fi
  if [ "$found" = 0 ]; then
    if [ "$nonempty" = 1 ]; then emit ""; fi
    emit "$MARKER"
    if [ -n "$brew" ] && [ "$wired" = 0 ]; then emit "$brew"; fi
    emit "$line"
  fi
}

# read in the loop above drops NUL bytes, so such a file must not be rewritten
has_nul() { [ "$(( $(wc -c < "$1") ))" -ne "$(( $(LC_ALL=C tr -d '\000' < "$1" | wc -c) ))" ]; }

update_rc() { # update_rc <rc> <source-line> <brew-line|"">
  local rc=$1
  if [ -f "$rc" ] && has_nul "$rc"; then
    warn "$rc contains a NUL byte; not rewriting it. Add this line to it by hand:"
    printf '%s\n' "$2"
    return 0
  fi
  build_rc "$rc" "$2" "$3"
  # $(...) strips trailing newlines on both sides
  if [ -f "$rc" ] && [ "$(cat "$rc")" = "$(printf '%s' "$RC_NEW")" ]; then return; fi
  if [ -s "$rc" ]; then backup_copy "$rc" "shell/$(basename "$rc")"; fi
  printf '%s' "$RC_NEW" > "$rc"; say "updated $rc"
}

find_brew() { # prints the brew path, or nothing
  local p candidates
  if [ -n "${AGENTIC_BREW_PATHS+set}" ]; then
    IFS=: read -r -a candidates <<< "$AGENTIC_BREW_PATHS" || true
  else
    command -v brew 2>/dev/null && return
    candidates=(/opt/homebrew/bin/brew /usr/local/bin/brew /home/linuxbrew/.linuxbrew/bin/brew)
  fi
  for p in ${candidates[@]+"${candidates[@]}"}; do
    if [ -n "$p" ] && [ -x "$p" ]; then printf '%s\n' "$p"; return; fi
  done
}

wire_shell() {
  local rc line brew_line="" brew_bin shell_name os
  line="source \"$REPO/shell/agentic.sh\""
  shell_name=$(basename "${SHELL:-}")
  os=${AGENTIC_OS:-$(uname -s)}
  case "$shell_name" in
    zsh) rc="$HOME/.zshrc" ;;
    bash)
      if [ "$os" = Darwin ]; then
        # Terminal starts login shells: they read the first of .bash_profile,
        # .bash_login, .profile, never .bashrc. Don't create .bash_profile over the others.
        rc="$HOME/.bash_profile"
        if [ ! -e "$rc" ] && [ -e "$HOME/.bash_login" ]; then rc="$HOME/.bash_login"
        elif [ ! -e "$rc" ] && [ -e "$HOME/.profile" ]; then rc="$HOME/.profile"; fi
      else
        rc="$HOME/.bashrc"
      fi
      ;;
    *)
      warn "unsupported shell '${shell_name:-unset}'; add this line to your shell rc by hand:"
      printf '%s\n' "$line"
      return
      ;;
  esac
  brew_bin=$(find_brew)
  if [ -n "$brew_bin" ]; then
    # shellcheck disable=SC2016  # the rc file, not this script, expands $( )
    brew_line="[ -x \"$brew_bin\" ] && eval \"\$(\"$brew_bin\" shellenv)\""
  fi
  update_rc "$rc" "$line" "$brew_line"
}

# preflight: checks only, so a failure here changes nothing
add_link "$REPO/claude/CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md"
for s in "$REPO"/skills/*/; do
  [ -e "$s" ] && add_link "${s%/}" "$CLAUDE_DIR/skills/$(basename "$s")"
done
for a in "$REPO"/agents/*.md; do
  [ -e "$a" ] && add_link "$a" "$CLAUDE_DIR/agents/$(basename "$a")"
done
for i in "${!LINK_DST[@]}"; do guard "${LINK_DST[$i]}" "${LINK_SRC[$i]}"; done
guard "$CLAUDE_DIR/settings.json"
guard "$CLAUDE_DIR/agentic-backups/$STAMP/x"
if [ "$USE_BREW" = 0 ]; then
  require_jq "install it (macOS: brew install jq; Debian/Ubuntu: sudo apt install jq) or rerun without --no-brew."
fi
if command -v jq >/dev/null 2>&1; then validate_settings; fi

# packages
if [ "$USE_BREW" = 1 ]; then
  if ! command -v brew >/dev/null 2>&1; then
    say "installing Homebrew"
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" \
      || die "Homebrew install failed; Claude config was not applied."
    for p in /opt/homebrew/bin/brew /usr/local/bin/brew /home/linuxbrew/.linuxbrew/bin/brew; do
      if [ -x "$p" ]; then eval "$("$p" shellenv)"; break; fi
    done
    command -v brew >/dev/null 2>&1 || die "Homebrew installed but brew is not on PATH; Claude config was not applied."
  fi
  say "brew bundle"
  brew bundle install --no-upgrade --file="$REPO/Brewfile" \
    || die "brew bundle failed; Claude config was not applied. Fix the error above and rerun."
  UNCHANGED="brew bundle already ran; nothing else was changed."
  require_jq "brew bundle did not install it; check that the Brewfile lists jq and brew's bin directory is on PATH."
  validate_settings
fi

# Claude Code
if ! command -v claude >/dev/null 2>&1; then
  if [ "$SKIP_CLAUDE" = 1 ]; then
    say "claude not found; skipping the Claude Code installer (--skip-claude-install)"
  else
    say "about to run a remote installer from claude.ai (curl | bash) to install Claude Code"
    curl -fsSL https://claude.ai/install.sh | bash \
      || die "Claude Code install failed; Claude config was not applied."
  fi
fi

# Claude config
mkdir -p "$CLAUDE_DIR"
park_legacy "$CLAUDE_DIR/skills"
park_legacy "$CLAUDE_DIR/agents"
for i in "${!LINK_DST[@]}"; do link "${LINK_SRC[$i]}" "${LINK_DST[$i]}"; done
apply_settings

# shell rc
wire_shell

say "done. Open a new shell, then run: $REPO/scripts/doctor.sh"
