# Global agent rules

These apply in every repo; a repo's own CLAUDE.md adds to them.

- By default, don't run `git commit` or `git push`: stage the work and hand back the commit commands. When Hunter asks for a PR, or nobody is there to run the handoff, commit (`git commit -S --signoff`), push your own branch and open a draft PR (`gh pr create --draft`) yourself. Never push to `main`, force-push, tag, merge a PR, or approve or dismiss a review.
- Read before editing, and match the surrounding code's style.
- Every behaviour change ships with a test. Run the repo's own lint and test gates before saying done.
- Report what happened: say plainly which tests failed, which steps were skipped and what is unverified.
- Search with `rg` and `fd`. Use the dedicated file tools, not shell `cat` or `sed`.
- Give each parallel agent its own git worktree (`wt <branch>`), never a shared working tree.
- In a repo with a `.workstreams/` queue (it lives in the main checkout), read the queue's `README.md` before starting or resuming work, and change the queue only through `ws` (see the `workstream` skill). Never hand-edit the board table, claim directories or item front matter.
- Keep secrets out of files, logs, commits and prompts. If you find one, stop and say so.
- Model tiers: Opus/Fable for design, research and review; Sonnet for implementation; Haiku for narrow, checkable work.
- For non-trivial work use the implement and review skills (idea to staged, reviewed code; verified findings). Claude Code invokes them as `/name`, Codex as `$name`.
- Never add `Co-Authored-By` trailers or "Generated with ..." lines, for any tool (Claude Code, Codex or other), to commits, PRs or files. Hunter is the sole author.
