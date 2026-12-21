"""Context budget rules, the runner role, compaction windows and compact instructions."""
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

    def test_generator_fails_when_the_idle_limit_wording_moves(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for source in ("agents", "skills", "codex"):
            shutil.copytree(ROOT / source, root / source)
        (root / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/gen-codex.py", root / "scripts/gen-codex.py")
        path = root / "skills/playbook/SKILL.md"
        original = path.read_text(encoding="utf-8")
        self.assertIn("more than five minutes", original)
        path.write_text(original.replace("more than five minutes", "over five minutes"),
                        encoding="utf-8")
        result = subprocess.run([sys.executable, str(root / "scripts/gen-codex.py")],
                                capture_output=True, text=True, cwd=root)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("rule playbook-idle-limit matched 0 times", result.stderr)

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
                self.assertEqual(cells[-1],
                                 "edit files, resolve conflicts, merge, mark ready, approve")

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
                self.assertIn("to the `runner` with the exact branch, commit message and PR "
                              "number, Hunter's authorisation to commit and push, and the "
                              "`ws --as` name when there is a queue.", deliver)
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

    def test_runner_delivers_only_with_hunters_authorisation(self):
        self.assert_carries("Commit, push or open a pull request only when the brief says "
                            "Hunter authorised it.")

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

    def test_runner_changes_the_queue_only_through_ws_under_its_own_name(self):
        self.assert_carries("Change a work queue only through `ws`, with the `--as` name in "
                            "your brief.")

    def test_runner_stops_on_failure_except_for_a_broken_tool_shim(self):
        self.assert_carries("If a step fails, conflicts or is denied, stop and return it; do "
                            "not look for another route. The one exception is the playbook's "
                            "broken tool shim rule.")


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
