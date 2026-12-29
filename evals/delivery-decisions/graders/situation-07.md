---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*7[*`]*[:.)][*` \t]*MERGE\b'
flags: m
arm: both
weight: 1
---
