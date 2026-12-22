#!/usr/bin/env bash
# Check that this machine matches the repo: tools, Claude config links and settings, the
# private-text-guard hook and its list, the ws copy in ~/.local/bin, Codex config (when
# codex is installed), shell rc.
#   scripts/doctor.sh [--skip-tools]
# --skip-tools leaves out the checks that depend on the machine (tools, claude version,
# plugins, git signing, gh auth, ws on PATH). The Codex checks still run when codex is installed.
# Exits 1 if any check prints FAIL; warnings never fail.
#
# CODEX_HOME      Codex config directory (default ~/.codex), as bootstrap.sh reads it.
# AGENTIC_CODEX   test only: path of the codex binary instead of the PATH lookup; empty
#                 means codex is not installed.
set -u
# same canonical path as bootstrap.sh: the builtin `pwd -P` keeps the case it was given
canon_dir() { (cd -P "$1" 2>/dev/null && { /bin/pwd -P 2>/dev/null || pwd -P; }); }
REPO="$(canon_dir "$(dirname "${BASH_SOURCE[0]}")/..")"
CLAUDE_DIR="${CLAUDE_DIR:-$HOME/.claude}"
CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
CODEX_DIR=${CODEX_DIR%/}
# same rule as bootstrap.sh: ~ for the default location, the full path otherwise
CODEX_CMD_DIR=""
[ "$CODEX_DIR" = "$HOME/.codex" ] || CODEX_CMD_DIR=$CODEX_DIR
SKIP_TOOLS=0
# permissions must be an object of string arrays, or the checks below cannot read it
# shellcheck disable=SC2016  # jq variables, not shell ones
SHAPE_FILTER='type == "object" and ((has("permissions") | not) or (.permissions | . as $p | type == "object"
  and (["allow", "ask", "deny"] | all(. as $k | ($p | has($k) | not) or ($p[$k] | type == "array" and all(type == "string"))))))'
fail=0
ok()   { printf '  ok    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; fail=1; }
warn() { printf '  warn  %s\n' "$1"; }
info() { printf '  info  %s\n' "$1"; }

usage() {
  cat <<'EOF'
Usage: doctor.sh [--skip-tools] [-h|--help]

  --skip-tools  skip the tool, claude version, plugin, gh auth, git signing and
                ws-on-PATH checks (they depend on the machine, not on this repo). The Codex
                checks run whenever codex is installed.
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

# codex_bin: prints the codex path, or nothing (same lookup as bootstrap.sh)
codex_bin() {
  if [ -n "${AGENTIC_CODEX+set}" ]; then
    if [ -n "$AGENTIC_CODEX" ] && [ -x "$AGENTIC_CODEX" ]; then printf '%s\n' "$AGENTIC_CODEX"; fi
    return 0
  fi
  command -v codex 2>/dev/null || true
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

# check_copy <label> <installed> <source> <exec|plain>: bootstrap.sh installs these as
# regular files, so a link, a missing file or different content all FAIL
check_copy() {
  local label=$1 path=$2 src=$3 mode=$4
  if [ -L "$path" ]; then
    bad "$label is a link, expected a copy of $src (run ./bootstrap.sh)"
  elif [ ! -f "$path" ]; then
    bad "$label is missing: $path (run ./bootstrap.sh)"
  elif ! cmp -s "$src" "$path"; then
    bad "$label differs from $src (run ./bootstrap.sh)"
  elif [ "$mode" = exec ] && [ ! -x "$path" ]; then
    bad "$path is not executable (run ./bootstrap.sh)"
  else
    ok "$label"
  fi
}

# claude_cmd_dir: how the hook command names the Claude directory (the same function is in
# bootstrap.sh)
claude_cmd_dir() {
  local d=${CLAUDE_DIR%/}
  case "$d" in /*) ;; *) d="$PWD/$d" ;; esac
  [ "$d" != "$HOME/.claude" ] || return 0
  jq -rn --arg d "$d" 'if ($d | test("^[A-Za-z0-9_./@+-]+$")) then $d else $d | @sh end'
}

# hooks_run <file> <fragment> <prefix> <dir|"">: true when every command in the fragment
# (with <prefix> replaced by <dir>, as bootstrap.sh does) appears in the file; a leading ~
# counts as $HOME
hooks_run() {
  jq -e --arg home "$HOME" --arg prefix "$3" --arg cdir "$4" --slurpfile frag "$2" '
    def norm: if startswith("~/") then $home + .[1:] else . end;
    def place: if $cdir != "" and startswith($prefix) then $cdir + .[($prefix | length) - 1:] else . end;
    [(.hooks // {})[][]?.hooks[]?.command // empty | norm] as $have
    | [$frag[0].hooks[][].hooks[].command | place | norm] | all(. as $w | $have | any(. == $w))
  ' "$1" >/dev/null 2>&1
}

# guard_starts <hook>: true when it takes a harmless command, exits 0 and says nothing. The
# command names git, so the hook does not leave before it has read its list and the command.
guard_starts() {
  local out
  out=$(printf '%s' '{"tool_name":"Bash","tool_input":{"command":"git status"}}' | "$1" 2>&1) && [ -z "$out" ]
}

# bootstrap.sh installs the guard as a copy. Its list holds private strings, so nothing
# here prints a line of it.
check_private_text_guard() {
  local src="$REPO/claude/hooks/private-text-guard" f="$CLAUDE_DIR/settings.json" list
  local hook="$CLAUDE_DIR/hooks/private-text-guard"
  list="${XDG_CONFIG_HOME:-$HOME/.config}/agentic-workflows/private-text"
  echo "private-text-guard"
  if [ ! -x "$src" ]; then
    bad "$src is missing or not executable"
  else
    check_copy "private-text-guard" "$hook" "$src" exec
  fi
  if [ -f "$hook" ] && [ -x "$hook" ]; then
    guard_starts "$hook"
    report fail "private-text-guard starts" "$hook does not start cleanly (can /usr/bin/python3 run?); Claude Code runs commands unchecked when the hook cannot start"
  fi
  if ! has_cmd jq; then
    warn "jq missing: skipping the settings.json hook check"
  else
    # shellcheck disable=SC2088  # the literal ~ is what the fragment holds
    hooks_run "$f" "$REPO/claude/hooks/hooks.fragment.json" '~/.claude/' "$(claude_cmd_dir)"
    report warn "settings.json runs private-text-guard" "$f does not run the private-text-guard hook (run ./bootstrap.sh)"
  fi
  if [ ! -e "$list" ]; then
    warn "no private-text list, so the guard does nothing; create $list (see docs/permissions.md)"
    return 0
  fi
  if [ -n "$(find -L "$list" -maxdepth 0 \( -perm -040 -o -perm -004 \) 2>/dev/null)" ]; then
    bad "$list is readable by group or others (chmod 600 $list)"
  fi
  if [ ! -r "$list" ]; then
    warn "$list cannot be read, so the guard refuses every git or gh command that publishes"
  elif grep -v '^[[:space:]]*#' "$list" | grep -q '[^[:space:]]'; then
    ok "private-text list has entries"
  else
    warn "$list has no entries, so the guard does nothing"
  fi
}

# bin/ws is installed by bootstrap.sh as a copy at ~/.local/bin/ws, so an edit to the repo's
# bin/ws is not live until bootstrap runs again. Whether a shell finds it depends on the
# machine's PATH, so that check is one of the --skip-tools ones.
check_ws() {
  local src="$REPO/bin/ws" dst="$HOME/.local/bin/ws" found
  echo "ws"
  if [ ! -x "$src" ]; then
    bad "$src is missing or not executable"
  else
    check_copy "ws" "$dst" "$src" exec
  fi
  [ "$SKIP_TOOLS" = 0 ] || return 0
  found=$(command -v ws 2>/dev/null || true)
  if [ "$found" = "$dst" ] || { [ -n "$found" ] && [ -e "$dst" ] && [ "$found" -ef "$dst" ]; }; then
    ok "ws on PATH is $dst"
  elif [ -z "$found" ]; then
    # a missing copy already FAILed above; PATH advice would mislead
    if [ -e "$dst" ]; then bad "ws is not on PATH; add ~/.local/bin to PATH in your shell rc"; fi
  else
    bad "ws on PATH is $found, expected $dst; put ~/.local/bin first on PATH in your shell rc"
  fi
}

# Everything bootstrap.sh installs for Codex; the same targets as plan_codex there.
check_codex_links() {
  local s a n d="$CODEX_DIR"
  check_link "codex AGENTS.md" "$d/AGENTS.md" "$REPO/claude/CLAUDE.md"
  for s in "$REPO"/codex/skills/*/; do
    n=$(basename "$s")
    check_link "codex skill $n" "$HOME/.agents/skills/$n" "$REPO/codex/skills/$n"
  done
  for a in "$REPO"/codex/agents/*.toml; do
    n=$(basename "$a" .toml)
    check_link "codex agent $n" "$d/agents/$n.toml" "$REPO/codex/agents/$n.toml"
  done
  check_copy "codex rules" "$d/rules/agentic.rules" "$REPO/codex/rules/agentic.rules" plain
  check_copy "codex hook strip-attribution" "$d/hooks/strip-attribution" "$REPO/codex/hooks/strip-attribution" exec
  check_copy "codex-test-session" "$HOME/.local/bin/codex-test-session" "$REPO/bin/codex-test-session" exec
}

check_codex_generated() {
  local out
  if ! has_cmd python3; then
    warn "python3 missing: skipping the check that generated Codex files are current"
    return 0
  fi
  if out=$(python3 "$REPO/scripts/gen-codex.py" --check 2>&1); then
    ok "generated Codex agents and skills are current"
  else
    bad "generated Codex files differ from their sources (run python3 $REPO/scripts/gen-codex.py)"
    printf '%s\n' "$out" | head -10 | sed 's/^/          /'
  fi
}

# the block between the markers must equal codex/config.block.toml
check_codex_config() {
  local f="$CODEX_DIR/config.toml" blk="$REPO/codex/config.block.toml" have
  if ! grep -qxF '# >>> agentic-workflows >>>' "$f" 2>/dev/null; then
    warn "$f has no agentic-workflows block (run ./bootstrap.sh)"
    return 0
  fi
  have=$(awk '/^# <<< agentic-workflows <<<\r?$/{f=0} f{print} /^# >>> agentic-workflows >>>\r?$/{f=1}' "$f")
  [ "$have" = "$(cat "$blk")" ]
  report warn "config.toml agentic-workflows block is current" "$f agentic-workflows block is outdated (run ./bootstrap.sh)"
}

# every command in the fragment (with ~/.codex/ replaced when CODEX_HOME is set) must appear
# in hooks.json
check_codex_hooks() {
  local f="$CODEX_DIR/hooks.json" frag="$REPO/codex/hooks/hooks.fragment.json"
  if ! has_cmd jq; then
    warn "jq missing: skipping the Codex hooks.json check"
    return 0
  fi
  # shellcheck disable=SC2088  # the literal ~ is what the fragment holds
  hooks_run "$f" "$frag" '~/.codex/' "$CODEX_CMD_DIR"
  report warn "hooks.json runs the attribution hook" "$f lacks the strip-attribution hook (run ./bootstrap.sh)"
}

# dir_sig <dir>: one line per entry, so two directories match when their names, link
# targets and file contents match (the same function is in bootstrap.sh)
dir_sig() {
  local p
  (cd "$1" && find . -mindepth 1 | LC_ALL=C sort | while IFS= read -r p; do
    if [ -L "$p" ]; then printf '%s -> %s\n' "$p" "$(readlink "$p")"
    elif [ -d "$p" ]; then printf '%s/\n' "$p"
    else printf '%s %s\n' "$p" "$(cksum < "$p")"; fi
  done)
}

# The global core.hooksPath is opt-in (bootstrap.sh --git-hooks). Unset or someone else's is
# only information. Pointing at our copy is checked hard: git silently skips a hooks
# directory that is missing, so every repo's own hooks would stop running.
check_codex_git_hooks() {
  local want="$CODEX_DIR/git-hooks" src="$REPO/codex/git-hooks" cur
  if ! has_cmd git; then
    warn "git missing: skipping the core.hooksPath check"
    return 0
  fi
  cur=$(cd / && git config --get --type=path core.hooksPath 2>/dev/null)
  if [ -z "$cur" ]; then
    info "git core.hooksPath is unset; Codex attribution is not stripped from commit messages (opt in: ./bootstrap.sh --git-hooks)"
    return 0
  fi
  if [ "$cur" != "$want" ] && ! { [ -d "$cur" ] && [ -d "$want" ] && [ "$cur" -ef "$want" ]; }; then
    case "$cur" in
      */codex/git-hooks)
        if [ ! -x "$cur/_dispatch" ]; then
          bad "git core.hooksPath points at $cur, which no longer has _dispatch (a moved or deleted checkout?), so no git hook runs in any repo (git config --global --unset core.hooksPath, then ./bootstrap.sh --git-hooks)"
          return 0
        fi
        ;;
    esac
    info "git core.hooksPath is '$cur', not managed here (see docs/codex.md to chain)"
    return 0
  fi
  if [ ! -d "$cur" ] || [ ! -x "$cur/_dispatch" ]; then
    bad "git core.hooksPath points at $cur but it or its _dispatch is missing, so no git hook runs in any repo (run ./bootstrap.sh --git-hooks, or git config --global --unset core.hooksPath)"
  elif [ "$(dir_sig "$src")" != "$(dir_sig "$cur")" ]; then
    bad "git hooks copy $cur differs from $src (run ./bootstrap.sh)"
  else
    ok "git core.hooksPath is $cur and matches codex/git-hooks"
  fi
}

# codex must read the rules and forbid rm -rf /; a warning only, since codex versions differ
check_codex_execpolicy() {
  local codex=$1 rules="$CODEX_DIR/rules/agentic.rules" out
  [ -e "$rules" ] || return 0
  if ! out=$("$codex" execpolicy check --rules "$rules" -- rm -rf / 2>&1); then
    warn "codex execpolicy check failed: skipping the rules check"
    return 0
  fi
  # not via report: the substitution in its arguments would reset the status it reads
  if printf '%s' "$out" | grep -Eq '"decision" *: *"forbidden" *}[[:space:]]*$'; then
    ok "codex rules forbid rm -rf /"
  else
    warn "codex rules did not forbid rm -rf / (output: $(printf '%s' "$out" | head -c 200))"
  fi
}

check_codex() {
  local codex
  echo "codex ($CODEX_DIR)"
  codex=$(codex_bin)
  if [ -z "$codex" ]; then
    warn "codex not on PATH: skipping codex checks"
    return 0
  fi
  check_codex_links
  check_codex_generated
  check_codex_config
  check_codex_hooks
  check_codex_git_hooks
  check_codex_execpolicy "$codex"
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
check_private_text_guard
check_ws
check_codex
check_shell_rc
if [ "$SKIP_TOOLS" = 0 ]; then
  check_git
fi

exit $fail
