# agentic-workflows

Claude Code skills `/implement`, `/review`, `/workstream`, `/upstream-pr` and `/writing`, plus the
playbook every agent in a run reads. `/workstream` and the `ws` command let several sessions share
one repo through a local work queue. The repo also holds the machine setup for running them: tools,
a permission policy, global rules and shell helpers. The same skills and agents also run in Codex,
as `$implement`, `$review`, `$workstream`, `$upstream-pr` and `$writing`; see
[docs/codex.md](docs/codex.md).

## Quick start

```bash
git clone git@github.com:HMetcalfeW/agentic-workflows.git
cd agentic-workflows
./bootstrap.sh
scripts/doctor.sh
```

`bootstrap.sh` works on macOS and Linux. It installs the tools in the Brewfile, installs Claude Code
if it is missing, links the skills and agents into `~/.claude`, merges the permission policy into
your settings and adds a short marker block (the source line, plus a guarded brew shellenv line if
needed) to your shell rc. It also installs `bin/ws` as a copy at `~/.local/bin/ws` and warns if
that directory is not on your PATH. Run it again at any time; with nothing to change
it touches nothing. If `codex` is on your PATH, it also sets up Codex: skills, agents, command
rules, an attribution hook and a block in `~/.codex/config.toml`. `--no-codex` skips that. Global git
hooks that strip Codex's co-author line from commits are opt-in: `./bootstrap.sh --git-hooks` (see
[docs/codex.md](docs/codex.md#git-hooks-opt-in) for what it changes). Then, in any repo:

```
/review
/review 18
/implement "add a --quiet flag"
```

In Codex the same skills are `$review`, `$implement`, `$workstream`, `$upstream-pr` and `$writing`.

## What is in the repo

| Path | What it is |
|---|---|
| `skills/playbook/` | Standards, role tiers, the brief shape, verification and handoff formats. Orchestrators load it and agents preload it. |
| `skills/implement/` | Tracks a code change through tests, independent scoring of the complete PR diff, verified fixes, authorized merge into `main`, and verified local application. |
| `skills/review/` | Records verified findings on a diff, PR, branch or tree in `code-review.md` in the plans folder, which is outside the change. For PR delivery, records an independent numeric score on the complete diff for the reviewed head. |
| `skills/workstream/` | How sessions share a repo: claim an item, work in a worktree, hand over, take over a stale claim, through the `ws` command. |
| `skills/upstream-pr/` | A contribution to a repo Hunter does not own: its rules, earlier work, small scope, its gates, and the push, PR and comments handed to Hunter. |
| `skills/writing/` | READMEs, docs, reports and upstream text, tested on a cold reader who sees only the text. |
| `bin/ws` | The one writer for a repo's local `.workstreams/` queue. Python 3.9+, standard library only. `bootstrap.sh` installs a copy at `~/.local/bin/ws`; tests are in `tests/`. |
| `agents/` | `scout` and `checker` (Haiku), `builder`, `verifier` and `runner` (Sonnet), `reviewer` (Opus), `architect` (Fable). |
| `evals/` | Behavioural tests for `/implement` and `/review`, run with `claude plugin eval`. |
| `Brewfile`, `bootstrap.sh` | The tools and the script that installs everything. |
| `codex/` | The Codex layer: generated skills and agents, `tiers.json`, command rules, a config block, the attribution hook and git hooks, and tests. |
| `claude/` | `settings.json` (permissions, plugins), `CLAUDE.md` (global rules), `retired-permissions.json` (rules to remove on upgrade), and `hooks/` with `private-text-guard`, which refuses `git` and `gh` commands that would publish a [private string](docs/permissions.md#the-private-text-guard). |
| `shell/agentic.sh` | `wt <branch>` gives each agent its own git worktree. Also `wtl`, `wtrm`, `ccp`. |
| `scripts/gen-codex.py` | Writes `codex/agents/` and `codex/skills/` from `agents/` and `skills/`. `--check` fails on drift. |
| `scripts/doctor.sh` | Pass/fail check of the setup. |
| `scripts/agent-usage.py` | Weekly report of what Codex, Claude Code and Antigravity sessions cost at API list prices, from local logs. See [docs/usage.md](docs/usage.md). |
| `docs/` | Setup, permissions, Codex and eval notes, plus the research and design behind the model tiers. |

Tier policy: Opus and Fable for design, research and review; Sonnet for implementation; Haiku for
narrow, checkable work.

## Full setup or plugin only

Pick one per machine. `bootstrap.sh` symlinks the skills and agents into `~/.claude`. If you also
load the repo as a plugin on the same machine, every skill registers twice.

Run `bootstrap.sh` on your own machines. It gives you the permission policy, the global rules and the
shell helpers along with the skills.

Use the plugin on a machine where you do not want any of that:

```bash
cd agentic-workflows
claude --plugin-dir "$PWD"
```

That loads the skills and agents for one session. To keep them, copy them into your user config
instead:

```bash
mkdir -p ~/.claude/skills ~/.claude/agents
cp -R skills/playbook skills/implement skills/review skills/workstream skills/upstream-pr skills/writing ~/.claude/skills/
cp agents/*.md ~/.claude/agents/
```

The `workstream` skill needs the `ws` command. A plugin or loose install does not put it on your
PATH: copy `bin/ws` into a directory that is on it by hand, for example
`install -m 755 bin/ws ~/.local/bin/ws`, and again after you update it.

Agent names differ by install. Loose files give `verifier`; the plugin gives
`agentic-workflows:verifier`. The playbook tells the orchestrator to try the namespaced name first.

## More

- [docs/setup.md](docs/setup.md): what bootstrap does and refuses to do, flags, backups, what
  doctor checks, CI.
- [docs/codex.md](docs/codex.md): what bootstrap installs for Codex, how the files are generated,
  attribution stripping, and the limits.
- [docs/permissions.md](docs/permissions.md): the permission policy and where it falls short.
- [docs/usage.md](docs/usage.md): the cost report, its weekly routine, terms and price file.
- [docs/evals.md](docs/evals.md): running the evals, results, and what the first runs showed.
