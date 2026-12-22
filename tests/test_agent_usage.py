"""scripts/agent-usage.py, run as a subprocess over invented logs in temp dirs."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/agent-usage.py"
PRICES = ROOT / "scripts/agent-usage-prices.json"
START = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
SECRETS = ("INVENTED-TITLE", "invented prompt words", "/invented/private/folder")


def stamp(seconds=0):
    return (START + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def epoch(seconds=0):
    return int((START + timedelta(seconds=seconds)).timestamp())


def write_lines(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join((e if isinstance(e, str) else json.dumps(e, separators=(",", ":")))
                            + "\n" for e in entries), encoding="utf-8")


def codex_meta(thread, parent=None, role=None):
    payload: dict = {"id": thread, "cwd": SECRETS[2]}
    if parent:
        payload["parent_thread_id"] = parent
        payload["source"] = {"subagent": {"thread_spawn": {"agent_role": role}}}
    return {"type": "session_meta", "timestamp": stamp(), "payload": payload}


def codex_usage(rid, inp, cached=0, out=0, write=0, model="gpt-6.2-sol", at=0):
    return {"type": "token_usage_record", "timestamp": stamp(at), "payload": {
        "model": model, "response_id": rid, "usage": {
            "input_tokens": inp, "cached_input_tokens": cached,
            "cache_write_input_tokens": write, "output_tokens": out}}}


def claude_line(mid, inp=0, cached=0, out=0, five=0, hour=0, model="claude-sonnet-5-6", at=0,
                split=True):
    usage: dict = {"input_tokens": inp, "cache_read_input_tokens": cached, "output_tokens": out,
             "cache_creation_input_tokens": five + hour}
    if split:
        usage["cache_creation"] = {"ephemeral_5m_input_tokens": five,
                                   "ephemeral_1h_input_tokens": hour}
    return {"type": "assistant", "timestamp": stamp(at), "requestId": "req-" + mid,
            "cwd": SECRETS[2],
            "message": {"id": mid, "model": model, "usage": usage,
                        "content": [{"type": "text", "text": SECRETS[1]}]}}


def varint(value):
    out = bytearray()
    while True:
        byte, value = value & 0x7F, value >> 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def field(number, value):
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    return varint(number << 3 | 2) + varint(len(value)) + value


def generation(new, cached=0, out=0, label="Gemini 4 Neon (High)", steps=(1,)):
    usage = field(2, new) + field(5, cached) + field(3, out)
    body = field(4, usage) + field(21, label.encode("utf-8"))
    return field(1, body) + field(2, b"".join(varint(s) for s in steps))


def agy_db(path, generations, steps=()):
    """generations: blobs in idx order; steps: {index: epoch seconds or None}."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(path))) as db:
        db.execute("create table gen_metadata (idx integer primary key, data blob)")
        db.execute("create table steps (idx integer primary key, metadata blob)")
        db.executemany("insert into gen_metadata values (?, ?)", enumerate(generations))
        for index, seconds in dict(steps).items():
            meta = field(1, field(1, seconds)) if seconds is not None else field(3, 1)
            db.execute("insert into steps values (?, ?)", (index, meta))
        db.commit()


def agy_summaries(root, rows):
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(root / "conversation_summaries.db"))) as db:
        db.execute("create table conversation_summaries (conversation_id text, "
                   "parent_conversation_id text, agent_name text, last_modified_time, title text)")
        db.executemany("insert into conversation_summaries values (?, ?, ?, ?, ?)",
                       [row + (SECRETS[0],) for row in rows])
        db.commit()


class UsageCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.script = SCRIPT
        self.fresh()

    def fresh(self, name="run"):
        base = self.tmp / name
        self.home = base / "home"
        self.codex, self.claude, self.agy = base / "codex", base / "claude", base / "agy"
        self.home.mkdir(parents=True)

    def rollout(self, name, entries, folder="sessions/2026/03/10"):
        write_lines(self.codex / folder / ("rollout-%s.jsonl" % name), entries)

    def transcript(self, name, entries):
        write_lines(self.claude / "projects/-invented" / (name + ".jsonl"), entries)

    def run_script(self, *args, env=None, dirs=True):
        command = [sys.executable, str(self.script), *args]
        if dirs:
            command += ["--codex-home", str(self.codex), "--claude-dir", str(self.claude),
                        "--agy-dir", str(self.agy)]
        # A fake HOME keeps even a default lookup away from real logs.
        fake = {"HOME": str(self.home), "AGENT_USAGE_NOW": "2026-04-01T00:00:00Z"}
        # The timeout turns a hang into a failure.
        return subprocess.run(command, capture_output=True, text=True, timeout=60,
                              env=dict(fake, **(env or {})))

    def report(self, *args, **kwargs):
        result = self.run_script("--json", *args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def tool(self, key, *args):
        return self.report("--tool", key, *args)["tools"][key]


class CodexTests(UsageCase):
    def test_totals_split_and_roles(self):
        self.rollout("2026-03-10-a", [codex_meta("t1"), codex_usage("r1", 1000, 600, 100, 100)])
        self.rollout("2026-03-10-b", [codex_meta("t2", "t1", "reviewer"),
                                      codex_usage("r2", 2000, 0, 50)])
        tool = self.tool("codex")
        self.assertEqual(tool["requests"], 2)
        self.assertEqual(tool["sessions"], {"main": 1, "subagent": 1})
        self.assertEqual(tool["input_tokens"], 3000)
        self.assertEqual(tool["output_tokens"], 150)
        self.assertAlmostEqual(tool["cached_share"], 0.2)
        # input_tokens includes the cached and written ones: 300 new, 600 cached, 100 written.
        main = (300 * 2 + 600 * 0.10 + 100 * 2.50 + 100 * 10) / 1e6
        sub = (2000 * 2 + 50 * 10) / 1e6
        self.assertAlmostEqual(tool["cost_split"]["main"], main)
        self.assertAlmostEqual(tool["cost_split"]["subagent"], sub)
        self.assertAlmostEqual(tool["cost"], main + sub)
        self.assertEqual(tool["average_context"], {"main": 1000, "subagent": 2000})
        self.assertEqual(list(tool["cost_by_role"]), ["reviewer"])
        self.assertAlmostEqual(tool["cost_by_role"]["reviewer"], sub)

    def test_since_is_inclusive_and_until_is_exclusive(self):
        midnight = -12 * 3600
        self.rollout("2026-03-10-a", [codex_meta("t1")] + [
            codex_usage("r%d" % n, 10 ** n, at=at) for n, at in
            enumerate((midnight - 1, midnight, midnight + 86399, midnight + 86400))])
        tool = self.tool("codex", "--since", "2026-03-10", "--until", "2026-03-11")
        self.assertEqual((tool["requests"], tool["input_tokens"]), (2, 110))

    def test_each_response_is_counted_once_and_stays_with_the_parent(self):
        record = codex_usage("r1", 1000)
        self.rollout("2026-03-10-a", [codex_meta("t1"), record, record])
        self.rollout("2026-03-10-a", [codex_meta("t1"), record], "archived_sessions")
        self.rollout("2026-03-10-b", [codex_meta("t2", "t1", "scout"), codex_meta("t1"), record,
                                      codex_usage("r2", 10)])
        tool = self.tool("codex")
        self.assertEqual((tool["requests"], tool["input_tokens"]), (2, 1010))
        self.assertEqual(tool["average_context"], {"main": 1000, "subagent": 10})

    def test_an_archived_child_leaves_a_repeated_response_with_its_live_parent(self):
        record = codex_usage("r1", 1000)
        self.rollout("2026-03-10-a", [codex_meta("t1"), record])
        self.rollout("2026-03-10-b", [codex_meta("t2", "t1", "scout"), record,
                                      codex_usage("r2", 10)], "archived_sessions")
        tool = self.tool("codex")
        self.assertEqual((tool["requests"], tool["input_tokens"]), (2, 1010))
        self.assertEqual(tool["average_context"], {"main": 1000, "subagent": 10})

    def test_long_price_covers_the_whole_request_only_over_the_limit(self):
        for size, price in ((272000, 2), (272001, 4)):
            with self.subTest(size=size):
                self.fresh(str(size))
                self.rollout("2026-03-10-a", [codex_usage("r1", size)])
                self.assertAlmostEqual(self.tool("codex")["cost"], size * price / 1e6)

    def test_model_suffixes_are_stripped(self):
        self.rollout("2026-03-10-a", [
            codex_usage("r1", 1000, model="gpt-6.2-sol[1m]"),
            codex_usage("r2", 1000, model="gpt-6.2-sol-20260101"),
            codex_usage("r3", 1000, model="gpt-6.2-sol-2026")])
        tool = self.tool("codex")
        self.assertEqual(list(tool["cost_by_model"]), ["gpt-6.2-sol"])
        self.assertAlmostEqual(tool["cost"], 2000 * 2 / 1e6)
        self.assertEqual(list(tool["unpriced_tokens"]), ["gpt-6.2-sol-2026"])


    def test_more_cached_and_written_than_input_is_a_bad_record(self):
        self.rollout("2026-03-10-a", [
            codex_usage("r1", 100, cached=60, write=40),
            codex_usage("r2", 100, cached=60, write=41),
            codex_usage("r3", 100, cached=101, model="gpt-9-invented")])
        result = self.run_script("--json")
        tool = json.loads(result.stdout)["tools"]["codex"]
        self.assertEqual((tool["requests"], tool["input_tokens"]), (1, 100))
        self.assertAlmostEqual(tool["cost"], (60 * 0.10 + 40 * 2.50) / 1e6)
        self.assertEqual(tool["unpriced_tokens"], {})
        self.assertIn("Codex: skipped 2 bad lines", result.stderr)


class ClaudeTests(UsageCase):
    def test_totals_split_role_and_the_model_that_ran(self):
        self.transcript("s1", [claude_line("m1", inp=1000, cached=500, out=100)])
        self.transcript("s1/subagents/agent-x", [claude_line("m2", inp=200, out=20)])
        meta = self.claude / "projects/-invented/s1/subagents/agent-x.meta.json"
        meta.write_text(json.dumps({"agentType": "checker", "description": SECRETS[0],
                                    "pickedEffortModel": "claude-fable-5-2"}), encoding="utf-8")
        tool = self.tool("claude")
        self.assertEqual(tool["sessions"], {"main": 1, "subagent": 1})
        self.assertEqual((tool["input_tokens"], tool["output_tokens"]), (1700, 120))
        self.assertEqual(list(tool["cost_by_model"]), ["claude-sonnet-5-6"])
        main = (1000 * 2 + 500 * 0.10 + 100 * 10) / 1e6
        sub = (200 * 2 + 20 * 10) / 1e6
        self.assertAlmostEqual(tool["cost_split"]["main"], main)
        self.assertAlmostEqual(tool["cost_split"]["subagent"], sub)
        self.assertEqual(list(tool["cost_by_role"]), ["checker"])
        self.assertAlmostEqual(tool["cost_by_role"]["checker"], sub)

    def test_one_response_over_several_lines_takes_the_largest_output(self):
        self.transcript("s1", [claude_line("m1", inp=10, out=out) for out in (5, 900, 40)])
        self.transcript("s2", [claude_line("m1", inp=10, out=900)])
        tool = self.tool("claude")
        self.assertEqual((tool["requests"], tool["input_tokens"], tool["output_tokens"]),
                         (1, 10, 900))

    def test_five_minute_and_one_hour_writes_are_priced_apart(self):
        for split, expected in ((True, 1000 * 2.50 + 3000 * 4), (False, 4000 * 2.50)):
            with self.subTest(split=split):
                self.fresh(str(split))
                self.transcript("s1", [claude_line("m1", five=1000, hour=3000, split=split)])
                tool = self.tool("claude")
                self.assertEqual(tool["input_tokens"], 4000)
                self.assertAlmostEqual(tool["cost"], expected / 1e6)

    def test_haiku_long_price_starts_over_100000(self):
        for size, price in ((100000, 0.10), (100001, 0.50)):
            with self.subTest(size=size):
                self.fresh(str(size))
                self.transcript("s1", [claude_line("m1", inp=size,
                                                   model="claude-haiku-5-5-20260101")])
                self.assertAlmostEqual(self.tool("claude")["cost"], size * price / 1e6)

    def test_synthetic_messages_are_skipped_and_dates_bound_requests(self):
        self.transcript("s1", [
            claude_line("m0", inp=1, model="<synthetic>"),
            claude_line("m1", inp=10, at=-12 * 3600 - 1), claude_line("m2", inp=100, at=-12 * 3600),
            claude_line("m3", inp=1000, at=12 * 3600)])
        tool = self.tool("claude", "--since", "2026-03-10", "--until", "2026-03-11")
        self.assertEqual((tool["requests"], tool["input_tokens"]), (1, 100))
        self.assertEqual(tool["unpriced_tokens"], {})


    def test_a_response_in_both_files_belongs_to_the_main_session(self):
        self.transcript("s1", [claude_line("m1", inp=10, out=5)])
        self.transcript("s1/subagents/agent-x", [claude_line("m1", inp=10, out=50),
                                                 claude_line("m2", inp=100)])
        tool = self.tool("claude")
        self.assertEqual((tool["requests"], tool["output_tokens"]), (2, 50))
        self.assertEqual(tool["average_context"], {"main": 10, "subagent": 100})

    def test_the_line_with_the_largest_output_replaces_every_count(self):
        self.transcript("s1", [
            claude_line("m1", inp=10, cached=20, five=30, hour=40, out=5),
            claude_line("m1", inp=100, cached=200, five=300, hour=400, out=50)])
        tool = self.tool("claude")
        self.assertEqual((tool["input_tokens"], tool["output_tokens"]), (1000, 50))
        self.assertAlmostEqual(tool["cost"],
                               (100 * 2 + 200 * 0.10 + 300 * 2.50 + 400 * 4 + 50 * 10) / 1e6)

    def test_a_timestamp_without_a_zone_is_utc(self):
        entries = [claude_line("m1", inp=10), claude_line("m2", inp=100)]
        entries[0]["timestamp"] = "2026-03-10T00:30:00"
        entries[1]["timestamp"] = "2026-03-10T23:30:00"
        self.transcript("s1", entries)
        for zone in ("AAA-12", "BBB+12"):
            with self.subTest(zone):
                report = self.report("--since", "2026-03-10", "--until", "2026-03-11",
                                     env={"TZ": zone})
                self.assertEqual(report["tools"]["claude"]["input_tokens"], 110)


class AntigravityTests(UsageCase):
    def conversation(self, name, generations, steps=()):
        agy_db(self.agy / "conversations" / (name + ".db"), generations, steps)

    def test_totals_split_and_roles(self):
        self.conversation("c1", [generation(1000, 500, 100)], {1: epoch()})
        self.conversation("c2", [generation(200, out=20, label="Claude Opus 5.5 (Low)")],
                          {1: epoch()})
        agy_summaries(self.agy, [("c1", "", "", stamp()), ("c2", "c1", "explorer", stamp())])
        tool = self.tool("agy")
        self.assertEqual(tool["sessions"], {"main": 1, "subagent": 1})
        self.assertEqual((tool["requests"], tool["input_tokens"], tool["output_tokens"]),
                         (2, 1700, 120))
        main = (1000 * 3 + 500 * 0.15 + 100 * 15) / 1e6
        sub = (200 * 4 + 20 * 20) / 1e6
        self.assertAlmostEqual(tool["cost_split"]["main"], main)
        self.assertAlmostEqual(tool["cost_split"]["subagent"], sub)
        self.assertEqual(list(tool["cost_by_role"]), ["explorer"])
        self.assertEqual(tool["assumed_cost"], 0)

    def test_time_comes_from_the_first_step_that_has_one_and_dates_bound_it(self):
        day_start = epoch(-12 * 3600)
        self.conversation("c1", [
            generation(1, steps=(1,)), generation(10, steps=(2, 3, 4)),
            generation(100, steps=(5,)), generation(1000, steps=(6,))],
            {1: day_start - 1, 2: None, 3: day_start, 4: day_start - 500,
             5: day_start + 86399, 6: day_start + 86400})
        tool = self.tool("agy", "--since", "2026-03-10", "--until", "2026-03-11")
        self.assertEqual((tool["requests"], tool["input_tokens"]), (2, 110))

    def test_time_falls_back_to_the_earlier_generation_then_the_summary(self):
        self.conversation("c1", [generation(1, steps=(1,)), generation(10, steps=(2,))],
                          {1: epoch()})
        self.conversation("c2", [generation(100, steps=(9,))])
        self.conversation("c3", [generation(1000, steps=(9,))])
        self.conversation("c4", [generation(10000, steps=(9,))])
        old = "2026-01-01T00:00:00Z"
        agy_summaries(self.agy, [("c1", "", "", old), ("c2", "", "", stamp()),
                                 ("c3", "", "", epoch() * 1000)])
        result = self.run_script("--json", "--since", "2026-03-10", "--until", "2026-03-11")
        tool = json.loads(result.stdout)["tools"]["agy"]
        self.assertEqual((tool["requests"], tool["input_tokens"]), (4, 1111))
        self.assertIn("skipped 1 undecodable records", result.stderr)

    def test_assumed_prices_are_flagged(self):
        self.conversation("c1", [generation(1000, label="Gemini Carbon (High)", steps=(1,)),
                                 generation(1000, label="Gemini Helium (High)", steps=(2,))],
                          {1: epoch(), 2: epoch()})
        report = self.report("--tool", "agy")
        self.assertAlmostEqual(report["assumed_cost"], 1000 * 4 / 1e6)
        self.assertAlmostEqual(report["total_cost"], 1000 * 5.50 / 1e6)
        self.assertIn("assumed prices", self.run_script().stdout)

    def test_repeated_rows_are_counted_once(self):
        row = generation(1000)
        self.conversation("c1", [row, row], {1: epoch()})
        self.assertEqual(self.tool("agy")["requests"], 1)

    def test_bad_records_and_databases_are_counted_and_do_not_stop_the_run(self):
        no_usage = field(1, field(21, b"Gemini 4 Neon")) + field(2, varint(1))
        self.conversation("c1", [b"\xff\xff", no_usage, field(1, 7), generation(10)],
                          {1: epoch()})
        (self.agy / "conversations/c2.db").write_text("not a database " * 100, encoding="utf-8")
        result = self.run_script("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["tools"]["agy"]["requests"], 1)
        self.assertIn("skipped 3 undecodable records", result.stderr)
        self.assertIn("skipped 1 unreadable databases", result.stderr)

    def test_unpacked_steps_and_fixed_width_fields_decode(self):
        body = field(4, field(2, 10)) + field(21, b"Gemini 4 Neon (Low)")
        fixed = varint(8 << 3 | 1) + bytes(8) + varint(9 << 3 | 5) + bytes(4)
        self.conversation("c1", [field(1, body) + fixed + field(2, 1) + field(2, 2)],
                          {2: epoch()})
        self.assertEqual(self.tool("agy", "--since", "2026-03-10")["input_tokens"], 10)

    def test_a_broken_summaries_database_is_counted(self):
        self.conversation("c1", [generation(10)], {1: epoch()})
        (self.agy / "conversation_summaries.db").write_text("junk " * 300, encoding="utf-8")
        result = self.run_script("--json")
        self.assertEqual(json.loads(result.stdout)["tools"]["agy"]["requests"], 1)
        self.assertIn("skipped 1 unreadable databases", result.stderr)

    def test_a_non_empty_wal_file_is_noted(self):
        self.conversation("c1", [generation(10)], {1: epoch()})
        wal = self.agy / "conversations/c1.db-wal"
        wal.write_bytes(b"")
        self.assertEqual(self.report()["notes"], [])
        wal.write_bytes(b"x")
        self.assertIn("-wal", self.report()["notes"][0])
        self.assertIn("newest requests may be missing", self.run_script().stdout)


    def usage_row(self, usage, step=1):
        body = field(4, usage) + field(21, b"Gemini 4 Neon")
        return field(1, body) + field(2, varint(step))

    def test_records_with_no_token_counts_and_undecodable_ones_are_counted_apart(self):
        row = self.usage_row
        no_usage = field(1, field(21, b"Gemini 4 Neon")) + field(2, varint(1))
        self.conversation("c1", [row(b""), row(field(9, 5)), b"\xff\xff", no_usage,
                                 row(field(2, 1)), row(field(5, 10)), row(field(3, 100))],
                          {1: epoch()})
        result = self.run_script("--json")
        report = json.loads(result.stdout)
        tool = report["tools"]["agy"]
        self.assertEqual((tool["requests"], tool["input_tokens"], tool["output_tokens"]),
                         (3, 11, 100))
        self.assertEqual(report["skipped"]["agy"],
                         {"records with no token counts": 2, "undecodable records": 2})
        self.assertIn("Antigravity: skipped 2 records with no token counts\n", result.stderr)
        self.assertIn("Antigravity: skipped 2 undecodable records\n", result.stderr)

    def test_a_record_with_no_token_counts_is_not_a_request_or_a_session(self):
        self.conversation("c1", [generation(100000, steps=(1,)), self.usage_row(b"", 2),
                                 generation(100000, steps=(3,))],
                          {1: epoch(), 2: epoch(10), 3: epoch(20)})
        self.conversation("c2", [self.usage_row(b"")], {1: epoch()})
        agy_summaries(self.agy, [("c1", "", "", stamp()), ("c2", "c1", "scout", stamp())])
        report = self.report("--tool", "agy")
        tool = report["tools"]["agy"]
        self.assertEqual((tool["requests"], tool["compactions"], tool["idle_rewrites"]["count"]),
                         (2, 0, 0))
        self.assertEqual(tool["sessions"], {"main": 1, "subagent": 0})
        self.assertEqual(tool["average_context"], {"main": 100000, "subagent": None})
        self.assertEqual(report["skipped"]["agy"], {"records with no token counts": 2})

    def test_a_record_with_no_token_counts_still_dates_a_later_one(self):
        self.conversation("c1", [generation(1, steps=(1,)), self.usage_row(b"", 2),
                                 generation(10, steps=(9,))],
                          {1: epoch(-2 * 86400), 2: epoch()})
        report = self.report("--tool", "agy", "--since", "2026-03-10", "--until", "2026-03-11")
        tool = report["tools"]["agy"]
        self.assertEqual((tool["requests"], tool["input_tokens"]), (1, 10))
        self.assertEqual(report["skipped"]["agy"], {"records with no token counts": 1})

    def test_an_impossible_summary_time_is_no_timestamp(self):
        times = (float("inf"), float("-inf"), float("nan"), 1e300, 5e10, -5, b"inf",
                 "9999-01-01T00:00:00Z", "0001-01-01T00:00:00Z", stamp())
        for number, _ in enumerate(times):
            self.conversation("c%d" % number, [generation(10 ** number, steps=(9,))])
        agy_summaries(self.agy, [("c%d" % n, "", "", value) for n, value in enumerate(times)])
        result = self.run_script("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        tool = json.loads(result.stdout)["tools"]["agy"]
        self.assertEqual((tool["requests"], tool["input_tokens"]), (1, 10 ** 9))
        self.assertIn("skipped 9 undecodable records", result.stderr)

    def test_an_impossible_step_time_is_passed_over(self):
        self.conversation("c1", [generation(10, steps=(1,)), generation(100, steps=(2,)),
                                 generation(1000, steps=(3, 4))],
                          {1: b"nan", 2: 2 ** 63, 3: b"inf", 4: epoch()})
        agy_summaries(self.agy, [("c1", "", "", stamp())])
        tool = self.tool("agy", "--since", "2026-03-10", "--until", "2026-03-11")
        self.assertEqual((tool["requests"], tool["input_tokens"]), (3, 1110))

    def test_a_non_empty_wal_file_beside_the_summaries_is_noted(self):
        self.conversation("c1", [generation(10)], {1: epoch()})
        agy_summaries(self.agy, [("c1", "", "", stamp())])
        self.assertEqual(self.report()["notes"], [])
        (self.agy / "conversation_summaries.db-wal").write_bytes(b"x")
        notes = self.report()["notes"]
        self.assertEqual(len(notes), 1)
        self.assertTrue(notes[0].startswith("1 Antigravity database"), notes[0])

    def wal_conversation(self):
        """A database in WAL mode with no -wal or -shm file beside it."""
        self.conversation("c1", [generation(10)], {1: epoch()})
        path = self.agy / "conversations/c1.db"
        with closing(sqlite3.connect(str(path))) as db:
            db.execute("pragma journal_mode=wal")
        for suffix in ("-wal", "-shm"):
            side = path.with_name(path.name + suffix)
            if side.exists():
                side.unlink()
        return path

    def test_reading_a_wal_database_leaves_no_new_files(self):
        folder = self.wal_conversation().parent
        files = sorted(os.listdir(folder))
        self.assertEqual(self.tool("agy")["requests"], 1)
        self.assertEqual(sorted(os.listdir(folder)), files)

    def test_a_locked_database_is_read_without_waiting_for_the_lock(self):
        with closing(sqlite3.connect(str(self.wal_conversation()))) as holder:
            holder.execute("pragma locking_mode=exclusive")
            holder.execute("insert into steps values (99, null)")
            holder.commit()
            result = self.run_script("--json")
        self.assertEqual(json.loads(result.stdout)["tools"]["agy"]["requests"], 1)
        self.assertEqual(result.stderr, "")


class EventTests(UsageCase):
    def pair(self, name, gap, before, after, cached, **kwargs):
        self.fresh(name)
        self.rollout("2026-03-10-a", [codex_meta("t1"), codex_usage("r1", before),
                                      codex_usage("r2", after, cached, at=gap)])
        return self.tool("codex", **kwargs)

    def test_compaction_thresholds(self):
        cases = (("over", 80001, 48000, 1), ("not over 80000", 80000, 100, 0),
                 ("just under 60%", 100000, 59999, 1), ("exactly 60%", 100000, 60000, 0))
        for name, before, after, expected in cases:
            with self.subTest(name):
                tool = self.pair(name, 1, before, after, after)
                self.assertEqual(tool["compactions"], expected)

    def test_idle_rewrite_thresholds(self):
        cases = (("all met", 301, 30000, 30000, 0, 1),
                 ("gap of exactly 5 minutes", 300, 30000, 30000, 0, 0),
                 ("context over 20000", 301, 20001, 20001, 0, 1),
                 ("context of exactly 20000", 301, 20000, 20000, 0, 0),
                 ("new context exactly 60%", 301, 30000, 18000, 0, 1),
                 ("new context under 60%", 301, 30000, 17999, 0, 0),
                 ("cached under half", 301, 30000, 30000, 14999, 1),
                 ("cached exactly half", 301, 30000, 30000, 15000, 0))
        for name, gap, before, after, cached, expected in cases:
            with self.subTest(name):
                idle = self.pair(name, gap, before, after, cached)["idle_rewrites"]
                self.assertEqual(idle["count"], expected)
                self.assertEqual(idle["extra_cost"] > 0, bool(expected))

    def test_idle_extra_is_the_resent_tokens_above_the_cached_price(self):
        self.transcript("s1", [claude_line("m1", inp=40000),
                               claude_line("m2", inp=1000, cached=10000, five=9000, hour=30000,
                                           at=600)])
        # 30,000 of the earlier 40,000 were sent again, at the mix this request paid.
        paid = (1000 * 2 + 9000 * 2.50 + 30000 * 4) / 40000
        extra = self.tool("claude")["idle_rewrites"]["extra_cost"]
        self.assertAlmostEqual(extra, 30000 * (paid - 0.10) / 1e6)

    def test_the_request_before_since_is_still_the_predecessor(self):
        self.rollout("2026-03-10-a", [codex_meta("t1"), codex_usage("r1", 90000, at=-86400),
                                      codex_usage("r2", 1000)])
        tool = self.tool("codex", "--since", "2026-03-10")
        self.assertEqual((tool["requests"], tool["compactions"]), (1, 1))

    def test_threads_are_not_compared_with_each_other(self):
        self.rollout("2026-03-10-a", [codex_meta("t1"), codex_usage("r1", 90000)])
        self.rollout("2026-03-10-b", [codex_meta("t2"), codex_usage("r2", 1000, at=600)])
        self.assertEqual(self.tool("codex")["compactions"], 0)


    def test_lines_out_of_time_order_are_compared_by_time(self):
        self.rollout("2026-03-10-a", [codex_meta("t1"), codex_usage("r2", 1000, at=1),
                                      codex_usage("r1", 90000)])
        self.assertEqual(self.tool("codex")["compactions"], 1)

    def test_idle_extra_uses_the_long_price_for_a_long_request(self):
        idle = self.pair("long", 600, 300000, 300000, 0)["idle_rewrites"]
        self.assertAlmostEqual(idle["extra_cost"], 300000 * (4 - 0.20) / 1e6)

    def test_a_session_with_requests_only_before_since_is_not_counted(self):
        self.rollout("2026-03-10-a", [codex_meta("t0"), codex_usage("r0", 10, at=-86400)])
        self.rollout("2026-03-10-b", [codex_meta("t1"), codex_usage("r1", 10)])
        self.rollout("2026-03-10-c", [codex_meta("t2", "t1", "scout"),
                                      codex_usage("r2", 10, at=-86400)])
        tool = self.tool("codex", "--since", "2026-03-10")
        self.assertEqual(tool["sessions"], {"main": 1, "subagent": 0})


class ReportTests(UsageCase):
    def everything(self):
        self.rollout("2026-03-10-a", [
            codex_meta("t1"),
            {"type": "response_item", "payload": {"title": SECRETS[0], "text": SECRETS[1]}},
            codex_usage("r1", 1000000)])
        self.transcript("s1", [{"type": "summary", "summary": SECRETS[0]},
                               {"type": "user", "message": {"content": SECRETS[1]}},
                               claude_line("m1", inp=1000000)])
        agy_db(self.agy / "conversations/c1.db", [generation(1000000)], {1: epoch()})
        agy_summaries(self.agy, [("c1", "", "", stamp())])

    def test_text_says_once_that_prices_are_list_prices_and_shows_no_log_content(self):
        self.everything()
        (self.tmp / "base.json").write_text(self.run_script("--json").stdout, encoding="utf-8")
        text = self.run_script("--prs", "2", "--compare", str(self.tmp / "base.json"))
        self.assertEqual(text.stdout.count("not a bill"), 1)
        for heading in ("Codex", "Claude Code", "Antigravity", "Total cost: $9.00"):
            self.assertIn(heading, text.stdout)
        with open(self.codex / "sessions/bad.jsonl", "w", encoding="utf-8") as handle:
            handle.write('{"token_usage_record": "token_usage_record" %s\n' % SECRETS[2])
        for result in (text, self.run_script(), self.run_script("--json")):
            for secret in SECRETS + (str(self.tmp), "-invented", "rollout-"):
                self.assertNotIn(secret, result.stdout + result.stderr)

    def test_prs_adds_the_cost_per_merged_pr(self):
        self.everything()
        report = self.report("--prs", "4")
        self.assertAlmostEqual(report["total_cost"], 9.0)
        self.assertAlmostEqual(report["cost_per_pr"], 2.25)
        self.assertIn("Cost per merged PR (4): $2.25", self.run_script("--prs", "4").stdout)
        self.assertIsNone(self.report()["cost_per_pr"])
        self.assertNotIn("per merged PR", self.run_script().stdout)
        self.assertEqual(self.run_script("--prs", "0").returncode, 2)

    def test_compare_prints_then_now_and_change(self):
        self.rollout("2026-03-10-a", [codex_meta("t1"), codex_usage("r1", 100000),
                                      codex_usage("r2", 1000, at=1)])
        base = self.tmp / "base.json"
        base.write_text(self.run_script("--json", "--prs", "1").stdout, encoding="utf-8")
        self.rollout("2026-03-10-b", [codex_meta("t2"), codex_usage("r3", 200000)])
        report = self.report("--prs", "2", "--compare", str(base))
        rows = {row["metric"]: row for row in report["comparison"]["rows"]}
        for metric, then, now in (("total cost", 0.202, 0.602), ("cost per PR", 0.202, 0.301),
                                  ("Codex cost", 0.202, 0.602),
                                  ("Codex average main context", 50500, 301000 / 3),
                                  ("Codex compactions", 1, 1),
                                  ("Codex idle re-write cost", 0, 0)):
            with self.subTest(metric):
                self.assertAlmostEqual(rows[metric]["then"], then)
                self.assertAlmostEqual(rows[metric]["now"], now)
                self.assertAlmostEqual(rows[metric]["change"], now - then)
        self.assertIsNone(rows["Claude Code cost"]["change"])
        text = self.run_script("--compare", str(base)).stdout
        self.assertRegex(text, r"total cost +\$0\.20 +\$0\.60 +\+\$0\.40")
        self.assertRegex(text, r"cost per PR +\$0\.20 +n/a +n/a")

    def test_compare_rejects_a_file_that_is_not_a_report(self):
        for name, content in (("missing", None), ("text", "hello"), ("list", "[]"),
                              ("other", '{"tools": {}}')):
            with self.subTest(name):
                path = self.tmp / name
                if content is not None:
                    path.write_text(content, encoding="utf-8")
                result = self.run_script("--compare", str(path))
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn("--json", result.stderr)
                self.assertNotIn(str(self.tmp), result.stderr)

    def test_unknown_model_is_reported_and_not_priced(self):
        self.rollout("2026-03-10-a", [codex_usage("r1", 500, out=7, model="gpt-9-invented")])
        tool = self.tool("codex")
        self.assertEqual(tool["cost"], 0)
        self.assertEqual(tool["cost_by_model"], {})
        self.assertEqual(tool["unpriced_tokens"], {"gpt-9-invented": {"input": 500, "output": 7}})
        self.assertIn("gpt-9-invented", self.run_script().stdout)

    def test_an_unknown_models_cached_tokens_are_unpriced_input(self):
        self.rollout("2026-03-10-a", [
            codex_usage("r1", 500, cached=300, write=100, out=7, model="gpt-9-invented")])
        tool = self.tool("codex")
        self.assertEqual(tool["unpriced_tokens"], {"gpt-9-invented": {"input": 500, "output": 7}})
        self.assertEqual(tool["cost"], 0)

    def test_missing_folders_are_not_found_rather_than_errors(self):
        result = self.run_script()
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        for flag in ("--codex-home", "--claude-dir", "--agy-dir"):
            self.assertIn("not found (set %s)" % flag, result.stdout)
        self.assertEqual(self.report()["tools"]["codex"], {"found": False})

    def test_default_folders_come_from_the_environment(self):
        self.everything()
        env = {"CODEX_HOME": str(self.codex), "CLAUDE_CONFIG_DIR": str(self.claude)}
        tools = self.report(env=env, dirs=False)["tools"]
        self.assertEqual((tools["codex"]["requests"], tools["claude"]["requests"]), (1, 1))
        self.assertFalse(tools["agy"]["found"])
        os.renames(str(self.codex), str(self.home / ".codex"))
        os.renames(str(self.claude), str(self.home / ".claude"))
        os.renames(str(self.agy), str(self.home / ".gemini/antigravity-cli"))
        tools = self.report(dirs=False)["tools"]
        self.assertEqual([t["requests"] for t in tools.values()], [1, 1, 1])

    def test_tool_limits_the_report(self):
        self.everything()
        self.assertEqual(list(self.report("--tool", "claude", "--tool", "agy")["tools"]),
                         ["claude", "agy"])
        self.assertNotIn("Codex", self.run_script("--tool", "claude").stdout)

    def test_since_must_be_before_until(self):
        self.assertEqual(self.run_script("--since", "2026-03-10", "--until",
                                         "2026-03-10").returncode, 2)

    def test_malformed_lines_are_counted_and_do_not_stop_the_run(self):
        negative = codex_usage("r0", -5)
        self.rollout("2026-03-10-a", ['{"type":"token_usage_record",', negative,
                                      codex_usage("r1", 10)])
        self.transcript("s1", ['{"type":"assistant","message":{"usage":', claude_line("m1", inp=10)])
        self.transcript("s1/subagents/agent-x", [claude_line("m2", inp=10)])
        (self.claude / "projects/-invented/s1/subagents/agent-x.meta.json").write_text("{")
        result = self.run_script("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        tools = json.loads(result.stdout)["tools"]
        self.assertEqual((tools["codex"]["requests"], tools["claude"]["requests"]), (1, 2))
        self.assertIn("Codex: skipped 2 bad lines", result.stderr)
        self.assertIn("Claude Code: skipped 1 bad lines", result.stderr)
        self.assertIn("Claude Code: skipped 1 bad meta files", result.stderr)

    def test_an_unreadable_log_is_counted_and_does_not_stop_the_run(self):
        self.rollout("2026-03-10-a", [codex_usage("r1", 10)])
        self.rollout("2026-03-10-b", [codex_usage("r2", 10)])
        (self.codex / "sessions/2026/03/10/rollout-2026-03-10-b.jsonl").chmod(0)
        result = self.run_script("--json")
        self.assertEqual(json.loads(result.stdout)["tools"]["codex"]["requests"], 1)
        self.assertIn("Codex: skipped 1 unreadable files", result.stderr)

    def test_unreadable_credential_files_change_nothing(self):
        self.everything()
        before = self.run_script()
        for root in (self.codex, self.claude, self.agy):
            for name in ("auth.json", "settings.json", ".credentials.json"):
                (root / name).write_text("{}", encoding="utf-8")
                (root / name).chmod(0)
        after = self.run_script()
        self.assertEqual((after.returncode, after.stdout, after.stderr),
                         (0, before.stdout, before.stderr))


    def test_the_whole_text_report(self):
        def conversation(name, rows):
            agy_db(self.agy / "conversations" / (name + ".db"), rows,
                   {1: epoch(), 2: epoch(10), 3: epoch(1000)})

        conversation("c1", [generation(200000, out=100000, steps=(1,)),
                            generation(100000, out=10000, steps=(2,)),
                            generation(80000, 20000, 21000, steps=(3,))])
        conversation("c2", [generation(40000, 60000, 5000, label="Gemini Carbon (High)")])
        conversation("c3", [generation(7000, out=300, label="Gemini 9 Invented (Low)")])
        agy_summaries(self.agy, [("c1", "", "", stamp()), ("c2", "c1", "explorer", stamp()),
                                 ("c3", "c1", "reviewer", stamp())])
        date = json.loads(PRICES.read_text(encoding="utf-8"))["providers"]["google"]["date"]
        result = self.run_script("--tool", "agy", "--prs", "2", "--since", "2026-03-10",
                                 "--until", "2026-03-11")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout, """\
Agent usage, 2026-03-10 to before 2026-03-11 (UTC days)
Costs are API list prices, not a bill. Prices read %s.
Total cost: $3.38
Of which at assumed prices: $0.27
Cost per merged PR (2): $1.69

Antigravity
  requests          5
  main sessions     1
  subagents         2
  input tokens      507,000 (15.8%% cached)
  output tokens     136,300
  cost              $3.38 (main $3.11, subagents $0.27)
  average context   main 133,333, subagents 53,500
  compactions       1
  idle re-writes    1 (extra $0.23)
  assumed prices    $0.27 of the cost
  cost by model
    Gemini 4 Neon                  $3.11
    Gemini Carbon                  $0.27
  cost by agent role
    explorer                       $0.27
  tokens with no price (not in the cost)
    Gemini 9 Invented              input 7,000, output 300
""" % date)

    def test_model_and_role_names_are_cleaned_and_priced_by_their_raw_name(self):
        self.rollout("2026-03-10-a", [
            codex_meta("t1"),
            codex_usage("r1", 1, model=SECRETS[2] + "/gpt-9\x1b-invented"),
            codex_usage("r2", 2, model="C:\\invented\\private\\gpt-9-invented"),
            codex_usage("r3", 4, model="gpt-6.2-sol\x07"),
            codex_usage("r4", 1000)])
        roles = ("invented\\private\\rev\x07iew\ud800er", "invented/private/reviewer/", "\x01")
        for number, role in enumerate(roles):
            self.rollout("2026-03-10-b%d" % number,
                         [codex_meta("s%d" % number, "t1", role),
                          codex_usage("s%d" % number, 1000)])
        tool = self.tool("codex")
        self.assertEqual({name: t["input"] for name, t in tool["unpriced_tokens"].items()},
                         {"gpt-9-invented": 3, "gpt-6.2-sol": 4})
        self.assertEqual(list(tool["cost_by_model"]), ["gpt-6.2-sol"])
        self.assertEqual(sorted(tool["cost_by_role"]), ["(unnamed)", "reviewer"])
        self.assertAlmostEqual(tool["cost_by_role"]["reviewer"], 2 * 1000 * 2 / 1e6)
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("gpt-9-invented", "reviewer", "(unnamed)"):
            self.assertIn("    %s " % name, result.stdout)
        for part in ("private", "\x1b", "\x07", "\x01", "\\"):
            self.assertNotIn(part, result.stdout)

    def test_a_name_the_terminal_cannot_encode_does_not_stop_the_report(self):
        self.rollout("2026-03-10-a", [codex_usage("r1", 1, model="gpt-invent\u00e9")])
        result = self.run_script(env={"PYTHONIOENCODING": "ascii"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("gpt-invent?", result.stdout)


class DamageTests(UsageCase):
    def chmod(self, path, mode):
        path.chmod(mode)
        self.addCleanup(path.chmod, 0o700)

    def run_clean(self):
        """The JSON report, after checking that neither output shows a path or a traceback."""
        for args in ((), ("--json",)):
            result = self.run_script(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            for part in ("Traceback", str(self.tmp), "-invented", "rollout-"):
                self.assertNotIn(part, result.stdout + result.stderr)
        return json.loads(result.stdout), result.stderr

    def logs(self):
        self.rollout("2026-03-10-a", [codex_usage("r1", 10)])
        self.rollout("2026-03-09-a", [codex_usage("r2", 100)], "sessions/2026/03/09")
        self.transcript("s1", [claude_line("m1", inp=10)])
        write_lines(self.claude / "projects/-invented-other/s2.jsonl",
                    [claude_line("m2", inp=100)])
        agy_db(self.agy / "conversations/c1.db", [generation(10)], {1: epoch()})

    def test_unreadable_folders_are_counted_and_the_rest_is_read(self):
        day, project = "sessions/2026/03/09", "projects/-invented-other"
        # (tool, the folder that is closed, folders counted, input still read; None: not found)
        cases = (("codex", "codex", 2, None), ("codex", "codex/" + day, 1, 10),
                 ("claude", "claude", 1, None), ("claude", "claude/" + project, 1, 10),
                 ("agy", "agy", 1, None), ("agy", "agy/conversations", 1, 0))
        for number, (key, closed, counted, read) in enumerate(cases):
            with self.subTest(closed):
                self.fresh(str(number))
                self.logs()
                self.chmod(self.codex.parent / closed, 0)
                report, errors = self.run_clean()
                self.assertEqual(report["skipped"][key]["unreadable folders"], counted)
                self.assertEqual(report["tools"][key].get("input_tokens"), read)
                self.assertIn("skipped %d unreadable folders" % counted, errors)

    def test_a_folder_that_lists_but_cannot_be_entered_is_counted(self):
        self.logs()
        self.transcript("s1/subagents/agent-x", [claude_line("m3", inp=1000)])
        folder = self.claude / "projects/-invented/s1/subagents"
        (folder / "agent-x.meta.json").write_text("{}", encoding="utf-8")
        self.chmod(folder, 0o600)
        self.chmod(self.agy / "conversations", 0o600)
        report, _ = self.run_clean()
        self.assertEqual(report["tools"]["claude"]["input_tokens"], 110)
        self.assertEqual(report["skipped"]["claude"]["unreadable files"], 1)
        self.assertGreaterEqual(report["skipped"]["agy"]["unreadable databases"], 1)

    def test_a_database_link_that_loops_is_counted(self):
        self.logs()
        os.symlink("loop.db", str(self.agy / "conversations/loop.db"))
        report, _ = self.run_clean()
        self.assertEqual(report["tools"]["agy"]["requests"], 1)
        self.assertEqual(report["skipped"]["agy"], {"unreadable databases": 1})

    def test_a_count_over_ten_to_the_twelfth_makes_the_record_bad(self):
        limit = 10 ** 12
        self.rollout("2026-03-10-a", [codex_usage("r1", limit), codex_usage("r2", limit + 1),
                                      codex_usage("r3", 10 ** 400)])
        self.transcript("s1", [claude_line("m1", out=limit), claude_line("m2", out=10 ** 400)])
        agy_db(self.agy / "conversations/c1.db",
               [generation(limit), generation(limit + 1)], {1: epoch()})
        report, _ = self.run_clean()
        tools = report["tools"]
        self.assertEqual([t["requests"] for t in tools.values()], [1, 1, 1])
        self.assertEqual(report["skipped"], {
            "codex": {"bad lines": 2}, "claude": {"bad lines": 1},
            "agy": {"undecodable records": 1}})


class CompareTests(UsageCase):
    def setUp(self):
        super().setUp()
        self.base = self.tmp / "base.json"
        # $0.20 on 9 March and $0.40 on 10 March.
        self.rollout("2026-03-10-a", [codex_meta("t1"), codex_usage("r1", 100000, at=-86400),
                                      codex_usage("r2", 200000)])

    def days(self, since, until=None):
        return ["--since", "2026-03-" + since] + (["--until", "2026-03-" + until] if until else [])

    def save(self, *args, **kwargs):
        self.base.write_text(json.dumps(self.report(*args, **kwargs)), encoding="utf-8")

    def compare(self, *args, **kwargs):
        report = self.report("--compare", str(self.base), *args, **kwargs)
        compared = report["comparison"]
        compared["by_metric"] = {row["metric"]: row for row in compared["rows"]}
        return compared

    def test_shows_each_range_its_days_and_the_cost_per_day(self):
        self.save(*self.days("09", "10"))
        compared = self.compare(*self.days("10", "14"))
        self.assertEqual(compared["then"], {
            "since": "2026-03-09", "until": "2026-03-10", "days": 1, "in_progress": False,
            "tools": ["codex"]})
        self.assertEqual((compared["now"]["days"], compared["now"]["in_progress"]), (4, False))
        self.assertEqual(compared["warnings"], [])
        for metric in ("total cost per day", "Codex cost per day"):
            row = compared["by_metric"][metric]
            self.assertAlmostEqual(row["then"], 0.2)
            self.assertAlmostEqual(row["now"], 0.1)
            self.assertAlmostEqual(row["change"], -0.1)
        text = self.run_script("--compare", str(self.base), *self.days("10", "14")).stdout
        self.assertIn("then  2026-03-09 to before 2026-03-10 (days: 1)\n", text)
        self.assertIn("now   2026-03-10 to before 2026-03-14 (days: 4)\n", text)
        self.assertRegex(text, r"total cost per day +\$0\.20 +\$0\.10 +-\$0\.10")
        self.assertNotIn("WARNING", text)

    def test_an_unfinished_period_counts_only_the_days_elapsed(self):
        env = {"AGENT_USAGE_NOW": "2026-03-11T12:00:00Z"}
        cases = (("until is later than now", self.days("10", "17"), 1.5, True),
                 ("no until", self.days("10"), 1.5, True),
                 ("finished", self.days("10", "11"), 1, False),
                 ("not started", self.days("20", "27"), 0, True),
                 ("no since", [], None, True))
        for name, args, days, going in cases:
            with self.subTest(name):
                report = self.report(*args, env=env)
                self.assertEqual((report["days"], report["in_progress"]), (days, going))
        self.save(*self.days("09", "10"))
        for name, args, now in (("part week", self.days("10", "17"), 0.4 / 1.5),
                                ("not started", self.days("20", "27"), None)):
            with self.subTest(name):
                row = self.compare(*args, env=env)["by_metric"]["total cost per day"]
                if now is None:
                    self.assertIsNone(row["now"])
                else:
                    self.assertAlmostEqual(row["now"], now)
        text = self.run_script("--compare", str(self.base), *self.days("10", "17"), env=env)
        self.assertIn("(days: 1.5, still in progress)", text.stdout)

    def test_the_wall_clock_is_used_when_no_time_is_given(self):
        report = self.report(*self.days("10"), env={"AGENT_USAGE_NOW": ""})
        self.assertGreater(report["days"], 100)

    def test_warns_when_the_reports_are_not_alike(self):
        fixed, codex = self.days("10", "11"), ["--tool", "codex"]
        two = codex + ["--tool", "claude"]
        self.transcript("s1", [claude_line("m1", inp=10)])
        cases = (
            ("more tools now", codex + fixed, two + fixed,
             ["different tools (then: Codex; now: Codex, Claude Code)"]),
            ("fewer tools now", two + fixed, codex + fixed, ["different tools"]),
            ("then has no until", self.days("10"), fixed, ["'then' report"]),
            ("then has no since", ["--until", "2026-03-11"], fixed, ["'then' report"]),
            ("now has no range", fixed, [], ["'now' report"]),
            ("neither has one", [], [], ["'then' report", "'now' report"]))
        for name, then, now, expected in cases:
            with self.subTest(name):
                self.save(*then)
                warnings = self.compare(*now)["warnings"]
                self.assertEqual(len(warnings), len(expected), warnings)
                for part, warning in zip(expected, warnings):
                    self.assertIn(part, warning)
                text = self.run_script("--compare", str(self.base), *now).stdout
                self.assertEqual(text.count("WARNING: "), len(expected))

    def test_a_tool_found_in_only_one_report_is_a_difference(self):
        fixed = self.days("10", "11")
        self.save(*fixed)
        self.transcript("s1", [claude_line("m1", inp=10)])
        self.assertIn("different tools", self.compare(*fixed)["warnings"][0])

    def test_an_older_report_without_the_new_fields_still_compares(self):
        fixed = self.days("10", "11")
        cases = (("no days", {"since": "2026-03-09", "until": "2026-03-10"}, 0),
                 ("nothing but totals", {}, 1))
        for name, fields, warned in cases:
            with self.subTest(name):
                old = dict(fields, total_cost=1.0, tools={"codex": {"cost": 1.0}})
                self.base.write_text(json.dumps(old), encoding="utf-8")
                compared = self.compare(*fixed)
                self.assertEqual((compared["then"]["days"], compared["then"]["in_progress"]),
                                 (None, False))
                self.assertEqual(len(compared["warnings"]), warned)
                self.assertEqual(compared["by_metric"]["total cost"]["then"], 1.0)
                for metric in ("total cost per day", "Codex cost per day", "Codex compactions"):
                    self.assertIsNone(compared["by_metric"][metric]["then"])
                result = self.run_script("--compare", str(self.base), *fixed)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("(days: unknown)", result.stdout)


    def own_prices(self):
        """Run a copy of the script from here on, and return its price file."""
        folder = self.tmp / "copy"
        folder.mkdir()
        shutil.copy(str(SCRIPT), str(folder))
        shutil.copy(str(PRICES), str(folder))
        self.script = folder / SCRIPT.name
        return folder / PRICES.name

    def test_a_new_price_and_date_for_any_one_provider_is_warned_about(self):
        prices = self.own_prices()
        original = prices.read_text(encoding="utf-8")
        read = {name: group["date"] for name, group in json.loads(original)["providers"].items()}
        oldest = min(read.values())
        self.assertEqual(set(read.values()), {oldest})
        self.transcript("s1", [claude_line("m1", inp=1000)])
        agy_db(self.agy / "conversations/c1.db", [generation(1000)], {1: epoch()})
        fixed = self.days("10", "11")
        for provider, model in (("openai", "gpt-6.2-sol"), ("anthropic", "claude-sonnet-5-6"),
                                ("google", "Gemini 4 Neon")):
            with self.subTest(provider):
                prices.write_text(original, encoding="utf-8")
                self.save(*fixed)
                before = self.compare(*fixed)
                self.assertEqual(before["warnings"], [])
                changed = json.loads(original)
                changed["providers"][provider]["date"] = "2099-01-05"
                changed["providers"][provider]["models"][model]["input"] *= 2
                prices.write_text(json.dumps(changed), encoding="utf-8")

                report = self.report("--compare", str(self.base), *fixed)
                self.assertEqual(report["prices_date"], oldest)
                self.assertEqual(report["prices_dates"], dict(read, **{provider: "2099-01-05"}))
                rows = {row["metric"]: row for row in report["comparison"]["rows"]}
                self.assertGreater(rows["total cost"]["change"], 0)
                warnings = report["comparison"]["warnings"]
                self.assertEqual(len(warnings), 1, warnings)
                self.assertIn("(%s: then %s, now 2099-01-05), " % (provider, read[provider]),
                              warnings[0])
                text = self.run_script("--compare", str(self.base), *fixed).stdout
                self.assertIn("WARNING: " + warnings[0], text)
                header = ", ".join("%s %s" % (name, "2099-01-05" if name == provider else day)
                                   for name, day in read.items())
                self.assertIn("Prices read %s.\n" % header, text)

    def test_a_provider_in_only_one_report_is_a_difference(self):
        prices = self.own_prices()
        original = prices.read_text(encoding="utf-8")
        day = json.loads(original)["providers"]["openai"]["date"]
        more = json.loads(original)
        more["providers"]["invented"] = {"date": day, "models": {}}
        more = json.dumps(more)
        fixed = self.days("10", "11")
        for name, then, now, expected in (
                ("only then", more, original, "(invented: then %s, now none)" % day),
                ("only now", original, more, "(invented: then none, now %s)" % day)):
            with self.subTest(name):
                prices.write_text(then, encoding="utf-8")
                self.save(*fixed)
                prices.write_text(now, encoding="utf-8")
                warnings = self.compare(*fixed)["warnings"]
                self.assertEqual(len(warnings), 1, warnings)
                self.assertIn(expected, warnings[0])

    def test_a_report_with_one_price_date_had_it_for_every_provider(self):
        prices = self.own_prices()
        fixed = self.days("10", "11")
        self.save(*fixed)
        saved = json.loads(self.base.read_text(encoding="utf-8"))
        day = saved.pop("prices_date")
        del saved["prices_dates"]
        mixed = json.loads(prices.read_text(encoding="utf-8"))
        mixed["providers"]["google"]["date"] = "2099-01-05"
        original, mixed = prices.read_text(encoding="utf-8"), json.dumps(mixed)
        every = ["%s: then 2000-01-01, now %s" % (name, day)
                 for name in ("anthropic", "google", "openai")]
        cases = (("same date", day, original, None),
                 ("another date", "2000-01-01", original, "; ".join(every)),
                 ("one provider since", day, mixed, "google: then %s, now 2099-01-05" % day),
                 ("no date at all", None, mixed, None))
        for name, single, now, expected in cases:
            with self.subTest(name):
                older = dict(saved, prices_date=single) if single else saved
                self.base.write_text(json.dumps(older), encoding="utf-8")
                prices.write_text(now, encoding="utf-8")
                warnings = self.compare(*fixed)["warnings"]
                self.assertEqual(len(warnings), bool(expected), warnings)
                if expected:
                    self.assertIn("different dates (%s), " % expected, warnings[0])


class PriceFileTests(unittest.TestCase):
    def test_every_model_has_its_keys_a_source_and_a_date(self):
        providers = json.loads(PRICES.read_text(encoding="utf-8"))["providers"]
        every = {name: price for p in providers.values() for name, price in p["models"].items()}
        for provider, group in providers.items():
            self.assertTrue(group["source"].startswith("https://"), provider)
            self.assertRegex(group["date"], r"^\d{4}-\d\d-\d\d$")
            need = {"input", "cached", "output"} | ({"write"} if provider != "google" else set())
            for name, price in group["models"].items():
                with self.subTest(model=name):
                    if "same_as" in price:
                        self.assertNotIn("same_as", every[price["same_as"]])
                        continue
                    self.assertLessEqual(need, set(price))
                    self.assertEqual(provider == "anthropic", "write_1h" in price)
                    if "long" in price:
                        self.assertLessEqual(need | {"over"}, set(price["long"]))
                        self.assertEqual("write_1h" in price, "write_1h" in price["long"])

    def test_listed_prices(self):
        providers = json.loads(PRICES.read_text(encoding="utf-8"))["providers"]
        got = {}
        for group in providers.values():
            for name, price in group["models"].items():
                if "same_as" in price:
                    got[name] = (price["same_as"], price.get("assumed", False))
                    continue
                for suffix, part in (("", price), (" long", price.get("long"))):
                    if part:
                        got[name + suffix] = tuple(part[k] for k in (
                            "over", "input", "cached", "write", "write_1h", "output") if k in part)
        astra, astra_long = (8, 0.4, 10, 40), (272000, 16, 0.8, 20, 60)
        sol, sol_long = (2, 0.1, 2.5, 10), (272000, 4, 0.2, 5, 15)
        opus, sonnet = (4, 0.2, 5, 8, 20), (2, 0.1, 2.5, 4, 10)
        small = (1.5, 0.075, 7.5)
        self.assertEqual(got, {
            "gpt-6.3-astra": astra, "gpt-6.3-astra long": astra_long,
            "gpt-6.2-astra": astra, "gpt-6.2-astra long": astra_long,
            "gpt-6.2-sol": sol, "gpt-6.2-sol long": sol_long,
            "gpt-6.1-sol": sol, "gpt-6.1-sol long": sol_long,
            "gpt-6.1-terra": (1, 0.05, 1.25, 5), "gpt-6.1-terra long": (272000, 2, 0.1, 2.5, 7.5),
            "gpt-6-luna": (0.1, 0.01, 0.125, 0.5),
            "gpt-6-luna long": (272000, 0.2, 0.02, 0.25, 0.75),
            "claude-fable-5-2": (8, 0.2, 10, 16, 40), "claude-fable-5-1": (10, 0.25, 12.5, 20, 50),
            "claude-opus-5-6": opus, "claude-opus-5-5": opus,
            "claude-opus-4-8": (5, 0.5, 6.25, 10, 25),
            "claude-sonnet-5-6": sonnet, "claude-sonnet-5-5": sonnet,
            "claude-sonnet-5": (2, 0.2, 2.5, 4, 10),
            "claude-haiku-5-5": (0.1, 0.01, 0.125, 0.2, 0.5),
            "claude-haiku-5-5 long": (100000, 0.5, 0.05, 0.625, 1, 2.5),
            "Gemini 4 Neon": (3, 0.15, 15), "Gemini 4 Carbon": (4, 0.2, 20),
            "Gemini 4 Hydrogen": small, "Gemini Helium": small,
            "Gemini Neon": ("Gemini 4 Neon", True), "Gemini Carbon": ("Gemini 4 Carbon", True),
            "Gemini Hydrogen": ("Gemini 4 Hydrogen", True),
            "Claude Opus 5.5": ("claude-opus-5-5", False),
            "Claude Sonnet 5.5": ("claude-sonnet-5-5", False),
        })


if __name__ == "__main__":
    unittest.main()
