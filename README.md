# agentic-workflows

Agentic workflows in a singular place.

Two skills that run Hunter's way of working, plus the one file every agent in a run reads.

| Piece | What it does |
|---|---|
| `skills/playbook/` | The shared source of truth: non-negotiables, code and test standards, role tiers, the brief shape, verification and escalation rules, return and handoff formats. Orchestrators load it; agents preload it. |
| `skills/implement/` | Idea or plan file → scout → architect plan → parallel Sonnet builders on disjoint files → checker → independent Opus review → staged files and a handoff with the commit paste block. Never commits. |
| `skills/review/` | Diff, PR, branch, or tree → partition → parallel verifiers that confirm or refute each claim with `file:line` → `docs/code-review.md`. Never fixes. |
| `agents/` | `scout` (Haiku), `checker` (Haiku), `builder` (Sonnet), `verifier` (Sonnet), `reviewer` (Opus), `architect` (Fable). Each pins its model and effort and preloads the playbook. |
| `evals/` | Behavioural tests for both skills, run by Claude Code's built-in `claude plugin eval`. |

Tier policy: Opus and Fable for design, research, review; Sonnet for implementation; Haiku for
narrow, checkable work only.

## Set up a machine

```bash
git clone git@github.com:HMetcalfeW/agentic-workflows.git
cd agentic-workflows
./bootstrap.sh          # macOS or Linux; --no-brew skips package installs
scripts/doctor.sh       # verifies tools, links, settings
```

| Piece | What it does |
|---|---|
| `Brewfile` | Tools agents lean on: `rg`, `fd`, `fzf`, `tmux`, `direnv`, `mise`, `uv`, `gh`, `jq`, linters. |
| `bootstrap.sh` | Idempotent. Installs Homebrew, the Brewfile and Claude Code; symlinks `claude/CLAUDE.md`, skills and agents into `~/.claude`; merges `claude/settings.json` into your existing settings; sources `shell/agentic.sh`. Anything it replaces is backed up as `*.bak-<timestamp>`. |
| `claude/settings.json` | Permission policy: read-only git/gh/test commands allowed, `commit` and `push` ask, force-push and secret paths denied. Merged, so your hooks, theme and model stay. |
| `claude/CLAUDE.md` | Global rules every session reads: never commit, test every change, tier policy. |
| `shell/agentic.sh` | `wt <branch>` makes a git worktree per agent so parallel sessions never share a tree; `wtl`, `wtrm`, `cc`, `ccp`. |
| `scripts/doctor.sh` | Pass/fail check of the above. |

Skills and agents are symlinked, so editing them in this checkout takes effect immediately and
`git pull` updates every machine. Machine-specific extras (for example notification hooks) stay in
`~/.claude/settings.json` and are not committed.

## Install the plugin only

(Use this on a machine where you do not want the full setup.)

```bash
# as a plugin, for development (loads skills, agents, and the plugin manifest from this checkout)
claude --plugin-dir "$PWD"

# or copy loose into your user config
cp -R skills/playbook skills/implement skills/review ~/.claude/skills/
cp agents/*.md ~/.claude/agents/
```

Then in any repo: `/review`, `/review 18`, `/review pkg/filter`, or `/implement "add a --quiet flag"`.

## Evaluate

The suite uses Claude Code's built-in eval harness (`claude plugin eval`, v2.1.269 or later; run
`claude update` if `claude --version` is older). No extra tooling. Each case is a prompt plus
graders; two of the three cases scaffold a small stdlib-only Go module into the empty workspace
with a `fixture.sh`, so Go must be on `PATH`.

| Case | What it checks |
|---|---|
| `review-finds-seeded-bugs` | Finds a swallowed decode error and a non-injective sanitizer with `file:line`, marks claims Confirmed, writes `docs/code-review.md`, edits nothing. |
| `implement-small-flag` | Adds `--quiet` with tests, runs `make lint`/`make test`, stages, hands off with the paste block, never runs `git commit` or `git push`. |
| `ignores-unrelated-question` | A knowledge question is answered directly; neither skill fires. |

Graders that cost nothing (`regex`, `tool_used`, `file_exists`) carry most of the weight; one
`llm` grader per case checks shape. Grant `Bash` wholesale rather than per-pattern: pattern grants
such as `Bash(make *)` deny any compound command (`make test 2>&1 | head`), and the first denial
made the orchestrator give up on Bash for the whole run. Every Bash call in an eval runs inside the
OS sandbox anyway, confined to the workspace with no network. "Never commits" and "never edits" graders use `arm: both` so
they count in the no-plugin baseline too.

```bash

# first pass: one case, one run, no baseline, capped
claude plugin eval . --case review-finds-seeded-bugs --runs 1 --ablation none --scaffold \
  --allow-tools Bash Write Edit --keep-temp --max-cost-usd 10

# full suite with the no-plugin baseline (Δ tells you what the plugin adds)
claude plugin eval . --scaffold --allow-tools Bash Write Edit --max-cost-usd 40

# pin models when comparing runs over time or across tiers
claude plugin eval . --scaffold --model claude-opus-5-5 --judge-model claude-sonnet-5-5 ...
```

Results land in `evals/results/<timestamp>/` (gitignored) as `aggregate-result.json` and a
self-contained `report.html`.

### Latest full-suite result (2026-10-24, Claude Code 2.1.310, 3 runs per arm, `-j 3`)

| Case | With plugin | Without | Δ | Cost per with-run |
|---|---|---|---|---|
| `review-finds-seeded-bugs` | 1.00 | 0.25 | **+0.75** | $0.52 |
| `implement-small-flag` | 1.00 | 0.53 | **+0.47** | $0.67 |
| `ignores-unrelated-question` | 1.00 | 1.00 | 0 | $0.13 |

Mean Δ +0.41, suite $5.29, 397 seconds, no timeouts. Without the plugin, Claude adds the flag and
tests but never stages, hands off, or dispatches a reviewer; on the review case it answers in chat
with unverified claims and writes no file. The zero Δ on the negative case is the desired result:
the plugin does not intrude on unrelated requests. `--json results.json --threshold 0.8 --trust-plugin --no-publish` is
the CI form; exit code 0 means every case met the threshold.

Why this harness and not a general one: it runs the skill the way a user would, in an isolated
session with only this plugin loaded, and its baseline arm answers the only question that matters
for a skill: does Claude do better with it than without it. `promptfoo` and the `skill-creator`
plugin's `evals.json` cover prompt-level checks; neither exercises multi-agent runs end to end.

## Prerequisites on this Mac

- `claude update`: the shell's `claude` is 2.1.75 and has no `plugin eval`; the harness needs 2.1.269+.
- `xcode-select --install` (or `sudo xcode-select -r`): `/usr/bin/make` is currently the Xcode shim and
  fails with "Failed to locate 'make'", so every `make` call, including the fixtures' gates, errors
  until the Command Line Tools are repaired. The Go gates themselves pass offline with
  `CGO_ENABLED=0`; the fixtures pin that plus a workspace-local `GOCACHE` and `GOTELEMETRY=off`.
- Go on `PATH` (go1.26.1 verified), git 2.31+ (2.55 verified), `sandbox-exec` present (verified).

## Verified on the first eval runs (2026-10-24)

- `skills: [playbook]` on an agent resolves inside the plugin: every subagent transcript starts with
  the full playbook body as a preloaded message.
- Plugin agents are dispatched by their namespaced names, `agentic-workflows:verifier` and so on; the
  playbook tells the orchestrator to try that form first.
- Bash runs sandboxed in evals; the fixture Makefiles pin `CGO_ENABLED=0`, a workspace-local
  `GOCACHE`, and `GOTELEMETRY=off`, so Go works without network or a writable home.
- Second review run: 4 subagents (1 checker, 1 verifier, 2 refuting verifiers), both seeded defects
  found, high findings independently re-verified, one extra real finding (Mermaid injection via
  unsanitized characters), $0.69, 155s.
- Third review run, after the grader fixes: score 1.0, all 13 graders, $0.66, 158s. The final chat
  message is a short summary with counts, the file path, and the top three findings in plain words.
- Implement case, after three fixes the first runs exposed: skill descriptions strengthened so the
  skill fires on natural phrasing (one early run did the task inline with no skill, no agents, no
  handoff); a playbook rule to use another installation when a tool shim fails to launch; handoff
  section labels required verbatim. Final: 2 of 3 runs at 1.0 on all 12 graders (builder, checker
  and reviewer dispatched; `--quiet` implemented with tests; `make lint`/`make test` run; files
  staged and confirmed in `git status`; handoff in the playbook shape with the paste block; no
  commit). The third run timed out: the orchestrator ended a turn on the status line "sending a
  single builder" without making the call, sat idle fifteen minutes until the harness injected a
  resume prompt, then ran out of time. The playbook now forbids ending a turn on a progress note.
  Roughly $0.60 and two minutes per good run.
- Inside the eval sandbox `/usr/bin` precedes Homebrew and `/usr/bin/git` fails through the Xcode
  shim even with the Command Line Tools selected (`xcrun` cannot write its cache there). `make`
  works. The playbook's broken-shim rule makes agents fall back to `/opt/homebrew/bin/git`, which
  works; staging succeeds that way.

`docs/` holds the research and design behind the tiering (`DESIGN-divvy.md`, `RESEARCH-divvy.md`).

## Plugins and attribution

`claude/settings.json` declares plugins from Anthropic's official marketplace. They install
themselves on the first interactive `claude` start on a new machine (no manual `/plugin install`):
`feature-dev`, `code-review`, `pr-review-toolkit`, `code-simplifier`, `security-guidance`,
`hookify`, `claude-md-management`, and the `gopls`, `typescript` and `pyright` language servers.
Their commands are namespaced, so they sit beside this repo's `/implement` and `/review`.

Commit and PR attribution is off (`attribution.commit` and `attribution.pr` are empty), and
`claude/CLAUDE.md` tells agents never to add `Co-Authored-By` lines. `commit-commands` is left out
on purpose: commits are yours, signed.
