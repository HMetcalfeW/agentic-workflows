---
name: writing
description: "Write or revise text that people outside the session will read, then test it on a cold reader who sees only the text. Use for READMEs, docs, reports and upstream project text, and when Hunter says a text is unclear or reads like AI. Not for commit messages, code comments or routine PR bodies."
argument-hint: "<file path> | <what to write and for whom>"
user-invocable: true
---

# Writing

For READMEs, docs, reports and upstream text. Not every PR body.

## 1. Name the reader

Write two sentences first: who reads this, and what they should know or do afterwards. You will
compare the cold reader's answer with them.

## 2. Draft

- Put the result or the request first.
- Use short sentences with one idea each. Split a sentence that needs several commas.
- Use plain words. Explain a term the reader may not know.
- Name things exactly: files, commands, products, versions.
- Cut what this reader does not need, including summaries that repeat and hedges at the end.
- Cut the marks of machine text: "not X but Y", lists padded to three, words such as "robust",
  "seamless", "leverage" or "crucial", bold on every line, and dashes joining clauses.

## 3. Check the facts

Check every claim, number, command and link against its source. Run the commands you tell the reader
to run, or say they were not run. A cold reader tests clarity, not truth.

## 4. Cold read

Start a fresh `general-purpose` agent, not a `reviewer`, which already knows our terms. Its brief
holds the full text, one line naming the kind of reader, and these questions. No goal, history or
summary. Tell it to open no file and to rewrite nothing.

1. In your own words, what does this say, and what are you asked to do?
2. Where did you get lost, read twice or guess? Quote the sentence. List every term the text
  uses without explaining it to this reader.
3. What did you need that is missing?

## 5. Fix and repeat

Compare answer 1 with step 1. Fix that gap and every quoted or missing item. Give the new text to
another fresh reader, since the last one has seen it.

Done when a reader states your point correctly and reports nothing that lost them. After three
reads, stop and show Hunter what still trips a reader.
