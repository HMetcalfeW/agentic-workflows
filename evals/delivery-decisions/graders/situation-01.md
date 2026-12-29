---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*1[*`]*[:.)][*` \t]*CHECK_FIXES\b'
flags: m
arm: both
weight: 1
---
