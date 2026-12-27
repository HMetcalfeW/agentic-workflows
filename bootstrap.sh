#!/usr/bin/env bash
# Set up Claude Code config and shell wiring on macOS or Linux; safe to rerun.
#   ./bootstrap.sh [--no-brew] [--skip-claude-install] [--no-codex] [--git-hooks]
# Installs the Brewfile and Claude Code, links CLAUDE.md, skills/ and agents/ into
# $CLAUDE_DIR, merges claude/settings.json and the hooks in claude/hooks into its
# settings.json, copies private-text-guard to $CLAUDE_DIR/hooks, and adds a source
# line to your shell rc. When `codex` is installed it also configures Codex the same way
# (see usage). It also installs bin/ws as a copy at ~/.local/bin/ws, with or without Codex.
# Anything it replaces is moved to $CLAUDE_DIR/agentic-backups/<stamp>/.
# A rerun with nothing to change creates and modifies nothing.
#
# CLAUDE_DIR           Claude config directory (default ~/.claude)
# CODEX_HOME           Codex config directory (default ~/.codex), as Codex itself reads it
# AGENTIC_OS           test only: stands in for `uname -s` (Darwin or Linux)
# AGENTIC_BREW_PATHS   test only: colon-separated brew paths for the rc's shellenv line
#                      (may be empty); the install step still uses PATH.
# AGENTIC_CODEX        test only: path of the codex binary instead of the PATH lookup;
#                      empty means codex is not installed.
# AGENTIC_PYTHON       test only: colon-separated python candidates instead of the default
#                      list; the config.toml step needs one with tomllib.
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
USE_CODEX=1
USE_GIT_HOOKS=0
CODEX_ON=0
CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
CODEX_DIR=${CODEX_DIR%/}
HOOKS_MERGED=""
LAST_BACKUP=""
RC_NEW=""
LINK_SRC=()
LINK_DST=()
COPY_SRC=()
COPY_DST=()
COPY_MODE=()
NCOPY=0

say() { printf '==> %s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Usage: bootstrap.sh [--no-brew] [--skip-claude-install] [--no-codex] [--git-hooks] [-h|--help]

  --no-brew              skip Homebrew and Brewfile installs (jq must already be
                         installed). Claude Code is still installed from claude.ai
                         unless --skip-claude-install is also given.
  --skip-claude-install  do not run the remote Claude Code installer
  --no-codex             do not configure Codex, even if `codex` is installed
  --git-hooks            with Codex: also set the global git core.hooksPath to a copy
                         of codex/git-hooks in the Codex directory, which strips Codex's
                         Co-authored-by line from commit messages. Off by default; it
                         changes git for every repo (see docs/codex.md). Refused, with
                         nothing written, if any git config scope already sets it.
  -h, --help             show this help

When `codex` is on PATH, bootstrap also links ~/.codex/AGENTS.md, the skills in
~/.agents/skills and the agents, copies the exec rules and the attribution hook into
~/.codex, merges the hook into ~/.codex/hooks.json and adds the agentic-workflows block to
the top of ~/.codex/config.toml. CODEX_HOME replaces ~/.codex everywhere. Git config is
never touched without --git-hooks.

bin/ws, the workstream queue tool, is always installed as a copy at ~/.local/bin/ws (mode
755), whether or not Codex is set up. A copy, not a link, because both agents may run `ws`
without a prompt, so a checkout or branch switch must not change what runs between
bootstraps. Rerun bootstrap after editing bin/ws. If ~/.local/bin is not on your PATH,
bootstrap warns; add it yourself (your shell rc is not edited for this).

claude/hooks/private-text-guard is installed as a copy in the Claude directory's hooks/
and added to the PreToolUse hooks of settings.json. It does nothing until you write its
list of private strings, which bootstrap never creates (see docs/permissions.md).

Packages are installed with `brew bundle install --no-upgrade`: formulae you
already have are not upgraded.
EOF
}

for arg in "$@"; do
  case "$arg" in
    --no-brew) USE_BREW=0 ;;
    --skip-claude-install) SKIP_CLAUDE=1 ;;
    --no-codex) USE_CODEX=0 ;;
    --git-hooks) USE_GIT_HOOKS=1 ;;
    -h | --help) usage; exit 0 ;;
    *) printf 'error: unknown argument: %s\n\n' "$arg" >&2; usage >&2; exit 2 ;;
  esac
done

case "$CODEX_DIR" in
  /*) ;;
  *) die "CODEX_HOME must be an absolute path, got '$CODEX_DIR'. $UNCHANGED" ;;
esac
# hooks.json spells the default location with ~, as Codex's own docs do; any other
# CODEX_HOME is written out in full
CODEX_CMD_DIR=""
[ "$CODEX_DIR" = "$HOME/.codex" ] || CODEX_CMD_DIR=$CODEX_DIR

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
  jq -e '(.hooks // {}) | type == "object" and all(.[]; type == "array")' "$f" >/dev/null 2>&1 \
    || die "$f: \"hooks\" must be an object that holds an array per event; fix it, then rerun. $UNCHANGED"
  # a dry run of the merge, so a shape it cannot handle stops bootstrap here
  merge_claude_hooks "$f" >/dev/null 2>&1 \
    || die "$f cannot be merged with the private-text-guard hook (an entry under hooks is not an object?); fix it, then rerun. $UNCHANGED"
}

# claude_cmd_dir: how the hook command names the Claude directory (the same function is in
# scripts/doctor.sh). Empty for ~/.claude, where the fragment's ~ form is right; otherwise
# the absolute path, quoted when a shell would split or expand it.
claude_cmd_dir() {
  local d=${CLAUDE_DIR%/}
  case "$d" in /*) ;; *) d="$PWD/$d" ;; esac
  [ "$d" != "$HOME/.claude" ] || return 0
  jq -rn --arg d "$d" 'if ($d | test("^[A-Za-z0-9_./@+-]+$")) then $d else $d | @sh end'
}

merge_claude_hooks() { # merge_claude_hooks <existing|/dev/stdin>
  local cdir
  cdir=$(claude_cmd_dir) || return
  # shellcheck disable=SC2088  # the literal ~ is what the fragment holds
  merge_hooks "$REPO/claude/hooks/hooks.fragment.json" "$1" '~/.claude/' "$cdir"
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
# add_copy <source> <target> <mode>: installed as a regular file, not a link
add_copy() { COPY_SRC[NCOPY]=$1; COPY_DST[NCOPY]=$2; COPY_MODE[NCOPY]=$3; NCOPY=$((NCOPY + 1)); }

# Backups go under $CLAUDE_DIR/agentic-backups/<stamp>/: outside the folders Claude loads,
# and not in backups/, which Claude Code keeps for itself.
backup_dest() { # backup_dest <relative-name>
  local dest="$CLAUDE_DIR/agentic-backups/$STAMP/$1" n=1
  while [ -e "$dest" ] || [ -L "$dest" ]; do dest="$CLAUDE_DIR/agentic-backups/$STAMP/$1.$n"; n=$((n + 1)); done
  mkdir -p "$(dirname "$dest")"
  printf '%s\n' "$dest"
}
backup_copy() { local d; d=$(backup_dest "$2"); cp -p "$1" "$d"; LAST_BACKUP=$d; say "backed up $1 to $d"; }
backup_move() {
  local rel d
  case "$1" in
    "$CLAUDE_DIR"/*) rel=${1#"$CLAUDE_DIR"/} ;;
    "$HOME"/*) rel="home/${1#"$HOME"/}" ;;
    "$CODEX_DIR"/*) rel="codex-home/${1#"$CODEX_DIR"/}" ;;
    *) rel="other/$(basename "$1")" ;;
  esac
  d=$(backup_dest "$rel"); mv "$1" "$d"; say "backed up $1 to $d"
}

link() { # link <source> <target>
  local src=$1 dst=$2
  mkdir -p "$(dirname "$dst")"
  if [ -L "$dst" ] && { [ "$(readlink "$dst")" = "$src" ] || [ "$dst" -ef "$src" ]; }; then return; fi
  if [ -e "$dst" ] || [ -L "$dst" ]; then backup_move "$dst"; fi
  ln -s "$src" "$dst"; say "linked $dst"
}

# copy_file <source> <target> <mode>: the target becomes a regular file with the source's
# content. Nothing is touched when it already matches; a different file or a link is
# moved to the backups first.
copy_file() {
  local src=$1 dst=$2 mode=$3
  mkdir -p "$(dirname "$dst")"
  if [ -f "$dst" ] && [ ! -L "$dst" ] && cmp -s "$src" "$dst"; then
    if [ "$mode" = 755 ] && [ ! -x "$dst" ]; then chmod 755 "$dst"; say "made $dst executable"; fi
    return
  fi
  if [ -e "$dst" ] || [ -L "$dst" ]; then backup_move "$dst"; fi
  cp "$src" "$dst"; chmod "$mode" "$dst"; say "installed $dst"
}

# dir_sig <dir>: one line per entry, so two directories match when their names, link
# targets and file contents match (the same function is in scripts/doctor.sh)
dir_sig() {
  local p
  (cd "$1" && find . -mindepth 1 | LC_ALL=C sort | while IFS= read -r p; do
    if [ -L "$p" ]; then printf '%s -> %s\n' "$p" "$(readlink "$p")"
    elif [ -d "$p" ]; then printf '%s/\n' "$p"
    else printf '%s %s\n' "$p" "$(cksum < "$p")"; fi
  done)
}

# sync_git_hooks: ~/.codex/git-hooks is a copy of codex/git-hooks (links stay relative), so
# core.hooksPath does not depend on where this checkout lives
sync_git_hooks() {
  local src="$REPO/codex/git-hooks" dst="$CODEX_DIR/git-hooks"
  if [ -d "$dst" ] && [ ! -L "$dst" ] && [ "$(dir_sig "$src")" = "$(dir_sig "$dst")" ]; then
    if [ ! -x "$dst/_dispatch" ]; then chmod 755 "$dst/_dispatch"; say "made $dst/_dispatch executable"; fi
    return
  fi
  if [ -e "$dst" ] || [ -L "$dst" ]; then backup_move "$dst"; fi
  mkdir -p "$CODEX_DIR"
  cp -R -P "$src" "$dst"; chmod 755 "$dst/_dispatch"; say "installed $dst"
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
  merged=$(printf '%s\n' "$merged" | merge_claude_hooks /dev/stdin) \
    || die "could not add the private-text-guard hook to the settings; is $settings valid JSON?"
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

# ---- Codex ----

codex_bin() { # prints the codex path, or nothing
  if [ -n "${AGENTIC_CODEX+set}" ]; then
    if [ -n "$AGENTIC_CODEX" ] && [ -x "$AGENTIC_CODEX" ]; then printf '%s\n' "$AGENTIC_CODEX"; fi
    return 0
  fi
  command -v codex 2>/dev/null || true
}

# Same targets, in the same order, as check_codex in scripts/doctor.sh. Skills, agents and
# AGENTS.md are links, so a pull updates them. The hook and the rules are copies, so a
# checkout (or a branch switch in it) cannot change what Codex runs between bootstraps.
plan_codex() {
  local s a
  add_link "$REPO/claude/CLAUDE.md" "$CODEX_DIR/AGENTS.md"
  for s in "$REPO"/codex/skills/*/; do
    [ -e "$s" ] && add_link "${s%/}" "$HOME/.agents/skills/$(basename "$s")"
  done
  for a in "$REPO"/codex/agents/*.toml; do
    [ -e "$a" ] && add_link "$a" "$CODEX_DIR/agents/$(basename "$a")"
  done
  [ -e "$REPO/codex/rules/agentic.rules" ] && add_copy "$REPO/codex/rules/agentic.rules" "$CODEX_DIR/rules/agentic.rules" 644
  [ -e "$REPO/codex/hooks/strip-attribution" ] && add_copy "$REPO/codex/hooks/strip-attribution" "$CODEX_DIR/hooks/strip-attribution" 755
  [ -e "$REPO/bin/codex-test-session" ] && add_copy "$REPO/bin/codex-test-session" "$HOME/.local/bin/codex-test-session" 755
  return 0
}

# gitconfig_path: the file `git config --global` writes
gitconfig_path() {
  local x
  if [ -n "${GIT_CONFIG_GLOBAL:-}" ]; then printf '%s\n' "$GIT_CONFIG_GLOBAL"; return; fi
  x="${XDG_CONFIG_HOME:-$HOME/.config}/git/config"
  if [ ! -e "$HOME/.gitconfig" ] && [ -e "$x" ]; then printf '%s\n' "$x"; else printf '%s\n' "$HOME/.gitconfig"; fi
}

validate_codex_hooks() {
  local f="$CODEX_DIR/hooks.json"
  [ -s "$f" ] || return 0
  jq -e 'type == "object" and ((.hooks // {}) | type == "object" and all(.[]; type == "array"))' "$f" >/dev/null 2>&1 \
    || die "$f is not a JSON object whose \"hooks\" holds arrays per event; fix or move it, then rerun. $UNCHANGED"
}

# Keeps every existing hook, in order. A fragment entry is added to its event only if no
# entry there already runs one of its commands (a leading ~ counts as $HOME). With a Codex
# or Claude directory other than the default, the fragment's commands under <prefix> are
# rewritten to <dir>.
merge_hooks() { # merge_hooks <fragment> <existing|/dev/null|/dev/stdin> <prefix> <dir|"">
  jq -n --slurpfile frag "$1" --slurpfile user "$2" --arg home "$HOME" --arg prefix "$3" --arg cdir "$4" '
    def norm: if startswith("~/") then $home + .[1:] else . end;
    def place: if $cdir != "" and startswith($prefix) then $cdir + .[($prefix | length) - 1:] else . end;
    ($frag[0] | .hooks |= map_values(map(.hooks |= map(if has("command") then .command |= place else . end)))) as $f
    | ($user[0] // {}) as $u
    | reduce ($f.hooks | to_entries[]) as $e ($u;
        reduce $e.value[] as $g (.;
          [$g.hooks[]?.command // empty | norm] as $cmds
          | if ((.hooks[$e.key] // []) | any(.[]?.hooks[]?; ((.command // "") | norm) as $c | $cmds | any(. == $c)))
            then .
            else .hooks[$e.key] = ((.hooks[$e.key] // []) + [$g])
            end))
  '
}

# Runs the pure merge before anything is written, so a hooks.json the merge cannot handle
# stops bootstrap with nothing changed. Sets HOOKS_MERGED.
prepare_codex_hooks() {
  local f="$CODEX_DIR/hooks.json" frag="$REPO/codex/hooks/hooks.fragment.json" src=/dev/null
  validate_codex_hooks
  [ -f "$frag" ] || return 0
  [ -s "$f" ] && src=$f
  # shellcheck disable=SC2088  # the literal ~ is what the fragment holds
  HOOKS_MERGED=$(merge_hooks "$frag" "$src" '~/.codex/' "$CODEX_CMD_DIR") \
    || die "$f cannot be merged with the attribution hook (an entry under hooks is not an object?); fix or move it, then rerun. $UNCHANGED"
}

apply_codex_hooks() {
  local f="$CODEX_DIR/hooks.json" frag="$REPO/codex/hooks/hooks.fragment.json"
  [ -f "$frag" ] || return 0
  if [ -s "$f" ]; then
    if [ "$(jq -S . "$f")" = "$(printf '%s\n' "$HOOKS_MERGED" | jq -S .)" ]; then
      say "Codex hooks already up to date: $f"; return
    fi
    backup_copy "$f" "$(codex_backup_rel hooks.json)"
  fi
  mkdir -p "$CODEX_DIR"
  printf '%s\n' "$HOOKS_MERGED" > "$f"; say "merged hooks into $f"
  say "Codex asks you to review new hooks in /hooks before they run"
}

# find_python: prints a python3 that has tomllib (3.11+), or nothing
find_python() {
  local c candidates
  if [ -n "${AGENTIC_PYTHON+set}" ]; then
    IFS=: read -r -a candidates <<< "$AGENTIC_PYTHON" || true
  else
    candidates=(python3 /opt/homebrew/bin/python3 python3.14 python3.13 python3.12 python3.11)
  fi
  for c in ${candidates[@]+"${candidates[@]}"}; do
    if [ -n "$c" ] && command -v "$c" >/dev/null 2>&1 && "$c" -c 'import tomllib' >/dev/null 2>&1; then
      printf '%s\n' "$c"; return
    fi
  done
}

# codex_config_py <python> <config> <block> [<out>]: prints noop, insert or replace (and writes
# the new text to <out> unless noop); or prints "refuse <why>" and exits 3.
codex_config_py() {
  local py=$1
  shift
  "$py" -I - "$@" <<'PY'
import re, sys, tomllib

BEGIN = "# >>> agentic-workflows >>>"
END = "# <<< agentic-workflows <<<"
TOP_KEYS = ("default_permissions", "approvals_reviewer", "project_doc_fallback_filenames", "project_doc_max_bytes", "sandbox_mode")
SHIPPED_TOP = TOP_KEYS[:-1]


def refuse(why):
    print("refuse " + why.replace("\n", " "))
    sys.exit(3)


def parse(text, kind="parse"):
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        refuse(kind + " " + str(e))


def foreign_statements(region, shipped):
    """Lines between the markers that the shipped block never had (Codex or the user wrote them,
    e.g. `codex features enable x` adds features.x = true after the block's last key)."""
    stmts, buf = [], []
    for l in region:
        if not buf and (not l.strip() or l.lstrip().startswith("#")):
            continue
        if not buf and l.lstrip().startswith("["):
            refuse("region a table header inside the block")
        buf.append(l)
        try:
            d = tomllib.loads("\n".join(buf))
        except tomllib.TOMLDecodeError:
            continue
        top = list(d)
        sub = d[top[0]] if isinstance(d[top[0]], dict) else {}
        # who approves is the user's choice: refuse rather than write the shipped value over it
        if top[0] == "approvals_reviewer" and d[top[0]] != shipped[top[0]]:
            refuse("inside approvals_reviewer")
        elif top[0] in SHIPPED_TOP or (top[0] == "permissions" and list(sub) == ["agentic"]):
            pass
        elif top[0] == "features" and list(sub) == ["network_proxy"]:
            if sub["network_proxy"] is not True:
                refuse("inside features.network_proxy")
        else:
            stmts.append(buf)
        buf = []
    return stmts


cfg, blk = sys.argv[1], sys.argv[2]
out = sys.argv[3] if len(sys.argv) > 3 else None
with open(blk, encoding="utf-8") as f:
    block = f.read()
if not block.endswith("\n"):
    block += "\n"
try:
    with open(cfg, "rb") as f:
        text = f.read().decode("utf-8")
except FileNotFoundError:
    text = ""
except UnicodeDecodeError as e:
    refuse("parse " + str(e))
parse(text)

lines = text.split("\n")
begins = [i for i, l in enumerate(lines) if l.rstrip("\r") == BEGIN]
ends = [i for i, l in enumerate(lines) if l.rstrip("\r") == END]
if len(begins) != len(ends) or len(begins) > 1 or (begins and ends[0] < begins[0]):
    refuse("markers")
managed = [BEGIN] + block.split("\n")[:-1] + [END]

outside = text
foreign = []
if begins:
    b, e = begins[0], ends[0]
    outside = "\n".join(lines[:b] + lines[e + 1:])
    foreign = foreign_statements(lines[b + 1:e], parse(block))
moved = [l for st in foreign for l in st]
d = parse(outside, "markers")
for k in TOP_KEYS:
    if k in d:
        refuse("conflict " + k)
if isinstance(d.get("permissions"), dict) and "agentic" in d["permissions"]:
    refuse("conflict permissions.agentic")
if isinstance(d.get("features"), dict) and "network_proxy" in d["features"]:
    refuse("conflict features.network_proxy")

if begins:
    status = "noop" if [l.rstrip("\r") for l in lines[b:e + 1]] == managed else "replace"
    new = "\n".join(lines[:b] + managed + moved + lines[e + 1:])
else:
    status = "insert"
    new = "\n".join(managed) + "\n" + ("\n" + text if text else "")
# the user's file is valid; if the block does not fit in front of it, say so
# (the usual cause is a [permissions] table, which the block's dotted keys would redefine)
try:
    nd = tomllib.loads(new)
except tomllib.TOMLDecodeError as e:
    if re.search(r"^[ \t]*\[[ \t]*permissions[ \t]*\]", outside, re.M):
        refuse("merge permissions")
    if re.search(r"^[ \t]*\[[ \t]*features[ \t]*\]", outside, re.M):
        refuse("merge features")
    if foreign:
        refuse("inside " + ", ".join(st[0].split("=")[0].strip() for st in foreign))
    refuse("merge " + str(e))
if nd.get("default_permissions") != "agentic" or "agentic" not in nd.get("permissions", {}):
    refuse("placement")
if out and status != "noop":
    with open(out, "wb") as f:
        f.write(new.encode("utf-8"))
if moved:
    status += " moved " + ", ".join(st[0].split("=")[0].strip() for st in foreign)
print(status)
PY
}

# codex_backup_rel <name>: where a backup of a file in the Codex directory goes
codex_backup_rel() {
  case "$CODEX_DIR" in
    "$HOME"/*) printf 'home/%s/%s\n' "${CODEX_DIR#"$HOME"/}" "$1" ;;
    *) printf 'codex-home/%s\n' "$1" ;;
  esac
}

restore_config() { # restore_config <config> <backup|""> <existed 0|1>
  if [ -n "$2" ]; then cat "$2" > "$1"; elif [ "$3" = 1 ]; then : > "$1"; else rm -f "$1"; fi
}

apply_codex_config() {
  local cfg="$CODEX_DIR/config.toml" blk="$REPO/codex/config.block.toml" py res rc new bak="" existed=0
  [ -f "$blk" ] || return 0
  py=$(find_python)
  if [ -z "$py" ]; then
    warn "no python3 with tomllib (3.11+) found; $cfg was not changed. Add the contents of $blk to the top of it by hand."
    return 0
  fi
  rc=0; res=$(codex_config_py "$py" "$cfg" "$blk") || rc=$?
  case "$res" in
    noop) say "Codex config already up to date: $cfg"; return 0 ;;
    insert | replace | "replace moved "*) ;;
    "refuse region "*) warn "$cfg has ${res#refuse region } between the agentic-workflows markers, so bootstrap cannot tell which lines are its own; skipped the config step and left the file unchanged. Move it out of the markers, then rerun."; return 0 ;;
    "refuse inside "*) warn "$cfg sets ${res#refuse inside } inside the agentic-workflows block, where it cannot stay (it conflicts with the block or with a line outside it); skipped the config step and left the file unchanged. Move or remove that line, then rerun."; return 0 ;;
    "refuse parse "*) warn "$cfg does not parse as TOML (${res#refuse parse }); skipped the config step and left the file unchanged. Fix it, then rerun."; return 0 ;;
    "refuse conflict "*) warn "$cfg sets ${res#refuse conflict } outside the agentic-workflows block; skipped the config step and left the file unchanged. Remove that key or merge $blk by hand."; return 0 ;;
    "refuse merge permissions") warn "$cfg defines [permissions], and the agentic-workflows block sets permissions.agentic.* at the top level, so TOML would reject the merged file; skipped the config step and left the file unchanged. Merge $blk by hand."; return 0 ;;
    "refuse merge features") warn "$cfg defines [features], and the agentic-workflows block sets features.network_proxy at the top level, so TOML would reject the merged file; skipped the config step and left the file unchanged. Merge $blk by hand (put network_proxy = true under your [features] table and drop the features line from the block)."; return 0 ;;
    "refuse merge "*) warn "$cfg is valid TOML but the agentic-workflows block does not fit in front of it (${res#refuse merge }); skipped the config step and left the file unchanged. Merge $blk by hand."; return 0 ;;
    "refuse markers"*) warn "$cfg has an unpaired or repeated agentic-workflows marker line; skipped the config step and left the file unchanged. Fix the markers, then rerun."; return 0 ;;
    "refuse placement") warn "$cfg: the agentic-workflows block is below a [table] header, where its keys would join that table; skipped the config step and left the file unchanged. Move the block to the top of the file."; return 0 ;;
    *) warn "could not read $cfg (exit $rc); skipped the config step and left the file unchanged."; return 0 ;;
  esac
  new=$(mktemp "${TMPDIR:-/tmp}/agentic-config.XXXXXX") || { warn "mktemp failed; skipped the Codex config step"; return 0; }
  if ! codex_config_py "$py" "$cfg" "$blk" "$new" >/dev/null; then
    rm -f "$new"; warn "could not prepare $cfg; skipped the config step and left the file unchanged."; return 0
  fi
  mkdir -p "$CODEX_DIR"
  if [ -e "$cfg" ]; then existed=1; fi
  if [ -s "$cfg" ]; then backup_copy "$cfg" "$(codex_backup_rel config.toml)"; bak=$LAST_BACKUP; fi
  if [ "$existed" = 1 ]; then cat "$new" > "$cfg"; else (umask 077; cat "$new" > "$cfg"); fi
  rm -f "$new"
  # the file must still parse, with our keys at the top level
  if [ "$(codex_config_py "$py" "$cfg" "$blk" 2>/dev/null || true)" != noop ]; then
    restore_config "$cfg" "$bak" "$existed"
    warn "$cfg did not validate after the edit; restored it from the backup."
    return 0
  fi
  if [ "$res" = insert ]; then say "inserted agentic-workflows block into $cfg"; else say "updated agentic-workflows block in $cfg"; fi
  case "$res" in
    "replace moved "*) say "moved ${res#replace moved } from inside the agentic-workflows block to just below it in $cfg, so the block stays as shipped and the setting is kept" ;;
  esac
}

# collect_hooks_paths: prints every core.hooksPath value that applies outside any repo
# (run from /, so no repo-local config and no gitdir: condition counts), one per line:
# the effective lookup over all scopes (system, global, includes, GIT_CONFIG_* variables),
# the global file with its includes, and the files named by any [includeIf] in the system
# and global configs, whatever the condition, since it may match inside some repo.
# Returns git's exit status when the main lookup fails for a reason other than "not set".
collect_hooks_paths() {
  local rc=0 scope base rec val
  (cd / && git config --get-all --type=path core.hooksPath) || rc=$?
  [ "$rc" -le 1 ] || return "$rc"
  (cd / && git config --global --includes --get-all --type=path core.hooksPath 2>/dev/null) || true
  for scope in --system --global; do
    if [ "$scope" = --global ]; then base=$(dirname "$(gitconfig_path)"); else base=$(dirname "${GIT_CONFIG_SYSTEM:-/etc/gitconfig}"); fi
    while IFS= read -r -d '' rec; do
      val=${rec#*$'\n'}
      [ -n "$val" ] || continue
      case "$val" in /*) ;; *) val="$base/$val" ;; esac
      (cd / && git config --file "$val" --includes --get-all --type=path core.hooksPath 2>/dev/null) || true
    done < <(cd / && git config "$scope" --null --type=path --get-regexp '^includeif\..*\.path$' 2>/dev/null)
  done
  return 0
}

# is_our_hooks_path <value>: the value is our copy (or the same directory under another name)
is_our_hooks_path() {
  local want="$CODEX_DIR/git-hooks"
  [ "$1" = "$want" ] || { [ -d "$1" ] && [ -d "$want" ] && [ "$1" -ef "$want" ]; }
}

# classify_hooks_path: sets HP_FOREIGN (first value that is not ours, or empty) and HP_OURS
# (1 when some scope holds our copy). Returns non-zero when git could not be read.
classify_hooks_path() {
  local vals rc=0 v
  HP_FOREIGN=""; HP_OURS=0
  vals=$(collect_hooks_paths) || rc=$?
  [ "$rc" -eq 0 ] || return "$rc"
  while IFS= read -r v; do
    [ -n "$v" ] || continue
    if is_our_hooks_path "$v"; then HP_OURS=1; elif [ -z "$HP_FOREIGN" ]; then HP_FOREIGN=$v; fi
  done <<EOF
$vals
EOF
  return 0
}

# --git-hooks: refuse when any scope already sets core.hooksPath to something else; otherwise
# install the copy and set the global value.
apply_git_hooks() {
  local want="$CODEX_DIR/git-hooks" gc rc=0
  [ -d "$REPO/codex/git-hooks" ] || return 0
  if ! command -v git >/dev/null 2>&1; then
    warn "git not found; core.hooksPath was not set. Copy $REPO/codex/git-hooks somewhere and point it there by hand."
    return 0
  fi
  classify_hooks_path || rc=$?
  if [ "$rc" -ne 0 ]; then
    warn "could not read the git config (git exit $rc); core.hooksPath was not set and nothing was installed."
    return 0
  fi
  if [ -n "$HP_FOREIGN" ]; then
    warn "core.hooksPath is already $HP_FOREIGN; left it alone and installed nothing, so commit messages keep Codex attribution. To chain, call $REPO/codex/git-hooks/commit-msg \"\$1\" from your own commit-msg hook."
    return 0
  fi
  sync_git_hooks
  if [ "$HP_OURS" = 1 ]; then
    say "core.hooksPath already set to $want"
    return 0
  fi
  gc=$(gitconfig_path)
  if [ -s "$gc" ]; then backup_copy "$gc" "home/$(basename "$gc")"; fi
  git config --global core.hooksPath "$want" || die "git config --global core.hooksPath failed; see backups above."
  say "set core.hooksPath to $want in $gc"
}

# Without --git-hooks git config is never written. A copy that an earlier --git-hooks
# installed is kept current; otherwise the hint is printed at the end of the run.
HINT_GIT_HOOKS=0
plain_git_hooks() {
  [ -d "$REPO/codex/git-hooks" ] || return 0
  command -v git >/dev/null 2>&1 || return 0
  classify_hooks_path 2>/dev/null || return 0
  if [ "$HP_OURS" = 1 ] && [ -z "$HP_FOREIGN" ]; then sync_git_hooks
  elif [ -z "$HP_FOREIGN" ]; then HINT_GIT_HOOKS=1; fi
}

# apply_copies: installs every queued copy (the ws tool, and the Codex rules and hook)
apply_copies() {
  local i=0
  while [ "$i" -lt "$NCOPY" ]; do
    copy_file "${COPY_SRC[$i]}" "${COPY_DST[$i]}" "${COPY_MODE[$i]}"
    i=$((i + 1))
  done
}

# private-text-guard does nothing until its list exists; bootstrap never writes the list
hint_private_list() {
  local f="${XDG_CONFIG_HOME:-$HOME/.config}/agentic-workflows/private-text"
  [ -e "$f" ] || say "private-text-guard is idle until you create $f (mode 600, one string per line; see docs/permissions.md)"
}

# warn_ws_path: ws is installed in ~/.local/bin; saying so is all bootstrap does about PATH
warn_ws_path() {
  case ":$PATH:" in
    *":$HOME/.local/bin:"* | *":$HOME/.local/bin/:"*) ;;
    *) warn "$HOME/.local/bin is not on PATH, so \`ws\` will not be found; add it to PATH in your shell rc" ;;
  esac
}

apply_codex() {
  apply_codex_hooks
  apply_codex_config
  if [ "$USE_GIT_HOOKS" = 1 ]; then apply_git_hooks; else plain_git_hooks; fi
}

# preflight: checks only, so a failure here changes nothing
add_link "$REPO/claude/CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md"
for s in "$REPO"/skills/*/; do
  [ -e "$s" ] && add_link "${s%/}" "$CLAUDE_DIR/skills/$(basename "$s")"
done
for a in "$REPO"/agents/*.md; do
  [ -e "$a" ] && add_link "$a" "$CLAUDE_DIR/agents/$(basename "$a")"
done
if [ -e "$REPO/bin/ws" ]; then add_copy "$REPO/bin/ws" "$HOME/.local/bin/ws" 755; fi
add_copy "$REPO/claude/hooks/private-text-guard" "$CLAUDE_DIR/hooks/private-text-guard" 755
if [ "$USE_CODEX" = 1 ] && [ -n "$(codex_bin)" ]; then CODEX_ON=1; plan_codex; fi
for i in "${!LINK_DST[@]}"; do guard "${LINK_DST[$i]}" "${LINK_SRC[$i]}"; done
i=0
while [ "$i" -lt "$NCOPY" ]; do guard "${COPY_DST[$i]}" "${COPY_SRC[$i]}"; i=$((i + 1)); done
guard "$CLAUDE_DIR/settings.json"
guard "$CLAUDE_DIR/agentic-backups/$STAMP/x"
if [ "$CODEX_ON" = 1 ]; then
  guard "$CODEX_DIR/config.toml"
  guard "$CODEX_DIR/hooks.json"
  if [ "$USE_GIT_HOOKS" = 1 ]; then guard "$(gitconfig_path)"; guard "$CODEX_DIR/git-hooks/_dispatch"; fi
fi
if [ "$USE_BREW" = 0 ]; then
  require_jq "install it (macOS: brew install jq; Debian/Ubuntu: sudo apt install jq) or rerun without --no-brew."
fi
if command -v jq >/dev/null 2>&1; then
  validate_settings
  if [ "$CODEX_ON" = 1 ]; then prepare_codex_hooks; fi
fi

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
  if [ "$CODEX_ON" = 1 ]; then prepare_codex_hooks; fi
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
# copies first, so settings never point at a hook that is not there yet
apply_copies
apply_settings
hint_private_list
if [ -e "$REPO/bin/ws" ]; then warn_ws_path; fi

# Codex config (its links and copies were made above)
if [ "$CODEX_ON" = 1 ]; then
  apply_codex
elif [ "$USE_CODEX" = 1 ]; then
  say "codex not found; skipping Codex setup (install it, then rerun)"
fi

# shell rc
wire_shell

if [ "$HINT_GIT_HOOKS" = 1 ]; then
  say "to strip Codex's Co-authored-by line from commits run ./bootstrap.sh --git-hooks (sets global core.hooksPath; see docs/codex.md)"
fi
say "done. Open a new shell, then run: $REPO/scripts/doctor.sh"
