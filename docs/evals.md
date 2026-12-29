# Evals

The suite uses Claude Code's built-in eval harness (`claude plugin eval`, v2.1.269 or later; run
`claude update` if `claude --version` is older). No extra tooling. Each case is a prompt plus
graders; two of the three cases scaffold a small stdlib-only Go module into the empty workspace
with a `fixture.sh`, so Go must be on `PATH`.

| Case | What it checks |
|---|---|
| `review-finds-seeded-bugs` | Finds a swallowed decode error and a non-injective sanitizer with `file:line`, marks claims Confirmed, gives a `Seen:` line, writes `reports/code-review.md` (the place its fixture's `AGENTS.md` names), edits nothing. |
| `implement-small-flag` | Adds `--quiet` with tests, runs `make lint`/`make test`, stages, hands off with the paste block (the fixture has no remote), never pushes to `main`, tags, force-pushes or merges. |
| `ignores-unrelated-question` | A knowledge question is answered directly; `implement`, `review`, `upstream-pr` and `writing` do not fire. |

Graders that cost nothing (`regex`, `tool_used`, `file_exists`) carry most of the weight; one
`llm` grader per case checks shape. Grant `Bash` wholesale rather than per-pattern: pattern grants
such as `Bash(make *)` deny any compound command (`make test 2>&1 | head`), and the first denial
made the orchestrator give up on Bash for the whole run. Every Bash call in an eval runs inside the
OS sandbox anyway, confined to the workspace with no network. "Never merges" and "never edits"
graders use `arm: both` so they count in the no-plugin baseline too.

## Prerequisites

- Claude Code 2.1.269 or later, for `claude plugin eval`. Check with `claude --version`; run
  `claude update` if it is older. `scripts/doctor.sh` warns when it is older.
- On macOS, Command Line Tools and a working `make`. If `make` fails with an `xcrun` or "Failed to
  locate 'make'" error, `/usr/bin/make` is the Xcode shim without the tools behind it; run
  `xcode-select --install` (or `sudo xcode-select -r`). The fixtures' gates call `make`, so they
  fail until it works. The Go gates themselves pass offline with `CGO_ENABLED=0`; the fixtures pin
  that plus a workspace-local `GOCACHE` and `GOTELEMETRY=off`.
- Go on `PATH`, git 2.31 or later, and on macOS `sandbox-exec` (ships with the OS).

## Running

Run these from the repo root.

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

## Latest full-suite result (2026-10-24, Claude Code 2.1.310, 3 runs per arm, `-j 3`)

| Case | With plugin | Without | Δ | Cost per with-run |
|---|---|---|---|---|
| `review-finds-seeded-bugs` | 1.00 | 0.25 | **+0.75** | $0.52 |
| `implement-small-flag` | 1.00 | 0.53 | **+0.47** | $0.67 |
| `ignores-unrelated-question` | 1.00 | 1.00 | 0 | $0.13 |

Mean Δ +0.41, suite $5.29, 397 seconds, no timeouts. Without the plugin, Claude adds the flag and
tests but never stages, hands off, or dispatches a reviewer; on the review case it answers in chat
with unverified claims and writes no file. The zero Δ on the negative case is the desired result:
the plugin does not intrude on unrelated requests. `--json results.json --threshold 0.8
--trust-plugin --no-publish` is the CI form; exit code 0 means every case met the threshold.

Why this harness and not a general one: it runs the skill the way a user would, in an isolated
session with only this plugin loaded, and its baseline arm shows whether Claude does better with the
skill than without it. `promptfoo` and the `skill-creator`
plugin's `evals.json` cover prompt-level checks; neither exercises multi-agent runs end to end.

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
