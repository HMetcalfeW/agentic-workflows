"""ws adopt on two synthetic legacy queues: a front-matter one and a prose one."""
import glob
import os
import re
import time
import unittest

from wsfixture import WsCase, item_text

BELLHOP_BOARD = """# Workstream board

Updated: 2026-12-05 10:00

| id | Workstream | State | Owner | Branch / PR | Depends on | Next step |
|---|---|---|---|---|---|---|
| alpha | Alpha feature | building | agent-a | feat/alpha | — | Finish the parser |
| beta | Beta feature | queued | — | — | alpha | Waits on alpha |
| gamma | Gamma | review | agent-a | #24 | — | Grade PR |
| delta | Delta | building | agent-b (on leave) | — | — | Continue |
| epsilon | Epsilon | queued | — | — | — | Epsilon next step text |
| zeta | Zeta row only | queued | — | — | — | Row without item |

Owner notes: agent-b is on leave this week.
Second prose line, with a | pipe.
"""

DRYDOCK_BOARD = """# Drydock board

| Item | Owner | State | Next |
|---|---|---|---|
| m1-core | agent-a | building: waiting on review | Review the thing |
| m2-api | agent-b | ready to start | — |
| m3-ui | — | blocked on m2 | needs api |
| m4-docs | agent-a | Staged for merge | — |
| m5-ghost | — | queued | Row with no item |
| m7-wait | — | waiting for owner | — |

## Findings

| # | Finding | Status |
|---|---|---|
| 1 | Something found | open |

## Backlog

| Idea | Cost |
|---|---|
| x | y |
"""

DRYDOCK_ITEMS = {
    "m1-core": "# M1 core handoff\n\nWe finished the first half.\n\n## Done\n- a\n- b\n",
    "m2-api": "# M2 API\n\nProse only.\n",
    "m3-ui": "# M3 UI\nNotes here.\n```\n# not a title\n```\n",
    "m4-docs": "Handoff text with no heading at all.\n",
    "m6-extra": "Nothing links to this file.\n",
    "m7-wait": "# Waiting item\n\nprose\n",
}


def bellhop_items(case):
    case.write("items/alpha.md", item_text("alpha", title="Alpha feature", state="building",
                                           owner="agent-a", branch="feat/alpha", next_step="Finish the parser"))
    case.write("items/beta.md", item_text("beta", title="Beta feature", state="blocked",
                                          depends_on="[alpha]", next_step="Waits on alpha"))
    case.write("items/gamma.md", item_text("gamma", title="Gamma", state="review", owner="agent-a",
                                           pr='"#24"', next_step="Something else entirely"))
    case.write("items/delta.md", item_text("delta", title="Delta", state="building", owner="agent-b",
                                           next_step="Continue"))
    case.write("items/epsilon.md", item_text("epsilon", title="Epsilon", next_step="").replace(
        "## Next step\n", ""))
    case.write("items/eta.md", item_text("eta", title="Eta no row", mystery="keep"))
    case.write("items/theta.md", "---\nid: theta\nstate: queued\n## Log\n")
    case.write("BOARD.md", BELLHOP_BOARD)
    case.add_claim("alpha", owner="agent-a")
    case.add_claim("gamma", owner="agent-a", kind="txt")
    case.write("claims/delta/owner.txt", "agent-b | 2026-12-04\n")
    case.write("claims/beta/owner.md", "Codex relay session (started Monday)\n")
    os.makedirs(case.path("claims/epsilon"))
    case.add_claim("orphan", owner="agent-z")
    case.write("installed.log", "abc123\n")
    case.write("artifacts/alpha/notes.txt", "keep\n")
    for name in os.listdir(case.path("items")):
        case.age("items/" + name, 600)


def drydock_items(case):
    for iid, body in DRYDOCK_ITEMS.items():
        case.write("items/%s.md" % iid, body)
        case.age("items/%s.md" % iid, 600)
    case.write("BOARD.md", DRYDOCK_BOARD)
    case.write("claims/m1-core/owner.md", "Codex session on M1, started Monday, still going\n")
    case.write("claims/m3-ui/owner.md", "agent-b: UI pass\n")


class AdoptCase(WsCase):
    auto_board = False

    def tree_claims(self):
        return {k: v for k, v in self.snapshot().items() if "/claims/" in k or k.endswith("/claims")}

    def slurp(self, path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def adopt(self, *args, **kw):
        return self.ws("adopt", *args, **kw)

    def backups(self):
        return sorted(glob.glob(self.path("adopt-backup-*")))


class BellhopShapeTests(AdoptCase):
    def setUp(self):
        AdoptCase.setUp(self)
        bellhop_items(self)

    def test_before_adopting_reads_work_and_writes_are_refused(self):
        self.assertIn("alpha", self.ok("list").out)
        self.assertRegex(self.ok("list").out, r"theta\s+invalid")
        self.assertIn("state: building", self.ok("show", "alpha").out)
        for argv in (("log", "alpha", "x"), ("claim", "eta"), ("set", "eta", "pr=1"), ("board",),
                     ("state", "eta", "blocked"), ("new", "iota", "--title", "t")):
            with self.subTest(command=argv[0]):
                self.refused(*argv, code=3, phrase="ws adopt")
        self.assertEqual(self.ws("check", as_name=None).code, 1)

    def test_dry_run_reports_and_writes_nothing(self):
        before = self.snapshot()
        result = self.adopt()
        self.assertEqual(result.code, 1, result.out + result.err)
        self.assertEqual(before, self.snapshot())
        out = result.out
        self.assertTrue(out.startswith("ws adopt (dry run): %s\n" % self.q))
        for expected in ('DISAGREE              beta  state: item "blocked" / board "queued"  needs --take beta=item|board',
                         'gamma  next step: item "Something else entirely" / board "Grade PR"',
                         'delta  owner: item "agent-b" / board "agent-b (on leave)"',
                         "IMPORT NEXT STEP      epsilon", "CREATE ITEM           zeta  (board row without an item file)",
                         "INVALID               theta", "BOARD.md              lines 5-12 become the generated region",
                         "adopt-backup-<stamp>/"):
            self.assertIn(expected, out)
        self.assertNotIn("alpha  ", out.replace("alpha feature", ""))
        self.assertTrue(re.search(r"blocking: \d+\n$", out))

    def test_apply_with_anything_unresolved_exits_3_and_changes_nothing(self):
        before = self.snapshot()
        result = self.adopt("--apply")
        self.assertEqual(result.code, 3)
        self.assertIn("blocking", result.err)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.backups(), [])

    def test_unterminated_front_matter_blocks_apply_until_removed(self):
        first = self.adopt("--apply", "--prefer", "item")
        self.assertEqual(first.code, 3)
        self.assertIn("INVALID               theta", first.out)
        dry = self.adopt("--prefer", "item")
        self.assertEqual(dry.code, 1)
        os.unlink(self.path("items/theta.md"))
        dry = self.adopt("--prefer", "item")
        self.assertEqual(dry.code, 0, dry.out)
        self.assertEqual(self.adopt("--apply", "--prefer", "item").code, 0)

    def apply(self, *flags):
        os.unlink(self.path("items/theta.md"))
        self.before = {name: self.read("items/" + name) for name in os.listdir(self.path("items"))}
        self.mtimes = {n: os.stat(self.path("items/" + n)).st_mtime_ns for n in os.listdir(self.path("items"))}
        self.claims_before = self.tree_claims()
        self.board_before = self.read("BOARD.md")
        result = self.ok("adopt", "--apply", *flags)
        return result

    def test_apply_prefer_item(self):
        result = self.apply("--prefer", "item")
        self.assertRegex(result.out, r"adopt-backup-\d{8}-\d{6}: backup written")
        board = self.read("BOARD.md")
        lines = self.board_before.split("\n")
        self.assertTrue(board.startswith("\n".join(lines[:4]) + "\n"))
        self.assertTrue(board.endswith("\n".join(lines[12:])))
        self.assertEqual(board.count("ws:board:begin"), 1)
        self.assertIn("| zeta | Zeta row only | queued |", board)
        self.assertIn("| beta | Beta feature | blocked | — | — | — | — | alpha | Waits on alpha |", board)
        self.assertEqual(self.fm("beta", "state"), "blocked")
        self.assertEqual(self.item("beta"), self.before["beta.md"])
        self.assertIn("## Next step\nEpsilon next step text\n", self.item("epsilon"))
        stub = self.item("zeta")
        self.assertIn("adopted from board: item created from the board row", stub)
        self.assertEqual(self.fm("zeta", "state"), "queued")
        self.assertEqual(self.item("eta"), self.before["eta.md"])

    def test_apply_restores_mtimes_backs_up_and_leaves_claims_alone(self):
        self.apply("--prefer", "board")
        for name, mtime in self.mtimes.items():
            self.assertEqual(os.stat(self.path("items/" + name)).st_mtime_ns, mtime, name)
        self.assertEqual(self.claims_before, self.tree_claims())
        (backup,) = self.backups()
        self.assertEqual(self.slurp(os.path.join(backup, "BOARD.md")), self.board_before)
        changed = sorted(os.listdir(os.path.join(backup, "items")))
        self.assertEqual(changed, ["beta.md", "delta.md", "epsilon.md", "gamma.md"])
        for name in changed:
            self.assertEqual(self.slurp(os.path.join(backup, "items", name)), self.before[name])
        self.assertEqual(self.read("installed.log"), "abc123\n")
        self.assertTrue(self.exists("artifacts/alpha/notes.txt"))

    def test_apply_prefer_board(self):
        self.apply("--prefer", "board")
        self.assertEqual(self.fm("beta", "state"), "queued")
        self.assertIn("adopted from board: state blocked -> queued", self.item("beta"))
        self.assertEqual(self.fm("delta", "owner"), "agent-b (on leave)")
        self.assertIn("adopted from board: owner agent-b -> agent-b (on leave)", self.item("delta"))
        self.assertIn("## Next step\nGrade PR\n", self.item("gamma"))
        self.assertIn("adopted from board: next step replaced", self.item("gamma"))
        self.assertNotIn("adopted from board", self.item("alpha"))
        self.assertEqual(self.item("alpha"), self.before["alpha.md"])

    def test_take_decides_one_item_and_prefer_covers_the_rest(self):
        self.apply("--prefer", "board", "--take", "beta=item", "--take", "delta=item")
        self.assertEqual(self.fm("beta", "state"), "blocked")
        self.assertEqual(self.item("beta"), self.before["beta.md"])
        self.assertEqual(self.fm("delta", "owner"), "agent-b")
        self.assertIn("## Next step\nGrade PR\n", self.item("gamma"))

    def test_take_alone_leaves_the_others_unresolved(self):
        os.unlink(self.path("items/theta.md"))
        result = self.adopt("--take", "beta=item", "--take", "gamma=item", "--take", "delta=item")
        self.assertEqual(result.code, 0, result.out)
        partial = self.adopt("--take", "beta=item")
        self.assertEqual(partial.code, 1)
        self.assertIn("needs --take gamma=item|board", partial.out)

    def test_after_adopting_everything_works(self):
        self.apply("--prefer", "item")
        again = self.ws("adopt", as_name=None)
        self.assertEqual((again.code, again.out), (0, "nothing to adopt\n"))
        again = self.ws("adopt", "--apply")
        self.assertEqual((again.code, again.out), (0, "nothing to adopt\n"))
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(self.ok("board", as_name=None).out, "BOARD.md: up to date\n")
        self.assertEqual(self.ok("log", "eta", "works now").code, 0)
        self.assertEqual(self.ok("claim", "eta").code, 0)
        for name in os.listdir(self.path("items")):
            self.assertEqual(self.ok("show", name[:-3]).code, 0)
        self.assertNotIn("invalid", self.ok("list").out)

    def test_hand_made_claims_survive_in_every_shape(self):
        self.apply("--prefer", "item")
        out = self.ok("list").out
        self.assertRegex(out, r"alpha\s+building\s+-\s+-\s+agent-a\s+(live|unknown)")
        shown = self.ok("show", "beta").out
        self.assertIn("Codex relay session (started Monday)", shown)
        self.assertIn("hand-made claim", shown)
        self.assertTrue(self.exists("claims/epsilon"))
        self.assertTrue(self.exists("claims/orphan"))


class DrydockShapeTests(AdoptCase):
    STATES = ("--state", "m2-api=queued", "--state", "m6-extra=queued", "--state", "m7-wait=blocked")

    def setUp(self):
        AdoptCase.setUp(self)
        drydock_items(self)

    def test_dry_run_lists_every_heading_that_applies(self):
        before = self.snapshot()
        result = self.adopt()
        self.assertEqual(result.code, 1)
        self.assertEqual(before, self.snapshot())
        out = result.out
        for expected in ('ADD FRONT MATTER      m1-core  state=building  owner="agent-a"  title="M1 core handoff"',
                         'ADD FRONT MATTER      m2-api  state=?  owner="agent-b"  title="M2 API"  needs --state m2-api=STATE',
                         'ADD FRONT MATTER      m3-ui  state=blocked  owner=""  title="M3 UI"',
                         'ADD FRONT MATTER      m4-docs  state=staged  owner="agent-a"  title="m4-docs"',
                         "NO BOARD ROW          m6-extra  needs --state m6-extra=STATE",
                         "CREATE ITEM           m5-ghost  (board row without an item file)  state=queued",
                         "IMPORT NEXT STEP      m1-core", "IMPORT NEXT STEP      m3-ui",
                         "BOARD.md              lines 3-10 become the generated region",
                         "blocking: 3"):
            self.assertIn(expected, out)

    def test_apply_without_the_missing_states_is_refused(self):
        before = self.snapshot()
        self.assertEqual(self.adopt("--apply").code, 3)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.adopt("--apply", "--state", "m2-api=queued").code, 3)
        self.assertEqual(before, self.snapshot())

    def test_bad_flags(self):
        self.refused("adopt", "--state", "m2-api=wibble", code=2, phrase="--state expects")
        self.refused("adopt", "--take", "m2-api=maybe", code=2, phrase="--take expects")
        self.refused("adopt", "--take", "ghost=item", code=2, phrase="unknown item ghost")
        self.refused("adopt", "--apply", as_name=None, code=2, phrase="who are you?")

    def test_apply_builds_front_matter_around_the_original_bytes(self):
        before = {n: self.read("items/%s.md" % n) for n in DRYDOCK_ITEMS}
        mtimes = {n: os.stat(self.path("items/%s.md" % n)).st_mtime for n in DRYDOCK_ITEMS}
        claims = self.tree_claims()
        board = self.read("BOARD.md")
        self.ok("adopt", "--apply", *self.STATES)
        for iid, original in before.items():
            text = self.item(iid)
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(mtimes[iid]))
            self.assertTrue(text.startswith("---\nid: %s\ntitle: " % iid), iid)
            self.assertIn("\nupdated: %s\n---\n" % stamp, text)
            self.assertIn(original, text, iid)
            self.assertEqual(text.split("\n---\n", 1)[1][:len(original)], original, iid)
            self.assertEqual(os.stat(self.path("items/%s.md" % iid)).st_mtime, mtimes[iid])
        self.assertEqual((self.fm("m1-core", "state"), self.fm("m1-core", "owner")), ("building", "agent-a"))
        self.assertEqual(self.fm("m2-api", "state"), "queued")
        self.assertEqual(self.fm("m3-ui", "state"), "blocked")
        self.assertEqual(self.fm("m4-docs", "state"), "staged")
        self.assertEqual(self.fm("m4-docs", "title"), "m4-docs")
        self.assertEqual(self.fm("m3-ui", "title"), "M3 UI")
        self.assertEqual(self.fm("m6-extra", "state"), "queued")
        self.assertEqual(claims, self.tree_claims())
        self.assertEqual(self.slurp(self.backups()[0] + "/BOARD.md"), board)

    def test_next_step_import_keeps_the_state_prose(self):
        self.ok("adopt", "--apply", *self.STATES)
        self.assertIn("\n## Next step\nbuilding: waiting on review — Review the thing\n", self.item("m1-core"))
        self.assertIn("\n## Next step\nblocked on m2 — needs api\n", self.item("m3-ui"))
        self.assertIn("\n## Next step\nready to start\n", self.item("m2-api"))
        self.assertNotIn("## Next step", self.item("m6-extra"))

    def test_stub_item_and_the_other_tables_survive(self):
        self.ok("adopt", "--apply", *self.STATES)
        stub = self.item("m5-ghost")
        self.assertIn("state: queued\n", stub)
        self.assertIn("## Next step\nRow with no item\n", stub)
        board = self.read("BOARD.md")
        original = DRYDOCK_BOARD.split("\n")
        self.assertTrue(board.startswith("\n".join(original[:2]) + "\n"))
        self.assertTrue(board.endswith("\n".join(original[10:])))
        for row in ("| 1 | Something found | open |", "| x | y |"):
            self.assertIn(row, board)
        self.assertIn("| m5-ghost | m5-ghost | queued | — | — | — | — | — | Row with no item |", board)
        self.assertEqual(len([ln for ln in board.split("\n") if ln.startswith("| m")]), 7)

    def test_the_adopted_queue_works(self):
        self.ok("adopt", "--apply", *self.STATES)
        self.assertEqual(self.ws("adopt").out, "nothing to adopt\n")
        self.assertEqual(self.ok("board", as_name=None).out, "BOARD.md: up to date\n")
        self.ok("log", "m2-api", "adopted and logging")
        self.assertEqual(self.ws("check", as_name=None).out,
                         "note: 3 queued item(s) have no priority or no size; set them with "
                         "`ws set ID priority=P2 size=M`\nQueue consistent: 7 items, 2 claims\n")
        shown = self.ok("show", "m1-core").out
        self.assertIn("Codex session on M1, started Monday, still going", shown)

    def test_prose_claims_have_no_machine_owner(self):
        self.ok("adopt", "--apply", *self.STATES)
        self.refused("state", "m1-core", "review", code=3, phrase="Codex session on M1")
        self.refused("release", "m1-core", as_name="agent-b", code=3, phrase="--force --reason")
        self.age_claim("m1-core")
        self.age("claims/m1-core")
        self.ok("release", "m1-core", as_name="agent-b")
        self.assertFalse(self.exists("claims/m1-core"))


class OtherBoardShapeTests(AdoptCase):
    def test_board_without_a_table_gets_the_region_appended(self):
        self.write("BOARD.md", "# Notes only\n\nNo table here.\n")
        self.write("items/alpha.md", item_text("alpha"))
        result = self.adopt()
        self.assertEqual(result.code, 0, result.out)
        self.assertIn("no table found", result.out)
        self.ok("adopt", "--apply")
        board = self.read("BOARD.md")
        self.assertTrue(board.startswith("# Notes only\n\nNo table here.\n"))
        self.assertIn("| alpha |", board)
        self.assertEqual(self.ok("board", as_name=None).out, "BOARD.md: up to date\n")

    def test_a_table_without_an_id_column_is_not_replaced(self):
        board = "| Name | Cost |\n|---|---|\n| a | b |\n"
        self.write("BOARD.md", board)
        self.ok("adopt", "--apply")
        self.assertTrue(self.read("BOARD.md").startswith(board))

    def test_an_empty_queue_with_a_table_adopts_every_row(self):
        self.write("BOARD.md", "| id | state | owner |\n|---|---|---|\n| one | queued | agent-a |\n| bad id | done | x |\n| two | done | — |\n")
        dry = self.adopt()
        self.assertEqual(dry.code, 0, dry.out)
        self.assertIn("INVALID               bad id  board row ignored", dry.out)
        self.ok("adopt", "--apply")
        self.assertEqual(self.fm("one", "owner"), "agent-a")
        self.assertEqual(self.fm("two", "state"), "done")
        self.assertEqual(self.fm("two", "owner"), "")
        self.assertEqual(self.fm("one", "title"), "one")

    def test_a_board_with_broken_markers_blocks_adoption(self):
        self.write("BOARD.md", "<!-- ws:board:begin -->\n<!-- ws:board:begin -->\n")
        self.assertEqual(self.adopt().code, 1)
        self.refused("adopt", "--apply", code=3, phrase="blocking")

    def test_a_missing_board_is_nothing_to_adopt(self):
        self.assertEqual(self.ws("adopt", as_name=None).out, "nothing to adopt\n")


TINY_BOARD = """# Board

| id | Workstream | State | Owner | Branch / PR | Depends on | Next step |
|---|---|---|---|---|---|---|
%s
"""


class TinyQueueCase(AdoptCase):
    def tiny(self, rows, **items):
        self.write("BOARD.md", TINY_BOARD % "\n".join(rows))
        for iid, kw in items.items():
            self.add_item(iid, **kw)

    def tree(self):
        return {k: v for k, v in self.snapshot().items() if "adopt-backup" not in k}


class DependsCellTests(TinyQueueCase):
    PROSE = "Mac filesystem deletion access"

    def test_a_prose_cell_is_a_note_and_never_a_dependency(self):
        row = "| alpha | A | queued | — | — | %s | Do the thing. |" % self.PROSE
        self.tiny([row], alpha={})
        result = self.adopt("--prefer", "board")
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertRegex(result.out, r"NOTE\s+alpha\s+board \"Depends on\" cell \"%s\" is prose" % self.PROSE)
        self.assertNotIn("DISAGREE", result.out)
        self.assertIn("blocking: 0", result.out)
        self.ok("adopt", "--prefer", "board", "--apply")
        self.assertEqual(self.fm("alpha", "depends_on"), "[]")
        self.assertNotIn("filesystem", self.item("alpha"))

    def test_a_prose_cell_does_not_fill_a_created_item(self):
        row = "| alpha | A | queued | — | — | %s | Do it |" % self.PROSE
        self.tiny([row])
        self.ok("adopt", "--apply")
        self.assertEqual(self.fm("alpha", "depends_on"), "[]")

    def test_a_cell_of_known_ids_is_matched_without_case_and_written_with_the_real_id(self):
        rows = ["| alpha | A | queued | — | — | — | Do the thing. |",
                "| beta | B | queued | — | — | Alpha | Do the thing. |"]
        self.tiny(rows, alpha={}, beta={})
        result = self.adopt("--prefer", "board")
        self.assertIn('beta  depends: item "" / board "alpha"', result.out)
        self.ok("adopt", "--prefer", "board", "--apply")
        self.assertEqual(self.fm("beta", "depends_on"), "[alpha]")

    def test_one_unknown_word_makes_the_whole_cell_prose(self):
        rows = ["| alpha | A | queued | — | — | — | Do the thing. |",
                "| beta | B | queued | — | — | alpha, nonsense | Do the thing. |"]
        self.tiny(rows, alpha={}, beta={})
        result = self.adopt("--prefer", "board")
        self.assertIn("NOTE", result.out)
        self.assertNotIn("DISAGREE", result.out)
        self.ok("adopt", "--prefer", "board", "--apply")
        self.assertEqual(self.fm("beta", "depends_on"), "[]")


class CaseVariantTests(TinyQueueCase):
    def test_a_board_row_that_differs_in_case_is_matched_to_the_item_not_stubbed_over_it(self):
        self.tiny(["| Alpha | A | queued | — | — | — | Do the thing. |"], alpha={})
        before = self.item("alpha")
        result = self.adopt()
        self.assertRegex(result.out, r"NOTE\s+Alpha\s+board row matched to the item alpha")
        self.assertNotIn("CREATE ITEM", result.out)
        self.ok("adopt", "--apply")
        self.assertEqual(os.listdir(self.path("items")), ["alpha.md"])
        self.assertEqual(self.item("alpha"), before)

    def test_a_row_that_differs_in_case_from_an_archived_item_blocks(self):
        self.write("archive/alpha.md", item_text("alpha", state="done"))
        self.tiny(["| Alpha | A | queued | — | — | — | Do it |"])
        result = self.adopt()
        self.assertEqual(result.code, 1, result.out)
        self.assertIn("collides with the archived item alpha", result.out)
        self.refused("adopt", "--apply", code=3, phrase="--apply refused")
        self.assertFalse(self.exists("items/Alpha.md"))

    def test_two_rows_that_differ_only_in_case_are_one_item(self):
        self.tiny(["| alpha | A | queued | — | — | — | Do it |", "| ALPHA | B | queued | — | — | — | Do it |"])
        self.assertIn("duplicate board row ignored", self.adopt().out)
        self.ok("adopt", "--apply")
        self.assertEqual(os.listdir(self.path("items")), ["alpha.md"])


class ReportTests(TinyQueueCase):
    def test_a_disagreement_stays_on_one_line(self):
        self.tiny(["| alpha | A | queued | — | — | — | Different |"], alpha={"next_step": "Line one\nLine two"})
        out = self.adopt().out
        line = [ln for ln in out.split("\n") if ln.startswith("DISAGREE")]
        self.assertEqual(len(line), 1, out)
        self.assertIn('item "Line one\\nLine two"', line[0])
        self.assertNotIn("\nLine two", out)

    def test_long_values_are_cut(self):
        self.tiny(["| alpha | A | queued | — | — | — | Different |"], alpha={"next_step": "word " * 200})
        line = [ln for ln in self.adopt().out.split("\n") if ln.startswith("DISAGREE")][0]
        self.assertIn("…", line)
        self.assertLess(len(line), 400)

    def test_an_unknown_state_is_blocking_and_names_the_flag(self):
        self.tiny(["| beta | B | queued | — | — | — | Do it |"], alpha={"state": "wibble"})
        result = self.adopt()
        self.assertEqual(result.code, 1, result.out)
        self.assertRegex(result.out, r'UNKNOWN STATE\s+alpha\s+state "wibble" is not a known state; '
                                     r"pass --state alpha=STATE")
        self.refused("adopt", "--apply", code=3, phrase="--apply refused")

    def test_an_unknown_state_next_to_a_row_that_the_item_wins_still_blocks(self):
        self.tiny(["| alpha | A | queued | — | — | — | Do the thing. |"], alpha={"state": "wibble"})
        result = self.adopt("--prefer", "item")
        self.assertIn("pass --state alpha=STATE", result.out)
        self.assertEqual(result.code, 1)

    def test_state_flag_fixes_an_unknown_state(self):
        self.tiny(["| beta | B | queued | — | — | — | Do it |"], alpha={"state": "wibble"})
        self.ok("adopt", "--apply", "--state", "alpha=queued")
        self.assertEqual(self.fm("alpha", "state"), "queued")
        self.assertIn("adopted: state wibble -> queued", self.item("alpha"))

    def test_a_state_from_the_flag_is_labelled_as_the_flag_not_the_board(self):
        self.tiny(["| alpha | A | done | — | — | — | Do the thing. |"], alpha={"state": "released"})
        report = self.adopt("--state", "alpha=done", "--take", "alpha=board")
        self.assertRegex(report.out, r'alpha\s+state: item "released" / --state "done"\s+-> keep --state')
        self.assertNotIn('board "done"', report.out)
        self.assertNotIn("keep board", report.out)
        self.ok("adopt", "--apply", "--state", "alpha=done", "--take", "alpha=board")
        text = self.item("alpha")
        self.assertIn("adopted: state released -> done (--state)", text)
        self.assertNotIn("adopted from board", text)
        self.assertEqual(self.fm("alpha", "state"), "done")

    def test_a_state_from_the_board_is_still_labelled_as_the_board(self):
        self.tiny(["| alpha | A | queued | — | — | — | Do the thing. |"], alpha={"state": "building"})
        report = self.adopt("--take", "alpha=board")
        self.assertRegex(report.out, r'state: item "building" / board "queued"\s+-> keep board')
        self.ok("adopt", "--apply", "--take", "alpha=board")
        self.assertIn("adopted from board: state building -> queued", self.item("alpha"))
        self.assertNotIn("(--state)", self.item("alpha"))


if __name__ == "__main__":
    unittest.main()
