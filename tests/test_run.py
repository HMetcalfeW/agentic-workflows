"""run.py, run on small made-up modules in a temporary folder."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = """import unittest


class Tests(unittest.TestCase):
    def test_one(self):
        %s

    def test_two(self):
        pass
"""


class RunTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="ws-run-")
        self.addCleanup(shutil.rmtree, self.folder, True)
        shutil.copy(os.path.join(HERE, "run.py"), self.folder)

    def module(self, name, text):
        with open(os.path.join(self.folder, name + ".py"), "w", encoding="utf-8") as handle:
            handle.write(text)

    def run_py(self, *names):
        # from another folder: run.py finds the modules beside itself
        done = subprocess.run([sys.executable, os.path.join(self.folder, "run.py")] + list(names),
                              cwd=tempfile.gettempdir(), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=120)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def test_every_module_passes(self):
        self.module("test_a", MODULE % "pass")
        self.module("test_b", MODULE % "pass")
        self.module("helper", "raise SystemExit('not a test module')\n")
        code, out = self.run_py()
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^test_a +2 tests +0 skipped +\d+\.\d s  ok$")
        self.assertRegex(out, r"(?m)^test_b +2 tests +0 skipped +\d+\.\d s  ok$")
        self.assertRegex(out, r"2 module\(s\), 4 tests, 0 skipped, 0 failed, \d+\.\d s\n$")
        self.assertNotIn("----", out)

    def test_a_failing_module_prints_its_output_and_fails_the_run(self):
        self.module("test_bad", MODULE % "self.fail('the reason it failed')")
        self.module("test_good", MODULE % "print('quiet')")
        code, out = self.run_py()
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"(?m)^test_bad +2 tests +0 skipped +\d+\.\d s  FAILED$")
        self.assertIn("---------------- test_bad ----------------", out)
        self.assertIn("the reason it failed", out)
        self.assertNotIn("---------------- test_good", out)
        self.assertIn("2 module(s), 4 tests, 0 skipped, 1 failed", out)

    def test_a_module_that_runs_no_test_fails_the_run(self):
        # from 3.12 unittest gives an empty module its own exit code; one that leaves while it
        # is imported exits 0 on every version
        self.module("test_empty", "import unittest\n")
        self.module("test_leaves", "raise SystemExit(0)\n")
        code, out = self.run_py()
        self.assertEqual(code, 1, out)
        for name in ("test_empty", "test_leaves"):
            self.assertRegex(out, r"(?m)^%s +0 tests +0 skipped +\d+\.\d s  FAILED$" % name)

    def test_skipped_tests_are_counted(self):
        self.module("test_some", MODULE % "self.skipTest('not here')")
        self.module("test_worse", (MODULE % "self.skipTest('not here')").replace(
            "        pass", "        self.fail('broken')"))
        code, out = self.run_py()
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"(?m)^test_some +2 tests +1 skipped +\d+\.\d s  ok$")
        self.assertRegex(out, r"(?m)^test_worse +2 tests +1 skipped +\d+\.\d s  FAILED$")
        self.assertIn("2 module(s), 4 tests, 2 skipped, 1 failed", out)

    def test_a_module_that_skips_every_test_fails_the_run(self):
        self.module("test_none", (MODULE % "pass").replace(
            "class Tests", "@unittest.skip('not here')\nclass Tests"))
        code, out = self.run_py()
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"(?m)^test_none +2 tests +2 skipped +\d+\.\d s  FAILED$")

    def test_more_skipped_subtests_than_tests_is_no_failure(self):
        self.module("test_subtests", MODULE % (
            "for number in range(3):\n            with self.subTest(number=number):\n"
            "                self.skipTest('not here')"))
        code, out = self.run_py()
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^test_subtests +2 tests +3 skipped +\d+\.\d s  ok$")

    def test_a_module_that_does_not_import_fails_the_run(self):
        self.module("test_broken", "import no_such_module_here\n")
        code, out = self.run_py()
        self.assertEqual(code, 1, out)
        self.assertIn("no_such_module_here", out)

    def test_no_module_found(self):
        code, out = self.run_py()
        self.assertEqual(code, 1, out)
        self.assertIn("no test module found in ", out)

    def test_names_choose_the_modules(self):
        self.module("test_a", MODULE % "pass")
        self.module("test_b", MODULE % "self.fail('not asked for')")
        for name in ("test_a", "test_a.py"):
            with self.subTest(name=name):
                code, out = self.run_py(name)
                self.assertEqual(code, 0, out)
                self.assertIn("1 module(s), 2 tests, 0 skipped, 0 failed", out)
        code, out = self.run_py("test_missing")
        self.assertEqual(code, 1, out)

    def test_workers_stay_between_two_and_six(self):
        sys.path.insert(0, HERE)
        self.addCleanup(sys.path.remove, HERE)
        import run
        for cpus, want in ((None, 2), (1, 2), (3, 3), (6, 6), (64, 6)):
            with self.subTest(cpus=cpus), mock.patch("os.cpu_count", return_value=cpus):
                self.assertEqual(run.workers(), want)


if __name__ == "__main__":
    unittest.main()
