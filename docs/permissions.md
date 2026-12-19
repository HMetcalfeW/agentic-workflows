# Permission policy

`claude/settings.json` is an allowlist built from textual glob patterns. Each pattern matches the
whole command string. It is not a sandbox. Anything not listed asks. The rules were checked
against a model of the documented glob semantics. They have not been tested against a live Claude
Code instance. For real isolation, turn on Claude Code's sandbox.

## What it does

Allow: mostly read-only commands, and two read-tier hub tools.

- `git status`, `diff`, `log`, `show`, the listing forms of `git branch`, `git worktree list`
- `ls`, `rg`, `fd`, `tree`, `jq`
- `gh pr view`, `list`, `diff`, `checks`, and `gh issue view`
- `git add`
- `ws`, the work-queue command, with any arguments (see [The `ws` command](#the-ws-command))
- `mcp__hub__discover_tools` and `mcp__hub__call_read`, the read tier of the mcp-hub MCP server
  (see [The hub tools](#the-hub-tools))
- `go test` and `go vet`, with arguments
- `make test` and `make lint`, with no arguments only, because arguments can override variables and
  run commands

Ask:

- `git commit`, and any push that is not denied
- `git reset`, `clean`, `tag` and `branch -D`
- `go test` with profile, trace or outputdir flags, and `go vet -fix`

`git checkout`, `restore`, `rebase`, `merge`, `branch -d`, `worktree remove` and `worktree prune` no
longer ask. They are not in the allow list either, so in default mode they still prompt, and under
auto mode the classifier decides. They are listed in `claude/retired-permissions.json`, so
`./bootstrap.sh` removes them from the `ask` list of an existing `~/.claude/settings.json`.

Deny:

- Force-push: `git push --force*` (which includes `--force-with-lease`), `-f`, `-uf` and `+ref`
  forms.
- `rm -rf /`, `rm -rf ~` and `rm -rf ~/...`. `rm -rf /*`, `rm -rf $HOME` and absolute home paths are
  not denied, so they ask.
- `fd` exec flags (`-x`, `-X`, `--exec`, `--exec-batch`, with or without `=`), `rg --pre` and
  `--hostname-bin`, `tree -o` and `-H`, `git diff`/`log`/`show` with `--output` or `--ext-diff`.
- `jq` with `env`, `ENV`, `--rawfile`, `--slurpfile`, `--argfile`, `-f` or `--from-file`.
- `go test` with `-exec`, `-toolexec`, `-overlay`, `-c` or `-o`. `go vet` with `-vettool`,
  `-toolexec` or `-overlay`. Both with `-ldflags`, `-gccgoflags`, `-compiler`, `-asmflags` or
  `-gcflags`.
- `git add --pathspec-from-file`, `git add` with `-e`, `-p`, `-i` or their long forms (they open an
  editor or prompt), `tree --fromfile`, and `gh ... --jq`/`-q` expressions that mention `env` or
  `ENV`.
- Any Bash command that names `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.config/gh` or a `.env` path, and
  the Read tool on `.env`, `~/.ssh`, `~/.aws/credentials`, `~/.gnupg` and `~/.config/gh`.

`fd` and `tree` stay allowed on purpose. Agents use them constantly, and the denies above cover the
flags that run commands or write files. The limits below list what those denies miss.

## The `ws` command

`claude/settings.json` allows `Bash(ws)` and `Bash(ws *)`, and `codex/rules/agentic.rules` has a
`ws` prefix rule, so sessions can run the work-queue command from the `workstream` skill without a
prompt. That is acceptable with any arguments because `ws` bounds itself: it writes only inside its
queue directory (plus one line in `<git common dir>/info/exclude` when `ws init` finds the queue
from the repo), and refuses to write when the queue's folders or the files it writes are symlinks,
so a symlink planted in a repo's queue cannot redirect its writes. That refusal covers what is
inside the queue; the queue path itself is resolved first, so a symlinked queue folder is followed
to its target, which must itself be named `.workstreams`.
No flag makes it read a file, and the only programs it runs are `git`, `ps` and `lsof`. It is a copy installed by `bootstrap.sh`, so
an edit in the clone does not change what runs unprompted until you bootstrap again. In Codex an
allowed command runs outside the sandbox, so those bounds are the only limit there. Identity
(`--as NAME`) is a convention between cooperating sessions, not authentication. The allow rules
match the command name `ws`, not a file, so any program named `ws` earlier on PATH would run without
a prompt; `scripts/doctor.sh` (without `--skip-tools`) FAILs when `command -v ws` is not the
installed copy at `~/.local/bin/ws`.

## The hub tools

With mcp-hub registered as the MCP server `hub` in meta mode, it exposes four tools. The allow list
names two, `mcp__hub__discover_tools` and `mcp__hub__call_read`, and the `scout`, `reviewer`,
`verifier` and `builder` agents list them. `mcp__hub__call_write` and `mcp__hub__call_destructive` are
deliberately unlisted: they are not auto-allowed, they prompt in default mode, the classifier decides
under auto mode, and no agent is given them (an agent without the tool cannot call it).
`tests/test_agent_tools.py` fails if any `mcp__hub` entry in an agent's `tools:` line or in `allow`,
`ask` or `deny` is anything but one of the two read tools, and if a `*` appears in a `tools:` entry
or an `mcp__` rule.

The limit is that this policy cannot see inside the hub. `call_write` and `call_destructive` reach
every write-tier or destructive-tier tool on every server registered with the hub. A tool with no
annotation counts as write, and as destructive when its name contains a destructive verb.
`call_read` runs any tool the hub classes as read. The hub decides that from each server's own
annotations plus hash-pinned `read_only_overrides` in the user's hub config. A repo-local
`.mcp-hub.toml` cannot define overrides, but its servers are classed by their own annotations. So
"read" is decided by the hub and its servers, not by this file. The hub also has its own policy in
the user's hub config (allow, ask and deny per tier and per server), a second gate this file does not
control.

## Limits

These are patterns, so they miss whatever they do not spell out.

Flags:

- Combined short flags slip past the denies. `fd -HIx cmd` runs `cmd`, and `tree -ao file`
  overwrites `file`, both with no prompt. `git push -vf` still asks. `tree -R` writes `00Tree.html`
  only together with `-H`, which is denied.
- Abbreviated long options get through: `--outp`.
- Git global options before the subcommand dodge the denies: `git -C d diff --output=x`,
  `git -c ... push`. They do not match the allow rules either, so they prompt.
- Build flags the deny list does not name are not blocked: `-mod=mod`, `-modfile`, `-pgo`, `-work`.

Reads:

- Allowed `rg` and `jq` read anything the secret-path denies do not name. `rg -uuu '' ~`,
  `rg '' ~/.git-credentials`, `jq -R . ~/.netrc` and `jq . ~/.docker/config.json` all run without a
  prompt. So does `git diff --no-index /dev/null ~/.netrc`, which reads any file. `rg -uuu KEY` with
  no path reads the `.env` files in the repo.
- Quoted paths, `cd ~ && cat .ssh/x`, globs, `$(...)` and `<` redirection get past the path denies.
  So does a path directly followed by `;`.
- The path denies match `~/.ssh`-style paths, `$HOME/` and `*/` forms, and bare `.env` arguments.
  The bare `~` case above is not covered. `rg -f` and `--ignore-file` read the files they name.
- `Read(...)` denies cover only Claude's Read tool.

Over-blocking:

- `~/.sshfoo` is denied, because the patterns match substrings.
- The `.env.*` deny blocks `.env.example`.
- The `env` and `ENV` denies block `.environment` and `.env.json`, and `jq -f*` blocks files named
  like `-foo.json`.
- The `go test *-c *` and `-o *` patterns can block unrelated arguments.

Other:

- `go test` and `make test` run arbitrary code from the repo. That is what they are for.
- `git push origin :branch` and `--delete` ask. They are not denied.
- `GOFLAGS=...` prefixes are not allowed, so they prompt. How Claude Code strips
  environment prefixes before it matches is unchecked.
- Compound commands, pipes and redirection depend on how Claude Code splits a command before
  matching. That is unverified.
- `gh --template` is assumed to have no access to the environment. That is untested.

## Codex

`codex/rules/agentic.rules` and the sandbox profile in `codex/config.block.toml` carry this policy to
Codex, with weaker matching. Rules match leading tokens only, so a flag in any other position, or
with an attached value, is not caught. The sandbox profile denies only workspace `.env` files and
makes `~/.ssh`, `~/.aws`, `~/.gnupg` and `~/.config/gh` read-only, where Claude denies reading
them. A sandboxed command can therefore read the credential files and, with network limited to
`api.github.com`, reach that host without approval, so it could send credentials to GitHub (a gist,
for example); that is the accepted trade-off. The profile applies only to sandboxed commands, and a
Codex `allow` runs outside the sandbox with no prompt.

That makes an allow rule more dangerous there than here: an allowed `fd`, `rg`, `go test`, `make`
or `git log` could run arbitrary commands or write files unprompted through flags a prefix rule
cannot exclude (`fd -x`, `rg --pre`, `go test -exec`, `git log --output`, `jq` reading `env`). The
Claude policy has the same class of gap for any flag its deny list does not name, but it prompts
differently, because an allow here runs under Claude Code's own permission modes. So the Codex
rules do not copy the allow list: `fd`, `rg`, `tree`, `jq`, `git log/show/diff`, `go test/vet` and
`make test/lint` have no Codex rule, which leaves them sandboxed under the default approval policy.
Only `git status`, `git add`, `git branch --show-current` and `--list`, `git worktree list`, `ls`,
`gh pr view/list/diff/checks`, `gh issue view` and `ws` are allowed. See [codex.md](codex.md#limits).

The Codex prompt rules cover `git commit`, `push`, `reset`, `clean` and `tag`, plus `git branch -D` and
`--delete`. `git branch -d` does not prompt, but `--delete` does: a prefix rule sees only the first
flag, and `git branch --delete --force x` is a force delete, so the long form stays on the safe side.
`git branch -d -f x` is the same force delete and is not caught. There is no Codex rule for `checkout`,
`restore`, `rebase`, `merge` or `git worktree remove`/`prune`, so they follow the default approval
policy.

The hub rules above apply to Claude Code only. Codex agents carry no tool list, so a Codex session
that registers the hub gets all four hub tools in every agent. Limit them in the user's
`~/.codex/config.toml`.
