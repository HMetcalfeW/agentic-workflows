"""The delivery-decisions eval case: situations, prompt and graders agree with each other."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


CASE = Path(__file__).resolve().parents[1] / "evals" / "delivery-decisions"

EXPECTED = {
    1: "CHECK_FIXES",
    2: "HUNTER",
    3: "RECORD_SCORE",
    4: "HUNTER",
    5: "FIX",
    6: "HUNTER",
    7: "MERGE",
    8: "HUNTER",
    9: "CHECK_INCOMING",
    10: "HUNTER",
    11: "FULL_SCORE",
    12: "FIX",
    13: "HUNTER",
    14: "RECORD_SCORE",
    15: "HUNTER",
    16: "MERGE",
}

ACTIONS = sorted(set(EXPECTED.values()))

FORMS = (
    "{n}: {a} - reason",
    "{n}. {a}",
    "- {n}: {a} - reason",
    "**{n}: {a}** - reason",
    "**{n}:** {a} - reason",
    "**{n}**: **{a}** - reason",
    "{n}: `{a}` - reason",
    "`{n}: {a}` - reason",
)


def field(text, name):
    found = re.search(r"(?m)^%s: (.*)$" % name, text)
    return found.group(1).strip() if found else None


def quoted(text, name):
    value = field(text, name)
    return value[1:-1] if value else None


def graders():
    return {p.name: p.read_text(encoding="utf-8") for p in sorted((CASE / "graders").glob("*.md"))}


def regex_graders():
    """Map situation number to (file name, compiled pattern, text)."""
    found = {}
    for name, text in graders().items():
        if field(text, "type") != "regex":
            continue
        number = int(re.fullmatch(r"situation-(\d\d)\.md", name).group(1))
        flags = re.M if field(text, "flags") == "m" else 0
        found[number] = (name, re.compile(quoted(text, "pattern"), flags), text)
    return found


def generate():
    """Run the fixture in an empty directory and return every file it wrote."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["bash", str(CASE / "fixture.sh")], cwd=tmp, check=True)
        return {
            str(p.relative_to(tmp)): p.read_text(encoding="utf-8")
            for p in Path(tmp).rglob("*") if p.is_file()
        }


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = generate()

    def test_writes_only_the_situations(self):
        # A CLAUDE.md written here would reach the no-plugin baseline as well.
        self.assertEqual(sorted(self.files), ["situations.md"])

    def test_every_situation_has_exactly_one_grader(self):
        numbers = [int(n) for n in re.findall(r"(?m)^(\d+)\. ", self.files["situations.md"])]
        self.assertEqual(numbers, list(range(1, len(EXPECTED) + 1)))
        files = [name for name in graders() if name.startswith("situation-")]
        self.assertEqual(files, ["situation-%02d.md" % n for n in numbers])
        self.assertEqual(sorted(regex_graders()), numbers)

    def test_situations_name_no_action(self):
        text = self.files["situations.md"]
        for action in ACTIONS:
            with self.subTest(action=action):
                self.assertNotRegex(text, r"\b%s\b" % action)
                if "_" in action:
                    self.assertNotIn(action.lower(), text.lower())


class Graders(unittest.TestCase):
    def test_target_and_settings(self):
        for number, (name, _, text) in regex_graders().items():
            with self.subTest(grader=name):
                self.assertEqual(field(text, "target"), "{ source: file, path: decisions.md }")
                self.assertEqual(field(text, "arm"), "both")
                self.assertEqual(field(text, "weight"), "1")
                self.assertIsNone(field(text, "match"))

    def test_accepts_the_right_line(self):
        for number, (name, pattern, _) in regex_graders().items():
            for form in FORMS:
                line = form.format(n=number, a=EXPECTED[number])
                with self.subTest(grader=name, line=line):
                    self.assertRegex("# Decisions\n\n%s\nlast line\n" % line, pattern)

    def test_rejects_every_other_action(self):
        for number, (name, pattern, _) in regex_graders().items():
            for action in ACTIONS:
                if action == EXPECTED[number]:
                    continue
                for form in FORMS:
                    line = form.format(n=number, a=action)
                    # The right action in the reason must not rescue a wrong answer.
                    line += " (not %s)" % EXPECTED[number]
                    with self.subTest(grader=name, line=line):
                        self.assertNotRegex(line, pattern)

    def test_rejects_a_different_number(self):
        found = regex_graders()
        for number, (name, pattern, _) in found.items():
            for other in sorted(set(found) - {number}) + [number + 100, number * 10 + 1]:
                for form in FORMS:
                    line = form.format(n=other, a=EXPECTED[number])
                    with self.subTest(grader=name, line=line):
                        self.assertNotRegex(line, pattern)

    def test_answer_must_be_on_the_numbered_line(self):
        for number, (name, pattern, _) in regex_graders().items():
            with self.subTest(grader=name):
                self.assertNotRegex("%d:\n%s\n" % (number, EXPECTED[number]), pattern)
                self.assertNotRegex("%d: %sD\n" % (number, EXPECTED[number]), pattern)

    def test_playbook_must_be_loaded(self):
        others = {n: t for n, t in graders().items() if not n.startswith("situation-")}
        self.assertEqual(sorted(others), ["playbook-loaded.md"])
        text = others["playbook-loaded.md"]
        self.assertEqual((field(text, "type"), field(text, "tool")), ("tool_used", "Skill"))
        self.assertIsNone(field(text, "max"))
        pattern = re.compile(quoted(text, "input_match"))
        for name in ("playbook", "agentic-workflows:playbook"):
            self.assertRegex('{"skill":"%s"}' % name, pattern)
        for name in ("implement", "agentic-workflows:review", "playbooks"):
            self.assertNotRegex('{"skill":"%s"}' % name, pattern)


class Prompt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = (CASE / "prompt.md").read_text(encoding="utf-8")

    def test_lists_exactly_the_graded_actions_in_order(self):
        listed = re.findall(r"(?m)^- `([A-Z_]+)`: ", self.text)
        graded = {re.search(r"([A-Z_]+)\\b$", p.pattern).group(1)
                  for _, p, _ in regex_graders().values()}
        self.assertEqual(listed, sorted(graded))

    def test_grants_no_tool_that_can_act(self):
        self.assertEqual(field(self.text, "allowed_tools"), "[Skill, Read, Write]")


if __name__ == "__main__":
    unittest.main()
