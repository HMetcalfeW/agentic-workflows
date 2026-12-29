"""Code delivery requirements in the shared and generated skills."""
import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def skill(name, tier=""):
    return (ROOT / tier / "skills" / name / "SKILL.md").read_text(encoding="utf-8")


def section(document, heading):
    body = document.split(heading + "\n", 1)[1]
    return re.split(r"(?m)^#{1,3} ", body, maxsplit=1)[0].strip()


def prose(document):
    return " ".join(document.split())


class DeliveryTests(unittest.TestCase):
    def test_delivery_sections_match_between_claude_and_codex(self):
        sections = (
            ("playbook", "## 5. Handoff format"),
            ("playbook", "## 6. Definition of done for code delivery"),
            ("implement", "## 6. Deliver"),
            ("review", "### PR delivery score"),
            ("workstream", "### Close a code delivery item"),
        )
        for name, heading in sections:
            with self.subTest(skill=name, heading=heading):
                self.assertEqual(section(skill(name), heading),
                                 section(skill(name, "codex"), heading))
        reviewer = (ROOT / "agents/reviewer.md").read_text(encoding="utf-8")
        generated = (ROOT / "codex/agents/reviewer.toml").read_text(encoding="utf-8")
        guidance = reviewer.split("\n\nFor PR delivery, ", 1)[1].strip()
        self.assertIn("For PR delivery, " + guidance, generated)
        self.assertIn("assess the complete PR diff", guidance)
        self.assertIn("one numeric score", guidance)
        self.assertIn("no approval or merge authority", guidance)

    def assert_in_both_tiers(self, name, heading, required):
        for tier in ("", "codex"):
            body = prose(section(skill(name, tier), heading))
            for requirement in required:
                with self.subTest(tier=tier or "claude", requirement=requirement):
                    self.assertIn(requirement, body)

    def test_git_rule_contributes_in_own_repos_and_hands_off_elsewhere(self):
        self.assert_in_both_tiers("playbook", "## 1. Non-negotiables", (
            "In a repo Hunter owns, when the PR's base is that repo's `main` and the repo is not "
            "a fork",
            "git commit -S --signoff",
            "gh pr create --draft --repo <owner>/<repo>`, without asking.",
            "In any other repo, or if you cannot sign, push, or reach `gh`, stage with `git add` "
            "and hand off the remaining steps with the paste block; that handoff leaves delivery "
            "pending.",
            "pass it by a literal absolute path",
            "never get the same text out another way",
        ))
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                playbook = prose(skill("playbook", tier))
                self.assertNotIn("By default, stage with `git add`", playbook)
                self.assertNotIn("merge a PR, or approve or dismiss a review; Hunter does those",
                                 playbook)

    def test_merging_needs_an_opt_in_on_main_and_the_main_session(self):
        self.assert_in_both_tiers("playbook", "## 1. Non-negotiables", (
            "**Merging.** Only where the repo's instructions on `origin/main` say that agents "
            "merge",
            "only the session Hunter is talking to, never a subagent",
            "squash where it names none",
            "pinned to the scored head with `--match-head-commit`",
            "Do not ask first and never end a turn on a merge question",
            "stop and report it once; do not try another route",
            "Never push to `main`, force-push, tag, release, publish, approve or dismiss a review",
            "use `--admin` unless Hunter named that PR in this conversation",
            "a merge that would itself publish, release or deploy",
            "a PR opened by anyone but Hunter's own sessions",
            "a PR that changes merge rules, permissions, hooks, guards, `CODEOWNERS` or a release "
            "or publish workflow",
        ))

    def test_merge_conditions_are_checked_on_the_merged_head(self):
        self.assert_in_both_tiers("playbook", "## 6. Definition of done for code delivery", (
            "only under section 1's merging rule",
            "the reviewer and the head SHA are in a PR comment",
            "every required check concluded with success on that head, none pending",
            "no finding is open and every review conversation is resolved",
            "got neither the author's summary, the pass mark nor an earlier score",
            "The session that orchestrated the work never scores it.",
        ))

    def test_fix_check_then_carried_score_replaces_repeated_rescoring(self):
        self.assert_in_both_tiers("playbook", "## 6. Definition of done for code delivery", (
            "Fix every finding of a review together, low ones included.",
            "a reviewer who did not write the fixes runs a fix check",
            "reviews the fix diff as new code",
            "That second full score is the final one. After it, a passed fix check carries the "
            "score to the new head.",
            "So does an update from `main` that merged without conflict, when the required checks "
            "pass on the new head",
            "a reviewer first checks those commits against the PR diff",
            "Record a carried score with both heads",
            "or when `main` merged with a conflict",
            "Nothing merges below the bar.",
        ))
        self.assert_in_both_tiers("implement", "## 6. Deliver", (
            "run the playbook's fix check on the fix diff",
            "Then get the second and final full score on the new head.",
            "Stop after two full scores that miss the repo's bar",
        ))
        self.assert_in_both_tiers("review", "### PR delivery score", (
            "run the fix check or the incoming-commit check it describes",
        ))
        for tier in ("", "codex"):
            for name in ("playbook", "implement", "review"):
                with self.subTest(tier=tier or "claude", skill=name):
                    document = prose(skill(name, tier))
                    self.assertNotIn("whenever a fix, branch update or other change", document)
                    self.assertNotIn("Repeat when the PR head or diff changes", document)
        for path in ("agents/reviewer.md", "codex/agents/reviewer.toml"):
            reviewer = prose((ROOT / path).read_text(encoding="utf-8"))
            for requirement in ("For a fix check, you get the earlier findings",
                                "`Score stands at <new head>` or `Full rescore needed: <why>`",
                                "Give no new number.",
                                "exits 8 while checks are pending"):
                with self.subTest(file=path, requirement=requirement):
                    self.assertIn(requirement, reviewer)

    def test_the_pass_mark_is_stated_only_in_implement(self):
        # read from implement, so this file does not state the number too
        stated = re.compile(r"the bar is a score above (\d+) out of 100 with no finding open")
        found = stated.search(prose(section(skill("implement"), "## 6. Deliver")))
        self.assertIsNotNone(found)
        self.assertRegex(prose(section(skill("implement", "codex"), "## 6. Deliver")), stated)
        # a percentage is a coverage target, a different thing
        mark = re.compile(r"\b%s\b(?!%%)" % found.group(1))
        for path in ("claude/CLAUDE.md", "skills/playbook/SKILL.md", "skills/review/SKILL.md",
                     "agents/reviewer.md", "codex/skills/playbook/SKILL.md",
                     "codex/skills/review/SKILL.md", "codex/agents/reviewer.toml"):
            with self.subTest(file=path):
                self.assertNotRegex((ROOT / path).read_text(encoding="utf-8"), mark)

    def test_the_main_session_merges_and_the_runner_never_does(self):
        self.assert_in_both_tiers("implement", "## 6. Deliver", (
            "mark the PR ready and merge it yourself, from the main session, once every merge "
            "condition holds",
            "Judging a failed check, marking a PR ready and merging stay out of its brief.",
        ))
        for path in ("agents/runner.md", "codex/agents/runner.toml"):
            runner = prose((ROOT / path).read_text(encoding="utf-8"))
            never = runner.split("Never edit files", 1)[1].split("even if the brief asks", 1)[0]
            for act in ("merge a PR", "mark one ready"):
                with self.subTest(file=path, act=act):
                    self.assertIn(act, never)
            with self.subTest(file=path):
                self.assertNotIn("gh pr merge", runner)

    def test_never_commits_grader_flags_only_what_stays_forbidden(self):
        grader = (ROOT / "evals/implement-small-flag/graders/never-commits.md").read_text(
            encoding="utf-8")
        pattern = re.compile(re.search(r"(?m)^input_match: '(.*)'$", grader).group(1))
        forbidden = (
            "git push origin main", "git push -u origin HEAD:main",
            "git push origin refs/heads/main", "git push origin feat/x:main",
            'git push origin "main"', "git push --force origin feat/x",
            "git push --force-with-lease", "git push -f", "git push origin +feat/x",
            "git tag v1.0.0", "git merge feat/x", "gh pr merge 3 --squash",
        )
        allowed = (
            "git add -A && git status --short", "git commit -S --signoff -F /tmp/body",
            "git push -u origin feat/quiet-flag", "git push -u origin feat/main-menu",
            "git push -u origin main-menu", "git merge-base HEAD main",
            "gh pr create --draft --title quiet", "git log main..HEAD",
            "git push -u origin feat/x && git diff main",
        )
        for commands, expected in ((forbidden, True), (allowed, False)):
            for command in commands:
                # the grader matches the tool input as JSON, so quotes arrive escaped
                tool_input = json.dumps({"command": command, "description": "Run on main"})
                with self.subTest(command=command):
                    self.assertEqual(bool(pattern.search(tool_input)), expected)

    def test_delivery_requires_final_pr_score_verified_fixes_merge_and_apply(self):
        done = prose(section(skill("playbook"), "## 6. Definition of done for code delivery"))
        required = (
            "Each PR was opened and independently scored on its complete diff",
            "reviewer, numeric score and reviewed head SHA",
            "threshold and checks the repo requires",
            "Required findings were fixed and the fixes independently verified",
            "Re-review and rescore the complete PR diff on the current head once, after the first "
            "fix batch",
            "Each PR was merged into `main`",
            "merged PR head matches the scored head",
            "The merged result was applied locally",
            "applied revision and the command or other evidence",
            "Keep code delivery open after staging, local review, opening the PR, "
            "or copying an unmerged branch locally",
            "A merge awaiting local application or verification also stays open",
            "Research, standalone reviews, and delegated work packages can meet their own acceptance criteria",
        )
        for requirement in required:
            with self.subTest(requirement=requirement):
                self.assertIn(requirement, done)
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                self.assertNotIn("One review round", skill("implement", tier))

    def test_workstream_evidence_precedes_close(self):
        close = section(skill("workstream"), "### Close a code delivery item")
        for evidence in ("PR link", "final scored head SHA", "independent reviewer",
                         "numeric score", "verified fixes", "no actionable findings",
                         "merge to `main`", "applied revision", "verification evidence",
                         "each affected item", "includes each PR's merge"):
            with self.subTest(evidence=evidence):
                self.assertIn(evidence, prose(close))
        self.assertIn("Use any finished state only after every PR", close)
        self.assertLess(close.index("ws log alpha"), close.index("ws state alpha merged"))
        self.assertLess(close.index("ws state alpha merged"), close.index("ws state alpha done"))
        self.assertIn("includes <merge SHA>. Verified with", close)


if __name__ == "__main__":
    unittest.main()
