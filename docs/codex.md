# Codex

The same skills, agents, global rules and permission policy, set up for the Codex CLI. Claude Code
stays the source of truth. The Codex files are generated from it or translated from it, and
`bootstrap.sh` links or copies them into place when `codex` is on your PATH. Pass `--no-codex` to
skip all of it. The global git hooks are separate and opt-in: `--git-hooks`.

In Codex, invoke the skills as `$implement`, `$review`, `$workstream`, `$upstream-pr`, `$writing`
and `$playbook`, not `/implement`. `$workstream` needs the `ws` command, which bootstrap installs for Codex and Claude Code
alike (see [Setup](setup.md#what-bootstrap-changes)).

## What gets installed

| Target | Source | Notes |
|---|---|---|
| `~/.codex/AGENTS.md` | `claude/CLAUDE.md` | Symlink. The global rules, shared with Claude. |
| `~/.agents/skills/<name>` | `codex/skills/<name>` | Symlinks: `playbook`, `implement`, `review`, `workstream`, `upstream-pr`, `writing`. |
| `~/.codex/agents/<role>.toml` | `codex/agents/<role>.toml` | Symlinks: the seven roles. |
| `~/.codex/rules/agentic.rules` | `codex/rules/agentic.rules` | **Copy**, mode 644. The command policy. |
| `~/.codex/hooks/strip-attribution` | `codex/hooks/strip-attribution` | **Copy**, mode 755. A PreToolUse hook. |
| `~/.local/bin/ws` | `bin/ws` | **Copy**, mode 755. The work-queue tool the `workstream` skill runs. Installed with or without Codex. |
| `~/.local/bin/codex-test-session` | `bin/codex-test-session` | **Copy**, mode 755. Starts a local test session only when you run it with `--trusted`. |
| `~/.codex/hooks.json` | `codex/hooks/hooks.fragment.json` | Merged. Your own hooks stay. |
| `~/.codex/config.toml` | `codex/config.block.toml` | One marker block at the top of the file. |
| `~/.codex/git-hooks/` and global `core.hooksPath` | `codex/git-hooks/` | Only with `./bootstrap.sh --git-hooks`. A copy. See [Git hooks](#git-hooks-opt-in). |

`CODEX_HOME` replaces `~/.codex` everywhere above, in `bootstrap.sh` and in `scripts/doctor.sh`, the
way Codex itself reads it. It must be an absolute path. The command bootstrap writes into
`hooks.json` is then the full path of the installed hook; for the default location it stays
`~/.codex/hooks/strip-attribution`. `~/.agents/skills` does not move.

The hook, the rules and `ws` are copies, not links, because all three decide what runs without a
prompt: a link into the clone would let a branch switch, a bad pull or an uncommitted edit change
them between bootstraps. Bootstrap replaces a copy only when its content differs from the repo's,
after moving the old file (or old link) to `~/.claude/agentic-backups/<timestamp>/`. A rerun with
nothing to change touches nothing. After you update the hook, the rules or `bin/ws`, run
`./bootstrap.sh` again. `scripts/doctor.sh` FAILs when a copy is missing, is a link, differs from
the repo, or (the hook and `ws`) is not executable, and tells you to run `./bootstrap.sh`. The
skills, agents and `AGENTS.md` stay links, so `git pull` updates them.
The test launcher is also a copy. Bootstrap updates it and doctor checks that it matches and is
executable.

The config block sets `default_permissions = "agentic"`, which extends Codex's `:workspace` sandbox
and denies `.env` files in the workspace. `~/.ssh`, `~/.aws`, `~/.gnupg` and `~/.config/gh` are
read-only, so tools can read their configuration from the sandbox. Network is limited to the
listed domains, and only `api.github.com` is reachable: the block turns on Codex's experimental
`network_proxy` feature (`features.network_proxy = true`), which is what makes Codex enforce the
domain list (without it, `network.enabled = true` opens every host). git to github.com (SSH and
HTTPS) and the AWS APIs are blocked. **Accepted trade-off:** a sandboxed command can read the
credential files and reach `api.github.com` without approval, so it could send credentials to
GitHub (a gist, for example).

A `[features]` or `[permissions]` table already in `config.toml` makes bootstrap refuse and leave
the file alone (the block's dotted keys would define the table twice). Merge the block by hand
then: put `network_proxy = true` under your `[features]` table and drop the block's `features` line.
Bootstrap and `scripts/doctor.sh` keep warning about the file, because the block is not between the
markers; there is no way to mark a hand merge as accepted. Lines Codex or you add between the
markers (`codex features enable x` writes `features.x = true` there) are moved to just below the end
marker on the next run, with a message. Keys the block ships and any other `permissions.agentic.*`
line there are not moved: bootstrap puts the shipped lines back and backs up the old file, except
that a changed `features.network_proxy` or `approvals_reviewer` inside the block is refused and the
file is left unchanged. The block also
lets Codex read `CLAUDE.md` as a fallback project doc and raises `project_doc_max_bytes` to 65536.
Bootstrap leaves `config.toml` alone, and warns, if the file does not parse, if you already set
`default_permissions`, `approvals_reviewer`, `project_doc_fallback_filenames`,
`project_doc_max_bytes`, `sandbox_mode`, `features.network_proxy` or `permissions.agentic` outside
the block, or if the markers are unpaired. It needs a Python with `tomllib` (3.11 or later) to edit
the file. Anything it replaces is backed up under `~/.claude/agentic-backups/<timestamp>/home/`.

### Automatic approval review

The block also sets `approvals_reviewer = "auto_review"`. With `on-request` approvals, Codex then
sends an approval request to a reviewer agent instead of to you. That includes the commands a
`prompt` rule in `agentic.rules` matches and requests to run outside the sandbox. The rules and the
sandbox profile are unchanged, and `forbidden` rules still block. **Accepted trade-off:** a model,
not a person, now approves commits, pushes and PR commands (`gh pr merge` included) in Codex, as
well as `git reset`, `clean`, `tag` and `branch -D`. It also decides the force-pushes that the
`forbidden` rule misses, such as `git push origin main --force` (see [Limits](#limits)).

To approve requests yourself again:

- For one session, run `codex -c 'approvals_reviewer="user"'`.
- For good, delete the `approvals_reviewer` line from the block and set `approvals_reviewer = "user"`
  outside the markers, above the first `[table]` header. Bootstrap then skips the whole config step,
  names the key and leaves the file unchanged, so your setting stays. Later changes to the block are
  yours to merge by hand, and `scripts/doctor.sh` warns that the block is outdated.

Do not change the value inside the block instead. Codex reads it, but `./bootstrap.sh` then skips
the config step, names `approvals_reviewer` and leaves the file unchanged until you put
`auto_review` back or move your line outside the markers as above. Setting the key outside while the
block still has its own line defines it twice, which is a TOML error, and bootstrap reports that the
file does not parse.
An install that already sets `approvals_reviewer` outside the markers does not get the new block
until you remove that line and rerun.

## Local test sessions

On macOS, Codex 0.178.0 can keep an approved command inside the sandbox when the `agentic` profile
denies workspace files. Test gates that use local sockets or inspect processes can fail in that
session. For a trusted, secret-free Git worktree, run the launcher from a local terminal at the
worktree root. Install or update it with `./bootstrap.sh --no-brew --skip-claude-install` from this
repository, then use the installed copy for each new test session.

```bash
cd /path/to/trusted-test-worktree
~/.local/bin/codex-test-session --trusted
```

The launcher starts a fresh Codex CLI with `--no-daemon`, the standard `workspace-write` sandbox
and `on-request` approvals. The startup warning lists the protections specific to the `agentic`
profile that this session loses, including workspace `.env` exclusions, credential-directory
rules and the network domain list. Keep secrets out of the test worktree and the launcher's
environment. The same Codex rules, hooks and project instructions still apply, and so does
`approvals_reviewer` from `config.toml`: with the shipped block, the reviewer agent, not you,
decides the requests in this session, including those for host access. The launcher takes no `-c`
override, so to decide them yourself, [change the config](#automatic-approval-review). Use a Codex
version that supports `--no-daemon`. Organization policy and any sandbox imposed by the parent
process can still limit the session.

Request the tests you want in the session. Its initial prompt asks Codex to request one-time
approval for `~/.local/bin/codex-test-session --check` first. The probe uses Python 3 to check a
temporary Unix socket, an IPv4 socket bound to `127.0.0.1`, and `ps` and `pgrep` visibility for its
own processes. It prints only capability status and cleans up the temporary socket and child
process. Stop if approval is declined or any capability fails. Running a specific gate with host
access is a separate request. The prompt instructs Codex to set `umask 022` in the test child and
publish gate status updates only at your request.

To return to the default profile, exit the test session and run `codex` as usual. For local
rollback, remove `~/.local/bin/codex-test-session`. A later bootstrap with Codex enabled
installs it again. The launcher makes no configuration changes.

## Generated files

`codex/agents/*.toml` and `codex/skills/*/SKILL.md` are generated from `agents/*.md` and
`skills/*/SKILL.md`. Do not edit them. Edit the source, then run:

```bash
python3 scripts/gen-codex.py          # rewrite the Codex files
python3 scripts/gen-codex.py --check  # write nothing; exit 1 if they differ from the sources
```

`--check` is the drift test. `scripts/doctor.sh` runs it and fails if the generated files are
stale. Two files drive the script:

- `codex/tiers.json` defines one Codex model pin per family and one effort minimum per role.
  Architecture, core design, research and review share the Astra pin. Architecture requires
  `xhigh`, and core design, research and review require at least `high`. The Claude tier recorded
  for a role must match the `model:` in its `agents/<role>.md`.
- `codex/substitutions.json` lists the text rewrites applied to the skills. Role-specific rewrites
  use the same model and effort as the generated agent files. A rule that stops matching fails the
  run, so a source edit cannot silently drop a rewrite.

### Role routing

The generated [Playbook](../codex/skills/playbook/SKILL.md#roles-and-tiers) shows the stored model
pins and minimum efforts for the seven roles. Use the architect for architecture, design trade-offs
with Hunter, and hard escalations. For core design and research, use a fresh `default` agent with
a scoped brief and the newest eligible Astra model from the live catalog at `high` or above.
Reserve the reviewer for independent review. The builder implements and tests a package, and the
verifier checks specific claims. The scout compares code and conventions across files. The checker
runs fixed gates and reports the results. The runner carries out the pull request and CI steps its
brief names, with the queue steps that go with them, and has no approval authority. For a concise
evidence summary or mechanical lookup, use a fresh `default` agent with a scoped brief and the
newest eligible Luna model from the live catalog at `xhigh` or above.

Before each delegation, check the live model catalog exposed by the session
(`list_agent_models` when available). Use the newest available generation in the assigned family,
ignoring entries marked previous or legacy. The stored pin sets the minimum generation in that
family. Apply both the role's effort minimum and the model's minimum. All delegations require at
least `high`, and Luna and Terra require at least `xhigh`.

Use a named role only when its effective model ID and effort pass those checks. For an unavailable
role, a stale pin or an intentional override, use a fresh `default` agent with the exact current
model ID from the catalog, an explicit supported effort and the role's brief. If the catalog or
tool cannot confirm or select the required model and effort, report that delegation as blocked and
continue independent work. To refresh the stored pins, update `codex/tiers.json` and regenerate.

## Attribution stripping

Codex adds a `Co-authored-by: Codex <noreply@openai.com>` trailer to commits and a
`Generated with [Codex](https://openai.com/codex/)` line to PR text. Two pieces remove them. The
Codex hook is always installed; the git hooks are opt-in.

**Codex hook.** `codex/hooks/strip-attribution` is a PreToolUse hook on the Bash tool. It removes the
same two lines, but only from text that is an argument of the command: `git commit -m` or
`--message` (also in a cluster such as `-am`) and `--trailer`, and `gh pr create`, `edit`,
`comment` or `review` with `--body`/`-b` or `--title`/`-t`. It also rewrites a heredoc that feeds
such a command (`git commit -F - <<EOF`, or `cat <<EOF | gh pr create --body-file -`). Everything
else is left alone: a heredoc that writes a file (`cat > f <<EOF`), `echo`, `grep`, a body file
written by an earlier command, text built by a script or variable. An argument that is only the
line is dropped with its flag, except that a commit is never left without a message: for
`git commit -m "<trailer only>"` the whole command stays unchanged and the hook exits 0, and the git
hook (or you) deals with it. This is the only thing that covers PR text.

Codex asks you to review a new hook once, in `/hooks`, before it runs. Until you do, the hook is
inactive.

The hook returns `allow` with the rewritten command. That is safe because for a PreToolUse hook,
`allow` only authorizes the rewrite. Codex works out the approval requirement afterwards from the
rewritten command, so `prompt` rules in `agentic.rules` still apply to it, and go to the
[automatic reviewer](#automatic-approval-review). This was checked against Codex source at tag
`rust-v0.174.0`. Recheck it when you upgrade Codex.

### Git hooks (opt-in)

```bash
./bootstrap.sh --git-hooks
```

Without the flag bootstrap never reads or writes your git config, and prints one line at the end
saying how to opt in. With it, bootstrap copies `codex/git-hooks/` to `~/.codex/git-hooks/` (relative
links kept) and sets the global `core.hooksPath` to that copy. Every file there is a link to one
dispatcher, `_dispatch`. For `commit-msg` and `prepare-commit-msg` it deletes the two Codex lines
from the message file. Then it runs the repository's own hook of the same name from the repo's
`.git/hooks`, with the same arguments, stdin and exit status. It covers `git commit` however it is
run, including messages written by an earlier command.

Before it sets anything bootstrap looks at the value as git sees it from outside any repo: all
scopes (system, global, includes, `GIT_CONFIG_*` variables) and the files named by any
`[includeIf]` in the system and global config, whatever its condition. If any of them sets
`core.hooksPath` to something other than our copy, bootstrap writes nothing, installs nothing and
prints how to chain: call `codex/git-hooks/commit-msg "$1"` from your own `commit-msg` hook. Once
you have opted in, a plain `./bootstrap.sh` keeps the copy current and prints no hint.

What it changes, so you can decide:

- **Every repo's hooks now go through the dispatcher.** Git reads hooks from `core.hooksPath`
  instead of each repo's `.git/hooks`. The dispatcher chains to the repo's own hook for the names
  it links: `commit-msg`, `prepare-commit-msg`, `pre-commit`, `pre-push`, `post-commit`,
  `post-checkout`, `post-merge`, `pre-rebase`, `applypatch-msg`, `pre-applypatch`,
  `post-applypatch`, `pre-merge-commit` and `post-rewrite`. A repo's own hook with any other client
  name (`reference-transaction`, `post-index-change`, `fsmonitor-watchman`, `pre-auto-gc`,
  `sendemail-validate`, `p4-*`) no longer runs while the value is set. These were left out because
  git runs some of them on every ref update or index change.
- **Server-side hooks.** `pre-receive`, `update`, `post-receive`, `post-update`,
  `push-to-checkout` and `proc-receive` are linked too, so a bare or local repo you push to keeps
  running its own hooks.
- **`pre-commit install` stops working.** The Python `pre-commit` tool refuses to install while
  `core.hooksPath` is set. Hooks it installed earlier keep running through the dispatcher. To
  install it in a new repo, unset the global value, run `pre-commit install`, then rerun
  `./bootstrap.sh --git-hooks`.
- **A rebase strips the trailer from every commit it replays**, because each replayed message goes
  through `commit-msg`. That includes commits that had a Codex trailer on purpose.
- **A repo that sets its own `core.hooksPath`** (husky, for example) overrides the global one.
  Commits there keep the trailer unless that repo's hook calls `codex/git-hooks/commit-msg "$1"`.
- **Moving or deleting this clone does not matter**, since the hooks are a copy. Deleting
  `~/.codex/git-hooks` (or `CODEX_HOME`) while the value still points there does matter: git skips
  a missing hooks directory without a word, so no repo's hooks run at all. `scripts/doctor.sh`
  FAILs on that, and on a copy that differs from `codex/git-hooks`.
- **Speed.** Each commit runs the dispatcher for `pre-commit`, `prepare-commit-msg`, `commit-msg`
  and `post-commit`, one bash and one `git rev-parse` each. Measured on one Apple-silicon Mac, 10 empty commits took
  about 0.12 s with no hooks and about 0.65 s through the dispatcher, roughly 50 ms more per
  commit. The first version of this set also linked `reference-transaction` and similar hooks, which git
  runs several times per ref update, and took 1.3 to 1.8 s.

### What it does not cover

- The PR hook rewrites only text that is in the command. A body file written by an earlier command,
  or text built by a script or variable, is not rewritten. Nothing else covers PR bodies.
- Without `--git-hooks`, commits keep the trailer unless the Codex hook catches the command.
- The attribution setting on your Codex account is controlled by the server. Nothing here can turn
  it off.

Tests: `codex/tests/attribution-test.sh`.

### Undo

```bash
git config --global --unset core.hooksPath
rm -rf ~/.codex/git-hooks
```

For the config, delete the lines from `# >>> agentic-workflows >>>` to `# <<< agentic-workflows <<<`
in `~/.codex/config.toml`. To drop the hook, remove the `strip-attribution` entry from
`~/.codex/hooks.json`.

## Limits

The Codex policy is weaker than the Claude one in several places, and it is not the same kind of
control. Read these before relying on it.

- Rules match leading tokens only. `prefix_rule` cannot match a flag in any position, so `fd -x` is
  denied but `fd -e go -x cmd` is not. A flag with a value attached (`--output=x`, `-ldflags=x`) is
  not matched either.
- The force-push `forbidden` rule misses `git push origin main --force`, `git push origin main -f`,
  `git push origin +main`, `git push --force-with-lease=main origin main` and `git push --mirror`.
  The general push `prompt` rule matches them, so the
  [automatic reviewer](#automatic-approval-review), not you, decides those force-pushes.
- Path restrictions exist only in the sandbox profile, and apply only to commands that run
  sandboxed. The profile denies workspace `.env` files and makes `~/.ssh`, `~/.aws`, `~/.gnupg` and
  `~/.config/gh` read-only. Claude denies even reading those four, and Codex does not. The Claude
  denies on `.ssh` and similar arguments, and on `jq` `env`, have no rules equivalent.
- **`allow` in Codex means "run outside the sandbox, no prompt", and a prefix rule cannot
  exclude flags.** An allowed `fd`, `rg`, `go test`, `make` or `git log` could run arbitrary
  commands or write files unprompted through flags no prefix rule can name (`fd -x`, `rg --pre`,
  `go test -exec`, `git log --output`, `jq` reading `env`). The Claude policy has the same class of
  gap for flags its deny list does not name, but it prompts differently: an allow there runs under
  Claude Code's own permission modes. So `agentic.rules` allows only commands that are harmless with
  any flags (`git status`, `git add`, `git branch --show-current` and `--list`, `git worktree list`,
  `ls`, `gh pr view/list/diff/checks`, `gh issue view`, and `ws`, which writes inside its
  `.workstreams` queue, plus one line in `<git common dir>/info/exclude` on `ws init`, and refuses
  symlinked queue folders or files inside the queue; the queue path itself is resolved, and its
  target must be named `.workstreams`. One command reaches outside the queue: `ws close ID --apply`
  also removes the worktree and deletes the local branch an item records, under its checks and
  without force. `ws` runs `gh` only to read) and has **no rule** for `fd`, `rg`, `tree`, `jq`,
  `git log/show/diff`, `go test/vet` and `make test/lint`. Those run sandboxed under the
  default approval policy, so the sandbox profile in the config block (workspace `.env` denies, read-only credential
  directories, network limited to the listed domains) applies to them. The first-argument
  forms of the dangerous flags (`fd -x`, `rg --pre`, `go test -exec`) are still forbidden. What
  still slips through the allow rules is listed in the rules header: `git add` with `-p` or a
  pathspec file after its first argument, and `tree --fromfile` (no rule either way).
- There is no exact-command form, so `git status` also allows `git status --porcelain`, and the
  flag-based asks for `go test` trace and outputdir flags are not expressible.
- Read-only agents are instruction-only. A custom agent inherits the parent session's sandbox, so
  `scout`, `checker`, `verifier`, `reviewer` and `runner` can write if they ignore their
  instructions. The playbook tells the orchestrator to run `git status --short` after a `scout`,
  `checker`, `verifier` or `reviewer` returns. The `runner` reports its own `git status --short` in
  its STATE line.
- Named agents can pin their model and effort. Use the [role routing](#role-routing) override
  procedure for escalations.
- The Claude plugins in `claude/settings.json` and the `evals/` suite have no Codex equivalent.

The full list with examples is the header of `codex/rules/agentic.rules`. The Claude side is in
[permissions.md](permissions.md).

## Tests

```bash
codex/tests/rules-check.sh          # the rules forbid, prompt and allow what they should
codex/tests/config-block-check.sh   # the config block parses, merges and loads
codex/tests/attribution-test.sh     # the git hooks and the Codex hook
```

`scripts/doctor.sh` checks the links and copies, the generated files, the config block, `hooks.json`,
`core.hooksPath` (information when unset, a FAIL when it points at a copy that is gone or differs) and
that `codex execpolicy` forbids `rm -rf /`. See [setup.md](setup.md#doctor).
