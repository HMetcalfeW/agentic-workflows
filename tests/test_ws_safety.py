"""ws never writes outside the queue, never replaces an item by a case variant, never breaks the board.

The queue folder is written by many agents and sometimes by hand, so these tests plant symlinks,
case variants and odd file names in it and check that nothing outside the queue changes.
"""
import importlib.machinery
import importlib.util
import os
import stat
import tempfile
import types
import unittest
from unittest import mock

import wsfixture
from wsfixture import WsCase, item_text


def load_ws():
    loader = importlib.machinery.SourceFileLoader("ws_under_test", wsfixture.WS)
    spec = importlib.util.spec_from_loader("ws_under_test", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def case_insensitive(directory):
    probe = os.path.join(directory, "probe-a")
    with open(probe, "w"):
        pass
    try:
        return os.path.exists(os.path.join(directory, "PROBE-A"))
    finally:
        os.unlink(probe)


class SafetyCase(WsCase):
    def setUp(self):
        WsCase.setUp(self)
        self.outside = os.path.join(self.tmp, "outside")
        os.makedirs(self.outside)

    def victim(self, name="victim.txt", mode=0o600):
        path = os.path.join(self.outside, name)
        with open(path, "w") as handle:
            handle.write("keep me\n")
        os.chmod(path, mode)
        return path

    def outside_state(self):
        state = {}
        for base, dirs, files in os.walk(self.outside):
            for name in dirs + files:
                full = os.path.join(base, name)
                info = os.lstat(full)
                body = None
                if stat.S_ISREG(info.st_mode):
                    with open(full, "rb") as handle:
                        body = handle.read()
                state[full] = (body, stat.S_IMODE(info.st_mode), info.st_mtime_ns)
        return state

    def replace_with_link(self, rel, target):
        path = self.path(rel)
        if os.path.isdir(path) and not os.path.islink(path):
            os.rmdir(path)
        elif os.path.lexists(path):
            os.unlink(path)
        os.symlink(target, path)

    def refused_safely(self, *argv, **kw):
        """The command exits 3 and neither the queue nor the outside folder changes."""
        before = self.outside_state()
        result = self.refused(*argv, code=3, phrase=kw.pop("phrase", "symlink"), **kw)
        self.assertEqual(before, self.outside_state(), "something outside the queue changed")
        return result


class LockSymlinkTests(SafetyCase):
    def test_dangling_lock_link_creates_nothing_for_a_reader(self):
        self.add_item("alpha")
        self.sync()
        os.unlink(self.path(".ws.lock"))
        target = os.path.join(self.outside, "created-by-lock")
        os.symlink(target, self.path(".ws.lock"))
        self.refused_safely("list", phrase=".ws.lock is a symlink")
        self.assertFalse(os.path.lexists(target))

    def test_lock_link_to_a_file_is_not_truncated_by_a_writer(self):
        self.add_item("alpha")
        self.sync()
        os.unlink(self.path(".ws.lock"))
        victim = self.victim()
        os.symlink(victim, self.path(".ws.lock"))
        self.refused_safely("log", "alpha", "x", phrase=".ws.lock is a symlink")

    def test_lock_that_is_a_directory_stops_a_writer_with_exit_3(self):
        self.add_item("alpha")
        self.sync()
        os.unlink(self.path(".ws.lock"))
        os.mkdir(self.path(".ws.lock"))
        self.refused("log", "alpha", "x", code=3, phrase="not a regular file")


class FolderSymlinkTests(SafetyCase):
    def test_symlinked_items_folder_stops_new(self):
        self.add_item("alpha")
        self.sync()
        real = os.path.join(self.outside, "items-real")
        os.makedirs(real)
        os.rename(self.path("items/alpha.md"), os.path.join(real, "alpha.md"))
        self.replace_with_link("items", real)
        self.refused_safely("new", "gamma", "--title", "t", phrase="items/ is a symlink")
        self.assertEqual(os.listdir(real), ["alpha.md"])

    def test_symlinked_claims_folder_stops_claim(self):
        self.add_item("alpha")
        self.sync()
        real = os.path.join(self.outside, "claims-real")
        os.makedirs(real)
        self.replace_with_link("claims", real)
        self.refused_safely("claim", "alpha", phrase="claims/ is a symlink")
        self.assertEqual(os.listdir(real), [])

    def test_symlinked_archive_folder_stops_archive(self):
        self.add_item("alpha", state="done")
        self.sync()
        real = os.path.join(self.outside, "arch")
        os.makedirs(real)
        self.replace_with_link("archive", real)
        self.refused_safely("archive", "alpha", phrase="archive/ is a symlink")
        self.assertEqual(os.listdir(real), [])
        self.assertTrue(self.exists("items/alpha.md"))

    def test_check_reports_a_symlinked_folder_and_reads_do_not_follow_it(self):
        self.add_item("alpha")
        self.sync()
        real = os.path.join(self.outside, "items-real")
        os.makedirs(real)
        os.rename(self.path("items/alpha.md"), os.path.join(real, "alpha.md"))
        self.replace_with_link("items", real)
        result = self.ws("check", as_name=None)
        self.assertEqual(result.code, 1, result.out + result.err)
        self.assertIn("items/: is a symlink", result.out)
        self.assertNotIn("alpha", self.ok("list").out.replace("queue:", ""))


class ClaimSymlinkTests(SafetyCase):
    def claimed(self):
        self.add_item("alpha", state="building", owner="agent-a")
        self.add_claim("alpha", kind="ws", session=(200, "Tue Dec 8 12:28:32 2026", "claude"))
        self.sync()

    def test_symlinked_heartbeat_is_not_written_through(self):
        self.claimed()
        target = os.path.join(self.outside, "hb-target")
        os.unlink(self.path("claims/alpha/heartbeat"))
        os.symlink(target, self.path("claims/alpha/heartbeat"))
        self.refused_safely("heartbeat", phrase="heartbeat is a symlink")
        self.assertFalse(os.path.lexists(target))

    def test_symlinked_owner_file_is_not_replaced(self):
        self.claimed()
        victim = self.victim()
        os.unlink(self.path("claims/alpha/owner.txt"))
        os.symlink(victim, self.path("claims/alpha/owner.txt"))
        self.refused_safely("takeover", "alpha", "--force", "--reason", "test", as_name="agent-b",
                            phrase="owner.txt is a symlink")
        self.assertTrue(os.path.islink(self.path("claims/alpha/owner.txt")))

    def test_symlinked_claim_folder_stops_a_forced_takeover(self):
        self.claimed()
        real = os.path.join(self.outside, "claim-real")
        os.rename(self.path("claims/alpha"), real)
        os.symlink(real, self.path("claims/alpha"))
        self.refused_safely("takeover", "alpha", "--force", "--reason", "test", as_name="agent-b",
                            phrase="claims/alpha is a symlink")

    def test_symlinked_claim_folder_stops_release_and_handover(self):
        self.claimed()
        real = os.path.join(self.outside, "claim-real")
        os.rename(self.path("claims/alpha"), real)
        os.symlink(real, self.path("claims/alpha"))
        self.refused_safely("release", "alpha", "--force", "--reason", "test", as_name="agent-b")
        self.refused_safely("handover", "alpha", "--to", "agent-b")

    def test_check_reports_the_symlinks(self):
        self.claimed()
        os.unlink(self.path("claims/alpha/heartbeat"))
        os.symlink(os.path.join(self.outside, "hb"), self.path("claims/alpha/heartbeat"))
        result = self.ws("check", as_name=None)
        self.assertEqual(result.code, 1)
        self.assertIn("claims/alpha/heartbeat: is a symlink", result.out)


class FileSymlinkTests(SafetyCase):
    def test_symlinked_board_is_not_replaced_or_written(self):
        self.add_item("alpha")
        self.sync()
        victim = self.victim()
        os.unlink(self.path("BOARD.md"))
        os.symlink(victim, self.path("BOARD.md"))
        self.refused_safely("board", as_name=None)
        self.refused_safely("log", "alpha", "x")
        self.assertTrue(os.path.islink(self.path("BOARD.md")))
        self.assertIn("BOARD.md: is a symlink", self.ws("check", as_name=None).out)

    def test_board_that_is_a_directory_refuses_before_any_write(self):
        self.add_item("alpha")
        self.sync()
        os.unlink(self.path("BOARD.md"))
        os.mkdir(self.path("BOARD.md"))
        item = self.read("items/alpha.md")
        for argv in (("log", "alpha", "x"), ("next", "alpha", "y"), ("set", "alpha", "pr=1")):
            with self.subTest(command=argv[0]):
                self.refused(*argv, code=3, phrase="not a regular file")
        self.refused("board", code=3, phrase="not a regular file", as_name=None)
        self.assertEqual(item, self.read("items/alpha.md"))
        self.assertTrue(os.path.isdir(self.path("BOARD.md")))
        self.assertIn("BOARD.md: exists but is not a regular file", self.ws("check", as_name=None).out)

    def test_symlinked_item_is_invalid_and_never_followed(self):
        self.add_item("alpha")
        self.sync()
        real = os.path.join(self.outside, "alpha-real.md")
        os.rename(self.path("items/alpha.md"), real)
        os.symlink(real, self.path("items/alpha.md"))
        before = self.outside_state()
        for argv in (("log", "alpha", "x"), ("state", "alpha", "building"), ("claim", "alpha")):
            with self.subTest(command=argv[0]):
                self.refused(*argv, code=3, phrase="does not parse")
        self.assertEqual(before, self.outside_state())
        self.assertTrue(os.path.islink(self.path("items/alpha.md")))
        result = self.ws("check", as_name=None)
        self.assertEqual(result.code, 1)
        self.assertIn("items/alpha.md: is a symlink", result.out)
        self.assertRegex(self.ok("list").out, r"alpha\s+invalid")

    def test_planted_temp_file_link_is_not_followed(self):
        ws = load_ws()
        victim = self.victim()
        planted = os.path.join(self.q, ".BOARD.md.%d.tmp" % os.getpid())
        os.symlink(victim, planted)
        ws.atomic_write(os.path.join(self.q, "BOARD.md"), "board text\n")
        with open(victim) as handle:
            self.assertEqual(handle.read(), "keep me\n")
        self.assertEqual(stat.S_IMODE(os.stat(victim).st_mode), 0o600)
        self.assertFalse(os.path.islink(self.path("BOARD.md")))
        self.assertEqual(self.read("BOARD.md"), "board text\n")

    def test_atomic_write_refuses_a_link_at_the_target(self):
        ws = load_ws()
        victim = self.victim()
        os.symlink(victim, self.path("target.txt"))
        with self.assertRaises(ws.WsError) as caught:
            ws.atomic_write(self.path("target.txt"), "new\n")
        self.assertEqual(caught.exception.code, 3)
        with open(victim) as handle:
            self.assertEqual(handle.read(), "keep me\n")

    def test_atomic_write_refuses_a_linked_folder(self):
        ws = load_ws()
        real = os.path.join(self.outside, "dir")
        os.makedirs(real)
        os.symlink(real, self.path("linked"))
        with self.assertRaises(ws.WsError):
            ws.atomic_write(self.path("linked/file.txt"), "x\n")
        self.assertEqual(os.listdir(real), [])

    def test_exclusive_create_never_replaces(self):
        ws = load_ws()
        self.write("items/alpha.md", "mine\n")
        with self.assertRaises(ws.WsError) as caught:
            ws.atomic_write(self.path("items/alpha.md"), "other\n", exclusive=True)
        self.assertEqual(caught.exception.code, 3)
        self.assertEqual(self.read("items/alpha.md"), "mine\n")
        ws.atomic_write(self.path("items/beta.md"), "fresh\n", exclusive=True)
        self.assertEqual(self.read("items/beta.md"), "fresh\n")

    def test_the_directory_is_synced_after_a_replace(self):
        ws = load_ws()
        kinds = []
        real_fsync = os.fsync

        def spy(fd):
            kinds.append(stat.S_ISDIR(os.fstat(fd).st_mode))
            return real_fsync(fd)

        with mock.patch.object(ws.os, "fsync", spy):
            ws.atomic_write(self.path("file.txt"), "x\n")
        self.assertEqual(kinds, [False, True])


class CaseCollisionTests(SafetyCase):
    def test_ids_are_compared_without_case_on_any_file_system(self):
        self.ok("new", "alpha", "--title", "First")
        before = self.item("alpha")
        self.refused("new", "Alpha", "--title", "Second", code=3, phrase="collides with the existing item alpha")
        self.refused("new", "ALPHA", "--title", "Third", code=3, phrase="collides")
        self.assertEqual(self.item("alpha"), before)
        self.assertEqual(os.listdir(self.path("items")), ["alpha.md"])

    def test_an_archived_id_blocks_a_case_variant_too(self):
        self.write("archive/alpha.md", item_text("alpha", state="done"))
        self.refused("new", "Alpha", "--title", "t", code=3, phrase="collides")
        self.refused("new", "alpha", "--title", "t", code=3, phrase="already exists")

    @unittest.skipUnless(case_insensitive(os.path.realpath(tempfile.gettempdir())),
                         "the temp file system is case-sensitive")
    def test_new_does_not_replace_the_file_of_a_case_variant(self):
        self.ok("new", "alpha", "--title", "First")
        self.ok("log", "alpha", "an important log line")
        before = self.item("alpha")
        self.refused("new", "Alpha", "--title", "Second", code=3, phrase="collides")
        self.assertEqual(self.item("alpha"), before)
        self.assertIn("an important log line", self.item("alpha"))


class BackupTests(SafetyCase):
    def test_backup_includes_a_file_the_adopt_is_about_to_replace(self):
        ws = load_ws()
        self.write("items/zeta.md", "precious\n")
        backup = os.path.join(self.q, "adopt-backup-x")
        ctx = types.SimpleNamespace(
            board=types.SimpleNamespace(path=self.path("BOARD.md"), state="ok"),
            q=types.SimpleNamespace(p=lambda *parts: self.path(os.path.join(*parts))))
        plan = types.SimpleNamespace(writes=[("zeta", object(), None)])
        ws.make_backup(ctx, backup, plan)
        with open(os.path.join(backup, "items", "zeta.md")) as handle:
            self.assertEqual(handle.read(), "precious\n")


class BoardNameTests(SafetyCase):
    def test_a_stem_with_a_newline_and_a_marker_never_reaches_the_board(self):
        self.add_item("alpha")
        self.sync()
        name = "x\n<!-- ws:board:end -->\nb.md"
        fd = os.open(os.path.join(self.path("items"), name), os.O_WRONLY | os.O_CREAT, 0o644)
        os.write(fd, item_text("x").encode())
        os.close(fd)
        self.ok("board", as_name=None)
        board = self.read("BOARD.md")
        self.assertEqual(board.count("ws:board:end"), 1)
        self.assertNotIn("\nb.md", board)
        self.ok("log", "alpha", "still works")
        self.assertIn("file name is not a valid id", self.ws("check", as_name=None).out)

    def test_cells_escape_pipe_cr_and_lf(self):
        ws = load_ws()
        self.assertEqual(ws.cell("a|b\rc\nd"), "a\\|b\\rc\\nd")
        self.assertEqual(ws.cell(""), "—")


class FrontMatterValueTests(SafetyCase):
    def test_new_rejects_cr_and_lf_in_branch_and_plan(self):
        for flag in ("--branch", "--plan"):
            for bad in ("a\rb", "a\nb"):
                with self.subTest(flag=flag, value=repr(bad)):
                    self.refused("new", "alpha", "--title", "t", flag, bad, code=2,
                                 phrase="must be one line")
        self.assertFalse(self.exists("items/alpha.md"))

    def test_set_still_rejects_cr(self):
        self.add_item("alpha")
        self.sync()
        self.refused("set", "alpha", "branch=a\rb", code=2, phrase="must be one line")


class UnexpectedErrorTests(SafetyCase):
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can read anything")
    def test_an_unreadable_item_ends_with_a_message_and_exit_2(self):
        self.add_item("alpha")
        self.sync()
        os.chmod(self.path("items/alpha.md"), 0)
        self.addCleanup(os.chmod, self.path("items/alpha.md"), 0o644)
        result = self.ws("list")
        self.assertEqual(result.code, 2, result.out + result.err)
        self.assertTrue(result.err.startswith("ws: "), result.err)
        self.assertNotIn("Traceback", result.err)


if __name__ == "__main__":
    unittest.main()
