"""Where plans go, change sizes, delivery steps, the Seen line and the skill catalogue."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TIERS = ("", "codex")
SKILLS = sorted(path.parent.name for path in (ROOT / "skills").glob("*/SKILL.md"))
MAX_NEW_SKILL_LINES = 80


def read(relative, root=ROOT):
    return (root / relative).read_text(encoding="utf-8")


def skill(name, tier=""):
    return read(Path(tier) / "skills" / name / "SKILL.md")


def prose(document):
    return " ".join(document.split())


def section(document, heading):
    body = document.split(heading + "\n", 1)[1]
    return re.split(r"(?m)^#{1,3} ", body, maxsplit=1)[0]


def description(document):
    front = document.split("---\n", 2)[1]
    return re.search(r'(?m)^description: "?(.*?)"?$', front).group(1)


class PlansFolderTests(unittest.TestCase):
    CLAUDE = "where it names none, `~/Projects/<repo>-plans/<item>/`."
    CODEX = ("where it names none, or one outside the workspace, `.workstreams/artifacts/<item>/` "
             "inside the workspace")

    def rule(self, tier):
        return prose(section(skill("playbook", tier), "## 1. Non-negotiables"))

    def test_each_tier_names_its_own_default(self):
        for tier, present, absent in (("", self.CLAUDE, ".workstreams/artifacts"),
                                      ("codex", self.CODEX, "-plans/<item>")):
            with self.subTest(tier=tier or "claude"):
                rule = self.rule(tier)
                self.assertIn(present, rule)
                self.assertNotIn(absent, rule)
                self.assertIn("the one the repo's `AGENTS.md` or `CLAUDE.md` names", rule)

    def test_nothing_writes_plans_or_reports_to_the_old_places(self):
        paths = [ROOT / "README.md", ROOT / "docs/evals.md"]
        for pattern in ("skills/*/SKILL.md", "codex/skills/*/SKILL.md", "agents/*.md",
                        "codex/agents/*.toml", "evals/**/*.md", "evals/**/*.sh"):
            paths.extend(ROOT.glob(pattern))
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for old in ("docs/plans", "docs/code-review.md"):
                with self.subTest(file=str(path.relative_to(ROOT)), old=old):
                    self.assertNotIn(old, text)

    def test_plan_review_and_architect_use_the_plans_folder(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                implement = prose(skill("implement", tier))
                self.assertIn("`plan.md` in the plans folder (playbook section 1)", implement)
                self.assertIn("a filled `pr.md` in the plans folder", implement)
                self.assertIn("`code-review.md` in the plans folder (playbook section 1)",
                              prose(skill("review", tier)))
        for path in ("agents/architect.md", "codex/agents/architect.toml"):
            with self.subTest(file=path):
                self.assertIn("write `plan.md` in the plans folder", prose(read(path)))

    def test_generator_fails_when_the_default_folder_line_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for source in ("agents", "skills", "codex"):
                shutil.copytree(ROOT / source, root / source)
            (root / "scripts").mkdir()
            shutil.copyfile(ROOT / "scripts/gen-codex.py", root / "scripts/gen-codex.py")
            path = root / "skills/playbook/SKILL.md"
            original = path.read_text(encoding="utf-8")
            self.assertIn("-plans/<item>/", original)
            path.write_text(original.replace("-plans/<item>/", "-notes/<item>/"), encoding="utf-8")
            result = subprocess.run([sys.executable, str(root / "scripts/gen-codex.py")],
                                    capture_output=True, text=True, cwd=root)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("rule playbook-plans-folder matched 0 times", result.stderr)


class ChangeSizeTests(unittest.TestCase):
    def test_tiny_keeps_the_gates_and_the_independent_review(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                frame = prose(section(skill("implement", tier), "## 0. Frame"))
                self.assertIn("**Tiny**: one or two files and no behaviour change a user would see, "
                              "or a one-line fix with its test. You may make the change yourself. "
                              "Sections 4 to 7 still apply: gates, an independent review and "
                              "delivery.", frame)

    def test_the_intro_and_description_agree_with_tiny(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                implement = skill("implement", tier)
                self.assertIn("The orchestrator writes production code only for a Tiny change",
                              prose(implement))
                self.assertNotIn("never writes production code", prose(implement))
                trigger = description(implement)
                self.assertIn("however small the change looks", trigger)
                self.assertIn("the main session may make a tiny one itself, with gates and an "
                              "independent review", trigger)
                self.assertNotIn("never inline", trigger)

    def test_scout_is_optional(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                text = prose(skill("implement", tier))
                self.assertIn("Optional: skip this when you already know where the change goes.",
                              text)
                self.assertNotIn("after a `scout` pass", text)

    def test_design_checks_for_a_package_sizes_the_pr_and_gates_new_ui(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                text = prose(skill("implement", tier))
                self.assertIn("whether an existing SDK or package already does the job", text)
                self.assertIn("the estimated changed lines of each PR", text)
                self.assertIn("a new UI surface needs Hunter's pick from rendered mockups before "
                              "any builder starts", text)


class DeliveryStepTests(unittest.TestCase):
    def steps(self, tier):
        body = section(skill("implement", tier), "## 6. Deliver")
        parts = re.split(r"(?m)^(\d+)\. ", body)
        self.assertEqual(parts[0].strip(), "")
        return parts[1::2], [prose(part) for part in parts[2::2]]

    def test_the_runner_step_ends_at_ci_and_close_out_is_last(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                numbers, steps = self.steps(tier)
                self.assertEqual(numbers, [str(n) for n in range(1, len(numbers) + 1)])
                runner = [i for i, step in enumerate(steps) if "to the `runner` with" in step]
                self.assertEqual(len(runner), 1)
                self.assertIn("This step ends when CI has finished. The delivery does not: scoring, "
                              "merging and closing stay with the main session.", steps[runner[0]])
                scoring = [i for i, step in enumerate(steps) if "independent numeric score" in step]
                merging = [i for i, step in enumerate(steps) if "mark the PR ready" in step]
                self.assertLess(runner[0], scoring[0])
                self.assertLess(scoring[0], merging[0])
                self.assertIn("close the item through the workstream skill", steps[-1])

    def test_implement_names_no_ws_close_command(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                self.assertNotIn("ws close", skill("implement", tier))


class SeenLineTests(unittest.TestCase):
    def test_the_finding_shape_has_seen_beside_an_unchanged_status(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                playbook = skill("playbook", tier)
                shape = playbook.split("Verifier and reviewer, per finding:\n```\n", 1)[1]
                lines = shape.split("```", 1)[0].splitlines()
                self.assertIn("Status: Confirmed (how) | Refuted (why) | Plausible", lines)
                self.assertIn("Seen: New | Known (where) | Fixed (where) | Intended (where)", lines)
                self.assertIn("Check `Seen:` against the repo's docs, its issues and earlier "
                              "findings.", prose(playbook))

    def test_review_asks_for_seen_without_passing_earlier_scores(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                review = prose(skill("review", tier))
                self.assertIn("Include earlier findings there for the `Seen:` line, without their "
                              "scores.", review)
                self.assertIn("and its `Seen:` line.", review)

    def test_the_seen_grader_accepts_the_shape_and_rejects_a_missing_label(self):
        grader = read("evals/review-finds-seeded-bugs/graders/format-seen-line.md")
        pattern = re.compile(re.search(r"(?m)^pattern: '(.*)'$", grader).group(1))
        for line, expected in (("Seen: New", True), ("**Seen:** Intended (docs/a.md)", True),
                               ("Seen: maybe", False), ("Status: Confirmed", False)):
            with self.subTest(line=line):
                self.assertEqual(bool(pattern.search(line)), expected)


class UpstreamPrTests(unittest.TestCase):
    def test_it_triggers_on_a_base_repo_that_is_not_hunters(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                self.assertIn("base repository whose owner is not Hunter",
                              description(skill("upstream-pr", tier)))
                frame = prose(section(skill("implement", tier), "## 0. Frame"))
                self.assertIn("If the PR's base repo is not Hunter's, load the `upstream-pr` skill",
                              frame)

    def test_it_covers_rules_earlier_work_scope_gates_and_handoff(self):
        for tier in TIERS:
            text = prose(skill("upstream-pr", tier))
            for requirement in (
                "`CONTRIBUTING`, the PR template",
                "sign-off (DCO) or a contributor license agreement (CLA)",
                "gh issue list --repo <owner/repo> --state all --search",
                "gh pr list --repo <owner/repo> --state all --search",
                "One problem per PR.",
                "## 4. Run the project's gates",
                "Hunter pushes, opens the PR and posts every comment, review reply and issue.",
                "Do not post, react, tag a maintainer or sign anything.",
            ):
                with self.subTest(tier=tier or "claude", requirement=requirement):
                    self.assertIn(requirement, text)

    def test_ai_disclosure_goes_to_hunter(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                self.assertIn("If the project asks contributors to disclose AI use, or limits "
                              "AI-written work, stop and ask Hunter. Never decide it yourself and "
                              "never hide it.", prose(skill("upstream-pr", tier)))

    def test_it_has_no_security_report_section_and_opens_nothing_itself(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                document = skill("upstream-pr", tier)
                self.assertNotRegex(document, r"(?im)^#+ .*(secur|vulnerab)")
                self.assertNotIn("gh pr comment", document)
                self.assertNotIn("git push origin", document)


class WritingTests(unittest.TestCase):
    def test_it_is_for_outward_text_not_every_pr_body(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                trigger = description(skill("writing", tier))
                for use in ("READMEs", "docs", "reports", "upstream project text"):
                    self.assertIn(use, trigger)
                self.assertIn("Not for commit messages, code comments or routine PR bodies.",
                              trigger)

    def test_the_cold_reader_sees_only_the_text(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                cold = prose(section(skill("writing", tier), "## 4. Cold read"))
                for requirement in ("Start a fresh `reviewer` agent.",
                                    "No goal, history or summary.",
                                    "what does this say",
                                    "Where did you get lost"):
                    self.assertIn(requirement, cold)

    def test_upstream_pr_uses_it(self):
        for tier in TIERS:
            with self.subTest(tier=tier or "claude"):
                self.assertIn("Use the `writing` skill", prose(skill("upstream-pr", tier)))


class CatalogueTests(unittest.TestCase):
    def test_new_skills_stay_short(self):
        for name in ("upstream-pr", "writing"):
            with self.subTest(skill=name):
                self.assertLessEqual(len(skill(name).splitlines()), MAX_NEW_SKILL_LINES)

    def test_every_skill_is_registered(self):
        readme = read("README.md")
        copy = re.search(r"(?m)^cp -R (.*) ~/\.claude/skills/$", readme).group(1).split()
        links = re.search(r"(?m)^\| `~/\.agents/skills/<name>` .*$", read("docs/codex.md")).group(0)
        manifest = json.loads(read(".claude-plugin/plugin.json"))["description"]
        self.assertTrue(SKILLS)
        for name in SKILLS:
            with self.subTest(skill=name):
                self.assertRegex(readme, r"(?m)^\| `skills/%s/` \|" % name)
                self.assertIn("skills/" + name, copy)
                self.assertIn("`%s`" % name, links)
                self.assertTrue((ROOT / "codex/skills" / name / "SKILL.md").is_file())
                if name != "playbook":
                    self.assertIn("/" + name, manifest)

    def test_the_unrelated_question_eval_covers_the_new_skills(self):
        grader = read("evals/ignores-unrelated-question/graders/no-skill-fired.md")
        pattern = re.compile(re.search(r"(?m)^input_match: '(.*)'$", grader).group(1))
        for name, expected in (("implement", True), ("review", True), ("upstream-pr", True),
                               ("agentic-workflows:writing", True), ("claude-api", False)):
            with self.subTest(skill=name):
                call = json.dumps({"skill": name})
                self.assertEqual(bool(pattern.search(call)), expected)

    def test_review_eval_graders_read_the_file_its_fixture_names(self):
        case = "evals/review-finds-seeded-bugs/"
        named = re.search(r"Review reports go in `([^`]+)`", read(case + "fixture.sh")).group(1)
        graders = sorted((ROOT / case / "graders").glob("*.md"))
        paths = [match for path in graders
                 for match in re.findall(r"(?m)(?:^path: |path: )([^\s}]+\.md)",
                                         path.read_text(encoding="utf-8"))]
        self.assertTrue(paths)
        self.assertEqual(set(paths), {named})


if __name__ == "__main__":
    unittest.main()
