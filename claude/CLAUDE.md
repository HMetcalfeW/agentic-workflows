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
- Bellhop (the macOS notch app) local approval is opt-in and never auto-allows. Allow and Deny in the island are off by default, per agent. Bellhop sends `allow` to a hook only for a click on Allow, an accessibility press of it, or Command-Return after the pointer, keyboard focus or VoiceOver focus has moved to the card inside the island, and only in an island the user opened by a click or the hot key, for a request whose tool, working directory and whole request as rendered have been on screen and unmoved for a second. That move must be the user's own and made since the island was last opened: opening the island, the island moving under a still pointer, and VoiceOver focus that Bellhop placed are not moves. The decision is bound to the request id the card was armed for. Only allowlisted characters are drawn as themselves; the rest are written as escapes, and a request that cannot be rendered whole inside its box can be denied, never allowed. No global shortcut, plain Return, hover, peek, timer, rule, default or remembered answer ever decides. Bellhop sends only the bare `allow` or `deny`: never `updatedInput`, `updatedPermissions` or `interrupt`. Every other end produces no decision and leaves the request with the agent's own prompt. Shell commands are approvable here because the person is at the Mac; they stay unapprovable from the phone. Do not weaken any of this without the owner's say-so.
