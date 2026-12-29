---
name: workstream
description: "Coordinate parallel Claude Code and Codex sessions through a repo's local `.workstreams/` queue with the `ws` command. Use at the start of any task in a repo that has the queue, when handing work to another session, when a claim blocks you, and when asked about the board, claims, what is ready or where things stand."
argument-hint: "[item id | status | ready | check]"
user-invocable: true
---

# Workstream

Several sessions, Claude Code and Codex, each in its own git worktree, can work one repo at once.
They coordinate through `.workstreams/`, a local folder in the repo's main checkout that is never
committed. It holds one file per unit of work (an item), a claim folder while a session holds an
item, and a board table generated from the items. `ws` is the only writer of that folder: every
change is one command, run under one lock, and it updates the item, the claim, the log and the
board together. A claim stays live while its session shows activity and goes stale when it stops.

## 0. Before you start

- If `ws` is not found, stop and tell the owner to run `./bootstrap.sh` in the agentic-workflows
  clone. Do not recreate the queue by hand.
- Run `ws where`. It prints the queue folder from any worktree. Read `README.md` in that folder for
  repo policy on states, merge and install responsibilities, and any additional checks. Follow
  that policy together with the playbook's code delivery requirements. A single session can work
  without a queue. Run `ws init` only when a second session joins and the owner agrees.
- Pick one name for this session, `<tool>-<short>`, such as `claude-a` or `codex-b`. Pass it as
  `--as NAME` on every `ws` command that changes anything. Shell state does not carry from one
  command to the next, so do not rely on an exported variable. Never use another session's name.

## 1. Find work

```
ws status
ws check
ws ready
ws list
ws show alpha
```

- `ws check` first: it reports what is inconsistent, read-only. Exit 1 means problems; read them
  before you add to them.
- `ws status` answers "where are we?" in one read-only screen: items that need a person and why,
  live claims with who holds them and for how long, open PRs, items that are merged or finished
  but not closed with the worktree and branch each still has, and the next ready items. Run it
  before you answer a question about what is outstanding, and quote it. `--json` gives every row
  to a script; `--all` lifts the ten-row limit. PR state comes from one `gh` call that is given
  8 seconds; without `gh` or a network the rest still prints and PR state reads `unknown`.
- `ws ready` lists queued items with no claim whose dependencies have landed, sorted by priority,
  then size; an unset value sorts after the set ones, so P1 with no size comes before P2 S.
  `ws list` shows every open item with its priority, size, owner and whether the claim is live.
  `ws show ID` shows one item, its claim, its dependencies and the last log lines.
- A new piece of work gets an item first:

```
ws new alpha --title "Short title" --goal "What done looks like" --as claude-a
ws new beta --title "Follow-up" --depends alpha --size M --priority P2 --as claude-a
```

- `--size` (`S`, `M`, `L`, `XL`) and `--priority` (`P1`, `P2`, `P3`, P1 most urgent) are optional,
  accepted in any case and stored upper-case. Change them with
  `ws set beta size=L priority=P1 --as claude-a`; an empty value (`size=`) clears one. Any other
  value is refused with exit 2. Key names are lower-case: `Size=` is refused.
  - Size: `S` under about an hour of agent work, one small PR; `M` a few hours, one PR with tests;
    `L` about a day, or several PRs; `XL` a milestone or spike that needs a plan first.
  - Priority: `P1` next, because something is broken or misleading now, or it unblocks other items;
    `P2` planned work; `P3` later, or a spike.
- An item with unmet dependencies is not ready. Claiming it anyway only warns, so check `ws ready`.

## 2. Claim, then work in your own worktree

```
ws claim alpha --as claude-a
ws set alpha worktree=/abs/path/to/worktree branch=feat/alpha --as claude-a
ws state alpha building -m "plan agreed" --next "Write the tests" --as claude-a
```

- Claim before you touch the item. It sets you as owner and the state to `claimed`.
- One worktree per item. Record its absolute path and branch in the item right away: liveness and
  cleanup use them. A process working in that worktree counts as activity for the claim.
- Use `building`, `review`, `fixing`, and `ci` for active work. Active states need your claim.
  Use `staged` while staged code awaits commit, push and PR, and `merged` while merged code awaits
  local application or verification. Use `blocked` when an item waits on something.
  `installed`, `verified` and `done` are all finished states.
- Setting a finished state releases your claim in the same command. You do not release it
  separately.

## 3. Keep the queue true

Every change is one command, so it cannot half apply:

```
ws state alpha review -m "PR opened" --next "Get an independent score on the full PR diff" --as claude-a
ws log alpha "CI green on the second run" --as claude-a
ws next alpha "After review and CI pass on the final head, merge, or ask where agents do not merge" --as claude-a
ws set alpha pr="https://github.com/OWNER/REPO/pull/70" --as claude-a
ws heartbeat --as claude-a
```

- `-m` adds detail to the log line a state change writes; `--next` replaces the Next step in the
  same write. `ws log` adds a note; `ws next` replaces only the Next step.
- Use `ws set` for front-matter fields such as `pr`, `branch`, `size` or `priority`, never for
  `state` or `owner`.
- A long silent stretch is fine: any `ws` command on the item, and activity in its worktree, keeps
  the claim live. `ws heartbeat` does only that.

## 4. Hand over, stop, finish

```
ws handover alpha --to codex-b --state fixing -m "two findings, see the PR" --as claude-a
ws release alpha -m "parked until beta lands" --as claude-a
```

- `handover` moves the claim to the named session in one step. Put what the receiver needs in `-m`
  and `--next`; the receiver's first `ws` command binds its own session.
- `release` gives the item back to the queue, set to `queued` if it was active. Use it when you
  stop and nobody picks up.
- A research item or other item without code delivery finishes after its own acceptance checks.
  Acceptance of a delegated package records progress on the parent item. Close a code delivery
  item only after verifying delivery.

### Close a code delivery item

Use any finished state only after every PR for the item meets the playbook's definition of done.
Staged or reviewed work, a local copy of an unmerged branch, and a merge awaiting local
application or verification are intermediate states. Log the next step and who can take it.

For each PR, record the PR link, final scored head SHA, independent reviewer, numeric score and
scale, and verified fixes or that there were no actionable findings. Record the merge to `main`
and its revision. After applying the merged result locally, record the applied revision and the
verification evidence. If one local update covers several PRs, link the same apply evidence from
each affected item and show that the applied revision includes each PR's merge.

```
ws log alpha "PR https://github.com/OWNER/REPO/pull/70, head <sha>, reviewer <reviewer>, score <score and scale>, verified fixes <evidence or no actionable findings>" --as claude-a
ws state alpha merged -m "PR #70 merged into main at <merge SHA>" --next "Apply the merged revision locally and verify it" --as claude-a
ws state alpha done -m "Applied <local revision>, includes <merge SHA>. Verified with <command and result>" --as claude-a
```

Then close the item. `ws close` removes the item's own worktree and local branch, releases a
leftover claim and archives the item. It is a dry run until you add `--apply`:

```
ws close alpha --as claude-a
ws close alpha --apply --as claude-a
```

- It acts only when the item is finished, its PR is merged, the branch tip is the merged PR head,
  the worktree has no changes, untracked files or stashes, it holds no ignored file that `ws` does
  not know to be rebuildable (a local config file or saved notes would be deleted for good), no
  ignored folder holds a queue or a git repository of its own, no process works in it, no open PR
  is stacked on the branch, and no other item that is open or claimed records them. A repository
  that a package manager keeps under `.build/` (in a `checkouts` or `repositories` folder),
  `.terraform/modules/` or `node_modules/` does not count, and is deleted with its folder. The PR
  must be in a repository that a remote of the main checkout names. Otherwise it changes nothing and
  prints every reason. `--apply` repeats the checks after the last answer from `gh`; what another
  process changes in the worktree in the moment between the last check and git's removal can still
  be lost.
- Do what a refusal says, then run it again. Never reach for `git worktree remove --force` or
  `git branch -D` instead. If a reason cannot be cleared, leave the worktree and tell the owner.
- Run it from the main checkout, not from inside the worktree it removes. A second run after a
  failure picks up where the first stopped.
- It never touches the remote branch or anything the item does not record. `ws archive alpha`
  still archives an item and leaves its worktree and branch alone. On an archived item `ws close`
  only names what is left of them.

## 5. When a claim blocks you

`ws claim` or `ws state` refuses with exit 3 and names the holder and a verdict. Read it with
`ws show ID`.

- **LIVE**: its session runs, a process sits in its worktree, or the item saw recent activity.
  Leave it. Pick other work from `ws ready`, or ask the holder to hand over.
- **STALE**: nothing shows activity past the queue's limit. Take it:

```
ws takeover alpha --as codex-b
```

- **UNKNOWN**: `ws` could not inspect processes. Treat it like LIVE.
- Take a LIVE or UNKNOWN claim only on the owner's word, or when you know the session is gone, and
  say why. The reason is logged with the previous holder:

```
ws takeover alpha --force --reason "owner confirmed the session is closed" --as codex-b
```

- `ws release ID --force --reason TEXT` is the same override for a claim you want to drop.

## 6. Rules

- Never hand-edit the board table, anything under `claims/`, or an item's front matter. Use `ws`.
  An item's Goal and Acceptance prose may be edited by hand; nothing else in the file.
- If `ws` says the board is not adopted (the board has no generated region), stop and tell the
  owner. Do not run `ws adopt --apply`; adoption rewrites a hand-kept queue and is the owner's call.
  A plain `ws adopt` is a dry run and changes nothing.
- If `ws` reports the queue is locked (exit 4), wait and retry; do not delete the lock file.
- Run `ws check` after closing out your work; fix what it names with the command it names.
- `ws` bounds itself: it writes only inside its queue directory (plus one line in
  `<git common dir>/info/exclude` on `ws init`), refuses to write through symlinks in the queue
  (the queue path itself is resolved, so a symlinked queue folder is followed to its target, which
  must itself be named `.workstreams`), reads no file a flag names, and runs only `git`, `gh`
  (`pr view` and `pr list`), `ps` and `lsof`. The one exception is `ws close --apply`, which also
  removes the one worktree and deletes the one local branch its item records, after the checks
  above; it refuses a worktree that holds ignored files it does not know to be rebuildable, or a
  queue or a repository inside an ignored folder. The repositories a package manager keeps under
  `.build/`, `.terraform/modules/` or `node_modules/` are the exception, and are deleted with their
  folder. Do not work around a refusal by editing files.
