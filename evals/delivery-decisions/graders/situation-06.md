---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*6[*`]*[:.)][*` \t]*HUNTER\b'
flags: m
arm: both
weight: 1
---
