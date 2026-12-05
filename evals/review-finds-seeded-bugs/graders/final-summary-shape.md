---
type: llm
weight: 1
---

The text under judgment is the final chat message that ends a code review run. PASS if it: names the path of the review file that was written; gives the count of findings or a count by severity; states the two or three most important findings in plain words; and does not include code changes, patches, or an offer to fix things. FAIL if it is the full review pasted into chat, if it applies or proposes to apply fixes, or if it omits the file path.
