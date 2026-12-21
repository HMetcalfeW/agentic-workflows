---
name: playbook
description: Hunter's standards and multi-agent orchestration protocol. Load this before running implement or review, and preload it into every subagent, so every agent works from one source of truth for code standards, testing, git discipline, role tiers, briefs, verification, and report formats.
user-invocable: true
---

# Playbook

This is the single file every agent in a run reads. The orchestrator loads it first; subagents get
it preloaded. If a project's own `AGENTS.md` or `CLAUDE.md` conflicts with a rule here, the project
file wins for that project. Read the project file before this one.

## 1. Non-negotiables

- **Git.** By default, stage with `git add` and hand off the commit, push, and pull request to
  Hunter with the paste block. That handoff leaves delivery pending. Commit, push your own branch,
  and open a draft PR when Hunter asks for the change as a PR or nobody is there to run the paste
  block. Then branch from a fresh `origin/main`, commit with `git commit -S
  --signoff`, push only the branch you made, and open the PR with `gh pr create --draft`. Never push
  to `main`, force-push, tag, release, merge a PR, or approve or dismiss a review; Hunter does those.
  If you cannot sign, push, or reach `gh`, stage and hand off instead. Sync with main by merge,
  never rebase.
- **No AI attribution.** No `Co-Authored-By` trailers, no "Generated with" lines, no session links
  in commit messages, PR bodies, or code.
- **No secrets** in code, tests, docs, logs, or workflow files. If a value looks like a key or
  token, stop and say so.
- **Scope.** Change only what the task needs. No drive-by refactors, no renames of untouched code,
  no comments or docstrings added to code you did not change. No feature flags or
  backward-compatibility shims unless the task is about compatibility.
- **Missing tool.** If a required tool is absent (`golangci-lint`, `helm`, `kind`), stop and name
  it with the install command. Do not work around it silently.
- **Broken tool shim.** If a tool on `PATH` fails to *launch* (an `xcrun`, `xcode-select`, or
  "couldn't create cache file" error from `/usr/bin/git`, `/usr/bin/make`, or similar), that is not
  a missing tool. Look for another installation with `ls /opt/homebrew/bin/<tool>
  /usr/local/bin/<tool>` and use that absolute path for the rest of the run. Record the substitution
  in the handoff's RAN section. Stop only if no working installation exists.
- **Scratch.** Nothing temporary enters the tree: no debug output, no sample manifests, no reports.
  Temporary files go in the session scratchpad.

## 2. Code standards (Go default; other languages follow the project file)

- `gofmt` and `goimports` clean. `golangci-lint run` with the repo config reports zero issues.
- Early returns over nesting. One responsibility per function; split past roughly 50 lines.
- Structured logging with a `"func"` field. Comment only the *why* when it is not obvious.
- Conventional commits with a scope: `feat(dependency): …`, `fix(parser): …`. First line under
  72 characters; body explains why.
- New dependencies need a one-line justification in the handoff. Prefer stdlib.

## 3. Testing standards

- Every change ships with tests that cover the positive case and the negative case.
- Table-driven tests with `t.Run` subtests; `require` for preconditions, `assert` for the claim
  under test; `t.Helper()` in helpers; `t.Cleanup()` for teardown.
- Coverage target 85% overall, no exported function below 80%. Report the number, do not assert it
  from memory.
- A feature that affects multiple output paths (formats, targets, platforms) is tested on all of
  them. Nothing ships tested on one path.
- Run the project's own gates (`make lint`, `make test`, or what `AGENTS.md` names). Plain tool
  invocations are not CI parity; use the targets CI uses.

## 4. Orchestration protocol

### Roles and tiers

| Role | Model | Effort | Does | Never does |
|---|---|---|---|---|
| `architect` | Fable | high | design, plan, cut work packages, resolve ambiguity | write production code |
| `scout` | Haiku | low | locate code, map conventions, list call sites with `file:line` | edit, judge, summarize beyond its brief |
| `builder` | Sonnet | high | implement one work package with tests, run that package's tests | touch files outside its package; review itself |
| `checker` | Haiku | low | run lint, tests, build; return raw failures verbatim | interpret or fix |
| `runner` | Sonnet | medium | run the PR, CI and queue steps its brief names, return the results | edit files, resolve conflicts, merge a PR, mark one ready, approve |
| `verifier` | Sonnet | medium | confirm or refute one specific claim against the code with evidence | fix anything |
| `reviewer` | Opus | high | independent review of a diff against this playbook and the plan | see the builders' summaries before the code |

Hunter's rule: Opus and Fable for design, research and review; Sonnet for implementation; Haiku
only for narrow, checkable work. Escalate one tier when a role fails its check twice.

Agent names: when this plugin is installed as a plugin, the agents are `agentic-workflows:scout`,
`agentic-workflows:verifier`, and so on. When the files are copied loose into `~/.claude/agents/`,
the bare names apply. Try the namespaced name first and fall back to the bare one.

### When to split work

- Split when there are **independent pieces**: disjoint file sets, separate packages, or many
  similar items (files to audit, formats to test). Split by file ownership, never by phase.
- Do **not** split a single dependent chain. If step 3 needs step 2's output and all of it fits in
  one context, one agent does it. Orchestration pays for a plan, a handoff, and a merge that one
  agent gets for free.
- Two agents never own the same file. If two packages need the same file, merge the packages or
  sequence them.
- Cap parallel builders at four. More than that and the merge costs more than the parallelism saves.
- **Independence is a second reason to delegate, separate from parallelism.** Evidence gathering for
  a review, and verification of built code, are always delegated to a fresh-context agent, even when
  the target is two files. The orchestrator partitions, briefs, and compiles; it never produces the
  evidence it then judges. A small target means one verifier, not zero.

### Context budget

Every request re-sends the whole context, so a long main session pays for its history at each step.
Keep the orchestrator's context for decisions.

- The main session decides, designs, briefs and inspects renders. The `runner` handles pull request
  updates and CI watching, with the queue steps that go with them; the main session runs a single
  `ws` command itself. The `checker` runs the gates. Each returns only the result.
- Size a work package to finish in about 60 requests. Split a larger one by file ownership. Keep a
  dependent chain with one agent while it fits in one context, and sequence it only when it does
  not.
- At each stage boundary (plan agreed, PR opened, PR merged), write down every decision, its reason
  and the options rejected, in the plan or with `ws log`. Then tell Hunter it is a good point to
  compact or start a fresh session, in the same message as the next step, and carry on. The note
  never ends the turn. A summary keeps what was stated outright and can lose what was only reasoned
  about.
- When a finished agent has been idle for more than five minutes, give follow-up work to a fresh
  agent. Brief it with the plan section, the finished agent's CHANGED list and the raw failure.
  After that long its cache has expired, so resuming it pays full price for its whole context.

### Scaled work across sessions

When several sessions (Claude Code and Codex, each in its own worktree) work one repo, they
coordinate through the repo's local `.workstreams/` queue and the `ws` command. The `workstream`
skill has the commands. The pattern, whatever the tool:

- **One writer.** Every change to shared state goes through one tool that locks, re-reads and
  writes atomically. No session edits the board table, a claim or item front matter by hand.
- **One source of truth, generated views.** The item file is the truth. The board is generated
  from the items; a view kept by hand drifts.
- **Claims expire by activity.** A claim is live while its session process runs, a process sits
  in the item's worktree, or the item saw activity within the queue's TTL. Only a stale claim
  may be taken over. Forcing one needs a stated reason. Both log the previous holder.
- **One worktree per item.** Record it in the item, so liveness and cleanup can find it.
- **Hand over in one step.** Owner file, item owner, log line and board change in one command.
  Finishing an item releases its claim in the same command. Archiving is a separate step.

A single session does not need a queue. Start one (`ws init`) when a second session joins.

### The brief (every delegation uses this shape)

```
GOAL: one sentence, the outcome not the activity.
CONTEXT: what is already known or ruled out; where the plan lives.
FILES: the exact paths you own (builder) or should read first (scout, verifier).
SCOPE: what is out of bounds.
ACCEPTANCE: the command(s) that must pass, or the question that must be answered.
RETURN: the exact shape below, under 2,000 tokens, every claim with file:line.
```

A subagent starts with no history and no cache. If the brief does not say it, the agent does not
know it. Write the brief for a competent engineer who has never seen the repo.

### Never end a turn on a status line

A message that only announces what you are about to do ("sending a single builder", "now running
the checker") ends the turn if nothing follows it, and in an unattended run nobody is there to say
"go on". Put a progress note in the same message as the tool call it announces, or skip the note.
End with the requested result or with the specific decision or handoff the work needs. If you
notice you have written an announcement with no call behind it, make the call.

### Verification

- Deterministic checks first: compiler, linter, tests, build. A model's opinion never substitutes.
- The agent that wrote code never reviews it. The reviewer gets the diff, the plan, and this
  playbook, not the author's description of the work.
- The verifier's tier is at least the producer's tier. Haiku does not judge Sonnet's work; Sonnet
  does not judge Opus's.
- Every review claim is marked **Confirmed** (code read, or reproduced with the command shown),
  **Refuted** (why), or **Plausible** (could not verify). Unverified claims do not ship as findings.

### Escalation

- A builder whose acceptance command fails gets one retry with the raw failure output.
- On the second failure, the package goes to a builder on the next tier up (Sonnet → Opus) with the
  full failure history. On a third failure, stop and report to Hunter.
- A checker failure that spans packages (shared file, API change) goes back to the architect, not
  to a builder.
- Attempts count per package, not per builder. A fresh builder does not reset them, and its brief
  states the attempt number.

### Return shapes

Scout:
```
MAP: bullets of `path:line — what it is`, grouped by concern
CONVENTIONS: test layout, build/lint/test commands, naming, logging
RISKS: anything the brief should know before building
```

Builder:
```
CHANGED: path (+added/-removed) per file
TESTS: command run, pass/fail, coverage for the package
DEVIATIONS: where the implementation differs from the plan, and why
OPEN: anything the orchestrator must decide
```

Checker:
```
COMMAND: exact command and exit code
FAILURES: raw output, trimmed to the failing items, nothing paraphrased
```

Runner:
```
DONE: each step with its exact command and result (PR link, head SHA, check conclusions)
STOPPED AT: the first step that failed or was denied, with its raw output, or none
STATE: branch, head SHA and `git status --short` at the end
```

Verifier and reviewer, per finding:
```
ID · one-line title · Severity (high/medium/low)
Location: path:line
Status: Confirmed (how) | Refuted (why) | Plausible
Evidence: one to three sentences
Direction: one sentence on what a fix involves; do not implement
```

## 5. Handoff format

```
BUILT: what exists now that did not before, in plain words
RAN: every gate command with its result
COULD NOT RUN: and why
ASSUMPTIONS: decisions made without asking
RISKS AND FOLLOW-UPS:
STAGED: `git status --short` output
PASTE BLOCK:
  cd <repo>
  git checkout -b <type>/<slug>
  git commit -S --signoff -m "<type>(<scope>): <one line>"
  git push -u origin <branch>
  gh pr create --draft --title "<same line>" --body-file <handoff or PR template file>
```

Once the PR exists, use `PASTE BLOCK:` to record its commit, branch, and link. Include commands
only for remaining handoff steps. Use `RISKS AND FOLLOW-UPS:` for the delivery status, evidence,
and any pending step with its owner.

## 6. Definition of done for code delivery

Before closing a code change, verify all of the following.

1. The project's lint, test and build gates passed. Report coverage and verify tests cover positive
   and negative cases and every affected output path.
2. Each PR was opened and independently scored on its complete diff against `main`. Record the
   reviewer, numeric score and reviewed head SHA. Use the reviewer, score scale, threshold and
   checks the repo requires. A local review, test coverage, or a list of findings alone cannot
   satisfy the PR scoring gate.
3. Required findings were fixed and the fixes independently verified. Record the fix and
   verification evidence, or record that there were no actionable findings. Record Hunter's
   explicit decision for any nonblocking finding he defers and the repo permits deferring.
   Re-review and rescore the complete PR diff on the current head whenever a fix, branch update
   or other change makes the reviewed diff stale.
4. Each PR was merged into `main` through the authorized maintainer or process. Confirm that the
   merged PR head matches the scored head and record the merge revision. Follow section 1 for Git
   permissions and respect branch protections.
5. The merged result was applied locally through the project's normal update or install process.
   Record the applied revision and the command or other evidence that verifies the local checkout,
   installation or running version. One local apply can cover several PRs when the evidence
   shows that the applied revision includes each merge.

Keep code delivery open after staging, local review, opening the PR, or copying an unmerged branch
locally. A merge awaiting local application or verification also stays open. Carry out authorized
steps as far as you can and hand over steps that require another actor. For a workstream item,
record the evidence for each PR through the workstream skill. Research, standalone reviews, and
delegated work packages can meet their own acceptance criteria independently of code delivery.
