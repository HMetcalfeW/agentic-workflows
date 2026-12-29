"""ws status: the sections, PR matching, what is left, the limits and every way gh or git can fail."""
import datetime
import fcntl
import json
import os
import shutil
import unittest
from unittest import mock

from wsfixture import PS_DEFAULT, WsCase, item_text, load_ws

NEEDS = "Needs a person"
RUNNING = "Running"
OPEN = "Open PRs"
NOT_CLOSED = "Merged or finished, not closed"
READY = "Next ready"
HEADINGS = (NEEDS, RUNNING, OPEN, NOT_CLOSED, READY)
TOP_KEYS = {"v", "queue", "prs", "git", "needs_person", "running", "open_prs", "not_closed",
            "unnamed_merged", "next_ready", "counts"}
ITEM_KEYS = {"id", "title", "state", "priority", "size", "owner", "updated", "next", "branch",
             "worktree", "pr", "claim"}
OID = "a" * 40
CLOSE_HINT = "  see what a close would do: ws close ID --as NAME"
SESSION = (200, "Tue Dec 8 12:28:32 2026", "claude")
DEAD = (999, "Tue Dec 8 12:00:00 2026", "codex")


def url(number, repo="example/repo"):
    return "https://github.com/%s/pull/%d" % (repo, number)


def pull(number, state="OPEN", head="", oid=OID, draft=False, title=None, base="main"):
    return {"number": number, "state": state, "isDraft": draft, "headRefName": head,
            "headRefOid": oid, "baseRefName": base, "url": url(number),
            "title": "PR title %d" % number if title is None else title}


def sections(text):
    """{heading name: (heading line, rows without their indent)}."""
    found, rows = {}, None
    for line in text.split("\n"):
        name = next((h for h in HEADINGS if line.startswith((h + " (", h + ":"))), None)
        if name:
            rows = []
            found[name] = (line, rows)
        elif line.startswith("  ") and rows is not None and line != CLOSE_HINT:
            rows.append(line.strip())
        else:
            rows = None
    return found


def row_of(rows, first):
    matches = [r for r in rows if r.split()[0] == first]
    assert len(matches) == 1, "%r in %r" % (first, rows)
    return matches[0]


def by_id(rows):
    return {r["id"]: r for r in rows}


class StatusCase(WsCase):
    repo = True

    def setUp(self):
        WsCase.setUp(self)
        self.use_gh([])
        if self.repo:
            self.init_repo()

    def status(self, *args, **kw):
        """Runs ws status and checks that the queue is as it was."""
        before = self.snapshot()
        result = self.ws("status", *args, **kw)
        self.assertEqual(before, self.snapshot(), "ws status changed the queue")
        return result

    def text(self, *args, **kw):
        result = self.status(*args, **kw)
        self.assertEqual(result.code, 0, result.err)
        return result.out

    def doc(self, *args, **kw):
        return json.loads(self.text("--json", *args, **kw))

    def both(self, **kw):
        return sections(self.text(**kw)), self.doc(**kw)

    def ws_claim(self, iid, owner="agent-a", session=SESSION, tool="claude", ago_minutes=0,
                 stale=False):
        self.add_claim(iid, owner, kind="ws", session=session, tool=tool)
        when = datetime.datetime.now().astimezone() - datetime.timedelta(minutes=ago_minutes)
        doc = {"v": 1, "owner": owner, "tool": tool,
               "claimed_at": when.isoformat(timespec="seconds"),
               "session": {"pid": session[0], "start": session[1], "name": session[2]}}
        self.write("claims/%s/session.json" % iid, json.dumps(doc) + "\n")
        if stale:
            self.age_claim(iid)


class SectionTests(StatusCase):
    def test_empty_queue_prints_the_five_headings_with_zero(self):
        out = self.text()
        for name in HEADINGS:
            self.assertIn("\n%s (0)\n" % name, out)
        self.assertNotIn("also merged", out)
        self.assertNotIn("ws check", out)
        doc = self.doc()
        for key in ("needs_person", "running", "open_prs", "not_closed", "next_ready"):
            self.assertEqual(doc[key], [], key)
        self.assertEqual(doc["unnamed_merged"], {"worktrees": [], "branches": [], "unreadable": []})
        self.assertEqual(doc["counts"], {"items": 0, "queued": 0, "ready": 0, "invalid": 0})

    def make_one_of_each(self):
        self.add_item("blocked1", state="blocked", next_step="Owner picks\nthe list.\n\nLater.")
        self.add_item("staged1", state="staged", next_step="")
        self.add_item("stalled1", state="building")
        self.ws_claim("stalled1", session=DEAD, stale=True)
        self.add_item("orphan1", state="review")
        self.add_item("running1", state="ci")
        self.ws_claim("running1")
        for state in ("merged", "installed", "verified", "done"):
            self.add_item(state + "1", state=state)
        self.add_item("ready1")
        self.add_item("waiting1", depends_on="[blocked1]")
        self.add_item("held1")
        self.ws_claim("held1")
        self.write("items/nofm.md", "just prose\n")
        self.add_item("odd1", state="paused")

    def test_every_item_lands_in_its_section_and_nowhere_else(self):
        self.make_one_of_each()
        want = {NEEDS: {"blocked1", "staged1", "stalled1", "orphan1"}, RUNNING: {"running1"},
                NOT_CLOSED: {"merged1", "installed1", "verified1", "done1"}, READY: {"ready1"},
                OPEN: set()}
        text, doc = self.both()
        got = {name: {r.split()[0] for r in rows} for name, (_, rows) in text.items()}
        self.assertEqual(got, want)
        keys = {NEEDS: "needs_person", RUNNING: "running", NOT_CLOSED: "not_closed",
                READY: "next_ready"}
        for name, key in keys.items():
            self.assertEqual(sorted(r["id"] for r in doc[key]), sorted(want[name]), key)
        self.assertEqual(doc["counts"], {"items": 14, "queued": 3, "ready": 1, "invalid": 2})
        self.assertEqual(text[READY][0], "Next ready (1 of 3 queued)")
        self.assertIn("\n2 item(s) do not parse or have an unknown state: ws check\n", self.text())

    def test_why_a_person_is_needed(self):
        self.make_one_of_each()
        text, doc = self.both()
        rows, data = text[NEEDS][1], by_id(doc["needs_person"])
        want = {"blocked1": ("blocked", "Owner picks the list."),
                "staged1": ("staged", "Title of staged1"),
                "stalled1": ("stalled", "building, claim STALE (idle 3h00m): ws takeover stalled1"),
                "orphan1": ("stalled", "review, no claim")}
        for iid, (reason, why) in want.items():
            with self.subTest(item=iid):
                self.assertEqual((data[iid]["reason"], data[iid]["why"]), (reason, why))
                self.assertEqual(row_of(rows, iid).split()[1], reason)
                self.assertTrue(row_of(rows, iid).endswith(why), row_of(rows, iid))
        self.assertEqual(data["stalled1"]["claim"]["verdict"], "STALE")
        self.assertIsNone(data["orphan1"]["claim"])

    def test_needs_a_person_is_sorted_by_priority_then_reason(self):
        self.add_item("a-late", state="blocked", priority="P3")
        self.add_item("b-stalled", state="building", priority="P1")
        self.add_item("c-staged", state="staged", priority="P1")
        self.add_item("d-blocked", state="blocked", priority="P1")
        want = ["d-blocked", "c-staged", "b-stalled", "a-late"]
        text, doc = self.both()
        self.assertEqual([r.split()[0] for r in text[NEEDS][1]], want)
        self.assertEqual([r["id"] for r in doc["needs_person"]], want)

    def test_running_shows_holder_tool_held_and_idle(self):
        self.add_item("alpha", state="building")
        self.ws_claim("alpha", "codex-b", tool="codex", ago_minutes=192)
        text, doc = self.both()
        row = row_of(text[RUNNING][1], "alpha")
        for part in ("building", "codex-b (codex)", "live", "held 3h12m", "idle <1m"):
            self.assertIn(part, row)
        claim = doc["running"][0]["claim"]
        self.assertEqual((claim["holder"], claim["tool"], claim["verdict"]),
                         ("codex-b", "codex", "LIVE"))
        self.assertAlmostEqual(claim["held_seconds"], 192 * 60, delta=90)
        self.assertLess(claim["idle_seconds"], 60)

    def test_hand_made_claim_shows_its_own_since_text(self):
        self.add_item("alpha", state="building")
        self.add_claim("alpha", "hand-b", kind="txt", tool="codex")
        text, doc = self.both()
        row = row_of(text[RUNNING][1], "alpha")
        self.assertIn("since 2026-12-01 10:00 EST", row)
        self.assertNotIn("held", row)
        self.assertIsNone(doc["running"][0]["claim"]["held_seconds"])

    def test_claim_that_cannot_be_judged_counts_as_running(self):
        self.add_item("alpha", state="building")
        self.ws_claim("alpha", stale=True)
        self.use_ps(None)
        text, doc = self.both()
        self.assertIn("unknown", row_of(text[RUNNING][1], "alpha").split())
        self.assertEqual(doc["running"][0]["claim"]["verdict"], "UNKNOWN")
        self.assertEqual(doc["needs_person"], [])
        self.use_ps(PS_DEFAULT)

    def test_a_claim_that_cannot_be_read_is_not_taken_for_no_claim(self):
        self.add_item("free")
        self.add_item("held", priority="P1")
        self.add_item("busy", state="building")
        self.add_item("over", state="done")
        self.write("claims/held", "x")
        for name in ("busy", "over"):
            os.symlink(self.tmp, self.path("claims/" + name))
        text, doc = self.both()
        for iid, state in (("held", "queued"), ("busy", "building")):
            row = row_of(text[NEEDS][1], iid)
            self.assertEqual(row.split()[1], "stalled")
            self.assertIn("%s, claim cannot be read: ws check" % state, row)
        self.assertEqual([r["id"] for r in doc["next_ready"]], ["free"])
        self.assertEqual(doc["counts"]["ready"], 1)
        self.assertEqual(self.ok("ready").out, "free  Title of free\n")
        rows = by_id(doc["needs_person"] + doc["not_closed"])
        self.assertEqual({i: r["claim"]["verdict"] for i, r in rows.items()},
                         dict.fromkeys(("held", "busy", "over"), "UNREADABLE"))
        self.assertIn("\n3 claim(s) cannot be read: busy, held, over: ws check\n", self.text())

    def test_next_ready_keeps_the_ws_ready_order(self):
        self.add_item("c-plain")
        self.add_item("b-small", priority="P2", size="S")
        self.add_item("a-large", priority="P2", size="L")
        self.add_item("d-first", priority="P1")
        self.add_item("e-waits", priority="P1", depends_on="[c-plain]")
        self.add_item("f-held", priority="P1")
        self.ws_claim("f-held")
        order = [ln.split()[0] for ln in self.ok("ready").out.split("\n") if ln]
        self.assertEqual(order, ["d-first", "b-small", "a-large", "c-plain"])
        text, doc = self.both()
        self.assertEqual([r.split()[0] for r in text[READY][1]], order)
        self.assertEqual([r["id"] for r in doc["next_ready"]], order)
        self.assertEqual(row_of(text[READY][1], "b-small").split()[1:3], ["P2", "S"])
        self.assertEqual(row_of(text[READY][1], "c-plain").split()[1:3], ["-", "-"])


class PrTests(StatusCase):
    def test_open_prs_are_matched_by_url_number_and_branch(self):
        self.add_item("by-url", pr=url(11))
        self.add_item("by-hash", pr="#12")
        self.add_item("by-number", pr="13")
        self.add_item("by-branch", branch="feat/four")
        self.add_item("same-branch", branch="feat/one")
        self.add_item("other-repo", pr=url(15, "example/other"))
        self.use_gh([pull(11, head="feat/one"), pull(12, draft=True, head="feat/two"),
                     pull(13, head="feat/three"), pull(14, head="feat/four"),
                     pull(15, head="feat/five"), pull(16, "MERGED", head="feat/six")])
        want = {11: (["by-url"], "open"), 12: (["by-hash"], "draft"), 13: (["by-number"], "open"),
                14: (["by-branch"], "open"), 15: ([], "open")}
        text, doc = self.both()
        self.assertEqual(text[OPEN][0], "Open PRs (5)")
        self.assertEqual([r.split()[0] for r in text[OPEN][1]],
                         ["#15", "#14", "#13", "#12", "#11"])
        self.assertEqual([p["number"] for p in doc["open_prs"]], [15, 14, 13, 12, 11])
        for entry in doc["open_prs"]:
            with self.subTest(pr=entry["number"]):
                items, kind = want[entry["number"]]
                self.assertEqual((entry["items"], entry["draft"]), (items, kind == "draft"))
                self.assertEqual(entry["url"], url(entry["number"]))
                cells = row_of(text[OPEN][1], "#%d" % entry["number"]).split()
                self.assertEqual(cells[1:4], [kind, entry["head"], (items or ["-"])[0]])
                self.assertEqual(" ".join(cells[4:]), entry["title"])
        ready = by_id(doc["next_ready"])
        self.assertEqual(ready["other-repo"]["pr"]["state"], "unknown")
        self.assertEqual(ready["by-hash"]["pr"], {"ref": "#12", "number": 12, "state": "draft"})
        self.assertIsNone(ready["by-branch"]["pr"])

    def test_header_counts_open_prs(self):
        self.use_gh([pull(1), pull(2, draft=True), pull(3, "CLOSED")])
        self.assertIn("\nPRs: 2 open, from the newest 200 (gh)\n", self.text())
        self.assertEqual(self.doc()["prs"], {"known": True, "reason": "", "limit": 200})

    def test_an_item_behind_its_pr_shows_the_pr_state(self):
        for number, state in ((21, "building"), (22, "blocked"), (23, "done"), (24, "done")):
            self.add_item("item%d" % number, state=state, pr="#%d" % number)
        self.ws_claim("item21")
        self.use_gh([pull(21, "MERGED"), pull(22, "CLOSED"), pull(23)])
        text, doc = self.both()
        self.assertTrue(row_of(text[RUNNING][1], "item21").endswith("PR #21 merged"))
        self.assertTrue(row_of(text[NEEDS][1], "item22").endswith("PR #22 closed"))
        self.assertIn("PR #23 open", row_of(text[NOT_CLOSED][1], "item23"))
        self.assertIn("PR #24 unknown", row_of(text[NOT_CLOSED][1], "item24"))
        self.assertEqual(doc["running"][0]["pr"]["state"], "merged")
        self.assertEqual(doc["needs_person"][0]["pr"]["state"], "closed")
        self.assertEqual({r["id"]: r["pr"]["state"] for r in doc["not_closed"]},
                         {"item23": "open", "item24": "unknown"})

    def test_a_pr_field_that_is_not_one_reference_reads_unknown(self):
        self.add_item("two", state="done", pr="#147, #148", branch="feat/two")
        self.add_item("prose", state="done", pr="see the board")
        self.add_item("none", state="done")
        self.use_gh([pull(147, head="feat/two")])
        text, doc = self.both()
        self.assertIn("PR #147, #148 unknown", row_of(text[NOT_CLOSED][1], "two"))
        self.assertIn("PR see the board unknown", row_of(text[NOT_CLOSED][1], "prose"))
        self.assertIn("no PR recorded", row_of(text[NOT_CLOSED][1], "none"))
        data = by_id(doc["not_closed"])
        self.assertEqual(data["two"]["pr"],
                         {"ref": "#147, #148", "number": None, "state": "unknown"})
        self.assertIsNone(data["none"]["pr"])
        self.assertEqual(doc["open_prs"][0]["items"], ["two"])

    def test_one_gh_call_and_it_is_pr_list_in_the_main_checkout(self):
        for number in range(1, 6):
            self.add_item("item%d" % number, state="done", pr="#%d" % number)
        linked = self.add_real_worktree("linked", "side")
        self.text(queue=False, cwd=linked)
        self.assertEqual(self.gh_calls(), [
            "pr list --state all --limit 200 --json "
            "number,title,state,isDraft,headRefName,headRefOid,baseRefName,url"])
        with open(self.gh_log + ".cwd") as handle:
            self.assertEqual(handle.read().splitlines(), [self.root])


class GitTests(StatusCase):
    def test_left_shows_the_worktree_and_branch_that_remain(self):
        both = self.add_real_worktree("wt-both", "feat/both")
        self.git("branch", "feat/only-branch")
        self.add_item("both", state="done", worktree=both, branch="feat/both")
        self.add_item("relative", state="done", worktree="../wt-both", branch="feat/both")
        self.add_item("only-branch", state="merged", branch="feat/only-branch",
                      worktree=os.path.join(self.tmp, "gone"))
        self.add_item("only-tree", state="done", worktree=both, branch="feat/deleted")
        self.add_item("nothing", state="verified", branch="feat/deleted")
        self.add_item("no-branch", state="done")
        self.add_item("as-ref", state="done", branch="refs/heads/feat/both")
        self.add_item("other-case", state="done", branch="Feat/Both")
        want = {"both": ("left: worktree, branch", True, True),
                "relative": ("left: worktree, branch", True, True),
                "only-branch": ("left: branch", False, True),
                "only-tree": ("left: worktree", True, False),
                "nothing": ("left: nothing", False, False),
                "no-branch": ("left: nothing", False, False),
                "as-ref": ("left: branch", False, True),
                "other-case": ("left: branch", False, True)}
        text, doc = self.both()
        data = by_id(doc["not_closed"])
        for iid, (shown, tree, branch) in want.items():
            with self.subTest(item=iid):
                self.assertTrue(row_of(text[NOT_CLOSED][1], iid).endswith(shown))
                self.assertEqual(data[iid]["left"], {"worktree": tree, "branch": branch})
        self.assertIn("\ngit: 2 worktrees, 3 local branches\n", self.text())
        self.assertEqual(doc["git"], {"known": True, "reason": ""})

    def make_merged_leftovers(self):
        """Unnamed: feat/gone (worktree and branch) and feat/loose (branch). The rest are not."""
        gone = self.add_real_worktree("wt-gone", "feat/gone")
        named_tree = self.add_real_worktree("wt-named", "feat/named-tree")
        self.add_real_worktree("wt-named-branch", "feat/named-branch")
        for name in ("feat/loose", "feat/moved", "feat/open", "feat/other-name"):
            self.git("branch", name)
        head = self.git("rev-parse", "HEAD")
        self.add_item("by-tree", state="done", worktree=named_tree)
        self.add_item("by-branch", state="queued", branch="feat/named-branch")
        merged = [pull(n, "MERGED", head=name, oid=head) for n, name in (
            (31, "feat/gone"), (32, "feat/loose"), (34, "feat/named-branch"))]
        self.use_gh(merged + [pull(33, "MERGED", head="feat/moved", oid="b" * 40),
                              pull(35, head="feat/open", oid=head),
                              pull(36, "MERGED", head="feat/never-local", oid=head)])
        return gone

    def test_merged_worktrees_and_branches_no_item_names(self):
        gone = self.make_merged_leftovers()
        line = "also merged, named by no open item: 1 worktree(s), 2 branch(es)"
        rows = sections(self.text())[NOT_CLOSED][1]
        self.assertIn(line, rows)
        self.assertNotIn("feat/gone", " ".join(rows))
        rows = sections(self.text("--all"))[NOT_CLOSED][1]
        self.assertIn(line, rows)
        self.assertIn("worktree %s  feat/gone  PR #31" % gone, rows)
        self.assertIn("branch feat/gone  PR #31", rows)
        self.assertIn("branch feat/loose  PR #32", rows)
        for absent in ("feat/moved", "feat/open", "feat/named", "feat/other-name"):
            self.assertNotIn(absent, " ".join(rows))
        self.assertEqual(self.doc()["unnamed_merged"], {
            "worktrees": [{"path": gone, "branch": "feat/gone", "pr": 31}],
            "branches": [{"name": "feat/gone", "pr": 31}, {"name": "feat/loose", "pr": 32}],
            "unreadable": []})

    def test_a_tag_named_like_a_branch_does_not_hide_the_branch(self):
        self.git("branch", "v1")
        self.git("tag", "v1")
        self.add_item("alpha", state="done", branch="v1")
        self.assertEqual(self.doc()["not_closed"][0]["left"], {"worktree": False, "branch": True})

    def test_works_without_a_name_and_from_a_linked_worktree(self):
        self.add_item("alpha", state="blocked")
        linked = self.add_real_worktree("linked", "side")
        for kw in ({"as_name": None}, {"queue": False, "cwd": linked, "as_name": None}):
            with self.subTest(**kw):
                out = self.text(**kw)
                self.assertIn("queue: %s\n" % self.q, out)
                row_of(sections(out)[NEEDS][1], "alpha")
                self.assertEqual(self.doc(**kw)["needs_person"][0]["id"], "alpha")


class LimitTests(StatusCase):
    def setUp(self):
        StatusCase.setUp(self)
        for n in range(12):
            self.add_item("need%02d" % n, state="blocked")
            self.add_item("done%02d" % n, state="done")
            self.add_item("run%02d" % n, state="building")
            self.ws_claim("run%02d" % n)
        for n in range(7):
            self.add_item("next%d" % n)
        self.use_gh([pull(n) for n in range(1, 13)])

    def test_sections_are_cut_and_say_so(self):
        text = sections(self.text())
        for name in (NEEDS, RUNNING, OPEN, NOT_CLOSED):
            with self.subTest(section=name):
                self.assertEqual(text[name][0], "%s (12, showing 10; --all for the rest)" % name)
                self.assertEqual(len(text[name][1]), 10)
        self.assertEqual(text[READY][0], "Next ready (5 of 7 queued)")
        self.assertEqual(len(text[READY][1]), 5)

    def test_all_prints_every_row(self):
        text = sections(self.text("--all"))
        for name in (NEEDS, RUNNING, OPEN, NOT_CLOSED):
            with self.subTest(section=name):
                self.assertEqual(text[name][0], "%s (12)" % name)
                self.assertEqual(len(text[name][1]), 12)
        self.assertEqual((text[READY][0], len(text[READY][1])), ("Next ready (7 of 7 queued)", 7))

    def test_json_is_never_cut(self):
        for args in ((), ("--all",)):
            doc = self.doc(*args)
            for key in ("needs_person", "running", "open_prs", "not_closed"):
                self.assertEqual(len(doc[key]), 12, key)
            self.assertEqual(len(doc["next_ready"]), 7)


class ShapeTests(StatusCase):
    def test_json_holds_every_key(self):
        self.add_item("alpha", state="done", owner="agent-a", size="S", priority="P1",
                      branch="feat/a", pr="#1")
        doc = self.doc()
        self.assertEqual(set(doc), TOP_KEYS)
        self.assertEqual((doc["v"], doc["queue"]), (1, self.q))
        row = doc["not_closed"][0]
        self.assertEqual(set(row), ITEM_KEYS | {"left"})
        self.assertEqual(
            [row[k] for k in ("title", "state", "priority", "size", "owner", "branch", "next")],
            ["Title of alpha", "done", "P1", "S", "agent-a", "feat/a", "Do the thing."])

    def test_help(self):
        out = self.ws("status", "--help", queue=False, as_name=None).out
        flat = " ".join(out.split())
        for part in ("say where the queue stands: who is needed, what runs, open PRs, what is not "
                     "closed, what is next (read-only)",
                     "--json print one JSON object with every row",
                     "--all print every row; by default a section shows at most 10 (next ready: 5)"):
            self.assertIn(part, flat)
        self.assertIn("status", self.ws("--help", queue=False, as_name=None).out)


class GhFailureTests(StatusCase):
    def setUp(self):
        StatusCase.setUp(self)
        self.add_item("alpha", state="done", pr="#7", branch="main")
        self.add_item("beta", state="blocked")

    def assert_prs_unknown(self, reason, **kw):
        out = self.text(**kw)
        self.assertIn("\nPRs: unknown (%s)\n" % reason, out)
        self.assertIn("\nOpen PRs: unknown (%s)\n" % reason, out)
        self.assertNotIn("also merged", out)
        found = sections(out)
        self.assertIn("PR #7 unknown", row_of(found[NOT_CLOSED][1], "alpha"))
        self.assertTrue(row_of(found[NOT_CLOSED][1], "alpha").endswith("left: branch"))
        row_of(found[NEEDS][1], "beta")
        for name in (RUNNING, READY):
            self.assertIn(name, found)
        doc = self.doc(**kw)
        self.assertEqual(doc["prs"], {"known": False, "reason": reason, "limit": 200})
        self.assertIsNone(doc["open_prs"])
        self.assertIsNone(doc["unnamed_merged"])
        self.assertEqual(doc["not_closed"][0]["pr"]["state"], "unknown")
        self.assertEqual(doc["needs_person"][0]["id"], "beta")

    def test_gh_not_installed(self):
        folder = self.no_gh_path()
        self.assertIsNone(shutil.which("gh", path=folder))
        self.assert_prs_unknown("gh is not installed", env={"PATH": folder})

    def test_gh_exits_non_zero(self):
        self.use_gh(code=1, stderr="\x1b[31mauth\trequired " + "x" * 200 + "\nsecond line\n")
        line = "?[31mauth?required " + "x" * 200
        self.assert_prs_unknown("gh failed: " + line[:120] + "…")

    def test_gh_is_too_slow(self):
        self.use_gh(sleep=3)
        self.assert_prs_unknown("gh did not answer within 0.2 s", env={"WS_GH_TIMEOUT": "0.2"})

    def test_gh_answers_something_else(self):
        for output in ("not json", "{\"number\": 1}", "[1]", "[{\"number\": \"1\"}]", ""):
            with self.subTest(output=output):
                self.use_gh(output=output)
                self.assert_prs_unknown("gh returned something that is not JSON")

    def test_a_timeout_that_is_not_a_positive_number_is_refused(self):
        for raw in ("abc", "0", "-1", "nan", "inf", ""):
            with self.subTest(raw=raw):
                result = self.status(env={"WS_GH_TIMEOUT": raw})
                self.assertEqual((result.code, result.out), (2, ""))
                self.assertIn("invalid WS_GH_TIMEOUT", result.err)
        self.assertEqual(self.gh_calls(), [])


class NoRepositoryTests(StatusCase):
    repo = False

    def test_git_and_what_is_left_read_unknown(self):
        tree = self.add_worktree("tree")
        self.add_item("alpha", state="done", worktree=tree, branch="feat/a", pr="#1")
        self.use_gh([pull(1, "MERGED", head="feat/a")])
        out = self.text()
        self.assertIn("\ngit: unknown (git failed: fatal: not a git repository", out)
        self.assertNotIn("also merged", out)
        self.assertTrue(row_of(sections(out)[NOT_CLOSED][1], "alpha").endswith("left: ?"))
        self.assertIn("PR #1 merged", out)
        doc = self.doc()
        self.assertFalse(doc["git"]["known"])
        self.assertTrue(doc["git"]["reason"].startswith("git failed: "))
        self.assertEqual(doc["not_closed"][0]["left"], {"worktree": None, "branch": None})
        self.assertIsNone(doc["unnamed_merged"])
        self.assertEqual(doc["open_prs"], [])


class UntrustedTextTests(StatusCase):
    def test_control_characters_from_gh_and_items_are_not_printed(self):
        self.add_item("alpha", state="blocked", title="it\x1b]0;x\x07",
                      next_step="Wait \x1b[2J here")
        self.use_gh([pull(5, title="bad \x1b[31mtitle\nsecond \u202eline", head="h\x1bx")])
        out = self.text()
        for char in ("\x1b", "\x07", "\u202e"):
            self.assertNotIn(char, out)
        self.assertIn("bad ?[31mtitle second ?line", row_of(sections(out)[OPEN][1], "#5"))
        self.assertIn("Wait ?[2J here", row_of(sections(out)[NEEDS][1], "alpha"))
        entry = self.doc()["open_prs"][0]
        self.assertEqual((entry["title"], entry["head"]), ("bad ?[31mtitle second ?line", "h?x"))


class RedirectTests(StatusCase):
    def test_git_variables_do_not_point_gh_at_another_repository(self):
        other = os.path.join(self.tmp, "elsewhere")
        self.text(env={"GIT_DIR": other, "GIT_WORK_TREE": other, "GIT_INDEX_FILE": other,
                       "GH_REPO": "other/repo"})
        with open(self.gh_log + ".env") as handle:
            seen = handle.read().splitlines()
        self.assertEqual(seen, ["GH_REPO=unset GH_FORCE_TTY=unset GIT_DIR=unset "
                                "GIT_WORK_TREE=unset GIT_INDEX_FILE=unset"])

    def test_a_remote_ws_cannot_read_a_host_from_does_not_hide_a_pr(self):
        self.add_item("alpha", state="done", pr=url(8))
        self.add_item("beta", state="done", pr="https://evil.example/example/repo/pull/8")
        self.use_gh([pull(8, "MERGED")])
        for remote in ("work:example/repo.git", "http://github.com/example/repo.git"):
            with self.subTest(remote=remote):
                self.git("remote", "set-url", "origin", remote)
                text, doc = self.both()
                rows = by_id(doc["not_closed"])
                self.assertEqual(rows["alpha"]["pr"]["state"], "merged")
                self.assertEqual(rows["beta"]["pr"]["state"], "unknown")
                self.assertIn("PR #8 merged", row_of(text[NOT_CLOSED][1], "alpha"))

    def test_a_queue_path_is_printed_without_hidden_characters(self):
        self.q = os.path.join(self.tmp, "a\u200eb", ".workstreams")
        for sub in ("items", "claims", "archive"):
            os.makedirs(os.path.join(self.q, sub))
        out = self.text()
        self.assertTrue(out.startswith("queue: %s\n" % self.q.replace("\u200e", "?")), out)
        self.add_item("alpha", state="done")
        closing = self.ok("close", "alpha").out
        self.assertNotIn("\u200e", closing)


class UnreadableItemTests(StatusCase):
    def test_what_an_item_that_does_not_parse_records_is_not_called_unnamed(self):
        gone = self.add_real_worktree("wt-gone", "feat/gone")
        self.git("branch", "feat/loose")
        head = self.git("rev-parse", "HEAD")
        self.use_gh([pull(31, "MERGED", head="feat/gone", oid=head),
                     pull(32, "MERGED", head="feat/loose", oid=head)])
        for stem, record in (("by-branch", "branch: feat/gone"), ("by-tree", "worktree: " + gone),
                             ("other", "branch: feat/else")):
            self.write("items/%s.md" % stem, "---\nid: %s\n%s\n" % (stem, record))
        found = self.doc()["unnamed_merged"]
        self.assertEqual(found["worktrees"], [])
        self.assertEqual(found["branches"], [{"name": "feat/loose", "pr": 32}])
        self.assertEqual(found["unreadable"], ["by-branch", "by-tree"])
        rows = sections(self.text("--all"))[NOT_CLOSED][1]
        self.assertIn("unreadable item(s): by-branch, by-tree; what they record is left out of "
                      "that list: ws check", rows)
        self.assertNotIn("feat/gone", " ".join(rows))


class RecordedSpellingTests(StatusCase):
    """A branch recorded with refs/heads/ or in another case is still named by its item."""

    def setUp(self):
        StatusCase.setUp(self)
        self.add_real_worktree("wt-gone", "feat/gone")
        head = self.git("rev-parse", "HEAD")
        self.use_gh([pull(31, "MERGED", head="feat/gone", oid=head)])

    def unnamed(self, text):
        self.write("items/alpha.md", text)
        found = self.doc()["unnamed_merged"]
        return [t["branch"] for t in found["worktrees"]], found["branches"], found["unreadable"]

    def test_an_item_that_parses(self):
        for name in ("refs/heads/feat/gone", "Feat/Gone"):
            with self.subTest(branch=name):
                self.assertEqual(self.unnamed(item_text("alpha", branch=name)), ([], [], []))

    def test_an_item_that_does_not_parse(self):
        for name in ("refs/heads/feat/gone", "Feat/Gone"):
            with self.subTest(branch=name):
                self.assertEqual(self.unnamed("---\nid: alpha\nbranch: %s\n" % name),
                                 ([], [], ["alpha"]))

    def test_another_branch_names_nothing(self):
        self.assertEqual(self.unnamed(item_text("alpha", branch="refs/heads/feat/go")),
                         (["feat/gone"], [{"name": "feat/gone", "pr": 31}], []))


class OpenPrSpellingTests(StatusCase):
    def items_of(self, branch, *heads):
        self.add_item("alpha", state="review", branch=branch)
        self.use_gh([pull(n, head=head) for n, head in enumerate(heads, 1)])
        return {pr["head"]: pr["items"] for pr in self.doc()["open_prs"]}

    def test_a_branch_recorded_in_another_spelling(self):
        for name in ("refs/heads/feat/open", "Feat/Open"):
            with self.subTest(branch=name):
                self.assertEqual(self.items_of(name, "feat/open", "feat/open-2"),
                                 {"feat/open": ["alpha"], "feat/open-2": []})

    def test_the_exact_name_goes_first(self):
        self.assertEqual(self.items_of("feat/open", "feat/open", "Feat/Open"),
                         {"feat/open": ["alpha"], "Feat/Open": []})

    def test_no_branch_names_no_pr(self):
        for name in ("", "feat/else"):
            with self.subTest(branch=name):
                self.assertEqual(self.items_of(name, "feat/open", ""), {"feat/open": [], "": []})


class MainCheckoutTests(StatusCase):
    def test_neither_the_main_checkout_nor_the_queues_folder_is_called_unnamed(self):
        self.git("checkout", "-q", "-b", "feat/in-main")
        holder = self.add_real_worktree("wt-queue", "feat/holds-queue")
        self.q = os.path.join(holder, ".workstreams")
        for sub in ("items", "claims", "archive"):
            os.makedirs(os.path.join(self.q, sub))
        head = self.git("rev-parse", "HEAD")
        self.use_gh([pull(1, "MERGED", head="feat/in-main", oid=head),
                     pull(2, "MERGED", head="feat/holds-queue", oid=head)])
        found = self.doc()["unnamed_merged"]
        self.assertEqual(found["worktrees"], [])
        self.assertEqual(found["branches"], [{"name": "feat/holds-queue", "pr": 2}])


class NoItemsFolderTests(StatusCase):
    def refused_without_items(self):
        for args in ((), ("--json",)):
            result = self.status(*args)
            self.assertEqual(result.code, 1, result.out + result.err)
            self.assertIn("is missing, or is a symlink or not a directory", result.err)
            self.assertEqual(result.out, "")

    def test_items_missing(self):
        os.rmdir(self.path("items"))
        self.refused_without_items()

    def test_items_a_symlink(self):
        os.rmdir(self.path("items"))
        os.symlink(self.tmp, self.path("items"))
        self.refused_without_items()

    def test_claims_or_archive_that_is_not_a_folder(self):
        self.add_item("alpha", state="review")
        for sub in ("claims", "archive"):
            for kind in ("symlink", "file"):
                with self.subTest(folder=sub, kind=kind):
                    os.rmdir(self.path(sub))
                    if kind == "symlink":
                        os.symlink(self.tmp, self.path(sub))
                    else:
                        self.write(sub, "x")
                    result = self.status()
                    self.assertEqual(result.code, 1, result.out + result.err)
                    self.assertIn("%s/ in %s is a symlink or not a directory" % (sub, self.q),
                                  result.err)
                    self.assertEqual(result.out, "")
                    os.remove(self.path(sub))
                    os.mkdir(self.path(sub))

    def test_claims_or_archive_not_made_yet_is_empty(self):
        os.rmdir(self.path("claims"))
        os.rmdir(self.path("archive"))
        self.assertIn("\n%s (0)\n" % RUNNING, self.text())


class ErrorTests(StatusCase):
    def test_items_that_do_not_parse_are_counted(self):
        self.write("items/broken.md", "---\nid: broken\n")
        self.add_item("fine", state="done")
        out = self.text()
        self.assertTrue(out.endswith("\n1 item(s) do not parse or have an unknown state: ws check\n"))
        self.assertNotIn("broken", out)
        self.assertEqual(self.doc()["counts"], {"items": 2, "queued": 0, "ready": 0, "invalid": 1})

    def test_no_queue(self):
        missing = os.path.join(self.tmp, "none", ".workstreams")
        result = self.ws("status", queue=False, env={"WS_QUEUE": missing})
        self.assertEqual(result.code, 2)
        self.assertIn("run `ws init`", result.err)
        self.assertEqual(self.gh_calls(), [])

    def test_locked_queue_exits_4_and_gh_was_asked_before_the_lock(self):
        with open(self.path(".ws.lock"), "r+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            result = self.status(env={"WS_LOCK_TIMEOUT": "0.2"})
        self.assertEqual(result.code, 4, result.err)
        self.assertEqual(len(self.gh_calls()), 1)


class HelperTests(StatusCase):
    """The helpers other commands build on, called directly."""
    repo = False

    def test_parse_pr_ref(self):
        ws = load_ws()
        long_url = "https://github.example.com/o-1/r.2/pull/70"
        good = {"243": (243, None, None), "#244": (244, None, None), " 7 ": (7, None, None),
                long_url: (70, "github.example.com/o-1/r.2", long_url),
                long_url + "/": (70, "github.example.com/o-1/r.2", long_url)}
        for text, want in good.items():
            with self.subTest(text=text):
                self.assertEqual(tuple(ws.parse_pr_ref(text)), want)
        for text in ("", None, "0", "#0", "-1", "#147, #148", "PR 5", "1" * 11, "\u0661",
                     "http://github.com/o/r/pull/1", "https://-x/o/r/pull/1",
                     "https://github.com/o/r/issues/1", "https://github.com/o/r/pull/1?x",
                     "https://github.com/o/r/pull/1 --force"):
            with self.subTest(text=text):
                self.assertIsNone(ws.parse_pr_ref(text))

    def test_parse_worktree_list(self):
        ws = load_ws()
        text = ("worktree /repo\nHEAD %s\nbranch refs/heads/main\n\n"
                "worktree /wt/a b\nHEAD %s\nbranch refs/heads/feat/a\nlocked\n\n"
                "worktree /wt/b\nHEAD %s\ndetached\nlocked on a disk\nprunable gone\n\n"
                "worktree /bare\nbare\n\n") % (OID, OID, OID)
        self.assertEqual([tuple(t) for t in ws.parse_worktree_list(text)], [
            ("/repo", OID, "main", False, False, False),
            ("/wt/a b", OID, "feat/a", False, True, False),
            ("/wt/b", OID, None, False, True, True),
            ("/bare", "", None, True, False, False)])
        self.assertEqual(ws.parse_worktree_list(""), [])

    def test_run_gh_returns_the_expected_kind_or_a_reason(self):
        ws = load_ws()
        self.use_gh(view={"number": 7, "state": "MERGED", "headRefOid": OID, "url": url(7),
                          "headRefName": "feat/a", "baseRefName": "main"})
        with mock.patch.dict(os.environ, self.env(), clear=True):
            got = ws.run_gh(["pr", "view", "7"], self.root, expect=dict)
            self.assertIsNone(got.reason)
            found = ws.parse_pr(got.data)
            self.assertEqual((found.number, found.state, found.head_oid, found.url),
                             (7, "merged", OID, url(7)))
            self.assertEqual(ws.run_gh(["pr", "view", "7"], self.root),
                             (None, "gh returned something that is not JSON"))
            self.assertEqual(ws.run_gh(["pr", "merge"], self.root), (None, "gh failed: no message"))

    def test_parse_pr_refuses_what_is_not_a_pr(self):
        ws = load_ws()
        for entry in (None, [], {}, {"number": True, "state": "OPEN"}, {"number": 0, "state": "OPEN"},
                      {"number": 1}):
            with self.subTest(entry=entry):
                self.assertIsNone(ws.parse_pr(entry))
        odd = ws.parse_pr({"number": 1, "state": "NEW", "url": "file:///x", "headRefOid": "HEAD"})
        self.assertEqual((odd.state, odd.url, odd.head_oid), ("unknown", "", ""))


if __name__ == "__main__":
    unittest.main()
