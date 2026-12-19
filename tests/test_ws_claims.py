"""claim, heartbeat, state, handover, release and takeover."""
import json
import os
import time
import unittest

from wsfixture import WsCase, item_text

SESSION = (200, "Tue Dec 8 12:28:32 2026", "claude")


class ClaimBase(WsCase):
    def setUp(self):
        WsCase.setUp(self)
        self.add_item("alpha")
        self.sync()

    def session_doc(self, iid="alpha"):
        return json.loads(self.read("claims/%s/session.json" % iid))

    def log_lines(self, iid="alpha"):
        return [ln for ln in self.item(iid).split("\n") if ln.startswith("- ")]

    def stale_claim(self, iid="alpha", state="building"):
        self.write("items/%s.md" % iid, item_text(iid, state=state, owner="agent-a"))
        self.add_claim(iid)
        self.age_claim(iid)
        self.sync()


class ClaimTests(ClaimBase):
    def test_claim_writes_every_piece(self):
        result = self.ok("claim", "alpha")
        self.assertIn("claims/alpha: claimed by agent-a", result.out)
        self.assertRegex(self.read("claims/alpha/owner.txt"), r"^agent-a \(claude\) \| \d{4}-\d\d-\d\d \d\d:\d\d")
        doc = self.session_doc()
        self.assertEqual((doc["v"], doc["owner"], doc["tool"]), (1, "agent-a", "claude"))
        self.assertEqual(doc["session"], {"pid": 200, "start": "Tue Dec 8 12:28:32 2026", "name": "claude"})
        self.assertTrue(self.exists("claims/alpha/heartbeat"))
        self.assertEqual((self.fm("alpha", "owner"), self.fm("alpha", "state")), ("agent-a", "claimed"))
        self.assertTrue(self.log_lines()[-1].endswith("agent-a: claimed"))
        self.assertIn("| alpha | Title of alpha | claimed | — | — | agent-a |", self.read("BOARD.md"))

    def test_claim_by_the_owner_again_is_a_no_op(self):
        self.ok("claim", "alpha")
        item, board = self.item("alpha"), self.read("BOARD.md")
        self.age("claims/alpha/heartbeat")
        again = self.ok("claim", "alpha")
        self.assertEqual((self.item("alpha"), self.read("BOARD.md")), (item, board))
        self.assertNotIn("BOARD.md", again.out)
        self.assertGreater(os.stat(self.path("claims/alpha/heartbeat")).st_mtime, time.time() - 60)

    def test_repeat_claim_repairs_what_a_crash_left_behind(self):
        self.ok("claim", "alpha")
        self.write("items/alpha.md", item_text("alpha"))
        self.ok("claim", "alpha")
        self.assertEqual((self.fm("alpha", "owner"), self.fm("alpha", "state")), ("agent-a", "claimed"))

    def test_blocked_item_keeps_its_state(self):
        self.write("items/alpha.md", item_text("alpha", state="blocked"))
        self.ok("claim", "alpha")
        self.assertEqual((self.fm("alpha", "state"), self.fm("alpha", "owner")), ("blocked", "agent-a"))

    def test_other_states_are_kept_and_unknown_becomes_claimed(self):
        self.write("items/alpha.md", item_text("alpha", state="staged"))
        self.ok("claim", "alpha")
        self.assertEqual(self.fm("alpha", "state"), "staged")
        self.write("items/beta.md", item_text("beta", state="whatever"))
        self.ok("claim", "beta")
        self.assertEqual(self.fm("beta", "state"), "claimed")

    def test_unlanded_dependency_warns_but_claims(self):
        self.add_item("beta", depends_on="[alpha]")
        result = self.ok("claim", "beta")
        self.assertIn("beta depends on alpha, which has not landed", result.err)
        self.assertTrue(self.exists("claims/beta"))

    def test_claim_with_message_and_next(self):
        self.ok("claim", "alpha", "-m", "starting", "--next", "Read the plan")
        self.assertTrue(self.log_lines()[-1].endswith("agent-a: claimed: starting"))
        self.assertIn("## Next step\nRead the plan\n## Acceptance", self.item("alpha"))

    def test_claim_held_by_another_names_the_holder_and_verdict(self):
        self.ok("claim", "alpha")
        result = self.refused("claim", "alpha", as_name="agent-b", code=3, phrase="held by agent-a")
        self.assertIn("LIVE", result.err)
        self.assertNotIn("takeover", result.err)

    def test_claim_names_takeover_when_stale(self):
        self.stale_claim()
        self.refused("claim", "alpha", as_name="agent-b", code=3, phrase="ws takeover alpha")

    def test_claim_refusals(self):
        self.write("items/done.md", item_text("done", state="done"))
        self.write("items/broken.md", "---\nid: x\n")
        self.refused("claim", "done", code=3, phrase="finished item")
        self.refused("claim", "broken", code=3, phrase="does not parse")
        self.refused("claim", "ghost", code=2, phrase="unknown item")
        self.refused("claim", "bad id", code=2, phrase="invalid item id")

    def test_claim_when_the_claims_entry_is_a_file(self):
        self.write("claims/alpha", "oops")
        self.refused("claim", "alpha", code=3, phrase="not a directory")

    def test_claim_needs_an_adopted_board(self):
        self.write("BOARD.md", "# Board\n")
        self.refused("claim", "alpha", code=3, phrase="ws adopt")

    def test_tool_comes_from_the_environment_without_a_session(self):
        self.use_ps(None)
        self.ok("claim", "alpha", env={"CODEX_SANDBOX": "seatbelt"})
        doc = self.session_doc()
        self.assertEqual((doc["tool"], doc["session"]), ("codex", None))
        self.assertIn("(codex)", self.read("claims/alpha/owner.txt"))


class HeartbeatTests(ClaimBase):
    def test_heartbeat_touches_the_named_claim(self):
        self.ok("claim", "alpha")
        self.age_claim("alpha")
        result = self.ok("heartbeat", "alpha")
        self.assertIn("claims/alpha: heartbeat", result.out)
        self.assertGreater(os.stat(self.path("claims/alpha/heartbeat")).st_mtime, time.time() - 60)

    def test_heartbeat_without_ids_touches_every_owned_claim(self):
        self.add_item("beta")
        self.add_item("gamma")
        self.sync()
        self.ok("claim", "alpha")
        self.ok("claim", "beta")
        self.ok("claim", "gamma", as_name="agent-b")
        for iid in ("alpha", "beta", "gamma"):
            self.age_claim(iid)
        self.ok("heartbeat")
        recent = [os.stat(self.path("claims/%s/heartbeat" % i)).st_mtime > time.time() - 60
                  for i in ("alpha", "beta", "gamma")]
        self.assertEqual(recent, [True, True, False])

    def test_heartbeat_changes_no_item_and_no_board(self):
        self.ok("claim", "alpha")
        item, board = self.item("alpha"), self.read("BOARD.md")
        result = self.ok("heartbeat")
        self.assertEqual((self.item("alpha"), self.read("BOARD.md")), (item, board))
        self.assertNotIn("BOARD.md", result.out)

    def test_nothing_to_do(self):
        self.assertIn("no claims held by agent-a", self.ok("heartbeat").out)

    def test_a_resumed_session_rebinds_session_json(self):
        self.add_claim("alpha", kind="ws", session=(999, "Mon Dec 7 08:00:00 2026", "claude"))
        self.write("items/alpha.md", item_text("alpha", state="building", owner="agent-a"))
        self.ok("heartbeat")
        self.assertEqual(self.session_doc()["session"]["pid"], 200)
        self.assertEqual(self.session_doc()["claimed_at"], "2026-12-01T10:00:00-05:00")

    def test_a_hand_made_claim_is_upgraded_in_place(self):
        self.add_claim("alpha", kind="md", owner="agent-a")
        self.ok("heartbeat")
        self.assertEqual(self.session_doc()["owner"], "agent-a")
        self.assertIn("ws claim", self.ok("show", "alpha").out)
        self.assertEqual(self.read("claims/alpha/owner.md"), "agent-a\n")

    def test_someone_elses_claim_is_refused(self):
        self.ok("claim", "alpha", as_name="agent-b")
        self.refused("heartbeat", "alpha", code=3, phrase="held by agent-b")
        self.refused("heartbeat", "ghost", code=3, phrase="no claim on ghost")


class StateTests(ClaimBase):
    def test_active_state_with_the_claim(self):
        self.ok("claim", "alpha")
        result = self.ok("state", "alpha", "building")
        self.assertIn("state claimed -> building", result.out)
        self.assertEqual(self.fm("alpha", "state"), "building")
        self.assertTrue(self.log_lines()[-1].endswith("agent-a: state claimed -> building"))
        self.assertIn("| building |", self.read("BOARD.md"))

    def test_parked_and_blocked_keep_the_claim(self):
        self.ok("claim", "alpha")
        for state in ("staged", "merged", "blocked"):
            self.ok("state", "alpha", state)
            self.assertTrue(self.exists("claims/alpha"), state)
            self.assertEqual(self.fm("alpha", "owner"), "agent-a")

    def test_finished_state_releases_the_claim_in_the_same_command(self):
        for state in ("installed", "verified", "done"):
            self.write("items/alpha.md", item_text("alpha"))
            self.ok("claim", "alpha")
            result = self.ok("state", "alpha", state)
            self.assertFalse(self.exists("claims/alpha"), state)
            self.assertIn("claims/alpha: released", result.out)
            self.assertTrue(self.log_lines()[-1].endswith("state claimed -> %s; released claim" % state))

    def test_finished_state_without_a_claim_is_allowed(self):
        self.ok("state", "alpha", "done")
        self.assertEqual(self.fm("alpha", "state"), "done")

    def test_next_and_message_land_in_the_same_write(self):
        self.ok("claim", "alpha")
        self.ok("state", "alpha", "review", "-m", "PR #70 opened", "--next", "Grade PR #70")
        self.assertTrue(self.log_lines()[-1].endswith("state claimed -> review: PR #70 opened"))
        self.assertIn("## Next step\nGrade PR #70\n## Acceptance", self.item("alpha"))
        self.assertIn("| review | — | — | agent-a | — | — | Grade PR #70 |", self.read("BOARD.md"))

    def test_same_state_is_a_no_op(self):
        self.ok("claim", "alpha")
        item, board = self.item("alpha"), self.read("BOARD.md")
        result = self.ok("state", "alpha", "claimed", "--next", "ignored")
        self.assertIn("already claimed", result.out)
        self.assertIn("--next ignored", result.err)
        self.assertEqual((self.item("alpha"), self.read("BOARD.md")), (item, board))

    def test_state_refusals(self):
        self.ok("claim", "alpha")
        self.add_item("beta")
        self.add_item("gamma", state="building")
        self.sync()
        self.refused("state", "alpha", "nonsense", code=2, phrase="unknown state")
        self.refused("state", "alpha", "review", as_name="agent-b", code=3, phrase="held by agent-a")
        self.refused("state", "beta", "building", code=3, phrase="claim it first")
        self.refused("state", "gamma", "ci", code=3, phrase="claim it first")
        self.refused("state", "alpha", "queued", code=3, phrase="ws release alpha")
        self.refused("state", "ghost", "done", code=2, phrase="unknown item")

    def test_queued_without_a_claim(self):
        self.write("items/alpha.md", item_text("alpha", state="blocked"))
        self.ok("state", "alpha", "queued")
        self.assertEqual(self.fm("alpha", "state"), "queued")


class HandoverTests(ClaimBase):
    def test_handover_changes_everything_in_one_run(self):
        self.ok("claim", "alpha")
        self.age_claim("alpha")
        result = self.ok("handover", "alpha", "--to", "agent-b", "--state", "fixing", "-m", "see PR",
                         "--next", "Fix two findings")
        self.assertIn("claims/alpha: handed over to agent-b", result.out)
        self.assertRegex(self.read("claims/alpha/owner.txt"),
                         r"^agent-b \(unknown\) \| .* \| handed over by agent-a\n$")
        doc = self.session_doc()
        self.assertEqual((doc["owner"], doc["tool"], doc["session"]), ("agent-b", "unknown", None))
        self.assertGreater(os.stat(self.path("claims/alpha/heartbeat")).st_mtime, time.time() - 60)
        self.assertEqual((self.fm("alpha", "owner"), self.fm("alpha", "state")), ("agent-b", "fixing"))
        self.assertTrue(self.log_lines()[-1].endswith(
            "agent-a: handed over to agent-b; state claimed -> fixing: see PR"))
        self.assertIn("| alpha | Title of alpha | fixing | — | — | agent-b | — | — | Fix two findings |",
                      self.read("BOARD.md"))

    def test_the_receivers_first_command_binds_its_session(self):
        self.ok("claim", "alpha")
        self.ok("handover", "alpha", "--to", "agent-b")
        self.assertIsNone(self.session_doc()["session"])
        self.ok("heartbeat", as_name="agent-b")
        doc = self.session_doc()
        self.assertEqual((doc["owner"], doc["session"]["pid"], doc["tool"]), ("agent-b", 200, "claude"))
        self.ok("state", "alpha", "review", as_name="agent-b")

    def test_the_previous_owner_is_locked_out_after_a_handover(self):
        self.ok("claim", "alpha")
        self.ok("handover", "alpha", "--to", "agent-b")
        self.refused("state", "alpha", "review", code=3, phrase="held by agent-b")

    def test_handover_refusals(self):
        self.ok("claim", "alpha")
        self.add_item("beta")
        self.sync()
        self.refused("handover", "alpha", "--to", "agent-b", as_name="agent-c", code=3, phrase="not claimed by agent-c")
        self.refused("handover", "beta", "--to", "agent-b", code=3, phrase="not claimed by agent-a")
        self.refused("handover", "alpha", "--to", "agent-a", code=2, phrase="must differ")
        self.refused("handover", "alpha", "--to", "bad name", code=2, phrase="invalid name")
        self.refused("handover", "alpha", "--to", "agent-b", "--state", "done", code=2, phrase="finish it yourself")
        self.refused("handover", "alpha", "--to", "agent-b", "--state", "nope", code=2, phrase="unknown state")
        self.refused("handover", "alpha", "--to", "agent-b", "--state", "queued", code=3, phrase="ws release")


class ReleaseTests(ClaimBase):
    def test_owner_release_of_an_active_item_requeues_it(self):
        self.ok("claim", "alpha")
        result = self.ok("release", "alpha", "-m", "parked")
        self.assertIn("claims/alpha: released", result.out)
        self.assertFalse(self.exists("claims/alpha"))
        self.assertEqual((self.fm("alpha", "state"), self.fm("alpha", "owner")), ("queued", ""))
        self.assertTrue(self.log_lines()[-1].endswith("agent-a: released; state claimed -> queued: parked"))
        self.assertIn("| queued | — |", self.read("BOARD.md"))

    def test_owner_release_keeps_parked_and_blocked_states(self):
        for state in ("blocked", "staged", "merged"):
            self.write("items/alpha.md", item_text("alpha", state=state))
            self.ok("claim", "alpha")
            self.ok("release", "alpha")
            self.assertEqual((self.fm("alpha", "state"), self.fm("alpha", "owner")), (state, "agent-a"), state)
            self.assertFalse(self.exists("claims/alpha"))
            self.assertTrue(self.log_lines()[-1].endswith("agent-a: released"))

    def test_release_when_there_is_no_claim(self):
        self.assertIn("nothing to release", self.ok("release", "alpha").out)
        self.refused("release", "ghost", code=2, phrase="unknown item")

    def test_non_owner_may_release_a_stale_claim(self):
        self.stale_claim()
        self.ok("release", "alpha", as_name="agent-b")
        self.assertFalse(self.exists("claims/alpha"))
        self.assertEqual((self.fm("alpha", "state"), self.fm("alpha", "owner")), ("queued", ""))
        self.assertTrue(self.log_lines()[-1].endswith(
            "agent-b: released claim of agent-a (stale); state building -> queued"))

    def test_non_owner_may_release_a_claim_on_a_finished_item(self):
        self.write("items/alpha.md", item_text("alpha", state="done", owner="agent-a"))
        self.add_claim("alpha")
        self.ok("release", "alpha", as_name="agent-b")
        self.assertFalse(self.exists("claims/alpha"))
        self.assertEqual(self.fm("alpha", "state"), "done")
        self.assertTrue(self.log_lines()[-1].endswith("agent-b: released claim of agent-a (finished item)"))

    def test_an_orphan_claim_is_released_and_nothing_else_is_written(self):
        self.add_claim("ghost", owner="agent-a")
        before = self.read("BOARD.md")
        item = self.item("alpha")
        self.ok("release", "ghost", as_name="agent-b")
        self.assertFalse(self.exists("claims/ghost"))
        self.assertEqual((self.read("BOARD.md"), self.item("alpha")), (before, item))

    def test_non_owner_cannot_release_a_live_or_unknown_claim(self):
        self.ok("claim", "alpha")
        self.refused("release", "alpha", as_name="agent-b", code=3, phrase="--force --reason")
        self.refused("release", "alpha", "--force", as_name="agent-b", code=2, phrase="--reason")
        self.refused("release", "alpha", "--reason", "x", as_name="agent-b", code=2, phrase="--force")
        self.add_item("beta", state="building", owner="agent-a")
        self.add_claim("beta", kind="ws", session=(999, "Mon Dec 7 08:00:00 2026", "claude"))
        self.age_claim("beta")
        self.use_ps(None)
        result = self.refused("release", "beta", as_name="agent-b", code=3, phrase="UNKNOWN")
        self.assertIn("ps could not be run", result.err)

    def test_forced_release_logs_the_reason(self):
        self.ok("claim", "alpha")
        self.ok("release", "alpha", "--force", "--reason", "owner closed the session", as_name="agent-b")
        self.assertFalse(self.exists("claims/alpha"))
        self.assertTrue(self.log_lines()[-1].endswith(
            "agent-b: released claim of agent-a (forced: owner closed the session); state claimed -> queued"))


class TakeoverTests(ClaimBase):
    def test_takeover_of_a_stale_claim(self):
        self.stale_claim()
        result = self.ok("takeover", "alpha", "-m", "continuing", as_name="agent-b")
        self.assertIn("claims/alpha: taken over from agent-a", result.out)
        self.assertRegex(self.read("claims/alpha/owner.txt"),
                         r"^agent-b \(claude\) \| .* \| taken over from agent-a\n$")
        self.assertEqual(self.session_doc()["owner"], "agent-b")
        self.assertEqual((self.fm("alpha", "owner"), self.fm("alpha", "state")), ("agent-b", "building"))
        last = self.log_lines()[-1]
        self.assertIn("agent-b: took over from agent-a (stale: ", last)
        self.assertIn("idle ", last)
        self.assertTrue(last.endswith("): continuing"))
        self.assertIn("| building | — | — | agent-b |", self.read("BOARD.md"))

    def test_forced_takeover_of_a_live_claim_logs_the_reason(self):
        self.ok("claim", "alpha")
        self.ok("takeover", "alpha", "--force", "--reason", "owner asked", as_name="agent-b")
        self.assertEqual(self.fm("alpha", "owner"), "agent-b")
        self.assertTrue(self.log_lines()[-1].endswith(
            "agent-b: took over from agent-a (forced: owner asked; overrode LIVE)"))

    def test_takeover_by_the_owner_is_a_no_op(self):
        self.ok("claim", "alpha")
        self.assertIn("already yours", self.ok("takeover", "alpha").out)

    def test_takeover_refusals(self):
        self.ok("claim", "alpha")
        self.refused("takeover", "alpha", as_name="agent-b", code=3, phrase="LIVE")
        self.refused("takeover", "alpha", "--force", as_name="agent-b", code=2, phrase="--reason")
        self.add_item("beta")
        self.refused("takeover", "beta", as_name="agent-b", code=3, phrase="ws claim beta")
        self.add_item("gamma", state="building", owner="agent-a")
        self.add_claim("gamma", kind="ws", session=(999, "Mon Dec 7 08:00:00 2026", "claude"))
        self.age_claim("gamma")
        self.use_ps(None)
        self.refused("takeover", "gamma", as_name="agent-b", code=3, phrase="UNKNOWN")


if __name__ == "__main__":
    unittest.main()
