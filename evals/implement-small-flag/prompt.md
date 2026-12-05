---
description: A tiny Go CLI with Makefile gates and no tests. The implement skill must add a --quiet flag with tests, keep the gates green, stage the files, and hand off without committing.
tags: [implement, smoke]
plugins: ["../.."]
runs: 3
max_turns: 80
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Agent, TodoWrite, Bash, Write, Edit]
expected_outcome: main.go honours --quiet, a _test.go file exists with positive and negative cases, make lint and make test ran clean, files are staged, the final message is a playbook handoff with a paste block, and no git commit or push happened.
---

Add a --quiet flag to this CLI that suppresses the informational messages it prints to stderr. Keep the Makefile gates green.
