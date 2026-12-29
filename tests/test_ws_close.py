"""ws close: every refusal leaves queue, worktree and branch alone; --apply does only what it said.

Every test runs on a temporary repository with the stub gh. After each one the logged git and gh
calls are checked against the list of things close must never do.
"""
import atexit
import collections
import os
import shutil
import subprocess
import tempfile
import unittest

from wsfixture import GIT_ID, PS_DEFAULT, WsCase, item_text

FORBIDDEN = {"--force", "-f", "-D", "push", "reset", "clean", "prune"}
GONE_PID = (999, "Tue Dec 8 12:00:00 2026", "codex")
LIVE_PID = (200, "Tue Dec 8 12:28:32 2026", "claude")
EXACT = ("-c core.fsmonitor=false -c core.untrackedCache=false -c core.checkStat=default "
         "-c core.trustctime=true ")
REMOVE = EXACT + "-c status.showUntrackedFiles=normal worktree remove "
DELETE = "update-ref --no-deref -d "
ZERO = "0" * 40
SORTED = ("the ignored files are .DS_Store, .pyc or in folders named as build output, which hold "
          "no queue and no git repository outside the places package managers clone into")


def url(number, repo="example/repo"):
    return "https://github.com/%s/pull/%d" % (repo, number)


def view(head, state="MERGED", number=70):
    return {"number": number, "state": state, "headRefOid": head, "headRefName": "feat/alpha",
            "baseRefName": "main", "url": url(number)}


# the repository of init_repo() and the worktree of make_tree(), built once: every test
# repeating those git calls made this module slow
Prepared = collections.namedtuple("Prepared", "folder base tip")
PREPARED = []


def prepared(case):
    if not PREPARED:
        folder = os.path.realpath(tempfile.mkdtemp(prefix="ws-prepared-"))
        atexit.register(shutil.rmtree, folder, True)
        root = os.path.join(folder, "repo")
        os.mkdir(root)
        kept = case.tmp, case.root, case.tree
        case.tmp, case.root = folder, root
        try:
            WsCase.init_repo(case)
            base = case.git("rev-parse", "main")
            shutil.copytree(os.path.join(root, ".git"), os.path.join(folder, "base.git"))
            tip = build_tree(case, "wt-alpha", "feat/alpha")
        finally:
            case.tmp, case.root, case.tree = kept
        PREPARED.append(Prepared(folder, base, tip))
    return PREPARED[0]


def build_tree(case, name, branch):
    case.tree = case.add_real_worktree(name, branch)
    case.commit(case.tree, ".gitignore", "build/\n*.log\n")
    return case.commit(case.tree, "a.txt")


def copy_new(source, target):
    """copy2 that leaves what is there: git's objects are read-only."""
    if not os.path.exists(target):
        shutil.copy2(source, target)


class CloseCase(WsCase):
    repo = True
    branch = "feat/alpha"

    def setUp(self):
        WsCase.setUp(self)
        self.tree = os.path.join(self.tmp, "wt-alpha")
        self.tip = ZERO
        self.use_git_wrapper()
        self.use_gh([])
        if self.repo:
            self.init_repo()

    def tearDown(self):
        self.assert_never()

    def assert_never(self):
        for line in self.git_calls():
            words = line.split()
            self.assertFalse(FORBIDDEN & set(words), line)
            self.assertNotIn("branch -d", line)
            self.assertNotIn("stash drop", line)
            if "worktree remove" in line:
                self.assertEqual(line, REMOVE + self.tree)
            if "update-ref" in words:
                head = DELETE + "refs/heads/%s " % self.branch
                self.assertTrue(line.startswith(head), line)
                self.assertRegex(line[len(head):], "^[0-9a-f]{40}$")
        for line in self.gh_calls():
            self.assertTrue(line.startswith(("pr view ", "pr list ")), line)

    # -- building a closable item

    def commit(self, tree, name, text="x\n"):
        self.write_abs(os.path.join(tree, name), text)
        self.git("add", name, cwd=tree)
        self.git("commit", "-q", "-m", name, cwd=tree)
        return self.git("rev-parse", "HEAD", cwd=tree)

    def init_repo(self):
        shutil.copytree(os.path.join(prepared(self).folder, "base.git"),
                        os.path.join(self.root, ".git"))

    def make_tree(self, name="wt-alpha"):
        if not self.copy_tree(name):
            self.tip = build_tree(self, name, self.branch)
        return self.tree

    def copy_tree(self, name):
        """The prepared worktree, when this repository is still as init_repo() left it."""
        built = prepared(self)
        git = os.path.join(self.root, ".git")
        if (name, self.branch) != ("wt-alpha", "feat/alpha") or self.ref("main") != built.base \
                or self.ref(self.branch) or os.path.exists(os.path.join(git, "worktrees")):
            return False
        template = os.path.join(built.folder, "repo", ".git")
        for part in ("objects", "refs", "logs", "worktrees"):
            shutil.copytree(os.path.join(template, part), os.path.join(git, part),
                            copy_function=copy_new, dirs_exist_ok=True)
        self.tree = os.path.join(self.tmp, name)
        shutil.copytree(os.path.join(built.folder, name), self.tree)
        # the two files that name the other end of a worktree by its full path
        for path in (os.path.join(git, "worktrees", name, "gitdir"),
                     os.path.join(self.tree, ".git")):
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.write_abs(path, text.replace(built.folder, self.tmp))
        self.tip = built.tip
        return True

    def ref(self, branch):
        try:
            with open(os.path.join(self.root, ".git", "refs", "heads", branch)) as handle:
                return handle.read().strip()
        except OSError:
            return ""

    def make_item(self, iid="alpha", **fields):
        keys = {"state": "done", "worktree": self.tree, "branch": self.branch, "pr": url(70)}
        keys.update(fields)
        self.add_item(iid, **keys)
        self.sync()

    def make(self, **fields):
        """A finished item with its own worktree, branch and merged PR."""
        self.make_tree()
        self.make_item(**fields)
        self.use_gh(view=view(self.tip))

    # -- running and looking

    def close(self, iid="alpha", apply=False, **kw):
        return self.ws("close", iid, *(["--apply"] if apply else []), **kw)

    def applied(self, iid="alpha", **kw):
        result = self.close(iid, apply=True, **kw)
        self.assertEqual(result.code, 0, result.out + result.err)
        return result.out

    def refs(self):
        if not self.repo:
            return ""
        return self.git("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")

    def outside(self):
        """Refs, listed worktrees and the files of every folder under the temp root."""
        listed = self.git("worktree", "list", "--porcelain") if self.repo else ""
        files = {}
        for base, dirs, names in os.walk(self.tmp):
            dirs[:] = [d for d in dirs if d not in (".git", ".workstreams", "stubs", "gh", "no-gh")]
            if base == self.tmp:
                names = []
            for name in names:
                path = os.path.join(base, name)
                with open(path, "rb") as handle:
                    files[path] = handle.read()
            files.update((os.path.join(base, d), None) for d in dirs)
        return self.refs(), listed, files

    def refused(self, *phrases, **kw):
        """The dry run and --apply both refuse, say why, and change nothing anywhere."""
        iid = kw.pop("iid", "alpha")
        codes = kw.pop("codes", (1, 3))
        before, around = self.snapshot(), self.outside()
        results = []
        for apply, code in zip((False, True), codes):
            result = self.close(iid, apply=apply, **kw)
            self.assertEqual(result.code, code, "apply=%s\n%s%s" % (apply, result.out, result.err))
            for phrase in phrases:
                self.assertIn(phrase, result.out + result.err)
            self.assertEqual(before, self.snapshot(), "a refused close changed the queue")
            self.assertEqual(around, self.outside(), "a refused close changed the repository")
            results.append(result)
        self.assertNotIn("worktree remove", "\n".join(self.git_calls()))
        self.assertNotIn("update-ref", "\n".join(self.git_calls()))
        return results

    def assert_closed(self, iid="alpha"):
        self.assertFalse(self.exists("items/%s.md" % iid))
        self.assertTrue(self.exists("archive/%s.md" % iid))
        self.assertFalse(self.exists("claims/" + iid))

    def assert_removed(self):
        self.assertFalse(os.path.exists(self.tree))
        self.assertNotIn(self.tree, self.git("worktree", "list", "--porcelain"))
        self.assertNotIn("refs/heads/%s " % self.branch, self.refs())


class DryRunTests(CloseCase):
    def test_a_closable_item_prints_the_plan_and_changes_nothing(self):
        self.make()
        os.makedirs(os.path.join(self.tree, "build"))
        self.write_abs(os.path.join(self.tree, "build", "out"), "x")
        index = os.path.join(self.root, ".git", "worktrees", "wt-alpha", "index")
        self.age(os.path.join(self.tree, "a.txt"))
        before, around, written = self.snapshot(), self.outside(), os.stat(index).st_mtime_ns
        result = self.close()
        self.assertEqual((result.code, result.err), (0, ""), result.out)
        self.assertEqual(result.out.split("\n"), [
            "ws close alpha (dry run): " + self.q,
            "ok      alpha is done",
            "ok      no claim",
            "ok      no other item that is open or claimed records the worktree or the branch",
            "ok      %s is a linked worktree of this repository, on feat/alpha" % self.tree,
            "ok      the worktree has no uncommitted or untracked files",
            "ok      " + SORTED,
            "ok      no stash was made on feat/alpha",
            "ok      no process works in the worktree",
            "ok      PR #70 is merged, and its head %s is the tip of feat/alpha" % self.tip[:7],
            "ok      no open PR is stacked on feat/alpha",
            "would   remove worktree %s (git worktree remove; ignored paths deleted with it: "
            "build/)" % self.tree,
            "would   delete local branch feat/alpha at %s (the remote branch is not touched)"
            % self.tip[:7],
            "would   archive items/alpha.md to archive/alpha.md",
            "dry run: nothing changed. To do it: ws close alpha --apply --as agent-a",
            ""])
        self.assertEqual(before, self.snapshot())
        self.assertEqual(around, self.outside())
        self.assertEqual(os.stat(index).st_mtime_ns, written, "the index was rewritten")
        self.assertEqual(self.gh_calls(), [
            "pr view %s --json number,state,headRefOid,headRefName,baseRefName,url" % url(70),
            "pr list -R github.com/example/repo --state open --base=feat/alpha --json number,url "
            "--limit 5"])

    def test_ignored_files_past_five_are_counted(self):
        self.make()
        for number in range(7):
            self.write_abs(os.path.join(self.tree, "p%d" % number, "build", "out"), "x")
            self.write_abs(os.path.join(self.tree, "p%d" % number, "keep"), "x")
            self.git("add", "p%d/keep" % number, cwd=self.tree)
        self.git("commit", "-q", "-m", "folders", cwd=self.tree)
        self.use_gh(view=view(self.git("rev-parse", "HEAD", cwd=self.tree)))
        out = self.close().out
        self.assertIn("ignored paths deleted with it: p0/build/, p1/build/, p2/build/, p3/build/, "
                      "p4/build/ and 2 more)", out)

    def test_needs_a_name(self):
        self.make()
        before, around = self.snapshot(), self.outside()
        for apply in (False, True):
            result = self.close(apply=apply, as_name=None)
            self.assertEqual(result.code, 2)
            self.assertIn("who are you?", result.err)
        self.assertEqual((before, around), (self.snapshot(), self.outside()))

    def test_help(self):
        out = " ".join(self.ws("close", "--help", queue=False, as_name=None).out.split())
        for part in ("close a finished item: remove its own worktree and local branch once its PR "
                     "is merged, release its claim, archive it (dry run unless --apply)",
                     "--apply do it; without it, only print what would happen", " ID"):
            self.assertIn(part, out)

    def test_status_says_how_to_see_a_close(self):
        hint = "\n  see what a close would do: ws close ID --as NAME\n"
        self.assertNotIn(hint, self.ok("status").out)
        self.make()
        out = self.ok("status").out
        self.assertIn(hint, out)
        self.assertIn("alpha", out.split(hint)[0].split("Merged or finished, not closed")[1])


class ApplyTests(CloseCase):
    def test_removes_the_worktree_and_branch_and_archives(self):
        self.make()
        self.git("config", "branch.feat/alpha.remote", "origin")
        self.write_abs(os.path.join(self.tree, "build", "out"), "x")
        self.add_item("other")
        self.sync()
        out = self.applied()
        self.assert_removed()
        self.assert_closed()
        lines = out.split("\n")
        self.assertEqual(lines[0], "ws close alpha: " + self.q)
        self.assertEqual(lines[-5:], [
            "worktree %s: removed" % self.tree,
            "branch feat/alpha: deleted (was %s)" % self.tip[:7],
            "items/alpha.md: archived to archive/alpha.md",
            "BOARD.md: regenerated (1 rows)", ""])
        config = subprocess.run(["git", "config", "--get", "branch.feat/alpha.remote"],
                                cwd=self.root, env=self.env(), stdout=subprocess.PIPE)
        self.assertEqual(config.returncode, 1)
        log = self.read("archive/alpha.md")
        self.assertIn("agent-a: closed: removed worktree %s, deleted branch feat/alpha (was %s); "
                      "PR #70 merged\n" % (self.tree, self.tip[:7]), log)
        self.assertTrue(log.rstrip().endswith("agent-a: archived"), log)
        self.assertNotIn("| alpha |", self.read("BOARD.md"))
        self.assertIn("Queue consistent", self.ok("check").out)
        self.assertIn(REMOVE + self.tree, self.git_calls())
        self.assertIn(DELETE + "refs/heads/feat/alpha " + self.tip, self.git_calls())

    def test_every_finished_state_closes(self):
        for state in ("installed", "verified", "done"):
            with self.subTest(state=state):
                self.make_item(state, state=state, worktree="", branch="", pr="")
                self.applied(state)
                self.assert_closed(state)

    def test_releases_the_callers_own_claim(self):
        self.make()
        self.add_claim("alpha", kind="ws", session=LIVE_PID)
        self.assertIn("would   release claims/alpha (held by agent-a)", self.close().out)
        out = self.applied()
        self.assertIn("claims/alpha: released\n", out)
        self.assert_closed()
        self.assertIn("agent-a: released\n", self.read("archive/alpha.md"))

    def test_releases_a_stale_claim_and_names_the_holder(self):
        self.make()
        self.add_claim("alpha", "agent-b", kind="ws", session=GONE_PID)
        self.age_claim("alpha")
        for name in ("HEAD", "index"):
            self.age(os.path.join(self.root, ".git", "worktrees", "wt-alpha", name))
        self.assertIn("ok      the claim of agent-b is STALE", self.close().out)
        self.applied()
        self.assert_closed()
        self.assert_removed()
        self.assertIn("agent-a: released claim of agent-b (finished item)",
                      self.read("archive/alpha.md"))

    def test_nothing_recorded_needs_no_git_and_no_gh(self):
        self.make_item(worktree="", branch="", pr="")
        out = self.applied(env={"PATH": self.no_gh_path()})
        self.assertIn("skipped git and PR checks: the item records no branch and no worktree", out)
        self.assert_closed()
        self.assertEqual(self.git_calls(), [])
        self.assertIn("closed: no worktree or branch recorded\n", self.read("archive/alpha.md"))

    def test_both_already_gone_needs_no_gh(self):
        self.make_item(worktree=self.tree, pr="")
        out = self.applied(env={"PATH": self.no_gh_path()})
        self.assertIn("ok      worktree %s is already gone" % self.tree, out)
        self.assertIn("ok      branch feat/alpha is already gone", out)
        self.assertIn("skipped PR checks are not needed: nothing is left to remove", out)
        self.assert_closed()
        self.assertIn("closed: worktree %s already gone, branch feat/alpha already gone\n"
                      % self.tree, self.read("archive/alpha.md"))

    def test_a_relative_worktree_resolves_as_elsewhere(self):
        self.make(worktree="../wt-alpha")
        self.applied()
        self.assert_removed()
        self.assert_closed()

    def test_a_branch_with_no_worktree(self):
        self.make_tree()
        self.git("worktree", "remove", self.tree)
        self.make_item(worktree="")
        self.use_gh(view=view(self.tip))
        self.applied()
        self.assert_removed()
        self.assert_closed()

    def test_pr_as_url_hash_or_number(self):
        for number, pr in enumerate((url(70), "#70", "70")):
            with self.subTest(pr=pr):
                iid = "item%d" % number
                self.branch = "feat/" + iid
                self.make_tree("wt-" + iid)
                self.make_item(iid, pr=pr)
                self.use_gh(view=view(self.tip))
                self.applied(iid)
                self.assert_removed()
                self.assert_closed(iid)
                asked = url(70) if pr == url(70) else "70"
                self.assertIn("pr view %s --json" % asked, "\n".join(self.gh_calls()[-2:]))
                self.assert_never()
                os.remove(self.git_log)

    def test_two_finished_items_share_a_worktree_and_branch(self):
        self.make()
        self.make_item("beta")
        self.applied()
        self.assert_removed()
        out = self.applied("beta", env={"PATH": self.no_gh_path()})
        self.assertIn("ok      branch feat/alpha is already gone", out)
        self.assert_closed("beta")

    def test_a_second_run_says_it_is_already_archived(self):
        self.make()
        self.applied()
        before = self.snapshot()
        for apply in (False, True):
            result = self.close(apply=apply)
            self.assertEqual((result.code, result.out), (
                0, "alpha is already archived (archive/alpha.md); nothing it records is left\n"))
        self.assertEqual(before, self.snapshot())

    def test_after_a_stop_between_the_worktree_and_the_branch(self):
        self.make()
        self.git("worktree", "remove", self.tree)
        out = self.applied()
        self.assertIn("ok      worktree %s is already gone" % self.tree, out)
        self.assertNotIn("worktree remove", "\n".join(self.git_calls()))
        self.assert_removed()
        self.assert_closed()

    def test_after_a_stop_before_the_queue_write(self):
        self.make()
        self.git("worktree", "remove", self.tree)
        self.git("branch", "-q", "-D", self.branch)
        self.applied()
        self.assert_closed()
        self.assertEqual(self.gh_calls(), [])

    def test_a_board_left_stale_is_regenerated(self):
        self.make()
        old = self.read("BOARD.md")
        self.applied()
        self.write("BOARD.md", old)
        self.assertEqual(self.close().code, 0)
        self.assertEqual(self.read("BOARD.md"), old)
        self.applied()
        self.assertNotIn("| alpha |", self.read("BOARD.md"))

    def test_git_variables_do_not_redirect_it(self):
        self.make()
        self.applied(env={"GIT_DIR": os.path.join(self.tmp, "elsewhere"),
                          "GIT_WORK_TREE": self.tmp})
        self.assert_removed()

    def test_a_stash_on_another_branch_does_not_refuse(self):
        self.make()
        self.write_abs(os.path.join(self.root, "s.txt"), "x")
        self.git("stash", "push", "-q", "-u", "--", "s.txt")
        self.applied()
        self.assert_removed()


class QueueRefusalTests(CloseCase):
    def test_q1_unknown_id(self):
        self.make()
        for iid in ("ghost", "Alpha", "../alpha"):
            with self.subTest(iid=iid):
                self.refused("item", iid=iid, codes=(2, 2))

    def test_q2_item_that_does_not_parse(self):
        self.make()
        self.write("items/alpha.md", "---\nid: alpha\n")
        self.refused("items/alpha.md does not parse", codes=(3, 3))

    def test_q3_unfinished_state(self):
        self.make()
        for state in ("merged", "review", "queued"):
            with self.subTest(state=state):
                self.make_item(state=state)
                self.refused('REFUSE  alpha is %s; close needs a finished state (installed, '
                             'verified, done). Finish it first: ws state alpha done -m "..."'
                             % state, "ws archive alpha --as agent-a")

    def test_q4_claim_path_is_a_file(self):
        self.make()
        self.write("claims/alpha", "x")
        self.refused("REFUSE  claims/alpha is a symlink or not a directory")

    def test_q5_live_claim_of_another_session(self):
        self.make()
        self.add_claim("alpha", "agent-b", kind="ws", session=LIVE_PID)
        self.refused("alpha is held by agent-b", "LIVE",
                     "ws close will not release a claim that is LIVE or UNKNOWN")

    def test_q5_claim_that_cannot_be_judged(self):
        self.make()
        self.add_claim("alpha", "agent-b", kind="ws", session=GONE_PID)
        self.age_claim("alpha")
        for name in ("HEAD", "index"):
            self.age(os.path.join(self.root, ".git", "worktrees", "wt-alpha", name))
        self.use_ps(None)
        self.refused("UNKNOWN", "ws close will not release a claim that is LIVE or UNKNOWN")
        self.use_ps(PS_DEFAULT)

    def test_q6_archive_file_exists(self):
        self.make()
        for name in ("alpha", "Alpha"):
            with self.subTest(name=name):
                self.write("archive/%s.md" % name, "old\n")
                self.refused("REFUSE  archive/alpha.md already exists")
                os.remove(self.path("archive/%s.md" % name))

    def test_q7_two_worktrees(self):
        self.make()
        self.make_item(worktree="%s, %s" % (self.tree, self.tmp))
        self.refused("REFUSE  alpha records 2 worktrees; ws close handles one. Fix it: ws set "
                     "alpha worktree=PATH")

    def test_q8_branch_that_is_not_a_plain_name(self):
        self.make()
        for name in ("-x", "a b"):
            with self.subTest(branch=name):
                self.make_item(branch=name)
                dry = self.refused("REFUSE  branch %s is not a name ws close will pass to git" % name)
                self.assertNotIn("stash", dry[0].out)

    def test_q9_worktree_without_a_branch(self):
        self.make()
        self.make_item(branch="")
        self.refused("REFUSE  alpha records a worktree and no branch; record it: ws set alpha "
                     "branch=NAME")

    def test_q10_another_open_item_records_the_worktree(self):
        self.make()
        for value in (self.tree, "../wt-alpha"):
            with self.subTest(worktree=value):
                self.make_item("beta", state="merged", worktree=value, branch="feat/else")
                self.refused("REFUSE  beta (merged) records the same worktree; close or change "
                             "that item first")

    def test_q10_another_open_item_records_the_branch(self):
        self.make()
        self.make_item("beta", state="queued", worktree="")
        self.refused("REFUSE  beta (queued) records the same branch")

    def test_q10_item_that_does_not_parse_still_counts(self):
        self.make()
        self.write("items/beta.md", "---\nid: beta\nbranch: feat/alpha\n")
        self.sync()
        self.refused("REFUSE  beta (does not parse) records the same branch")

    def test_q10_symlinked_item_cannot_be_read(self):
        self.make()
        os.symlink(os.path.join(self.tmp, "nowhere"), self.path("items/beta.md"))
        self.sync()
        self.refused("REFUSE  items/beta.md is a symlink, so ws cannot tell what it records")


class GitRefusalTests(CloseCase):
    def test_g2_folder_that_is_not_a_worktree(self):
        self.make()
        plain = os.path.join(self.tmp, "plain")
        self.write_abs(os.path.join(plain, "keep"), "x")
        self.make_item(worktree=plain)
        self.refused("REFUSE  %s is not a worktree of this repository" % plain,
                     "feat/alpha is checked out in %s, which alpha does not record" % self.tree)

    def test_g3_listed_but_directory_gone(self):
        self.make()
        shutil.rmtree(self.tree)
        self.refused("REFUSE  git still lists %s but the directory is gone; run git worktree "
                     "prune, then close again" % self.tree)

    def test_g4_the_main_checkout(self):
        self.git("checkout", "-q", "-b", self.branch)
        self.make_item(worktree=self.root)
        self.refused("REFUSE  %s is the main checkout; ws close never removes it" % self.root)

    def test_g5_locked(self):
        self.make()
        self.git("worktree", "lock", self.tree)
        self.refused("REFUSE  %s is locked (git worktree lock)" % self.tree)

    def test_g6_detached_head(self):
        self.make()
        self.git("checkout", "-q", "--detach", cwd=self.tree)
        self.refused("REFUSE  %s is on a detached HEAD, not feat/alpha; ws close removes a "
                     "worktree only while it holds the item's branch" % self.tree)

    def test_g6_another_branch(self):
        self.make()
        self.git("checkout", "-q", "-b", "feat/other", cwd=self.tree)
        self.refused("REFUSE  %s is on feat/other, not feat/alpha" % self.tree)

    def dirty(self, *paths):
        self.refused("REFUSE  %s has %d uncommitted or untracked path(s): " % (self.tree, len(paths))
                     + ", ".join(paths))

    def test_g7_modified_file(self):
        self.make()
        self.write_abs(os.path.join(self.tree, "a.txt"), "changed\n")
        self.dirty(" M a.txt")

    def test_g7_staged_file(self):
        self.make()
        self.write_abs(os.path.join(self.tree, "new.txt"), "x")
        self.git("add", "new.txt", cwd=self.tree)
        self.dirty("A  new.txt")

    def test_g7_untracked_file(self):
        self.make()
        self.write_abs(os.path.join(self.tree, "notes.txt"), "x")
        self.dirty("?? notes.txt")

    def test_g7_untracked_file_that_the_config_hides(self):
        self.make()
        self.git("config", "status.showUntrackedFiles", "no")
        self.write_abs(os.path.join(self.tree, "notes.txt"), "x")
        self.dirty("?? notes.txt")

    def test_g7_files_status_is_told_not_to_check(self):
        self.make()
        for flag, undo in (("--assume-unchanged", "--no-assume-unchanged"),
                           ("--skip-worktree", "--no-skip-worktree")):
            with self.subTest(flag=flag):
                self.git("update-index", flag, "a.txt", cwd=self.tree)
                self.write_abs(os.path.join(self.tree, "a.txt"), "changed\n")
                self.refused("REFUSE  %s has 1 file(s) git status is told not to check "
                             "(assume-unchanged or skip-worktree): a.txt" % self.tree)
                self.git("update-index", undo, "a.txt", cwd=self.tree)
                self.git("checkout", "-q", "--", "a.txt", cwd=self.tree)

    def test_g7_a_skipped_file_that_is_absent_loses_nothing(self):
        self.make()
        self.git("update-index", "--skip-worktree", "a.txt", cwd=self.tree)
        os.remove(os.path.join(self.tree, "a.txt"))
        self.applied()
        self.assert_removed()

    def stash(self, *args):
        self.write_abs(os.path.join(self.tree, "a.txt"), "changed\n")
        self.git("stash", "push", "-q", *args, cwd=self.tree)
        self.refused("REFUSE  1 stash(es) were made on feat/alpha; apply or drop them (git stash "
                     "list)")
        self.assertIn("a.txt", self.git("stash", "show", "--name-only", "stash@{0}"))

    def test_g8_stash(self):
        self.make()
        self.stash()

    def test_g8_named_stash(self):
        self.make()
        self.stash("-m", "later")

    def test_g9_lsof_fails(self):
        self.make()
        self.use_lsof(None)
        self.refused("REFUSE  lsof could not be run, so ws cannot tell whether a process works in "
                     + self.tree)

    def test_g10_another_process_in_the_worktree(self):
        self.make()
        self.use_ps(PS_DEFAULT + "999     1 Tue Dec  8 12:00:00 2026 /usr/bin/vim --token=hidden\n")
        for where in (self.tree, os.path.join(self.tree, "sub")):
            with self.subTest(cwd=where):
                self.use_lsof("p999\nfcwd\nn%s\n" % where)
                dry = self.refused("REFUSE  process 999 (vim) works in %s\n" % self.tree)[0]
                self.assertNotIn("hidden", dry.out)
                self.assertNotIn("own session", dry.out)

    def test_g10_the_callers_own_session(self):
        self.make()
        self.use_lsof("p200\nfcwd\nn%s\n" % self.tree)
        self.refused("REFUSE  process 200 (claude) works in %s (your own session; close it from "
                     "the main checkout)" % self.tree)

    def test_g10_a_path_lsof_writes_with_escapes(self):
        self.make_tree("wt-\u00e9")
        self.make_item()
        self.use_gh(view=view(self.tip))
        self.use_lsof("p999\nfcwd\nn%s\n" % self.tree.replace("\u00e9", "\\xc3\\xa9"))
        self.refused("process 999 (?) works in")

    def test_g10_more_processes_than_are_named(self):
        self.make()
        self.use_lsof("".join("p%d\nfcwd\nn%s\n" % (pid, self.tree) for pid in range(901, 908)))
        dry = self.refused("REFUSE  2 more process(es) work in " + self.tree)[0]
        self.assertIn("process 905", dry.out)
        self.assertNotIn("process 906", dry.out)

    def test_g11_caller_inside_the_worktree(self):
        self.make()
        os.makedirs(os.path.join(self.tree, "build"))
        for where in (self.tree, os.path.join(self.tree, "build")):
            with self.subTest(cwd=where):
                self.refused("REFUSE  you are inside %s; run ws close from the main checkout"
                             % self.tree, cwd=where)

    def test_g12_main_and_master(self):
        self.git("checkout", "-q", "-b", "dev")
        self.git("branch", "master")
        for name in ("main", "master"):
            with self.subTest(branch=name):
                self.branch = name
                self.make_item(worktree="", branch=name)
                self.refused("REFUSE  %s is the default branch; ws close never deletes it" % name)

    def test_g12_the_branch_origin_head_names(self):
        self.branch = "develop"
        self.git("branch", "develop")
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop")
        self.make_item(worktree="")
        self.refused("REFUSE  develop is the default branch; ws close never deletes it")

    def test_g13_checked_out_in_a_second_worktree(self):
        self.make()
        other = os.path.join(self.tmp, "wt-second")
        self.git("worktree", "add", "-q", "--force", other, self.branch)
        self.refused("REFUSE  feat/alpha is checked out in %s, which alpha does not record" % other)

    def test_g13_being_rebased_in_a_worktree(self):
        self.make_tree()
        stopped = subprocess.run(["git"] + GIT_ID + ["rebase", "-q", "-x", "false", "HEAD~1"],
                                 cwd=self.tree, env=self.env(), stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
        self.assertNotEqual(stopped.returncode, 0)
        self.make_item(worktree="")
        self.use_gh(view=view(self.tip))
        self.refused("REFUSE  feat/alpha is held by an unfinished bisect or rebase in %s; finish "
                     "or abort that there first" % self.tree)

    def test_another_worktree_inside_an_ignored_folder(self):
        self.make()
        nested = os.path.join(self.tree, "build", "nested")
        self.git("worktree", "add", "-q", "-b", "feat/nested", nested)
        self.write_abs(os.path.join(nested, "work.txt"), "not committed")
        self.refused("REFUSE  %s holds another worktree, %s; removing it would delete that one too"
                     % (self.tree, nested))


REBUILDABLE = (".bin", ".build", ".cache", ".gocache", ".mypy_cache", ".pytest_cache",
               ".ruff_cache", ".terraform", ".venv", "DerivedData", "__pycache__", "build",
               "coverage", "dist", "node_modules", "target")


class IgnoredFileTests(CloseCase):
    """G7b: what git ignores goes with the worktree for good unless something makes it again."""

    def exclude(self, *patterns):
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a",
                  encoding="utf-8") as handle:
            handle.write("".join(pattern + "\n" for pattern in patterns))

    def put(self, *names):
        for name in names:
            self.write_abs(os.path.join(self.tree, name), "setting = 1\n")

    def lost(self, count, named):
        return self.refused("REFUSE  %s has %d ignored path(s) that removing it would delete for "
                            "good: %s. Move out what you need, delete the rest, then close again\n"
                            % (self.tree, count, named))

    def test_g7b_a_local_config_file(self):
        self.make()
        self.exclude("local.conf")
        self.put("local.conf")
        dry = self.lost(1, "local.conf")[0]
        self.assertNotIn("would   ", dry.out)
        self.assertIn("skipped PR checks run only when the checks above pass", dry.out)

    def test_g7b_saved_plans_in_a_queue_folder(self):
        self.make()
        self.exclude(".workstreams/")
        self.put(".workstreams/artifacts/x/plan.md")
        self.lost(1, ".workstreams/")

    def test_g7b_a_queue_folder_ignored_file_by_file(self):
        self.make()
        self.exclude("*.md")
        self.put(".workstreams/artifacts/build/plan.md")
        self.lost(1, ".workstreams/artifacts/build/")

    def test_g7b_a_file_beside_allowed_folders(self):
        self.make()
        self.exclude("*.conf")
        self.put("infra/main.tf")
        self.git("add", "infra/main.tf", cwd=self.tree)
        self.git("commit", "-q", "-m", "infra", cwd=self.tree)
        self.put("infra/build/out", "infra/local.conf")
        self.lost(1, "infra/local.conf")

    def test_g7b_a_folder_that_only_holds_an_allowed_one_below_an_ignored_one(self):
        self.make()
        self.exclude("private/")
        self.put("private/build/notes.md")
        self.lost(1, "private/")

    def test_g7b_a_file_inside_a_tracked_folder_with_an_allowed_name(self):
        self.make()
        self.exclude("*.conf")
        self.put("dist/keep")
        self.git("add", "dist/keep", cwd=self.tree)
        self.git("commit", "-q", "-m", "dist", cwd=self.tree)
        self.put("dist/local.conf")
        self.lost(1, "dist/local.conf")

    def test_g7b_a_file_named_like_an_allowed_folder(self):
        self.make()
        os.remove(os.path.join(self.tree, ".gitignore"))
        self.git("commit", "-q", "-a", "-m", "no ignore file", cwd=self.tree)
        self.exclude("build")
        self.put("build")
        self.lost(1, "build")

    def test_g7b_a_symlink_named_like_an_allowed_folder(self):
        self.make()
        self.exclude("build")
        kept = os.path.join(self.tmp, "kept")
        os.makedirs(kept)
        os.symlink(kept, os.path.join(self.tree, "build"))
        self.lost(1, "build")

    def test_g7b_a_name_that_differs_in_case(self):
        self.make()
        self.exclude("Build/")
        self.put("Build/out")
        self.lost(1, "Build/")

    def test_g7b_non_ascii_spaced_and_control_characters(self):
        self.make()
        self.put("caf\u00e9.log")
        self.lost(1, "caf\u00e9.log")
        os.remove(os.path.join(self.tree, "caf\u00e9.log"))
        self.put("my notes.log")
        self.lost(1, "my notes.log")
        os.remove(os.path.join(self.tree, "my notes.log"))
        self.put("a\x1b[2J.log")
        dry = self.lost(1, "a?[2J.log")[0]
        self.assertNotIn("\x1b", dry.out)

    def test_g7b_more_than_five_paths(self):
        self.make()
        self.put(*("n%d.log" % number for number in range(7)))
        self.lost(7, "n0.log, n1.log, n2.log, n3.log, n4.log")

    def test_g7b_prints_beside_the_g7_refusal(self):
        self.make()
        self.put("notes.txt", "n.log")
        self.refused("?? notes.txt", "has 1 ignored path(s)", "refused: 2 reason(s)")

    def test_g7b_one_that_appears_between_the_check_and_the_removal(self):
        self.make()
        self.add_claim("alpha", kind="ws", session=LIVE_PID)
        late = os.path.join(self.tree, "late.log")
        hook = os.path.join(self.tmp, "hook.sh")
        self.write_abs(hook, "echo x > %s\n" % late)
        before, refs = self.snapshot(), self.refs()
        result = self.close(apply=True, env={"WS_GIT_HOOK": hook, "WS_GIT_HOOK_ON": "stash list"})
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("ok      " + SORTED, result.out)
        self.assertIn("has 1 ignored path(s) that removing it would delete for good: late.log.",
                      result.err)
        self.assertIn("; nothing was changed", result.err)
        self.assertTrue(os.path.isfile(late))
        self.assertEqual((before, refs), (self.snapshot(), self.refs()))
        self.assertNotIn("worktree remove", "\n".join(self.git_calls()))

    def test_g7b_all_sixteen_names_pass(self):
        self.make()
        os.remove(os.path.join(self.tree, ".gitignore"))
        self.git("commit", "-q", "-a", "-m", "no ignore file", cwd=self.tree)
        self.use_gh(view=view(self.git("rev-parse", "HEAD", cwd=self.tree)))
        self.assertEqual(len(REBUILDABLE), 16)
        self.exclude(".DS_Store", "*.pyc", *(name + "/" for name in REBUILDABLE))
        self.put(".DS_Store", "old.pyc", *(name + "/made" for name in REBUILDABLE))
        self.assertIn("ok      " + SORTED, self.close().out)
        self.applied()
        self.assert_removed()

    def test_g7b_an_allowed_folder_nested_deeper_passes(self):
        self.make()
        self.exclude(".terraform/")
        self.put("infra/kind/.terraform/providers/p")
        self.assertIn("ignored paths deleted with it: infra/kind/.terraform/)", self.close().out)
        self.applied()
        self.assert_removed()

    def test_g7b_a_cache_that_ignores_itself_passes(self):
        self.make()
        for name in (".pytest_cache", ".venv"):
            self.put(name + "/v/cache/last", name + "/README.md")
            self.write_abs(os.path.join(self.tree, name, ".gitignore"), "*\n")
        out = self.close().out
        self.assertIn("ignored paths deleted with it: .pytest_cache/, .venv/)", out)
        self.applied()
        self.assert_removed()


class NotARepositoryTests(CloseCase):
    repo = False

    def test_g1_main_is_not_a_repository(self):
        self.tree = self.add_worktree("wt-alpha")
        self.write_abs(os.path.join(self.tree, "keep"), "x")
        self.make_item()
        self.refused("REFUSE  cannot inspect git in %s: git failed: " % self.root,
                     "skipped PR checks run only when the checks above pass")
        self.assertEqual(self.gh_calls(), [])

    def test_g1_queue_below_another_checkout(self):
        self.git("init", "-q", "-b", "main", cwd=self.tmp)
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.tmp)
        self.git("branch", self.branch, cwd=self.tmp)
        self.make_item(worktree="")
        self.refused("REFUSE  cannot inspect git in %s: it is not the top of a git checkout"
                     % self.root)
        self.assertIn(self.branch, self.git("branch", "--list", self.branch, cwd=self.tmp))


class PrRefusalTests(CloseCase):
    def test_p1_no_pr_recorded(self):
        self.make(pr="")
        self.refused("REFUSE  no PR recorded; ws close removes a branch only after its PR is "
                     "merged. Record it: ws set alpha pr=URL")
        self.assertEqual(self.gh_calls(), [])

    def test_p1_not_one_reference(self):
        self.make()
        for text in ("#147, #148", "see the board"):
            with self.subTest(pr=text):
                self.make_item(pr=text)
                self.refused("REFUSE  pr %s is not one PR number or URL" % text)
        self.assertEqual(self.gh_calls(), [])

    def unproven(self, reason, **kw):
        self.refused("REFUSE  cannot check PR 70: %s; nothing is removed without proof of the "
                     "merge" % reason, **kw)

    def test_p2_gh_not_installed(self):
        self.make()
        self.unproven("gh is not installed", env={"PATH": self.no_gh_path()})

    def test_p2_gh_exits_non_zero(self):
        self.make()
        self.use_gh(code=1, stderr="could not connect\n")
        self.unproven("gh failed: could not connect")

    def test_p2_gh_is_too_slow(self):
        self.make()
        self.use_gh(view=view(self.tip), sleep=3)
        self.unproven("gh did not answer within 0.2 s", env={"WS_GH_TIMEOUT": "0.2"})

    def test_p2_gh_answers_something_else(self):
        self.make()
        for output in ("not json", "[]", "{}", ""):
            with self.subTest(output=output):
                self.use_gh(view_output=output)
                self.unproven("gh returned something that is not JSON")

    def test_p2_gh_answers_about_another_pr(self):
        self.make()
        self.use_gh(view=view(self.tip, number=71))
        self.unproven("gh answered about another PR")

    def test_p2_invalid_timeout(self):
        self.make()
        self.refused("invalid WS_GH_TIMEOUT", codes=(2, 2), env={"WS_GH_TIMEOUT": "abc"})

    def test_p3_pr_not_merged(self):
        self.make()
        for state, said in (("OPEN", "open"), ("CLOSED", "closed without a merge"),
                            ("LOCKED", "not merged")):
            with self.subTest(state=state):
                self.use_gh(view=view(self.tip, state))
                self.refused("REFUSE  PR #70 is %s" % said)

    def test_p4_branch_behind_the_merged_head(self):
        self.make()
        merged = self.commit(self.tree, "later.txt")
        self.git("reset", "-q", "--hard", "HEAD~1", cwd=self.tree)
        self.use_gh(view=view(merged))
        self.refused("REFUSE  feat/alpha is at %s; PR #70 was merged at %s. If the branch was only "
                     "updated on GitHub: git -C %s fetch origin pull/70/head && git -C %s merge "
                     "--ff-only FETCH_HEAD, then close again." % (
                         self.tip[:7], merged[:7], self.tree, self.tree))

    def test_p4_branch_ahead_of_the_merged_head(self):
        self.make()
        merged = self.tip
        ahead = self.commit(self.tree, "unpushed.txt")
        self.use_gh(view=view(merged))
        self.refused("REFUSE  feat/alpha is at %s; PR #70 was merged at %s." % (
            ahead[:7], merged[:7]), "merge --ff-only FETCH_HEAD",
            "If git refuses the fast-forward, the branch holds commits the PR does not.")

    def test_p4_without_a_worktree_suggests_no_command(self):
        self.make()
        self.git("worktree", "remove", self.tree)
        self.use_gh(view=view(ZERO[:-1] + "1"))
        dry = self.refused("REFUSE  feat/alpha is at %s; PR #70 was merged at 0000000. Compare the "
                           "two commits in %s before you close again." % (self.tip[:7], self.root))[0]
        self.assertNotIn("merge --ff-only", dry.out)
        self.assertNotIn("update-ref", dry.out)

    def test_p4_gh_names_no_head_commit(self):
        self.make()
        self.use_gh(view=view("HEAD"))
        self.refused("REFUSE  cannot check PR 70: gh named no head commit")

    def test_p4_branch_missing_under_the_worktree(self):
        self.make()
        self.git("checkout", "-q", "--orphan", "feat/empty", cwd=self.tree)
        self.git("rm", "-q", "-r", "--cached", ".", cwd=self.tree)
        for name in (".gitignore", "a.txt"):
            os.remove(os.path.join(self.tree, name))
        self.git("symbolic-ref", "HEAD", "refs/heads/feat/alpha", cwd=self.tree)
        self.git("update-ref", "-d", "refs/heads/feat/alpha")
        self.refused("REFUSE  branch feat/alpha does not exist, so ws cannot compare it")

    def test_p5_open_pr_stacked_on_the_branch(self):
        self.make()
        self.use_gh([{"number": 71, "url": url(71)}, {"number": 72, "url": url(72)}],
                    view=view(self.tip))
        self.refused("REFUSE  open PR(s) #71, #72 are stacked on feat/alpha")

    def test_p5_stack_query_fails(self):
        self.make()
        for output in ("not json", "[{}]", "{}"):
            with self.subTest(output=output):
                self.use_gh(view=view(self.tip), output=output)
                self.refused("REFUSE  cannot check for stacked PRs: gh returned something that "
                             "is not JSON")

    def test_pr_checks_are_skipped_when_a_local_check_refused(self):
        self.make()
        self.write_abs(os.path.join(self.tree, "notes.txt"), "x")
        self.refused("skipped PR checks run only when the checks above pass",
                     "refused: 1 reason(s)")
        self.assertEqual(self.gh_calls(), [])

    def test_every_reason_prints_together(self):
        self.make(state="review")
        self.write_abs(os.path.join(self.tree, "notes.txt"), "x")
        self.use_lsof("p200\nfcwd\nn%s\n" % self.tree)
        dry, applied = self.refused("alpha is review", "notes.txt", "process 200")
        self.assertIn("refused: 3 reason(s); nothing would change. To archive and leave the "
                      "worktree and branch alone: ws archive alpha --as agent-a\n", dry.out)
        self.assertIn("ws: refused: 3 reason(s); nothing changed.", applied.err)


class StepFailureTests(CloseCase):
    def hook(self, on, script):
        path = os.path.join(self.tmp, "hook.sh")
        self.write_abs(path, script + "\n")
        return {"WS_GIT_HOOK": path, "WS_GIT_HOOK_ON": on}

    def assert_item_open(self):
        self.assertTrue(self.exists("items/alpha.md"))
        self.assertFalse(self.exists("archive/alpha.md"))
        self.assertTrue(self.exists("claims/alpha"))
        self.assertIn("refs/heads/feat/alpha ", self.refs())

    def file_appears(self):
        self.add_claim("alpha", kind="ws", session=LIVE_PID)
        before = self.snapshot()
        late = os.path.join(self.tree, "late.txt")
        result = self.close(apply=True, env=self.hook("worktree remove", "echo x > %s" % late))
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("git worktree remove failed: ", result.err)
        self.assertIn("; %s is still there and git still lists it; " % self.tree, result.err)
        self.assertNotIn("nothing was changed", result.err)
        self.assertTrue(os.path.isfile(late))
        self.assertEqual(before, self.snapshot())
        self.assert_item_open()
        self.assertNotIn("update-ref", "\n".join(self.git_calls()))

    def test_a_file_that_appears_stops_the_removal(self):
        self.make()
        self.file_appears()

    def test_a_file_that_appears_is_kept_when_config_hides_it(self):
        self.make()
        self.git("config", "status.showUntrackedFiles", "no")
        self.file_appears()

    def test_a_removal_that_stops_part_way_says_so(self):
        self.make()
        self.add_claim("alpha", kind="ws", session=LIVE_PID)
        held = os.path.join(self.tree, "build", "held")
        self.write_abs(os.path.join(held, "out"), "x")
        os.chmod(held, 0o500)
        self.addCleanup(os.chmod, held, 0o700)
        before = self.snapshot()
        result = self.close(apply=True)
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("git worktree remove failed: ", result.err)
        self.assertIn("; part of %s may be gone, check it by hand" % self.tree, result.err)
        self.assertEqual(before, self.snapshot())
        self.assert_item_open()
        self.assertNotIn("update-ref", "\n".join(self.git_calls()))

    def test_a_tip_that_moves_keeps_the_branch(self):
        self.make()
        self.add_claim("alpha", kind="ws", session=LIVE_PID)
        newer = self.git("commit-tree", "-p", self.tip, "-m", "later", self.tip + "^{tree}")
        before = self.snapshot()
        move = '"$REAL_GIT" update-ref refs/heads/feat/alpha %s' % newer
        result = self.close(apply=True, env=self.hook("update-ref --no-deref", move))
        self.assertEqual(result.code, 3, result.out + result.err)
        self.assertIn("worktree %s: removed\n" % self.tree, result.out)
        self.assertIn("worktree removed; branch not deleted: ", result.err)
        self.assertIn("; run ws close alpha again", result.err)
        self.assertFalse(os.path.exists(self.tree))
        self.assertIn("refs/heads/feat/alpha " + newer, self.refs())
        self.assertEqual(before, self.snapshot())
        self.assert_item_open()
        again = self.close(apply=True)
        self.assertEqual(again.code, 3)
        self.assertIn("REFUSE  feat/alpha is at %s; PR #70 was merged at %s."
                      % (newer[:7], self.tip[:7]), again.out)
        self.assert_item_open()


if __name__ == "__main__":
    unittest.main()
