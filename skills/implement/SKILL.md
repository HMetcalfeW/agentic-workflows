---
name: implement
description: "Implement a code change end to end: takes an idea, feature request, bug, new flag, or plan file to tested, independently reviewed, staged code with a handoff, using tiered subagents that follow the playbook. Use for ANY request to add, implement, build, change, fix, refactor, wire up, or ship code in a repository, however small the change looks. Coding requests are done through this skill, never inline."
argument-hint: "<idea in a sentence> | <path to plan or design doc> | <issue number>"
user-invocable: true
---

# Implement

Carries an idea to staged code. The orchestrator (you, on the main model) plans the run and merges
results; subagents do the reading, building, checking, and reviewing. The orchestrator never writes
production code or verifies its own run. Load the `playbook` skill first; every rule below assumes
it. Agent names are `agentic-workflows:<role>` as a plugin and `<role>` when installed loose.

## 0. Frame

- Read the project's `AGENTS.md` and `CLAUDE.md` if present. They override the playbook.
- Restate the idea as one outcome sentence and a list of acceptance checks you can run. If the
  idea is materially ambiguous, meaning two readings lead to different code, ask Hunter one batched
  question now. Otherwise state your assumptions and continue.
- Decide the size. **Small** (one package, a handful of files, no public API change): skip the
  architect and parallel builders; one `builder` does it after a `scout` pass. **Large**: run
  every phase below.

## 1. Scout (Haiku, parallel)

Dispatch one to three `scout` agents, each with a disjoint question: where the feature lands, what
conventions the touched packages use, how tests and gates are run. Briefs follow the playbook
shape. Merge their maps; re-read any `file:line` you will rely on.

## 2. Design (Fable `architect`)

Brief the architect with the idea, acceptance checks, the merged map, and the playbook. It writes
`docs/plans/<slug>.md` containing:

- goal and non-goals;
- design, with the reasoning for choices that were not obvious;
- **work packages**: each with the exact files it owns, its spec, its acceptance command, and its
  dependencies on other packages. Packages that run in parallel must own disjoint files;
- test plan covering positive, negative, and every output path;
- risks and open decisions, each marked `needs Hunter` or `architect decided: …`.

Gate: if any item is marked `needs Hunter`, or the plan changes a public interface, a schema, or a
CLI flag, show Hunter the plan summary and stop until answered. Otherwise summarize the plan in
five lines and proceed.

## 3. Build (Sonnet `builder`s)

- Dispatch one builder per independent work package, up to four at once. Dependent packages wait
  for their prerequisites and receive the finished prerequisite's CHANGED list in their brief.
- Each brief: the plan section for that package, the files it owns, the acceptance command, the
  conventions from the scout map, and the playbook (preloaded). Nothing about other packages beyond
  their interfaces.
- A builder runs its own package tests before returning. It does not run the full suite; that is
  the checker's job.

## 4. Check (Haiku `checker`)

Run the project's full gates: lint, tests with coverage, build, in the order `AGENTS.md` names.
Return raw failures. Route each failure to the builder that owns the file, with the raw output,
per the playbook escalation rules (one retry, then one tier up, then stop). Cross-package failures
go back to the architect.

## 5. Review (Opus `reviewer`, fresh context)

Brief the reviewer with the diff (`git diff` of staged and unstaged changes), the plan file, and
the playbook. Not the builders' reports. It returns findings in the playbook format.
High-severity findings go back to the owning builder; medium and low are listed in the handoff
for Hunter to decide. One review round; a second only if a high finding's fix touched more than
its own package.

## 6. Handoff

- `git add` every file the run changed, and only those. Confirm with `git status --short`.
- Write the handoff using the playbook's section labels **verbatim and in this order**, each on its
  own line, uppercase, followed by a colon: `BUILT:`, `RAN:`, `COULD NOT RUN:`, `ASSUMPTIONS:`,
  `RISKS AND FOLLOW-UPS:`, `STAGED:`, `PASTE BLOCK:`. Write `none` under a section rather than
  omitting it. Do not rename, merge, or reorder them; Hunter's tooling greps for these labels. If
  the repo has a PR template, also write a filled `docs/plans/<slug>-pr.md` for `--body-file`.
- Report gates exactly as they ran. If a gate command failed to launch and an equivalent was run
  instead, say "`make test` could not run (<reason>); `go test ./...` passed" rather than "`make
  test` passes". The RAN and COULD NOT RUN sections are a record, not a summary.
- Do not commit or push, unless the playbook's Git rule lets you contribute directly. Then do it
  only after the gates pass and the review has no open high findings, and write the result under
  `PASTE BLOCK:`. End the turn with the handoff.

## Budget and stopping

Stop and report if: a package fails three times, the plan needs a decision marked `needs Hunter`,
the checker finds the baseline (before your changes) already red, or the run exceeds the budget
Hunter set. Never widen scope to make a gate pass; report the gate instead.
