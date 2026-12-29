---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*11[*`]*[:.)][*` \t]*FULL_SCORE\b'
flags: m
arm: both
weight: 1
---
