#!/usr/bin/env bash
# Behaviour tests for bootstrap.sh and doctor.sh. Each case gets its own throwaway
# HOME and a stub `claude` on PATH, so nothing real is touched and the remote
# installer never runs. Codex is absent unless a case installs a stub `codex`
# (AGENTIC_CODEX points at it), so a codex on the host is never used.
#   bash .github/ci/setup-tests.sh <case>...    (or: all)
#   cases: fresh-bash fresh-zsh bin-bash migration rc-wiring doctor-links user-rules
#          legacy-backups repo-guards invalid-settings head-migration retired-git-asks nonexistent-dotdot
#          repo-spellings hardlinks rc-safety permission-shapes brew-bundle negative
#          shell-source codex-fresh codex-existing-config codex-config-conflict
#          codex-config-invalid codex-no-python codex-githooks codex-doctor codex-drift
#          codex-guard codex-off codex-home codex-test-session ws-install private-text-guard
# Set BASH_UNDER_TEST=/bin/bash to run bootstrap.sh and doctor.sh under that bash (3.2 on macOS).
# Runs on BSD and GNU userland (macOS and Ubuntu runners).
set -euo pipefail

# canonical path, as bootstrap.sh computes it, so SRC_LINE matches any spelling of the checkout
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && { /bin/pwd -P 2>/dev/null || pwd -P; })"
SRC_LINE="source \"$REPO/shell/agentic.sh\""
SB="" OUT="" RC=0

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  if [ -n "$OUT" ] && [ -f "$OUT" ]; then sed 's/^/  | /' "$OUT" >&2; fi
  exit 1
}

# run <cmd...>: capture combined output in $OUT and the exit status in $RC.
run() { RC=0; "$@" >"$OUT" 2>&1 || RC=$?; }

expect_rc() { # expect_rc <code> <what>
  [ "$RC" -eq "$1" ] || fail "$2: expected exit $1, got $RC"
}

expect_out() { # expect_out <fixed-string> <what>
  grep -qF -- "$1" "$OUT" || fail "$2: output does not contain: $1"
}

# write_private_list: a synthetic private-text list, mode 600, in the sandbox HOME
write_private_list() {
  mkdir -p "$HOME/.config/agentic-workflows"
  printf '# synthetic\nprivate.person@example.com\n' > "$HOME/.config/agentic-workflows/private-text"
  chmod 600 "$HOME/.config/agentic-workflows/private-text"
}

# fail the case if anything ran a brew by name (see the tripwire), then remove the sandbox
on_exit() {
  local status=$?
  if [ -e "$SB/brew-ran" ]; then
    printf 'FAIL: a brew was executed by the suite: %s\n' "$(cat "$SB/brew-ran")" >&2
    status=1
  fi
  case "${SB##*/}" in agentic-ci.??????) rm -rf "$SB" ;; esac
  exit "$status"
}

# new_sandbox: fresh HOME and stub claude. Each case runs in a subshell, so none of this leaks.
new_sandbox() {
  # macOS TMPDIR ends in a slash, and a "//" would make our link targets differ from doctor's
  SB=$(mktemp -d "$(t=${TMPDIR:-/tmp}; printf '%s' "${t%/}")/agentic-ci.XXXXXX")
  trap on_exit EXIT
  SB=$(cd -P "$SB" && { /bin/pwd -P 2>/dev/null || pwd -P; })
  mkdir -p "$SB/home" "$SB/bin" "$SB/trip" "$SB/stub"
  OUT="$SB/out"
  cat > "$SB/bin/claude" <<'STUB'
#!/bin/sh
case "$1 $2" in
  "--version "*) echo "2.1.300 (Claude Code)" ;;
  "plugin list") echo "no plugins" ;;
esac
STUB
  chmod +x "$SB/bin/claude"
  # tripwire: a brew run by name from PATH fails the case. AGENTIC_BREW_PATHS is empty by
  # default, so the host's Homebrew is never used; the brew cases point it at a stub
  cat > "$SB/trip/brew" <<STUB
#!/bin/sh
echo "brew \$*" >> "$SB/brew-ran"
exit 0
STUB
  chmod +x "$SB/trip/brew"
  export HOME="$SB/home" PATH="$SB/bin:$SB/trip:$PATH" AGENTIC_BREW_PATHS=
  # no host codex, python choice or git/Codex config location may leak into a case
  export AGENTIC_CODEX=
  unset CLAUDE_DIR AGENTIC_OS AGENTIC_PYTHON GIT_CONFIG_GLOBAL XDG_CONFIG_HOME CODEX_HOME GIT_CONFIG_NOSYSTEM
  # an empty system config, so nothing on the host can set core.hooksPath under a case
  export GIT_CONFIG_SYSTEM=/dev/null
  cd "$REPO"
  printf 'bash first on PATH: %s (%s)\n' "$(command -v bash)" "$(bash --version | head -1)"
  if [ -n "${BASH_UNDER_TEST:-}" ]; then
    printf 'bash under test: %s (%s)\n' "$BASH_UNDER_TEST" "$("$BASH_UNDER_TEST" --version | head -1)"
  fi
}

# snapshot <dir>: every entry, the sha of every regular file, every link target.
snapshot() {
  find "$1" | sort
  find "$1" -type f -exec shasum {} + | sort -k2
  find "$1" -type l -exec sh -c 'for l; do printf "%s -> %s\n" "$l" "$(readlink "$l")"; done' sh {} + | sort
}

# touch a marker, then wait out one-second mtime resolution so later writes are newer
mark() { touch "$SB/marker"; sleep 1; }
assert_untouched_since_mark() { # assert_untouched_since_mark <dir> <what>
  local newer
  newer=$(find "$1" \( -type f -o -type l \) -newer "$SB/marker")
  [ -z "$newer" ] || fail "$2: files modified or created after the marker:
$newer"
}

rc_for() { # rc_for <bash|zsh>: the rc file bootstrap.sh picks on this OS
  case "$1" in
    zsh) printf '%s\n' "$HOME/.zshrc" ;;
    bash)
      if [ "$(uname -s)" = Darwin ]; then printf '%s\n' "$HOME/.bash_profile"; else printf '%s\n' "$HOME/.bashrc"; fi
      ;;
  esac
}

assert_link() { # assert_link <link> <expected-target>
  local t
  [ -L "$1" ] || fail "$1 is not a symlink"
  t=$(readlink "$1")
  case "$t" in "$REPO"/*) ;; *) fail "$1 points outside the checkout: $t" ;; esac
  [ "$t" = "$2" ] || fail "$1 points to $t, expected $2"
  [ -e "$1" ] || fail "$1 is a broken link"
}

assert_installed() { # assert_installed <rc-file>
  local c s a n
  jq -e . "$HOME/.claude/settings.json" >/dev/null || fail "settings.json missing or invalid"
  [ -f "$1" ] || fail "rc file $1 was not created"
  [ "$(grep -cF -- "$SRC_LINE" "$1")" -eq 1 ] || fail "$1 does not contain the source line exactly once"
  assert_link "$HOME/.claude/CLAUDE.md" "$REPO/claude/CLAUDE.md"
  for s in "$REPO"/skills/*/; do n=$(basename "$s"); assert_link "$HOME/.claude/skills/$n" "$REPO/skills/$n"; done
  for a in "$REPO"/agents/*.md; do n=$(basename "$a"); assert_link "$HOME/.claude/agents/$n" "$REPO/agents/$n"; done
  c=$(find "$HOME/.claude/skills" "$HOME/.claude/agents" -type l | wc -l | tr -d ' ')
  [ "$c" -ge 2 ] || fail "expected skill and agent links, found $c"
}

# bootstrap_at / doctor_at <repo-root> [args]: run a checkout's scripts, under
# BASH_UNDER_TEST if set, else the bash that `env bash` finds
bootstrap_args_at() { # bootstrap_args_at <repo-root> <bootstrap args...>
  local root=$1
  shift
  if [ -n "${BASH_UNDER_TEST:-}" ]; then run "$BASH_UNDER_TEST" "$root/bootstrap.sh" "$@"; else run "$root/bootstrap.sh" "$@"; fi
}
bootstrap_at() { bootstrap_args_at "$1" --no-brew --skip-claude-install; }
doctor_at() {
  local root=$1
  shift
  if [ -n "${BASH_UNDER_TEST:-}" ]; then run "$BASH_UNDER_TEST" "$root/scripts/doctor.sh" "$@"; else run "$root/scripts/doctor.sh" "$@"; fi
}
bootstrap() { bootstrap_at "$REPO"; }
doctor() { doctor_at "$REPO" "$@"; }

# the second run must change nothing, and say so
assert_rerun_is_noop() { # assert_rerun_is_noop [<repo-root to run bootstrap from>]
  snapshot "$HOME" > "$SB/snap1"
  mark
  bootstrap_at "${1:-$REPO}"
  expect_rc 0 "second bootstrap run"
  expect_out "settings already up to date" "second bootstrap run"
  if grep -E '^==> (linked|updated|backed up|merged|removed|inserted|set core|installed|made)' "$OUT" >/dev/null; then
    fail "second bootstrap run reported changes"
  fi
  snapshot "$HOME" > "$SB/snap2"
  diff -u "$SB/snap1" "$SB/snap2" || fail "second bootstrap run changed the tree"
  assert_untouched_since_mark "$HOME" "second bootstrap run"
}

case_fresh() { # case_fresh <bash|zsh>
  new_sandbox
  if [ "$1" = bash ]; then SHELL=/bin/bash; else SHELL=$(command -v zsh) || fail "zsh is not installed"; fi
  export SHELL
  bootstrap
  expect_rc 0 "first bootstrap run"
  assert_installed "$(rc_for "$1")"
  assert_rerun_is_noop
  doctor --skip-tools
  expect_rc 0 "doctor --skip-tools"
}

case_migration() {
  local hooks='{"PostToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"echo user-hook"}]}]}'
  new_sandbox
  export SHELL=/bin/bash
  mkdir -p "$HOME/.claude"
  jq -n --slurpfile ret claude/retired-permissions.json --argjson hooks "$hooks" '{
    theme: "solarized", hooks: $hooks,
    permissions: {allow: ($ret[0].allow + ["Bash(custom thing)"]), ask: $ret[0].ask, deny: $ret[0].deny}
  }' > "$HOME/.claude/settings.json"
  [ "$(jq '.permissions.allow | length' "$HOME/.claude/settings.json")" -gt 1 ] || fail "seed has no retired rules"
  bootstrap
  expect_rc 0 "migration bootstrap run"
  assert_no_retired_rules "$HOME/.claude/settings.json"
  jq -e '.permissions.allow | any(. == "Bash(custom thing)")' "$HOME/.claude/settings.json" >/dev/null \
    || fail "custom allow rule was lost"
  jq -e --argjson hooks "$hooks" '.hooks.PostToolUse == $hooks.PostToolUse and .theme == "solarized"' "$HOME/.claude/settings.json" >/dev/null \
    || fail "user hook or theme was lost"
  jq -e --slurpfile repo claude/settings.json '($repo[0].permissions.allow - .permissions.allow) == []' \
    "$HOME/.claude/settings.json" >/dev/null || fail "repo allow rules are missing after the merge"
  [ -n "$(find "$HOME/.claude/agentic-backups" -name 'settings.json*' 2>/dev/null)" ] || fail "no settings.json backup was kept"
  assert_installed "$(rc_for bash)"
  doctor --skip-tools
  expect_rc 0 "doctor --skip-tools after migration"
  assert_rerun_is_noop
}

case_negative() {
  local t p copy
  new_sandbox
  export SHELL=/bin/bash

  run ./bootstrap.sh --bogus
  expect_rc 2 "bootstrap --bogus"
  doctor --bogus
  expect_rc 2 "doctor --bogus"

  # jq hidden: a PATH holding only the basics, no jq. Nothing may be written.
  mkdir -p "$SB/nojq"
  for t in bash env date dirname basename uname cat grep mktemp rm mv cp ln readlink find sort sed mkdir touch head tr wc; do
    if p=$(command -v "$t"); then ln -s "$p" "$SB/nojq/$t"; fi
  done
  if (PATH="$SB/nojq" command -v jq >/dev/null 2>&1); then fail "test setup: jq is still reachable"; fi
  run env PATH="$SB/nojq" "$(command -v bash)" ./bootstrap.sh --no-brew --skip-claude-install
  expect_rc 1 "bootstrap without jq"
  expect_out "jq is required" "bootstrap without jq"
  [ -z "$(find "$HOME" -mindepth 1)" ] || fail "bootstrap without jq wrote into HOME: $(find "$HOME" -mindepth 1)"

  # ~/.claude/skills symlinked into a copy of the checkout: refuse and leave the copy alone.
  make_copy
  copy=$COPY
  mkdir -p "$HOME/.claude"
  ln -s "$copy/skills" "$HOME/.claude/skills"
  snapshot "$copy" > "$SB/copy1"
  mark
  run "$copy/bootstrap.sh" --no-brew --skip-claude-install
  [ "$RC" -ne 0 ] || fail "bootstrap through a symlink into the repo exited 0"
  expect_out "inside the repo" "bootstrap through a symlink into the repo"
  snapshot "$copy" > "$SB/copy2"
  diff -u "$SB/copy1" "$SB/copy2" || fail "the checkout copy was modified"
  assert_untouched_since_mark "$copy" "checkout copy"
  rm "$HOME/.claude/skills"

  # doctor must FAIL when a link is repointed.
  bootstrap
  expect_rc 0 "bootstrap for the doctor check"
  doctor --skip-tools
  expect_rc 0 "doctor before repointing"
  ln -sfn /nonexistent "$HOME/.claude/skills/review"
  doctor --skip-tools
  expect_rc 1 "doctor with a repointed link"
  expect_out "skill review points to /nonexistent" "doctor with a repointed link"
}

# ---- helpers ----

# reset_home: empty the sandbox HOME, and only that
reset_home() {
  case "$HOME" in "$SB"/*) ;; *) fail "refusing to reset a HOME outside the sandbox: $HOME" ;; esac
  find "$HOME" -mindepth 1 -delete
  mkdir -p "$HOME"
}

# make_copy: a copy of the checkout's runnable parts at $SB/copy.
make_copy() {
  COPY="$SB/copy"
  mkdir -p "$COPY"
  cp -R "$REPO/bootstrap.sh" "$REPO/claude" "$REPO/skills" "$REPO/agents" "$REPO/shell" "$REPO/scripts" "$REPO/codex" "$REPO/bin" "$COPY/"
}

count_in() { # count_in <file> <fixed-string>: number of matching lines
  local n
  n=$(grep -cF -- "$2" "$1" || true)
  printf '%s\n' "$n"
}

assert_block_once() { # assert_block_once <rc>: one marker, one source line, none pointing elsewhere
  [ "$(count_in "$1" "# agentic-workflows")" -eq 1 ] || fail "$1: expected exactly one '# agentic-workflows' marker"
  [ "$(count_in "$1" "$SRC_LINE")" -eq 1 ] || fail "$1: expected exactly one source line"
  [ "$(count_in "$1" "/shell/agentic.sh")" -eq 1 ] || fail "$1: found another agentic.sh source line"
}

edit_settings() { # edit_settings <jq args...>: rewrite $HOME/.claude/settings.json in place
  local f="$HOME/.claude/settings.json"
  jq "$@" "$f" > "$SB/edit.json" && mv "$SB/edit.json" "$f"
}

# the copy must match the snapshot taken before the run
assert_copy_unchanged() {
  snapshot "$COPY" > "$SB/copy2"
  diff -u "$SB/copy1" "$SB/copy2" || fail "$1: the checkout copy was modified"
  assert_untouched_since_mark "$COPY" "$1"
}
snapshot_copy() { snapshot "$COPY" > "$SB/copy1"; mark; }

# write_stub_brew <dir>: a brew that logs its arguments to $SB/brew.args and prints a shellenv line
write_stub_brew() {
  cat > "$1/brew" <<STUB
#!/bin/sh
printf '%s\n' "\$*" >> "$SB/brew.args"
if [ "\$1" = shellenv ]; then echo 'export X=1'; fi
exit 0
STUB
  chmod +x "$1/brew"
}

# assert_no_retired_rules <settings>: no retired rule (and not shipped again) is left in allow, ask or deny
assert_no_retired_rules() {
  jq -e --slurpfile ret claude/retired-permissions.json --slurpfile repo claude/settings.json '
    . as $s
    | [("allow", "ask", "deny") as $k
       | ((($ret[0][$k] // []) - ($repo[0].permissions[$k] // [])) | .[])
       | select(. as $r | ($s.permissions[$k] // []) | any(. == $r))]
    | length == 0' "$1" >/dev/null || fail "retired rules are still in $1"
}

# ---- shell rc: which file is wired, and how ----

case_rc_wiring() {
  local rc out
  new_sandbox
  export SHELL=/bin/bash

  echo "-- macOS bash with only ~/.profile: line goes there, no .bash_profile appears"
  reset_home
  export AGENTIC_OS=Darwin
  printf 'export FROM_PROFILE=yes\n' > "$HOME/.profile"
  bootstrap
  expect_rc 0 "bootstrap with only .profile"
  [ ! -e "$HOME/.bash_profile" ] || fail "bootstrap created .bash_profile and would shadow .profile"
  [ ! -e "$HOME/.bash_login" ] || fail "bootstrap created .bash_login"
  assert_block_once "$HOME/.profile"
  [ "$(count_in "$HOME/.profile" "export FROM_PROFILE=yes")" -eq 1 ] || fail ".profile lost its own line"
  [ "$(count_in "$HOME/.profile" "shellenv")" -eq 0 ] || fail "a brew line was written although AGENTIC_BREW_PATHS is empty"
  out="$SB/login.out"
  # shellcheck disable=SC2016  # $FROM_PROFILE is for the inner login shell to expand
  env -i HOME="$HOME" PATH="$PATH" SHELL=/bin/bash bash -lc 'echo "FP=$FROM_PROFILE"; type -t wt' > "$out" 2>&1 || true
  grep -qx 'FP=yes' "$out" || fail "bash -l no longer sees the export from .profile:
$(cat "$out")"
  grep -qx 'function' "$out" || fail "bash -l did not load shell/agentic.sh from .profile:
$(cat "$out")"
  assert_rerun_is_noop

  echo "-- macOS bash with only ~/.bash_login"
  reset_home
  printf 'export FROM_LOGIN=yes\n' > "$HOME/.bash_login"
  bootstrap
  expect_rc 0 "bootstrap with only .bash_login"
  [ ! -e "$HOME/.bash_profile" ] || fail "bootstrap created .bash_profile and would shadow .bash_login"
  [ ! -e "$HOME/.profile" ] || fail "bootstrap created .profile"
  assert_block_once "$HOME/.bash_login"
  assert_rerun_is_noop

  echo "-- macOS bash with no rc at all: .bash_profile"
  reset_home
  bootstrap
  expect_rc 0 "bootstrap with no rc files"
  assert_block_once "$HOME/.bash_profile"
  [ ! -e "$HOME/.bashrc" ] || fail "bootstrap created .bashrc on macOS"

  echo "-- Linux bash: .bashrc"
  reset_home
  export AGENTIC_OS=Linux
  bootstrap
  expect_rc 0 "bootstrap as Linux bash"
  assert_block_once "$HOME/.bashrc"
  [ ! -e "$HOME/.bash_profile" ] || fail "bootstrap created .bash_profile on Linux"

  echo "-- moved clone: marker block pointing at /old/place is replaced in place"
  reset_home
  rc="$HOME/.bashrc"
  printf 'export KEEP_ME=1\n\n# agentic-workflows\nsource "/old/place/shell/agentic.sh"\n\nalias keep=true\n' > "$rc"
  chmod 640 "$rc"
  bootstrap
  expect_rc 0 "bootstrap over a moved clone"
  assert_block_once "$rc"
  [ "$(count_in "$rc" "/old/place")" -eq 0 ] || fail "the stale /old/place line is still in $rc"
  [ "$(count_in "$rc" "export KEEP_ME=1")" -eq 1 ] || fail "bootstrap dropped an unrelated rc line"
  [ "$(count_in "$rc" "alias keep=true")" -eq 1 ] || fail "bootstrap dropped an unrelated rc line"
  [ -n "$(find "$rc" -maxdepth 0 -perm 640)" ] || fail "rc mode changed from 640"
  [ -n "$(find "$HOME/.claude/agentic-backups" -path '*shell*' -name '.bashrc*' 2>/dev/null)" ] || fail "the old rc was not backed up"
  assert_rerun_is_noop

  echo "-- AGENTIC_BREW_PATHS names a stub brew: guarded shellenv line written once, inside the marker block"
  reset_home
  write_stub_brew "$SB/stub"
  export AGENTIC_BREW_PATHS="$SB/missing/brew:$SB/stub/brew"
  bootstrap
  expect_rc 0 "bootstrap with a stub brew"
  rc="$HOME/.bashrc"
  assert_block_once "$rc"
  [ "$(count_in "$rc" "shellenv")" -eq 1 ] || fail "expected exactly one brew shellenv line in $rc"
  [ "$(count_in "$rc" "$SB/stub/brew")" -ge 1 ] || fail "the brew line does not use the stub from AGENTIC_BREW_PATHS"
  [ "$(sed -n '/^# agentic-workflows$/{n;p;}' "$rc" | grep -cF shellenv)" -eq 1 ] || fail "the brew line is not directly under the marker"
  [ "$(sed -n '/^# agentic-workflows$/{n;n;p;}' "$rc")" = "$SRC_LINE" ] || fail "the source line does not follow the brew line"
  # shellcheck disable=SC2016  # $1 and $X are for the inner shell
  [ "$(bash --noprofile --norc -c '. "$1" >/dev/null 2>&1; echo "$X"' _ "$rc")" = 1 ] || fail "sourcing the rc did not apply the stub shellenv"
  assert_rerun_is_noop

  echo "-- AGENTIC_BREW_PATHS empty: no shellenv line, even with a brew on PATH"
  reset_home
  export AGENTIC_BREW_PATHS=
  bootstrap
  expect_rc 0 "bootstrap without brew"
  assert_block_once "$rc"
  [ "$(count_in "$rc" "shellenv")" -eq 0 ] || fail "a brew line was written although AGENTIC_BREW_PATHS is empty"
  assert_rerun_is_noop
}

# ---- doctor and the three ways a link can be wrong ----

case_doctor_links() {
  new_sandbox
  export SHELL=/bin/bash
  make_copy
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap from the copy"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor baseline"

  echo "-- repointed link"
  ln -sfn /nonexistent "$HOME/.claude/skills/review"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a repointed link"
  expect_out "skill review points to /nonexistent" "doctor with a repointed link"
  ln -sfn "$COPY/skills/review" "$HOME/.claude/skills/review"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor after restoring the link"

  echo "-- regular file where a link belongs"
  rm "$HOME/.claude/agents/builder.md"
  echo "not a link" > "$HOME/.claude/agents/builder.md"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a regular file in place of a link"
  expect_out "agent builder not linked" "doctor with a regular file in place of a link"
  rm "$HOME/.claude/agents/builder.md"
  ln -s "$COPY/agents/builder.md" "$HOME/.claude/agents/builder.md"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor after restoring the file"

  echo "-- link text is right but the target is gone"
  rm "$COPY/agents/scout.md"
  ln -s /nonexistent "$COPY/agents/scout.md"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a dangling target"
  expect_out "agent scout is a broken link" "doctor with a dangling target"
}

# ---- user-owned raw-prefix rules versus retired rules ----

case_user_rules() {
  local retired
  new_sandbox
  export SHELL=/bin/bash
  retired=$(jq -r --slurpfile repo claude/settings.json '(.allow - ($repo[0].permissions.allow // []))[0] // empty' claude/retired-permissions.json)
  [ -n "$retired" ] || fail "test setup: no retired allow rule to seed"
  bootstrap
  expect_rc 0 "bootstrap"

  edit_settings '.permissions.allow += ["Bash(npm run test:*)", "Read(~/work/**)", "WebFetch(domain:x*)"]'
  doctor --skip-tools
  expect_rc 0 "doctor with user-owned raw-prefix rules"
  expect_out "user rule Bash(npm run test:*) is a raw-prefix glob" "doctor with user-owned raw-prefix rules"
  # only Bash( globs are suspicious; other tools use * and ** normally
  if grep -F 'user rule Read(' "$OUT" >/dev/null; then fail "doctor warned about Read(~/work/**)"; fi
  if grep -F 'user rule WebFetch(' "$OUT" >/dev/null; then fail "doctor warned about WebFetch(domain:x*)"; fi
  if grep -F FAIL "$OUT" >/dev/null; then fail "doctor FAILed on user-owned rules"; fi
  bootstrap
  expect_rc 0 "bootstrap over user-owned rules"
  jq -e '.permissions.allow | (any(. == "Bash(npm run test:*)")) and (any(. == "Read(~/work/**)")) and (any(. == "WebFetch(domain:x*)"))' \
    "$HOME/.claude/settings.json" >/dev/null || fail "bootstrap removed a user-owned rule"

  # shellcheck disable=SC2016  # $r is a jq variable
  edit_settings --arg r "$retired" '.permissions.allow += [$r]'
  doctor --skip-tools
  expect_rc 1 "doctor with a retired rule"
  expect_out "retired rule $retired still present; run ./bootstrap.sh" "doctor with a retired rule"
  bootstrap
  expect_rc 0 "bootstrap over a retired rule"
  jq -e --arg r "$retired" '.permissions.allow | any(. == $r) | not' "$HOME/.claude/settings.json" >/dev/null \
    || fail "bootstrap left the retired rule in place"
  jq -e '.permissions.allow | (any(. == "Bash(npm run test:*)")) and (any(. == "Read(~/work/**)"))' \
    "$HOME/.claude/settings.json" >/dev/null || fail "bootstrap removed a user-owned rule while migrating"
  doctor --skip-tools
  expect_rc 0 "doctor after migrating"
}

# ---- *.bak-* leftovers in skills/ and agents/ ----

case_legacy_backups() {
  new_sandbox
  export SHELL=/bin/bash
  bootstrap
  expect_rc 0 "bootstrap"
  mkdir "$HOME/.claude/skills/old.bak-1"
  echo old > "$HOME/.claude/agents/scout.bak-2.md"
  doctor --skip-tools
  expect_rc 0 "doctor with leftovers (warn only)"
  expect_out "leftover backup $HOME/.claude/skills/old.bak-1" "doctor with leftovers"
  expect_out "leftover backup $HOME/.claude/agents/scout.bak-2.md" "doctor with leftovers"
  bootstrap
  expect_rc 0 "bootstrap over leftovers"
  [ ! -e "$HOME/.claude/skills/old.bak-1" ] || fail "skills/old.bak-1 is still where Claude loads it"
  [ ! -e "$HOME/.claude/agents/scout.bak-2.md" ] || fail "agents/scout.bak-2.md is still where Claude loads it"
  [ -d "$(find "$HOME/.claude/agentic-backups" -type d -path '*/legacy/skills' | head -1)/old.bak-1" ] || fail "old.bak-1 was not parked under agentic-backups/<stamp>/legacy"
  [ -n "$(find "$HOME/.claude/agentic-backups" -path '*/legacy/agents/scout.bak-2.md')" ] || fail "scout.bak-2.md was not parked under agentic-backups/<stamp>/legacy"
  doctor --skip-tools
  expect_rc 0 "doctor after parking"
  if grep -F 'leftover backup' "$OUT" >/dev/null; then fail "doctor still warns about leftovers"; fi
  assert_rerun_is_noop
}

# ---- bootstrap must not write through the repo ----

case_repo_guards() {
  new_sandbox
  export SHELL=/bin/bash
  make_copy
  mkdir -p "$HOME/.claude"

  echo "-- ~/.claude/skills reaches the copy under a different spelling of its path"
  spell_alt
  ln -s "$ALT/skills" "$HOME/.claude/skills"
  snapshot_copy
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap through $ALT/skills exited 0"
  expect_out "inside the repo" "bootstrap through $ALT/skills"
  assert_copy_unchanged "case or symlink spelling of the repo"
  rm "$HOME/.claude/skills"

  echo "-- settings.json is a symlink into the copy"
  ln -s "$COPY/claude/settings.json" "$HOME/.claude/settings.json"
  snapshot_copy
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap with settings.json linked into the repo exited 0"
  expect_out "symlink into the repo" "settings.json linked into the repo"
  assert_copy_unchanged "settings.json linked into the repo"
  rm "$HOME/.claude/settings.json"

  echo "-- CLAUDE.md is a symlink to another file in the copy"
  ln -s "$COPY/shell/agentic.sh" "$HOME/.claude/CLAUDE.md"
  snapshot_copy
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap with CLAUDE.md linked into the repo exited 0"
  expect_out "symlink into the repo" "CLAUDE.md linked into the repo"
  assert_copy_unchanged "CLAUDE.md linked into the repo"
  rm "$HOME/.claude/CLAUDE.md"

  echo "-- ~/.claude/skills and ~/.claude/agents are dangling symlinks into the copy"
  ln -s "$COPY/no-such-dir" "$HOME/.claude/skills"
  ln -s "$COPY/skills/../no-such-dir" "$HOME/.claude/agents"
  assert_refused_untouched "dangling skills and agents links"
  rm "$HOME/.claude/skills" "$HOME/.claude/agents"

  echo "-- ~/.claude itself is a dangling symlink into the copy"
  rm -rf "$HOME/.claude"
  ln -s "$COPY/no-such-dir" "$HOME/.claude"
  assert_refused_untouched "dangling ~/.claude link"
}

# assert_refused_untouched <what>: bootstrap from the copy must exit 1 and leave
# both HOME and the copy exactly as they were
assert_refused_untouched() {
  snapshot_copy
  snapshot "$HOME" > "$SB/home1"
  bootstrap_at "$COPY"
  expect_rc 1 "bootstrap with $1"
  expect_out "inside the repo" "bootstrap with $1"
  assert_copy_unchanged "$1"
  snapshot "$HOME" > "$SB/home2"
  diff -u "$SB/home1" "$SB/home2" || fail "bootstrap changed HOME with $1"
}

# ---- an unusable settings.json stops bootstrap before it changes anything ----

case_invalid_settings() {
  local bad
  new_sandbox
  export SHELL=/bin/bash
  for bad in '{"a":1,}' '[]'; do
    reset_home
    mkdir -p "$HOME/.claude"
    printf '%s\n' "$bad" > "$HOME/.claude/settings.json"
    snapshot "$HOME" > "$SB/home1"
    bootstrap
    expect_rc 1 "bootstrap with settings.json $bad"
    expect_out "not a valid JSON object" "bootstrap with settings.json $bad"
    snapshot "$HOME" > "$SB/home2"
    diff -u "$SB/home1" "$SB/home2" || fail "bootstrap changed HOME although settings.json is $bad"
  done
}

# ---- a settings.json made of the old retired lists ----

case_head_migration() {
  local custom='Bash(custom thing)' r deny
  new_sandbox
  export SHELL=/bin/bash
  deny=$(jq -r --slurpfile repo claude/settings.json '(.deny - ($repo[0].permissions.deny // []))[0] // empty' claude/retired-permissions.json)
  [ -n "$deny" ] || fail "test setup: no retired deny rule to seed"
  mkdir -p "$HOME/.claude"
  jq -n --slurpfile ret claude/retired-permissions.json --arg c "$custom" '{
    permissions: {allow: ($ret[0].allow + [$c]), ask: $ret[0].ask, deny: $ret[0].deny}
  }' > "$HOME/.claude/settings.json"
  bootstrap
  expect_rc 0 "bootstrap over a HEAD-era settings.json"
  expect_out "removed $(jq '[.allow, .ask, .deny | length] | add' claude/retired-permissions.json) retired permission rules" \
    "bootstrap over a HEAD-era settings.json"
  assert_no_retired_rules "$HOME/.claude/settings.json"
  for r in 'Bash(rm -rf /*)' 'Bash(rm -rf ~*)'; do
    jq -e --arg r "$r" '.permissions.deny | any(. == $r) | not' "$HOME/.claude/settings.json" >/dev/null \
      || fail "retired deny rule $r is still present"
  done
  jq -e --arg c "$custom" '.permissions.allow | any(. == $c)' "$HOME/.claude/settings.json" >/dev/null \
    || fail "custom rule was lost"
  jq -e '.permissions.deny | length > 0' "$HOME/.claude/settings.json" >/dev/null || fail "the deny list ended up empty"
  doctor --skip-tools
  expect_rc 0 "doctor after migrating a HEAD-era file"
  assert_rerun_is_noop

  echo "-- a retired deny rule seeded alone: doctor FAILs"
  # shellcheck disable=SC2016  # $r is a jq variable
  edit_settings --arg r "$deny" '.permissions.deny += [$r]'
  doctor --skip-tools
  expect_rc 1 "doctor with a retired deny rule"
  expect_out "retired rule $deny still present; run ./bootstrap.sh" "doctor with a retired deny rule"

  echo "-- a retired ask rule only this copy retires (extend a copy's retired file)"
  reset_home
  make_copy
  jq '.ask += ["Bash(old ask thing)"]' "$COPY/claude/retired-permissions.json" > "$SB/ret.json"
  mv "$SB/ret.json" "$COPY/claude/retired-permissions.json"
  mkdir -p "$HOME/.claude"
  printf '{"permissions":{"ask":["Bash(old ask thing)","Bash(my ask)"]}}\n' > "$HOME/.claude/settings.json"
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap over a retired ask rule"
  expect_out "removed 1 retired permission rules" "bootstrap over a retired ask rule"
  jq -e '.permissions.ask | (any(. == "Bash(old ask thing)") | not) and any(. == "Bash(my ask)")' \
    "$HOME/.claude/settings.json" >/dev/null || fail "retired ask rule not dropped, or the user's ask rule lost"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor after migrating the ask rule"
  edit_settings '.permissions.ask += ["Bash(old ask thing)"]'
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a retired ask rule"
  expect_out "retired rule Bash(old ask thing) still present" "doctor with a retired ask rule"
}

# ---- the asks that were dropped from the shipped policy ----

case_retired_git_asks() {
  local dropped='["Bash(git checkout *)","Bash(git restore *)","Bash(git rebase *)","Bash(git merge *)","Bash(git branch -d *)","Bash(git worktree remove *)","Bash(git worktree prune*)","Bash(git commit*)","Bash(git push*)","Bash(git branch -D *)","Bash(go test *profile*)"]'
  local kept='["Bash(git reset *)","Bash(git clean *)","Bash(git tag *)","Bash(go test *-trace*)","Bash(go test *-outputdir*)","Bash(go vet *-fix*)"]'
  local force='["Bash(git push --force*)","Bash(git push * --force*)","Bash(git push -f*)","Bash(git push * -f*)","Bash(git push -uf*)","Bash(git push * -uf*)","Bash(git push +*)","Bash(git push * +*)"]'
  new_sandbox
  export SHELL=/bin/bash
  echo "-- the repo no longer ships the eleven asks and still retires them"
  jq -e --argjson d "$dropped" '.permissions.ask as $a | all($d[]; . as $r | $a | any(. == $r) | not)' \
    claude/settings.json >/dev/null || fail "claude/settings.json still asks for a dropped command"
  jq -e --argjson d "$dropped" '.ask as $a | all($d[]; . as $r | $a | any(. == $r))' \
    claude/retired-permissions.json >/dev/null || fail "claude/retired-permissions.json does not retire all eleven"
  jq -e --argjson k "$kept" '.permissions.ask as $a | all($k[]; . as $r | $a | any(. == $r))' \
    claude/settings.json >/dev/null || fail "claude/settings.json lost an ask that must stay"
  jq -e --argjson f "$force" '.permissions.deny as $deny | all($f[]; . as $r | $deny | any(. == $r))' \
    claude/settings.json >/dev/null || fail "claude/settings.json lost a force-push deny"

  echo "-- an existing install that has the eleven asks and lacks a shipped one"
  mkdir -p "$HOME/.claude"
  jq -n --argjson d "$dropped" --argjson k "$kept" '{permissions: {ask: ($d + ($k - ["Bash(git tag *)"]) + ["Bash(kubectl delete *)"])}}' \
    > "$HOME/.claude/settings.json"
  bootstrap
  expect_rc 0 "bootstrap over the dropped asks"
  expect_out "removed 11 retired permission rules" "bootstrap over the dropped asks"
  jq -e --argjson d "$dropped" '.permissions.ask as $a | all($d[]; . as $r | $a | any(. == $r) | not)' \
    "$HOME/.claude/settings.json" >/dev/null || fail "a dropped ask is still in settings.json"
  jq -e --argjson k "$kept" '.permissions.ask as $a | all(($k + ["Bash(kubectl delete *)"])[]; . as $r | $a | any(. == $r))' \
    "$HOME/.claude/settings.json" >/dev/null || fail "bootstrap dropped a kept ask or the user's own ask, or did not add a missing one"
  jq -e --argjson d "$dropped" '.permissions.allow as $a | all($d[]; . as $r | $a | any(. == $r) | not)' \
    "$HOME/.claude/settings.json" >/dev/null || fail "a dropped command was moved into allow"
  jq -e --argjson f "$force" '.permissions.deny as $deny | all($f[]; . as $r | $deny | any(. == $r))' \
    "$HOME/.claude/settings.json" >/dev/null || fail "a force-push deny is missing from settings.json"
  assert_no_retired_rules "$HOME/.claude/settings.json"
  doctor --skip-tools
  expect_rc 0 "doctor after dropping the asks"
  assert_rerun_is_noop

  echo "-- a fresh install never gets them"
  reset_home
  bootstrap
  expect_rc 0 "bootstrap on a fresh HOME"
  jq -e --argjson d "$dropped" '.permissions.ask as $a | all($d[]; . as $r | $a | any(. == $r) | not)' \
    "$HOME/.claude/settings.json" >/dev/null || fail "a fresh install asks for a dropped command"
  jq -e --argjson k "$kept" '.permissions.ask as $a | all($k[]; . as $r | $a | any(. == $r))' \
    "$HOME/.claude/settings.json" >/dev/null || fail "a fresh install lacks an ask that must stay"
}

# ---- CLAUDE_DIR with ".." through a missing directory ----

case_nonexistent_dotdot() {
  new_sandbox
  export SHELL=/bin/bash
  make_copy
  snapshot_copy
  export CLAUDE_DIR="$COPY/nonexist/../x/claude"
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap with CLAUDE_DIR=$CLAUDE_DIR exited 0"
  expect_out "refusing" "bootstrap with a .. path"
  assert_copy_unchanged "CLAUDE_DIR with .. through a missing directory"
  [ ! -e "$COPY/nonexist" ] || fail "bootstrap created $COPY/nonexist"
  [ ! -e "$COPY/x" ] || fail "bootstrap created $COPY/x inside the repo"
  [ -z "$(find "$HOME" -mindepth 1)" ] || fail "bootstrap wrote into HOME: $(find "$HOME" -mindepth 1)"

  echo "-- the same, but written so the text never mentions the repo: \$HOME/nonexist/../../copy/x/claude"
  export CLAUDE_DIR="$HOME/nonexist/../../copy/x/claude"
  snapshot_copy
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap with CLAUDE_DIR=$CLAUDE_DIR exited 0"
  assert_copy_unchanged "CLAUDE_DIR that reaches the repo through .."
  [ ! -e "$COPY/x" ] || fail "bootstrap created $COPY/x inside the repo"
  [ ! -e "$HOME/nonexist" ] || fail "bootstrap created $HOME/nonexist"
}

# ---- one checkout reached through two spellings of its path ----

# spell_alt: set ALT to a second spelling of $COPY (a case variant where the filesystem
# ignores case, otherwise a symlink)
spell_alt() {
  mkdir "$SB/CaseProbe"
  if [ -d "$SB/caseprobe" ]; then
    echo "   filesystem is case-insensitive: second spelling is a case variant"
    ALT="$SB/COPY"
  else
    echo "   filesystem is case-sensitive: second spelling is a symlink"
    ln -s "$COPY" "$SB/copy-alias"
    ALT="$SB/copy-alias"
  fi
}

case_repo_spellings() {
  local first second l
  new_sandbox
  export SHELL=/bin/bash
  make_copy
  spell_alt
  for first in "$COPY" "$ALT"; do
    if [ "$first" = "$COPY" ]; then second=$ALT; else second=$COPY; fi
    echo "-- bootstrap from $first, then from $second"
    reset_home
    bootstrap_at "$first"
    expect_rc 0 "bootstrap from $first"
    doctor_at "$first" --skip-tools
    expect_rc 0 "doctor from $first"
    assert_rerun_is_noop "$second"
    doctor_at "$second" --skip-tools
    expect_rc 0 "doctor from $second"
  done

  echo "-- every link written with the other spelling: doctor accepts them and bootstrap rewrites nothing"
  ln -sfn "$ALT/claude/CLAUDE.md" "$HOME/.claude/CLAUDE.md"
  for l in "$HOME"/.claude/skills/* "$HOME"/.claude/agents/*; do
    ln -sfn "$ALT/${l#"$HOME"/.claude/}" "$l"
  done
  assert_link_text_contains "$HOME/.claude/skills/review" "$ALT"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with links spelled via $ALT"
  assert_rerun_is_noop "$COPY"
  assert_link_text_contains "$HOME/.claude/skills/review" "$ALT"
}

assert_link_text_contains() { # assert_link_text_contains <link> <prefix>
  case "$(readlink "$1")" in "$2"/*) ;; *) fail "$1 no longer points via $2: $(readlink "$1")" ;; esac
}

# ---- hard links to repo files are refused, unrelated ones are not ----

case_hardlinks() {
  new_sandbox
  export SHELL=/bin/bash
  make_copy
  mkdir -p "$HOME/.claude/agents"

  echo "-- hard links to repo files are refused"
  ln "$COPY/claude/settings.json" "$HOME/.claude/settings.json"
  snapshot_copy
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap with settings.json hard-linked to the repo exited 0"
  expect_out "hard link" "settings.json hard-linked to the repo"
  assert_copy_unchanged "settings.json hard-linked to the repo"
  rm "$HOME/.claude/settings.json"

  ln "$COPY/claude/CLAUDE.md" "$HOME/.claude/CLAUDE.md"
  snapshot_copy
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap with CLAUDE.md hard-linked to the repo exited 0"
  expect_out "hard link" "CLAUDE.md hard-linked to the repo"
  assert_copy_unchanged "CLAUDE.md hard-linked to the repo"
  rm "$HOME/.claude/CLAUDE.md"

  ln "$COPY/agents/scout.md" "$HOME/.claude/agents/scout.md"
  snapshot_copy
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap with an agent hard-linked to the repo exited 0"
  expect_out "hard link" "agent hard-linked to the repo"
  assert_copy_unchanged "agent hard-linked to the repo"
  rm "$HOME/.claude/agents/scout.md"

  echo "-- hard links to unrelated files are accepted, even when a repo file has a second name"
  ln "$COPY/shell/agentic.sh" "$SB/second-name-of-a-repo-file"
  printf '{}\n' > "$SB/unrelated.json"
  ln "$SB/unrelated.json" "$HOME/.claude/settings.json"
  echo other > "$SB/unrelated.md"
  ln "$SB/unrelated.md" "$HOME/.claude/agents/scout.md"
  snapshot_copy
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap with hard links to unrelated files"
  assert_copy_unchanged "hard links to unrelated files"
}

# ---- the rc is backed up before a rewrite; NUL bytes are left alone ----

case_rc_safety() {
  local rc b
  new_sandbox
  export SHELL=/bin/bash AGENTIC_OS=Linux
  rc="$HOME/.bashrc"

  echo "-- an existing rc is backed up byte-for-byte before the first rewrite"
  printf 'export A=1\nalias x=y\n' > "$rc"
  cp "$rc" "$SB/rc.orig"
  bootstrap
  expect_rc 0 "bootstrap over an existing rc"
  assert_block_once "$rc"
  [ "$(count_in "$rc" "export A=1")" -eq 1 ] || fail "the existing rc content was lost"
  b=$(find "$HOME/.claude/agentic-backups" -path '*/shell/.bashrc*' 2>/dev/null | head -1 || true)
  [ -n "$b" ] || fail "no backup of the rc was made before rewriting it"
  cmp -s "$b" "$SB/rc.orig" || fail "the rc backup differs from the original"

  echo "-- an rc with a NUL byte is left byte-identical and the line is printed"
  reset_home
  printf 'export A=1\n\000export B=2\n' > "$rc"
  cp "$rc" "$SB/rc.nul"
  bootstrap
  expect_rc 0 "bootstrap over an rc containing a NUL byte"
  expect_out "NUL" "bootstrap over an rc containing a NUL byte"
  expect_out "$SRC_LINE" "bootstrap over an rc containing a NUL byte"
  cmp -s "$rc" "$SB/rc.nul" || fail "the rc with a NUL byte was modified"
}

# ---- malformed permissions stop bootstrap and fail doctor ----

case_permission_shapes() {
  local bad
  new_sandbox
  export SHELL=/bin/bash
  for bad in '{"permissions":{"allow":"Bash(ls)"}}' '{"permissions":[]}' '{"permissions":{"deny":["ok",3]}}'; do
    echo "-- $bad"
    reset_home
    mkdir -p "$HOME/.claude"
    printf '%s\n' "$bad" > "$HOME/.claude/settings.json"
    snapshot "$HOME" > "$SB/home1"
    bootstrap
    expect_rc 1 "bootstrap with settings.json $bad"
    expect_out '"permissions" must be an object' "bootstrap with settings.json $bad"
    snapshot "$HOME" > "$SB/home2"
    diff -u "$SB/home1" "$SB/home2" || fail "bootstrap changed HOME although settings.json is $bad"
    doctor --skip-tools
    expect_rc 1 "doctor with settings.json $bad"
    expect_out "permissions must be an object with allow/ask/deny arrays of strings" "doctor with settings.json $bad"
  done
}

# ---- brew bundle must not upgrade what is already installed ----

case_brew_bundle() {
  new_sandbox
  export SHELL=/bin/bash
  write_stub_brew "$SB/stub"
  export PATH="$SB/stub:$PATH"
  bootstrap_args_at "$REPO" --skip-claude-install
  expect_rc 0 "bootstrap with a stub brew on PATH"
  [ -f "$SB/brew.args" ] || fail "bootstrap never called brew"
  grep -qxF "bundle install --no-upgrade --file=$REPO/Brewfile" "$SB/brew.args" \
    || fail "brew was not called as 'bundle install --no-upgrade --file=...': $(cat "$SB/brew.args")"
}

# agentic.sh must source silently under bash and zsh whatever $SHELL says. The stub
# direnv and mise print syntax only the matching shell accepts, so a hook for the
# wrong shell writes to stderr.
case_shell_source() {
  local sh login t
  new_sandbox
  for t in direnv mise; do
    cat > "$SB/bin/$t" <<'STUB'
#!/bin/sh
case "$2" in
  bash) echo 'shopt -s extglob' ;;
  zsh) echo 'autoload -Uz add-zsh-hook' ;;
  *) echo "unsupported shell: $2" >&2; exit 1 ;;
esac
STUB
    chmod +x "$SB/bin/$t"
  done
  for sh in bash zsh; do
    command -v "$sh" >/dev/null 2>&1 || fail "$sh is not installed"
    for login in bash zsh; do
      # shellcheck disable=SC2016  # $1 is for the inner shell to expand
      run env SHELL="/bin/$login" "$sh" -c 'source "$1" && type wt wtl wtrm >/dev/null' _ "$REPO/shell/agentic.sh"
      expect_rc 0 "source agentic.sh in $sh with SHELL=$login"
      [ ! -s "$OUT" ] || fail "source agentic.sh in $sh with SHELL=$login wrote output"
    done
  done
}

# ---- Codex ----

# find_toml_python: a python3 with tomllib, found the way bootstrap.sh finds it; empty if none
find_toml_python() {
  local c
  for c in python3 /opt/homebrew/bin/python3 python3.14 python3.13 python3.12 python3.11; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import tomllib' >/dev/null 2>&1; then
      printf '%s\n' "$c"; return
    fi
  done
}

# require_toml_python: sets TOMLPY. Without one the case is skipped, except in CI, where it fails.
require_toml_python() {
  TOMLPY=$(find_toml_python)
  [ -z "$TOMLPY" ] || return 0
  [ -z "${CI:-}" ] || fail "no python3 with tomllib on this runner"
  echo "SKIP: no python3 with tomllib on this machine"
  return 1
}

# write_stub_codex [<execpolicy decision>|fail]: a codex that knows --version and
# `execpolicy check`, which answers with the decision (default: forbidden for rm -rf /)
write_stub_codex() {
  local mode=${1:-real}
  cat > "$SB/bin/codex" <<STUB
#!/bin/sh
case "\$1" in
  --version) echo "codex-cli 0.0.0-stub" ;;
  execpolicy)
    case "$mode" in
      fail) echo "stub: execpolicy failed" >&2; exit 1 ;;
      real) case "\$*" in *"-- rm -rf /") echo '{"matchedRules":[],"decision":"forbidden"}' ;; *) echo '{"decision":"allow"}' ;; esac ;;
      *) echo '{"matchedRules":[],"decision":"$mode"}' ;;
    esac ;;
esac
STUB
  chmod +x "$SB/bin/codex"
  export AGENTIC_CODEX="$SB/bin/codex"
}

codex_sandbox() {
  new_sandbox
  export SHELL=/bin/bash
  write_stub_codex
}

# cdir: the Codex directory bootstrap uses in this case
cdir() { printf '%s\n' "${CODEX_HOME:-$HOME/.codex}"; }

assert_codex_links() {
  local s a n d
  d=$(cdir)
  assert_link "$d/AGENTS.md" "$REPO/claude/CLAUDE.md"
  for s in "$REPO"/codex/skills/*/; do n=$(basename "$s"); assert_link "$HOME/.agents/skills/$n" "$REPO/codex/skills/$n"; done
  for a in "$REPO"/codex/agents/*.toml; do n=$(basename "$a"); assert_link "$d/agents/$n" "$REPO/codex/agents/$n"; done
  [ "$(find "$HOME/.agents/skills" "$d/agents" -type l | wc -l | tr -d ' ')" -ge 2 ] || fail "expected Codex skill and agent links"
  assert_copy_of "$d/rules/agentic.rules" "$REPO/codex/rules/agentic.rules" 644
  assert_copy_of "$d/hooks/strip-attribution" "$REPO/codex/hooks/strip-attribution" 755
  assert_copy_of "$HOME/.local/bin/codex-test-session" "$REPO/bin/codex-test-session" 755
}

# assert_copy_of <installed> <source> <mode>: a regular file (not a link) with the source's content
assert_copy_of() {
  [ -f "$1" ] && [ ! -L "$1" ] || fail "$1 is not a regular file"
  cmp -s "$1" "$2" || fail "$1 differs from $2"
  [ -n "$(find "$1" -maxdepth 0 -perm "$3")" ] || fail "$1 is not mode $3"
}

# assert_hooks_dir_copy <dir>: a real directory that mirrors codex/git-hooks, links relative
assert_hooks_dir_copy() {
  local e n
  [ -d "$1" ] && [ ! -L "$1" ] || fail "$1 is not a real directory"
  [ -x "$1/_dispatch" ] || fail "$1/_dispatch is not executable"
  cmp -s "$1/_dispatch" "$REPO/codex/git-hooks/_dispatch" || fail "$1/_dispatch differs from the repo's"
  for e in "$REPO"/codex/git-hooks/*; do
    n=$(basename "$e")
    if [ -L "$e" ]; then
      [ -L "$1/$n" ] && [ "$(readlink "$1/$n")" = "$(readlink "$e")" ] || fail "$1/$n is not a link to $(readlink "$e")"
    fi
  done
  [ "$(find "$1" -mindepth 1 | wc -l | tr -d ' ')" -eq "$(find "$REPO/codex/git-hooks" -mindepth 1 | wc -l | tr -d ' ')" ] \
    || fail "$1 has a different number of entries than codex/git-hooks"
  for e in "$1"/*; do
    if [ -L "$e" ]; then case "$(readlink "$e")" in /*) fail "$e is an absolute link" ;; esac; fi
  done
}

# the attribution hook appears exactly once under PreToolUse/Bash; it is spelled ~/.codex/...
# for the default location and in full for another CODEX_HOME
assert_codex_hook_entry() {
  # shellcheck disable=SC2088  # the literal ~ is what hooks.json holds
  local want="~/.codex/hooks/strip-attribution"
  if [ -n "${CODEX_HOME:-}" ] && [ "$CODEX_HOME" != "$HOME/.codex" ]; then want="$CODEX_HOME/hooks/strip-attribution"; fi
  jq -e --arg w "$want" '[.hooks.PreToolUse[]? | select(.matcher == "Bash") | .hooks[]?.command]
         | map(select(. == $w)) | length == 1' "$(cdir)/hooks.json" >/dev/null \
    || fail "hooks.json does not hold the strip-attribution hook ($want) exactly once"
}

assert_codex_config_block() { # needs TOMLPY
  local cfg
  cfg="$(cdir)/config.toml"
  [ "$(sed -n 1p "$cfg")" = "# >>> agentic-workflows >>>" ] || fail "config.toml does not start with the marker"
  [ "$(count_in "$cfg" "# >>> agentic-workflows >>>")" -eq 1 ] || fail "config.toml: expected one begin marker"
  [ "$(count_in "$cfg" "# <<< agentic-workflows <<<")" -eq 1 ] || fail "config.toml: expected one end marker"
  [ "$(sed '1d;/^# <<< agentic-workflows <<<$/,$d' "$cfg")" = "$(cat "$REPO/codex/config.block.toml")" ] \
    || fail "config.toml block differs from codex/config.block.toml"
  "$TOMLPY" -I -c 'import sys, tomllib
d = tomllib.load(open(sys.argv[1], "rb"))
assert d["default_permissions"] == "agentic"
assert d["approvals_reviewer"] == "auto_review"
assert d["project_doc_fallback_filenames"] == ["CLAUDE.md"]
assert d["permissions"]["agentic"]["extends"] == ":workspace"
assert d["features"]["network_proxy"] is True
assert d["permissions"]["agentic"]["network"]["domains"] == {"api.github.com": "allow"}' "$cfg" || fail "config.toml does not parse with the block's keys at the top level"
}

# assert_config_tail <original>: everything below the block (and one blank line) is the original, byte for byte
assert_config_tail() {
  local cfg n
  cfg="$(cdir)/config.toml"
  n=$(grep -n '^# <<< agentic-workflows <<<$' "$cfg" | cut -d: -f1)
  [ -n "$n" ] || fail "config.toml has no end marker"
  [ -z "$(sed -n "$((n + 1))p" "$cfg")" ] || fail "no blank line after the block"
  tail -n +"$((n + 2))" "$cfg" > "$SB/cfg.tail"
  cmp -s "$SB/cfg.tail" "$1" || fail "config.toml below the block differs from the original"
}

# the global core.hooksPath is our copy (the one in the Codex directory), never the checkout
assert_hooks_path_ours() {
  [ "$(git config --global --get core.hooksPath)" = "$(cdir)/git-hooks" ] || fail "core.hooksPath is not $(cdir)/git-hooks"
  assert_hooks_dir_copy "$(cdir)/git-hooks"
}

# a default run (no --git-hooks) leaves git config alone
assert_git_untouched() {
  [ ! -e "$HOME/.gitconfig" ] || fail "$HOME/.gitconfig exists although --git-hooks was not given"
  [ -z "$(git config --global --get core.hooksPath || true)" ] || fail "core.hooksPath is set although --git-hooks was not given"
  [ ! -e "$(cdir)/git-hooks" ] || fail "$(cdir)/git-hooks exists although --git-hooks was not given"
}

assert_codex_installed() {
  assert_codex_links
  assert_codex_hook_entry
  [ -n "$(find "$(cdir)/config.toml" -maxdepth 0 -perm 600 2>/dev/null)" ] || fail "config.toml is not mode 600"
  assert_codex_config_block
  assert_git_untouched
}

# first backup under agentic-backups whose path matches the pattern
backup_matching() { find "$HOME/.claude/agentic-backups" -path "$1" 2>/dev/null | head -1 || true; }

# assert_backed_up <path-pattern> <file> <what>: some backup matching the pattern is a byte copy of the file
assert_backed_up() {
  local b
  while IFS= read -r b; do
    if cmp -s "$b" "$2"; then return 0; fi
  done <<EOF2
$(find "$HOME/.claude/agentic-backups" -path "$1" 2>/dev/null)
EOF2
  fail "$3 was not backed up byte for byte"
}

case_codex_fresh() {
  require_toml_python || return 0
  codex_sandbox
  write_private_list
  bootstrap
  expect_rc 0 "first bootstrap run"
  assert_installed "$(rc_for bash)"
  assert_codex_installed
  expect_out "Codex asks you to review new hooks in /hooks before they run" "first bootstrap run"
  [ "$(count_in "$OUT" "review new hooks")" -eq 1 ] || fail "the hook review notice was not printed exactly once"
  assert_rerun_is_noop
  if grep -F 'review new hooks' "$OUT" >/dev/null; then fail "the second run repeated the hook review notice"; fi
  expect_out "Codex hooks already up to date" "second bootstrap run"
  expect_out "Codex config already up to date" "second bootstrap run"
  echo "-- git hooks are opt-in: the default run printed the hint once and left git alone"
  expect_out "to strip Codex's Co-authored-by line from commits run ./bootstrap.sh --git-hooks (sets global core.hooksPath; see docs/codex.md)" "second bootstrap run"
  [ "$(count_in "$OUT" "run ./bootstrap.sh --git-hooks")" -eq 1 ] || fail "the git hooks hint was not printed exactly once"
  assert_git_untouched
  doctor --skip-tools
  expect_rc 0 "doctor --skip-tools"
  expect_out "codex rules forbid rm -rf /" "doctor --skip-tools"
  expect_out "git core.hooksPath is unset" "doctor --skip-tools"
  if grep -E '^  (warn|FAIL)' "$OUT" >/dev/null; then fail "doctor printed a warning or failure on a clean install"; fi
}

case_codex_existing_config() {
  local cfg hj
  require_toml_python || return 0
  codex_sandbox
  cfg="$HOME/.codex/config.toml"
  hj="$HOME/.codex/hooks.json"
  mkdir -p "$HOME/.codex"
  cat > "$cfg" <<'TOML'
# my codex config
model = "gpt-5-codex"
personality = "pragmatic"

[projects."/x"]
trust_level = "trusted"

[projects."/y z"]
trust_level = "untrusted"
TOML
  chmod 640 "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  printf '%s\n' '{"other":1,"hooks":{"PreToolUse":[{"matcher":"Write","hooks":[{"type":"command","command":"echo user-pre"}]}],"SessionStart":[{"hooks":[{"type":"command","command":"echo user-start"}]}]}}' > "$hj"
  cp "$hj" "$SB/hj.orig"
  bootstrap
  expect_rc 0 "bootstrap over an existing Codex config"
  assert_codex_links
  assert_codex_config_block
  assert_config_tail "$SB/cfg.orig"
  assert_git_untouched
  [ -n "$(find "$cfg" -maxdepth 0 -perm 640)" ] || fail "config.toml mode changed from 640"
  "$TOMLPY" -I -c 'import sys, tomllib
d = tomllib.load(open(sys.argv[1], "rb"))
assert d["model"] == "gpt-5-codex" and d["personality"] == "pragmatic"
assert d["projects"]["/x"]["trust_level"] == "trusted" and d["projects"]["/y z"]["trust_level"] == "untrusted"' "$cfg" \
    || fail "the user's keys are gone or changed"
  assert_backed_up '*/home/.codex/config.toml*' "$SB/cfg.orig" "config.toml"
  assert_backed_up '*/home/.codex/hooks.json*' "$SB/hj.orig" "hooks.json"
  jq -e '.other == 1
    and (.hooks.SessionStart == [{"hooks":[{"type":"command","command":"echo user-start"}]}])
    and (.hooks.PreToolUse | length == 2)
    and (.hooks.PreToolUse[0] == {"matcher":"Write","hooks":[{"type":"command","command":"echo user-pre"}]})' "$hj" >/dev/null \
    || fail "the user's hooks were changed or reordered"
  assert_codex_hook_entry
  assert_rerun_is_noop
  doctor --skip-tools
  expect_rc 0 "doctor over an existing Codex config"

  echo "-- no trailing newline, then an empty file"
  reset_home
  mkdir -p "$HOME/.codex"
  printf 'model = "m"' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap over a config without a trailing newline"
  assert_codex_config_block
  assert_config_tail "$SB/cfg.orig"
  assert_rerun_is_noop
  reset_home
  mkdir -p "$HOME/.codex"
  : > "$cfg"
  bootstrap
  expect_rc 0 "bootstrap over an empty config"
  assert_codex_config_block
  assert_rerun_is_noop

  echo "-- an outdated block is replaced and the file below it is untouched"
  reset_home
  mkdir -p "$HOME/.codex"
  printf 'model = "m"\n\n[projects."/x"]\ntrust_level = "trusted"\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "first bootstrap run"
  sed 's/^project_doc_max_bytes = .*/project_doc_max_bytes = 1/' "$cfg" > "$SB/cfg.old" && cp "$SB/cfg.old" "$cfg"
  doctor --skip-tools
  expect_rc 0 "doctor with an outdated block (warn only)"
  expect_out "agentic-workflows block is outdated" "doctor with an outdated block"
  bootstrap
  expect_rc 0 "bootstrap over an outdated block"
  expect_out "updated agentic-workflows block in" "bootstrap over an outdated block"
  assert_codex_config_block
  assert_config_tail "$SB/cfg.orig"
  assert_backed_up '*/home/.codex/config.toml*' "$SB/cfg.old" "the outdated config.toml"
  assert_rerun_is_noop

  echo "-- a block without approvals_reviewer (the previous block) gets it at the top level"
  grep -v '^approvals_reviewer = ' "$cfg" > "$SB/cfg.old" && cp "$SB/cfg.old" "$cfg"
  bootstrap
  expect_rc 0 "bootstrap over a block without approvals_reviewer"
  expect_out "updated agentic-workflows block in" "bootstrap over a block without approvals_reviewer"
  assert_codex_config_block
  assert_config_tail "$SB/cfg.orig"
  assert_rerun_is_noop

  echo "-- the previous block with approvals_reviewer = \"auto_review\" written into it is updated, with one line"
  awk '/^approvals_reviewer = /{next} /^# <<< agentic-workflows <<<$/{print "approvals_reviewer = \"auto_review\""} {print}' "$cfg" > "$SB/cfg.old" && cp "$SB/cfg.old" "$cfg"
  bootstrap
  expect_rc 0 "bootstrap over the previous block with auto_review in it"
  expect_out "updated agentic-workflows block in" "bootstrap over the previous block with auto_review in it"
  assert_codex_config_block
  assert_config_tail "$SB/cfg.orig"
  [ "$(grep -c '^approvals_reviewer = ' "$cfg")" -eq 1 ] || fail "config.toml does not set approvals_reviewer exactly once"
  assert_backed_up '*/home/.codex/config.toml*' "$SB/cfg.old" "the previous block"
  assert_rerun_is_noop

  echo "-- the hook already present with an absolute path is not added again"
  printf '{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"%s/.codex/hooks/strip-attribution"}]}]}}\n' "$HOME" > "$hj"
  cp "$hj" "$SB/hj.orig"
  bootstrap
  expect_rc 0 "bootstrap with the hook spelled with an absolute path"
  expect_out "Codex hooks already up to date" "bootstrap with the hook spelled with an absolute path"
  cmp -s "$hj" "$SB/hj.orig" || fail "hooks.json was rewritten although the hook was present"
}

case_codex_config_conflict() {
  local kv key cfg block
  require_toml_python || return 0
  codex_sandbox
  cfg="$HOME/.codex/config.toml"
  for kv in 'default_permissions = ":workspace"' 'sandbox_mode = "workspace-write"' 'project_doc_max_bytes = 1' \
    'approvals_reviewer = "user"' \
    'project_doc_fallback_filenames = ["X.md"]' '[permissions.agentic.filesystem]
"~/x" = "read"'; do
    case "$kv" in '['*) key=permissions.agentic ;; *) key=${kv%% *} ;; esac
    echo "-- $key"
    reset_home
    mkdir -p "$HOME/.codex"
    printf '%s\n' "$kv" > "$cfg"
    cp "$cfg" "$SB/cfg.orig"
    bootstrap
    expect_rc 0 "bootstrap with $key in config.toml"
    expect_out "sets $key outside the agentic-workflows block" "bootstrap with $key in config.toml"
    expect_out "left the file unchanged" "bootstrap with $key in config.toml"
    cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although $key conflicts"
    [ -z "$(backup_matching '*config.toml*')" ] || fail "config.toml was backed up although nothing was written"
    assert_codex_links
    assert_codex_hook_entry
    assert_git_untouched
    doctor --skip-tools
    expect_rc 0 "doctor with a refused config step"
    expect_out "has no agentic-workflows block" "doctor with a refused config step"
  done

  echo "-- a [permissions] table: a merge conflict, not an unparseable file"
  reset_home
  mkdir -p "$HOME/.codex"
  printf 'model = "m"\n\n[permissions]\nfoo = 1\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with a [permissions] table"
  expect_out "$cfg defines [permissions]" "bootstrap with a [permissions] table"
  expect_out "Merge $REPO/codex/config.block.toml by hand" "bootstrap with a [permissions] table"
  if grep -F 'does not parse as TOML' "$OUT" >/dev/null; then fail "a valid config.toml was reported as unparseable"; fi
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although the merge conflicts"
  [ -z "$(backup_matching '*config.toml*')" ] || fail "config.toml was backed up although nothing was written"
  assert_codex_links

  echo "-- a [features] table: a merge conflict (the block's features.network_proxy would define it twice)"
  reset_home
  mkdir -p "$HOME/.codex"
  printf 'model = "m"\n\n[features]\nfoo = true\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with a [features] table"
  expect_out "$cfg defines [features]" "bootstrap with a [features] table"
  expect_out "network_proxy = true under your [features] table" "bootstrap with a [features] table"
  if grep -F 'does not parse as TOML' "$OUT" >/dev/null; then fail "a valid config.toml was reported as unparseable"; fi
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although the merge conflicts"
  [ -z "$(backup_matching '*config.toml*')" ] || fail "config.toml was backed up although nothing was written"
  assert_codex_links

  echo "-- features.network_proxy set by the user in a [features] table is a conflict"
  reset_home
  mkdir -p "$HOME/.codex"
  printf '[features]\nnetwork_proxy = false\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with features.network_proxy set"
  expect_out "sets features.network_proxy outside the agentic-workflows block" "bootstrap with features.network_proxy set"
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although features.network_proxy conflicts"
  assert_codex_links

  echo "-- features.* dotted keys at the top level merge: the result is valid TOML with the feature on"
  reset_home
  mkdir -p "$HOME/.codex"
  printf 'features.other = true\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with a dotted features key"
  assert_codex_config_block
  assert_config_tail "$SB/cfg.orig"
  "$TOMLPY" -I -c 'import sys, tomllib; d = tomllib.load(open(sys.argv[1], "rb")); assert d["features"] == {"network_proxy": True, "other": True}, d["features"]' "$cfg" \
    || fail "the merged config does not have features.network_proxy on next to the user's feature"

  echo "-- [permissions.other] with a [features] table reports features, not permissions"
  reset_home
  mkdir -p "$HOME/.codex"
  printf '[permissions.other]\nfoo = 1\n\n[features]\nbar = true\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with [permissions.other] and [features]"
  expect_out "$cfg defines [features]" "bootstrap with [permissions.other] and [features]"
  if grep -F 'defines [permissions]' "$OUT" >/dev/null; then fail "[permissions.other] was reported as a [permissions] conflict"; fi
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although the merge conflicts"

  echo "-- a line Codex adds inside the block (codex features enable) is moved below it, not dropped"
  reset_home
  mkdir -p "$HOME/.codex"
  bootstrap
  expect_rc 0 "first bootstrap run"
  assert_codex_config_block
  awk '/^# <<< agentic-workflows <<<$/{print "features.undo = true"} {print}' "$cfg" > "$SB/cfg.edit" && cat "$SB/cfg.edit" > "$cfg"
  doctor --skip-tools
  expect_out "agentic-workflows block is outdated" "doctor with a line added inside the block"
  bootstrap
  expect_rc 0 "bootstrap with a line added inside the block"
  expect_out "moved features.undo from inside the agentic-workflows block" "bootstrap with a line added inside the block"
  assert_codex_config_block
  "$TOMLPY" -I -c 'import sys, tomllib; d = tomllib.load(open(sys.argv[1], "rb")); assert d["features"] == {"network_proxy": True, "undo": True}, d["features"]' "$cfg" \
    || fail "the moved feature is not kept next to features.network_proxy"
  [ "$(sed -n '/^# <<< agentic-workflows <<<$/{n;p;}' "$cfg")" = "features.undo = true" ] || fail "features.undo is not directly below the end marker"
  cp "$cfg" "$SB/cfg.after"
  bootstrap
  expect_rc 0 "rerun after the move"
  expect_out "Codex config already up to date" "rerun after the move"
  cmp -s "$cfg" "$SB/cfg.after" || fail "the rerun changed config.toml"
  doctor --skip-tools
  if grep -F 'agentic-workflows block is outdated' "$OUT" >/dev/null; then fail "doctor still reports the block as outdated after the move"; fi

  echo "-- a changed features.network_proxy inside the block is refused"
  reset_home
  mkdir -p "$HOME/.codex"
  bootstrap
  expect_rc 0 "first bootstrap run"
  awk '{ if ($0 == "features.network_proxy = true") print "features.network_proxy = false"; else print }' "$cfg" > "$SB/cfg.edit" && cat "$SB/cfg.edit" > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with features.network_proxy = false in the block"
  expect_out "sets features.network_proxy inside the agentic-workflows block" "bootstrap with features.network_proxy = false in the block"
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although features.network_proxy was changed inside the block"

  for block in previous current; do
    echo "-- approvals_reviewer = \"user\" inside the $block block is refused"
    reset_home
    mkdir -p "$HOME/.codex"
    bootstrap
    expect_rc 0 "first bootstrap run"
    if [ "$block" = previous ]; then
      awk '/^approvals_reviewer = /{next} /^# <<< agentic-workflows <<<$/{print "approvals_reviewer = \"user\""} {print}' "$cfg" > "$SB/cfg.edit"
    else
      sed 's/^approvals_reviewer = .*/approvals_reviewer = "user"/' "$cfg" > "$SB/cfg.edit"
    fi
    cat "$SB/cfg.edit" > "$cfg"
    cp "$cfg" "$SB/cfg.orig"
    bootstrap
    expect_rc 0 "bootstrap with approvals_reviewer = user in the $block block"
    expect_out "sets approvals_reviewer inside the agentic-workflows block" "bootstrap with approvals_reviewer = user in the $block block"
    cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although approvals_reviewer was set to user inside the $block block"
    [ -z "$(backup_matching '*config.toml*')" ] || fail "config.toml was backed up although nothing was written"
  done

  echo "-- a sub-table of permissions is not a conflict"
  reset_home
  mkdir -p "$HOME/.codex"
  printf '[permissions.other]\nfoo = 1\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with [permissions.other]"
  assert_codex_config_block
  assert_config_tail "$SB/cfg.orig"

  echo "-- sandbox_mode inside a profile table is not a conflict"
  reset_home
  mkdir -p "$HOME/.codex"
  printf '[profiles.p]\nsandbox_mode = "read-only"\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with sandbox_mode in a profile"
  assert_codex_config_block
  assert_config_tail "$SB/cfg.orig"

  echo "-- a conflicting key added above an installed block"
  { printf 'sandbox_mode = "workspace-write"\n'; cat "$cfg"; } > "$SB/cfg.new" && cp "$SB/cfg.new" "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with a conflict next to an installed block"
  expect_out "sets sandbox_mode outside the agentic-workflows block" "bootstrap with a conflict next to an installed block"
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although sandbox_mode conflicts"

  echo "-- back to manual approval: the line removed from the block and set below it is kept"
  reset_home
  mkdir -p "$HOME/.codex"
  bootstrap
  expect_rc 0 "first bootstrap run"
  { grep -v '^approvals_reviewer = ' "$cfg"; printf 'approvals_reviewer = "user"\n'; } > "$SB/cfg.new" && cp "$SB/cfg.new" "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with approvals_reviewer moved out of the block"
  expect_out "sets approvals_reviewer outside the agentic-workflows block" "bootstrap with approvals_reviewer moved out of the block"
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml changed although approvals_reviewer conflicts"
}

case_codex_config_invalid() {
  local bad cfg hj py
  require_toml_python || return 0
  codex_sandbox
  cfg="$HOME/.codex/config.toml"
  hj="$HOME/.codex/hooks.json"
  for bad in 'model = "x' '[[[' 'a = 1
a = 2'; do
    echo "-- $bad"
    reset_home
    mkdir -p "$HOME/.codex"
    printf '%s\n' "$bad" > "$cfg"
    cp "$cfg" "$SB/cfg.orig"
    bootstrap
    expect_rc 0 "bootstrap with an unparseable config.toml"
    expect_out "does not parse as TOML" "bootstrap with an unparseable config.toml"
    expect_out "left the file unchanged" "bootstrap with an unparseable config.toml"
    cmp -s "$cfg" "$SB/cfg.orig" || fail "the unparseable config.toml was modified"
    [ -z "$(backup_matching '*config.toml*')" ] || fail "config.toml was backed up although nothing was written"
    assert_codex_links
    assert_codex_hook_entry
  done

  echo "-- an unpaired marker"
  reset_home
  mkdir -p "$HOME/.codex"
  printf '# >>> agentic-workflows >>>\nmodel = "m"\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with an unpaired marker"
  expect_out "unpaired or repeated agentic-workflows marker" "bootstrap with an unpaired marker"
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml with an unpaired marker was modified"

  echo "-- the block moved below a table header"
  reset_home
  bootstrap
  expect_rc 0 "first bootstrap run"
  { printf '[t]\nx = 1\n'; cat "$cfg"; } > "$SB/cfg.new" && cp "$SB/cfg.new" "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  bootstrap
  expect_rc 0 "bootstrap with the block below a table"
  expect_out "below a [table] header" "bootstrap with the block below a table"
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml with a misplaced block was modified"

  echo "-- an edit that leaves invalid TOML is rolled back from the backup"
  reset_home
  mkdir -p "$HOME/.codex"
  printf 'model = "m"\n' > "$cfg"
  cp "$cfg" "$SB/cfg.orig"
  py=$(command -v "$TOMLPY")
  # runs the real python, then corrupts the new text it was asked to write
  cat > "$SB/badpy" <<STUB
#!/bin/sh
"$py" "\$@" || exit \$?
if [ "\$#" -ge 5 ]; then printf 'x = [' >> "\$5"; fi
STUB
  chmod +x "$SB/badpy"
  AGENTIC_PYTHON="$SB/badpy" bootstrap
  expect_rc 0 "bootstrap whose edit does not validate"
  expect_out "did not validate after the edit; restored it from the backup" "bootstrap whose edit does not validate"
  cmp -s "$cfg" "$SB/cfg.orig" || fail "config.toml was not restored"
  rm -rf "$HOME/.codex"
  AGENTIC_PYTHON="$SB/badpy" bootstrap
  expect_rc 0 "bootstrap whose new file does not validate"
  [ ! -e "$cfg" ] || fail "the invalid new config.toml was left in place"

  echo "-- a hooks.json that parses but cannot be merged stops bootstrap before anything changes"
  for bad in '{"hooks":{"PreToolUse":["x"]}}' '{"hooks":{"PreToolUse":[{"hooks":["y"]}]}}'; do
    reset_home
    mkdir -p "$HOME/.codex"
    printf '%s\n' "$bad" > "$hj"
    snapshot "$HOME" > "$SB/home1"
    bootstrap
    expect_rc 1 "bootstrap with an unmergeable hooks.json $bad"
    expect_out "cannot be merged with the attribution hook" "bootstrap with an unmergeable hooks.json $bad"
    expect_out "Nothing was changed" "bootstrap with an unmergeable hooks.json $bad"
    snapshot "$HOME" > "$SB/home2"
    diff -u "$SB/home1" "$SB/home2" || fail "bootstrap changed HOME although hooks.json $bad cannot be merged"
  done

  echo "-- an unusable hooks.json stops bootstrap before anything changes"
  for bad in 'not json' '{"hooks":[]}' '{"hooks":{"PreToolUse":{}}}' '[]'; do
    reset_home
    mkdir -p "$HOME/.codex"
    printf '%s\n' "$bad" > "$hj"
    snapshot "$HOME" > "$SB/home1"
    bootstrap
    expect_rc 1 "bootstrap with hooks.json $bad"
    expect_out "hooks.json is not a JSON object" "bootstrap with hooks.json $bad"
    expect_out "Nothing was changed" "bootstrap with hooks.json $bad"
    snapshot "$HOME" > "$SB/home2"
    diff -u "$SB/home1" "$SB/home2" || fail "bootstrap changed HOME although hooks.json is $bad"
  done
}

case_codex_no_python() {
  codex_sandbox
  export AGENTIC_PYTHON="$SB/no-such-python"
  bootstrap
  expect_rc 0 "bootstrap without a python that has tomllib"
  expect_out "no python3 with tomllib" "bootstrap without a python that has tomllib"
  expect_out "Add the contents of $REPO/codex/config.block.toml to the top of it by hand" "bootstrap without a python that has tomllib"
  [ ! -e "$HOME/.codex/config.toml" ] || fail "config.toml was created without a python to validate it"
  assert_codex_links
  assert_codex_hook_entry
  assert_git_untouched
  assert_rerun_is_noop
}

# bootstrap with --git-hooks
bootstrap_hooks() { bootstrap_args_at "${1:-$REPO}" --no-brew --skip-claude-install --git-hooks; }

# a run that must change nothing: $OUT is its output, the tree is compared with the snapshot before it
assert_noop_after() { # assert_noop_after <what>; call after taking snapshot "$HOME" > "$SB/snap1" and mark
  expect_rc 0 "$1"
  if grep -E '^==> (linked|updated|backed up|merged|removed|inserted|set core|installed|made)' "$OUT" >/dev/null; then
    fail "$1 reported changes"
  fi
  snapshot "$HOME" > "$SB/snap2"
  diff -u "$SB/snap1" "$SB/snap2" || fail "$1 changed the tree"
  assert_untouched_since_mark "$HOME" "$1"
}

new_commit_repo() { # new_commit_repo <dir>: a repo with one staged file, signing off
  git init -q "$1"
  git -C "$1" config user.name Test
  git -C "$1" config user.email test@example.com
  git -C "$1" config commit.gpgsign false
  echo x > "$1/f"
  git -C "$1" add f
}

case_codex_githooks() {
  local cfg ours inc gc
  codex_sandbox
  cfg="$HOME/.gitconfig"
  ours="$HOME/.codex/git-hooks"

  echo "-- default run: git config untouched, the hint printed once, nothing installed for git"
  printf '[user]\n\tname = Test\n\temail = test@example.com\n' > "$cfg"
  cp "$cfg" "$SB/gc.orig"
  bootstrap
  expect_rc 0 "bootstrap without --git-hooks"
  cmp -s "$cfg" "$SB/gc.orig" || fail ".gitconfig changed without --git-hooks"
  [ ! -e "$ours" ] || fail "$ours exists without --git-hooks"
  [ -z "$(git config --global --get core.hooksPath || true)" ] || fail "core.hooksPath was set without --git-hooks"
  [ -z "$(backup_matching '*.gitconfig*')" ] || fail ".gitconfig was backed up although nothing was written"
  expect_out "run ./bootstrap.sh --git-hooks (sets global core.hooksPath; see docs/codex.md)" "bootstrap without --git-hooks"
  [ "$(count_in "$OUT" "--git-hooks (sets global core.hooksPath")" -eq 1 ] || fail "the hint was not printed exactly once"
  doctor --skip-tools
  expect_rc 0 "doctor with core.hooksPath unset"
  expect_out "info  git core.hooksPath is unset" "doctor with core.hooksPath unset"

  echo "-- --git-hooks: the copy is installed, core.hooksPath set, .gitconfig backed up"
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks"
  expect_out "installed $ours" "bootstrap --git-hooks"
  expect_out "set core.hooksPath to $ours" "bootstrap --git-hooks"
  if grep -F -- '--git-hooks (sets global' "$OUT" >/dev/null; then fail "the hint was printed although --git-hooks was given"; fi
  assert_hooks_path_ours
  [ "$(git config --global --get user.name)" = Test ] || fail "the user's git settings were lost"
  assert_backed_up '*/home/.gitconfig*' "$SB/gc.orig" ".gitconfig"
  doctor --skip-tools
  expect_rc 0 "doctor after --git-hooks"
  expect_out "git core.hooksPath is $ours and matches codex/git-hooks" "doctor after --git-hooks"

  echo "-- rerun with and without the flag: no-op, no hint"
  snapshot "$HOME" > "$SB/snap1"; mark
  bootstrap_hooks
  expect_out "core.hooksPath already set to $ours" "bootstrap --git-hooks rerun"
  assert_noop_after "bootstrap --git-hooks rerun"
  snapshot "$HOME" > "$SB/snap1"; mark
  bootstrap
  assert_noop_after "plain rerun after --git-hooks"
  if grep -F -- '--git-hooks (sets global' "$OUT" >/dev/null; then fail "the hint was printed although core.hooksPath is already ours"; fi

  echo "-- end to end: a commit through the global hooks loses the Codex trailer; a repo's own hook still runs"
  new_commit_repo "$SB/r"
  printf '#!/bin/sh\necho ran > "%s/pre-commit-ran"\n' "$SB" > "$SB/r/.git/hooks/pre-commit"
  chmod +x "$SB/r/.git/hooks/pre-commit"
  run git -C "$SB/r" commit -q -m "subject" -m "Co-Authored-By: Codex <noreply@openai.com>"
  expect_rc 0 "commit through the global hooks"
  [ "$(git -C "$SB/r" log -1 --format=%B | grep -ci 'co-authored-by' || true)" -eq 0 ] || fail "the Codex trailer survived the commit"
  [ -f "$SB/pre-commit-ran" ] || fail "the repo's own pre-commit hook did not run through the dispatcher"

  echo "-- the copy does not depend on the checkout: install from a copy of the repo, then delete it"
  reset_home
  make_copy
  bootstrap_hooks "$COPY"
  expect_rc 0 "bootstrap --git-hooks from a copy of the checkout"
  assert_hooks_path_ours
  rm -rf "$COPY"
  new_commit_repo "$SB/r2"
  run git -C "$SB/r2" commit -q -m "subject" -m "Co-Authored-By: Codex <noreply@openai.com>"
  expect_rc 0 "commit after the checkout is gone"
  [ "$(git -C "$SB/r2" log -1 --format=%B | grep -ci 'co-authored-by' || true)" -eq 0 ] || fail "the trailer survived after the checkout was deleted"
  assert_hooks_dir_copy "$ours"
  [ "$(git config --global --get core.hooksPath)" = "$ours" ] || fail "core.hooksPath changed when the checkout was deleted"

  echo "-- the installed copy drifts: doctor FAILs, a plain run repairs it and keeps the old one"
  reset_home
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks from the checkout"
  echo "# local edit" >> "$ours/_dispatch"
  doctor --skip-tools
  expect_rc 1 "doctor with an edited _dispatch"
  expect_out "git hooks copy $ours differs from $REPO/codex/git-hooks (run ./bootstrap.sh)" "doctor with an edited _dispatch"
  bootstrap
  expect_rc 0 "bootstrap over an edited copy"
  expect_out "installed $ours" "bootstrap over an edited copy"
  assert_hooks_dir_copy "$ours"
  [ -n "$(find "$HOME/.claude/agentic-backups" -path '*/git-hooks/_dispatch' 2>/dev/null)" ] || fail "the edited copy was not backed up"
  rm "$ours/commit-msg"
  doctor --skip-tools
  expect_rc 1 "doctor with a missing hook link"
  bootstrap
  assert_hooks_dir_copy "$ours"

  echo "-- another value in the global config: refused, nothing written, the chaining line printed"
  reset_home
  bootstrap
  git config --global core.hooksPath /somewhere/else
  cp "$cfg" "$SB/gc.orig"
  snapshot "$HOME" > "$SB/snap1"; mark
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks with another core.hooksPath"
  expect_out "core.hooksPath is already /somewhere/else; left it alone" "bootstrap --git-hooks with another core.hooksPath"
  expect_out "To chain, call $REPO/codex/git-hooks/commit-msg" "bootstrap --git-hooks with another core.hooksPath"
  cmp -s "$cfg" "$SB/gc.orig" || fail ".gitconfig changed although core.hooksPath was set elsewhere"
  [ ! -e "$ours" ] || fail "the copy was installed although core.hooksPath is set elsewhere"
  assert_untouched_since_mark "$HOME" "bootstrap --git-hooks with another core.hooksPath"
  doctor --skip-tools
  expect_rc 0 "doctor with another core.hooksPath"
  expect_out "info  git core.hooksPath is '/somewhere/else'" "doctor with another core.hooksPath"
  bootstrap
  if grep -F -- '--git-hooks (sets global' "$OUT" >/dev/null; then fail "a plain run printed the hint although core.hooksPath is someone else's"; fi

  echo "-- system scope (GIT_CONFIG_SYSTEM): refused when it differs, accepted when it is ours"
  reset_home
  bootstrap
  printf '[core]\n\thooksPath = /sys/hooks\n' > "$SB/system.gitconfig"
  export GIT_CONFIG_SYSTEM="$SB/system.gitconfig"
  snapshot "$HOME" > "$SB/snap1"; mark
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks with a system core.hooksPath"
  expect_out "core.hooksPath is already /sys/hooks; left it alone" "bootstrap --git-hooks with a system core.hooksPath"
  [ ! -e "$cfg" ] || fail ".gitconfig was written although the system config sets core.hooksPath"
  [ ! -e "$ours" ] || fail "the copy was installed although the system config sets core.hooksPath"
  assert_untouched_since_mark "$HOME" "bootstrap --git-hooks with a system core.hooksPath"
  printf '[core]\n\thooksPath = %s\n' "$ours" > "$SB/system.gitconfig"
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks with our copy set at system level"
  expect_out "core.hooksPath already set to $ours" "bootstrap --git-hooks with our copy set at system level"
  [ ! -e "$cfg" ] || fail ".gitconfig was written although the system config already holds our copy"
  assert_hooks_dir_copy "$ours"
  export GIT_CONFIG_SYSTEM=/dev/null

  echo "-- [include] and [includeIf] in the global config: refused, nothing written"
  reset_home
  bootstrap
  printf '[core]\n\thooksPath = /inc/hooks\n' > "$HOME/inc.gitconfig"
  inc=$(printf '[include]\n\tpath = ~/inc.gitconfig\n')
  for gc in "$inc" \
    "$(printf '[includeIf "gitdir:/nonexistent/"]\n\tpath = ~/inc.gitconfig\n')" \
    "$(printf '[includeIf "gitdir:/nonexistent/"]\n\tpath = inc.gitconfig\n')"; do
    printf '%s\n' "$gc" > "$cfg"
    cp "$cfg" "$SB/gc.orig"
    snapshot "$HOME" > "$SB/snap1"; mark
    bootstrap_hooks
    expect_rc 0 "bootstrap --git-hooks with $(printf '%s' "$gc" | head -1)"
    expect_out "core.hooksPath is already /inc/hooks; left it alone" "bootstrap --git-hooks with $(printf '%s' "$gc" | head -1)"
    cmp -s "$cfg" "$SB/gc.orig" || fail ".gitconfig changed: $gc"
    [ ! -e "$ours" ] || fail "the copy was installed although an include sets core.hooksPath: $gc"
    assert_untouched_since_mark "$HOME" "bootstrap --git-hooks with $(printf '%s' "$gc" | head -1)"
  done
  echo "-- an includeIf file that does not set core.hooksPath changes nothing"
  printf '[user]\n\tname = Inc\n' > "$HOME/inc.gitconfig"
  printf '[includeIf "gitdir:/nonexistent/"]\n\tpath = ~/inc.gitconfig\n' > "$cfg"
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks with an unrelated includeIf"
  assert_hooks_path_ours

  echo "-- GIT_CONFIG_GLOBAL is honoured"
  reset_home
  export GIT_CONFIG_GLOBAL="$SB/global.gitconfig"
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks with GIT_CONFIG_GLOBAL"
  [ ! -e "$cfg" ] || fail "bootstrap wrote $cfg although GIT_CONFIG_GLOBAL is set"
  grep -qF "hooksPath = $ours" "$GIT_CONFIG_GLOBAL" || fail "GIT_CONFIG_GLOBAL does not hold core.hooksPath"

  echo "-- --no-git-hooks is gone"
  bootstrap_args_at "$REPO" --no-brew --skip-claude-install --no-git-hooks
  expect_rc 2 "bootstrap --no-git-hooks"
  expect_out "unknown argument: --no-git-hooks" "bootstrap --no-git-hooks"
}

# every message the Codex checks can print, one at a time
case_codex_doctor() {
  codex_sandbox
  make_copy
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap from the copy"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor baseline"

  echo "-- repointed, foreign and broken links FAIL"
  ln -sfn /nonexistent "$HOME/.codex/agents/scout.toml"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a repointed agent link"
  expect_out "codex agent scout points to /nonexistent" "doctor with a repointed agent link"
  ln -sfn "$COPY/codex/agents/scout.toml" "$HOME/.codex/agents/scout.toml"
  ln -sfn "$COPY/claude/settings.json" "$HOME/.codex/AGENTS.md"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a foreign AGENTS.md link"
  expect_out "codex AGENTS.md points to $COPY/claude/settings.json" "doctor with a foreign AGENTS.md link"
  ln -sfn "$COPY/claude/CLAUDE.md" "$HOME/.codex/AGENTS.md"
  rm "$HOME/.agents/skills/review"
  echo "not a link" > "$HOME/.agents/skills/review"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a regular file in place of a skill link"
  expect_out "codex skill review not linked" "doctor with a regular file in place of a skill link"
  rm "$HOME/.agents/skills/review"
  ln -s "$COPY/codex/skills/review" "$HOME/.agents/skills/review"
  rm "$COPY/codex/agents/scout.toml"
  ln -s /nonexistent "$COPY/codex/agents/scout.toml"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a dangling agent target"
  expect_out "codex agent scout is a broken link" "doctor with a dangling agent target"
  rm "$COPY/codex/agents/scout.toml"
  cp "$REPO/codex/agents/scout.toml" "$COPY/codex/agents/scout.toml"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor after restoring the agent"

  echo "-- the hook and the rules are copies: a link, a changed file or a missing file FAIL"
  cp "$HOME/.codex/rules/agentic.rules" "$SB/rules.good"
  echo "# local edit" >> "$HOME/.codex/rules/agentic.rules"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with an edited rules copy"
  expect_out "codex rules differs from $COPY/codex/rules/agentic.rules (run ./bootstrap.sh)" "doctor with an edited rules copy"
  rm "$HOME/.codex/rules/agentic.rules"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with the rules copy missing"
  expect_out "codex rules is missing" "doctor with the rules copy missing"
  ln -s "$COPY/codex/rules/agentic.rules" "$HOME/.codex/rules/agentic.rules"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with the rules as a link into the checkout"
  expect_out "codex rules is a link, expected a copy" "doctor with the rules as a link into the checkout"
  rm "$HOME/.codex/rules/agentic.rules"
  cp "$SB/rules.good" "$HOME/.codex/rules/agentic.rules"
  echo "# local edit" >> "$HOME/.codex/hooks/strip-attribution"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with an edited hook copy"
  expect_out "codex hook strip-attribution differs from $COPY/codex/hooks/strip-attribution (run ./bootstrap.sh)" "doctor with an edited hook copy"
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap repairing the hook copy"
  expect_out "installed $HOME/.codex/hooks/strip-attribution" "bootstrap repairing the hook copy"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor after repairing the hook copy"

  echo "-- an installed hook that is not executable FAILs"
  chmod -x "$HOME/.codex/hooks/strip-attribution"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a non-executable hook"
  expect_out "strip-attribution is not executable (run ./bootstrap.sh)" "doctor with a non-executable hook"
  bootstrap_at "$COPY"
  expect_out "made $HOME/.codex/hooks/strip-attribution executable" "bootstrap fixing the hook mode"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor after fixing the hook mode"

  echo "-- config, hooks.json only warn"
  printf '{}\n' > "$HOME/.codex/hooks.json"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with an empty hooks.json"
  expect_out "lacks the strip-attribution hook" "doctor with an empty hooks.json"
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap restoring the hook"
  sed 's/^project_doc_max_bytes = .*/project_doc_max_bytes = 1/' "$HOME/.codex/config.toml" > "$SB/cfg.old"
  cp "$SB/cfg.old" "$HOME/.codex/config.toml"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with an outdated block"
  expect_out "agentic-workflows block is outdated" "doctor with an outdated block"
  : > "$HOME/.codex/config.toml"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with an empty config.toml"
  expect_out "has no agentic-workflows block" "doctor with an empty config.toml"

  echo "-- core.hooksPath: unset or someone else's is info, our copy is checked, a missing one FAILs"
  git config --global core.hooksPath /elsewhere
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with another core.hooksPath"
  expect_out "info  git core.hooksPath is '/elsewhere', not managed here" "doctor with another core.hooksPath"
  git config --global core.hooksPath "$SB/old-clone/codex/git-hooks"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a core.hooksPath into a clone that is gone"
  expect_out "$SB/old-clone/codex/git-hooks, which no longer has _dispatch" "doctor with a core.hooksPath into a clone that is gone"
  git config --global core.hooksPath "$HOME/.codex/git-hooks"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with core.hooksPath at a copy that was never installed"
  expect_out "points at $HOME/.codex/git-hooks but it or its _dispatch is missing" "doctor with core.hooksPath at a copy that was never installed"
  bootstrap_hooks "$COPY"
  expect_rc 0 "bootstrap --git-hooks"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with our copy installed"
  expect_out "git core.hooksPath is $HOME/.codex/git-hooks and matches codex/git-hooks" "doctor with our copy installed"
  chmod -x "$HOME/.codex/git-hooks/_dispatch"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a non-executable _dispatch"
  expect_out "its _dispatch is missing" "doctor with a non-executable _dispatch"
  bootstrap_at "$COPY"
  expect_out "made $HOME/.codex/git-hooks/_dispatch executable" "bootstrap fixing _dispatch"
  rm -rf "$HOME/.codex/git-hooks"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with the copy deleted"
  expect_out "points at $HOME/.codex/git-hooks but it or its _dispatch is missing" "doctor with the copy deleted"

  echo "-- execpolicy: a wrong answer or an error only warns"
  git config --global --unset core.hooksPath
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with core.hooksPath unset again"
  write_stub_codex allow
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with codex allowing rm -rf /"
  expect_out "codex rules did not forbid rm -rf /" "doctor with codex allowing rm -rf /"
  write_stub_codex fail
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor with a failing execpolicy"
  expect_out "codex execpolicy check failed" "doctor with a failing execpolicy"

  echo "-- no codex: one warning, no Codex checks"
  export AGENTIC_CODEX=
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor without codex"
  expect_out "codex not on PATH: skipping codex checks" "doctor without codex"
  if grep -F 'codex AGENTS.md' "$OUT" >/dev/null; then fail "doctor ran the Codex link checks without codex"; fi
}

case_codex_drift() {
  codex_sandbox
  command -v python3 >/dev/null 2>&1 || fail "python3 is required for gen-codex.py"
  run python3 "$REPO/scripts/gen-codex.py" --check
  expect_rc 0 "gen-codex.py --check on the checkout"
  make_copy
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap from the copy"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor baseline"
  expect_out "generated Codex agents and skills are current" "doctor baseline"

  echo "-- a hand edit of a generated agent"
  echo "# hand edit" >> "$COPY/codex/agents/scout.toml"
  run python3 "$COPY/scripts/gen-codex.py" --check
  expect_rc 1 "gen-codex.py --check with a hand-edited agent"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a hand-edited agent"
  expect_out "generated Codex files differ from their sources" "doctor with a hand-edited agent"
  run python3 "$COPY/scripts/gen-codex.py"
  expect_rc 0 "gen-codex.py regenerating"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor after regenerating"

  echo "-- a file the generator did not make, beside the generated ones"
  run python3 "$COPY/scripts/gen-codex.py" --check
  expect_rc 0 "gen-codex.py --check before adding extras"
  echo "hand-written" > "$COPY/codex/skills/review/notes.md"
  run python3 "$COPY/scripts/gen-codex.py" --check
  expect_rc 1 "gen-codex.py --check with an extra file in a skill folder"
  expect_out "extra (not generated" "gen-codex.py --check with an extra file in a skill folder"
  expect_out "codex/skills/review/notes.md" "gen-codex.py --check with an extra file in a skill folder"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with an extra file in a skill folder"
  rm "$COPY/codex/skills/review/notes.md"
  echo "hand-written" > "$COPY/codex/agents/extra.md"
  run python3 "$COPY/scripts/gen-codex.py" --check
  expect_rc 1 "gen-codex.py --check with an extra file in agents"
  expect_out "codex/agents/extra.md" "gen-codex.py --check with an extra file in agents"
  mkdir "$COPY/codex/skills/empty-dir"
  rm "$COPY/codex/agents/extra.md"
  run python3 "$COPY/scripts/gen-codex.py" --check
  expect_rc 1 "gen-codex.py --check with an empty folder under skills"
  rmdir "$COPY/codex/skills/empty-dir"
  run python3 "$COPY/scripts/gen-codex.py" --check
  expect_rc 0 "gen-codex.py --check after removing the extras"

  echo "-- a source edit that was not regenerated"
  printf '\nExtra line.\n' >> "$COPY/skills/review/SKILL.md"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a changed source"
  expect_out "generated Codex files differ from their sources" "doctor with a changed source"
}

case_codex_guard() {
  local what
  codex_sandbox
  make_copy
  mkdir -p "$HOME/.codex"

  echo "-- ~/.codex/rules is a symlink to the copy's rules directory"
  ln -s "$COPY/codex/rules" "$HOME/.codex/rules"
  assert_refused "rules directory linked into the repo" "inside the repo"
  rm "$HOME/.codex/rules"

  echo "-- ~/.agents/skills is a symlink to the copy's skills"
  mkdir -p "$HOME/.agents"
  ln -s "$COPY/codex/skills" "$HOME/.agents/skills"
  assert_refused "skills directory linked into the repo" "inside the repo"
  rm "$HOME/.agents/skills"

  echo "-- AGENTS.md, the rules, the hook, hooks.json and config.toml are symlinks to other files in the copy"
  for what in "AGENTS.md:$COPY/codex/config.block.toml" "rules/agentic.rules:$COPY/codex/hooks/strip-attribution" \
    "hooks/strip-attribution:$COPY/codex/rules/agentic.rules" \
    "hooks.json:$COPY/codex/hooks/hooks.fragment.json" "config.toml:$COPY/codex/config.block.toml"; do
    mkdir -p "$(dirname "$HOME/.codex/${what%%:*}")"
    ln -s "${what#*:}" "$HOME/.codex/${what%%:*}"
    assert_refused "$HOME/.codex/${what%%:*} linked into the repo" "symlink into the repo"
    rm "$HOME/.codex/${what%%:*}"
  done

  echo "-- the hook and rules hard-linked to repo files, config.toml too, and an agent"
  ln "$COPY/codex/hooks/strip-attribution" "$HOME/.codex/hooks/strip-attribution"
  assert_refused "the hook hard-linked to the repo" "hard link"
  rm "$HOME/.codex/hooks/strip-attribution"
  ln "$COPY/codex/rules/agentic.rules" "$HOME/.codex/rules/agentic.rules"
  assert_refused "the rules hard-linked to the repo" "hard link"
  rm "$HOME/.codex/rules/agentic.rules"
  ln "$COPY/codex/config.block.toml" "$HOME/.codex/config.toml"
  assert_refused "config.toml hard-linked to the repo" "hard link"
  rm "$HOME/.codex/config.toml"
  mkdir -p "$HOME/.codex/agents"
  ln "$COPY/codex/agents/scout.toml" "$HOME/.codex/agents/scout.toml"
  assert_refused "an agent hard-linked to the repo" "hard link"
  rm "$HOME/.codex/agents/scout.toml"

  echo "-- an old install: the hook and rules are links to the right files, and become copies"
  mkdir -p "$HOME/.codex/hooks" "$HOME/.codex/rules"
  ln -s "$COPY/codex/hooks/strip-attribution" "$HOME/.codex/hooks/strip-attribution"
  ln -s "$COPY/codex/rules/agentic.rules" "$HOME/.codex/rules/agentic.rules"
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap over links from an older version"
  assert_copy_of "$HOME/.codex/hooks/strip-attribution" "$COPY/codex/hooks/strip-attribution" 755
  assert_copy_of "$HOME/.codex/rules/agentic.rules" "$COPY/codex/rules/agentic.rules" 644
  [ -L "$(find "$HOME/.claude/agentic-backups" -path '*/hooks/strip-attribution' | head -1)" ] || fail "the old hook link was not kept in the backups"
  assert_rerun_is_noop "$COPY"

  echo "-- a changed hook or rules file is backed up before it is replaced"
  echo "# user edit" >> "$HOME/.codex/rules/agentic.rules"
  cp "$HOME/.codex/rules/agentic.rules" "$SB/rules.edited"
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap over an edited rules copy"
  assert_copy_of "$HOME/.codex/rules/agentic.rules" "$COPY/codex/rules/agentic.rules" 644
  assert_backed_up '*/home/.codex/rules/agentic.rules*' "$SB/rules.edited" "the edited rules"

  echo "-- ~/.gitconfig is a symlink into the copy: only --git-hooks cares"
  ln -s "$COPY/codex/config.block.toml" "$HOME/.gitconfig"
  snapshot_copy
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap without --git-hooks with .gitconfig linked into the repo"
  assert_copy_unchanged ".gitconfig linked into the repo, no --git-hooks"
  mark
  snapshot "$HOME" > "$SB/home1"
  bootstrap_hooks "$COPY"
  expect_rc 1 "bootstrap --git-hooks with .gitconfig linked into the repo"
  expect_out "symlink into the repo" "bootstrap --git-hooks with .gitconfig linked into the repo"
  assert_copy_unchanged ".gitconfig linked into the repo, --git-hooks"
  snapshot "$HOME" > "$SB/home2"
  diff -u "$SB/home1" "$SB/home2" || fail "bootstrap --git-hooks changed HOME with .gitconfig linked into the repo"
  rm "$HOME/.gitconfig"

  echo "-- the git-hooks copy target is a symlink into the repo"
  ln -s "$COPY/codex/git-hooks" "$HOME/.codex/git-hooks"
  snapshot_copy
  bootstrap_hooks "$COPY"
  expect_rc 1 "bootstrap --git-hooks with ~/.codex/git-hooks linked into the repo"
  expect_out "inside the repo" "bootstrap --git-hooks with ~/.codex/git-hooks linked into the repo"
  assert_copy_unchanged "the git-hooks target linked into the repo"
  rm "$HOME/.codex/git-hooks"
}

# assert_refused <what> <message>: bootstrap from the copy must exit 1, print the
# message, and leave both HOME and the copy exactly as they were
assert_refused() {
  snapshot_copy
  snapshot "$HOME" > "$SB/home1"
  bootstrap_at "$COPY"
  expect_rc 1 "bootstrap with $1"
  expect_out "$2" "bootstrap with $1"
  assert_copy_unchanged "$1"
  snapshot "$HOME" > "$SB/home2"
  diff -u "$SB/home1" "$SB/home2" || fail "bootstrap changed HOME with $1"
}

# no codex, or --no-codex: nothing Codex-related is created
case_codex_off() {
  new_sandbox
  export SHELL=/bin/bash

  echo "-- no codex installed"
  bootstrap
  expect_rc 0 "bootstrap without codex"
  expect_out "codex not found; skipping Codex setup" "bootstrap without codex"
  [ ! -e "$HOME/.codex" ] || fail "bootstrap created ~/.codex without codex"
  [ ! -e "$HOME/.agents" ] || fail "bootstrap created ~/.agents without codex"
  [ ! -e "$HOME/.gitconfig" ] || fail "bootstrap wrote .gitconfig without codex"
  [ ! -e "$HOME/.local/bin/codex-test-session" ] || fail "bootstrap installed codex-test-session without codex"
  doctor --skip-tools
  expect_rc 0 "doctor without codex"
  expect_out "codex not on PATH: skipping codex checks" "doctor without codex"

  echo "-- --no-codex with codex installed"
  reset_home
  write_stub_codex
  bootstrap_args_at "$REPO" --no-brew --skip-claude-install --no-codex
  expect_rc 0 "bootstrap --no-codex"
  [ ! -e "$HOME/.codex" ] || fail "--no-codex still created ~/.codex"
  [ ! -e "$HOME/.agents" ] || fail "--no-codex still created ~/.agents"
  [ ! -e "$HOME/.gitconfig" ] || fail "--no-codex still wrote .gitconfig"
  [ ! -e "$HOME/.local/bin/codex-test-session" ] || fail "--no-codex still installed codex-test-session"
  if grep -F 'codex not found' "$OUT" >/dev/null; then fail "--no-codex printed the codex-not-found line"; fi

  echo "-- --git-hooks without codex installed does nothing either"
  reset_home
  export AGENTIC_CODEX=
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks without codex"
  [ ! -e "$HOME/.gitconfig" ] || fail "--git-hooks without codex wrote .gitconfig"
  [ ! -e "$HOME/.codex" ] || fail "--git-hooks without codex created ~/.codex"

  echo "-- -h documents both flags"
  run ./bootstrap.sh -h
  expect_rc 0 "bootstrap -h"
  expect_out "--no-codex" "bootstrap -h"
  expect_out "--git-hooks" "bootstrap -h"
  expect_out "CODEX_HOME" "bootstrap -h"
  if grep -F -- '--no-git-hooks' "$OUT" >/dev/null; then fail "bootstrap -h still documents --no-git-hooks"; fi
}

case_codex_test_session() {
  local installed root label
  local launcher=()
  codex_sandbox
  installed="$HOME/.local/bin/codex-test-session"
  launcher=("$installed")
  if [ -n "${BASH_UNDER_TEST:-}" ]; then launcher=("$BASH_UNDER_TEST" "$installed"); fi
  bootstrap
  expect_rc 0 "bootstrap with Codex"
  assert_copy_of "$installed" "$REPO/bin/codex-test-session" 755
  doctor --skip-tools
  expect_rc 0 "doctor with the launcher"
  expect_out "ok    codex-test-session" "doctor with the launcher"
  snapshot "$HOME" > "$SB/installed-before"

  export TEST_CODEX_CALL="$SB/codex-call"
  cat > "$SB/bin/codex" <<'STUB'
#!/bin/sh
printf '%s\n' "$#" "$1" "$2" "$3" "$4" "$5" "$6" "$7" > "$TEST_CODEX_CALL"
printf '%s\n' "$8" > "$TEST_CODEX_CALL.prompt"
printf 'Codex working directory: %s\n' "$(pwd -P)"
printf 'Codex umask: %s\n' "$(umask)"
exit 23
STUB

  echo "-- help, invalid arguments and untrusted launches never invoke Codex"
  run "${launcher[@]}" --help
  expect_rc 0 "launcher --help"
  run "${launcher[@]}"
  expect_rc 2 "launcher without opt-in"
  run "${launcher[@]}" --trusted --sandbox workspace-write
  expect_rc 2 "launcher with extra arguments"
  cd "$SB"
  run "${launcher[@]}" --trusted
  expect_rc 2 "launcher outside a Git worktree"
  git init --quiet --bare "$SB/bare"
  cd "$SB/bare"
  run "${launcher[@]}" --trusted
  expect_rc 2 "launcher in a bare repository"
  root="$SB/trusted worktree"
  git init --quiet "$root"
  mkdir "$root/subdir"
  cd "$root/subdir"
  run "${launcher[@]}" --trusted
  expect_rc 2 "launcher in a worktree subdirectory"
  [ ! -e "$TEST_CODEX_CALL" ] || fail "launcher invoked Codex without valid opt-in and location"

  echo "-- trusted launch warns and passes fixed arguments to the CLI"
  cd "$root"
  (umask 077; run "${launcher[@]}" --trusted; expect_rc 23 "trusted Codex launch")
  [ "$(head -n 1 "$OUT")" = "Starting a local Codex test session in $root." ] || fail "missing warning before Codex launch"
  expect_out ".env denies, credential directory rules, or network domain list" "trusted launch warning"
  expect_out "Codex working directory: $root" "trusted launch working directory"
  expect_out "Codex umask: 0077" "trusted launch inherited umask"
  printf '%s\n' 8 --no-daemon --sandbox workspace-write --ask-for-approval on-request -C "$root" > "$SB/expected-call"
  diff -u "$SB/expected-call" "$TEST_CODEX_CALL" || fail "launcher passed unexpected Codex arguments"
  grep -qF 'approval to run ~/.local/bin/codex-test-session --check' "$TEST_CODEX_CALL.prompt" || fail "launcher prompt omits the approval check"
  grep -qF 'Set umask 022 in the test child only.' "$TEST_CODEX_CALL.prompt" || fail "launcher prompt omits the child umask"
  grep -qF 'Only let a gate publish its test status if the user requests it.' "$TEST_CODEX_CALL.prompt" || fail "launcher prompt permits unsolicited status updates"
  grep -qF 'Do not commit, push, or merge.' "$TEST_CODEX_CALL.prompt" || fail "launcher prompt omits test-only scope"

  echo "-- check reports local capabilities without starting the CLI"
  rm "$TEST_CODEX_CALL"
  mkdir "$SB/probe"
  export TMPDIR="$SB/probe"
  run "${launcher[@]}" --check
  for label in 'Unix socket' 'IPv4 loopback' ps pgrep; do
    grep -qEx "(OK|FAIL) $label" "$OUT" || fail "missing status for $label"
  done
  if grep -q '^FAIL ' "$OUT"; then
    [ "${GITHUB_ACTIONS:-}" != true ] || fail "required capabilities are unavailable on the CI runner"
    expect_rc 1 "capability probe on a restricted host"
    printf 'Capabilities unavailable to this local test run:\n'
    grep '^FAIL ' "$OUT"
  else
    expect_rc 0 "capability probe on a host with normal access"
  fi

  export TEST_PS_RAN="$SB/ps-ran"
  # shellcheck disable=SC2016  # the ps stub expands TEST_PS_RAN
  printf '%s\n' '#!/bin/sh' ': > "$TEST_PS_RAN"' 'echo "process output must stay private" >&2' 'exit 1' > "$SB/bin/ps"
  chmod +x "$SB/bin/ps"
  run "${launcher[@]}" --check
  expect_rc 1 "capability probe with ps denied"
  [ -e "$TEST_PS_RAN" ] || fail "capability probe did not run the ps stub"
  expect_out 'FAIL ps' "capability probe with ps denied"
  expect_out 'Stop before running tests in this context.' "capability probe with ps denied"
  if grep -qF 'process output must stay private' "$OUT"; then fail "capability probe printed process output"; fi
  [ ! -e "$TEST_CODEX_CALL" ] || fail "capability probe invoked Codex"
  [ -z "$(find "$TMPDIR" -mindepth 1 -print)" ] || fail "capability probe left temporary files"
  snapshot "$HOME" > "$SB/installed-after"
  diff -u "$SB/installed-before" "$SB/installed-after" || fail "launcher changed the installed settings"
}

# CODEX_HOME replaces ~/.codex in bootstrap and doctor, and in the command written to hooks.json
case_codex_home() {
  local ch f
  require_toml_python || return 0
  codex_sandbox
  ch="$SB/elsewhere/codex-dir"
  export CODEX_HOME="$ch"

  echo "-- a relative CODEX_HOME is refused before anything changes"
  snapshot "$HOME" > "$SB/home1"
  CODEX_HOME=relative/dir bootstrap
  expect_rc 1 "bootstrap with a relative CODEX_HOME"
  expect_out "CODEX_HOME must be an absolute path" "bootstrap with a relative CODEX_HOME"
  snapshot "$HOME" > "$SB/home2"
  diff -u "$SB/home1" "$SB/home2" || fail "bootstrap changed HOME with a relative CODEX_HOME"

  echo "-- everything lands under CODEX_HOME, nothing under ~/.codex"
  write_private_list
  bootstrap
  expect_rc 0 "bootstrap with CODEX_HOME"
  [ ! -e "$HOME/.codex" ] || fail "bootstrap created ~/.codex although CODEX_HOME is set"
  assert_codex_links
  assert_codex_hook_entry
  assert_codex_config_block
  assert_git_untouched
  jq -e --arg w "$ch/hooks/strip-attribution" '[.hooks.PreToolUse[].hooks[].command] | any(. == $w)' "$ch/hooks.json" >/dev/null     || fail "hooks.json does not run $ch/hooks/strip-attribution"
  # shellcheck disable=SC2088  # the literal ~ is what must not be in hooks.json
  if grep -F '~/.codex' "$ch/hooks.json" >/dev/null; then fail "hooks.json still names ~/.codex"; fi
  [ -x "$(jq -r '.hooks.PreToolUse[0].hooks[0].command' "$ch/hooks.json")" ] || fail "the command in hooks.json is not an executable file"
  assert_rerun_is_noop
  doctor --skip-tools
  expect_rc 0 "doctor with CODEX_HOME"
  expect_out "codex ($ch)" "doctor with CODEX_HOME"
  if grep -E '^  (warn|FAIL)' "$OUT" >/dev/null; then fail "doctor printed a warning or failure with CODEX_HOME"; fi

  echo "-- doctor reads CODEX_HOME, not ~/.codex"
  f="$ch/hooks/strip-attribution"
  echo "# edit" >> "$f"
  doctor --skip-tools
  expect_rc 1 "doctor with an edited hook under CODEX_HOME"
  expect_out "$ch" "doctor with an edited hook under CODEX_HOME"
  bootstrap
  printf '{}
' > "$ch/hooks.json"
  doctor --skip-tools
  expect_out "$ch/hooks.json lacks the strip-attribution hook" "doctor with an empty hooks.json under CODEX_HOME"
  bootstrap
  doctor --skip-tools
  expect_rc 0 "doctor after restoring hooks.json"

  echo "-- --git-hooks puts the copy and core.hooksPath under CODEX_HOME"
  bootstrap_hooks
  expect_rc 0 "bootstrap --git-hooks with CODEX_HOME"
  assert_hooks_path_ours
  [ "$(git config --global --get core.hooksPath)" = "$ch/git-hooks" ] || fail "core.hooksPath is not under CODEX_HOME"
  doctor --skip-tools
  expect_rc 0 "doctor with the git hooks under CODEX_HOME"
  expect_out "git core.hooksPath is $ch/git-hooks and matches codex/git-hooks" "doctor with the git hooks under CODEX_HOME"

  echo "-- an existing hook entry spelled with the default ~/.codex path does not count as the new one"
  reset_home
  mkdir -p "$ch"
  printf '{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"~/.codex/hooks/strip-attribution"}]}]}}\n' > "$ch/hooks.json"
  bootstrap
  expect_rc 0 "bootstrap over a hooks.json that names the default location"
  jq -e '[.hooks.PreToolUse[].hooks[].command] | length == 2' "$ch/hooks.json" >/dev/null || fail "the CODEX_HOME hook was not added next to the ~/.codex one"

  echo "-- CODEX_HOME equal to ~/.codex keeps the ~ spelling"
  reset_home
  export CODEX_HOME="$HOME/.codex"
  bootstrap
  expect_rc 0 "bootstrap with CODEX_HOME=~/.codex"
  assert_codex_hook_entry
  jq -e '.hooks.PreToolUse[0].hooks[0].command == "~/.codex/hooks/strip-attribution"' "$HOME/.codex/hooks.json" >/dev/null \
    || fail "hooks.json does not use the ~ spelling for the default location"
}

# bin/ws is installed as a copy in ~/.local/bin whether or not Codex is present
case_ws_install() {
  local ws saved_path b
  new_sandbox
  export SHELL=/bin/bash
  [ -x "$REPO/bin/ws" ] || fail "test setup: $REPO/bin/ws is missing or not executable"
  saved_path=$PATH
  ws="$HOME/.local/bin/ws"

  write_private_list
  echo "-- a fresh bootstrap installs a regular executable copy and warns that the directory is not on PATH"
  bootstrap
  expect_rc 0 "first bootstrap run"
  assert_installed "$(rc_for bash)"
  assert_copy_of "$ws" "$REPO/bin/ws" 755
  [ -x "$ws" ] || fail "$ws is not executable"
  run "$ws" --version
  expect_rc 0 "installed ws --version"
  expect_out "ws " "installed ws --version"
  bootstrap
  expect_out "$HOME/.local/bin is not on PATH" "bootstrap with ~/.local/bin off PATH"

  echo "-- a directory that only starts with the same name is not the directory"
  PATH="$HOME/.local/binx:$PATH"
  bootstrap
  PATH=$saved_path
  expect_rc 0 "bootstrap with ~/.local/binx on PATH"
  expect_out "$HOME/.local/bin is not on PATH" "bootstrap with ~/.local/binx on PATH"

  echo "-- with the directory on PATH there is no warning, and a rerun changes nothing"
  PATH="$HOME/.local/bin:$PATH"
  assert_rerun_is_noop
  if grep -F 'is not on PATH' "$OUT" >/dev/null; then fail "bootstrap warned although ~/.local/bin is on PATH"; fi
  doctor --skip-tools
  expect_rc 0 "doctor --skip-tools"
  expect_out "  ok    ws" "doctor --skip-tools"
  if grep -E '^  (warn  .*ws|FAIL)' "$OUT" >/dev/null; then fail "doctor --skip-tools printed a ws warning or a failure on a clean install"; fi
  doctor
  expect_out "  ok    ws on PATH is $ws" "doctor with ~/.local/bin on PATH"
  PATH=$saved_path
  doctor
  expect_out "FAIL  ws is not on PATH; add ~/.local/bin to PATH" "doctor with ~/.local/bin off PATH"
  doctor --skip-tools
  expect_rc 0 "doctor --skip-tools with ~/.local/bin off PATH"

  echo "-- a regular file already at the path is backed up and replaced"
  reset_home
  mkdir -p "$HOME/.local/bin"
  printf 'my own ws\n' > "$ws"
  printf 'my own ws\n' > "$SB/old-ws"
  bootstrap
  expect_rc 0 "bootstrap over a regular file"
  expect_out "backed up $ws" "bootstrap over a regular file"
  assert_copy_of "$ws" "$REPO/bin/ws" 755
  assert_backed_up "$HOME/.claude/agentic-backups/*/home/.local/bin/ws*" "$SB/old-ws" "the regular file"

  echo "-- a symlink already at the path is backed up and replaced, and its target is not written through"
  reset_home
  mkdir -p "$HOME/.local/bin"
  printf 'elsewhere\n' > "$SB/elsewhere"
  ln -s "$SB/elsewhere" "$ws"
  bootstrap
  expect_rc 0 "bootstrap over a symlink"
  assert_copy_of "$ws" "$REPO/bin/ws" 755
  [ "$(cat "$SB/elsewhere")" = elsewhere ] || fail "bootstrap wrote through the symlink"
  b=$(backup_matching "$HOME/.claude/agentic-backups/*/home/.local/bin/ws*")
  [ -L "$b" ] && [ "$(readlink "$b")" = "$SB/elsewhere" ] || fail "the symlink was not backed up as a symlink"

  echo "-- a symlink into the repo is refused and the checkout is left alone"
  reset_home
  make_copy
  mkdir -p "$HOME/.local/bin"
  ln -s "$COPY/skills/review" "$ws"
  snapshot_copy
  bootstrap_at "$COPY"
  [ "$RC" -ne 0 ] || fail "bootstrap over a symlink into the repo exited 0"
  expect_out "it is a symlink into the repo" "bootstrap over a symlink into the repo"
  assert_copy_unchanged "bootstrap over a symlink into the repo"

  echo "-- an edit to bin/ws is not live until bootstrap runs again"
  reset_home
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap from the copy"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor baseline"
  cp "$ws" "$SB/ws-before"
  printf '# edited\n' >> "$COPY/bin/ws"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor after editing bin/ws"
  expect_out "FAIL  ws differs from $COPY/bin/ws" "doctor after editing bin/ws"
  cmp -s "$ws" "$SB/ws-before" || fail "the installed ws changed without a bootstrap"
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap after editing bin/ws"
  expect_out "installed $ws" "bootstrap after editing bin/ws"
  assert_copy_of "$ws" "$COPY/bin/ws" 755
  assert_backed_up "$HOME/.claude/agentic-backups/*/home/.local/bin/ws*" "$SB/ws-before" "the previous ws"
  doctor_at "$COPY" --skip-tools
  expect_rc 0 "doctor after bootstrap"

  echo "-- doctor fails on a link, a lost exec bit, and a missing or non-executable source"
  rm "$ws"
  ln -s "$COPY/bin/ws" "$ws"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with ws as a link"
  expect_out "ws is a link, expected a copy of $COPY/bin/ws" "doctor with ws as a link"
  rm "$ws"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with ws missing"
  expect_out "ws is missing: $ws" "doctor with ws missing"
  echo "-- with the copy missing and ~/.local/bin on PATH, doctor gives no PATH advice"
  PATH="$HOME/.local/bin:$PATH"
  doctor_at "$COPY"
  PATH=$saved_path
  expect_rc 1 "doctor with ws missing and ~/.local/bin on PATH"
  expect_out "ws is missing: $ws" "doctor with ws missing and ~/.local/bin on PATH"
  if grep -F 'ws is not on PATH' "$OUT" >/dev/null; then fail "doctor gave PATH advice for a missing ws copy"; fi
  bootstrap_at "$COPY"
  chmod 644 "$ws"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with ws not executable"
  expect_out "$ws is not executable" "doctor with ws not executable"
  bootstrap_at "$COPY"
  expect_out "made $ws executable" "bootstrap with ws not executable"
  chmod 644 "$COPY/bin/ws"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with a non-executable bin/ws"
  expect_out "$COPY/bin/ws is missing or not executable" "doctor with a non-executable bin/ws"
  rm "$COPY/bin/ws"
  doctor_at "$COPY" --skip-tools
  expect_rc 1 "doctor with no bin/ws"
  expect_out "$COPY/bin/ws is missing or not executable" "doctor with no bin/ws"

  echo "-- a checkout without bin/ws installs nothing and does not warn about PATH"
  reset_home
  bootstrap_at "$COPY"
  expect_rc 0 "bootstrap without bin/ws"
  [ ! -e "$ws" ] && [ ! -L "$ws" ] || fail "bootstrap created $ws without a bin/ws"
  if grep -F 'is not on PATH' "$OUT" >/dev/null; then fail "bootstrap warned about PATH without a bin/ws"; fi

  echo "-- --no-codex still installs ws, and touches nothing of Codex's"
  reset_home
  write_stub_codex
  bootstrap_args_at "$REPO" --no-brew --skip-claude-install --no-codex
  expect_rc 0 "bootstrap --no-codex"
  assert_copy_of "$ws" "$REPO/bin/ws" 755
  [ ! -e "$HOME/.codex" ] || fail "--no-codex created ~/.codex"
  export AGENTIC_CODEX=
  doctor --skip-tools
  expect_rc 0 "doctor --skip-tools after --no-codex"
  expect_out "  ok    ws" "doctor --skip-tools after --no-codex"

  echo "-- Codex installed: ws is installed beside the Codex copies, and a rerun changes nothing"
  require_toml_python || return 0
  reset_home
  write_stub_codex
  bootstrap
  expect_rc 0 "bootstrap with codex"
  assert_copy_of "$ws" "$REPO/bin/ws" 755
  assert_codex_links
  PATH="$HOME/.local/bin:$PATH"
  assert_rerun_is_noop
  doctor --skip-tools
  expect_rc 0 "doctor --skip-tools with codex"
  expect_out "  ok    ws" "doctor --skip-tools with codex"
  PATH=$saved_path
}

# ---- the private-text-guard hook ----

# assert_guard_hook <settings> <command>: PreToolUse runs the command exactly once, for Bash
assert_guard_hook() {
  jq -e --arg c "$2" '[.hooks.PreToolUse[]? | select(.matcher == "Bash") | .hooks[]?
      | select(.command == $c and .type == "command" and .timeout == 30)] | length == 1' "$1" >/dev/null \
    || fail "$1 does not run $2 exactly once under PreToolUse"
}

# guard_run <command line> <tool command>: the hook as settings.json spells it, run by a shell
guard_run() {
  jq -n --arg c "$2" --arg d "$SB" '{tool_name: "Bash", tool_input: {command: $c}, cwd: $d}' > "$SB/hook.json"
  run sh -c "$1 < \"\$1\"" sh "$SB/hook.json"
}

case_private_text_guard() {
  local hook list s bad entry=private.person@example.com
  # shellcheck disable=SC2088  # the literal ~ is what settings.json holds
  local cmd='~/.claude/hooks/private-text-guard'
  new_sandbox
  export SHELL=/bin/bash
  hook="$HOME/.claude/hooks/private-text-guard"
  list="$HOME/.config/agentic-workflows/private-text"
  s="$HOME/.claude/settings.json"

  echo "-- a fresh install copies the hook, registers it and says where the list goes"
  bootstrap
  expect_rc 0 "first bootstrap run"
  assert_copy_of "$hook" "$REPO/claude/hooks/private-text-guard" 755
  assert_guard_hook "$s" "$cmd"
  expect_out "private-text-guard is idle until you create $list" "first bootstrap run"
  [ ! -e "$HOME/.config/agentic-workflows" ] || fail "bootstrap created the private list or its directory"
  assert_rerun_is_noop
  doctor --skip-tools
  expect_rc 0 "doctor without a list"
  expect_out "  ok    private-text-guard" "doctor without a list"
  expect_out "  ok    settings.json runs private-text-guard" "doctor without a list"
  expect_out "  warn  no private-text list" "doctor without a list"

  echo "-- with a list the installed hook refuses, and doctor is quiet and prints no entry"
  write_private_list
  bootstrap
  expect_rc 0 "bootstrap with a list"
  if grep -F 'private-text-guard is idle' "$OUT" >/dev/null; then fail "bootstrap hinted although the list exists"; fi
  guard_run "$cmd" "gh pr create --body $entry"
  expect_rc 0 "the hook on a private command"
  expect_out '"permissionDecision": "deny"' "the hook on a private command"
  if grep -F "$entry" "$OUT" >/dev/null; then fail "the hook printed the entry"; fi
  guard_run "$cmd" "gh pr create --body plain"
  expect_rc 0 "the hook on a clean command"
  [ ! -s "$OUT" ] || fail "the hook printed something for a clean command"
  doctor --skip-tools
  expect_rc 0 "doctor with a list"
  expect_out "  ok    private-text list has entries" "doctor with a list"
  if grep -E '^  (warn|FAIL).*private' "$OUT" >/dev/null; then fail "doctor complained about a good install"; fi

  echo "-- doctor fails on a list that group or others can read"
  for bad in 640 604 644; do
    chmod "$bad" "$list"
    doctor --skip-tools
    expect_rc 1 "doctor with a list of mode $bad"
    expect_out "  FAIL  $list is readable by group or others" "doctor with a list of mode $bad"
    if grep -F "$entry" "$OUT" >/dev/null; then fail "doctor printed an entry"; fi
  done
  chmod 600 "$list"
  printf '# only a comment\n\n' > "$list"
  doctor --skip-tools
  expect_rc 0 "doctor with an empty list"
  expect_out "$list has no entries" "doctor with an empty list"

  echo "-- doctor fails on a changed, linked, missing or non-executable copy, and bootstrap repairs it"
  printf '# edited\n' >> "$hook"
  doctor --skip-tools
  expect_rc 1 "doctor with an edited hook"
  expect_out "private-text-guard differs from" "doctor with an edited hook"
  rm "$hook"
  ln -s "$REPO/claude/hooks/private-text-guard" "$hook"
  doctor --skip-tools
  expect_rc 1 "doctor with a linked hook"
  expect_out "private-text-guard is a link" "doctor with a linked hook"
  rm "$hook"
  doctor --skip-tools
  expect_rc 1 "doctor with no hook"
  expect_out "private-text-guard is missing: $hook" "doctor with no hook"
  bootstrap
  chmod 644 "$hook"
  doctor --skip-tools
  expect_rc 1 "doctor with a non-executable hook"
  expect_out "$hook is not executable" "doctor with a non-executable hook"
  bootstrap
  expect_out "made $hook executable" "bootstrap with a non-executable hook"

  echo "-- doctor fails when the installed hook cannot start, and prints no entry"
  cp "$hook" "$SB/hook.good"
  printf '#!/nonexistent/python3 -I\n' > "$hook"
  doctor --skip-tools
  expect_rc 1 "doctor with a hook whose interpreter is missing"
  expect_out "$hook does not start cleanly (can /usr/bin/python3 run?)" "doctor with a hook whose interpreter is missing"
  expect_out "Claude Code runs commands unchecked when the hook cannot start" "doctor with a hook whose interpreter is missing"
  if grep -F "$entry" "$OUT" >/dev/null; then fail "doctor printed an entry"; fi
  printf '#!/bin/sh\necho noise\n' > "$hook"
  doctor --skip-tools
  expect_rc 1 "doctor with a hook that prints on a harmless command"
  expect_out "$hook does not start cleanly" "doctor with a hook that prints on a harmless command"
  cp "$SB/hook.good" "$hook"
  doctor --skip-tools
  expect_rc 0 "doctor with the hook back"
  expect_out "  ok    private-text-guard starts" "doctor with the hook back"

  echo "-- settings.json without the hook only warns"
  edit_settings 'del(.hooks)'
  doctor --skip-tools
  expect_rc 0 "doctor without the hook in settings"
  expect_out "  warn  $s does not run the private-text-guard hook" "doctor without the hook in settings"

  echo "-- existing hooks are kept, in order, and ours is added once"
  reset_home
  mkdir -p "$HOME/.claude"
  printf '%s\n' '{"hooks":{"PreToolUse":[{"matcher":"Write","hooks":[{"type":"command","command":"echo one"}]},{"matcher":"Bash","hooks":[{"type":"command","command":"echo two"},{"type":"command","command":"echo three"}]}],"SessionStart":[{"hooks":[{"type":"command","command":"echo start"}]}]}}' > "$s"
  cp "$s" "$SB/settings.orig"
  bootstrap
  expect_rc 0 "bootstrap over existing hooks"
  jq -e --slurpfile o "$SB/settings.orig" '
      .hooks.PreToolUse[0:2] == $o[0].hooks.PreToolUse and (.hooks.PreToolUse | length == 3)
      and .hooks.SessionStart == $o[0].hooks.SessionStart' "$s" >/dev/null || fail "existing hooks were changed or reordered"
  assert_guard_hook "$s" "$cmd"
  assert_backed_up "$HOME/.claude/agentic-backups/*/settings.json*" "$SB/settings.orig" "settings.json"
  assert_rerun_is_noop

  echo "-- the hook already there under an absolute path is not added again"
  reset_home
  mkdir -p "$HOME/.claude"
  printf '{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"%s"}]}]}}\n' "$hook" > "$s"
  bootstrap
  expect_rc 0 "bootstrap with the hook spelled with an absolute path"
  jq -e '.hooks.PreToolUse | length == 1' "$s" >/dev/null || fail "the hook was added a second time"

  echo "-- hooks of an unexpected shape stop bootstrap with nothing changed"
  for bad in '{"hooks":[]}' '{"hooks":"x"}' '{"hooks":false}' '{"hooks":{"PreToolUse":{}}}' \
    '{"hooks":{"PostToolUse":"x"}}' '{"hooks":{"PreToolUse":["x"]}}' '{"hooks":{"PreToolUse":[{"hooks":["x"]}]}}'; do
    echo "   $bad"
    reset_home
    mkdir -p "$HOME/.claude"
    printf '%s\n' "$bad" > "$s"
    snapshot "$HOME" > "$SB/home1"
    bootstrap
    expect_rc 1 "bootstrap with settings.json $bad"
    expect_out "Nothing was changed." "bootstrap with settings.json $bad"
    expect_out "hooks" "bootstrap with settings.json $bad"
    snapshot "$HOME" > "$SB/home2"
    diff -u "$SB/home1" "$SB/home2" || fail "bootstrap changed HOME although settings.json is $bad"
  done

  echo "-- another CLAUDE_DIR, one of them with a space: the command points into it and runs"
  for bad in "$SB/elsewhere/claude" "$SB/else where/claude"; do
    reset_home
    write_private_list
    export CLAUDE_DIR="$bad"
    bootstrap
    expect_rc 0 "bootstrap with CLAUDE_DIR=$bad"
    [ ! -e "$HOME/.claude" ] || fail "bootstrap created ~/.claude although CLAUDE_DIR is set"
    assert_copy_of "$bad/hooks/private-text-guard" "$REPO/claude/hooks/private-text-guard" 755
    case "$bad" in
      *' '*) s="'$bad'/hooks/private-text-guard" ;;
      *) s="$bad/hooks/private-text-guard" ;;
    esac
    assert_guard_hook "$bad/settings.json" "$s"
    guard_run "$s" "gh pr create --body $entry"
    expect_rc 0 "the hook under $bad"
    expect_out '"permissionDecision": "deny"' "the hook under $bad"
    assert_rerun_is_noop
    doctor --skip-tools
    expect_rc 0 "doctor with CLAUDE_DIR=$bad"
    expect_out "  ok    settings.json runs private-text-guard" "doctor with CLAUDE_DIR=$bad"
  done
  unset CLAUDE_DIR
}

[ "$#" -gt 0 ] || { echo "usage: setup-tests.sh <case>... | all" >&2; exit 2; }
if [ "$1" = all ]; then
  set -- fresh-bash fresh-zsh bin-bash migration rc-wiring doctor-links user-rules legacy-backups \
    repo-guards invalid-settings head-migration retired-git-asks nonexistent-dotdot repo-spellings hardlinks rc-safety \
    permission-shapes brew-bundle negative shell-source codex-fresh codex-existing-config \
    codex-config-conflict codex-config-invalid codex-no-python codex-githooks codex-doctor \
    codex-drift codex-guard codex-off codex-home codex-test-session ws-install private-text-guard
fi
for c in "$@"; do
  case "$c" in
    fresh-bash) (case_fresh bash) ;;
    fresh-zsh) (case_fresh zsh) ;;
    # /bin/bash is 3.2 on macOS runners and 5.x on ubuntu
    bin-bash) (BASH_UNDER_TEST=/bin/bash; case_fresh bash); (BASH_UNDER_TEST=/bin/bash; case_migration) ;;
    migration) (case_migration) ;;
    rc-wiring) (case_rc_wiring) ;;
    doctor-links) (case_doctor_links) ;;
    user-rules) (case_user_rules) ;;
    legacy-backups) (case_legacy_backups) ;;
    repo-guards) (case_repo_guards) ;;
    invalid-settings) (case_invalid_settings) ;;
    head-migration) (case_head_migration) ;;
    retired-git-asks) (case_retired_git_asks) ;;
    nonexistent-dotdot) (case_nonexistent_dotdot) ;;
    repo-spellings) (case_repo_spellings) ;;
    hardlinks) (case_hardlinks) ;;
    rc-safety) (case_rc_safety) ;;
    permission-shapes) (case_permission_shapes) ;;
    brew-bundle) (case_brew_bundle) ;;
    negative) (case_negative) ;;
    shell-source) (case_shell_source) ;;
    codex-fresh) (case_codex_fresh) ;;
    codex-existing-config) (case_codex_existing_config) ;;
    codex-config-conflict) (case_codex_config_conflict) ;;
    codex-config-invalid) (case_codex_config_invalid) ;;
    codex-no-python) (case_codex_no_python) ;;
    codex-githooks) (case_codex_githooks) ;;
    codex-doctor) (case_codex_doctor) ;;
    codex-drift) (case_codex_drift) ;;
    codex-guard) (case_codex_guard) ;;
    codex-off) (case_codex_off) ;;
    codex-home) (case_codex_home) ;;
    codex-test-session) (case_codex_test_session) ;;
    ws-install) (case_ws_install) ;;
    private-text-guard) (case_private_text_guard) ;;
    *) echo "unknown case: $c" >&2; exit 2 ;;
  esac
  echo "PASS $c"
done
