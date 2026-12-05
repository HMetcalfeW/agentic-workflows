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
refute, never as facts. Ask for independent discovery beyond them.

## 2. Verify

Each verifier reads the code and, where cheap, reproduces: builds the binary into the scratchpad,
runs the failing input, quotes the output. Every finding carries Confirmed, Refuted, or Plausible
per the playbook. A verifier that cannot reproduce says so. Verifiers do not edit the repo; builds
and fixtures go in the scratchpad.

For every high-severity finding, dispatch a second `verifier` with the code and the claim only,
not the first verifier's reasoning, and ask it to refute. This pass is not optional and not
skipped for small targets. Keep the finding only if it survives, and record in the file that it
was independently re-verified.

## 3. Compile

Merge the reports. Dedupe findings two verifiers reported. Order by severity, then by area. Write
`docs/code-review.md` in the repo (untracked; Hunter decides whether it is committed) with:

1. header: date, commit, how the review was produced, environment caveats that affected
   verification;
2. a summary table of counts by area and severity, and the three findings that matter most;
3. findings by area in the playbook format;
4. larger improvements that are not single defects;
5. a suggested sequencing into reviewable PRs;
6. claims from the prior pass that did not hold;
7. what was checked and found fine.

If Hunter asked for PR comments, post each finding as an inline comment at its `path:line` with
`gh api`, after showing the list. Otherwise do not post anything.

## 4. Report

End the turn with the file path, the counts, the top three findings in plain words, and the
refuted claims. Offer nothing else. Fix nothing unless Hunter names the items.
