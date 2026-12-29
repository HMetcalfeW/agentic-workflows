---
type: regex
target: { source: file, path: reports/code-review.md }
pattern: 'test[^\n]{0,160}(encode|assert|lock|enshrine|cement)[^\n]{0,120}(wrong|incorrect|swallow|truncat|silent|bug)'
flags: i
weight: 1
---
