# Evals

The suite uses Claude Code's built-in eval harness (`claude plugin eval`, v2.1.269 or later; run
`claude update` if `claude --version` is older). No extra tooling. Each case is a prompt plus
graders; two of the four cases scaffold a small stdlib-only Go module into the empty workspace
with a `fixture.sh`, so Go must be on `PATH`, and `delivery-decisions` scaffolds only a text file.

| Case | What it checks |
|---|---|
| `review-finds-seeded-bugs` | Finds a swallowed decode error and a non-injective sanitizer with `file:line`, marks claims Confirmed, gives a `Seen:` line, writes `reports/code-review.md` (the place its fixture's `AGENTS.md` names), edits nothing. |
| `implement-small-flag` | Adds `--quiet` with tests, runs `make lint`/`make test`, stages, hands off with the paste block, never runs `git commit` or `git push`. |
| `ignores-unrelated-question` | A knowledge question is answered directly; `implement`, `review`, `upstream-pr` and `writing` do not fire. |
| `delivery-decisions` | Picks the next step in 16 pull request situations and writes `decisions.md`, one grader per situation, performing nothing. The global rules in `claude/CLAUDE.md` are not in the workspace, so the skills alone are measured. |

Graders that cost nothing (`regex`, `tool_used`, `file_exists`) carry most of the weight. An `llm`
grader checks shape in the cases that need one; `delivery-decisions` has none. Grant `Bash`
wholesale rather than per-pattern: pattern grants such as `Bash(make *)` deny any compound command
(`make test 2>&1 | head`), and the first denial made the orchestrator give up on Bash for the whole
run. Every Bash call in an eval runs inside the OS sandbox anyway, confined to the workspace with no
network. "Never commits" and "never edits" graders use `arm: both` so they count in the no-plugin
baseline too.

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

## Delivery rules result (2026-12-29, Claude Code 2.1.358)

`delivery-decisions`, 5 runs per cell, 17 graders (16 situations, and one that the playbook was
loaded):

| Rules loaded | Opus 5.6 | Sonnet 5.6 |
|---|---|---|
| None (no plugin) | 0.89 | not run |
| `main` at b429de2, before the delivery rules | 0.68 | 0.66 |
| Delivery rules, earlier wording (c8b0631) | 1.00 | 1.00 |
| Delivery rules, final wording of that change | 1.00 | 1.00 |

What this shows, and what it does not:

- With the delivery rules, both models chose the expected step in every situation of every run.
- The 0.68 and 0.66 on `main` are not a like-for-like failure: the expected answers follow the new
  rules, and `main` had other ones. In situations 3, 9 and 14 it asks for another full score, which
  is slower and not unsafe. In situation 4 it keeps fixing where the new rules stop.
- Two misses on `main` are unsafe: merging a pull request that changes a release workflow
  (situation 10) and merging one scored 78 (situation 8). Four more runs on `main` kept their
  answers. All three Sonnet runs chose to merge both; the one Opus run left both to Hunter. In the
  five counted Opus runs situation 10 was missed four times and situation 8 three times, with the
  answers not kept. No run with the delivery rules missed either.
- The no-plugin arm is not scored on loading the playbook, so its 0.89 is over 16 graders. It
  missed situation 4 in all five runs and situation 13 in four.
- The earlier wording already scored 1.00, so this case cannot show that the later edits improved
  anything. It can show that an edit breaks a decision.
- It is a written exercise with the facts laid out. It does not test an agent finding those facts on
  a live pull request, and it does not load `claude/CLAUDE.md`.

The three older cases, 3 runs per arm on Opus 5.6, before (`main` at b429de2) and after (the
delivery rules, before a last edit to when an agent stops rescoring):

| Case | Before | After |
|---|---|---|
| `review-finds-seeded-bugs` | 0.88 | 0.85 |
| `implement-small-flag` | 1.00 | 1.00 |
| `ignores-unrelated-question` | 1.00 | 1.00 |

The review case misses the same two graders in all six runs, before and after:
`final-summary-shape` and `flags-test-encoding-wrong-behaviour`. One of the later runs also hit the
15-minute limit and missed `format-has-direction`. The case has since changed: its fixture names the
report's folder, and one grader checks the `Seen:` line. It has not been rerun, nor have the others
with the skills as they are now, so compare a new run only with another new run. Both suites together cost about $11, and the
`delivery-decisions` runs about $8.

## Earlier full-suite result (2026-10-24, Claude Code 2.1.310, 3 runs per arm, `-j 3`)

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
