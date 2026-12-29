"""Context budget rules, the runner role, compaction windows, global rules and plugins."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WINDOWED = ("architect", "builder")
MIN_WINDOW = 100000
RUNNER_SOURCE = "agents/runner.md"
RUNNER_FILES = (RUNNER_SOURCE, "codex/agents/runner.toml")
RUNNER_NEVER = ("edit files", "resolve a merge conflict", "rebase", "force-push", "tag",
                "release", "push to `main`", "merge a PR", "mark one ready",
                "approve or dismiss a review", "use `ws` with `--force`",
                "run `ws adopt --apply`")


def read(relative, root=ROOT):
    return (root / relative).read_text(encoding="utf-8")


def prose(document):
    return " ".join(document.split())


def playbook(tier=""):
    return read(Path(tier) / "skills/playbook/SKILL.md")


def implement(tier=""):
    return read(Path(tier) / "skills/implement/SKILL.md")


def section(document, heading):
    body = document.split(heading + "\n", 1)[1]
    return re.split(r"(?m)^#{1,3} ", body, maxsplit=1)[0]


def frontmatter(document):
    return document.split("---\n", 2)[1]


class ContextBudgetPlaybookTests(unittest.TestCase):
    def test_idle_limit_differs_between_claude_and_codex(self):
        for tier, present, absent in (("", "more than five minutes", "30 minutes"),
                                      ("codex", "more than 30 minutes", "five minutes")):
            with self.subTest(tier=tier or "claude"):
                text = prose(playbook(tier))
                self.assertIn(present, text)
                self.assertNotIn(absent, text)

    def test_generator_fails_when_rewritten_wording_moves(self):
        for rule, old, new in (
            ("playbook-idle-limit", "more than five minutes", "over five minutes"),
            ("playbook-idle-cache", "its cache has expired", "its cache is gone"),
        ):
            with self.subTest(rule=rule):
                temp = tempfile.TemporaryDirectory()
                self.addCleanup(temp.cleanup)
                root = Path(temp.name)
                for source in ("agents", "skills", "codex"):
                    shutil.copytree(ROOT / source, root / source)
                (root / "scripts").mkdir()
                shutil.copyfile(ROOT / "scripts/gen-codex.py", root / "scripts/gen-codex.py")
                path = root / "skills/playbook/SKILL.md"
                original = path.read_text(encoding="utf-8")
                self.assertIn(old, original)
                path.write_text(original.replace(old, new), encoding="utf-8")
                result = subprocess.run([sys.executable, str(root / "scripts/gen-codex.py")],
                                        capture_output=True, text=True, cwd=root)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("rule %s matched 0 times" % rule, result.stderr)

    def test_cache_expiry_is_certain_for_claude_and_possible_for_codex(self):
        for tier, present, absent in (
            ("", "its cache has expired, so resuming it pays full price for its whole context.",
             "may have expired"),
            ("codex", "its cache may have expired, so resuming it can pay full price for its "
                      "whole context.", "has expired"),
        ):
            with self.subTest(tier=tier or "claude"):
                text = prose(playbook(tier))
                self.assertIn(present, text)
                self.assertNotIn(absent, text)

    def test_both_playbooks_brief_a_fresh_agent_from_the_plan(self):
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                budget = prose(section(playbook(tier), "### Context budget"))
                self.assertIn("Brief it with the plan section, the finished agent's CHANGED list "
                              "and the raw failure.", budget)

    def test_a_dependent_chain_stays_with_one_agent_while_it_fits(self):
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                budget = prose(section(playbook(tier), "### Context budget"))
                self.assertIn("Split a larger one by file ownership. Keep a dependent chain with "
                              "one agent while it fits in one context, and sequence it only when "
                              "it does not.", budget)
                self.assertNotIn("or sequence the parts", budget)

    def test_both_playbooks_carry_the_context_budget(self):
        for tier in ("", "codex"):
            document = playbook(tier)
            headings = re.findall(r"(?m)^### .+$", document)
            with self.subTest(tier=tier or "claude"):
                self.assertIn("### Context budget", headings)
                self.assertEqual(headings[headings.index("### Context budget") - 1],
                                 "### When to split work")
            budget = prose(section(document, "### Context budget"))
            for rule in (
                "Size a work package to finish in about 60 requests",
                "At each stage boundary (plan agreed, PR opened, PR merged), write down every "
                "decision, its reason and the options rejected",
                "compact or start a fresh session, in the same message as the next step, and "
                "carry on. The note never ends the turn.",
                "The `runner` handles pull request updates and CI watching, with the queue "
                "steps that go with them; the main session runs a single `ws` command itself.",
                "give follow-up work to a fresh agent",
            ):
                with self.subTest(tier=tier or "claude", rule=rule):
                    self.assertIn(rule, budget)
            for stale in ("In an unattended run, carry on", "CI watching and queue edits"):
                with self.subTest(tier=tier or "claude", stale=stale):
                    self.assertNotIn(stale, budget)

    def test_role_table_keeps_the_runner_limits(self):
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                rows = re.findall(r"(?m)^\| `runner` \|.*$", playbook(tier))
                self.assertEqual(len(rows), 1)
                cells = [cell.strip() for cell in rows[0].strip("|").split("|")]
                self.assertEqual(cells[-1], "edit files, resolve conflicts, merge a PR, "
                                            "mark one ready, approve")

    def test_both_playbooks_stop_only_own_processes_and_report_a_safety_stop(self):
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                rules = prose(section(playbook(tier), "## 1. Non-negotiables"))
                self.assertIn("**Processes.** Stop only processes you started, by task or "
                              "process id.", rules)
                escalation = prose(section(playbook(tier), "### Escalation"))
                self.assertIn("When a safety check stops a request or an agent, tell Hunter what "
                              "stopped and what is left, continue only unaffected work, and never "
                              "reword or reroute to get past it.", escalation)

    def test_attempts_count_per_package(self):
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                escalation = section(playbook(tier), "### Escalation")
                last = prose(re.split(r"(?m)^- ", escalation.strip())[-1])
                self.assertEqual(last, "Attempts count per package, not per builder. A fresh "
                                       "builder does not reset them, and its brief states the "
                                       "attempt number.")

    def test_both_playbooks_give_the_runner_return_shape(self):
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                shapes = section(playbook(tier), "### Return shapes")
                runner = shapes.split("Runner:\n```\n", 1)[1].split("```", 1)[0]
                self.assertEqual([line.split(":", 1)[0] for line in runner.splitlines()],
                                 ["DONE", "STOPPED AT", "STATE"])

    def test_codex_routing_names_the_runner_without_approval_authority(self):
        text = prose(playbook("codex"))
        routing = ("Use the runner for pull request and CI steps, with the queue steps that go "
                   "with them.")
        self.assertIn(routing, text)
        self.assertIn("Scouts, checkers and runners have no approval authority.", text)
        self.assertNotIn("Scouts and checkers have no approval authority.", text)
        self.assertNotIn("Use the runner for", prose(playbook()))

    def test_implement_sizes_packages_and_hands_delivery_steps_to_the_runner(self):
        for tier in ("", "codex"):
            text = prose(implement(tier))
            deliver = prose(section(implement(tier), "## 6. Deliver"))
            with self.subTest(tier=tier or "claude"):
                self.assertIn("Size each to finish in about 60 requests", text)
                self.assertEqual(text.count("past the idle limit in the playbook's context "
                                            "budget"), 2)
                self.assertNotIn("the owning builder", text)
                self.assertIn("to the `runner` with the exact branch, commit message, PR title "
                              "and body file, the authorisation under the playbook's Git rule to "
                              "commit, push and open the draft PR, and the `ws --as` name when "
                              "there is a queue.", deliver)
                self.assertIn("Give it the PR number once the PR is open.", deliver)
                self.assertNotIn("commit message and PR number", deliver)
                self.assertNotIn("authorisation to commit and push", deliver)
                self.assertIn("Judging a failed check, marking a PR ready and merging stay out "
                              "of its brief", deliver)


class CompactionWindowTests(unittest.TestCase):
    def test_builder_and_architect_set_a_valid_window(self):
        for name in WINDOWED:
            with self.subTest(agent=name):
                values = re.findall(r"(?m)^autoCompactWindow:(.*)$",
                                    frontmatter(read("agents/%s.md" % name)))
                self.assertEqual(len(values), 1)
                self.assertRegex(values[0].strip(), r"^\d+$")
                self.assertGreaterEqual(int(values[0]), MIN_WINDOW)

    def test_no_other_agent_sets_a_window(self):
        others = [p for p in (ROOT / "agents").glob("*.md") if p.stem not in WINDOWED]
        self.assertTrue(others)
        for path in others:
            with self.subTest(agent=path.stem):
                self.assertNotIn("autoCompactWindow",
                                 frontmatter(path.read_text(encoding="utf-8")))

    def test_no_generated_codex_file_carries_the_window(self):
        generated = list((ROOT / "codex/agents").glob("*.toml"))
        generated += list((ROOT / "codex/skills").glob("*/SKILL.md"))
        self.assertTrue(generated)
        for path in generated:
            with self.subTest(file=str(path.relative_to(ROOT))):
                self.assertNotIn("autoCompactWindow", path.read_text(encoding="utf-8"))


class RunnerTests(unittest.TestCase):
    def assert_carries(self, rule):
        for relative in RUNNER_FILES:
            with self.subTest(file=relative, rule=rule):
                self.assertIn(rule, prose(read(relative)))

    def test_runner_has_exactly_the_read_and_shell_tools(self):
        lines = re.findall(r"(?m)^tools:(.*)$", frontmatter(read(RUNNER_SOURCE)))
        self.assertEqual(len(lines), 1)
        self.assertEqual(sorted(tool.strip() for tool in lines[0].split(",")),
                         ["Bash", "Glob", "Grep", "Read"])

    def test_runner_source_and_generated_file_carry_every_prohibition(self):
        for relative in RUNNER_FILES:
            with self.subTest(file=relative):
                never = re.search(r"Never (edit files[^.]*?), even if the brief asks\.",
                                  prose(read(relative)))
                self.assertIsNotNone(never)
                acts = [re.sub(r"^or ", "", act) for act in never.group(1).split(", ")]
                for act in RUNNER_NEVER:
                    with self.subTest(file=relative, act=act):
                        self.assertIn(act, acts)

    def test_runner_does_the_briefed_steps_and_nothing_else(self):
        self.assert_carries("Carry out the pull request, CI and queue steps in your brief, in "
                            "order, and nothing else.")

    def test_runner_delivers_only_when_the_playbook_git_rule_allows_it(self):
        self.assert_carries("Commit, push or open a pull request only when the brief says the "
                            "playbook's Git rule allows it in this repo, or that Hunter "
                            "authorised it.")
        for relative in RUNNER_FILES:
            with self.subTest(file=relative):
                self.assertNotIn("unattended rule", prose(read(relative)))

    def test_runner_description_limits_merging_to_pull_requests(self):
        description = ("Never edits files, resolves conflicts, merges a PR, marks one ready or "
                       "approves.")
        source = re.findall(r"(?m)^description:(.*)$", frontmatter(read(RUNNER_SOURCE)))
        generated = re.findall(r"(?m)^description =(.*)$", read("codex/agents/runner.toml"))
        for relative, values in zip(RUNNER_FILES, (source, generated)):
            with self.subTest(file=relative):
                self.assertEqual(len(values), 1)
                self.assertTrue(values[0].strip().endswith(description + '"'), values[0])

    def test_runner_checks_for_a_clean_idle_tree_before_it_merges(self):
        check = ("To update a branch from `main`, first confirm that the working tree is clean "
                 "and that no merge, rebase or cherry-pick is in progress.")
        for relative in RUNNER_FILES:
            with self.subTest(file=relative):
                text = prose(read(relative))
                self.assertIn(check, text)
                self.assertIn("git merge", text)
                self.assertLess(text.index(check), text.index("git merge"))

    def test_runner_returns_a_dirty_or_busy_tree_untouched(self):
        self.assert_carries("cherry-pick is in progress. If not, stop and return that state "
                            "untouched.")

    def test_runner_updates_a_branch_by_a_signed_merge_from_fresh_main(self):
        self.assert_carries("Then run `git fetch origin`, then "
                            "`git merge -S --signoff --no-edit origin/main`, then push.")
        self.assert_carries("This merge is the one commit that is not made from staged changes.")

    def test_runner_aborts_its_own_incomplete_merge_and_returns_the_error(self):
        self.assert_carries("If the merge you started does not complete, run `git merge --abort` "
                            "and return the raw error and any conflicting paths.")
        for relative in RUNNER_FILES:
            with self.subTest(file=relative):
                self.assertNotIn("If the merge does not complete", prose(read(relative)))

    def test_runner_never_aborts_a_merge_it_did_not_start(self):
        self.assert_carries("Never abort a merge you did not start.")

    def test_runner_returns_each_check_result_with_the_trimmed_failure(self):
        self.assert_carries("Return each check's conclusion plus the failing job's log trimmed "
                            "to the failure.")

    def test_runner_checks_the_branch_before_a_commit_or_push(self):
        self.assert_carries("Before a commit or push, confirm that the current branch is the "
                            "one your brief names and is not `main`.")

    def test_runner_commits_only_what_is_staged_and_signs_it(self):
        self.assert_carries("Commit only what is already staged, with the message in the brief, "
                            "using `git commit -S --signoff`.")

    def test_runner_opens_draft_pull_requests_only(self):
        self.assert_carries("Open pull requests with `gh pr create --draft` only.")

    def test_runner_waits_for_ci_with_one_blocking_watch(self):
        for rule in (
            "use one watch that blocks, such as `gh pr checks <n> --watch`.",
            "run it in the background with the longest timeout allowed and wait for it to exit.",
            "If the watch is cut off, start it again.",
            "Checks that are pending, or not reported yet just after a push, are not a failure: "
            "wait and watch again.",
        ):
            self.assert_carries(rule)

    def test_runner_stops_waiting_when_no_check_is_ever_reported(self):
        self.assert_carries("If no check has been reported about ten minutes after the push, "
                            "return that instead of waiting on.")

    def test_runner_waits_with_doorman_only_when_it_is_installed(self):
        self.assert_carries("When `command -v doorman` finds doorman and the pull request is on "
                            "github.com, the watch is `doorman wait --repo <owner/repo> "
                            "--pr <n> --base <base> --head <full head SHA> --phase review "
                            "--timeout 9m` instead.")

    def test_runner_reports_checks_from_gh_never_from_doorman(self):
        self.assert_carries("doorman only does the waiting: whenever it exits, run "
                            "`gh pr checks <n>` and report the checks from that, never from "
                            "doorman's result.")

    def test_runner_stops_waiting_when_the_pull_request_has_moved_on(self):
        self.assert_carries("13 to 16 (head moved, merged or closed): stop waiting, and name "
                            "the head the listed checks belong to, because `gh pr checks` "
                            "shows the pull request's current one.")
        self.assert_carries("The one exception is 13 while `gh pr view` still shows the head you "
                            "just replaced: GitHub has not caught up, so start the wait again.")

    def test_runner_keeps_waiting_when_doorman_ends_before_ci_does(self):
        self.assert_carries("124 (timed out) with checks still pending: start it again, as "
                            "often as it takes. With no check reported, return that instead: "
                            "one wait covers the ten-minute limit above.")
        self.assert_carries("Otherwise: if checks are pending or none is reported yet, finish "
                            "with `gh pr checks <n> --watch`.")

    def test_runner_treats_a_failed_check_as_a_failed_step(self):
        self.assert_carries("A failed check or a denied command is a failed step; a non-zero "
                            "exit from `doorman`, or from `gh pr checks` while checks are "
                            "pending or not yet reported, is not.")

    def test_runner_takes_the_head_from_its_own_push(self):
        self.assert_carries("Take the repository, base and head from `gh pr view <n> --json "
                            "url,baseRefName,headRefOid`, except that after a push of your own "
                            "in this run the head is `git rev-parse HEAD`.")

    def test_runner_returns_why_doorman_did_not_pass(self):
        self.assert_carries("Unless the code is 0, also return it with doorman's `outcome` and "
                            "`blocked_by`, or its error message.")

    def test_runner_changes_the_queue_only_through_ws_under_its_own_name(self):
        self.assert_carries("Change a work queue only through `ws`, with the `--as` name in "
                            "your brief.")

    def test_runner_stops_on_failure_except_for_a_broken_tool_shim(self):
        self.assert_carries("If a step fails, conflicts or is denied, stop and return it; do "
                            "not look for another route. The one exception is the playbook's "
                            "broken tool shim rule.")


class AgentDefinitionTests(unittest.TestCase):
    def test_every_agent_loads_the_playbook(self):
        sources = sorted((ROOT / "agents").glob("*.md"))
        self.assertTrue(sources)
        for path in sources:
            with self.subTest(agent=path.stem, file="source"):
                self.assertRegex(frontmatter(path.read_text(encoding="utf-8")),
                                 r"(?m)^skills:\n(?:[ \t]+-.*\n)*?[ \t]+- playbook(?:[ \t]+#.*)?$")
            with self.subTest(agent=path.stem, file="generated"):
                self.assertIn("Follow the `playbook` skill (`$playbook`)",
                              prose(read("codex/agents/%s.toml" % path.stem)))

    def test_architect_reads_from_the_scout_map_and_sizes_packages(self):
        for relative in ("agents/architect.md", "codex/agents/architect.toml"):
            for rule in (
                "Start from the scout map and open only the files a design choice depends on.",
                "Size each package to finish in about 60 requests.",
            ):
                with self.subTest(file=relative, rule=rule):
                    self.assertIn(rule, prose(read(relative)))


class CodexDocsTests(unittest.TestCase):
    def test_instruction_only_limit_covers_the_runner(self):
        limits = section(read("docs/codex.md"), "## Limits")
        bullets = [prose(b) for b in re.split(r"(?m)^- ", limits)]
        found = [b for b in bullets if b.startswith("Read-only agents are instruction-only.")]
        self.assertEqual(len(found), 1)
        self.assertIn("`scout`, `checker`, `verifier`, `reviewer` and `runner` can write", found[0])
        self.assertIn("The `runner` reports its own `git status --short` in its STATE line.",
                      found[0])


class GlobalRulesTests(unittest.TestCase):
    def test_replies_section_comes_before_compact_instructions_and_names_its_reader(self):
        rules = read("claude/CLAUDE.md")
        headings = re.findall(r"(?m)^## .+$", rules)
        self.assertEqual(headings, ["## Replies to Hunter", "## Compact instructions"])
        replies = prose(section(rules, "## Replies to Hunter"))
        for rule in ("A subagent returns the shape its brief asks for.",
                     "Run every command you are allowed to run, then report.",
                     "Still ask before a paid run",
                     "Needs Hunter holds at most one ask",
                     "Start new work only when Hunter asks for it."):
            with self.subTest(rule=rule):
                self.assertIn(rule, replies)

    def test_git_rule_contributes_without_asking_and_merges_by_opt_in(self):
        rules = prose(read("claude/CLAUDE.md"))
        for rule in ("in a repo Hunter owns (not a fork, PR base is its own `main`)",
                     "Elsewhere, or when you cannot sign or push, stage the work",
                     "merge it only where that repo's instructions say agents merge, only from "
                     "the session Hunter is talking to",
                     "pinned to the scored head",
                     "use `--admin` unless Hunter names the PR"):
            with self.subTest(rule=rule):
                self.assertIn(rule, rules)
        self.assertNotIn("By default, don't run `git commit` or `git push`", rules)

    def test_shell_worktree_and_memory_lines(self):
        rules = prose(read("claude/CLAUDE.md"))
        for rule in ("GNU `timeout` is available through coreutils, other tools are BSD.",
                     "`git worktree add`; `wt` exists only in Hunter's interactive shell",
                     "This file changes only through a PR in agent-workflows that Hunter merges."):
            with self.subTest(rule=rule):
                self.assertIn(rule, rules)
        self.assertNotIn("(`wt <branch>`)", rules)

    def test_bellhop_approval_keeps_its_limit_and_points_at_the_full_rule(self):
        rules = prose(read("claude/CLAUDE.md"))
        self.assertIn("Bellhop local approval is opt-in and never auto-allows. The full rule is in "
                      "`bellhop/AGENTS.md` under \"Local approval\".", rules)
        self.assertIn("do not weaken it without the owner's say-so", rules)
        self.assertNotIn("Command-Return", rules)


def merge_settings(user):
    """Run bootstrap.sh's own merge_settings on the repo settings and a user's settings."""
    body = re.search(r"(?ms)^merge_settings\(\).*?^}$", read("bootstrap.sh")).group(0)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "user.json"
        path.write_text(json.dumps(user), encoding="utf-8")
        result = subprocess.run(
            ["bash", "-c", body + '\nmerge_settings "$1" "$2" /dev/null', "bash",
             str(ROOT / "claude/settings.json"), str(path)],
            capture_output=True, text=True, check=True)
    return json.loads(result.stdout)["enabledPlugins"]


class PluginAndToolTests(unittest.TestCase):
    OFF = ("feature-dev", "code-review", "pr-review-toolkit", "code-simplifier", "hookify",
           "claude-md-management", "typescript-lsp")
    ON = ("security-guidance", "gopls-lsp", "pyright-lsp")

    def test_repo_settings_say_which_plugins_are_off_and_on(self):
        plugins = json.loads(read("claude/settings.json"))["enabledPlugins"]
        expected = {"%s@claude-plugins-official" % name: name in self.ON
                    for name in self.OFF + self.ON}
        self.assertEqual(plugins, expected)

    @unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "needs bash and jq")
    def test_bootstrap_merge_keeps_plugins_off_and_keeps_the_users_choice(self):
        key = "feature-dev@claude-plugins-official"
        for label, user, expected in (
            ("fresh machine", {}, False),
            ("already off", {"enabledPlugins": {key: False}}, False),
            ("turned on by hand or by an earlier bootstrap", {"enabledPlugins": {key: True}},
             True),
        ):
            with self.subTest(label):
                self.assertIs(merge_settings(user)[key], expected)

    def test_brewfile_installs_timeout_and_pdftotext(self):
        formulae = re.findall(r'(?m)^brew "([^"]+)"', read("Brewfile"))
        for formula in ("coreutils", "poppler"):
            with self.subTest(formula=formula):
                self.assertEqual(formulae.count(formula), 1)


class CompactInstructionTests(unittest.TestCase):
    def test_global_rules_say_what_a_summary_keeps_and_drops(self):
        rules = read("claude/CLAUDE.md")
        headings = re.findall(r"(?m)^## .+$", rules)
        self.assertEqual(headings.count("## Compact instructions"), 1)
        self.assertEqual(headings[-1], "## Compact instructions")
        compact = prose(section(rules, "## Compact instructions"))
        for item in ("keep the goal", "each decision and its reason", "the options rejected",
                     "Hunter's design feedback verbatim", "render paths", "open items",
                     "the current branch and head SHA",
                     "Drop tool output that can be read again"):
            with self.subTest(item=item):
                self.assertIn(item, compact)

    def test_global_rules_keep_one_work_item_per_session(self):
        rules = prose(read("claude/CLAUDE.md"))
        self.assertIn("In the main session, run one work item per session, started in that "
                      "item's repo or worktree.", rules)
        self.assertIn("record the decisions and suggest a fresh session, and still do what "
                      "Hunter asked.", rules)
        self.assertIn("Hand PR and CI steps to the `runner` and gates to the `checker`.", rules)
        self.assertNotIn("start a fresh session.", rules)
        self.assertNotIn("PR, CI and queue steps", rules)


if __name__ == "__main__":
    unittest.main()
