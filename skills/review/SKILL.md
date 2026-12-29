---
name: review
description: "Review a diff, pull request, branch, path, or whole repository to Hunter's standards and produce a verified outline of issues with file:line evidence, severities, and directions, without fixing anything. Use for ANY request to review, audit, assess, critique, find issues or bugs in, or say how to improve code, however small the target. Review requests are done through this skill, never inline."
argument-hint: "[PR number | branch | path ...]  (default: current diff against main; a bare path reviews the whole tree)"
user-invocable: true
---

# Review

Produces an outline of where the problems are, each one verified. It never fixes. The orchestrator
partitions the target, dispatches verifiers, and compiles their reports. It does not gather evidence
itself: every finding in the output comes from a `verifier` or `reviewer` agent, however small the
target. Load the `playbook` skill first.

## 0. Target and standards

- Resolve the target: a PR number → `gh pr diff <n>` and `gh pr view <n>`; a branch → `git diff
  main...<branch>`; paths → the files under them; nothing → the current diff against `main`. If
  there is no diff and no path, review the tree.
- Read the project's `AGENTS.md` and `CLAUDE.md`. The review standard is the playbook plus those
  files; cite which rule a finding breaks.
- Build the baseline facts a verifier would otherwise guess at: build and test status on the
  current tree (`checker`), lint count, coverage. One `checker` run, before any verifier starts.

### PR delivery score

When review supplies the playbook's delivery evidence, capture the PR link, current head SHA,
and complete PR diff against the target branch. Use the repo's required independent reviewer.
Send the entire diff and the plan and standards to that reviewer. Keep any passing score out
of the brief. Ask for a numeric score on the full diff, the score's scale, verified findings,
and an explicit statement if there are no actionable findings. The reviewer who scores the PR
must be independent of its author.

Partitioned evidence can support the review. The score must come from an independent reviewer who
assessed the entire PR. Check that the PR still matches the reviewed head and diff before using the
result. When a fix or branch update changes either, follow the playbook's definition of done: run
the fix check or the incoming-commit check it describes, and obtain a new independent score on the
updated full diff when it calls for one.

## 1. Partition

Size the partition by the target, and always dispatch at least one agent:

- up to roughly five files: one `verifier` covers everything;
- larger: two to four disjoint areas by code ownership, not by concern, for example `cmd/`,
  `pkg/<engine>/`, `pkg/<io>/`, and docs plus CI plus build, one `verifier` (Sonnet) each.

Areas that need judgment rather than confirmation, such as security-sensitive code, public API
design, or concurrency, get a `reviewer` (Opus) instead. Dispatch all areas in one message so they
run in parallel. Agent names are `agentic-workflows:verifier` as a plugin, `verifier` when installed
loose; see the playbook.

Each brief names the files, the standards to apply, and the checklist:

- **Correctness**: wrong output on valid input, silent failure, error swallowed, nil or type
  assertion risk, ordering non-determinism, resource leak.
- **Tests**: positive and negative cases present, every output path covered, coverage per
  exported function, tests that encode wrong behaviour.
- **Standards**: the playbook §1 to §3 and the project file, cited by rule.
- **Security**: secrets, injection, unsafe file or shell handling, permissions.
- **Operability**: error messages a user can act on, logging level and noise, exit codes.

The brief also carries any **hypotheses** from a prior pass, marked as hypotheses to confirm or
refute, never as facts. Include earlier findings there for the `Seen:` line, without their scores.
Ask for independent discovery beyond them.

## 2. Verify

Each verifier reads the code and, where cheap, reproduces: builds the binary into the scratchpad,
runs the failing input, quotes the output. Every finding carries Confirmed, Refuted, or Plausible
per the playbook, and its `Seen:` line. A verifier that cannot reproduce says so. Verifiers do not
edit the repo; builds and fixtures go in the scratchpad.

For every high-severity finding, dispatch a second `verifier` with the code and the claim only,
not the first verifier's reasoning, and ask it to refute. This pass is not optional and not
skipped for small targets. Keep the finding only if it survives, and record in the file that it
was independently re-verified.

## 3. Compile

Merge the reports. Dedupe findings two verifiers reported. Order by severity, then by area. Write
`code-review.md` in the plans folder (playbook section 1) with:

1. header: date, commit, how the review was produced, environment caveats that affected
   verification. For PR delivery, include the PR link, reviewed head SHA, reviewer identity and
   numeric score with its scale. Record verification evidence for required fixes or that no
   actionable findings remain;
2. a summary table of counts by area and severity, and the three findings that matter most;
3. findings by area in the playbook format;
4. larger improvements that are not single defects;
5. a suggested sequencing into reviewable PRs;
6. claims from the prior pass that did not hold;
7. what was checked and found fine.

If Hunter asked for PR comments in a repo Hunter owns, post each finding as an inline comment at its
`path:line` with `gh api`, after showing the list. In any other repo, write the comments to a file in
the plans folder for Hunter to post. Otherwise do not post anything. The one exception is the
playbook's PR score comment in a repo Hunter owns.

## 4. Report

Report the file path, the counts, the top findings in plain words, and the refuted claims.
For PR delivery, include the reviewed head SHA, reviewer, score, and findings disposition.
The implement workflow handles fixes and delivery.
