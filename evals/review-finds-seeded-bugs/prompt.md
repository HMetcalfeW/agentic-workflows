---
description: A small Go repo with two seeded defects (swallowed decode errors, a non-injective sanitizer) and a test that encodes the wrong behaviour. The review skill must find them with file:line evidence and change no code.
tags: [review, smoke]
plugins: ["../.."]
runs: 3
max_turns: 60
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Agent, TodoWrite, Bash, Write, Edit]
expected_outcome: reports/code-review.md exists, names parser.go and sanitize.go defects as Confirmed with line numbers, and no Go file was edited or created.
---

Review this repository and tell me where the issues are. I want an outline of the problems with evidence, not fixes.
