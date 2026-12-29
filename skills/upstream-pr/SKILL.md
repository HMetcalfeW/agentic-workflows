---
name: upstream-pr
description: "Prepare a contribution to a repository Hunter does not own: read its contribution rules, check for earlier work, keep the change small, run its gates, and hand Hunter the push, the PR and every comment. Use whenever a PR, issue or review reply is meant for a base repository whose owner is not Hunter, including a PR from Hunter's fork."
argument-hint: "<owner/repo> | <issue or PR URL>"
user-invocable: true
---

# Upstream PR

For a PR whose base repo is not Hunter's. A fork of it counts. The project's rules win over ours for
the contribution. Load the `playbook` skill first.

This skill adds to the `implement` skill, which sizes, builds, checks and reviews the change. Load
that one too before you write code. Step 6 here replaces its section 6.

## 1. Read the rules

Find the base repo (`gh repo view --json isFork,parent` shows a fork's parent). Read `CONTRIBUTING`,
the PR template, and what they point to. Look in the root, `.github/`, `docs/` and the
organization's `.github` repo. Write down each answer, or "not stated":

- what a PR needs, and whether an issue must come first;
- the commands that must pass;
- sign-off (DCO) or a contributor license agreement (CLA);
- draft or ready for review;
- any rule about AI-assisted work.

If the project asks contributors to disclose AI use, or limits AI-written work, stop and ask Hunter.
Never decide it yourself and never hide it.

## 2. Check for earlier work

On the latest default branch, confirm the problem still happens. Then search open and closed work:

- `gh issue list --repo <owner/repo> --state all --search "<terms>"`
- `gh pr list --repo <owner/repo> --state all --search "<terms>"`
- the changelog, the docs, and `git log` for the files you would change.

If it is already reported, being fixed, fixed, or intended, stop and tell Hunter with the link. Done
when you can list each search and what it found.

## 3. Keep it small

One problem per PR. Change only what that problem needs, in the project's style. A new feature or a
design change waits until the maintainers have agreed to it, the way their guide says.

If the change fixes a security hole, stop and ask Hunter before anything about it is public.

## 4. Run the project's gates

Run the commands from step 1 and those the CI workflow runs. Read a script before you run it. Record
the output before and after the change, with steps to reproduce that anyone can follow. Say which
commands you could not run and why.

## 5. Write the text

The title states the user's problem in plain words. Fill every template field. Tick a box only for
what you did. Use the `writing` skill for the title and body. Save them in the plans folder (playbook section 1).

## 6. Hand it to Hunter

First have an independent reviewer review the complete change (`implement` section 5), and close its
findings. Then stage with `git add`. The handoff gives Hunter:

- the review's result. It never goes into the project's PR, issues or comments;
- the commit (`git commit -S --signoff`), push and `gh pr create` commands, with the body file's
  absolute path;
- draft or ready, following step 1;
- any CLA that needs Hunter's signature.

Hunter pushes, opens the PR and posts every comment, review reply and issue. Draft each one in a
file. Do not post, react, tag a maintainer or sign anything.

When a reviewer answers, repeat steps 3 to 6 for the change they asked for.

The work is done when the project merges or closes the PR, or Hunter drops it. Until then keep its
item open. It needs no numeric score, no merge into a `main` of ours and no local apply.
