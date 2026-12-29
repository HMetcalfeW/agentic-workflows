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

- `git reset`, `clean` and `tag`
- `go test` with trace or outputdir flags, and `go vet -fix`

`git commit`, `push`, `checkout`, `restore`, `rebase`, `merge`, `branch -d`, `branch -D`,
`worktree remove` and `worktree prune` no longer ask. They are not in the allow list either, so in
default mode they still prompt, and under auto mode the classifier decides. An `ask` rule would
prompt you even under auto mode. Force-push stays denied. `go test` with profile flags
(`-coverprofile`, `-cpuprofile` and the like) no longer asks either, but the `go test` allow rule
matches it, so it runs without a prompt. All of these are listed in
`claude/retired-permissions.json`, so `./bootstrap.sh` removes them from the `ask` list of an
existing `~/.claude/settings.json`. If your own `allow` list has a rule for one of these commands,
removing the ask lets that rule take effect with no check. To keep being asked before a commit or
push, add your own `ask` rule in another spelling, such as `Bash(git commit *)` or
`Bash(git push *)`: bootstrap removes only the exact retired spellings.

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
prompt. That is acceptable with any arguments because `ws` bounds itself. It writes inside its queue
directory (plus one line in `<git common dir>/info/exclude` when `ws init` finds the queue from the
repo), and refuses to write when the queue's folders or the files it writes are symlinks, so a
symlink planted in a repo's queue cannot redirect its writes. That refusal covers what is inside the
queue; the queue path itself is resolved first, so a symlinked queue folder is followed to its
target, which must itself be named `.workstreams`.

One command reaches outside the queue: `ws close ID --apply` also removes the worktree and deletes
the local branch that the item records. It does so without force, and only when the PR is merged at
the branch tip in a repository that a remote of the checkout names, and the worktree is clean and
unused. It refuses ignored files it does not know to be rebuildable, and a queue or a git repository
of its own inside an ignored folder. The exception is a repository that a package manager keeps
under `.build/` (in a `checkouts` or `repositories` folder), `.terraform/modules/` or
`node_modules/`: it is deleted with its folder. It repeats every check on the machine after the last
answer from `gh`; what another process changes in the worktree in the moment between the last check
and git's removal can still be lost.

No flag makes `ws` read a file, and the only programs it runs are `git`, `gh`, `ps` and `lsof`.
`gh` runs only to read (`pr view` and `pr list`, for `ws status` and `ws close`). It is a copy
installed by `bootstrap.sh`, so an edit in the clone does not change what runs unprompted until you
bootstrap again. In Codex an allowed command runs outside the sandbox, so those bounds are the only
limit there. Identity (`--as NAME`) is a convention between cooperating sessions, not
authentication. The allow rules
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

## The private-text guard

`claude/hooks/private-text-guard` is a PreToolUse hook on Bash. It refuses `git` and `gh` commands
that would publish a string you keep private, such as a personal email address. `bootstrap.sh`
installs a copy in `~/.claude/hooks/` and adds it to the hooks in `~/.claude/settings.json`. It only
ever denies or stays silent, and its reason names an entry by number, never by text.

It runs as `/usr/bin/python3 -I` (3.9 or later; on macOS it comes with the Command Line Tools), so
a version manager's shim or a project's Python settings cannot break it. Claude Code runs commands
unchecked when the hook cannot start, so `scripts/doctor.sh` runs the installed copy once and FAILs
if it does not start.

It does nothing until you write the list. Bootstrap never creates it. Put one literal string on each
line in `~/.config/agentic-workflows/private-text` (under `$XDG_CONFIG_HOME` if you set it). Blank
lines and lines that start with `#` are ignored, and case does not matter. Keep it readable by you
alone:

```bash
mkdir -p ~/.config/agentic-workflows
(umask 077 && touch ~/.config/agentic-workflows/private-text)
chmod 600 ~/.config/agentic-workflows/private-text
```

Then add the strings in an editor. A run of white space, a line break included, counts as one
space. A "publishing" command below is a `gh` command that sends something, or a `git` command that
writes (`commit`, `tag`, `merge`, `pull`, `push`, `rebase`, `config user.email` and the like).
Read-only `git`, such as `git log --author=`, is allowed, so you can still search for a leak.

It refuses:

- a `gh` or publishing command whose text, or any word of it after quotes and variables are
  expanded, holds an entry;
- a publishing command that names a file holding an entry, in its own words, its pipeline, its
  substitutions or a variable it uses. The text given to `-m`, `--message`, `-b`, `--body`, `-t`,
  `--title`, `-n`, `--notes`, `--subject`, `--trailer` or a `gh api` field without `=@` is not
  read as a file name. The paths of `git commit` are judged by their added lines, below;
- a file sent as a message or an upload (`--body-file`, `--notes-file`, `--input`, `-F`, and the
  files of `gh gist create`, `gh gist edit --add`, `gh release create` and `gh release upload`)
  that cannot be expanded or does not exist yet;
- such a file when the same command also writes it: with a redirect or `tee` from anything but a
  heredoc, `echo` or `printf`; with `sed -i`, `perl -i`, `cp`, `mv`, `rsync`, `install`, `dd`,
  `truncate`, `patch`, `sponge`, `git checkout`, `git restore`, `-o`, `-O` or `--output`; or with
  `python`, `node` or `ruby` whose arguments or heredoc name it. A heredoc counts as one of these
  too when it expands a variable or command that cannot be told, so quote its end word. Any other
  program is taken to only read the file. Write the file in an earlier command;
- a command that makes a commit or tag object when the identity git would record holds an entry:
  `commit`, `commit-tree`, `merge`, `revert`, `cherry-pick`, `rebase`, `am`, `pull`, `notes`, and
  `tag` with `-a`, `-s`, `-m`, `-F` or `-u`. Forms that make nothing, such as `--abort`,
  `--ff-only`, `tag -l` or `notes show`, are not checked;
- `git commit` when an added staged line or a staged file name holds an entry, or when what the same
  command would stage does: after `git add`, or with `-a`, `-i`, `-o` or paths. Ignored files count
  only with `git add -f`;
- `git push` when a commit it would send holds an entry in its author, committer, message, added
  lines or file names, or an annotated tag named in the push does in its tagger or message. It reads
  the refs the push names (HEAD when it names none), and what an earlier `checkout`, `switch`,
  `merge`, `cherry-pick`, `rebase`, `reset`, `pull`, `revert`, `tag` or `worktree add` in the same
  command names. For a glob or a name it cannot resolve, it reads every branch and tag.
  `git subtree push` counts as a push of HEAD;
- `gh repo create --push` on the same grounds, for HEAD and every branch;
- after `git init` or `git clone` in the same command, the identity git would use in the new
  directory and the files the command would add from it. A commit there is refused when your git
  configuration has an `includeIf` condition: run `git init` first;
- a commit, push or other command above that needs a repository, when its directory (`cd`, `-C`,
  `--git-dir`, `--work-tree`, `--source`, `env -C`) cannot be told. Literal paths, `$(pwd)`,
  `$PWD`, `$(git rev-parse --show-toplevel)` and variables set from literal paths work; a `cd`
  after `||` counts as unknown;
- a publishing command it cannot check: the list is unreadable, git fails, a git filter cannot be
  switched off, or 20 seconds pass.

Which commits a push would send depends on its target. For a remote by name, or a URL with the same
host and path as a configured remote, commits on that remote's tracking branches are left out. For
any other URL nothing is left out. With no target, a commit on any remote-tracking branch is left
out, because the hook does not work out which remote git would choose.

The hook runs before you approve the command, so it runs nothing the repository configures: no
hooks, file system monitor, content filters, text converters, external diff, signing program or
network transport. It compares the worktree with filters off, so a filtered file is read as it is
on disk, and it does not look inside a submodule's worktree.

Limits. It guards against mistakes and is not a sandbox:

- It covers Claude Code only, not Codex or a command you type in a terminal. It makes no decision
  if `/usr/bin/python3` cannot start, as with a broken `DEVELOPER_DIR`.
- It reads a shell script that the same command writes with a heredoc and runs by name, but not one
  that is moved first or already on disk, a here-string, a Python or other program, or any text a
  program builds. Nor can it see an
  encoded string, `curl`, MCP tools or browser actions. It does not follow `git` or `gh` aliases, read past the first 5 MB of a file or
  decode a compressed file.
- Files and branches are read as they are when the command starts, so what the same command
  writes, fetches or moves with `git branch -f` or `update-ref` can be missed.
- It can refuse what is harmless: a quoted mention of `git commit`, `git push` or `gh` outside
  message text; `-A`, `-a` or `.`, which read the whole repository; a fork whose main is behind its
  upstream, for a commit that is already public; a `-c user.email=` or `--author` override of a
  private configured address. A home path is a poor entry for the same reason.
- It does not check `git stash`, the messages of tags sent by `--tags`, `--mirror` or
  `--follow-tags`, or refs outside branches and tags sent by a glob refspec.
- Rare shell forms can mislead it: a `cd` in a conditional or function is assumed to have run, and
  `..` after a symlinked directory given to `git -C` is read as text. Function arguments, arrays
  and a `GIT_DIR` exported in a second step are not followed. The quick search of a patch misses an
  entry that matches only after Unicode case folding, such as one written with ligatures.

## Limits

These are patterns, so they miss whatever they do not spell out.

Flags:

- Combined short flags slip past the denies. `fd -HIx cmd` runs `cmd`, and `tree -ao file`
  overwrites `file`, both with no prompt. `git push -vf` is not denied either: default mode prompts,
  and under auto mode the classifier decides. `tree -R` writes `00Tree.html` only together with
  `-H`, which is denied.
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
- `go test` profile flags write the file they name, anywhere you can write, with no prompt.
- `git push origin :branch` and `--delete` are not denied and have no ask rule: default mode
  prompts, and under auto mode the classifier decides.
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

The config block sets `approvals_reviewer = "auto_review"`, so what a prompt rule matches goes to
Codex's reviewer agent, not to you. The trade-off: a model, not a person, now approves commits,
pushes, tags, resets and PR commands (merges included) in Codex. `forbidden` rules still block, but
the force-push one misses `git push origin main --force`, `git push origin main -f`,
`git push origin +main`, `git push --force-with-lease=main origin main` and `git push --mirror`.
The general push `prompt` rule matches them, so the reviewer, not you, decides those force-pushes.
See [Automatic approval review](codex.md#automatic-approval-review).

The hub rules above apply to Claude Code only. Codex agents carry no tool list, so a Codex session
that registers the hub gets all four hub tools in every agent. Limit them in the user's
`~/.codex/config.toml`.
