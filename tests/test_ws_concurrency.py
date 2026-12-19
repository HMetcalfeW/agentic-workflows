"""Many writers at once, hand-made claims, and the queue lock."""
import fcntl
import os
import subprocess
import sys
import threading
import time
import unittest

import wsfixture
from wsfixture import WsCase

WRITERS = 30


class ConcurrencyCase(WsCase):
    def setUp(self):
        WsCase.setUp(self)
        self.add_item("alpha")
        self.sync()

    def spawn(self, argv_for):
        procs = []
        for n in range(WRITERS):
            argv = [sys.executable, wsfixture.WS] + argv_for(n) + ["--queue", self.q]
            procs.append(subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          env=self.env(), cwd=self.root))
        results = []
        for proc in procs:
            out, err = proc.communicate(timeout=120)
            results.append((proc.returncode, out.decode(), err.decode()))
        return results


class RaceTests(ConcurrencyCase):
    def test_exactly_one_of_thirty_claims_wins(self):
        results = self.spawn(lambda n: ["claim", "alpha", "--as", "agent-%d" % n])
        codes = sorted(code for code, _, _ in results)
        self.assertEqual(codes, [0] + [3] * (WRITERS - 1), results)
        winner = [out for code, out, _ in results if code == 0][0].split("claimed by ")[1].split()[0]
        self.assertTrue(self.read("claims/alpha/owner.txt").startswith(winner + " ("))
        self.assertEqual(self.fm("alpha", "owner"), winner)
        item = self.item("alpha")
        self.assertEqual(len([ln for ln in item.split("\n") if ln.startswith("- ") and ln.endswith(": claimed")]), 1)
        self.assertIn("%s: claimed" % winner, item)
        self.assertIn("| alpha | Title of alpha | claimed | — | — | %s |" % winner, self.read("BOARD.md"))
        for code, _, err in results:
            if code == 3:
                self.assertIn("held by %s" % winner, err)
        self.assertEqual(self.ok("check", as_name=None).out, "Queue consistent: 1 items, 1 claims\n")

    def test_thirty_log_lines_all_land(self):
        results = self.spawn(lambda n: ["log", "alpha", "line %d" % n, "--as", "agent-%d" % n])
        self.assertEqual([code for code, _, _ in results], [0] * WRITERS, results)
        item = self.item("alpha")
        for n in range(WRITERS):
            self.assertIn("agent-%d: line %d\n" % (n, n), item)
        self.assertEqual(len([ln for ln in item.split("\n") if ln.startswith("- ")]), WRITERS + 1)
        self.assertEqual(self.ok("check", as_name=None).code, 0)
        self.assertEqual([n for n in os.listdir(self.path("items")) if n.endswith(".tmp")], [])

    def test_mixed_writers_leave_a_consistent_queue(self):
        for n in range(5):
            self.add_item("item%d" % n)
        self.sync()
        results = self.spawn(lambda n: ["claim", "item%d" % (n % 5), "--as", "agent-%d" % n]
                             if n % 2 else ["log", "item%d" % (n % 5), "note %d" % n, "--as", "agent-%d" % n])
        self.assertTrue(all(code in (0, 3) for code, _, _ in results), results)
        self.assertEqual(self.ok("check", as_name=None).code, 0)


class HandInteropTests(WsCase):
    def test_a_claim_made_with_mkdir_is_honoured(self):
        self.add_item("alpha")
        self.sync()
        os.mkdir(self.path("claims/alpha"))
        result = self.refused("claim", "alpha", code=3, phrase="hand-made claim")
        self.assertIn("held by (no owner file)", result.err)

    def test_a_claim_with_owner_text_names_that_owner(self):
        self.add_item("alpha")
        self.add_claim("alpha", owner="agent-b")
        self.sync()
        self.refused("claim", "alpha", code=3, phrase="held by agent-b (hand-made claim)")

    def test_prose_owner_is_shown_whole_and_nobody_owns_it(self):
        self.add_item("alpha")
        os.mkdir(self.path("claims/alpha"))
        self.write("claims/alpha/owner.md", "Codex session on the relay work, started this morning, hours ago\n")
        self.sync()
        self.refused("claim", "alpha", code=3, phrase="held by Codex session on the relay work")
        self.refused("state", "alpha", "done", code=3, phrase="only the owner may change it")


class LockTests(WsCase):
    def hold(self, seconds):
        fd = os.open(self.path(".ws.lock"), os.O_RDWR | os.O_CREAT, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX)
        state = {"open": True, "guard": threading.Lock()}

        def release():
            with state["guard"]:
                if state["open"]:
                    state["open"] = False
                    os.close(fd)
        timer = threading.Timer(seconds, release)
        timer.start()
        self.addCleanup(release)
        self.addCleanup(timer.cancel)

    def test_a_writer_waits_for_the_lock(self):
        self.add_item("alpha")
        self.hold(1.0)
        started = time.time()
        self.ok("log", "alpha", "after the wait")
        self.assertGreaterEqual(time.time() - started, 0.8)
        self.assertIn("after the wait", self.item("alpha"))

    def test_a_writer_gives_up_after_the_timeout(self):
        self.add_item("alpha")
        self.sync()
        self.hold(3.0)
        self.refused("log", "alpha", "never", env={"WS_LOCK_TIMEOUT": "1"}, code=4,
                     phrase="queue is locked by another ws")

    def test_readers_wait_for_a_writer_too(self):
        self.hold(3.0)
        self.refused("list", env={"WS_LOCK_TIMEOUT": "1"}, code=4, phrase="locked")

    def test_invalid_timeout(self):
        self.add_item("alpha")
        self.refused("log", "alpha", "x", env={"WS_LOCK_TIMEOUT": "soon"}, code=2, phrase="WS_LOCK_TIMEOUT")

    def test_readers_work_without_a_lock_file(self):
        os.unlink(self.path(".ws.lock"))
        os.mkdir(self.path(".ws.lock"))
        self.add_item("alpha")
        self.assertIn("alpha", self.ok("list").out)
        self.refused("log", "alpha", "x", code=3, phrase="cannot open the queue lock")


if __name__ == "__main__":
    unittest.main()
