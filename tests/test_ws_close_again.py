"""ws close --apply repeats its checks after gh answered; and what close says of an archived item.

The same repository, stubs and list of forbidden calls as test_ws_close. What "happens while gh
answers" is the script during.sh, which the gh stub runs before it answers its last call.
"""
import os
import shutil
import unittest

from test_ws_close import GONE_PID, LIVE_PID
from test_ws_close_guards import HookCase
from wsfixture import GIT_ID, LSOF_STUB

REAL_GIT = " ".join([shutil.which("git")] + GIT_ID)
LOCAL_OK = "ok      no open PR is stacked on feat/alpha"
EVENTS = {"commit": "commit -q --allow-empty -m late", "detach": "checkout -q --detach"}


class AgainCase(HookCase):
    def git_in_tree(self, *names):
        """Shell lines that run git in the worktree, past the wrapper and its log."""
        return "\n".join("%s -C '%s' %s" % (REAL_GIT, self.tree, EVENTS.get(n, n)) for n in names)

    def during(self, script):
        self.write_abs(os.path.join(self.gh_dir, "during.sh"), script + "\n")

    def on_second(self, call, script):
        """A hook that runs script when ws makes the call for the second time."""
        count = os.path.join(self.tmp, "count")
        return self.hook(call, "echo x >> '%s'\nif [ $(wc -l < '%s') -eq 2 ]; then\n%s\nfi"
                         % (count, count, script))

    def stopped(self, *phrases, **kw):
        """--apply passes its first checks, then stops with nothing done to queue or repository."""
        before = self.snapshot()
        result = self.close(apply=True, **kw)
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn(LOCAL_OK, result.out)
        self.assertNotIn("REFUSE", result.out)
        self.assertIn("ws: changed since the first checks: ", result.err)
        self.assertIn("; nothing was changed. Look at it, then run ws close alpha again\n",
                      result.err)
        for phrase in phrases:
            self.assertIn(phrase, result.err)
        self.assertEqual(before, self.snapshot())
        calls = "\n".join(self.git_calls())
        self.assertNotIn("worktree remove", calls)
        self.assertNotIn("update-ref", calls)
        self.assertIn("refs/heads/feat/alpha ", self.refs())
        return result


class WhileGhAnswersTests(AgainCase):
    def setUp(self):
        AgainCase.setUp(self)
        self.make()
        self.add_claim("alpha", kind="ws", session=LIVE_PID)

    def tearDown(self):
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "a.txt")))
        AgainCase.tearDown(self)

    def head(self):
        return self.git("rev-parse", "HEAD", cwd=self.tree)

    def test_a_commit_on_a_detached_head(self):
        self.during(self.git_in_tree("detach", "commit"))
        self.stopped("%s is on a detached HEAD, not feat/alpha" % self.tree)
        self.assertNotEqual(self.head(), self.tip)

    def test_a_commit_on_the_branch(self):
        self.during(self.git_in_tree("commit"))
        result = self.stopped()
        self.assertIn("HEAD of the worktree was feat/alpha at %s and is now feat/alpha at %s; "
                      "branch feat/alpha was %s and is now %s;"
                      % (self.tip, self.head(), self.tip, self.head()), result.err)
        self.assertNotEqual(self.head(), self.tip)

    def test_a_switch_to_another_branch(self):
        self.during(self.git_in_tree("checkout -q -b feat/other"))
        self.stopped("%s is on feat/other, not feat/alpha" % self.tree)

    def test_an_untracked_file(self):
        self.during("echo x > '%s/notes.txt'" % self.tree)
        self.stopped("has 1 uncommitted or untracked path(s): ?? notes.txt")
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "notes.txt")))

    def test_an_ignored_file(self):
        self.during("echo x > '%s/late.log'" % self.tree)
        self.stopped("would delete for good: late.log.")

    def test_a_process_in_the_worktree(self):
        self.during("printf 'p999\\nfcwd\\nn%s\\n' > \"$WS_FAKE_LSOF\"" % self.tree)
        self.stopped("process 999 (?) works in %s" % self.tree)

    def test_a_lock(self):
        self.during(self.git_in_tree("worktree lock '%s'" % self.tree))
        self.stopped("%s is locked (git worktree lock)" % self.tree)

    def test_a_stash_made_on_the_branch(self):
        self.during("echo changed > '%s/a.txt'\n%s" % (self.tree, self.git_in_tree("stash push -q")))
        self.stopped("1 stash(es) were made on feat/alpha")

    def test_every_change_is_named(self):
        self.during("echo x > '%s/notes.txt'\n%s" % (self.tree, self.git_in_tree(
            "worktree lock '%s'" % self.tree)))
        self.stopped("is locked (git worktree lock); ", "?? notes.txt")


class AlsoWhileGhAnswersTests(AgainCase):
    def test_the_worktree_is_removed_by_someone_else(self):
        self.make()
        self.during("%s worktree remove '%s'" % (REAL_GIT, self.tree))
        self.stopped("the worktree was %s and is now gone" % self.tree,
                     "HEAD of the worktree was feat/alpha at %s and is now gone" % self.tip)

    def test_a_stale_claim_comes_back_to_life(self):
        self.make()
        self.add_claim("alpha", "agent-b", kind="ws", session=GONE_PID)
        self.age_claim("alpha")
        for name in ("HEAD", "index"):
            self.age(os.path.join(self.root, ".git", "worktrees", "wt-alpha", name))
        self.during("printf '999 1 Tue Dec  8 12:00:00 2026 codex\\n' >> \"$WS_FAKE_PS\"")
        self.stopped("alpha is held by agent-b")

    def only_a_branch(self):
        self.make()
        self.git("worktree", "remove", self.tree)

    def test_a_branch_without_a_worktree_moves(self):
        self.only_a_branch()
        newer = self.git("commit-tree", "-p", self.tip, "-m", "later", self.tip + "^{tree}")
        self.during("%s update-ref refs/heads/feat/alpha %s" % (REAL_GIT, newer))
        self.stopped("branch feat/alpha was %s and is now %s" % (self.tip, newer))
        self.assertIn("refs/heads/feat/alpha " + newer, self.refs())

    def test_a_branch_without_a_worktree_is_deleted_by_someone_else(self):
        self.only_a_branch()
        self.during("%s update-ref -d refs/heads/feat/alpha" % REAL_GIT)
        before = self.snapshot()
        result = self.close(apply=True)
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("branch feat/alpha was %s and is now gone; nothing was changed" % self.tip,
                      result.err)
        self.assertEqual(before, self.snapshot())

    def test_a_branch_without_a_worktree_is_checked_out_elsewhere(self):
        self.only_a_branch()
        other = os.path.join(self.tmp, "wt-other")
        self.during("%s worktree add -q '%s' feat/alpha" % (REAL_GIT, other))
        self.stopped("feat/alpha is checked out in %s, which alpha does not record" % other)

    def test_a_branch_without_a_worktree_closes(self):
        self.only_a_branch()
        self.during(":")
        self.applied()
        self.assert_removed()
        self.assert_closed()


class LastLookTests(AgainCase):
    """The second pass walks the ignored folders; what changes meanwhile is still seen."""

    LAST = "symbolic-ref -q"      # the last git call of a pass

    def test_a_file_that_appears(self):
        self.make()
        for name in ("late.txt", "late.log", "build/late"):
            with self.subTest(file=name):
                late = os.path.join(self.tree, name)
                self.stopped("git status of %s changed while ws looked at it" % self.tree,
                             env=self.on_second(self.LAST, "mkdir -p '%s'\necho x > '%s'" % (
                                 os.path.dirname(late), late)))
                self.assertTrue(os.path.isfile(late))
                os.remove(late)
                os.remove(os.path.join(self.tmp, "count"))

    def test_a_commit_on_a_detached_head(self):
        self.make()
        self.stopped("HEAD of the worktree was feat/alpha at %s and is now detached at " % self.tip,
                     env=self.on_second(self.LAST, self.git_in_tree("detach", "commit")))

    def test_a_branch_without_a_worktree_moves(self):
        self.make()
        self.git("worktree", "remove", self.tree)
        newer = self.git("commit-tree", "-p", self.tip, "-m", "later", self.tip + "^{tree}")
        self.stopped("branch feat/alpha was %s and is now %s" % (self.tip, newer),
                     env=self.on_second(self.LAST, "%s update-ref refs/heads/feat/alpha %s" % (
                         REAL_GIT, newer)))

    def test_git_fails(self):
        self.make()
        # from the second symbolic-ref on, every call of the kind fails
        flag = os.path.join(self.tmp, "flag")
        for call, where in (("--porcelain -z", self.tree), ("worktree list", self.root),
                            ("for-each-ref", self.root)):
            with self.subTest(call=call):
                env = self.on_second(self.LAST, "touch '%s'" % flag)
                hook = env["WS_GIT_HOOK"]
                with open(hook, encoding="utf-8") as handle:
                    counted = handle.read()
                self.write_abs(hook, 'case "$*" in\n*"%s"*)\n%s;;\n*"%s"*) [ ! -e "%s" ] || '
                               'exit 128;;\nesac\n' % (self.LAST, counted, call, flag))
                self.stopped("cannot inspect git in %s: git failed" % where,
                             env=dict(env, WS_GIT_HOOK_ON=""))
                os.remove(flag)
                os.remove(os.path.join(self.tmp, "count"))

    def test_the_order_of_the_calls(self):
        self.make()
        self.write_stub("lsof", LSOF_STUB.replace("#!/bin/sh\n", "#!/bin/sh\necho lsof >> "
                                                  "\"$WS_GIT_LOG\"\n"))
        self.during("echo gh >> \"$WS_GIT_LOG\"")
        self.applied()
        calls = self.git_calls()
        after = calls[calls.index("gh") + 1:]
        self.assertEqual(after[0], "lsof", "the slow lsof runs before anything git is asked")
        self.assertEqual(after.count("lsof"), 1)
        end = next(i for i, line in enumerate(after) if "worktree remove" in line)
        for line, want in zip(after[end - 3:end], ("status --porcelain", "worktree list",
                                                   "for-each-ref")):
            self.assertIn(want, line)


class ProcessTableTests(AgainCase):
    def cut_off(self, **env):
        self.make()
        self.refused("REFUSE  lsof did not list every process, so ws cannot tell whether one works "
                     "in %s" % self.tree, env=env)

    def test_a_table_without_ws_itself(self):
        self.cut_off(WS_FAKE_LSOF_NOSELF="1")

    def test_lsof_killed_by_a_signal(self):
        self.cut_off(WS_FAKE_LSOF_KILLED="1")

    def test_the_claim_commands_judge_as_before(self):
        self.make(state="building")
        self.add_claim("alpha", "agent-b", kind="ws", session=GONE_PID)
        self.age_claim("alpha")
        for name in ("HEAD", "index"):
            self.age(os.path.join(self.root, ".git", "worktrees", "wt-alpha", name))
        for env in ({"WS_FAKE_LSOF_NOSELF": "1"}, {"WS_FAKE_LSOF_KILLED": "1"}):
            with self.subTest(**env):
                self.assertIn("STALE", self.ok("show", "alpha", env=env).out)

    def test_a_worktree_reached_by_another_spelling(self):
        self.make()
        alias = os.path.join(self.tmp, "alias")
        os.symlink(self.tree, alias)
        os.makedirs(os.path.join(self.tree, "build"))
        self.use_lsof("p999\nfcwd\nn%s/build\n" % alias)
        self.refused("REFUSE  process 999 (?) works in %s\n" % self.tree)


class GitFailureTests(AgainCase):
    def test_each_call_that_looks_into_the_worktree(self):
        self.make()
        for call, where in (("rev-parse --show-toplevel", self.tree),
                            ("--porcelain -z", self.tree), ("ls-files -v", self.tree),
                            ("ls-files -z", self.tree), ("stash list", self.root)):
            with self.subTest(call=call):
                self.refused("REFUSE  cannot inspect git in %s: git failed: " % where,
                             env=self.hook(call, "exit 128"))

    def test_a_worktree_in_the_middle_of_a_rebase_or_bisect(self):
        self.make()
        self.make_item(worktree="")
        self.git("checkout", "-q", "--detach", cwd=self.tree)
        for name, text in (("rebase-apply/head-name", "refs/heads/feat/alpha\n"),
                           ("BISECT_START", "feat/alpha\n")):
            with self.subTest(file=name):
                path = os.path.join(self.root, ".git", "worktrees", "wt-alpha", name)
                self.write_abs(path, text)
                self.refused("REFUSE  feat/alpha is held by an unfinished bisect or rebase in %s; "
                             "finish or abort that there first" % self.tree)
                os.remove(path)

    def test_a_symlink_named_like_a_compiled_file(self):
        self.make()
        self.exclude("*.pyc")
        self.write_abs(os.path.join(self.tmp, "kept"), "x")
        os.symlink(os.path.join(self.tmp, "kept"), os.path.join(self.tree, "old.pyc"))
        self.refused("would delete for good: old.pyc.")


class BoardWarningTests(AgainCase):
    EDIT = "| alpha | Edited by hand"

    def edit_board(self):
        self.write("BOARD.md", self.read("BOARD.md").replace("| alpha | Title of alpha", self.EDIT))

    def test_only_a_run_that_writes_the_board_says_it_discards_lines(self):
        self.make()
        self.edit_board()
        self.assertEqual(self.close().err, "")
        self.assertIn(self.EDIT, self.read("BOARD.md"))
        result = self.close(apply=True)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertIn("discarding these lines:\n  " + self.EDIT, result.err)
        self.assertNotIn(self.EDIT, self.read("BOARD.md"))

    def test_a_refused_close(self):
        self.make(state="review")
        self.edit_board()
        for result in self.refused("REFUSE  alpha is review"):
            self.assertNotIn("discarding", result.err)

    def test_a_close_that_stops_part_way(self):
        self.make()
        self.edit_board()
        self.during("echo x > '%s/notes.txt'" % self.tree)
        self.assertNotIn("discarding", self.stopped("?? notes.txt").err)


class ArchivedTests(AgainCase):
    def archived(self, **fields):
        self.make(**fields)
        self.ok("archive", "alpha")

    def left(self, *phrases):
        for result in self.refused("alpha is already archived (archive/alpha.md), but ",
                                   "ws close does not act on an archived item", *phrases):
            self.assertNotIn("nothing it records is left", result.out)
            self.assertNotIn("REFUSE", result.out)
        self.assertEqual(self.gh_calls(), [])

    def test_the_worktree_and_the_branch_are_named(self):
        self.archived()
        self.left("its worktree %s is still there, and its branch feat/alpha is still there"
                  % self.tree)

    def test_a_relative_worktree(self):
        self.archived(worktree="../wt-alpha")
        self.left("wt-alpha is still there, and its branch")

    def test_only_the_branch(self):
        self.archived()
        self.git("worktree", "remove", self.tree)
        self.left("but its branch feat/alpha is still there.")

    def test_a_branch_recorded_in_another_spelling(self):
        self.make_tree()
        for name in ("refs/heads/feat/alpha", "Feat/Alpha"):
            with self.subTest(branch=name):
                self.make_item(worktree="", branch=name)
                self.ok("archive", "alpha")
                self.left("but its branch feat/alpha is still there.")
                os.remove(self.path("archive/alpha.md"))

    def test_only_the_worktree(self):
        self.archived()
        self.git("checkout", "-q", "--detach", cwd=self.tree)
        self.git("branch", "-q", "-D", self.branch)
        self.left("but its worktree %s is still there." % self.tree)

    def test_nothing_recorded(self):
        self.archived(worktree="", branch="")
        for apply in (False, True):
            result = self.close(apply=apply)
            self.assertEqual((result.code, result.out), (
                0, "alpha is already archived (archive/alpha.md); nothing it records is left\n"))

    def test_git_that_cannot_answer(self):
        self.archived(worktree="")
        before = self.snapshot()
        result = self.close(env=self.hook("for-each-ref", "exit 128"))
        self.assertEqual(result.code, 1, result.out + result.err)
        self.assertIn("but cannot inspect git in %s: git failed: " % self.root, result.out)
        self.assertEqual(before, self.snapshot())

    def unreadable(self):
        self.left("but that file cannot be read, so ws cannot tell whether its worktree or branch "
                  "is left")

    def test_a_file_that_does_not_parse(self):
        self.archived()
        self.write("archive/alpha.md", "---\nid: alpha\n")
        self.unreadable()

    def test_a_symlink_or_a_folder(self):
        self.make()
        os.remove(self.path("items/alpha.md"))
        os.symlink(os.path.join(self.tmp, "nowhere"), self.path("archive/alpha.md"))
        self.unreadable()
        os.remove(self.path("archive/alpha.md"))
        os.mkdir(self.path("archive/alpha.md"))
        self.unreadable()

    @unittest.skipIf(os.geteuid() == 0, "root can read every file")
    def test_a_file_without_read_permission(self):
        self.archived()
        path = self.path("archive/alpha.md")
        os.chmod(path, 0)
        before = self.refs()
        result = self.close()
        os.chmod(path, 0o600)
        self.assertEqual(result.code, 1, result.out + result.err)
        self.assertIn("but that file cannot be read", result.out)
        self.assertEqual(before, self.refs())


if __name__ == "__main__":
    unittest.main()
