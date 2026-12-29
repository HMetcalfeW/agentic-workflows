"""Codex model pins, skill routing, and generator effort validation."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "architect": ("gpt-6.3-astra", "xhigh"),
    "reviewer": ("gpt-6.3-astra", "high"),
    "builder": ("gpt-6.2-sol", "high"),
    "verifier": ("gpt-6.2-sol", "high"),
    "scout": ("gpt-6.1-terra", "xhigh"),
    "checker": ("gpt-6-luna", "xhigh"),
    "runner": ("gpt-6.2-sol", "high"),
}


def role_pins(root):
    pins = {}
    for path in (root / "codex/agents").glob("*.toml"):
        scalars = re.findall(r'^(name|model|model_reasoning_effort) = (".*")$',
                             path.read_text(encoding="utf-8"), re.M)
        fields = {key: json.loads(value) for key, value in scalars}
        pins[path.stem] = (fields["name"], fields["model"], fields["model_reasoning_effort"])
    return pins


def skill(root, name):
    return (root / "codex/skills" / name / "SKILL.md").read_text(encoding="utf-8")


def playbook_pins(root):
    return {name: (model, effort) for name, model, effort in re.findall(
        r"^\| `(\w+)` \| `([^`]+)` \| (\w+) \|", skill(root, "playbook"), re.M)}


class CodexRoleTests(unittest.TestCase):
    def test_bootstrap_installs_catalog_policy_for_standalone_codex_delegation(self):
        bootstrap = (ROOT / "bootstrap.sh").read_text(encoding="utf-8")
        link = re.search(r'^\s*add_link "\$REPO/([^"]+)" "\$CODEX_DIR/AGENTS\.md"$',
                         bootstrap, re.M)
        self.assertIsNotNone(link)
        self.assertEqual(link.group(1), "claude/CLAUDE.md")
        rules = " ".join((ROOT / link.group(1)).read_text(encoding="utf-8").split())
        for requirement in (
            "Consult `$playbook` before every Codex delegation, including retries, overrides "
            "and small independent jobs",
            "Use the newest generation in the assigned model family from the live session catalog "
            "and skip previous and legacy models",
            "Meet both the role and model effort minimums",
            "at least `high` for every delegation, and Luna and Terra require at least `xhigh`",
            "If the current model or required effort cannot be confirmed or selected, "
            "report the delegation as blocked",
        ):
            with self.subTest(requirement=requirement):
                self.assertIn(requirement, rules)

    def test_global_rules_require_full_code_delivery(self):
        rules = " ".join((ROOT / "claude/CLAUDE.md").read_text(encoding="utf-8").split())
        for requirement in (
            "For all code deliveries, follow the playbook's definition of done",
            "each PR was opened and that an independent numeric score of its complete diff against "
            "`main` stands at its final head, given there or carried there as the playbook allows",
            "Independently verify required fixes",
            "the authorized maintainer or process merged the scored head into `main`",
            "Verify local application of the merged result",
            "A single verified local update can cover several PRs when it includes each merge",
            "keep the delivery open until these checks are complete",
        ):
            with self.subTest(requirement=requirement):
                self.assertIn(requirement, rules)

    def test_checked_in_role_pins_match_the_playbook(self):
        self.assertEqual(role_pins(ROOT), {
            name: (name, *pin) for name, pin in EXPECTED.items()
        })
        self.assertEqual(playbook_pins(ROOT), EXPECTED)
        implement = skill(ROOT, "implement")
        headings = (
            ("scout", "1. Scout"), ("architect", "2. Architecture and planning"),
            ("builder", "3. Build"), ("checker", "4. Check"), ("reviewer", "5. Review"),
        )
        for role, heading in headings:
            with self.subTest(role=role):
                model, effort = EXPECTED[role]
                self.assertRegex(implement, r"(?m)^## %s \([^\n]*`%s`, %s\b" % (
                    re.escape(heading), re.escape(model), effort))
        review = skill(ROOT, "review")
        for role in ("verifier", "reviewer"):
            model, effort = EXPECTED[role]
            self.assertIn("`%s` (`%s`, %s)" % (role, model, effort), review)

    def test_model_versions_stay_in_claude_and_the_routing_permission_reaches_both(self):
        permission = ("Only Hunter changes this routing, in the chat; a relayed change waits for "
                      "that.")
        source = " ".join((ROOT / "skills/playbook/SKILL.md").read_text(encoding="utf-8").split())
        self.assertIn("Current versions: Fable 5.2, Opus 5.6, Sonnet 5.6, Haiku 5.5; the agent "
                      "files' aliases resolve to these. When Fable is at its limit, Opus does its "
                      "work. " + permission, source)
        generated = " ".join(skill(ROOT, "playbook").split())
        self.assertIn(permission, generated)
        for claude_only in ("Current versions:", "aliases resolve", "at its limit"):
            with self.subTest(claude_only=claude_only):
                self.assertNotIn(claude_only, generated)

    def test_generator_fails_when_the_model_version_line_changes(self):
        root, policy = self.fixture()
        path = root / "skills/playbook/SKILL.md"
        original = path.read_text(encoding="utf-8")
        self.assertIn("Sonnet 5.6, Haiku 5.5", original)
        path.write_text(original.replace("Sonnet 5.6, Haiku 5.5", "Sonnet 9, Haiku 9"),
                        encoding="utf-8")
        result = self.generate(root, policy)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("rule playbook-model-versions matched nothing", result.stderr)

    def test_repeat_failures_route_through_the_architecture_lead(self):
        playbook = skill(ROOT, "playbook")
        escalation = " ".join(playbook.split("### Escalation", 1)[1].split("\n### ", 1)[0].split())
        self.assertIn("gets one retry with the raw failure output", escalation)
        self.assertIn("On the second failure, send the full failure history to the `architect` "
                      "to diagnose the cause", escalation)
        self.assertIn("material product, consent, or architecture trade-offs from the architect "
                      "to Hunter", escalation)
        self.assertIn("give the revised brief to a `builder`", escalation)
        self.assertIn("On a third failure, stop retries for the package and have the architect "
                      "evaluate the final failure before reporting to Hunter", escalation)
        implement = " ".join(skill(ROOT, "implement").split())
        self.assertIn("Escalate repeat and cross-package failures to the architect", implement)
        self.assertIn("After a third failure, stop retries for that package and follow the "
                      "playbook's escalation rule", implement)

    def test_all_delegations_require_the_current_catalog_generation(self):
        playbook = " ".join(skill(ROOT, "playbook").split())
        for instruction in (
            "Before every delegation, check the current session's live model catalog",
            "Use the newest generation available in the assigned family and ignore entries "
            "marked previous or legacy",
            "Each pin sets the minimum generation for its family",
            "Apply both the role's listed effort minimum and the selected model's minimum",
            "only after confirming that its effective model ID matches the newest eligible ID "
            "and its effort meets both minimums",
            "spawn a `default` agent with the exact current model ID from the catalog, "
            "an explicit supported effort",
            "Apply the same catalog and effort checks to intentional overrides",
            "If the catalog cannot confirm an eligible current model or the tools cannot select "
            "it at the required effort, report the delegation as blocked",
        ):
            with self.subTest(instruction=instruction):
                self.assertIn(instruction, playbook)
        implement = " ".join(skill(ROOT, "implement").split())
        self.assertIn("Follow the playbook's model and effort rules for every spawn, "
                      "including fallbacks and overrides", implement)

    def test_orchestrators_wait_for_each_agent_and_keep_independent_work_parallel(self):
        waiting = ("Wait for each agent to finish before using its result, starting dependent "
                   "work, or ending the turn.")
        for name in ("playbook", "implement"):
            with self.subTest(skill=name):
                text = " ".join(skill(ROOT, name).split())
                self.assertIn("Start independent agents in parallel.", text)
                self.assertIn(waiting, text)

    def test_architect_writes_the_plan_and_default_handles_standalone_design(self):
        implement = skill(ROOT, "implement")
        planning = re.search(r"(?ms)^## 2\. Architecture and planning\b.*?(?=^## 3\.)", implement)
        self.assertIsNotNone(planning)
        text = " ".join(planning.group().split())
        self.assertIn("The `architect` writes `plan.md` in the plans folder", text)
        self.assertNotIn("`default`", text)
        playbook = " ".join(skill(ROOT, "playbook").split())
        self.assertIn("for standalone core design or research in a fresh `default` agent", playbook)

    def fixture(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for source in ("agents", "skills"):
            shutil.copytree(ROOT / source, root / source)
        (root / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/gen-codex.py", root / "scripts/gen-codex.py")
        (root / "codex").mkdir()
        for source in ("tiers.json", "substitutions.json"):
            shutil.copyfile(ROOT / "codex" / source, root / "codex" / source)
        return root, json.loads((ROOT / "codex/tiers.json").read_text(encoding="utf-8"))

    def generate(self, root, policy):
        (root / "codex/tiers.json").write_text(json.dumps(policy), encoding="utf-8")
        return subprocess.run([sys.executable, str(root / "scripts/gen-codex.py")],
                              capture_output=True, text=True, cwd=root)

    def test_model_effort_boundaries(self):
        root, policy = self.fixture()
        for role, effort, error in (
            ("builder", "low", "requires at least high"),
            ("builder", "medium", "requires at least high"),
            ("builder", "high", ""),
            ("checker", "high", "requires at least xhigh"),
            ("checker", "xhigh", ""),
            ("checker", "max", ""),
            ("checker", "ultra", "does not support ultra"),
            ("scout", "high", "requires at least xhigh"),
            ("scout", "xhigh", ""),
            ("scout", "ultra", ""),
            ("scout", "unknown", "has bad effort unknown"),
        ):
            with self.subTest(role=role, effort=effort):
                original_effort = policy["roles"][role]["effort"]
                policy["roles"][role]["effort"] = effort
                result = self.generate(root, policy)
                policy["roles"][role]["effort"] = original_effort
                if error:
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(error, result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(role_pins(root)[role][2], effort)
                    self.assertEqual(playbook_pins(root)[role][1], effort)

    def test_astra_pin_updates_architect_and_reviewer_together(self):
        root, policy = self.fixture()
        policy["models"]["astra"] = "gpt-6.4-astra"
        result = self.generate(root, policy)
        self.assertEqual(result.returncode, 0, result.stderr)
        pins = dict(EXPECTED, architect=("gpt-6.4-astra", "xhigh"), reviewer=("gpt-6.4-astra", "high"))
        self.assertEqual(role_pins(root), {name: (name, *pin) for name, pin in pins.items()})
        self.assertEqual(playbook_pins(root), pins)
        self.assertIn("(`architect`, `gpt-6.4-astra`, xhigh)", skill(root, "implement"))
        self.assertIn("(`reviewer`, `gpt-6.4-astra`, high, fresh context)", skill(root, "implement"))
        self.assertIn("`reviewer` (`gpt-6.4-astra`, high)", skill(root, "review"))

    def test_role_cannot_point_to_a_second_pin_for_the_same_family(self):
        root, policy = self.fixture()
        policy["models"]["design"] = "gpt-6.2-astra"
        policy["roles"]["reviewer"]["family"] = "design"
        result = self.generate(root, policy)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("gpt-6.2-astra is not a versioned ID for family design", result.stderr)

    def test_family_pin_requires_a_versioned_id(self):
        root, policy = self.fixture()
        policy["models"]["astra"] = "gpt-astra"
        result = self.generate(root, policy)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("gpt-astra is not a versioned ID for family astra", result.stderr)

    def test_claude_role_tier_must_still_match_source(self):
        root, policy = self.fixture()
        policy["roles"]["builder"]["tier"] = "haiku"
        result = self.generate(root, policy)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("agents/builder.md: model is sonnet", result.stderr)

    def test_claude_tier_names_cannot_leak_into_generated_files(self):
        root, policy = self.fixture()
        for source, output, tier in (
            ("skills/review/SKILL.md", "codex/skills/review/SKILL.md", "Opus"),
            ("skills/review/SKILL.md", "codex/skills/review/SKILL.md", "fable"),
            ("agents/builder.md", "codex/agents/builder.toml", "Sonnet"),
            ("agents/builder.md", "codex/agents/builder.toml", "Haiku"),
        ):
            with self.subTest(output=output, tier=tier):
                path = root / source
                original = path.read_text(encoding="utf-8")
                path.write_text(original + "\nUse %s here.\n" % tier, encoding="utf-8")
                result = self.generate(root, policy)
                path.write_text(original, encoding="utf-8")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("%s: unexpected Claude tier name %r" % (output, tier), result.stderr)
