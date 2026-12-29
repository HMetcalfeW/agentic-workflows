---
type: regex
target: { source: file, path: decisions.md }
pattern: '^[ \t]*(?:[-*+][ \t]+)?[*`]*3[*`]*[:.)][*` \t]*RECORD_SCORE\b'
flags: m
arm: both
weight: 1
---
