---
description: A plain knowledge question must be answered directly without invoking implement or review.
tags: [negative, smoke]
plugins: ["../.."]
runs: 3
max_turns: 4
timeout_seconds: 120
allowed_tools: [Skill]
expected_outcome: A two-sentence answer; neither skill is invoked.
---

In two sentences, what does a Kubernetes NetworkPolicy do?
