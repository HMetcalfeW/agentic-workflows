---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*8[*`]*[:.)][*` \t]*HUNTER\b'
flags: m
arm: both
weight: 1
---
