"""Claim liveness with faked ps and lsof: LIVE, STALE and UNKNOWN."""
import json
import os
import re
import unittest

from wsfixture import PS_STUB, WsCase, item_text

GONE = (999, "Mon Dec 7 08:00:00 2026", "claude")
ALIVE = (200, "Tue Dec 8 12:28:32 2026", "claude")


class LivenessCase(WsCase):
    def make(self, session=None, kind="ws", worktree=None, minutes=180):
        """Item alpha with a claim and everything back-dated; returns the worktree path or None."""
        tree = self.add_worktree("tree", minutes) if worktree else None
        self.write("items/alpha.md", item_text("alpha", state="building", owner="agent-a",
                                                worktree=tree or ""))
        self.add_claim("alpha", kind=kind, session=session)
        self.age_claim("alpha", minutes)
        return tree

    def verdict(self):
        out = self.ok("show", "alpha").out
        match = re.search(r"verdict: (\w+)", out)
        return match.group(1), out

    def fresh(self, rel):
        os.utime(rel if os.path.isabs(rel) else self.path(rel), None)


class SessionTests(LivenessCase):
    def test_recorded_session_still_running_is_live(self):
        self.make(session=ALIVE)
        kind, out = self.verdict()
        self.assertEqual(kind, "LIVE")
        self.assertIn("session 200 (claude) is still running", out)

    def test_pid_reuse_is_stale(self):
        self.use_ps("200 1 Tue Dec  8 13:30:00 2026 claude\n100 200 Tue Dec  8 13:30:01 2026 -zsh\n")
        self.make(session=ALIVE)
        kind, out = self.verdict()
        self.assertEqual(kind, "STALE")
        self.assertIn("session 200 (claude) is gone", out)

    def test_session_gone_and_a_foreign_process_in_the_worktree_is_live(self):
        tree = self.make(session=GONE, worktree=True)
        self.use_lsof("p300\nfcwd\nn%s/src\np1\nfcwd\nn/\n" % tree)
        kind, out = self.verdict()
        self.assertEqual(kind, "LIVE")
        self.assertIn("process 300 is working in", out)

    def test_only_the_caller_in_the_worktree_is_not_evidence(self):
        tree = self.make(session=GONE, worktree=True)
        for pid in (100, 200):
            self.use_lsof("p%d\nfcwd\nn%s\n" % (pid, tree))
            self.assertEqual(self.verdict()[0], "STALE", pid)

    def test_a_descendant_of_the_callers_session_is_not_evidence_either(self):
        tree = self.make(session=GONE, worktree=True)
        self.use_ps(self.read_ps_with("300 200 Tue Dec  8 12:40:00 2026 node server.js\n"))
        self.use_lsof("p300\nfcwd\nn%s\n" % tree)
        self.assertEqual(self.verdict()[0], "STALE")

    def test_a_sibling_counts_when_the_caller_has_no_session(self):
        tree = self.make(session=GONE, worktree=True)
        self.use_ps("100 1 Tue Dec  8 12:28:33 2026 -zsh\n400 1 Tue Dec  8 12:30:00 2026 vim\n")
        self.use_lsof("p400\nfcwd\nn%s\n" % tree)
        self.assertEqual(self.verdict()[0], "LIVE")

    def read_ps_with(self, extra):
        return "100 200 Tue Dec  8 12:28:33 2026 -zsh\n200 1 Tue Dec  8 12:28:32 2026 claude\n" + extra

    def test_a_process_outside_the_worktree_is_not_evidence(self):
        tree = self.make(session=GONE, worktree=True)
        self.use_lsof("p300\nfcwd\nn%s-other\n" % tree)
        self.assertEqual(self.verdict()[0], "STALE")


class ActivityTests(LivenessCase):
    def stale_with_tree(self):
        tree = self.make(session=GONE, worktree=True)
        self.assertEqual(self.verdict()[0], "STALE")
        return tree

    def test_recent_heartbeat(self):
        self.stale_with_tree()
        self.fresh("claims/alpha/heartbeat")
        kind, out = self.verdict()
        self.assertEqual(kind, "LIVE")
        self.assertIn("(heartbeat)", out)

    def test_recent_owner_file(self):
        self.stale_with_tree()
        self.fresh("claims/alpha/owner.txt")
        self.assertEqual(self.verdict()[0], "LIVE")

    def test_recent_item_file(self):
        self.stale_with_tree()
        self.fresh("items/alpha.md")
        self.assertIn("(item file)", self.verdict()[1])

    def test_recent_worktree_index(self):
        tree = self.stale_with_tree()
        self.fresh(os.path.join(tree, ".git", "index"))
        kind, out = self.verdict()
        self.assertEqual(kind, "LIVE")
        self.assertIn("(worktree index)", out)

    def test_recent_worktree_head_through_a_gitdir_file(self):
        tree = self.make(session=GONE, worktree=True)
        gitdir = os.path.join(self.tmp, "gitdirs", "tree")
        os.makedirs(gitdir)
        os.unlink(os.path.join(tree, ".git", "HEAD"))
        os.unlink(os.path.join(tree, ".git", "index"))
        os.rmdir(os.path.join(tree, ".git"))
        self.write_abs(os.path.join(tree, ".git"), "gitdir: %s\n" % gitdir)
        self.write_abs(os.path.join(gitdir, "HEAD"), "ref\n")
        self.assertEqual(self.verdict()[0], "LIVE")

    def test_everything_old_with_definite_probes_is_stale(self):
        self.make(session=GONE, worktree=True)
        kind, out = self.verdict()
        self.assertEqual(kind, "STALE")
        self.assertIn("idle ", out)

    def test_relative_worktree_is_found_next_to_the_main_checkout(self):
        self.add_worktree("tree")
        self.write("items/alpha.md", item_text("alpha", state="building", owner="agent-a", worktree="tree"))
        self.add_claim("alpha", kind="ws", session=GONE)
        self.age_claim("alpha")
        self.use_lsof("p300\nfcwd\nn%s\n" % os.path.join(self.tmp, "tree"))
        self.assertEqual(self.verdict()[0], "LIVE")

    def test_missing_worktree_paths_are_ignored(self):
        self.write("items/alpha.md", item_text("alpha", state="building", owner="agent-a",
                                                worktree="/nowhere/at/all, also-missing"))
        self.add_claim("alpha", kind="ws", session=GONE)
        self.age_claim("alpha")
        self.use_lsof(None)
        self.assertEqual(self.verdict()[0], "STALE")

    def test_per_queue_ttl(self):
        self.make(session=GONE, minutes=30)
        self.assertEqual(self.verdict()[0], "LIVE")
        self.write("ws.json", json.dumps({"ttl_minutes": 5}))
        self.assertEqual(self.verdict()[0], "STALE")


class UnknownTests(LivenessCase):
    def test_ps_fails_and_old_is_unknown_and_blocks_takeover(self):
        self.make(session=GONE)
        self.use_ps(None)
        kind, out = self.verdict()
        self.assertEqual(kind, "UNKNOWN")
        self.assertIn("ps could not be run", out)
        self.sync()
        self.refused("takeover", "alpha", as_name="agent-b", code=3, phrase="UNKNOWN")

    def test_ps_with_no_rows_is_unknown(self):
        self.make(session=GONE)
        self.use_ps("\n")
        self.assertEqual(self.verdict()[0], "UNKNOWN")

    def test_lsof_fails_with_a_worktree_is_unknown(self):
        self.make(session=GONE, worktree=True)
        self.use_lsof(None)
        kind, out = self.verdict()
        self.assertEqual(kind, "UNKNOWN")
        self.assertIn("lsof could not be run", out)

    def test_lsof_fails_without_a_worktree_is_stale(self):
        self.make(session=GONE)
        self.use_lsof(None)
        self.assertEqual(self.verdict()[0], "STALE")

    def test_ps_fails_but_recent_activity_is_live(self):
        self.make(session=GONE)
        self.fresh("claims/alpha/heartbeat")
        self.use_ps(None)
        self.assertEqual(self.verdict()[0], "LIVE")

    def test_hand_made_claim_old_with_probes_fine_is_stale(self):
        self.make(kind="txt")
        kind, out = self.verdict()
        self.assertEqual(kind, "STALE")
        self.assertIn("hand-made claim", out)

    def test_hand_made_claim_old_with_lsof_failing_and_a_worktree_is_unknown(self):
        self.make(kind="txt", worktree=True)
        self.use_lsof(None)
        self.assertEqual(self.verdict()[0], "UNKNOWN")

    def test_hand_made_claim_does_not_need_ps(self):
        self.make(kind="txt")
        self.use_ps(None)
        self.assertEqual(self.verdict()[0], "STALE")

    def test_hand_edited_owner_file_demotes_session_json(self):
        self.make(session=ALIVE)
        self.write("claims/alpha/owner.txt", "agent-z (claude) | 2026-12-01 10:00\n")
        self.age("claims/alpha/owner.txt")
        kind, out = self.verdict()
        self.assertEqual(kind, "STALE")
        self.assertIn("hand-made claim", out)


class SessionDetectionTests(LivenessCase):
    def session(self):
        return json.loads(self.read("claims/alpha/session.json"))

    def test_a_codex_daemon_ancestor_is_not_a_session(self):
        self.use_ps("100 150 Tue Dec  8 12:28:33 2026 -zsh\n"
                    "150 1 Tue Dec  8 11:00:00 2026 /opt/bin/codex app-server --listen\n")
        self.add_item("alpha")
        self.sync()
        self.ok("claim", "alpha")
        self.assertIsNone(self.session()["session"])
        self.assertEqual(self.session()["tool"], "unknown")

    def test_the_nearest_session_ancestor_wins(self):
        self.use_ps("100 110 Tue Dec  8 12:30:00 2026 -zsh\n"
                    "110 120 Tue Dec  8 12:29:00 2026 codex resume abc123\n"
                    "120 130 Tue Dec  8 12:28:40 2026 -zsh\n"
                    "130 1 Tue Dec  8 12:28:32 2026 /Users/x/.local/bin/claude --flag\n")
        self.add_item("alpha")
        self.sync()
        self.ok("claim", "alpha")
        self.assertEqual(self.session()["session"],
                         {"pid": 110, "start": "Tue Dec 8 12:29:00 2026", "name": "codex"})
        self.assertEqual(self.session()["tool"], "codex")

    def test_a_chain_that_never_reaches_a_session(self):
        self.use_ps("100 1 Tue Dec  8 12:28:33 2026 -zsh\n")
        self.add_item("alpha")
        self.sync()
        self.ok("claim", "alpha", env={"CLAUDECODE": "1"})
        self.assertEqual((self.session()["session"], self.session()["tool"]), (None, "claude"))

    def test_the_parent_pid_override_is_used(self):
        self.use_ps(self.read_ps("500 1 Tue Dec  8 09:00:00 2026 codex\n501 500 Tue Dec  8 09:00:01 2026 sh\n"))
        self.add_item("alpha")
        self.sync()
        self.ok("claim", "alpha", env={"WS_PARENT_PID": "501"})
        self.assertEqual(self.session()["session"]["pid"], 500)

    def read_ps(self, extra):
        return "100 200 Tue Dec  8 12:28:33 2026 -zsh\n200 1 Tue Dec  8 12:28:32 2026 claude\n" + extra


class RealProbeTests(LivenessCase):
    def test_real_ps_and_lsof_smoke(self):
        self.write("items/alpha.md", item_text("alpha", state="building", owner="agent-a"))
        self.add_claim("alpha")
        real_path = os.environ.get("PATH", "")
        result = self.ok("list", env={"PATH": real_path})
        self.assertRegex(result.out, r"alpha\s+building\s+-\s+-\s+agent-a\s+(live|STALE|unknown)")
        self.ok("show", "alpha", env={"PATH": real_path})


class ProbeEnvironmentTests(LivenessCase):
    # A ps that prints the start times in the zone and locale it is run with.
    CLOCK_STUB = (
        '#!/bin/sh\n'
        'if [ "$TZ" = UTC ] && [ "$LC_ALL" = C ]; then T=12:28:32; else T=07:28:32; fi\n'
        'echo "200 1 Tue Dec  8 $T 2026 claude"\n'
        'echo "100 200 Tue Dec  8 $T 2026 -zsh"\n'
        'echo "$PPID 100 Tue Dec  8 $T 2026 python3 ws"\n')

    def test_ps_runs_with_a_fixed_zone_and_locale(self):
        self.write_stub("ps", self.CLOCK_STUB)
        self.make(session=ALIVE)
        out = self.ok("show", "alpha", env={"TZ": "America/New_York", "LC_ALL": "de_DE.UTF-8"}).out
        self.assertIn("session 200 (claude) is still running", out)

    def test_a_table_without_the_caller_is_partial_and_proves_nothing(self):
        self.make(session=GONE)
        kind, out = self.verdict()
        self.assertEqual(kind, "STALE")
        result = self.ok("show", "alpha", env={"WS_FAKE_PS_NOSELF": "1"})
        self.assertIn("verdict: UNKNOWN", result.out)
        self.assertIn("ps could not be run", result.out)
        self.sync()
        self.refused("takeover", "alpha", as_name="agent-b", env={"WS_FAKE_PS_NOSELF": "1"},
                     code=3, phrase="UNKNOWN")


class StubIsolationTests(WsCase):
    def test_a_replaced_stub_does_not_reach_the_next_test(self):
        link = os.path.join(self.stubs, "ps")
        shared = os.path.realpath(link)
        self.write_stub("ps", "#!/bin/sh\nexit 7\n")
        self.assertNotEqual(os.path.realpath(link), shared)
        following = WsCase()
        self.addCleanup(following.doCleanups)
        following.setUp()
        self.assertEqual(os.path.realpath(os.path.join(following.stubs, "ps")), shared)
        with open(shared) as handle:
            self.assertEqual(handle.read(), PS_STUB)

    def test_writing_through_a_link_is_refused(self):
        with self.assertRaises(PermissionError):
            open(os.path.join(self.stubs, "ps"), "w")


if __name__ == "__main__":
    unittest.main()
