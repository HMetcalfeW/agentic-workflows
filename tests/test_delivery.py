"""Code delivery requirements in the shared and generated skills."""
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

    def test_staging_handoff_preserves_git_permissions(self):
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                playbook = prose(skill("playbook", tier))
                self.assertIn("By default, stage with `git add` and hand off", playbook)
                self.assertIn("That handoff leaves delivery pending", playbook)
                self.assertIn("Never push to `main`, force-push, tag, release, merge a PR, "
                              "or approve or dismiss a review", playbook)
                self.assertIn("git commit -S --signoff", playbook)
                self.assertIn("gh pr create --draft", playbook)

    def test_delivery_requires_final_pr_score_verified_fixes_merge_and_apply(self):
        done = prose(section(skill("playbook"), "## 6. Definition of done for code delivery"))
        required = (
            "Each PR was opened and independently scored on its complete diff",
            "reviewer, numeric score and reviewed head SHA",
            "threshold and checks the repo requires",
            "Required findings were fixed and the fixes independently verified",
            "Re-review and rescore the complete PR diff on the current head",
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
