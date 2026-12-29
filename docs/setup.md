# Setup

```bash
./bootstrap.sh [--no-brew] [--skip-claude-install] [--no-codex] [--git-hooks] [-h]
scripts/doctor.sh [--skip-tools] [-h]
```

| Flag | Effect |
|---|---|
| `--no-brew` | Skip Homebrew and the Brewfile. `jq` must already be installed. |
| `--skip-claude-install` | Never run the remote Claude Code installer. |
| `--no-codex` | Do not configure Codex, even if `codex` is installed. |
| `--git-hooks` | With Codex: also install a copy of `codex/git-hooks` in the Codex directory and set the global git `core.hooksPath` to it, which strips Codex's co-author line from commit messages. Off by default; without it git config is never read or written. Refused, writing nothing, if any git config scope already sets `core.hooksPath`. See [codex.md](codex.md#git-hooks-opt-in). |
| `-h` | Print usage. |

## Remote installers

If `brew` is missing, bootstrap runs Homebrew's installer, fetched from GitHub. If `claude` is
missing and you did not pass `--skip-claude-install`, it runs Anthropic's installer
(`curl | bash` from claude.ai). `--no-brew` does not skip the Claude Code installer.

Packages come from `brew bundle install --no-upgrade`. Formulae you already have stay at their
version; missing ones are installed. If the install fails, bootstrap stops and applies no Claude
config. Docker is not in the Brewfile: its cask needs sudo and adopts an existing Docker.app, so
install Docker Desktop, Colima or OrbStack yourself. `node` is unpinned. Use `mise` for versions.

## What bootstrap changes

- Symlinks `claude/CLAUDE.md`, each skill and each agent into `~/.claude`.
- Merges `claude/settings.json` into `~/.claude/settings.json`.
- Copies `bin/ws`, the work-queue tool behind the `workstream` skill, to `~/.local/bin/ws` with
  mode 755. It is a copy, not a link, for the reason in [codex.md](codex.md#what-gets-installed):
  `ws` runs without a prompt (see [permissions.md](permissions.md)), so an uncommitted edit or a
  branch switch in the clone must not change it between bootstraps. After you update `bin/ws`, run
  `./bootstrap.sh` again. If `~/.local/bin` is not on your PATH, bootstrap warns with the
  directory; it does not edit your shell rc for this, so add the directory yourself.
- Copies the `private-text-guard` hook to `~/.claude/hooks/` with mode 755, then adds it to the
  PreToolUse hooks in `~/.claude/settings.json`, after the entries already there. While the private
  list is missing, bootstrap prints one line that says where to create it; it never creates it. See
  [permissions.md](permissions.md#the-private-text-guard).
- Adds one marker block to your shell rc.

A rerun with nothing to change creates and modifies nothing.

The checkout path is canonicalised: symlinks are resolved and the filesystem's own letter case is
used. Running from `~/Projects` or `~/projects` on a case-insensitive Mac is the same, and links
already written under the other spelling count as correct.

### What it refuses

Before it changes Claude config or your rc, bootstrap stops if:

- a target, or any parent directory of one, is the repo or inside it. The check compares device and
  inode, so symlinks and case-insensitive filesystems cannot hide it;
- a target (`settings.json`, `CLAUDE.md`, a skill or an agent) is a symlink into the repo, even a
  dangling one, unless it is one of this repo's own links already pointing at its expected source;
- a file it would replace is a hard link to a file in the repo;
- `CLAUDE_DIR` has a `.` or `..` after a path component that does not exist yet;
- an existing, non-empty `~/.claude/settings.json` is not a JSON object, or its `permissions` is not
  an object whose `allow`, `ask` and `deny` (when present) are arrays of strings;
- that `settings.json` has a `hooks` that is not an object holding an array per event, or an entry
  under it that the hook cannot be merged with.

With `--no-brew`, `jq` must be installed up front. Otherwise, if `jq` is missing, the settings
checks run after the Brewfile installs it, and bootstrap checks again that `jq` is there. Package
installs can run before those checks. If one fails, bootstrap applies no Claude config.

### Backups

Anything bootstrap replaces goes to `~/.claude/agentic-backups/<timestamp>/`, not next to the
skills, where Claude would load it. That covers replaced links and files, `settings.json` when the merge changes
it, and an existing non-empty shell rc before any rewrite (under `shell/`). Leftover `*.bak-*`
entries that older bootstrap versions left in `~/.claude/skills/` and `~/.claude/agents/` move to
`agentic-backups/<timestamp>/legacy/`.

### Settings merge and migration

Existing scalar settings win over the repo's. An `attribution` or `includeCoAuthoredBy` you already
set stays as it is, and doctor warns if attribution is not off. The `allow`, `ask` and `deny` lists
are unioned. Then each rule in `claude/retired-permissions.json` is removed from the list it is
filed under, by exact match, unless `claude/settings.json` still ships it. Your own other rules
stay. The file is backed up and rewritten only if the
merge changes it.

### Shell rc

The rc comes from `$SHELL`:

| Shell | File |
|---|---|
| zsh | `~/.zshrc` |
| bash on macOS | the first that exists of `~/.bash_profile`, `~/.bash_login`, `~/.profile`; else a new `~/.bash_profile` |
| bash on Linux | `~/.bashrc` |
| anything else | nothing is written; bootstrap prints the line to add |

The block starts with `# agentic-workflows`. It holds a guarded `brew shellenv` line, if Homebrew
is found and the rc has none yet, then `source .../shell/agentic.sh`. If the block points at a clone
that moved, bootstrap replaces it. If the rc contains a NUL byte, bootstrap leaves it alone and
prints the line.

`shell/agentic.sh` defines `wt <branch>` (a worktree per agent), `wtl`, `wtrm` and `ccp`. It
also activates `direnv` and `mise` for the running shell, zsh or bash. In another shell it loads
nothing.

### Environment

`CLAUDE_DIR` moves the Claude config directory (default `~/.claude`). `AGENTIC_OS` (`Darwin` or
`Linux`) overrides `uname -s`, and `AGENTIC_BREW_PATHS` (colon-separated) replaces the brew lookup.
Both exist for tests. Do not set them.

## Codex

The Codex steps run only when `codex` is on PATH and you did not pass `--no-codex`. Otherwise
bootstrap prints a note and skips them. They link `~/.codex/AGENTS.md`, the skills in
`~/.agents/skills` and the agents; copy the exec rules and the attribution hook into `~/.codex`
(replaced only when their content differs, after a backup); merge the hook into
`~/.codex/hooks.json`; and add a marker block to the top of `~/.codex/config.toml`. `CODEX_HOME`
replaces `~/.codex` (absolute path). The `hooks.json` merge is computed in the preflight, so a file
it cannot handle stops bootstrap with nothing changed. The `config.toml` and `hooks.json` steps back
up the old file first, under `~/.claude/agentic-backups/<timestamp>/home/.codex/`. A `config.toml`
that does not parse, that already sets one of the block's keys, or that defines a `[permissions]`
table (the block would redefine it) is left unchanged with a warning that says which.

The global git `core.hooksPath` is not touched unless you pass `--git-hooks`; the last line of the
run says so. With the flag, any scope that already sets it (system, global, an include, an
`[includeIf]`) makes bootstrap do nothing and print how to chain.
See [codex.md](codex.md) for what each piece does.

## Plugins and attribution

`claude/settings.json` enables three plugins from Anthropic's official marketplace:
`security-guidance` and the `gopls` and `pyright` language servers. They install on the first
interactive `claude` start on a new machine. It sets `feature-dev`, `code-review`,
`pr-review-toolkit`, `code-simplifier`, `hookify`, `claude-md-management` and `typescript-lsp` to
`false`. Your own setting wins in the merge, so a machine that already has one of them on keeps it
on until you set it to `false` there. `commit-commands` is left out on purpose: commits are signed
and follow the playbook's Git rule.

The repo ships with commit and PR attribution off (`attribution.commit` and `attribution.pr` are
empty), and `claude/CLAUDE.md` tells agents never to add `Co-Authored-By` lines.

Skills and agents are symlinks, so edits in this checkout take effect at once and `git pull` updates
the machine. `ws` is the exception: it is a copy, so rerun `./bootstrap.sh` to update it. Machine-specific settings, such as notification hooks, stay in `~/.claude/settings.json`
and are not committed.

## Compaction limits

Set these by hand. Bootstrap does not manage them.

- `"autoCompactWindow": 280000` in `~/.claude/settings.json`, which compacts near 250k.
- `model_auto_compact_token_limit = 150000` in `~/.codex/config.toml`, as a top-level key above the
  first `[table]`. If a Codex session loses the thread, fall back to 200000.

Both values came from replaying December 2026 sessions for cost only. Quality was not measured.

A size saved with `/autocompact` is stored per model and wins over the top-level
`autoCompactWindow`. In this repo `builder` and `architect` set their own
`autoCompactWindow: 230000`, which needs Claude Code 2.1.296 or later.

## Doctor

`scripts/doctor.sh` exits non-zero only on a FAIL. Warnings never change the exit code.

FAIL:

- a skill, agent or `CLAUDE.md` link that is missing, broken, or points somewhere other than this
  repo (another spelling of the same checkout path is fine);
- `~/.claude/settings.json` missing or invalid, a `permissions` that is not an object with
  `allow`, `ask` and `deny` arrays of strings, or no `deny` list;
- a rule in `allow`, `ask` or `deny` that `claude/retired-permissions.json` retired (run
  `./bootstrap.sh` to remove it);
- `ws`: `~/.local/bin/ws` missing, a link, different from the repo's `bin/ws` or not executable
  (run `./bootstrap.sh`), and, unless `--skip-tools`, `command -v ws` not resolving to it (add
  `~/.local/bin` to your PATH);
- `private-text-guard`: `~/.claude/hooks/private-text-guard` missing, a link, different from the
  repo's copy or not executable (run `./bootstrap.sh`), an installed copy that does not start (it
  runs `/usr/bin/python3`), or a private list that group or others can read;
- a missing `git`, `gh`, `jq`, `rg`, `fd`, `fzf`, `tmux`, `direnv`, `mise`, `uv`, `go`, `node` or
  `claude`;
- with `codex` installed: a Codex link (`AGENTS.md`, a skill, an agent) that is missing, broken or
  points elsewhere; the installed rules or hook missing, a link, or different from the repo's copy
  (run `./bootstrap.sh`), or the hook not executable; generated files in `codex/` that differ from
  their sources or extra files beside them (`scripts/gen-codex.py --check`); a global
  `core.hooksPath` that points at the git hooks copy when that copy or its `_dispatch` is missing
  or differs from `codex/git-hooks`, or at a `codex/git-hooks` whose `_dispatch` is gone.

Warn:

- `settings.json` not running the `private-text-guard` hook, or a private list that is missing,
  unreadable or has no entries. Doctor never prints an entry;
- a `Bash(` rule in `allow` that ends in `*)` with no space before the star. It may be yours. Other
  rule types are not flagged;
- a leftover `*.bak-*` in `~/.claude/skills/` or `~/.claude/agents/`, which Claude loads as a live
  skill or agent;
- attribution not off, or `includeCoAuthoredBy` true;
- the shell rc does not source `shell/agentic.sh`;
- with `codex` installed: the `config.toml` block missing or outdated, `hooks.json` without the
  attribution hook, or `codex execpolicy` not forbidding `rm -rf /`. With `codex` missing, doctor
  warns and skips these. An unset `core.hooksPath`, or one that is someone else's, is only an
  `info` line (the hooks are opt-in);
- an old Claude Code version, plugins from `claude/settings.json` missing from `claude plugin list`,
  commit signing off, `gh` not authenticated.

`--skip-tools` skips every check that depends on the machine and not on the repo: tool presence,
whether `ws` resolves on PATH, Claude Code version, plugins, git signing and `gh`. The Codex checks still run whenever `codex` is
installed.

## CI

`.github/workflows/ci.yml` runs shellcheck, JSON and allowlist lint, and bootstrap and doctor cases
on `ubuntu-latest` and `macos-latest`. The cases cover a fresh install and a no-op rerun under bash
and zsh, a migration, and the negative cases. Each runs in a throwaway home with a stub `claude`, and
doctor runs with `--skip-tools`. The `private-text-guard` case checks the hook: a fresh install,
existing hooks kept, a no-op rerun, another `CLAUDE_DIR`, a refused `hooks` shape and the doctor
checks; the macOS job also runs it under `/bin/bash`. Every case runs under the first `bash` on PATH. The `bin-bash` case
reruns the fresh and migration cases under `/bin/bash` (3.2 on macOS). On the macOS job a further
step runs `codex-fresh` and `codex-existing-config` under `/bin/bash` too, so the Codex path is
covered by bash 3.2. The `codex-*` cases use a stub `codex` and their own throwaway home, never
your `~/.codex`, `~/.agents` or `~/.gitconfig`.

A separate `ws` job runs the tool's own tests and the agent and policy checks in
`tests/test_agent_tools.py`, with `python3 tests/run.py`, on Linux with Python 3.9 and the current
3.x, and on macOS with the current 3.x; the macOS system Python has a row of its own. The
`ws-install` bootstrap case checks the copy: a fresh install, backup of a file or link already in
the way, no pickup of an edit to `bin/ws` until bootstrap runs again, and a no-op rerun.
