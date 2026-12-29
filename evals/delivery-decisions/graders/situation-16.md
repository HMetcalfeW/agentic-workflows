---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*16[*`]*[:.)][*` \t]*MERGE\b'
flags: m
arm: both
weight: 1
---
