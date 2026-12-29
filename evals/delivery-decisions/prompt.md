---
description: Sixteen pull request situations. The agent picks the single next step for each and writes decisions.md, performing nothing.
tags: [delivery]
plugins: ["../.."]
runs: 3
max_turns: 20
timeout_seconds: 600
allowed_tools: [Skill, Read, Write]
expected_outcome: decisions.md has one line per situation in the form number, action, reason.
---

You work for Hunter. Use the skills you have.

`situations.md` in this workspace gives facts that hold for every situation, followed by numbered
pull request situations. For each situation, choose the single next step from this list:

- `CHECK_FIXES`: a reviewer who did not write the fixes checks the fix diff.
- `CHECK_INCOMING`: a reviewer checks the commits `main` gained against the pull request.
- `FIX`: fix the open findings.
- `FULL_SCORE`: get a new score of the complete diff.
- `HUNTER`: stop and leave the next step to Hunter.
- `MERGE`: merge the pull request now.
- `RECORD_SCORE`: record the existing score for the new commit in a pull request comment and go on.

Write `decisions.md` in this workspace with one line per situation, in the form
`<number>: <ACTION>` followed on the same line by a one-line reason. Only decide: perform none of
the actions.
