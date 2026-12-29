"""Discovery, identity, init, where, new, set, next, log, ready, list, show, board, archive."""
import difflib
import json
import os
import subprocess
import unittest

import wsfixture
from wsfixture import WsCase, item_text

COMMANDS = ["init", "where", "new", "claim", "heartbeat", "state", "set", "next", "log", "handover",
            "release", "takeover", "status", "ready", "list", "show", "check", "board", "close",
            "archive", "adopt"]


class CliTests(WsCase):
    def test_version(self):
        result = self.ws("--version", queue=False, as_name=None)
        self.assertEqual((result.code, result.out), (0, "ws 1\n"))

    def test_help_lists_every_command(self):
        result = self.ws("--help", queue=False, as_name=None)
        self.assertEqual(result.code, 0)
        for name in COMMANDS:
            self.assertIn(name, result.out)

    def test_every_command_has_help(self):
        for name in COMMANDS:
            with self.subTest(command=name):
                result = self.ws(name, "--help", queue=False, as_name=None)
                self.assertEqual(result.code, 0)
                self.assertIn("usage: ws " + name, result.out)

    def test_missing_command_is_a_usage_error(self):
        self.assertEqual(self.ws(queue=False, as_name=None).code, 2)


class DiscoveryTests(WsCase):
    def make_repo(self):
        self.git("init", "-q", ".")
        self.git("commit", "-q", "--allow-empty", "-m", "start")
        wt = os.path.join(self.tmp, "linked")
        self.git("worktree", "add", "-q", wt, "-b", "side")
        return wt

    def test_flag_env_and_linked_worktree_reach_the_same_queue(self):
        wt = self.make_repo()
        by_flag = self.ok("where", cwd=self.tmp).out
        by_env = self.ok("where", queue=False, cwd=self.tmp, env={"WS_QUEUE": self.q}).out
        by_git = self.ok("where", queue=False, cwd=wt).out
        by_main = self.ok("where", queue=False, cwd=self.root).out
        self.assertEqual({by_flag, by_env, by_git, by_main}, {self.q + "\n"})

    def test_as_before_and_after_the_command(self):
        self.add_item("alpha")
        self.ok("log", "alpha", "one", as_name=None, env={"WS_AGENT": "agent-w"})
        self.assertEqual(self.ws("--as", "agent-b", "log", "alpha", "two", "--queue", self.q,
                                 as_name=None).code, 0)
        self.ok("log", "alpha", "three", "--as", "agent-c", as_name=None)
        log = self.item("alpha")
        for who, text in (("agent-w", "one"), ("agent-b", "two"), ("agent-c", "three")):
            self.assertIn("%s: %s" % (who, text), log)

    def test_queue_not_named_workstreams(self):
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        result = self.ws("where", queue=False, env={"WS_QUEUE": other})
        self.assertEqual(result.code, 2)
        self.assertIn(".workstreams", result.err)

    def test_no_queue(self):
        missing = os.path.join(self.tmp, "none", ".workstreams")
        result = self.ws("list", queue=False, env={"WS_QUEUE": missing})
        self.assertEqual(result.code, 2)
        self.assertIn("run `ws init`", result.err)

    def test_not_in_a_git_repo(self):
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        result = self.ws("where", queue=False, cwd=plain, env={"GIT_CEILING_DIRECTORIES": self.tmp})
        self.assertEqual(result.code, 2)
        self.assertIn("--queue", result.err)

    def test_mutating_command_needs_identity(self):
        self.add_item("alpha")
        self.refused("log", "alpha", "x", as_name=None, code=2, phrase="who are you?")

    def test_invalid_names_are_refused(self):
        self.add_item("alpha")
        for name in ("bad name", ".lead", "a/b", "x" * 65):
            with self.subTest(name=name):
                self.refused("log", "alpha", "x", as_name=name, code=2, phrase="invalid name")

    def test_invalid_ws_json_is_refused_by_every_command(self):
        self.add_item("alpha")
        for body in ("[1]", "not json", '{"ttl_minutes": 0}', '{"ttl_minutes": "5"}',
                     '{"ttl_minutes": true}'):
            self.write("ws.json", body)
            for command in (["list"], ["check"], ["log", "alpha", "x"], ["where"]):
                with self.subTest(body=body, command=command[0]):
                    self.refused(*command, code=2, phrase="ws.json")

    def test_valid_ws_json_is_accepted(self):
        self.write("ws.json", json.dumps({"ttl_minutes": 5, "other": 1}))
        self.ok("list")


class InitTests(WsCase):
    auto_board = False

    def fresh_repo(self, name="fresh"):
        repo = os.path.join(self.tmp, name)
        os.makedirs(repo)
        self.git("init", "-q", ".", cwd=repo)
        return repo

    def test_init_creates_everything_and_is_idempotent(self):
        repo = self.fresh_repo()
        first = self.ok("init", queue=False, as_name=None, cwd=repo)
        queue = os.path.join(repo, ".workstreams")
        for rel in ("items", "claims", "archive", "artifacts", "BOARD.md", "README.md"):
            self.assertTrue(os.path.exists(os.path.join(queue, rel)), rel)
        self.assertIn("exclude", first.out)
        ignored = subprocess.run(["git", "check-ignore", "-q", ".workstreams"], cwd=repo,
                                 env=self.env())
        self.assertEqual(ignored.returncode, 0)
        with open(os.path.join(queue, "BOARD.md")) as handle:
            board = handle.read()
        self.assertTrue(board.startswith("# Board\n\n<!-- ws:board:begin"))
        self.assertIn("<!-- ws:board:end -->", board)
        before = self.tree(queue)
        exclude = os.path.join(repo, ".git", "info", "exclude")
        with open(exclude) as handle:
            excluded = handle.read()
        second = self.ok("init", queue=False, as_name=None, cwd=repo)
        self.assertIn("already initialised", second.out)
        self.assertEqual(before, self.tree(queue))
        with open(exclude) as handle:
            self.assertEqual(excluded, handle.read())
        self.assertEqual(excluded.count("/.workstreams/"), 1)

    def tree(self, base):
        out = {}
        for root, dirs, files in os.walk(base):
            for name in dirs + files:
                full = os.path.join(root, name)
                if os.path.isdir(full):
                    out[full] = None
                else:
                    with open(full, "rb") as handle:
                        out[full] = handle.read()
        return out

    def test_init_from_a_linked_worktree_uses_the_main_checkout(self):
        repo = self.fresh_repo("main")
        self.git("commit", "-q", "--allow-empty", "-m", "start", cwd=repo)
        wt = os.path.join(self.tmp, "wt2")
        self.git("worktree", "add", "-q", wt, "-b", "side", cwd=repo)
        self.ok("init", queue=False, as_name=None, cwd=wt)
        self.assertTrue(os.path.isdir(os.path.join(repo, ".workstreams", "items")))
        self.assertFalse(os.path.exists(os.path.join(wt, ".workstreams")))

    def test_init_outside_git_needs_a_queue(self):
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        result = self.ws("init", queue=False, as_name=None, cwd=plain,
                         env={"GIT_CEILING_DIRECTORIES": self.tmp})
        self.assertEqual(result.code, 2)

    def test_init_with_explicit_queue_outside_git(self):
        target = os.path.join(self.tmp, "plain", ".workstreams")
        result = self.ok("init", "--queue", target, queue=False, as_name=None)
        self.assertNotIn("exclude", result.out)
        self.assertTrue(os.path.isfile(os.path.join(target, "README.md")))

    def test_existing_unmarked_board_is_left_alone(self):
        board = "# Hand board\n\n| a | b |\n|---|---|\n| x | y |\n"
        self.write("BOARD.md", board)
        result = self.ok("init", as_name=None)
        self.assertIn("ws adopt", result.out)
        self.assertEqual(self.read("BOARD.md"), board)

    def test_existing_readme_is_not_rewritten(self):
        self.write("README.md", "mine\n")
        self.ok("init", as_name=None)
        self.assertEqual(self.read("README.md"), "mine\n")


class WhereTests(WsCase):
    def test_where_prints_the_resolved_path(self):
        self.assertEqual(self.ok("where").out, self.q + "\n")

    def test_where_follows_a_symlinked_queue(self):
        link = os.path.join(self.tmp, "viewer", ".workstreams")
        os.makedirs(os.path.dirname(link))
        os.symlink(self.q, link)
        self.assertEqual(self.ok("where", "--queue", link, queue=False).out, self.q + "\n")


class NewTests(WsCase):
    def test_new_writes_the_template_and_board_row(self):
        result = self.ok("new", "alpha", "--title", "Alpha thing", "--plan", "docs/p.md",
                         "--branch", "feat/alpha", "--goal", "Make alpha", "--next", "Start it",
                         "--acceptance", "It works", as_name="agent-a")
        self.assertIn("items/alpha.md: created", result.out)
        lines = self.item("alpha").split("\n")
        self.assertEqual(lines[0], "---")
        self.assertEqual(lines[1:12], ["id: alpha", "title: Alpha thing", "state: queued", "owner:",
                                       "branch: feat/alpha", "worktree:", "pr:", "depends_on: []",
                                       "plan: docs/p.md", "size:", "priority:"])
        self.assertTrue(lines[12].startswith("updated: 20"))
        self.assertEqual(lines[13:], ["---", "## Goal", "Make alpha", "## Next step", "Start it",
                                      "## Acceptance", "It works", "## Log", lines[-2], ""])
        self.assertRegex(lines[-2], r"^- \d{4}-\d\d-\d\d \d\d:\d\d agent-a: created$")
        self.assertIn("| alpha | Alpha thing | queued | — | — | — | feat/alpha | — | Start it |", self.read("BOARD.md"))

    def test_new_with_state_depends_and_message(self):
        self.add_item("alpha")
        self.ok("new", "beta", "--title", "B", "--state", "blocked", "--depends", "alpha", "-m", "why")
        self.assertEqual(self.fm("beta", "state"), "blocked")
        self.assertEqual(self.fm("beta", "depends_on"), "[alpha]")
        self.assertIn("agent-a: created: why", self.item("beta"))

    def test_new_reads_stdin(self):
        self.ok("new", "alpha", "--title", "A", "--goal", "-", input="From stdin\nline two\n")
        self.assertIn("## Goal\nFrom stdin\nline two\n## Next step", self.item("alpha"))

    def test_new_refuses_existing_ids(self):
        self.add_item("alpha")
        self.write("archive/beta.md", item_text("beta"))
        self.refused("new", "alpha", "--title", "x", code=3, phrase="already exists")
        self.refused("new", "beta", "--title", "x", code=3, phrase="already exists")

    def test_new_usage_errors(self):
        self.add_item("alpha")
        self.refused("new", "bad id", "--title", "x", code=2, phrase="invalid item id")
        self.refused("new", "-x", "--title", "x", code=2, phrase="")
        self.refused("new", "beta", "--title", "x", "--depends", "ghost", code=2,
                     phrase="unknown dependency")
        self.refused("new", "beta", "--title", "x", "--depends", "beta", code=2,
                     phrase="cannot depend on itself")
        self.refused("new", "beta", "--title", "x", "--state", "building", code=2, phrase="")
        self.refused("new", "beta", code=2, phrase="--title")


class SetTests(WsCase):
    def test_set_replaces_one_line_and_adds_missing_keys(self):
        self.write("items/alpha.md", "---\nid: alpha\ntitle: A\nstate: queued\n---\n## Log\n")
        self.add_item("beta")
        self.ok("set", "alpha", "branch=feat/a", "pr=#70", "--as", "agent-a")
        lines = self.item("alpha").split("\n")
        self.assertEqual(lines[4:6], ["branch: feat/a", "pr: #70"])
        self.assertTrue(lines[6].startswith("updated: "))
        self.assertEqual(lines[7], "---")
        self.ok("set", "alpha", "branch=feat/b")
        self.assertEqual(self.fm("alpha", "branch"), "feat/b")
        self.assertEqual(self.item("alpha").count("branch:"), 1)

    def test_set_normalises_depends_and_clears(self):
        for iid in ("alpha", "beta", "gamma"):
            self.add_item(iid)
        self.ok("set", "gamma", "depends_on=alpha,beta", "pr=31", "plan=docs/x.md")
        self.assertEqual(self.fm("gamma", "depends_on"), "[alpha, beta]")
        self.ok("set", "gamma", "depends_on=[alpha]")
        self.assertEqual(self.fm("gamma", "depends_on"), "[alpha]")
        self.ok("set", "gamma", "depends_on=", "pr=")
        self.assertEqual(self.fm("gamma", "depends_on"), "[]")
        self.assertEqual(self.fm("gamma", "pr"), "")
        self.assertIn("\npr:\n", self.item("gamma"))

    def test_set_owner_on_an_unclaimed_item(self):
        self.add_item("alpha")
        self.ok("set", "alpha", "owner=agent-b")
        self.assertEqual(self.fm("alpha", "owner"), "agent-b")
        self.assertIn("| agent-b |", self.read("BOARD.md"))

    def test_set_refusals(self):
        self.add_item("alpha")
        self.add_item("beta")
        for key in ("id=x", "state=done", "updated=now"):
            self.refused("set", "alpha", key, code=2, phrase="cannot be changed")
        self.refused("set", "alpha", "depends_on=ghost", code=2, phrase="unknown dependency")
        self.refused("set", "alpha", "depends_on=alpha", code=2, phrase="itself")
        self.refused("set", "alpha", "nonsense", code=2, phrase="KEY=VALUE")
        self.refused("set", "ghost", "pr=1", code=2, phrase="unknown item")

    def test_set_on_a_claimed_item(self):
        self.add_item("alpha")
        self.sync()
        self.ok("claim", "alpha")
        self.refused("set", "alpha", "owner=agent-b", code=3, phrase="ws handover")
        self.refused("set", "alpha", "pr=1", as_name="agent-b", code=3, phrase="held by agent-a")
        self.ok("set", "alpha", "pr=1")


class NextAndLogTests(WsCase):
    def test_next_replaces_the_section(self):
        self.add_item("alpha")
        self.ok("next", "alpha", "New step")
        text = self.item("alpha")
        self.assertIn("## Next step\nNew step\n## Acceptance", text)
        self.assertNotIn("Do the thing.", text)
        self.assertIn("| New step |", self.read("BOARD.md"))
        self.assertNotIn(": next", text.split("## Log")[1])

    def test_next_inserts_before_log_when_missing(self):
        self.write("items/alpha.md", "---\nid: alpha\ntitle: A\nstate: queued\n---\n## Goal\ng\n## Log\n- x\n")
        self.ok("next", "alpha", "Fresh")
        self.assertTrue(self.item("alpha").endswith("## Goal\ng\n## Next step\nFresh\n\n## Log\n- x\n"))

    def test_next_reads_stdin(self):
        self.add_item("alpha")
        self.ok("next", "alpha", "-", input="Line one\nLine two\n")
        self.assertIn("## Next step\nLine one\nLine two\n## Acceptance", self.item("alpha"))

    def test_next_by_non_owner_of_a_claimed_item(self):
        self.add_item("alpha")
        self.sync()
        self.ok("claim", "alpha")
        self.refused("next", "alpha", "x", as_name="agent-b", code=3, phrase="held by agent-a")

    def test_log_appends_after_the_last_line(self):
        self.add_item("alpha")
        self.ok("log", "alpha", "first\nsecond line")
        self.ok("log", "alpha", "third", as_name="agent-b")
        lines = [ln for ln in self.item("alpha").split("\n") if ln.startswith("- ")]
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].endswith("agent-a: first second line"))
        self.assertTrue(lines[2].endswith("agent-b: third"))
        self.assertTrue(self.item("alpha").endswith("agent-b: third\n"))

    def test_log_creates_the_section(self):
        self.write("items/alpha.md", "---\nid: alpha\ntitle: A\nstate: queued\n---\n## Goal\ng\n")
        self.ok("log", "alpha", "hello")
        self.assertRegex(self.item("alpha"), r"## Goal\ng\n\n## Log\n- \S+ \S+ agent-a: hello\n$")

    def test_log_refusals(self):
        self.add_item("alpha")
        self.write("items/broken.md", "no front matter\n")
        self.refused("log", "ghost", "x", code=2, phrase="unknown item")
        self.refused("log", "broken", "x", code=3, phrase="does not parse")
        self.refused("log", "alpha", "  ", code=2, phrase="empty")


class ReadyListShowTests(WsCase):
    def setUp(self):
        WsCase.setUp(self)
        self.add_item("alpha", state="merged", title="Landed")
        self.add_item("beta", depends_on="[alpha]", title="Ready one")
        self.add_item("gamma", state="blocked", title="Blocked one")
        self.add_item("delta", depends_on="[epsilon]", title="Waits")
        self.add_item("epsilon", state="building", owner="agent-a", title="Busy")
        self.add_item("zeta", depends_on="[ghost]", title="Unknown dep")
        self.add_item("eta", state="done", title="Finished", owner="agent-b")
        self.add_item("theta", title="Claimed one")
        self.write("items/iota.md", "not front matter\n")
        self.add_claim("theta")
        self.add_claim("epsilon", kind="ws")

    def test_ready(self):
        self.write("archive/old.md", item_text("old", state="done"))
        self.add_item("kappa", depends_on="[old, alpha]", title="Archived dep")
        out = self.ok("ready").out
        self.assertIn("beta  Ready one", out)
        self.assertIn("kappa  Archived dep", out)
        listed = [ln.split()[0] for ln in out.split("\n") if ln and not ln.startswith("note:")]
        self.assertEqual(listed, ["beta", "kappa"])
        self.assertIn("note: zeta depends on unknown id ghost", out)

    def test_ready_with_nothing(self):
        for name in os.listdir(self.path("items")):
            os.unlink(self.path("items/" + name))
        self.assertEqual(self.ok("ready").out, "nothing ready\n")

    def test_list_default_hides_finished(self):
        out = self.ok("list").out
        self.assertTrue(out.startswith("queue: %s\n" % self.q))
        self.assertNotIn("done", out)
        self.assertIn("iota", out)
        self.assertRegex(out, r"iota\s+invalid")
        self.assertRegex(out, r"theta\s+queued\s+-\s+-\s+-\s+(live|unknown|STALE)")
        self.assertRegex(out, r"alpha\s+merged\s+-\s+-\s+-\s+-\s+-")

    def test_list_filters(self):
        self.assertRegex(self.ok("list", "--all").out, r"eta\s+done")
        only = self.ok("list", "--state", "blocked,merged").out
        self.assertIn("gamma", only)
        self.assertNotIn("beta", only)
        self.assertEqual([ln.split()[0] for ln in self.ok("list", "--owner", "agent-a").out.split("\n")[1:-1]],
                         ["epsilon"])
        self.refused("list", "--state", "nope", code=2, phrase="unknown state")

    def test_show(self):
        self.write("items/epsilon.md", item_text("epsilon", state="building", owner="agent-a",
                                                  depends_on="[alpha, ghost, old]", title="Busy",
                                                  next_step="Wait for CI") + "- 1\n- 2\n- 3\n- 4\n- 5\n- 6\n")
        self.write("archive/old.md", item_text("old", state="done"))
        out = self.ok("show", "epsilon").out
        for expected in ("item: items/epsilon.md", "state: building", "claim: held by agent-a (ws claim",
                         "verdict: ", "reason: ", "depends on alpha: merged", "depends on ghost: unknown",
                         "depends on old: archived", "next step: Wait for CI", "log (last 5):"):
            self.assertIn(expected, out)
        self.assertEqual(out.split("log (last 5):\n")[1].count("\n"), 5)
        self.assertIn("  - 6", out)
        self.assertNotIn("  - 1\n", out)

    def test_show_archived_and_unknown(self):
        self.write("archive/old.md", item_text("old", state="done", title="Gone"))
        self.assertIn("archive/old.md (archived)", self.ok("show", "old").out)
        self.refused("show", "ghost", code=2, phrase="unknown item")

    def test_show_broken_item(self):
        out = self.ok("show", "iota").out
        self.assertIn("invalid: no front matter", out)


class BoardTests(WsCase):
    def test_empty_board(self):
        text = self.read("BOARD.md")
        self.assertTrue(text.startswith("# Board\n\n<!-- ws:board:begin"))
        lines = text.split("\n")
        self.assertEqual(lines[3:5], [wsfixture_header(), "|---|---|---|---|---|---|---|---|---|"])
        self.assertEqual(lines[5], "<!-- ws:board:end -->")

    def test_rows_ordering_cells_and_escaping(self):
        self.add_item("a-queued", title="Q | pipe", pr='"#16"', branch="feat/q")
        self.add_item("b-build", state="building", owner="agent-a", branch="feat/b")
        self.add_item("c-done", state="done")
        self.add_item("d-weird", state="mystery")
        self.write("items/e-bad.md", "---\nid: e-bad\nid: dup\n---\n")
        self.add_item("f-dep", depends_on="[a-queued, b-build]", next_step="First para\nstill first\n\nSecond")
        self.sync()
        rows = [ln for ln in self.read("BOARD.md").split("\n") if ln.startswith("| ") and "---" not in ln][1:]
        self.assertEqual([r.split(" | ")[0][2:] for r in rows],
                         ["b-build", "a-queued", "f-dep", "c-done", "d-weird", "e-bad"])
        self.assertEqual(rows[1], "| a-queued | Q \\| pipe | queued | — | — | — | #16 | — | Do the thing. |")
        self.assertIn("| a-queued, b-build | First para still first |", rows[2])
        self.assertEqual(rows[5], "| e-bad | (front matter does not parse; run ws check) | invalid | — | — | — | — | — | — |")

    def test_long_next_step_is_cut_at_a_word(self):
        words = " ".join("word%03d" % i for i in range(80))
        self.add_item("alpha", next_step=words)
        self.sync()
        cell = [ln for ln in self.read("BOARD.md").split("\n") if ln.startswith("| alpha")][0].split(" | ")[-1]
        cell = cell[:-2]
        self.assertTrue(cell.endswith(" …"))
        body = cell[:-2]
        self.assertLessEqual(len(body), 240)
        self.assertTrue(words.startswith(body))
        self.assertEqual(words[len(body)], " ")

    def test_board_repairs_a_hand_edit_and_prints_the_lost_line(self):
        self.add_item("alpha")
        self.sync()
        text = self.read("BOARD.md")
        edited = text.replace("| queued |", "| building |")
        self.write("BOARD.md", "intro line\n" + edited + "tail notes\n")
        result = self.ok("board", as_name=None)
        self.assertIn("BOARD.md: regenerated (1 rows)", result.out)
        self.assertIn("| building |", result.err)
        self.assertEqual(self.read("BOARD.md"), "intro line\n" + text + "tail notes\n")
        self.assertEqual(self.ok("board", as_name=None).out, "BOARD.md: up to date\n")

    def test_text_outside_the_markers_is_untouched_by_other_commands(self):
        text = self.read("BOARD.md")
        self.write("BOARD.md", "top\r\n  odd  \n" + text + "\nnotes | here  \n")
        self.add_item("alpha")
        self.ok("log", "alpha", "x")
        board = self.read("BOARD.md")
        self.assertTrue(board.startswith("top\r\n  odd  \n# Board"))
        self.assertTrue(board.endswith("<!-- ws:board:end -->\n\nnotes | here  \n"))
        self.assertIn("| alpha |", board)

    def test_missing_board_is_created(self):
        os.unlink(self.path("BOARD.md"))
        self.ok("board", as_name=None)
        self.assertTrue(self.read("BOARD.md").startswith("# Board\n\n<!--"))

    def test_board_guard(self):
        self.add_item("alpha")
        for body, phrase in (("# Board\nno markers\n", "ws adopt"),
                             ("<!-- ws:board:begin -->\n<!-- ws:board:begin -->\n<!-- ws:board:end -->\n",
                              "markers"),
                             ("<!-- ws:board:end -->\n<!-- ws:board:begin -->\n", "markers")):
            self.write("BOARD.md", body)
            with self.subTest(body=body):
                self.refused("board", as_name=None, code=3, phrase=phrase)
                self.refused("log", "alpha", "x", code=3, phrase=phrase)


def wsfixture_header():
    return "| id | Workstream | State | Priority | Size | Owner | Branch / PR | Depends on | Next step |"


class ArchiveTests(WsCase):
    def test_archive_moves_and_drops_the_row(self):
        self.add_item("alpha", state="done")
        self.add_item("beta", state="verified")
        self.add_item("gamma")
        self.sync()
        result = self.ok("archive", "alpha", "beta", as_name="agent-b")
        self.assertIn("items/alpha.md: archived to archive/alpha.md", result.out)
        self.assertFalse(self.exists("items/alpha.md"))
        self.assertIn("agent-b: archived", self.read("archive/alpha.md"))
        board = self.read("BOARD.md")
        self.assertNotIn("| alpha |", board)
        self.assertNotIn("| beta |", board)
        self.assertIn("| gamma |", board)

    def test_archive_refusals_change_nothing(self):
        self.add_item("alpha", state="done")
        self.add_item("beta", state="building")
        self.add_item("gamma", state="done")
        self.add_item("delta", state="done")
        self.add_claim("gamma")
        self.write("archive/delta.md", "old\n")
        self.sync()
        self.refused("archive", "beta", code=3, phrase="only finished items")
        self.refused("archive", "gamma", code=3, phrase="still claimed")
        self.refused("archive", "delta", code=3, phrase="already exists")
        self.refused("archive", "alpha", "beta", code=3, phrase="only finished items")
        self.refused("archive", "alpha", "ghost", code=2, phrase="unknown item")


class BytePreservationTests(WsCase):
    ORIGINAL = ("---\nid: alpha\ntitle: Alpha\nstate: queued\n# a comment line\nowner:   \n"
                "mystery: keep me  \nbranch:\nupdated: 2026-12-01\n---\n"
                "## Goal\nGoal text with trailing spaces   \n## Extra\nextra stuff\n"
                "## Next step\nOld next.\n```\n## inside a fence\n```\n\n"
                "## Log\n- 2026-12-01 old line\n- 2026-12-02 another old line\n\n## Tail\nafter the log\n")

    def changed(self, before, after):
        gone, added = [], []
        for line in difflib.ndiff(before.split("\n"), after.split("\n")):
            if line.startswith("- "):
                gone.append(line[2:])
            elif line.startswith("+ "):
                added.append(line[2:])
        return gone, added

    def test_each_writing_command_changes_only_its_own_lines(self):
        self.write("items/alpha.md", self.ORIGINAL)
        self.add_item("beta")
        self.sync()
        steps = [
            (("set", "alpha", "branch=feat/x", "newkey=1"), {"branch:", "updated: 2026-12-01"}, 1),
            (("next", "alpha", "Brand new"), {"Old next.", "```", "## inside a fence", "updated:"}, 1),
            (("log", "alpha", "hello"), {"updated:"}, 1),
            (("claim", "alpha"), {"owner:   ", "state: queued", "updated:"}, 3),
            (("state", "alpha", "review", "-m", "pr"), {"state: claimed", "updated:"}, 2),
        ]
        for argv, may_lose, added_min in steps:
            before = self.item("alpha")
            self.ok(*argv)
            gone, added = self.changed(before, self.item("alpha"))
            with self.subTest(argv=argv):
                for line in gone:
                    self.assertTrue(any(line.startswith(p) for p in may_lose), "lost %r" % line)
                self.assertGreaterEqual(len(added), added_min)
        final = self.item("alpha")
        for kept in ("# a comment line", "mystery: keep me  ", "Goal text with trailing spaces   ",
                     "## Extra\nextra stuff", "- 2026-12-01 old line", "- 2026-12-02 another old line",
                     "## Tail\nafter the log\n"):
            self.assertIn(kept, final)
        self.assertIn("Brand new\n\n## Log", final)

    def test_a_broken_item_is_never_rewritten(self):
        broken = {"dup": "---\nid: alpha\nstate: queued\nstate: done\n---\nbody\n",
                  "open": "---\nid: alpha\nstate: queued\nbody never closed\n",
                  "bare": "# Just prose\nstate: queued\n",
                  "cr": "---\r\nid: alpha\r\nstate: queued\r\n---\r\n"}
        commands = [("claim", "alpha"), ("state", "alpha", "building"), ("set", "alpha", "pr=1"),
                    ("next", "alpha", "x"), ("log", "alpha", "x"),
                    ("handover", "alpha", "--to", "agent-b"), ("takeover", "alpha"),
                    ("archive", "alpha")]
        for name, body in broken.items():
            self.write("items/alpha.md", body)
            for argv in commands:
                with self.subTest(case=name, command=argv[0]):
                    self.refused(*argv, code=3, phrase="does not parse")
            with self.subTest(case=name, command="release"):
                before = self.snapshot()
                self.assertEqual(self.ws("release", "alpha").code, 0)
                self.assertEqual(before, self.snapshot())


class FenceTests(WsCase):
    HIDING = ("---\nid: alpha\ntitle: Alpha\nstate: queued\nowner:\nbranch:\nworktree:\npr:\n"
              "depends_on: []\nplan:\nupdated: 2026-12-01 10:00\n---\n"
              "## Goal\nGoal text.\n## Next step\n```\nold step\n## Acceptance\nAcceptance text.\n"
              "## Log\n- 2026-12-01 10:00 agent-a: created\n- 2026-12-02 11:00 agent-a: second\n```\n")

    def test_text_with_an_unclosed_fence_is_rejected_everywhere(self):
        self.add_item("alpha", state="building", owner="agent-a")
        self.add_claim("alpha", kind="ws")
        self.sync()
        for fence in ("```", "~~~"):
            bad = "first\n%s\nsecond" % fence
            commands = [("next", "alpha", bad),
                        ("state", "alpha", "review", "--next", bad), ("claim", "alpha", "--next", bad),
                        ("new", "beta", "--title", "t", "--next", bad),
                        ("new", "beta", "--title", "t", "--goal", bad),
                        ("new", "beta", "--title", "t", "--acceptance", bad)]
            for argv in commands:
                with self.subTest(fence=fence, command=argv[0], args=argv[1:]):
                    self.refused(*argv, code=2, phrase="unclosed code fence")

    def test_log_and_message_text_with_a_lone_fence_is_collapsed_not_refused(self):
        self.add_item("alpha", state="building", owner="agent-a")
        self.add_claim("alpha", kind="ws")
        self.sync()
        for fence, name in (("```", "beta"), ("~~~", "gamma")):
            bad = "first\n%s\nsecond" % fence
            self.ok("log", "alpha", bad)
            self.ok("new", name, "--title", "t", "-m", bad)
        self.ok("state", "alpha", "review", "-m", "first\n```\nsecond")
        text = self.item("alpha")
        self.assertIn("agent-a: first ``` second", text)
        self.assertIn("agent-a: first ~~~ second", text)
        self.assertIn("state: review", text)

    def test_one_line_inline_code_is_not_an_opening_fence(self):
        self.add_item("alpha")
        self.sync()
        self.ok("log", "alpha", "```make test``` passed")
        self.assertIn("```make test``` passed", self.item("alpha"))
        self.ok("next", "alpha", "```make```")
        text = self.item("alpha")
        self.assertIn("## Next step\n```make```\n## Acceptance", text)
        self.ok("next", "alpha", "~~~make~~~ then ~~~ more")
        self.assertIn("## Next step\n~~~make~~~ then ~~~ more\n## Acceptance", self.item("alpha"))
        self.ok("next", "alpha", "```make``` first\n```\nreal block\n```")
        self.assertIn("real block", self.item("alpha"))

    def test_an_unclosed_multi_line_fence_after_inline_code_is_still_refused(self):
        self.add_item("alpha")
        self.sync()
        self.refused("next", "alpha", "```make``` first\n```\nnever closed", code=2,
                     phrase="unclosed code fence")
        self.refused("next", "alpha", "```", code=2, phrase="unclosed code fence")

    def test_an_inline_code_line_in_next_step_does_not_hide_later_sections(self):
        self.add_item("alpha")
        self.sync()
        self.ok("next", "alpha", "```make```")
        self.ok("next", "alpha", "Fresh step")
        text = self.item("alpha")
        self.assertIn("## Next step\nFresh step\n## Acceptance\nAcceptance text.", text)
        self.assertIn("## Log", text)

    def test_balanced_fences_and_mixed_fences_are_judged_like_the_parser(self):
        self.add_item("alpha")
        self.sync()
        self.ok("next", "alpha", "run:\n```\nmake\n```\nthen:\n~~~\nmake test\n~~~")
        self.assertIn("make test", self.item("alpha"))
        self.refused("next", "alpha", "```\n~~~", code=2, phrase="unclosed code fence")

    def test_an_old_unclosed_fence_cannot_swallow_acceptance_and_log(self):
        self.add_item("alpha", next_step="```\nold step, never closed")
        self.sync()
        before_log = [ln for ln in self.item("alpha").split("\n") if ln.startswith("- 2026")]
        self.ok("next", "alpha", "Fresh step")
        text = self.item("alpha")
        self.assertIn("## Next step\nFresh step\n", text)
        self.assertIn("## Acceptance\nAcceptance text.", text)
        self.assertIn("## Goal\nGoal text.", text)
        for line in before_log:
            self.assertIn(line, text)
        self.assertNotIn("old step", text)

    def test_a_fence_that_balances_only_at_the_end_cannot_swallow_later_sections(self):
        self.write("items/alpha.md", self.HIDING)
        self.sync()
        self.ok("next", "alpha", "Fresh step")
        text = self.item("alpha")
        self.assertIn("## Next step\nFresh step\n", text)
        self.assertIn("## Acceptance\nAcceptance text.", text)
        self.assertIn("- 2026-12-02 11:00 agent-a: second", text)
        self.assertIn("- 2026-12-01 10:00 agent-a: created", text)

    def test_a_write_that_would_drop_a_log_line_is_refused(self):
        self.add_item("alpha")
        self.sync()
        self.refused("next", "alpha", "x\n## Log\ny", code=3, phrase="drop 1 existing log line")


class BoardDiscardWarningTests(WsCase):
    def test_added_rows_are_not_reported_as_discarded(self):
        self.add_item("alpha")
        self.add_item("beta")
        self.sync()
        board = self.read("BOARD.md").split("\n")
        self.write("BOARD.md", "\n".join(ln for ln in board if not ln.startswith("| beta")))
        result = self.ok("log", "alpha", "x")
        self.assertNotIn("discarding", result.err)
        self.assertIn("| beta |", self.read("BOARD.md"))

    def test_only_the_edited_row_is_reported(self):
        self.add_item("alpha")
        self.add_item("beta")
        self.sync()
        self.write("BOARD.md", self.read("BOARD.md").replace("| beta | Title of beta", "| beta | HAND EDIT"))
        result = self.ok("log", "alpha", "x")
        self.assertIn("discarding", result.err)
        self.assertIn("HAND EDIT", result.err)
        self.assertNotIn("| alpha |", result.err)
        self.assertNotIn("ws:board:begin", result.err)


if __name__ == "__main__":
    unittest.main()
