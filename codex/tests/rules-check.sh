#!/usr/bin/env bash
# Asserts the decision codex execpolicy gives for each command in codex/rules/agentic.rules.
# Usage: rules-check.sh [rules-file]
set -u

here=$(cd "$(dirname "$0")" && pwd)
rules=${1:-$here/../rules/agentic.rules}

command -v codex >/dev/null 2>&1 || { echo "rules-check: codex not found on PATH" >&2; exit 2; }
command -v jq >/dev/null 2>&1 || { echo "rules-check: jq not found on PATH" >&2; exit 2; }
[ -f "$rules" ] || { echo "rules-check: no rules file $rules" >&2; exit 2; }

pass=0
fail=0

# check EXPECTED WORD...   EXPECTED is allow, prompt, forbidden or none (no rule matched).
check() {
  local want=$1 got out
  shift
  if ! out=$(codex execpolicy check --rules "$rules" -- "$@" 2>&1); then
    echo "FAIL  $*  (codex error: $out)"
    fail=$((fail + 1))
    return
  fi
  got=$(printf '%s' "$out" | jq -r '.decision // "none"')
  if [ "$got" = "$want" ]; then
    pass=$((pass + 1))
  else
    echo "FAIL  $*  want=$want got=$got"
    fail=$((fail + 1))
  fi
}

# allow: only commands that are harmless with any flags, since allow runs unsandboxed
check allow git status
check allow git status -sb
check allow git add .
check allow git add src/main.go
check allow git branch --list
check allow git branch --show-current
check allow git worktree list
check allow ls -la
check allow ls
check allow gh pr view 12
check allow gh pr list --state open
check allow gh pr diff 12
check allow gh pr checks 12
check allow gh issue view 3
check allow ws list
check allow ws claim alpha --as codex-a

# prompt
check prompt git commit -m msg
check prompt git push origin main
check prompt git push -u origin feature
check prompt git reset --hard HEAD
check prompt git clean -fd
check prompt git tag v1.0.0
check prompt git branch -D old
check prompt git branch --delete old
check prompt git add -p
check prompt git add -i
check prompt git add --edit
check prompt gh pr create --title x
check prompt gh pr edit 4
check prompt gh pr merge 4
check prompt go test -trace t.out ./...
check prompt go vet -fix ./...

# forbidden
check forbidden git push --force
check forbidden git push -f
check forbidden git push --force-with-lease
check forbidden git push origin --force
check forbidden git push origin -f
check forbidden git push upstream --force-with-lease
check forbidden rm -rf /
check forbidden rm -rf '~'
check forbidden rm -fr /
check forbidden fd -x rm
check forbidden rg --pre cat foo
check forbidden tree -o out.txt
check forbidden jq -f prog.jq data.json
check forbidden go test -exec ssh ./...
check forbidden go test -c

# no rule: falls through to Codex's default handling (sandbox plus the approval policy).
# Dropped from allow because a prefix rule cannot exclude their dangerous flags.
check none git diff HEAD~1
check none git log --oneline -n 5
check none git show HEAD
check none rg TODO src
check none fd -e go
check none tree -L 2
check none jq . package.json
check none go test ./...
check none go vet ./...
check none make test
check none make lint
check none git branch -a
check none git branch -v
check none git branch -v -D old
check none cat README.md
check none make build
check none make
check none git branch newname
check none git checkout main
check none git restore file.go
check none git rebase main
check none git merge main
check none git branch -d old
check none git worktree remove ../wt
check none git worktree prune
check none git -C repo push --force
check none rm -rf build
check none go build ./...
check none gh pr comment 1

# documented gaps: these slip through prefix matching, pinned so a change is noticed
check prompt git push origin main --force
check none git diff --output=x
check none git branch -d -f old
check none rg foo --pre cat
check none fd -e go -x rm
check allow git add file.go -p
check allow git add . --patch
check allow git status --porcelain=v2

echo "rules-check: $pass passed, $fail failed ($((pass + fail)) cases)"
[ "$fail" -eq 0 ]
