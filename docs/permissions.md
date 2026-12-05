# Permission policy

`claude/settings.json` is an allowlist built from textual glob patterns. Each pattern matches the
whole command string. It is not a sandbox. Anything not listed asks. The rules were checked
against a model of the documented glob semantics. They have not been tested against a live Claude
Code instance. For real isolation, turn on Claude Code's sandbox.

## What it does

Allow: mostly read-only commands.

- `git status`, `diff`, `log`, `show`, the listing forms of `git branch`, `git worktree list`
- `ls`, `rg`, `fd`, `tree`, `jq`
- `gh pr view`, `list`, `diff`, `checks`, and `gh issue view`
- `git add`
- `go test` and `go vet`, with arguments
- `make test` and `make lint`, with no arguments only, because arguments can override variables and
  run commands

Ask:

- `git commit`, and any push that is not denied
- `git reset`, `clean`, `checkout`, `restore`, `rebase`, `merge`, `tag`, `branch -d`/`-D`,
  `worktree remove`/`prune`
- `go test` with profile, trace or outputdir flags, and `go vet -fix`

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
