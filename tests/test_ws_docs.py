"""The pages that say why `ws` may run without a prompt name what it does outside its queue."""
import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def between(path, start, end):
    with open(os.path.join(REPO, path), encoding="utf-8") as handle:
        text = handle.read()
    begin = text.index(start)
    return " ".join(text[begin:text.index(end, begin + len(start))].split())


class BoundsPageTests(unittest.TestCase):
    def assert_says(self, text):
        self.assertIn("`ws close ID --apply`", text)
        self.assertIn("also removes the worktree and deletes", text)
        self.assertIn("without force", text)
        self.assertIn("`gh`", text)
        self.assertNotIn("writes only inside", text)

    def test_permissions(self):
        text = between("docs/permissions.md", "## The `ws` command", "\n## ")
        self.assert_says(text)
        self.assertIn("the only programs it runs are `git`, `gh`, `ps` and `lsof`", text)
        self.assertIn("`gh` runs only to read", text)

    def test_the_clones_that_are_deleted_are_named(self):
        for path, start, end in (
                ("docs/permissions.md", "## The `ws` command", "\n## "),
                ("skills/workstream/SKILL.md", "Then close the item.", "\n## "),
                ("skills/workstream/SKILL.md", "- `ws` bounds itself", "Do not work around"),
                ("codex/rules/agentic.rules", "# ws is the workstream queue tool", "prefix_rule(")):
            with self.subTest(page=path, part=start):
                text = between(path, start, end).replace(" # ", " ").replace("`", "")
                for words in ("package manager keeps", ".build/", ".terraform/modules/",
                              "node_modules/", "deleted with"):
                    self.assertIn(words, text)

    def test_the_window_that_is_left_is_named(self):
        for path, start in (("docs/permissions.md", "## The `ws` command"),
                            ("skills/workstream/SKILL.md", "Then close the item.")):
            with self.subTest(page=path):
                self.assertIn("in the moment between the last check and git's removal can still be "
                              "lost", between(path, start, "\n## "))

    def test_setup_names_the_command_ci_runs(self):
        with open(os.path.join(REPO, "docs/setup.md"), encoding="utf-8") as handle:
            text = " ".join(handle.read().split())
        self.assertIn("`python3 tests/run.py`", text)
        self.assertIn("the macOS system Python has a row of its own", text)
        self.assertNotIn("unittest discover", text)

    def test_codex(self):
        text = between("docs/codex.md", "`gh issue view`, and `ws`", "**no rule**")
        self.assert_says(text)
        self.assertIn("`ws` runs `gh` only to read", text)


if __name__ == "__main__":
    unittest.main()
