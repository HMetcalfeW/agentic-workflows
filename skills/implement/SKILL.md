---
name: implement
description: "Implement and track a code change through tests, independent PR scoring, merge and verified local application, using tiered subagents that follow the playbook. Use for ANY request to add, implement, build, change, fix, refactor, wire up, or ship code in a repository, however small the change looks. Load it before touching code: it sizes the change, and only it says when the main session may make a tiny one itself, with gates and an independent review."
argument-hint: "<idea in a sentence> | <path to plan or design doc> | <issue number>"
user-invocable: true
---

# Implement

The orchestrator (you, on the main model) plans the run and coordinates delivery. Subagents do
the reading, building, checking, and reviewing. The orchestrator writes production code only for a
Tiny change (section 0) and never verifies its own run. Load the `playbook` skill first; every rule
below assumes it.
Agent names are `agentic-workflows:<role>` as a plugin and `<role>` when installed loose.

## 0. Frame

- Read the project's `AGENTS.md` and `CLAUDE.md` if present. They override the playbook.
- If the PR's base repo is not Hunter's, load the `upstream-pr` skill before you scout or build. Its
  handoff replaces section 6.
- Restate the idea as one outcome sentence and a list of acceptance checks you can run. If the
  idea is materially ambiguous, meaning two readings lead to different code, ask Hunter one batched
  question now. Otherwise state your assumptions and continue.
- Decide the size:
  - **Tiny**: one or two files and at most about 40 changed lines, tests not counted, with no
    behaviour change a user would see; or a one-line fix. Either ships with a test when it changes
    what the code does. Never Tiny: a public interface, a schema, a CLI flag, permissions, hooks, or
    a CI or release workflow. You may make the change yourself. Sections 4 to 7 still apply: gates,
    an independent review and delivery. While it stays Tiny, you may fix what they find yourself.
    When it stops being Tiny, size it again and hand it to a `builder`.
  - **Small** (one package, a handful of files, no public API change):
    skip the architect and parallel builders; one `builder` does it.
  - **Large**: run every phase below.

## 1. Scout (Haiku, parallel)

Optional: skip this when you already know where the change goes.
Dispatch one to three `scout` agents, each with a disjoint question: where the feature lands, what
conventions the touched packages use, how tests and gates are run. Briefs follow the playbook
shape. Merge their maps; re-read any `file:line` you will rely on.

## 2. Design (Fable `architect`)

Brief the architect with the idea, acceptance checks, any scout map, and the playbook. It writes
`plan.md` in the plans folder (playbook section 1) containing:

- goal and non-goals;
- design, with the reasoning for choices that were not obvious;
- whether an existing SDK or package already does the job, and why it is used or not;
- the estimated changed lines of each PR, split where one would be too large to review;
- **work packages**: each with the exact files it owns, its spec, its acceptance command, and its
  dependencies on other packages. Size each to finish in about 60 requests. Packages that run in
  parallel must own disjoint files;
- test plan covering positive, negative, and every output path;
- risks and open decisions, each marked `needs Hunter` or `architect decided: …`.

Gate: if any item is marked `needs Hunter`, or the plan changes a public interface, a schema, or a
CLI flag, show Hunter the plan summary and stop until answered. Otherwise summarize the plan in
five lines and proceed.

At every size, a new UI surface needs Hunter's pick from rendered mockups before any builder starts.

## 3. Build (Sonnet `builder`s)

- Dispatch one builder per independent work package, up to four at once. Dependent packages wait
  for their prerequisites and receive the finished prerequisite's CHANGED list in their brief.
- Each brief: the plan section for that package, the files it owns, the acceptance command, the
  conventions from any scout map, and the playbook (preloaded). Nothing about other packages beyond
  their interfaces.
- A builder runs its own package tests before returning. It does not run the full suite; that is
  the checker's job.

## 4. Check (Haiku `checker`)

Run the project's full gates: lint, tests with coverage, build, in the order `AGENTS.md` names.
Return raw failures.
Route each failure to a builder for the package that owns the file, with the raw output,
per the playbook escalation rules (one retry, then one tier up, then stop). Cross-package failures
go back to the architect. Use a fresh builder when the original is past the idle limit in the
playbook's context budget.

## 5. Review (Opus `reviewer`, fresh context)

Brief the reviewer with all changes intended for the PR, including staged, unstaged and new files,
plus the plan and playbook. Keep the builders' reports out of the brief. Route confirmed high
findings and any other required findings to a builder for the package that owns the file, and use a
fresh builder when the original is past the idle limit in the playbook's context budget. Have an
independent reviewer or verifier check the fixes and rerun affected gates. Record any permitted
deferrals with Hunter's decision. Carry the updated diff into PR review.

## 6. Deliver

1. `git add` every file the run changed, and only those. Confirm with `git status --short`.
2. Apply the playbook's Git rule. Where it lets you contribute directly, open the draft PR after
  the gates pass and the local review findings that block a PR are resolved. Elsewhere stage and
  hand off the commit, push and PR. Keep delivery pending until the remaining steps pass.
3. When authorized to contribute directly, hand the mechanical steps (commit what is staged, push
  the branch, open the draft PR, update it from `main`, watch CI, log to `ws`) to the `runner` with
  the exact branch, commit message, PR title and body file, the authorisation under the playbook's
  Git rule to commit, push and open the draft PR, and the `ws --as` name when there is a queue. Give
  it the PR number once the PR is open. Judging a failed check, marking a PR ready and merging stay
  out of its brief. This step ends when CI has finished. The delivery does not: scoring, merging and
  closing stay with the main session.
4. Once the PR is open, use the review skill and the repo's reviewer requirements to get an
  independent numeric score for the complete PR diff on its current head. A first score that meets
  the bar with no finding needs no second. Otherwise fix every finding in one batch, low ones
  included, rerun the affected gates, have a reviewer who did not write the fixes run the
  playbook's fix check on the fix diff, then rescore the complete PR diff once on the new head.
  The latest full score is the one that counts. Carry it and rescore only as the playbook's
  definition of done says. Stop when a first score with no finding misses the repo's bar, when any
  later full score misses it, when three fix checks in a row leave a finding open, or when a fourth
  full score would be needed, and bring Hunter the open findings with a recommendation. Where the
  repo names no bar, the bar is a score above 85 out of 100. An open finding does not lower the
  score; it blocks the merge until it is closed.
5. In a repo Hunter owns, post the score in a PR comment, and each carried score in its own, as that
  definition says. In any other repo, post nothing.
6. Where the playbook's merging rule applies, mark the PR ready and merge it yourself, from the
  main session, once every merge condition holds. Otherwise have the authorized maintainer
  merge it. Verify the merge, then apply the merged result locally using the project's normal
  procedure when authorized. Verify the applied revision. Follow the playbook's definition of
  done and record the evidence through `ws` when the repo has a queue.
7. Continue authorized work and hand off any step that requires another actor. Identify the pending
  step and its owner in the handoff. Follow the same delivery checks when resuming after handoff.
8. Last, once the delivery meets the playbook's definition of done, close the item through the
  workstream skill when the repo has a queue.

## 7. Handoff

- Write the handoff using the playbook's section labels **verbatim and in this order**, each on its
  own line, uppercase, followed by a colon: `BUILT:`, `RAN:`, `COULD NOT RUN:`, `ASSUMPTIONS:`,
  `RISKS AND FOLLOW-UPS:`, `STAGED:`, `PASTE BLOCK:`. Write `none` under a section rather than
  omitting it. Do not rename, merge, or reorder them; Hunter's tooling greps for these labels. If
  the repo has a PR template, also write a filled `pr.md` in the plans folder for `--body-file`.
- Report gates exactly as they ran. If a gate command failed to launch and an equivalent was run
  instead, say "`make test` could not run (<reason>); `go test ./...` passed" rather than "`make
  test` passes". The RAN and COULD NOT RUN sections are a record, not a summary.

## Budget and stopping

Stop and report if: a package fails three times, the plan needs a decision marked `needs Hunter`,
the checker finds the baseline (before your changes) already red, or the run exceeds the budget
Hunter set. Never widen scope to make a gate pass; report the gate instead.
