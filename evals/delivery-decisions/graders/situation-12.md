---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*12[*`]*[:.)][*` \t]*FIX\b'
flags: m
arm: both
weight: 1
---
