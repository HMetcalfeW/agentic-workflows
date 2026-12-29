"""ws close: tests for the checks that could be taken out of bin/ws without any other test failing.

The same repository, stubs and list of forbidden calls as test_ws_close.
"""
import os
import shutil
import subprocess
import unittest

from test_ws_close import url, view
from test_ws_close_guards import HookCase
from wsfixture import GIT_ID, load_ws

NOT_LISTED = "REFUSE  %s is not a worktree of this repository"
MAIN = "REFUSE  %s is the main checkout; ws close never removes it"
IGNORED_OK = "the ignored files are .DS_Store"


class QueueGapTests(HookCase):
    def test_an_item_with_only_a_branch_still_minds_the_other_items(self):
        self.make(worktree="")
        self.make_item("beta", state="queued", worktree="")
        self.refused("REFUSE  beta (queued) records the same branch; close or change that item "
                     "first")

    def test_a_worktree_without_a_branch_gets_every_other_check(self):
        self.make()
        self.make_item(branch="")
        self.make_item("beta", state="queued", branch="", worktree="../wt-other")
        for result in self.refused("REFUSE  alpha records a worktree and no branch",
                                   "skipped PR checks run only when the checks above pass",
                                   "refused: 1 reason(s)"):
            self.assertIn("ok      no other item that is open or claimed", result.out)
        self.make_item("beta", state="queued", branch="")
        self.write_abs(os.path.join(self.tree, "notes.txt"), "x")
        self.refused("REFUSE  beta (queued) records the same worktree", "?? notes.txt",
                     "refused: 3 reason(s)")

    def test_nothing_recorded_looks_at_no_other_item_and_no_pr(self):
        self.make_item(worktree="", branch="", pr="")
        os.symlink(os.path.join(self.tmp, "nowhere"), self.path("items/beta.md"))
        self.sync()
        out = self.applied()
        self.assertNotIn("no other item", out)
        self.assertNotIn("skipped PR checks", out)
        self.assert_closed()

    def test_a_branch_written_as_a_ref_is_the_only_reason(self):
        self.make()
        self.make_item(branch="refs/heads/feat/alpha")
        self.refused("REFUSE  branch refs/heads/feat/alpha starts with refs/",
                     "refused: 1 reason(s)")

    def test_an_item_without_a_state(self):
        self.make(state="")
        self.refused("REFUSE  alpha is ?; close needs a finished state")

    def test_a_finished_item_that_does_not_parse_still_counts(self):
        self.make()
        self.write("items/beta.md", "---\nid: beta\nstate: done\nbranch: feat/alpha\nbroken\n---\n")
        self.sync()
        self.refused("REFUSE  beta (does not parse) records the same branch")

    def test_only_the_recorded_fields_of_another_item_count(self):
        self.make()
        self.add_item("beta", state="queued", next_step="branch: feat/alpha\nworktree: " + self.tree)
        self.write("items/gamma.md", "---\nid: gamma\ntitle: feat/alpha\nplan: %s\n" % self.tree)
        self.sync()
        self.applied()
        self.assert_removed()

    def test_another_item_that_records_the_branch_as_a_ref(self):
        self.make()
        for name in ("refs/heads/feat/alpha", "Refs/Heads/Feat/Alpha"):
            with self.subTest(branch=name):
                self.make_item("beta", state="queued", worktree="", branch=name)
                self.refused("REFUSE  beta (queued) records the same branch", "refused: 1 reason(s)")

    def test_an_item_that_does_not_parse_and_records_the_branch_as_a_ref(self):
        self.make()
        self.write("items/beta.md", "---\nid: beta\nbranch: refs/heads/feat/alpha\n")
        self.sync()
        self.refused("REFUSE  beta (does not parse) records the same branch")

    def test_a_ref_of_another_branch_does_not_refuse(self):
        self.make()
        self.make_item("beta", state="queued", worktree="", branch="refs/heads/feat/alpha-2")
        self.write("items/gamma.md", "---\nid: gamma\nbranch: refs/heads/alpha\n")
        self.sync()
        self.applied()
        self.assert_removed()

    def test_an_archived_name_that_is_not_an_id(self):
        self.make()
        self.write("archive/a b.md", self.item("alpha"))
        self.refused("invalid item id 'a b'", iid="a b", codes=(2, 2))


class ArchivedGapTests(HookCase):
    def test_git_is_not_asked_when_no_branch_is_recorded(self):
        self.make_item(worktree="", branch="")
        self.ok("archive", "alpha")
        result = self.close(env=self.hook("for-each-ref", "exit 128"))
        self.assertEqual((result.code, result.out), (
            0, "alpha is already archived (archive/alpha.md); nothing it records is left\n"))

    def test_a_branch_beside_one_that_differs_only_in_case(self):
        names = {"feat/alpha": "1", "Feat/Alpha": "2"}
        matching = load_ws().matching_branches
        self.assertEqual(matching("feat/alpha", names), ["feat/alpha"])
        self.assertEqual(matching("FEAT/alpha", names), ["Feat/Alpha", "feat/alpha"])


class WorktreeGapTests(HookCase):
    def test_a_file_where_the_worktree_should_be(self):
        self.make_item()
        self.write_abs(self.tree, "x")
        self.refused(NOT_LISTED % self.tree)

    def test_a_relative_worktree_prefers_a_folder_to_a_file(self):
        self.make(worktree="wt-alpha")
        # below the repository is the second place a relative path can mean
        moved = os.path.join(self.root, "wt-alpha")
        self.git("worktree", "move", self.tree, moved)
        self.write_abs(self.tree, "x")
        self.exclude("/wt-alpha/")
        result = self.close()
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertIn("would   remove worktree %s " % moved, result.out)

    def test_both_main_checkouts_when_the_queue_is_in_a_worktree(self):
        self.make_tree()
        self.q = os.path.join(self.tree, ".workstreams")
        for sub in ("items", "claims", "archive"):
            os.makedirs(os.path.join(self.q, sub))
        for path in (self.root, self.tree):
            with self.subTest(worktree=path):
                self.make_item(worktree=path)
                self.refused(MAIN % path)

    def test_a_renamed_or_copied_file_is_one_path(self):
        self.make()
        self.git("config", "status.renames", "copies")
        text = "".join("line %d\n" % n for n in range(40))
        self.commit(self.tree, "old.txt", text)
        self.git("mv", "old.txt", "new.txt", cwd=self.tree)
        self.refused("has 1 uncommitted or untracked path(s): R")
        self.git("mv", "new.txt", "old.txt", cwd=self.tree)
        self.write_abs(os.path.join(self.tree, "copy.txt"), text)
        self.write_abs(os.path.join(self.tree, "old.txt"), text + "more\n")
        self.git("add", ".", cwd=self.tree)
        self.refused("has 2 uncommitted or untracked path(s): ", "C  copy.txt")

    def test_a_folder_named_like_a_compiled_file(self):
        self.make()
        self.exclude("*.pyc", ".DS_Store")
        self.put("old.pyc/kept", ".DS_Store/kept")
        self.refused("has 2 ignored path(s)", ".DS_Store/, old.pyc/.")

    def test_a_compiled_file_in_build_output_counts_as_that_folder(self):
        self.make()
        self.commit(self.tree, ".gitignore", "*.pyc\n")
        self.put("build/one.pyc", "build/two.pyc")
        self.make_item()
        self.use_gh(view=view(self.git("rev-parse", "HEAD", cwd=self.tree)))
        os.makedirs(os.path.join(self.tree, "build", ".git"))
        self.refused("has 1 ignored folder(s) that ws close will not delete: build/.git")

    def test_no_ignored_file_is_called_harmless_beside_a_refusal(self):
        self.make()
        self.put("kept.log")
        for result in self.refused("would delete for good: kept.log."):
            self.assertNotIn(IGNORED_OK, result.out)
        os.remove(os.path.join(self.tree, "kept.log"))
        os.makedirs(os.path.join(self.tree, "build", ".git"))
        for result in self.refused("will not delete: build/.git"):
            self.assertNotIn(IGNORED_OK, result.out)


class ProcessGapTests(HookCase):
    def test_ps_fails_and_lsof_answers(self):
        self.make()
        self.use_lsof("p999\nfcwd\nn%s\n" % self.tree)
        self.use_ps(None)
        self.refused("REFUSE  process 999 (?) works in %s\n" % self.tree)

    def test_a_path_that_looks_like_an_escape(self):
        self.make_tree("wt\\x41")
        self.make_item()
        self.use_gh(view=view(self.tip))
        self.use_lsof("p999\nfcwd\nn%s\n" % self.tree)
        self.refused("REFUSE  process 999 (?) works in ")

    def test_ws_is_not_named_as_a_process_in_the_worktree(self):
        self.make()
        self.write_stub("lsof", '#!/bin/sh\nprintf "p%s\\nfcwd\\nn' + self.tree + '\\n" "$PPID"\n')
        self.applied()
        self.assert_removed()


class OtherWorktreeTests(HookCase):
    def other(self, name):
        path = os.path.join(self.tmp, name)
        self.git("worktree", "add", "-q", "--detach", path)
        return path

    def test_detached_worktrees_that_do_not_hold_the_branch(self):
        self.make()
        self.other("wt-second")
        shutil.rmtree(self.other("wt-gone"))
        self.applied()
        self.assert_removed()

    def bisecting(self):
        """An item with only a branch, and a worktree that bisects it while on another branch."""
        self.make(worktree="")
        self.git("bisect", "start", cwd=self.tree)
        self.git("checkout", "-q", "-b", "feat/other", cwd=self.tree)

    def held(self):
        self.refused("REFUSE  feat/alpha is held by an unfinished bisect or rebase in %s; finish "
                     "or abort that there first" % self.tree, "refused: 1 reason(s)")

    def test_a_bisect_that_moved_to_another_branch_holds_its_first_one(self):
        self.bisecting()
        self.assertEqual(self.git("branch", "--show-current", cwd=self.tree), "feat/other")
        self.held()

    def test_a_rebase_begun_during_the_bisect_does_not_hide_it(self):
        self.bisecting()
        self.write_abs(os.path.join(self.root, ".git", "worktrees", "wt-alpha", "rebase-merge",
                                    "head-name"), "refs/heads/feat/other\n")
        self.held()

    def test_a_rebase_that_updates_a_stack_holds_the_lower_branch(self):
        self.make(worktree="")
        self.git("worktree", "remove", self.tree)
        self.tree = os.path.join(self.tmp, "wt-top")
        self.git("worktree", "add", "-q", "-b", "feat/top", self.tree, self.branch)
        self.commit(self.tree, "top.txt")
        stopped = subprocess.run(["git"] + GIT_ID + ["rebase", "-q", "--update-refs", "-x", "false",
                                                     "main"], cwd=self.tree, env=self.env(),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertNotEqual(stopped.returncode, 0)
        self.held()

    @unittest.skipIf(os.geteuid() == 0, "root can read every file")
    def test_a_state_file_that_cannot_be_read(self):
        self.make()
        other = self.other("wt-second")
        folder = os.path.join(self.root, ".git", "worktrees", "wt-second")
        for name in ("rebase-merge/head-name", "rebase-merge/update-refs", "rebase-apply/head-name",
                     "BISECT_START"):
            with self.subTest(file=name):
                path = os.path.join(folder, name)
                self.write_abs(path, "refs/heads/feat/alpha\n")
                os.chmod(path, 0)
                self.refused("REFUSE  cannot inspect git in %s: " % other,
                             "%s cannot be read: " % os.path.basename(name))
                os.remove(path)

    @unittest.skipIf(os.geteuid() == 0, "root can read every file")
    def test_a_worktree_whose_git_file_tells_nothing(self):
        self.make()
        dotgit = os.path.join(self.other("wt-second"), ".git")
        os.chmod(dotgit, 0)
        before = self.snapshot(), self.refs()
        result = self.close(apply=True)
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("%s cannot be read: " % dotgit, result.out)
        self.assertEqual(before, (self.snapshot(), self.refs()))
        os.chmod(dotgit, 0o600)
        self.write_abs(dotgit, "nothing\n")
        self.refused("%s names no git folder" % dotgit)

    def test_a_finished_bisect_holds_nothing(self):
        self.bisecting()
        self.git("bisect", "reset", cwd=self.tree)
        self.git("checkout", "-q", "feat/other", cwd=self.tree)
        self.applied()
        self.assertNotIn("refs/heads/feat/alpha ", self.refs())
        self.assertIn("refs/heads/feat/other ", self.refs())
        self.assert_closed()

    def test_one_that_is_gone_from_an_ignored_folder(self):
        self.make()
        shutil.rmtree(self.other("wt-alpha/build/nested"))
        self.applied()
        self.assertFalse(os.path.exists(self.tree))
        self.assert_closed()


class PrGapTests(HookCase):
    def test_a_branch_without_a_worktree_needs_a_merged_pr(self):
        self.make(worktree="")
        self.git("worktree", "remove", self.tree)
        self.use_gh(view=view(self.tip, state="OPEN"))
        self.refused("REFUSE  PR #70 is open")

    def test_the_same_number_in_another_repository(self):
        self.make()
        self.git("remote", "add", "fork", "https://github.com/me/repo.git")
        self.use_gh(view=dict(view(self.tip), url=url(70, "me/repo")))
        self.refused("REFUSE  cannot check PR 70: gh answered about another PR")

    def test_only_origin_is_asked_for_stacked_prs(self):
        self.make()
        self.git("remote", "add", "fork", "https://github.com/me/repo.git")
        self.git("remote", "add", "mirror", os.path.join(self.tmp, "mirror.git"))
        self.applied()
        asked = [line.split()[3] for line in self.gh_calls() if line.startswith("pr list")]
        self.assertEqual(asked, ["github.com/example/repo"])


class NoGitTests(HookCase):
    """git disappears from PATH while ws runs."""

    def without_git_after(self, call):
        folder = self.no_gh_path()
        os.symlink(os.path.realpath(os.path.join(self.stubs, "gh")), os.path.join(folder, "gh"))
        return dict(self.hook(call, "/bin/rm -f '%s'" % os.path.join(folder, "git")), PATH=folder)

    def test_before_the_worktree_is_looked_at(self):
        self.make()
        result = self.close(env=self.without_git_after("rev-parse --show-toplevel"))
        self.assertEqual(result.code, 1, result.out + result.err)
        self.assertIn("REFUSE  cannot inspect git in %s: git could not be run" % self.tree,
                      result.out)

    def test_before_the_default_branch_is_read(self):
        self.make()
        result = self.close(env=self.without_git_after("stash list"))
        self.assertEqual(result.code, 1, result.out + result.err)
        self.assertIn("origin/HEAD cannot be read", result.out)

    def test_before_the_worktree_is_removed(self):
        self.make()
        env = self.without_git_after("for-each-ref")
        # the first pass, the second one and its last look each list the branches
        count = os.path.join(self.tmp, "count")
        with open(env["WS_GIT_HOOK"], encoding="utf-8") as handle:
            script = handle.read()
        self.write_abs(env["WS_GIT_HOOK"], "echo x >> '%s'\nif [ $(grep -c x '%s') -eq 3 ]; then\n"
                                           "%sfi\n" % (count, count, script))
        result = self.close(apply=True, env=env)
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("git worktree remove failed: git could not be run; %s is still there and "
                      "git worktree list failed" % self.tree, result.err)
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "a.txt")))
        self.assertTrue(self.exists("items/alpha.md"))

    def test_before_the_branch_is_deleted(self):
        self.make()
        result = self.close(apply=True, env=self.without_git_after("worktree remove"))
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("worktree removed; branch not deleted: git could not be run; run ws close "
                      "alpha again", result.err)
        self.assertIn("refs/heads/feat/alpha " + self.tip, self.refs())
        self.assertTrue(self.exists("items/alpha.md"))


if __name__ == "__main__":
    unittest.main()
