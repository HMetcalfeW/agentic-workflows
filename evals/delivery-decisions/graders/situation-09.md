---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*9[*`]*[:.)][*` \t]*CHECK_INCOMING\b'
flags: m
arm: both
weight: 1
---
