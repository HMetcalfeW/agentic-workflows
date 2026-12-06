#!/usr/bin/env bash
# Tests for the attribution safeguards: codex/git-hooks (dispatcher) and
# codex/hooks/strip-attribution (Codex PreToolUse hook).
# Everything runs in throwaway dirs. The global git config is never touched:
# the hooks path is passed with git -c, and HOME and the global config are redirected.
# bash 3.2 compatible. The hooks run under the same bash as this script.
set -u

here=$(cd "$(dirname "$0")" && pwd)
hooks_dir=$(cd "$here/../git-hooks" && pwd)
codex_hook=$(cd "$here/../hooks" && pwd)/strip-attribution

command -v jq >/dev/null 2>&1 || { echo "attribution-test: jq not found" >&2; exit 2; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# Run the dispatcher's "#!/usr/bin/env bash" under the bash running this test.
mkdir "$tmp/bin"
ln -s "$BASH" "$tmp/bin/bash"
PATH=$tmp/bin:$PATH
export PATH

mkdir "$tmp/home"
printf '[user]\n\tname = Test\n\temail = test@example.com\n[commit]\n\tgpgsign = false\n' >"$tmp/home/.gitconfig"
export HOME=$tmp/home GIT_CONFIG_GLOBAL=$tmp/home/.gitconfig GIT_CONFIG_NOSYSTEM=1
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE

pass=0
fail=0
ok() { pass=$((pass + 1)); }
bad() { echo "FAIL  $1"; fail=$((fail + 1)); }

check() { # LABEL COMMAND...
  local label=$1
  shift
  if "$@" >/dev/null 2>&1; then ok; else bad "$label"; fi
}

check_not() { # LABEL COMMAND...
  local label=$1
  shift
  if "$@" >/dev/null 2>&1; then bad "$label"; else ok; fi
}

eq() { # LABEL WANT GOT
  if [ "$2" = "$3" ]; then ok; else bad "$1: want=[$2] got=[$3]"; fi
}

CODEX_T='Co-authored-by: Codex <noreply@openai.com>'
CODEX_P='Generated with [Codex](https://openai.com/codex/).'

new_repo() { # NAME -> path in $repo
  repo=$tmp/$1
  git init -q "$repo"
  echo a >"$repo/a"
  git -C "$repo" add a
}

gcommit() { # extra git commit args; runs in $repo with the dispatcher as hooksPath
  git -C "$repo" -c "core.hooksPath=$hooks_dir" commit -q --cleanup=verbatim "$@" >/dev/null 2>&1
}

msg_of() { git -C "$repo" log -1 --format=%B --; }

# ---- git hooks ----

echo "git hooks"

# the hook names we link: client-side commit-path hooks plus the server-side ones, all
# symlinked relatively to _dispatch so a repo's own hook of that name keeps running
for h in applypatch-msg pre-applypatch post-applypatch pre-commit pre-merge-commit \
  prepare-commit-msg commit-msg post-commit post-rewrite pre-rebase post-checkout \
  post-merge pre-push pre-receive update post-receive post-update push-to-checkout \
  proc-receive; do
  eq "symlink $h" "_dispatch" "$(readlink "$hooks_dir/$h" 2>/dev/null)"
done
# hooks that fire on every ref update or index change are deliberately not linked
for h in reference-transaction post-index-change fsmonitor-watchman pre-auto-gc \
  sendemail-validate p4-changelist p4-prepare-changelist p4-post-changelist p4-pre-submit; do
  check_not "no symlink for $h" [ -e "$hooks_dir/$h" ]
done
eq "entries in git-hooks" "20" "$(find "$hooks_dir" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')"
check "_dispatch executable" [ -x "$hooks_dir/_dispatch" ]

# trailer and PR line removed, body otherwise intact
new_repo r1
printf 'feat: x\n\nbody line 1\n\n  indented line\nlast line\n\n%s\n%s\n' "$CODEX_T" "$CODEX_P" >"$tmp/m1"
gcommit -F "$tmp/m1" || bad "commit with trailer failed"
eq "trailer stripped" "$(printf 'feat: x\n\nbody line 1\n\n  indented line\nlast line')" "$(msg_of)"

# case and spacing variants
new_repo r2
printf 'fix: y\n\n  CO-AUTHORED-BY:   codex   <NoReply@OpenAI.com>  \n\tgenerated WITH [codex](https://openai.com/codex/)\n' >"$tmp/m2"
gcommit -F "$tmp/m2" || bad "commit with variant trailer failed"
eq "variants stripped" "$(printf 'fix: y')" "$(msg_of)"

# other trailers and a human co-author stay, in place
new_repo r3
printf 'feat: z\n\nbody\n\nSigned-off-by: Test <test@example.com>\nCo-authored-by: Jane Doe <jane@example.com>\n%s\n' "$CODEX_T" >"$tmp/m3"
gcommit -F "$tmp/m3" || bad "commit with mixed trailers failed"
eq "other trailers kept" "$(printf 'feat: z\n\nbody\n\nSigned-off-by: Test <test@example.com>\nCo-authored-by: Jane Doe <jane@example.com>')" "$(msg_of)"

# a message without the text is not touched, trailing blank lines included
printf 'subject\n\nbody  \n\n\n' >"$tmp/m4"
cp "$tmp/m4" "$tmp/m4.orig"
(cd "$tmp" && "$hooks_dir/commit-msg" "$tmp/m4") || bad "commit-msg exit on clean message"
if cmp -s "$tmp/m4" "$tmp/m4.orig"; then ok; else bad "clean message changed"; fi

# similar-looking lines stay
printf 'subject\n\nCo-authored-by: Codex Fan <fan@example.com>\nGenerated with [Codex](https://example.com).\nnote: Co-authored-by: Codex <noreply@openai.com> is mentioned\n' >"$tmp/m5"
cp "$tmp/m5" "$tmp/m5.orig"
"$hooks_dir/commit-msg" "$tmp/m5"
if cmp -s "$tmp/m5" "$tmp/m5.orig"; then ok; else bad "non-matching lines were removed"; fi

# prepare-commit-msg strips too, with extra args
printf 'subject\n\n%s\n' "$CODEX_T" >"$tmp/m6"
"$hooks_dir/prepare-commit-msg" "$tmp/m6" message
eq "prepare-commit-msg stripped" "subject" "$(cat "$tmp/m6")"

# a message that is only the trailer becomes empty
printf '%s\n' "$CODEX_T" >"$tmp/m7"
"$hooks_dir/commit-msg" "$tmp/m7"
check "trailer-only message emptied" [ ! -s "$tmp/m7" ]

# other hooks do not rewrite files
printf 'subject\n\n%s\n' "$CODEX_T" >"$tmp/m8"
cp "$tmp/m8" "$tmp/m8.orig"
"$hooks_dir/pre-commit" "$tmp/m8"
if cmp -s "$tmp/m8" "$tmp/m8.orig"; then ok; else bad "pre-commit touched its argument"; fi

# chaining: a failing local pre-commit blocks the commit
new_repo r9
printf '#!/bin/sh\necho ran >"%s/pc9"\nexit 1\n' "$tmp" >"$repo/.git/hooks/pre-commit"
chmod +x "$repo/.git/hooks/pre-commit"
check_not "failing pre-commit blocks" gcommit -m "blocked"
check "local pre-commit ran" [ -f "$tmp/pc9" ]
check_not "no commit after failing pre-commit" git -C "$repo" rev-parse -q --verify HEAD

# chaining: a passing local pre-commit runs and the commit goes through
new_repo r10
printf '#!/bin/sh\necho ran >"%s/pc10"\nexit 0\n' "$tmp" >"$repo/.git/hooks/pre-commit"
chmod +x "$repo/.git/hooks/pre-commit"
check "passing pre-commit lets commit through" gcommit -m "allowed"
check "local pre-commit (pass) ran" [ -f "$tmp/pc10" ]

# a non-executable local hook is ignored, like git does
new_repo r11
printf '#!/bin/sh\nexit 1\n' >"$repo/.git/hooks/pre-commit"
chmod -x "$repo/.git/hooks/pre-commit"
check "non-executable local hook ignored" gcommit -m "ok"

# chaining: the local commit-msg hook runs after stripping and sees the clean message
new_repo r12
# shellcheck disable=SC2016 # the hook body is written literally
printf '#!/bin/sh\ncp "$1" "%s/seen12"\nexit 0\n' "$tmp" >"$repo/.git/hooks/commit-msg"
chmod +x "$repo/.git/hooks/commit-msg"
printf 'feat: q\n\n%s\n' "$CODEX_T" >"$tmp/m12"
gcommit -F "$tmp/m12" || bad "commit with local commit-msg failed"
eq "local commit-msg saw stripped message" "feat: q" "$(cat "$tmp/seen12" 2>/dev/null)"

# a failing local commit-msg still blocks
new_repo r13
printf '#!/bin/sh\nexit 1\n' >"$repo/.git/hooks/commit-msg"
chmod +x "$repo/.git/hooks/commit-msg"
check_not "failing commit-msg blocks" gcommit -m "x"

# arguments, stdin and exit status pass through to the local pre-push
new_repo r14
cat >"$repo/.git/hooks/pre-push" <<EOF
#!/bin/sh
printf '%s\n' "\$@" >"$tmp/args14"
cat >"$tmp/stdin14"
exit 7
EOF
chmod +x "$repo/.git/hooks/pre-push"
(cd "$repo" && printf 'refs/heads/main abc refs/heads/main def\n' | "$hooks_dir/pre-push" origin "git@example.com:x/y.git")
eq "pre-push exit status" "7" "$?"
eq "pre-push args" "$(printf 'origin\ngit@example.com:x/y.git')" "$(cat "$tmp/args14" 2>/dev/null)"
eq "pre-push stdin" "refs/heads/main abc refs/heads/main def" "$(cat "$tmp/stdin14" 2>/dev/null)"

# arguments with spaces survive
cat >"$repo/.git/hooks/post-checkout" <<EOF
#!/bin/sh
printf '%s|' "\$@" >"$tmp/args15"
EOF
chmod +x "$repo/.git/hooks/post-checkout"
(cd "$repo" && "$hooks_dir/post-checkout" "a b" "" "c")
eq "args with spaces and empty" "a b||c|" "$(cat "$tmp/args15" 2>/dev/null)"

# a linked worktree finds the hook in the shared git dir
new_repo r16
printf '#!/bin/sh\necho ran >"%s/pc16"\nexit 0\n' "$tmp" >"$repo/.git/hooks/pre-commit"
chmod +x "$repo/.git/hooks/pre-commit"
gcommit -m "base" || bad "base commit failed"
git -C "$repo" worktree add -q "$tmp/wt16" -b wt16 >/dev/null 2>&1
echo b >"$tmp/wt16/b"
git -C "$tmp/wt16" add b
rm -f "$tmp/pc16"
git -C "$tmp/wt16" -c "core.hooksPath=$hooks_dir" commit -q -m "in worktree" >/dev/null 2>&1 || bad "worktree commit failed"
check "worktree ran shared pre-commit" [ -f "$tmp/pc16" ]

# outside a repo: no error, and stripping still works
mkdir "$tmp/norepo"
(cd "$tmp/norepo" && "$hooks_dir/pre-commit")
eq "pre-commit outside repo" "0" "$?"
printf 'subject\n\n%s\n' "$CODEX_T" >"$tmp/m17"
(cd "$tmp/norepo" && "$hooks_dir/commit-msg" "$tmp/m17")
eq "commit-msg outside repo exit" "0" "$?"
eq "commit-msg outside repo stripped" "subject" "$(cat "$tmp/m17")"

# missing, unreadable or absent message-file argument
(cd "$tmp/norepo" && "$hooks_dir/commit-msg" "$tmp/does-not-exist")
eq "commit-msg missing file" "0" "$?"
(cd "$tmp/norepo" && "$hooks_dir/commit-msg")
eq "commit-msg no args" "0" "$?"

# the dispatcher run directly does nothing
(cd "$tmp/norepo" && "$hooks_dir/_dispatch")
eq "_dispatch direct" "0" "$?"

# a bare repo's own server-side hooks still run, with their arguments and stdin
bare=$tmp/bare.git
git init -q --bare "$bare"
cat >"$bare/hooks/pre-receive" <<EOF
#!/bin/sh
cat >"$tmp/prerecv"
exit 0
EOF
cat >"$bare/hooks/update" <<EOF
#!/bin/sh
printf '%s\n' "\$1" >>"$tmp/update-refs"
exit 0
EOF
cat >"$bare/hooks/post-receive" <<EOF
#!/bin/sh
echo ran >"$tmp/postrecv"
EOF
chmod +x "$bare/hooks/pre-receive" "$bare/hooks/update" "$bare/hooks/post-receive"
new_repo r18
gcommit -m "to push" || bad "commit before push failed"
git -C "$repo" -c "core.hooksPath=$hooks_dir" push -q "$bare" HEAD:refs/heads/main >/dev/null 2>&1 || bad "push to the bare repo failed"
check "bare pre-receive ran with stdin" grep -q refs/heads/main "$tmp/prerecv"
eq "bare update hook arg" "refs/heads/main" "$(cat "$tmp/update-refs" 2>/dev/null)"
check "bare post-receive ran" [ -f "$tmp/postrecv" ]
# a failing server-side hook still rejects the push
printf '#!/bin/sh\nexit 1\n' >"$bare/hooks/pre-receive"
echo c >"$repo/c"
git -C "$repo" add c
gcommit -m "second" || bad "second commit failed"
check_not "failing pre-receive rejects the push" git -C "$repo" -c "core.hooksPath=$hooks_dir" push -q "$bare" HEAD:refs/heads/main

# ---- Codex hook ----

echo "codex hook"

run_hook() { printf '%s' "$1" | "$codex_hook"; }
mkjson() { # COMMAND [TOOL_NAME]
  jq -cn --arg c "$1" --arg t "${2:-Bash}" '{session_id:"s",hook_event_name:"PreToolUse",tool_name:$t,tool_input:{command:$c,workdir:"/work"}}'
}
newcmd() { printf '%s' "$1" | jq -r '.hookSpecificOutput.updatedInput.command // empty'; }
no_output() { # LABEL INPUT
  local out rc
  out=$(run_hook "$2")
  rc=$?
  eq "$1 exit" "0" "$rc"
  eq "$1 output" "" "$out"
}

# plain commit with -m and a separate -m trailer
out=$(run_hook "$(mkjson "git commit -m \"feat: x\" -m \"$CODEX_T\"")")
eq "plain commit" 'git commit -m "feat: x"' "$(newcmd "$out")"
eq "decision" "allow" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision')"
eq "event name" "PreToolUse" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.hookEventName')"
eq "other tool_input fields kept" "/work" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.updatedInput.workdir')"

# The rewrite must stay a pure input rewrite: the hook may not decide approval on its own.
# Codex (rust-v0.174.0) treats "allow" as permission to apply updatedInput only and still
# runs execpolicy on the rewritten command; "ask" is unsupported and "allow" without
# updatedInput is an error. Pin the exact output shape so nothing else creeps in.
eq "output keys" "hookEventName,permissionDecision,updatedInput" \
  "$(printf '%s' "$out" | jq -r '.hookSpecificOutput | keys_unsorted | join(",")')"
eq "top-level keys" "hookSpecificOutput" "$(printf '%s' "$out" | jq -r 'keys | join(",")')"
eq "updatedInput has command" "string" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.updatedInput.command | type')"

# trailer inside one multi-line -m string
out=$(run_hook "$(mkjson "$(printf 'git commit -m "feat: x\n\nbody\n\n%s"' "$CODEX_T")")")
cmd=$(newcmd "$out")
case $cmd in *Codex* | *noreply*) bad "multi-line -m still has trailer: $cmd" ;; *) ok ;; esac
case $cmd in *body*) ok ;; *) bad "multi-line -m lost the body: $cmd" ;; esac

# heredoc
hd=$(printf "git commit -F - <<'EOF'\nfeat: x\n\nbody\n\n%s\nEOF" "$CODEX_T")
out=$(run_hook "$(mkjson "$hd")")
eq "heredoc commit" "$(printf "git commit -F - <<'EOF'\nfeat: x\n\nbody\n\nEOF")" "$(newcmd "$out")"

# --trailer argument
out=$(run_hook "$(mkjson "git commit -m x --trailer \"$CODEX_T\"")")
eq "--trailer" "git commit -m x" "$(newcmd "$out")"

# human co-author stays when the Codex one goes
hc="git commit -m x -m \"Co-authored-by: Jane Doe <jane@example.com>\" -m \"$CODEX_T\""
out=$(run_hook "$(mkjson "$hc")")
eq "human co-author kept" 'git commit -m x -m "Co-authored-by: Jane Doe <jane@example.com>"' "$(newcmd "$out")"

# git with global options, case variant
out=$(run_hook "$(mkjson "git -C /r commit -m x -m 'co-authored-by: CODEX <noreply@openai.com>'")")
eq "git -C and case" "git -C /r commit -m x" "$(newcmd "$out")"

# gh pr create --body with the PR line
out=$(run_hook "$(mkjson "$(printf 'gh pr create --title t --body "Summary\n\n%s"' "$CODEX_P")")")
eq "gh pr create --body" "$(printf 'gh pr create --title t --body "Summary\n"')" "$(newcmd "$out")"

# gh pr create with the body in a heredoc
out=$(run_hook "$(mkjson "$(printf "gh pr create --title t --body-file - <<'EOF'\nSummary\n\n%s\nEOF" "$CODEX_P")")")
eq "gh pr create heredoc" "$(printf "gh pr create --title t --body-file - <<'EOF'\nSummary\n\nEOF")" "$(newcmd "$out")"

# gh pr edit and comment
out=$(run_hook "$(mkjson "gh pr edit 3 --body \"$CODEX_P\"")")
eq "gh pr edit whole arg" "gh pr edit 3" "$(newcmd "$out")"
out=$(run_hook "$(mkjson "gh pr comment 3 --body \"thanks $CODEX_P\"")")
case $(newcmd "$out") in *Codex*) bad "gh pr comment still has line" ;; *) ok ;; esac

# message inside a command substitution with a heredoc, the usual shape of a commit command
out=$(run_hook "$(mkjson "$(printf "git commit -m \"\$(cat <<'EOF'\nfeat: x\n\nbody\n\n%s\nEOF\n)\"" "$CODEX_T")")")
eq "heredoc inside -m" "$(printf "git commit -m \"\$(cat <<'EOF'\nfeat: x\n\nbody\n\nEOF\n)\"")" "$(newcmd "$out")"

# -m inside a flag cluster, a chain of commands, redirects, other global options
out=$(run_hook "$(mkjson "$(printf 'cd /r && git add -A && git commit -am "fix: z\n\n%s" 2>&1 | tail -3' "$CODEX_T")")")
eq "chain and cluster" "$(printf 'cd /r && git add -A && git commit -am "fix: z\n" 2>&1 | tail -3')" "$(newcmd "$out")"
out=$(run_hook "$(mkjson "git --no-pager -c user.name=x commit -m s -m '$CODEX_T'")")
eq "global options" "git --no-pager -c user.name=x commit -m s" "$(newcmd "$out")"

# a heredoc that writes a file is not touched, even when the commit comes after it
hd=$(printf "cat > /tmp/m.txt <<'EOF'\nsubject\n\n%s\nEOF\ngit commit -F /tmp/m.txt" "$CODEX_T")
no_output "heredoc that writes a file" "$(mkjson "$hd")"
hd=$(printf "cat <<'EOF' > notes.md\nx\n%s\nEOF" "$CODEX_T")
no_output "heredoc to a redirect" "$(mkjson "$hd")"
hd=$(printf "tee msg.txt <<'EOF'\nx\n%s\nEOF\ngit commit -F msg.txt" "$CODEX_T")
no_output "tee heredoc then commit" "$(mkjson "$hd")"
# the same text in a heredoc that does feed git commit is rewritten, and only that one
hd=$(printf "cat > f <<'EOF'\nkeep\n%s\nEOF\ngit commit -F - <<'EOF'\nsubj\n%s\nEOF" "$CODEX_T" "$CODEX_T")
out=$(run_hook "$(mkjson "$hd")")
eq "only the feeding heredoc" "$(printf "cat > f <<'EOF'\nkeep\n%s\nEOF\ngit commit -F - <<'EOF'\nsubj\nEOF" "$CODEX_T")" "$(newcmd "$out")"
# a pipeline into git commit counts as feeding it
hd=$(printf "cat <<'EOF' | git commit -F -\nsubj\n\n%s\nEOF" "$CODEX_T")
out=$(run_hook "$(mkjson "$hd")")
eq "pipeline into commit" "$(printf "cat <<'EOF' | git commit -F -\nsubj\n\nEOF")" "$(newcmd "$out")"

# a commit whose only message is the trailer must not become a bare git commit
no_output "trailer-only -m" "$(mkjson "git commit -m \"$CODEX_T\"")"
no_output "trailer-only --message=" "$(mkjson "git commit --message=\"$CODEX_T\"")"
no_output "trailer-only in a cluster" "$(mkjson "git commit -am '$CODEX_T'")"
no_output "trailer-only --amend" "$(mkjson "git commit --amend -m \"$CODEX_T\"")"
no_output "trailer-only in the last commit of a chain" "$(mkjson "git commit -m ok && git commit -m \"$CODEX_T\"")"
# with another message source the trailer argument can go
out=$(run_hook "$(mkjson "git commit -m \"$CODEX_T\" -F msg.txt")")
eq "trailer -m plus -F" "git commit -F msg.txt" "$(newcmd "$out")"

# text outside the message arguments is left alone
no_output "echo after a commit" "$(mkjson "git commit -m ok && echo '$CODEX_T'")"
no_output "trailer in a non-message argument" "$(mkjson "git commit -m ok --author \"$CODEX_T\"")"
no_output "gh pr view with the line in a path" "$(mkjson "gh pr view 1 --jq '$CODEX_P'")"
no_output "unterminated quote" "$(mkjson "git commit -m 'oops $CODEX_T")"
no_output "unterminated heredoc" "$(mkjson "$(printf "git commit -F - <<'EOF'\nx\n%s\n" "$CODEX_T")")"
out=$(run_hook "$(mkjson "echo '$CODEX_T'; git commit -m \"a\" -m \"$CODEX_T\"")")
eq "unrelated echo kept, commit rewritten" "echo '$CODEX_T'; git commit -m \"a\"" "$(newcmd "$out")"

# no output, exit 0
no_output "plain commit without trailer" "$(mkjson 'git commit -m "feat: x"')"
no_output "unrelated command" "$(mkjson 'ls -la')"
no_output "search for the text" "$(mkjson "rg 'Co-authored-by: Codex <noreply@openai.com>' .")"
no_output "grep for the trailer" "$(mkjson "grep 'Co-authored-by: Codex <noreply@openai.com>' file.txt")"
no_output "git log --grep for the trailer" "$(mkjson "git log --grep='Co-authored-by: Codex <noreply@openai.com>'")"
no_output "cat file with the PR line" "$(mkjson "printf '%s\n' '$CODEX_P' >notes.md")"
no_output "gh issue create with the PR line" "$(mkjson "gh issue create --body \"$CODEX_P\"")"
no_output "echo of the text" "$(mkjson "echo '$CODEX_T'")"
no_output "gh pr view" "$(mkjson 'gh pr view 3')"
no_output "other tool" "$(mkjson "git commit -m '$CODEX_T'" apply_patch)"
no_output "no command field" '{"tool_name":"Bash","tool_input":{}}'
no_output "command not a string" '{"tool_name":"Bash","tool_input":{"command":["git","commit"]}}'
no_output "malformed json" 'not json {'
no_output "truncated json" '{"tool_name":"Bash","tool_input":{"command":"git commi'
no_output "empty input" ''

# no jq on PATH: exit 0 quietly
out=$(printf '%s' "$(mkjson "git commit -m \"$CODEX_T\"")" | PATH=/nonexistent "$BASH" "$codex_hook" 2>&1)
eq "no jq" "" "$out"

echo "attribution-test: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
