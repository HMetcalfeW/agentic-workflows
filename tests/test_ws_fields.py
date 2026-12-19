"""The size and priority fields: validation, display, ready order, the check note, board refresh."""
import unittest

from wsfixture import WsCase, item_text

SIZES = "S, M, L, XL"
PRIORITIES = "P1, P2, P3"
OLD_BOARD = (
    "<!-- ws:board:begin - generated from items/ by ws; change items with ws, not this table -->\n"
    "| id | Workstream | State | Owner | Branch / PR | Depends on | Next step |\n"
    "|---|---|---|---|---|---|---|\n"
    "| alpha | Title of alpha | queued | — | — | — | Do the thing. |\n"
    "<!-- ws:board:end -->\n")


class SetTests(WsCase):
    # a value that carries a newline, a colon or a pipe could forge a second field or a board cell
    BAD_SHAPES = {"size": ("s\nx", "s: x", "s|x"), "priority": ("p1\nx", "p1: x", "p1|x")}

    def setUp(self):
        WsCase.setUp(self)
        self.add_item("alpha")

    def test_valid_values_are_stored_upper_case(self):
        for key, given, stored in (("size", "S", "S"), ("size", "m", "M"), ("size", "l", "L"),
                                   ("size", "xl", "XL"), ("size", "Xl", "XL"),
                                   ("priority", "P1", "P1"), ("priority", "p2", "P2"),
                                   ("priority", "p3", "P3")):
            with self.subTest(key=key, given=given):
                self.ok("set", "alpha", "%s=%s" % (key, given))
                self.assertEqual(self.fm("alpha", key), stored)

    def test_both_fields_in_one_command(self):
        result = self.ok("set", "alpha", "size=m", "priority=p1")
        self.assertIn("items/alpha.md: set size, priority", result.out)
        self.assertEqual((self.fm("alpha", "size"), self.fm("alpha", "priority")), ("M", "P1"))

    def test_an_empty_value_clears_one_field_and_only_that_one(self):
        self.ok("set", "alpha", "size=M", "priority=P1")
        self.ok("set", "alpha", "size=")
        self.assertEqual((self.fm("alpha", "size"), self.fm("alpha", "priority")), ("", "P1"))
        self.ok("set", "alpha", "priority=")
        self.assertEqual(self.fm("alpha", "priority"), "")

    def test_values_that_are_not_allowed_are_refused_and_change_nothing(self):
        cases = (("size", "XXL", SIZES), ("size", "big", SIZES), ("size", "0", SIZES),
                 ("size", "SM", SIZES), ("size", "\u017f", "invalid size"),
                 ("priority", "P0", PRIORITIES), ("priority", "P4", PRIORITIES),
                 ("priority", "high", PRIORITIES), ("priority", "1", PRIORITIES),
                 ("priority", "\uff30\uff11", "invalid priority"))
        for key, bad, expect in cases:
            with self.subTest(key=key, bad=bad):
                phrase = "invalid %s %r: use %s" % (key, bad, expect) if bad.isascii() else expect
                self.refused("set", "alpha", "%s=%s" % (key, bad), code=2, phrase=phrase)

    def test_values_with_a_newline_a_colon_or_a_pipe_are_refused(self):
        for key, shapes in self.BAD_SHAPES.items():
            for bad in shapes:
                with self.subTest(key=key, bad=bad):
                    phrase = "must be one line" if "\n" in bad else "invalid %s" % key
                    self.refused("set", "alpha", "%s=%s" % (key, bad), code=2, phrase=phrase)
        self.assertEqual((self.fm("alpha", "size"), self.fm("alpha", "priority")), (None, None))

    def test_a_key_that_differs_only_in_case_is_refused_not_folded(self):
        for key in ("Size", "SIZE", "sIZE", "Priority", "PRIORITY", "pRiOrItY"):
            with self.subTest(key=key):
                self.refused("set", "alpha", "%s=M" % key, code=2,
                             phrase="the key is %s, in lower case, not %s" % (key.lower(), key))
        self.refused("set", "alpha", "size=M", "Priority=P1", code=2,
                     phrase="the key is priority, in lower case, not Priority")
        self.assertNotIn("\nSize:", self.item("alpha"))
        self.assertIsNone(self.fm("alpha", "size"))

    def test_the_lower_case_keys_and_unrelated_keys_are_unaffected(self):
        self.ok("set", "alpha", "size=M", "Colour=red")
        self.assertEqual((self.fm("alpha", "size"), self.fm("alpha", "Colour")), ("M", "red"))

    def test_one_bad_value_refuses_the_whole_command(self):
        self.refused("set", "alpha", "size=M", "priority=P0", code=2, phrase="invalid priority")
        self.refused("set", "alpha", "branch=feat/x", "size=XXL", code=2, phrase="invalid size")
        self.assertIsNone(self.fm("alpha", "size"))
        self.assertEqual(self.fm("alpha", "branch"), "")

    def test_a_good_value_after_a_refusal_is_applied(self):
        self.refused("set", "alpha", "size=XXL", code=2, phrase="invalid size")
        self.ok("set", "alpha", "size=XL")
        self.assertEqual(self.fm("alpha", "size"), "XL")

    def test_other_keys_are_still_free_form(self):
        self.ok("set", "alpha", "colour=red", "pr=#9", "sizes=any thing")
        self.assertEqual((self.fm("alpha", "colour"), self.fm("alpha", "sizes")), ("red", "any thing"))

    def test_the_board_follows_a_change(self):
        self.ok("set", "alpha", "size=m", "priority=p2")
        self.assertIn("| alpha | Title of alpha | queued | P2 | M |", self.read("BOARD.md"))
        self.ok("set", "alpha", "size=", "priority=")
        self.assertIn("| alpha | Title of alpha | queued | — | — |", self.read("BOARD.md"))

    def test_setting_an_old_item_adds_only_the_asked_line_and_leaves_others_alone(self):
        self.add_item("beta")
        beta = self.item("beta")
        self.ok("set", "alpha", "size=S")
        self.assertEqual(self.fm("alpha", "size"), "S")
        self.assertIsNone(self.fm("alpha", "priority"))
        self.assertEqual(self.item("beta"), beta)

    def test_a_refusal_does_not_touch_a_claimed_item(self):
        self.add_item("beta", state="building", owner="agent-a")
        self.add_claim("beta", kind="ws")
        self.refused("set", "beta", "priority=urgent", code=2, phrase="invalid priority")
        self.ok("set", "beta", "priority=p1")
        self.assertEqual(self.fm("beta", "priority"), "P1")


class NewTests(WsCase):
    def test_new_sets_both_fields_next_to_plan(self):
        self.ok("new", "alpha", "--title", "A", "--plan", "docs/p.md", "--size", "s", "--priority", "p2")
        lines = self.item("alpha").split("\n")
        at = lines.index("plan: docs/p.md")
        self.assertEqual(lines[at + 1:at + 3], ["size: S", "priority: P2"])
        self.assertIn("| alpha | A | queued | P2 | S |", self.read("BOARD.md"))

    def test_new_accepts_every_allowed_value_in_either_case(self):
        for i, (size, priority) in enumerate((("S", "P1"), ("m", "p2"), ("L", "P3"), ("xl", "p1"))):
            with self.subTest(size=size, priority=priority):
                iid = "item%d" % i
                self.ok("new", iid, "--title", "T", "--size", size, "--priority", priority)
                self.assertEqual(self.fm(iid, "size"), size.upper())
                self.assertEqual(self.fm(iid, "priority"), priority.upper())

    def test_new_without_the_flags_writes_empty_lines(self):
        self.ok("new", "alpha", "--title", "A")
        lines = self.item("alpha").split("\n")
        self.assertEqual(lines[lines.index("plan:") + 1:lines.index("plan:") + 3], ["size:", "priority:"])
        self.assertIn("| alpha | A | queued | — | — |", self.read("BOARD.md"))

    def test_new_with_one_flag_leaves_the_other_empty(self):
        self.ok("new", "alpha", "--title", "A", "--size", "L")
        self.ok("new", "beta", "--title", "B", "--priority", "P3")
        self.assertEqual((self.fm("alpha", "size"), self.fm("alpha", "priority")), ("L", ""))
        self.assertEqual((self.fm("beta", "size"), self.fm("beta", "priority")), ("", "P3"))

    def test_empty_flag_values_mean_unset(self):
        self.ok("new", "alpha", "--title", "A", "--size", "", "--priority", "")
        self.assertEqual((self.fm("alpha", "size"), self.fm("alpha", "priority")), ("", ""))

    def test_bad_flag_values_are_refused_and_create_nothing(self):
        for flag, bad, key, allowed in (("--size", "XXL", "size", SIZES), ("--size", "huge", "size", SIZES),
                                        ("--priority", "P0", "priority", PRIORITIES),
                                        ("--priority", "high", "priority", PRIORITIES)):
            with self.subTest(flag=flag, bad=bad):
                self.refused("new", "alpha", "--title", "A", flag, bad, code=2,
                             phrase="invalid %s %r: use %s" % (key, bad, allowed))
                self.assertFalse(self.exists("items/alpha.md"))

    def test_flag_values_with_a_newline_a_colon_or_a_pipe_are_refused(self):
        for key, shapes in SetTests.BAD_SHAPES.items():
            for bad in shapes:
                with self.subTest(key=key, bad=bad):
                    self.refused("new", "alpha", "--title", "A", "--" + key, bad, code=2,
                                 phrase="invalid %s" % key)
                    self.assertFalse(self.exists("items/alpha.md"))

    def test_a_good_flag_does_not_save_a_bad_one(self):
        self.refused("new", "alpha", "--title", "A", "--size", "M", "--priority", "P9", code=2,
                     phrase="invalid priority")

    def test_new_and_set_refuse_with_the_same_words(self):
        self.add_item("alpha")
        by_new = self.ws("new", "beta", "--title", "B", "--size", "XXL").err
        by_set = self.ws("set", "alpha", "size=XXL").err
        self.assertEqual(by_new, by_set)
        self.assertIn("use S, M, L, XL", by_new)


class DisplayTests(WsCase):
    def setUp(self):
        WsCase.setUp(self)
        self.add_item("alpha", title="Has both", size="XL", priority="P1")
        self.add_item("beta", title="Has none")
        self.add_item("gamma", title="Has size", size="M")
        self.add_item("delta", title="Has priority", priority="P3")
        self.write("items/eta.md", "not front matter\n")
        self.sync()

    def test_list_has_a_priority_and_a_size_column_after_the_state(self):
        out = self.ok("list").out
        self.assertRegex(out, r"alpha\s+queued\s+P1\s+XL\s+-\s+-\s+-\s")
        self.assertRegex(out, r"beta\s+queued\s+-\s+-\s+-\s+-\s+-\s")
        self.assertRegex(out, r"gamma\s+queued\s+-\s+M\s+-\s")
        self.assertRegex(out, r"delta\s+queued\s+P3\s+-\s+-\s")
        self.assertRegex(out, r"eta\s+invalid\s+-\s+-\s+-\s")

    def test_list_columns_stay_narrow(self):
        row = [ln for ln in self.ok("list").out.split("\n") if ln.startswith("alpha")][0]
        self.assertRegex(row, r"^alpha\s+queued\s+P1  XL  -\s")

    def test_board_has_a_priority_and_a_size_column(self):
        text = self.read("BOARD.md")
        self.assertIn("| id | Workstream | State | Priority | Size | Owner |", text)
        self.assertIn("| alpha | Has both | queued | P1 | XL | — |", text)
        self.assertIn("| beta | Has none | queued | — | — | — |", text)
        self.assertIn("| gamma | Has size | queued | — | M | — |", text)
        self.assertIn("| delta | Has priority | queued | P3 | — | — |", text)
        self.assertIn("| eta | (front matter does not parse; run ws check) | invalid | — | — | — | — | — | — |", text)

    def test_show_prints_both_fields_set(self):
        out = self.ok("show", "alpha").out
        self.assertIn("\nsize: XL\n", out)
        self.assertIn("\npriority: P1\n", out)

    def test_show_prints_both_fields_unset(self):
        self.ok("new", "fresh", "--title", "F")
        for iid in ("fresh", "beta"):
            with self.subTest(item=iid):
                out = self.ok("show", iid).out
                self.assertIn("\nsize:\n", out)
                self.assertIn("\npriority:\n", out)

    def test_show_of_an_archived_item_prints_the_fields(self):
        self.write("archive/old.md", item_text("old", state="done", size="L", priority="P2"))
        out = self.ok("show", "old").out
        self.assertIn("\nsize: L\n", out)
        self.assertIn("\npriority: P2\n", out)

    def test_a_hand_edited_value_that_is_not_allowed_is_shown_as_written(self):
        self.add_item("zeta", priority="high", size="huge")
        self.sync()
        self.assertRegex(self.ok("list").out, r"zeta\s+queued\s+high\s+huge\s")
        self.assertIn("| zeta | Title of zeta | queued | high | huge |", self.read("BOARD.md"))
        self.assertIn("note: not an allowed size or priority: zeta priority 'high', zeta size 'huge'; ",
                      self.ws("check", as_name=None).out)


class ReadyOrderTests(WsCase):
    def ready(self):
        return [ln.split()[0] for ln in self.ok("ready").out.split("\n") if ln and not ln.startswith("note:")]

    def test_priority_first_then_size_then_unset_last(self):
        for iid, fields in (("a-none", {}), ("b-p2-m", {"priority": "P2", "size": "M"}),
                            ("c-p1-l", {"priority": "P1", "size": "L"}),
                            ("d-p1-s", {"priority": "P1", "size": "S"}),
                            ("e-p2", {"priority": "P2"}), ("f-s", {"size": "S"}),
                            ("g-p3-s", {"priority": "P3", "size": "S"}),
                            ("h-p1-xl", {"priority": "P1", "size": "XL"}), ("i-p1", {"priority": "P1"}),
                            ("j-none", {}), ("k-xl", {"size": "XL"}),
                            ("l-p2-s", {"priority": "P2", "size": "S"})):
            self.add_item(iid, **fields)
        self.assertEqual(self.ready(), ["d-p1-s", "c-p1-l", "h-p1-xl", "i-p1", "l-p2-s", "b-p2-m", "e-p2",
                                        "g-p3-s", "f-s", "k-xl", "a-none", "j-none"])

    def test_ties_keep_the_current_order(self):
        for iid in ("zz-tie", "aa-tie", "mm-tie"):
            self.add_item(iid, priority="P2", size="M")
        self.add_item("bb-first", priority="P1")
        self.assertEqual(self.ready(), ["bb-first", "aa-tie", "mm-tie", "zz-tie"])

    def test_items_without_fields_keep_the_order_they_had(self):
        for iid in ("zz", "aa", "mm"):
            self.add_item(iid)
        self.assertEqual(self.ready(), ["aa", "mm", "zz"])

    def test_every_value_sorts_before_the_next(self):
        for iid, size in (("a", "XL"), ("b", "L"), ("c", "M"), ("d", "S")):
            self.add_item(iid, size=size)
        self.assertEqual(self.ready(), ["d", "c", "b", "a"])
        for iid, priority in (("a", "P3"), ("b", "P2"), ("c", "P1")):
            self.add_item("p-" + iid, priority=priority)
        self.assertEqual(self.ready()[:3], ["p-c", "p-b", "p-a"])

    def test_a_priority_never_makes_an_item_ready(self):
        self.add_item("alpha")
        self.add_item("blocked-one", priority="P1", depends_on="[alpha]")
        self.add_item("held", priority="P1")
        self.add_claim("held")
        self.add_item("parked", priority="P1", state="blocked")
        self.add_item("ok-one", priority="P3")
        self.assertEqual(self.ready(), ["ok-one", "alpha"])

    def test_a_value_that_is_not_allowed_sorts_as_unset(self):
        self.add_item("aa-bad", priority="high", size="huge")
        self.add_item("bb-lower", priority="p1")
        self.add_item("cc-good", priority="P3", size="XL")
        self.assertEqual(self.ready(), ["cc-good", "aa-bad", "bb-lower"])

    def test_the_output_format_is_unchanged(self):
        self.add_item("alpha", title="First", priority="P1", size="S")
        self.assertEqual(self.ok("ready").out, "alpha  First\n")

    def test_nothing_ready_is_unchanged(self):
        self.assertEqual(self.ok("ready").out, "nothing ready\n")


class OldItemTests(WsCase):
    """An item written before the fields existed has no size or priority line."""

    def setUp(self):
        WsCase.setUp(self)
        self.add_item("old", title="Old one")
        self.add_item("other")
        self.sync()
        self.old = self.item("old")

    def test_old_item_is_unset_everywhere(self):
        self.assertIsNone(self.fm("old", "size"))
        self.assertRegex(self.ok("list").out, r"old\s+queued\s+-\s+-\s+-\s")
        self.assertIn("\nsize:\n", self.ok("show", "old").out)
        self.assertEqual(self.ok("ready").out, "old  Old one\nother  Title of other\n")
        self.assertIn("| old | Old one | queued | — | — | — |", self.read("BOARD.md"))
        self.assertEqual(self.item("old"), self.old)

    def test_old_item_sorts_after_one_with_a_priority(self):
        self.add_item("new-one", priority="P3")
        self.assertEqual([ln.split()[0] for ln in self.ok("ready").out.split("\n") if ln],
                         ["new-one", "old", "other"])

    def test_commands_that_are_not_about_the_fields_do_not_add_the_lines(self):
        self.ok("claim", "old")
        self.ok("state", "old", "building", "-m", "x")
        self.ok("log", "old", "a note")
        self.ok("next", "old", "later")
        self.ok("set", "old", "branch=feat/old")
        self.ok("heartbeat")
        self.ok("board", as_name=None)
        self.assertIsNone(self.fm("old", "size"))
        self.assertIsNone(self.fm("old", "priority"))

    def test_other_items_are_never_rewritten_to_add_the_lines(self):
        before = self.item("other")
        self.ok("new", "fresh", "--title", "F", "--size", "S")
        self.ok("set", "old", "size=M")
        self.ok("log", "old", "x")
        self.assertEqual(self.item("other"), before)

    def test_old_item_can_be_given_the_fields_and_cleared_again(self):
        self.ok("set", "old", "priority=p1", "size=xl")
        self.assertEqual((self.fm("old", "priority"), self.fm("old", "size")), ("P1", "XL"))
        self.ok("set", "old", "priority=", "size=")
        self.assertEqual((self.fm("old", "priority"), self.fm("old", "size")), ("", ""))

    def test_old_item_finishes_and_archives(self):
        self.ok("claim", "old")
        self.ok("state", "old", "done")
        self.ok("archive", "old")
        self.assertTrue(self.exists("archive/old.md"))
        self.assertIn("\nsize:\n", self.ok("show", "old").out)


class CheckNoteTests(WsCase):
    def check(self, code):
        result = self.ws("check", as_name=None)
        self.assertEqual(result.code, code, result.out + result.err)
        return result.out

    def test_note_names_the_count_and_the_command(self):
        self.add_item("alpha")
        self.add_item("beta", size="M")
        self.add_item("gamma", priority="P1")
        self.add_item("delta", size="S", priority="P2")
        self.sync()
        out = self.check(0)
        self.assertIn("note: 3 queued item(s) have no priority or no size; set them with "
                      "`ws set ID priority=P2 size=M`", out)
        self.assertTrue(out.endswith("Queue consistent: 4 items, 0 claims\n"))

    def test_note_is_gone_when_every_queued_item_has_both(self):
        self.add_item("alpha", size="S", priority="P1")
        self.add_item("beta", size="XL", priority="P3")
        self.sync()
        self.assertEqual(self.check(0), "Queue consistent: 2 items, 0 claims\n")

    def test_note_goes_when_the_fields_are_set(self):
        self.add_item("alpha")
        self.sync()
        self.assertIn("note: 1 queued item(s)", self.check(0))
        self.ok("set", "alpha", "size=M", "priority=P2")
        self.assertEqual(self.check(0), "Queue consistent: 1 items, 0 claims\n")

    def test_only_queued_items_are_counted(self):
        self.add_item("alpha", state="building", owner="agent-a")
        self.add_claim("alpha", kind="ws")
        self.add_item("beta", state="blocked")
        self.add_item("gamma", state="merged")
        self.sync()
        self.assertEqual(self.check(0), "Queue consistent: 3 items, 1 claims\n")

    def test_an_item_that_does_not_parse_is_not_counted(self):
        self.write("items/alpha.md", "---\nid: alpha\nid: beta\n---\n")
        self.sync()
        self.assertNotIn("queued item(s)", self.check(1))

    def test_a_value_that_is_not_allowed_is_not_called_missing(self):
        self.add_item("alpha", size="S", priority="high")
        self.add_item("beta", size="huge", priority="P1")
        self.sync()
        out = self.check(0)
        self.assertNotIn("queued item(s)", out)
        self.assertNotIn("no priority", out)

    def test_a_value_that_is_not_allowed_gets_its_own_note_with_the_fix(self):
        self.add_item("alpha", size="S", priority="high")
        self.add_item("beta", size="huge", priority="P1")
        self.add_item("gamma", size="M", priority="p2")
        self.add_item("delta", size="XL", priority="P3")
        self.sync()
        self.assertEqual(self.check(0),
                         "note: not an allowed size or priority: alpha priority 'high', beta size 'huge', "
                         "gamma priority 'p2'; fix with `ws set ID priority=P2 size=M` "
                         "(sizes S, M, L, XL; priorities P1, P2, P3)\n"
                         "Queue consistent: 4 items, 0 claims\n")

    def test_the_two_notes_are_separate_and_each_counts_only_its_own_items(self):
        self.add_item("alpha", priority="high")
        self.add_item("beta", size="S")
        self.add_item("gamma", size="S", priority="P1")
        self.sync()
        out = self.check(0)
        self.assertIn("note: 2 queued item(s) have no priority or no size; set them with", out)
        self.assertIn("note: not an allowed size or priority: alpha priority 'high'; fix with", out)
        self.assertNotIn("beta priority", out)

    def test_a_value_that_is_not_allowed_is_named_on_any_parsed_item(self):
        self.add_item("alpha", state="building", owner="agent-a", size="huge", priority="P1")
        self.add_claim("alpha", kind="ws")
        self.add_item("beta", state="done", priority="P0", size="S")
        self.sync()
        out = self.check(0)
        self.assertIn("alpha size 'huge', beta priority 'P0'", out)

    def test_the_not_allowed_note_goes_when_the_value_is_fixed_or_cleared(self):
        self.add_item("alpha", size="S", priority="high")
        self.sync()
        self.assertIn("not an allowed size or priority", self.check(0))
        self.ok("set", "alpha", "priority=")
        out = self.check(0)
        self.assertNotIn("not an allowed", out)
        self.assertIn("note: 1 queued item(s) have no priority or no size", out)
        self.ok("set", "alpha", "priority=p1")
        self.assertEqual(self.check(0), "Queue consistent: 1 items, 0 claims\n")

    def test_the_not_allowed_note_does_not_change_the_exit_status(self):
        self.add_item("alpha", size="S", priority="high")
        self.sync()
        self.assertIn("not an allowed size or priority", self.check(0))
        self.add_item("beta", state="wibble")
        self.sync()
        out = self.check(1)
        self.assertIn("not an allowed size or priority", out)
        self.assertIn("1 problem(s) found", out)

    def test_the_note_does_not_change_the_exit_status(self):
        self.add_item("alpha")
        self.sync()
        self.assertIn("note: 1 queued item(s)", self.check(0))
        self.add_item("beta", state="wibble")
        self.sync()
        with_note = self.check(1)
        self.assertIn("note: 1 queued item(s)", with_note)
        self.assertIn("1 problem(s) found", with_note)
        self.ok("set", "alpha", "size=M", "priority=P1")
        without_note = self.check(1)
        self.assertNotIn("queued item(s)", without_note)
        self.assertIn("1 problem(s) found", without_note)

    def test_check_still_never_writes(self):
        self.add_item("alpha")
        self.sync()
        before = self.snapshot()
        self.check(0)
        self.assertEqual(before, self.snapshot())


class BoardRefreshTests(WsCase):
    """A board written before the columns existed is regenerated by the next write."""

    def setUp(self):
        WsCase.setUp(self)
        self.add_item("alpha")
        self.write("BOARD.md", "intro\n" + OLD_BOARD + "tail notes\n")

    def test_check_notes_the_older_columns_and_does_not_fail(self):
        before = self.snapshot()
        result = self.ws("check", as_name=None)
        self.assertEqual(result.code, 0, result.out + result.err)
        self.assertIn("note: BOARD.md has the older columns", result.out)
        self.assertNotIn("hand-edited or stale", result.out)
        self.assertEqual(before, self.snapshot())

    def test_the_older_columns_ignore_the_new_fields_so_they_are_not_stale(self):
        self.ok("set", "alpha", "size=L")
        self.write("BOARD.md", "intro\n" + OLD_BOARD + "tail notes\n")
        self.assertIn("note: BOARD.md has the older columns", self.check_out(0))

    def test_any_write_regenerates_it_without_a_discard_warning(self):
        result = self.ok("log", "alpha", "x")
        self.assertNotIn("discarding", result.err)
        self.assertEqual(result.err, "")
        board = self.read("BOARD.md")
        self.assertTrue(board.startswith("intro\n"))
        self.assertTrue(board.endswith("<!-- ws:board:end -->\ntail notes\n"))
        self.assertIn("| id | Workstream | State | Priority | Size | Owner |", board)
        self.assertIn("| alpha | Title of alpha | queued | — | — | — | — | — | Do the thing. |", board)
        self.assertEqual(self.check_out(0),
                         "note: 1 queued item(s) have no priority or no size; set them with "
                         "`ws set ID priority=P2 size=M`\nQueue consistent: 1 items, 0 claims\n")

    def test_ws_board_regenerates_it(self):
        result = self.ok("board", as_name=None)
        self.assertIn("BOARD.md: regenerated (1 rows)", result.out)
        self.assertEqual(result.err, "")
        self.assertEqual(self.ok("board", as_name=None).out, "BOARD.md: up to date\n")

    def test_a_hand_edit_in_an_older_board_is_still_reported(self):
        self.write("BOARD.md", OLD_BOARD.replace("| queued |", "| building |"))
        self.assertIn("hand-edited or stale", self.check_out(1))
        result = self.ok("log", "alpha", "x")
        self.assertIn("discarding these lines", result.err)
        self.assertIn("| building |", result.err)
        self.assertNotIn("| id | Workstream", result.err)
        self.assertIn("| queued | — | — |", self.read("BOARD.md"))

    def test_a_stale_older_board_is_a_problem_not_a_note(self):
        self.add_item("beta")
        out = self.check_out(1)
        self.assertIn("BOARD.md: hand-edited or stale; run `ws board`", out)
        self.assertNotIn("older columns", out)

    def check_out(self, code):
        result = self.ws("check", as_name=None)
        self.assertEqual(result.code, code, result.out + result.err)
        return result.out


if __name__ == "__main__":
    unittest.main()
