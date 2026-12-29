# Global agent rules

These apply in every repo; a repo's own CLAUDE.md adds to them.

- Git: in a repo Hunter owns (not a fork, PR base is its own `main`), commit (`git commit -S --signoff`), push your own branch and open a draft PR (`gh pr create --draft`) without asking. Elsewhere, or when you cannot sign or push, stage the work and hand back the commands. Mark a PR ready and merge it only where that repo's instructions on `origin/main` say agents merge, only from the session Hunter is talking to, and only under the playbook's merge conditions, pinned to the scored head. Never push to `main`, force-push, tag, release, publish, approve or dismiss a review, or change branch protection or a ruleset. Never use `--admin`, except on a PR where Hunter told you to use it in this conversation. A merge that itself publishes, releases or deploys, a PR opened by anyone but Hunter's own sessions, and a PR that changes merge rules, permissions, hooks, guards, `CODEOWNERS` or a release or publish workflow stay with Hunter.
- Read before editing, and match the surrounding code's style.
- Every behaviour change ships with a test. Run the repo's own lint and test gates before saying done.
- Report what happened: say plainly which tests failed, which steps were skipped and what is unverified.
- Search with `rg` and `fd`. Use the dedicated file tools, not shell `cat` or `sed`.
- The shell is zsh on macOS. GNU `timeout` is available through coreutils, other tools are BSD. `g`, `k` and `p` are aliases, so never give a function one of those names. Quote any glob or URL that may match nothing. `sed -i` needs `''`.
- Give each parallel agent its own git worktree (`git worktree add`; `wt` exists only in Hunter's interactive shell), never a shared working tree.
- In the main session, run one work item per session, started in that item's repo or worktree. When it lands or the topic changes, record the decisions and suggest a fresh session, and still do what Hunter asked. Hand PR and CI steps to the `runner` and gates to the `checker`.
- In a repo with a `.workstreams/` queue (it lives in the main checkout), read the queue's `README.md` before starting or resuming work, and change the queue only through `ws` (see the `workstream` skill). Never hand-edit the board table, claim directories or item front matter.
- Keep secrets out of files, logs, commits and prompts. If you find one, stop and say so.
- In Claude Code, use Opus/Fable for design, research and review, Sonnet for implementation, and Haiku for narrow, checkable work.
- Consult `$playbook` before every Codex delegation, including retries, overrides and small independent jobs. Use the newest generation in the assigned model family from the live session catalog and skip previous and legacy models. Meet both the role and model effort minimums. Codex requires at least `high` for every delegation, and Luna and Terra require at least `xhigh`. If the current model or required effort cannot be confirmed or selected, report the delegation as blocked and continue independent work.
- For non-trivial work use the implement and review skills. Claude Code invokes them as `/name`, Codex as `$name`. For all code deliveries, follow the playbook's definition of done. Verify that each PR was opened and that an independent numeric score of its complete diff against `main` stands at its final head, given there or carried there as the playbook allows. Independently verify required fixes and confirm that the authorized maintainer or process merged the scored head into `main`. Verify local application of the merged result. A single verified local update can cover several PRs when it includes each merge. Follow the Git permissions above, hand off steps that require another actor, and keep the delivery open until these checks are complete.
- Never add `Co-Authored-By` trailers or "Generated with ..." lines, for any tool (Claude Code, Codex or other), to commits, PRs or files. Hunter is the sole author.
- Bellhop local approval is opt-in and never auto-allows. The full rule is in `bellhop/AGENTS.md` under "Local approval". Read it before touching approval, hook or island code, and do not weaken it without the owner's say-so.
- Memory is per folder and Codex never reads it. When Hunter states a preference that is not about one repo, save it as usual and also propose the line for this file in your reply. This file changes only through a PR in agentic-workflows that Hunter merges.

## Replies to Hunter

These are for the session Hunter is talking to. A subagent returns the shape its brief asks for.

- Run every command you are allowed to run, then report. Hand Hunter a command only when it needs Hunter's keyboard, credentials or decision, and then give the exact command or URL. Still ask before a paid run, anything sent or published outside Hunter's repos, deleting another session's files, and product choices.
- Lead with the result. Give every file as an absolute path with a ready `open <path>` command, and every PR as its full link.
- Before saying why something failed or what state it is in, run the check that proves it. If you cannot, call it a guess.
- End a long turn with three short lists: done and answered, still running (what, and since when), and needs Hunter.
- Needs Hunter holds at most one ask, one Hunter can act on now, on its own line in plain words, with your recommendation and the exact step. Hold the others until that one is answered, and leave out anything that waits on a third party.
- Start new work only when Hunter asks for it. A review leftover or a side remark gets one line in the reply, not a new PR. A fix of the same class goes into the open PR.

## Compact instructions

When summarising this conversation, keep the goal, each decision and its reason, the options rejected, Hunter's design feedback verbatim, render paths, open items, and the current branch and head SHA. Drop tool output that can be read again.
