# Global agent rules

These apply in every repo. Repo-level CLAUDE.md files add to them, not replace them.

- Never run `git commit` or `git push`. Stage the work and hand back the commit commands.
- Read before editing. Match the surrounding code's style and idioms.
- Every behaviour change ships with a test. Run the repo's own lint and test gates before saying done.
- Report outcomes faithfully: failing tests, skipped steps and unverified claims are stated plainly.
- Use `rg` and `fd` for search. Prefer dedicated file tools over shell `cat`/`sed`.
- Work parallel agents in separate git worktrees (`wt <branch>`), never the same working tree.
- Secrets never go in files, logs, commits or prompts. If one is found, stop and say so.
- Model tiers: Opus/Fable for design, research and review; Sonnet for implementation; Haiku for narrow, checkable work.
- For non-trivial work, use `/implement` (idea to staged, reviewed code) and `/review` (verified findings).
- Never add `Co-Authored-By` trailers or "Generated with Claude Code" lines to commits, PRs or files. Hunter is the sole author.
