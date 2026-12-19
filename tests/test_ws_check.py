"""ws check: one test per finding in section 4.10 and per note."""
import json
import os
import shutil
import unittest

from wsfixture import WsCase, item_text


class CheckCase(WsCase):
    def check(self, code):
        result = self.ws("check", as_name=None)
        self.assertEqual(result.code, code, result.out + result.err)
        return result.out

    def clean(self):
        self.sync()
        return self.check(0)


class CleanQueueTests(CheckCase):
    def test_empty_queue_is_consistent(self):
        self.assertEqual(self.check(0), "Queue consistent: 0 items, 0 claims\n")

    def test_populated_queue_is_consistent(self):
        self.add_item("alpha", state="building", owner="agent-a")
        self.add_item("beta", depends_on="[alpha]", size="M", priority="P2")
        self.add_item("gamma", state="merged")
        self.add_claim("alpha", kind="ws")
        self.sync()
        self.assertEqual(self.check(0), "Queue consistent: 3 items, 1 claims\n")

    def test_check_never_writes(self):
        self.add_item("alpha", state="building")
        before = self.snapshot()
        self.check(1)
        self.assertEqual(before, self.snapshot())


class ItemFindingTests(CheckCase):
    def test_no_front_matter(self):
        self.write("items/alpha.md", "prose only\n")
        self.sync()
        out = self.check(1)
        self.assertIn("items/alpha.md: no front matter; run `ws adopt`", out)
        self.assertIn("1 problem(s) found", out)

    def test_front_matter_that_does_not_parse_names_the_line(self):
        for body, why in (("---\nid: alpha\nthis is not a key\n---\n", "line 3"),
                          ("---\nid: alpha\nid: beta\n---\n", "duplicate key id"),
                          ("---\nid: alpha\n", "not closed"),
                          ("---\r\nid: alpha\r\n---\r\n", "carriage return")):
            self.write("items/alpha.md", body)
            self.sync()
            with self.subTest(why=why):
                self.assertIn("front matter does not parse (front matter", self.check(1))
                self.assertIn(why, self.check(1))

    def test_id_differs_from_the_file_name(self):
        self.write("items/alpha.md", item_text("other"))
        self.sync()
        self.assertIn("items/alpha.md: id 'other' differs from the file name", self.check(1))

    def test_unknown_state(self):
        self.add_item("alpha", state="wibble")
        self.sync()
        self.assertIn("items/alpha.md: unknown state 'wibble'", self.check(1))

    def test_stem_that_is_not_a_valid_id(self):
        self.write("items/bad name.md", item_text("bad name"))
        self.sync()
        out = self.check(1)
        self.assertIn("items/bad name.md: file name is not a valid id", out)
        self.assertNotIn("bad name", self.read("BOARD.md"))

    def test_dependency_on_an_unknown_id(self):
        self.add_item("alpha", depends_on="[ghost]")
        self.sync()
        self.assertIn("items/alpha.md: depends on unknown id ghost", self.check(1))

    def test_dependency_cycle(self):
        self.add_item("alpha", depends_on="[beta]")
        self.add_item("beta", depends_on="[gamma]")
        self.add_item("gamma", depends_on="[alpha]")
        self.add_item("delta", depends_on="[alpha]")
        self.sync()
        out = self.check(1)
        self.assertEqual(out.count("dependency cycle"), 1)
        self.assertIn("alpha -> beta -> gamma", out)

    def test_archived_dependency_is_known(self):
        self.write("archive/old.md", item_text("old", state="done"))
        self.add_item("alpha", depends_on="[old]")
        self.sync()
        self.check(0)


class BoardFindingTests(CheckCase):
    def test_board_without_markers(self):
        self.write("BOARD.md", "# Board\n")
        self.assertIn("BOARD.md: no single generated region; run `ws adopt`", self.check(1))

    def test_board_with_two_markers(self):
        self.write("BOARD.md", self.read("BOARD.md") * 2)
        self.assertIn("BOARD.md: no single generated region", self.check(1))

    def test_missing_board(self):
        os.unlink(self.path("BOARD.md"))
        self.assertIn("BOARD.md: missing; run `ws board`", self.check(1))

    def test_stale_or_hand_edited_region(self):
        self.add_item("alpha")
        self.sync()
        self.write("BOARD.md", self.read("BOARD.md").replace("| queued |", "| done |"))
        self.assertIn("BOARD.md: hand-edited or stale; run `ws board`", self.check(1))
        self.add_item("beta")
        self.ok("board", as_name=None)
        self.add_item("gamma")
        self.assertIn("hand-edited or stale", self.check(1))


class ClaimFindingTests(CheckCase):
    def test_claim_with_no_item_file(self):
        self.add_claim("ghost")
        self.sync()
        self.assertIn("claims/ghost: claim with no item file; run `ws release ghost`", self.check(1))

    def test_claim_on_a_finished_item(self):
        self.add_item("alpha", state="done")
        self.add_claim("alpha")
        self.sync()
        self.assertIn("claims/alpha: claim on a finished item; run `ws release alpha`", self.check(1))

    def test_claims_entry_that_is_not_a_directory(self):
        self.write("claims/alpha", "x")
        self.sync()
        self.assertIn("claims/alpha: not a directory", self.check(1))

    def test_active_item_with_no_claim(self):
        for state in ("claimed", "building", "review", "fixing", "ci"):
            self.add_item("alpha", state=state)
            self.sync()
            with self.subTest(state=state):
                self.assertIn("items/alpha.md: %s item with no claim" % state, self.check(1))

    def test_queued_item_with_a_claim(self):
        self.add_item("alpha")
        self.add_claim("alpha")
        self.sync()
        self.assertIn("claims/alpha: queued item has a claim", self.check(1))

    def test_parked_and_blocked_items_need_no_claim(self):
        for state in ("blocked", "staged", "merged"):
            self.add_item("alpha", state=state)
            self.sync()
            with self.subTest(state=state):
                self.check(0)

    def test_ws_claim_owner_differs_from_the_item_owner(self):
        self.add_item("alpha", state="building", owner="agent-b")
        self.add_claim("alpha", kind="ws")
        self.sync()
        self.assertIn("claim owner agent-a differs from the item owner 'agent-b'", self.check(1))

    def test_hand_made_claim_owner_is_not_compared(self):
        self.add_item("alpha", state="building", owner="agent-b")
        self.add_claim("alpha", kind="txt")
        self.sync()
        self.check(0)

    def test_stale_claim(self):
        self.add_item("alpha", state="building", owner="agent-a")
        self.add_claim("alpha")
        self.age_claim("alpha")
        self.sync()
        self.assertIn("claims/alpha: stale claim", self.check(1))
        self.assertIn("may be taken over: `ws takeover alpha`", self.check(1))

    def test_stale_claim_on_an_active_item_is_a_finding(self):
        for state in ("claimed", "building", "review", "fixing", "ci"):
            self.add_item("alpha", state=state, owner="agent-a")
            self.add_claim("alpha")
            self.age_claim("alpha")
            self.sync()
            with self.subTest(state=state):
                out = self.check(1)
                self.assertIn("claims/alpha: stale claim", out)
                self.assertNotIn("note: claims/alpha: stale claim", out)
            shutil.rmtree(self.path("claims/alpha"))

    def test_stale_claim_on_a_blocked_or_parked_item_is_a_note(self):
        for state in ("blocked", "staged", "merged"):
            self.add_item("alpha", state=state, owner="agent-a")
            self.add_claim("alpha")
            self.age_claim("alpha")
            self.sync()
            with self.subTest(state=state):
                before = self.snapshot()
                out = self.check(0)
                self.assertIn("note: claims/alpha: stale claim on a %s item (" % state, out)
                self.assertIn("`ws takeover alpha` when you pick it up", out)
                self.assertIn("Queue consistent", out)
                self.assertNotIn("problem(s) found", out)
                self.assertEqual(before, self.snapshot())
            shutil.rmtree(self.path("claims/alpha"))

    def test_stale_claim_on_a_blocked_item_does_not_hide_a_real_finding(self):
        self.add_item("alpha", state="blocked", owner="agent-a")
        self.add_claim("alpha")
        self.age_claim("alpha")
        self.add_claim("ghost")
        self.sync()
        out = self.check(1)
        self.assertIn("note: claims/alpha: stale claim on a blocked item", out)
        self.assertIn("1 problem(s) found", out)

    def test_exit_code_counts_every_finding(self):
        self.add_item("alpha", state="building")
        self.add_claim("ghost")
        self.sync()
        self.assertIn("2 problem(s) found", self.check(1))


class NoteTests(CheckCase):
    def test_unknown_verdict_is_a_note_not_a_finding(self):
        self.add_item("alpha", state="building", owner="agent-a")
        self.add_claim("alpha", kind="ws", session=(999, "Mon Dec 7 08:00:00 2026", "claude"))
        self.age_claim("alpha")
        self.use_ps(None)
        self.sync()
        out = self.check(0)
        self.assertIn("note: claims/alpha liveness unknown: ps could not be run", out)
        self.assertIn("Queue consistent", out)

    def test_hand_made_claim_without_an_owner_file(self):
        self.add_item("alpha", state="building")
        self.add_claim("alpha", kind="bare")
        self.sync()
        self.assertIn("note: claims/alpha is hand-made and has no owner file", self.check(0))

    def test_finished_items_that_can_be_archived(self):
        self.add_item("alpha", state="done")
        self.add_item("beta", state="installed")
        self.add_item("gamma", state="verified")
        self.add_claim("gamma")
        self.sync()
        out = self.check(1)
        self.assertIn("note: 2 finished item(s) can be archived: alpha, beta", out)

    def test_unknown_ws_json_keys(self):
        self.write("ws.json", json.dumps({"ttl_minutes": 30, "colour": "red"}))
        self.assertIn("note: unknown key(s) in ws.json: colour", self.clean())

    def test_leftover_temp_files(self):
        self.write("items/.alpha.md.123.tmp", "x")
        self.write(".BOARD.md.9.tmp", "x")
        out = self.clean()
        self.assertIn("note: leftover temp files: .BOARD.md.9.tmp, items/.alpha.md.123.tmp", out)

    def test_unrelated_files_are_never_reported(self):
        self.write("installed.log", "x")
        self.write("artifacts/alpha/notes.txt", "x")
        self.write("findings.md", "x")
        self.assertEqual(self.clean(), "Queue consistent: 0 items, 0 claims\n")


if __name__ == "__main__":
    unittest.main()
