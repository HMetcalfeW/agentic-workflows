# Setup

```bash
./bootstrap.sh [--no-brew] [--skip-claude-install] [-h]
scripts/doctor.sh [--skip-tools] [-h]
```

| Flag | Effect |
|---|---|
| `--no-brew` | Skip Homebrew and the Brewfile. `jq` must already be installed. |
| `--skip-claude-install` | Never run the remote Claude Code installer. |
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
  an object whose `allow`, `ask` and `deny` (when present) are arrays of strings.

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

## Plugins and attribution

`claude/settings.json` enables plugins from Anthropic's official marketplace. They install on the
first interactive `claude` start on a new machine: `feature-dev`, `code-review`,
`pr-review-toolkit`, `code-simplifier`, `security-guidance`, `hookify`, `claude-md-management`, and
the `gopls`, `typescript` and `pyright` language servers. Their commands are namespaced, so they sit
beside `/implement` and `/review`. `commit-commands` is left out on purpose: commits are yours,
signed.

The repo ships with commit and PR attribution off (`attribution.commit` and `attribution.pr` are
empty), and `claude/CLAUDE.md` tells agents never to add `Co-Authored-By` lines.

Skills and agents are symlinks, so edits in this checkout take effect at once and `git pull` updates
the machine. Machine-specific settings, such as notification hooks, stay in `~/.claude/settings.json`
and are not committed.

## Doctor

`scripts/doctor.sh` exits non-zero only on a FAIL. Warnings never change the exit code.

FAIL:

- a skill, agent or `CLAUDE.md` link that is missing, broken, or points somewhere other than this
  repo (another spelling of the same checkout path is fine);
- `~/.claude/settings.json` missing or invalid, a `permissions` that is not an object with
  `allow`, `ask` and `deny` arrays of strings, or no `deny` list;
- a rule in `allow`, `ask` or `deny` that `claude/retired-permissions.json` retired (run
  `./bootstrap.sh` to remove it);
- a missing `git`, `gh`, `jq`, `rg`, `fd`, `fzf`, `tmux`, `direnv`, `mise`, `uv`, `go`, `node` or
  `claude`.

Warn:

- a `Bash(` rule in `allow` that ends in `*)` with no space before the star. It may be yours. Other
  rule types are not flagged;
- a leftover `*.bak-*` in `~/.claude/skills/` or `~/.claude/agents/`, which Claude loads as a live
  skill or agent;
- attribution not off, or `includeCoAuthoredBy` true;
- the shell rc does not source `shell/agentic.sh`;
- an old Claude Code version, plugins from `claude/settings.json` missing from `claude plugin list`,
  commit signing off, `gh` not authenticated.

`--skip-tools` skips every check that depends on the machine and not on the repo: tool presence,
Claude Code version, plugins, git signing and `gh`.

## CI

`.github/workflows/ci.yml` runs shellcheck, JSON and allowlist lint, and bootstrap and doctor cases
on `ubuntu-latest` and `macos-latest`. The cases cover a fresh install and a no-op rerun under bash
and zsh, a migration, and the negative cases. Each runs in a throwaway home with a stub `claude`, and
doctor runs with `--skip-tools`. Every case runs under the first `bash` on PATH. The `bin-bash` case
reruns the fresh and migration cases under `/bin/bash` (3.2 on macOS).
