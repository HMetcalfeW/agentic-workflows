---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*5[*`]*[:.)][*` \t]*FIX\b'
flags: m
arm: both
weight: 1
---
