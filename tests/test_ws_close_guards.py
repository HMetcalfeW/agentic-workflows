"""ws close: what a removal could lose without saying so, and the lines that stop it.

The same repository, stubs and list of forbidden calls as test_ws_close.
"""
import contextlib
import io
import os
import shutil
import time
import unittest
from unittest import mock

from test_ws_close import (DELETE, EXACT, LIVE_PID, GONE_PID, REMOVE, SORTED, ZERO, CloseCase,
                           url, view)
from wsfixture import REMOTE, load_ws

FOREIGN = "is not in a repository that a remote of "


class HookCase(CloseCase):
    def hook(self, on, script):
        path = os.path.join(self.tmp, "hook.sh")
        self.write_abs(path, script + "\n")
        return {"WS_GIT_HOOK": path, "WS_GIT_HOOK_ON": on}

    def exclude(self, *patterns):
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a",
                  encoding="utf-8") as handle:
            handle.write("".join(pattern + "\n" for pattern in patterns))

    def put(self, *names):
        for name in names:
            self.write_abs(os.path.join(self.tree, name), "x\n")


class IgnoredFolderTests(HookCase):
    """An ignored folder named as build output is deleted whole, so ws looks inside it first."""

    def held(self, what):
        return self.refused("REFUSE  %s has 1 ignored folder(s) that ws close will not delete: %s. "
                            "Move out what you need, delete the rest, then close again\n"
                            % (self.tree, what))

    def test_a_queue_inside_build_output(self):
        for name in ("build/.workstreams/plan.md", "build/a/b/.WorkStreams/plan.md"):
            with self.subTest(path=name):
                if not os.path.exists(self.tree):
                    self.make()
                self.put(name)
                self.held("%s (a work queue)" % name.rsplit("/", 1)[0])
                self.assertTrue(os.path.isfile(os.path.join(self.tree, name)))
                shutil.rmtree(os.path.join(self.tree, "build"))

    def test_a_repository_of_its_own_inside_build_output(self):
        self.make()
        self.git("init", "-q", os.path.join(self.tree, "build", "clone"))
        self.held("build/clone/.git (a git repository of its own)")

    def test_a_dot_git_file_inside_build_output(self):
        self.make()
        self.put("build/other/.git")
        self.held("build/other/.git (a git repository of its own)")

    def test_a_folder_that_cannot_be_read(self):
        self.make()
        locked = os.path.join(self.tree, "build", "locked")
        os.makedirs(locked)
        os.chmod(locked, 0)
        self.addCleanup(lambda: os.path.isdir(locked) and os.chmod(locked, 0o700))
        self.held("build/locked (could not be checked: Permission denied)")

    def test_repositories_a_package_manager_put_there_pass(self):
        self.make()
        self.exclude(".build/", ".terraform/", "node_modules/")
        self.put(".build/checkouts/pkg/.git/HEAD", "infra/.terraform/modules/vpc/.git/HEAD",
                 "node_modules/dep/.git", "web/node_modules/@scope/dep/.git/HEAD")
        self.assertIn("ok      " + SORTED, self.close().out)
        self.applied()
        self.assert_removed()

    def test_a_repository_elsewhere_in_those_tools_folders_refuses(self):
        self.make()
        self.exclude(".build/")
        for name in (".build/other/pkg/.git", "build/checkouts/pkg/.git",
                     "build/repositories/pkg/.git"):
            with self.subTest(path=name):
                self.put(name + "/HEAD")
                self.held("%s (a git repository of its own)" % name)
                shutil.rmtree(os.path.join(self.tree, name.split("/")[0]))

    def test_swiftpm_clones_anywhere_below_its_build_folder_pass(self):
        self.make()
        self.exclude(".build/")
        self.put(".build/release-verification/checkouts/Sparkle/.git/HEAD",
                 ".build/index-build/checkouts/Sparkle/.git",
                 ".build/a/b/repositories/pkg/.git/HEAD")
        self.applied()
        self.assert_removed()

    def bare(self, name):
        self.git("init", "-q", "--bare", os.path.join(self.tree, name))

    def test_a_bare_repository_inside_build_output(self):
        self.make()
        for name in ("build", "build/mirror", "build/a/b/mirror.git"):
            with self.subTest(path=name):
                self.bare(name)
                self.held("%s (a git repository of its own)" % name)
                self.assertTrue(os.path.isfile(os.path.join(self.tree, name, "HEAD")))
                shutil.rmtree(os.path.join(self.tree, "build"))

    def test_bare_repositories_a_package_manager_keeps_pass(self):
        self.make()
        self.exclude(".build/", ".terraform/", "node_modules/")
        self.bare(".build/repositories/Sparkle-1a2b")
        self.bare(".terraform/modules/vpc")
        self.bare("node_modules/dep/mirror")
        self.assertIn("ok      " + SORTED, self.close().out)
        self.applied()
        self.assert_removed()

    def test_a_folder_that_only_looks_like_a_repository_passes(self):
        self.make()
        self.put("build/only-head/HEAD", "build/no-refs/HEAD", "build/no-refs/objects/o",
                 "build/no-objects/HEAD", "build/no-objects/refs/r", "build/files/HEAD",
                 "build/files/objects", "build/files/refs", "build/no-head/objects/o",
                 "build/no-head/refs/r")
        self.applied()
        self.assert_removed()

    def test_a_queue_inside_a_package_folder_still_refuses(self):
        self.make()
        self.exclude("node_modules/")
        self.put("node_modules/dep/.workstreams/plan.md")
        self.held("node_modules/dep/.workstreams (a work queue)")

    def test_symlinks_are_not_followed(self):
        self.make()
        kept = os.path.join(self.tmp, "kept")
        self.write_abs(os.path.join(kept, ".git", "HEAD"), "x\n")
        os.makedirs(os.path.join(self.tree, "build"))
        os.symlink(kept, os.path.join(self.tree, "build", "linked"))
        self.applied()
        self.assert_removed()
        self.assertTrue(os.path.isfile(os.path.join(kept, ".git", "HEAD")))

    def test_one_that_appears_between_the_check_and_the_removal(self):
        self.make()
        self.add_claim("alpha", kind="ws", session=LIVE_PID)
        late = os.path.join(self.tree, "build", "clone", ".git")
        before, refs = self.snapshot(), self.refs()
        result = self.close(apply=True, env=self.hook("stash list", "mkdir -p '%s'" % late))
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("build/clone/.git (a git repository of its own)", result.err)
        self.assertIn("; nothing was changed", result.err)
        self.assertTrue(os.path.isdir(late))
        self.assertEqual((before, refs), (self.snapshot(), self.refs()))
        self.assertNotIn("worktree remove", "\n".join(self.git_calls()))


class ExactStatusTests(HookCase):
    """Settings that have git call an edited file unchanged are turned off for ws's own calls."""

    def fsmonitor(self):
        hook = os.path.join(self.tmp, "fsmonitor.sh")
        self.write_abs(hook, "#!/bin/sh\nprintf 'token\\0'\n")
        os.chmod(hook, 0o755)
        self.git("config", "core.fsmonitor", hook)
        self.git("config", "core.fsmonitorHookVersion", "2")

    def settle(self):
        """An old a.txt that the index knows, so that only the setting under test hides an edit."""
        self.edited = os.path.join(self.tree, "a.txt")
        os.utime(self.edited, (1500000000, 1500000000))
        # twice: an fsmonitor is trusted only for an entry an earlier status found unchanged
        for _ in range(2):
            self.git("status", "--porcelain", cwd=self.tree)

    def edit(self):
        with open(self.edited, "wb") as handle:
            handle.write(b"y\n")
        os.utime(self.edited, (1500000000, 1500000000))

    def check(self, configure):
        self.make()
        configure()
        self.settle()
        time.sleep(1.1)
        self.edit()
        self.assertEqual(self.git("status", "--porcelain", cwd=self.tree), "",
                         "the setting no longer hides the edit, so this test proves nothing")
        self.refused(" M a.txt")

    def test_fsmonitor_that_reports_no_change(self):
        self.check(self.fsmonitor)

    def test_minimal_stat_check(self):
        self.check(lambda: self.git("config", "core.checkStat", "minimal"))

    def test_untrusted_ctime(self):
        self.check(lambda: self.git("config", "core.trustctime", "false"))

    def test_an_edit_after_the_checks_stops_the_removal(self):
        reference = os.path.join(self.tmp, "reference")
        self.write_abs(reference, "")
        os.utime(reference, (1500000000, 1500000000))
        for key, value, iid in (("core.checkStat", "minimal", "one"),
                                ("core.trustctime", "false", "two")):
            with self.subTest(setting=key):
                self.branch = "feat/" + iid
                self.make_tree("wt-" + iid)
                self.make_item(iid)
                self.use_gh(view=view(self.tip))
                self.git("config", key, value)
                self.settle()
                env = self.hook("worktree remove", "sleep 1.1; printf 'y\\n' > '%s'; "
                                "touch -r '%s' '%s'" % (self.edited, reference, self.edited))
                result = self.close(iid, apply=True, env=env)
                self.assertEqual(result.code, 3, result.out + result.err)
                self.assertIn("git worktree remove failed: ", result.err)
                with open(self.edited, "rb") as handle:
                    self.assertEqual(handle.read(), b"y\n")
                self.git("config", "--unset", key)
                os.remove(self.git_log)

    def test_every_status_and_removal_call_turns_them_off(self):
        self.make()
        self.applied()
        calls = [line for line in self.git_calls()
                 if "--porcelain -z --ignored" in line or "worktree remove" in line]
        # the check, the check again, the last look and the removal
        self.assertEqual(len(calls), 4, calls)
        for line in calls:
            self.assertTrue(line.startswith(EXACT), line)


class PrRemoteTests(HookCase):
    """The proof of a merge comes only from a repository that a remote of the checkout names."""

    def set_url(self, value, name="origin"):
        self.git("remote", "set-url", name, value)

    def foreign(self, pr, named="origin (github.com/example/repo)"):
        return self.refused("REFUSE  PR %s %s%s names (compared with %s)" % (
            pr, FOREIGN, self.root, named))

    def test_a_url_on_another_host_is_not_asked(self):
        pr = "https://evil.example/x/y/pull/1"
        self.make(pr=pr)
        self.use_gh(view=dict(view(self.tip, number=1), url=pr))
        self.foreign(pr)
        self.assertEqual(self.gh_calls(), [])

    def test_a_url_of_another_repository_is_not_asked(self):
        self.make(pr=url(70, "other/repo"))
        self.foreign(url(70, "other/repo"))
        self.assertEqual(self.gh_calls(), [])

    def test_a_number_that_gh_places_elsewhere(self):
        self.make(pr="#70")
        self.use_gh(view=dict(view(self.tip), url=url(70, "other/repo")))
        self.foreign(url(70, "other/repo"))
        self.assertNotIn("pr list", "\n".join(self.gh_calls()))

    def test_a_pr_that_gh_names_no_url_for(self):
        self.make(pr="#70")
        for value in ("", "see github"):
            with self.subTest(url=value):
                self.use_gh(view=dict(view(self.tip), url=value))
                self.refused("REFUSE  cannot check PR 70: gh named no URL for it")
        self.assertNotIn("pr list", "\n".join(self.gh_calls()))

    def test_every_form_of_a_remote_url(self):
        self.make()
        for value in ("git@github.com:example/repo.git", "github.com:example/repo",
                      "ssh://git@github.com:22/Example/Repo",
                      "https://token@GitHub.com:443/example/repo.git/",
                      "HTTPS://github.com/EXAMPLE/REPO"):
            with self.subTest(remote=value):
                self.set_url(value)
                result = self.close()
                self.assertEqual(result.code, 0, result.out + result.err)

    def test_no_remote(self):
        self.make()
        self.git("remote", "remove", "origin")
        self.refused(FOREIGN, "(no remote is configured)")
        self.assertEqual(self.gh_calls(), [])

    def test_remotes_that_cannot_be_listed(self):
        self.make()
        for call, script in (("remote", '[ "$*" != remote ] || exit 128'),
                             ("remote get-url", "exit 128")):
            with self.subTest(call=call):
                self.refused("REFUSE  cannot inspect git in %s: git failed: " % self.root,
                             env=self.hook(call, script))
        self.assertEqual(self.gh_calls(), [])

    def test_a_remote_url_is_never_printed(self):
        self.make()
        self.set_url("https://user:SECRET@github.com/a/b/c/d")
        dry = self.foreign(url(70), "origin (not a host/owner/repo URL)")[0]
        self.assertNotIn("SECRET", dry.out + dry.err)

    def fork(self):
        self.git("remote", "add", "upstream", REMOTE)
        self.set_url("git@github.com:me/repo.git")

    def test_a_pr_upstream_of_a_fork_is_checked_in_both_for_stacks(self):
        self.make()
        self.fork()
        self.applied()
        asked = [line.split()[3] for line in self.gh_calls() if line.startswith("pr list")]
        self.assertEqual(asked, ["github.com/example/repo", "github.com/me/repo"])

    def test_a_pr_stacked_in_origin(self):
        self.make()
        self.fork()
        self.write_abs(os.path.join(self.gh_dir, "github.com/me/repo", "list.json"),
                       '[{"number": 3, "url": "%s"}]' % url(3, "me/repo"))
        self.refused("REFUSE  open PR(s) #3 in github.com/me/repo are stacked on feat/alpha")

    def test_an_origin_that_cannot_be_asked(self):
        self.make()
        self.fork()
        self.set_url(os.path.join(self.tmp, "mirror.git"))
        self.refused("REFUSE  cannot check for stacked PRs: origin's URL is not host/owner/repo")


class RemoteUrlTests(unittest.TestCase):
    def test_what_is_not_a_hosted_remote(self):
        ws = load_ws()
        for value in ("/srv/git/a/b", "../a/b", "file:///a/b", "git://github.com/a/b",
                      "http://github.com/a/b", "https://github.com/a", "https://github.com/a/b/c",
                      "git@github.com:/a", "-oProxy:a/b", "https:///a/b"):
            with self.subTest(url=value):
                self.assertIsNone(ws.remote_repo(value))


class RecordTests(HookCase):
    def test_a_branch_written_as_a_ref(self):
        self.make_tree()
        self.git("worktree", "remove", self.tree)
        for name in ("refs/heads/feat/alpha", "REFS/heads/feat/alpha"):
            with self.subTest(branch=name):
                self.make_item(worktree="", branch=name)
                self.refused("REFUSE  branch %s starts with refs/; record the branch name alone: "
                             "ws set alpha branch=NAME" % name)

    def test_a_branch_that_differs_only_in_case(self):
        self.make_tree()
        self.git("worktree", "remove", self.tree)
        self.make_item(worktree="", branch="Feat/Alpha")
        self.refused("REFUSE  there is no branch Feat/Alpha, but there is feat/alpha, which "
                     "differs only in case")

    def test_another_items_branch_in_another_case(self):
        self.make()
        self.make_item("beta", state="queued", worktree="", branch="Feat/Alpha")
        self.refused("REFUSE  beta (queued) records the same branch")

    def finished_beta(self, **kw):
        self.make()
        self.make_item("beta", **kw)

    def test_a_finished_item_with_a_live_claim(self):
        self.finished_beta()
        self.add_claim("beta", "agent-b", kind="ws", session=LIVE_PID)
        self.refused("REFUSE  beta (done) records the same worktree and has a claim that is LIVE; "
                     "release or close that item first")

    def test_a_finished_item_the_caller_has_claimed(self):
        self.finished_beta(worktree="")
        self.add_claim("beta", kind="ws", session=LIVE_PID)
        self.refused("REFUSE  beta (done) records the same branch and has a claim that is LIVE")

    def test_a_finished_item_whose_claim_cannot_be_read(self):
        self.finished_beta()
        self.write("claims/beta", "x")
        self.refused("REFUSE  beta (done) records the same worktree and has a claim ws cannot read")

    def test_a_finished_item_with_a_stale_claim_does_not_hold_it(self):
        self.finished_beta()
        self.add_claim("beta", "agent-b", kind="ws", session=GONE_PID)
        self.age_claim("beta")
        for name in ("HEAD", "index"):
            self.age(os.path.join(self.root, ".git", "worktrees", "wt-alpha", name))
        self.applied()
        self.assert_removed()


class KilledRemovalTests(HookCase):
    """git was asked to remove the worktree and did not finish: ws says what is left."""

    def stopped(self, script, *phrases):
        self.make()
        self.add_claim("alpha", kind="ws", session=LIVE_PID)
        result = self.close(apply=True,
                            env=self.hook("worktree remove", script + "\nkill -9 $$"))
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("git worktree remove failed: ", result.err)
        for phrase in phrases:
            self.assertIn(phrase, result.err)
        self.assertNotIn("nothing was changed", result.err)
        self.assertNotIn("nothing changed", result.err)
        self.assertTrue(self.exists("items/alpha.md"))
        self.assertTrue(self.exists("claims/alpha"))
        self.assertNotIn(DELETE, "\n".join(self.git_calls()))
        os.remove(self.git_log)

    def test_files_gone_and_the_folder_left(self):
        self.stopped("rm \"$PWD\"/../wt-alpha/a.txt",
                     "wt-alpha is still there and git still lists it; part of ",
                     " may be gone, check it by hand. ws close alpha again repeats every check")
        again = self.close(apply=True)
        self.assertEqual(again.code, 3)
        self.assertIn(" D a.txt", again.out)

    def test_folder_gone_and_still_listed(self):
        self.stopped("rm -rf \"$PWD\"/../wt-alpha",
                     "wt-alpha is gone and git still lists it; run git worktree prune, then ws "
                     "close alpha again")
        self.git("worktree", "prune")
        self.applied()
        self.assert_removed()
        self.assert_closed()

    def test_folder_gone_and_not_listed(self):
        self.stopped("\"$REAL_GIT\" worktree remove \"$PWD\"/../wt-alpha",
                     "wt-alpha is gone and git no longer lists it; ws close alpha again deletes "
                     "the branch and archives")
        self.applied()
        self.assert_removed()
        self.assert_closed()

    def test_folder_left_and_not_listed(self):
        self.stopped("rm -rf .git/worktrees/wt-alpha",
                     "wt-alpha is still there and git no longer lists it; part of ",
                     "ws close alpha will refuse it as not a worktree")
        again = self.close(apply=True)
        self.assertEqual(again.code, 3)
        self.assertIn("is not a worktree of this repository", again.out)

    def test_git_cannot_list_afterwards(self):
        self.stopped("mv .git/HEAD .git/HEAD.off",
                     "wt-alpha is still there and git worktree list failed; check it by hand")


class GuardTests(HookCase):
    def test_a_worktree_whose_settings_point_elsewhere(self):
        self.make()
        self.exclude("local.conf")
        clean = os.path.join(self.tmp, "clean")
        shutil.copytree(self.tree, clean, ignore=shutil.ignore_patterns(".git"))
        self.git("config", "extensions.worktreeConfig", "true")
        self.git("config", "--worktree", "core.worktree", clean, cwd=self.tree)
        self.put("local.conf")
        self.refused("REFUSE  %s is not a worktree of this repository" % self.tree)

    def test_a_worktree_that_holds_the_queue(self):
        self.make()
        nested = os.path.join(self.tree, "build", "nested")
        self.git("worktree", "add", "-q", "-b", "feat/nested", nested)
        self.q = os.path.join(nested, ".workstreams")
        for sub in ("items", "claims", "archive"):
            os.makedirs(os.path.join(self.q, sub))
        self.make_item()
        self.refused("REFUSE  %s holds the queue; ws close never removes it" % self.tree)

    def test_origin_head_that_cannot_be_read(self):
        self.make()
        self.refused("origin/HEAD cannot be read", env=self.hook("symbolic-ref -q", "exit 128"))

    def test_an_inherited_index_file_is_ignored(self):
        self.make()
        self.applied(env={"GIT_INDEX_FILE": os.path.join(self.tmp, "another-index")})
        self.assert_removed()

    def test_gh_is_not_pointed_at_another_repository(self):
        self.make()
        other = os.path.join(self.tmp, "elsewhere")
        self.applied(env={"GH_REPO": "other/repo", "GH_FORCE_TTY": "1", "GIT_DIR": other,
                          "GIT_WORK_TREE": other, "GIT_INDEX_FILE": other})
        with open(self.gh_log + ".env") as handle:
            seen = set(handle.read().splitlines())
        self.assertEqual(seen, {"GH_REPO=unset GH_FORCE_TTY=unset GIT_DIR=unset "
                                "GIT_WORK_TREE=unset GIT_INDEX_FILE=unset"})

    def test_the_removal_has_no_time_limit(self):
        ws = load_ws()
        close = object.__new__(ws.Close)
        close.main, close.tree, close.iid = self.tmp, os.path.join(self.tmp, "gone"), "alpha"
        done = mock.Mock(returncode=0)
        with mock.patch.object(ws, "run_git", return_value=done) as run_git, \
                contextlib.redirect_stdout(io.StringIO()):
            close.remove_worktree()
        (argv, _), kwargs = run_git.call_args
        self.assertIn("remove", argv)
        self.assertIsNone(kwargs.get("timeout", "not given"))


class PrintedTextTests(HookCase):
    def test_a_path_with_a_hidden_character_is_not_put_in_a_command(self):
        self.make_tree("wt-a\u200eb")
        self.make_item()
        merged = self.commit(self.tree, "later.txt")
        self.git("reset", "-q", "--hard", "HEAD~1", cwd=self.tree)
        self.use_gh(view=view(merged))
        dry = self.refused("The path of its worktree, %s, has characters ws will not put in a "
                           "command" % self.tree.replace("\u200e", "?"), "pull/70/head")[0]
        self.assertNotIn("\u200e", dry.out)
        self.assertNotIn("git -C", dry.out)

    def test_a_file_name_cannot_add_a_line(self):
        self.make()
        self.write_abs(os.path.join(self.tree, "x\nok      forged\u200b"), "x")
        dry = self.refused("?? x\\nok      forged?")[0]
        self.assertNotIn("\nok      forged", dry.out)

    def test_hidden_characters_are_replaced(self):
        ws = load_ws()
        self.assertEqual(ws.scrub("a\u200eb\u061cc\u200bd\ufeffe\u2028f\u2029g\x07h\u202ei"),
                         "a?b?c?d?e?f?g?h?i")
        self.assertEqual(ws.scrub("caf\u00e9 \u4e2d\nnext"), "caf\u00e9 \u4e2d next")


if __name__ == "__main__":
    unittest.main()
