#!/usr/bin/env bash
# Check that this machine matches the repo: tools, Claude config links and settings,
# shell rc.
#   scripts/doctor.sh [--skip-tools]
# --skip-tools leaves out the checks that depend on the machine (tools, claude version,
# plugins, git signing, gh auth). Exits 1 if any check prints FAIL; warnings never fail.
set -u
# same canonical path as bootstrap.sh: the builtin `pwd -P` keeps the case it was given
canon_dir() { (cd -P "$1" 2>/dev/null && { /bin/pwd -P 2>/dev/null || pwd -P; }); }
REPO="$(canon_dir "$(dirname "${BASH_SOURCE[0]}")/..")"
CLAUDE_DIR="${CLAUDE_DIR:-$HOME/.claude}"
SKIP_TOOLS=0
# permissions must be an object of string arrays, or the checks below cannot read it
# shellcheck disable=SC2016  # jq variables, not shell ones
SHAPE_FILTER='type == "object" and ((has("permissions") | not) or (.permissions | . as $p | type == "object"
  and (["allow", "ask", "deny"] | all(. as $k | ($p | has($k) | not) or ($p[$k] | type == "array" and all(type == "string"))))))'
fail=0
ok()   { printf '  ok    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; fail=1; }
warn() { printf '  warn  %s\n' "$1"; }

usage() {
  cat <<'EOF'
Usage: doctor.sh [--skip-tools] [-h|--help]

  --skip-tools  skip the tool, claude version, plugin, gh auth and git signing
                checks (they depend on the machine, not on this repo)
  -h, --help    show this help

Exits 1 if any check FAILs; warnings do not change the exit code.
EOF
}

for arg in "$@"; do
  case "$arg" in
    --skip-tools) SKIP_TOOLS=1 ;;
    -h | --help) usage; exit 0 ;;
    *) printf 'error: unknown argument: %s\n\n' "$arg" >&2; usage >&2; exit 2 ;;
  esac
done

# report <fail|warn> <ok-message> <problem-message>: call it right after the command
# being judged; it reads that command's exit status.
report() {
  local rc=$? level=$1 okmsg=$2 badmsg=$3
  if [ "$rc" -eq 0 ]; then
    ok "$okmsg"
  elif [ "$level" = fail ]; then
    bad "$badmsg"
  else
    warn "$badmsg"
  fi
}

has_cmd() { command -v "$1" >/dev/null 2>&1; }

# version_ge <have> <need>: true when have >= need (version sort).
version_ge() { [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -1)" = "$2" ]; }

check_tools() {
  local t
  echo "tools"
  for t in git gh jq rg fd fzf tmux direnv mise uv go node claude; do
    has_cmd "$t"
    report fail "$t" "$t missing (brew bundle install --no-upgrade --file=$REPO/Brewfile)"
  done
}

check_claude_version() {
  local v need=2.1.269
  echo "claude"
  has_cmd claude || return 0
  v=$(claude --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
  if [ -n "$v" ] && version_ge "$v" "$need"; then
    ok "claude $v (>= $need, has plugin eval)"
  else
    warn "claude ${v:-unknown} < $need: run 'claude update' to use plugin eval"
  fi
}

# Warn (never fail) for each plugin enabled in the repo settings that
# `claude plugin list` does not mention.
check_plugins() {
  local wanted listing p
  echo "plugins"
  if ! has_cmd claude; then
    warn "claude not on PATH: skipping plugin checks"
    return 0
  fi
  if ! has_cmd jq; then
    warn "jq missing: skipping plugin checks"
    return 0
  fi
  wanted=$(jq -r '(.enabledPlugins // {}) | to_entries[] | select(.value == true) | .key' \
    "$REPO/claude/settings.json" 2>/dev/null)
  if [ -z "$wanted" ]; then
    ok "no plugins enabled in repo settings"
    return 0
  fi
  if ! listing=$(claude plugin list 2>&1); then
    warn "claude plugin list failed: skipping plugin checks"
    return 0
  fi
  while IFS= read -r p; do
    if printf '%s\n' "$listing" | grep -qF -- "$p"; then
      ok "plugin $p"
    else
      warn "plugin $p not installed (claude plugin install $p)"
    fi
  done <<<"$wanted"
}

# check_link <label> <link-path> <expected-target>
check_link() {
  local label=$1 path=$2 want=$3 got
  if [ ! -L "$path" ]; then
    bad "$label not linked ($path)"
    return
  fi
  got=$(readlink "$path")
  # a link written with another spelling of the checkout path is still right
  if [ "$got" != "$want" ] && ! [ "$path" -ef "$want" ]; then
    bad "$label points to $got, expected $want"
  elif [ ! -e "$path" ]; then
    bad "$label is a broken link to $want"
  else
    ok "$label"
  fi
}

# "retired": rules in allow, ask or deny that retired-permissions.json drops and the repo
# no longer ships. "glob": the remaining Bash(...x*) rules in allow, which may be the
# user's own. Rules for other tools (Read(...) and so on) are never listed.
permission_rules() { # permission_rules <retired|glob> <settings-file>
  local ret=/dev/null
  if [ -f "$REPO/claude/retired-permissions.json" ]; then ret="$REPO/claude/retired-permissions.json"; fi
  jq -r --arg mode "$1" --slurpfile ret "$ret" --slurpfile repo "$REPO/claude/settings.json" '
    if $mode == "retired" then
      ("allow", "ask", "deny") as $k
      | (($ret[0][$k] // []) - ($repo[0].permissions[$k] // [])) as $gone
      | (.permissions[$k] // [])[]
      | . as $r
      | select($gone | any(. == $r))
    else
      (($ret[0].allow // []) - ($repo[0].permissions.allow // [])) as $gone
      | (.permissions.allow // [])[]
      | . as $r
      | select(($gone | any(. == $r) | not) and startswith("Bash(") and test("[^ ]\\*\\)$"))
    end
  ' "$2"
}

# Retired rules FAIL because bootstrap.sh removes them; other raw-prefix globs warn.
check_settings_content() {
  local f=$1 rules g
  rules=$(permission_rules retired "$f")
  if [ -z "$rules" ]; then
    ok "no retired rules in permissions allow/ask/deny"
  else
    while IFS= read -r g; do
      bad "retired rule $g still present; run ./bootstrap.sh"
    done <<<"$rules"
  fi
  rules=$(permission_rules glob "$f")
  while IFS= read -r g; do
    if [ -n "$g" ]; then warn "user rule $g is a raw-prefix glob; review if you did not add it"; fi
  done <<<"$rules"
  jq -e '(.attribution.commit == "") and (.attribution.pr == "")' "$f" >/dev/null 2>&1
  report warn "attribution off (commit and pr empty)" \
    "attribution.commit and attribution.pr should both be empty strings in $f"
  if jq -e '.includeCoAuthoredBy == true' "$f" >/dev/null 2>&1; then
    warn "includeCoAuthoredBy is true in $f; set it to false"
  else
    ok "includeCoAuthoredBy not enabled"
  fi
}

check_claude_config() {
  local s a n f="$CLAUDE_DIR/settings.json"
  echo "claude config ($CLAUDE_DIR)"
  if jq -e . "$f" >/dev/null 2>&1; then
    ok "settings.json valid JSON"
    if jq -e "$SHAPE_FILTER" "$f" >/dev/null 2>&1; then
      check_settings_content "$f"
    else
      bad "$f: permissions must be an object with allow/ask/deny arrays of strings"
    fi
  else
    bad "$f missing or invalid"
  fi
  jq -e '.permissions.deny | length > 0' "$f" >/dev/null 2>&1
  report fail "permission denylist present" "no permission denylist in $f"
  check_link "CLAUDE.md" "$CLAUDE_DIR/CLAUDE.md" "$REPO/claude/CLAUDE.md"
  for s in "$REPO"/skills/*/; do
    n=$(basename "$s")
    check_link "skill $n" "$CLAUDE_DIR/skills/$n" "$REPO/skills/$n"
  done
  for a in "$REPO"/agents/*.md; do
    n=$(basename "$a" .md)
    check_link "agent $n" "$CLAUDE_DIR/agents/$n.md" "$REPO/agents/$n.md"
  done
  check_leftover_backups
}

# Claude loads everything in skills/ and agents/, so a stray *.bak-* copy there is live.
check_leftover_backups() {
  local p found=0
  for p in "$CLAUDE_DIR"/skills/*.bak-* "$CLAUDE_DIR"/agents/*.bak-*; do
    if [ -e "$p" ] || [ -L "$p" ]; then
      found=1
      warn "leftover backup $p is loaded as a skill/agent; rerun ./bootstrap.sh to move it"
    fi
  done
  if [ "$found" = 0 ]; then ok "no leftover *.bak-* in skills/ or agents/"; fi
}

# picks the rc the same way bootstrap.sh does
check_shell_rc() {
  local line shell_name rc="" c
  line="source \"$REPO/shell/agentic.sh\""
  shell_name=$(basename "${SHELL:-}")
  echo "shell"
  case "$shell_name" in
    zsh) rc="$HOME/.zshrc" ;;
    bash)
      if [ "${AGENTIC_OS:-$(uname -s)}" = Darwin ]; then
        for c in .bash_profile .bash_login .profile; do
          if [ -e "$HOME/$c" ]; then rc="$HOME/$c"; break; fi
        done
        : "${rc:=$HOME/.bash_profile}"
      else
        rc="$HOME/.bashrc"
      fi
      ;;
    *)
      warn "unsupported shell '${shell_name:-unset}': skipping rc check"
      return 0
      ;;
  esac
  grep -qsF -- "$line" "$rc"
  report warn "$rc sources shell/agentic.sh" "$rc does not source $REPO/shell/agentic.sh (run ./bootstrap.sh)"
}

check_git() {
  echo "git"
  [ "$(git config --global commit.gpgsign 2>/dev/null)" = "true" ]
  report warn "commit signing on" "commit signing off"
  gh auth status >/dev/null 2>&1
  report warn "gh authenticated" "gh not authenticated (gh auth login)"
}

if [ "$SKIP_TOOLS" = 0 ]; then
  check_tools
  check_claude_version
  check_plugins
fi
check_claude_config
check_shell_rc
if [ "$SKIP_TOOLS" = 0 ]; then
  check_git
fi

exit $fail
