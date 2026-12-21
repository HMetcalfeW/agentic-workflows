#!/usr/bin/env python3
"""Report what Codex, Claude Code and Antigravity CLI sessions cost at API list prices.

  scripts/agent-usage.py [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--tool codex|claude|agy]...
                         [--prs N] [--json] [--compare FILE]
                         [--codex-home DIR] [--claude-dir DIR] [--agy-dir DIR]

Reads local session logs, writes only to stdout and stderr, and prints no titles or paths.
See docs/usage.md. Standard library only; runs on Python 3.9+.
"""
import argparse
import json
import os
import re
import sqlite3
import stat
import sys
import time
from collections import Counter, defaultdict, namedtuple
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

PRICES = Path(__file__).resolve().parent / "agent-usage-prices.json"
SUMMARIES = "conversation_summaries.db"
TOOLS = {"codex": "Codex", "claude": "Claude Code", "agy": "Antigravity"}
DIR_FLAGS = {"codex": "--codex-home", "claude": "--claude-dir", "agy": "--agy-dir"}
NOTE = "Costs are API list prices, not a bill."
MAX_TOKENS = 10 ** 12  # no request holds more; a larger count is damage
MAX_TIME = 4102444800  # the year 2100 in epoch seconds; a later time in a log is damage
COMPACT_OVER = 80000
IDLE_SECONDS = 300
IDLE_OVER = 20000
BAD_RECORD = (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError,
              RecursionError)

# new, cached, write (5 or 30 minutes) and write_1h are disjoint parts of the input.
Request = namedtuple("Request", "thread sub role model ts new cached write write_1h output")


def context(req):
    return req.new + req.cached + req.write + req.write_1h


# ---------------------------------------------------------------- parsing

def count(value):
    if value is None:
        return 0
    if type(value) is not int or not 0 <= value <= MAX_TOKENS:
        raise ValueError("not a token count")
    return value


def epoch(text):
    text = re.sub(r"\.(\d+)", lambda m: "." + m[1][:6].ljust(6, "0"), text.replace("Z", "+00:00"))
    when = datetime.fromisoformat(text)
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


def plausible(seconds):
    """`seconds` as a float if a request could have been made then, else None (NaN included)."""
    return float(seconds) if 0 < seconds < MAX_TIME else None


def current_time():
    """Epoch seconds now; AGENT_USAGE_NOW (an ISO time) fixes it for tests."""
    fixed = os.environ.get("AGENT_USAGE_NOW")
    return epoch(fixed) if fixed else time.time()


def model_id(name):
    return re.sub(r"(?:\[1m\]|-\d{8})+$", "", name)


def dig(value, *keys):
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def text_or_none(value):
    return value if isinstance(value, str) and value else None


def shown(name):
    """A model or role name as printed: no control characters and no folders."""
    name = "".join(c for c in name if c.isprintable())
    return re.split(r"[/\\]", name.rstrip("/\\"))[-1] or "(unnamed)"


def is_folder(path, skipped):
    try:
        return stat.S_ISDIR(path.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        skipped["unreadable folders"] += 1
        return False


def find(folder, suffix, skipped, deep=True):
    """Files under `folder` ending in `suffix`; a folder that cannot be listed is counted."""
    def failed(_error):
        skipped["unreadable folders"] += 1

    for base, folders, names in os.walk(folder, onerror=failed):
        if not deep:
            folders.clear()
        yield from (Path(base, name) for name in names if name.endswith(suffix))


def lines(path, skipped):
    try:
        with open(path, "rb") as handle:
            yield from handle
    except OSError:
        skipped["unreadable files"] += 1


def codex_request(entry, meta):
    payload, usage = entry["payload"], entry["payload"]["usage"]
    cached = count(usage.get("cached_input_tokens"))
    write = count(usage.get("cache_write_input_tokens"))
    # input_tokens includes both the cached and the written tokens.
    new = count(usage["input_tokens"]) - cached - write
    if new < 0:
        raise ValueError("more cached and written tokens than input")
    thread, sub, role = meta
    return Request(thread, sub, role, model_id(payload["model"]), epoch(entry["timestamp"]), new,
                   cached, write, 0, count(usage["output_tokens"]))


def read_codex(home, skipped, _notes):
    roots = [root for root in (home / "sessions", home / "archived_sessions")
             if is_folder(root, skipped)]
    if not roots:
        return None
    found = {}
    # A name starts with its creation time, so a parent is read before a child that copied it.
    paths = (path for root in roots for path in find(root, ".jsonl", skipped))
    for path in sorted(paths, key=lambda p: (p.name, str(p))):
        meta = None
        for number, line in enumerate(lines(path, skipped)):
            if b'"token_usage_record"' not in line and (meta or b'"session_meta"' not in line):
                continue
            try:
                entry = json.loads(line)
                if entry["type"] == "session_meta" and not meta:
                    payload = entry["payload"]
                    role = dig(payload, "source", "subagent", "thread_spawn", "agent_role")
                    meta = (text_or_none(payload.get("id")) or str(path),
                            bool(payload.get("parent_thread_id")), text_or_none(role))
                elif entry["type"] == "token_usage_record":
                    req = codex_request(entry, meta or (str(path), False, None))
                    key = entry["payload"].get("response_id") or (str(path), number)
                    found.setdefault(key, req)
            except BAD_RECORD:
                skipped["bad lines"] += 1
    return list(found.values())


def claude_role(path, skipped):
    meta = path.with_name(path.stem + ".meta.json")
    try:
        if not meta.is_file():
            return None
        return text_or_none(json.loads(meta.read_bytes()).get("agentType"))
    except (OSError,) + BAD_RECORD:
        skipped["bad meta files"] += 1
        return None


def claude_request(entry, thread, sub, role):
    usage = entry["message"]["usage"]
    split = usage.get("cache_creation") or {}
    hour = count(split.get("ephemeral_1h_input_tokens"))
    # Writes the split does not cover are priced as 5-minute writes.
    five = max(count(usage.get("cache_creation_input_tokens")) - hour,
               count(split.get("ephemeral_5m_input_tokens")))
    return Request(thread, sub, role, model_id(entry["message"]["model"]),
                   epoch(entry["timestamp"]), count(usage.get("input_tokens")),
                   count(usage.get("cache_read_input_tokens")), five, hour,
                   count(usage.get("output_tokens")))


def read_claude(root, skipped, _notes):
    projects = root / "projects"
    if not is_folder(projects, skipped):
        return None

    def in_subagents(path):
        return "subagents" in path.relative_to(projects).parts[:-1]

    found = {}
    # Main transcripts come first, so a response that is in both belongs to the main session.
    for path in sorted(find(projects, ".jsonl", skipped), key=lambda p: (in_subagents(p), p)):
        sub = in_subagents(path)
        role = claude_role(path, skipped) if sub else None
        for number, line in enumerate(lines(path, skipped)):
            if b'"usage"' not in line or b'"assistant"' not in line:
                continue
            try:
                entry = json.loads(line)
                if (entry.get("type") != "assistant" or not dig(entry, "message", "usage")
                        or entry["message"]["model"] == "<synthetic>"):
                    continue
                req = claude_request(entry, str(path), sub, role)
                ids = (entry["message"].get("id"), entry.get("requestId"))
                key = ids if any(ids) else (str(path), number)
                seen = found.setdefault(key, req)
                if req.output > seen.output:  # the first line keeps its place and time
                    found[key] = seen._replace(new=req.new, cached=req.cached, write=req.write,
                                               write_1h=req.write_1h, output=req.output)
            except BAD_RECORD:
                skipped["bad lines"] += 1
    return list(found.values())


def varint(data, pos):
    value = shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def decode(data):
    """Protobuf wire format without a schema: {field number: [int or bytes, ...]}."""
    out, pos = {}, 0
    while pos < len(data):
        tag, pos = varint(data, pos)
        number, wire = tag >> 3, tag & 7
        if wire == 0:
            value, pos = varint(data, pos)
        else:
            if wire == 2:
                size, pos = varint(data, pos)
            elif wire in (1, 5):
                size = 8 if wire == 1 else 4
            else:
                raise ValueError("unsupported wire type")
            value, pos = data[pos:pos + size], pos + size
        if not number or pos > len(data):
            raise ValueError("truncated or invalid field")
        out.setdefault(number, []).append(value)
    return out


def last(message, number, default=None):
    return message[number][-1] if number in message else default


def step_time(db, packed):
    """Epoch seconds of the first of a generation's steps that has one."""
    steps = []
    for value in packed:
        if isinstance(value, int):
            steps.append(value)
            continue
        pos = 0
        while pos < len(value):
            step, pos = varint(value, pos)
            steps.append(step)
    for step in steps:
        row = db.execute("select metadata from steps where idx = ?", (step,)).fetchone()
        try:
            seconds = last(decode(last(decode(row[0]), 1)), 1) if row else None
            if seconds and plausible(seconds):
                return float(seconds)
        except BAD_RECORD:
            continue
    return None


def summary_time(value):
    try:
        if not isinstance(value, (int, float)):
            return plausible(epoch(value))
        if value >= 1e20:  # beyond nanoseconds; infinity would never scale down
            return None
        while value > 1e11:  # milliseconds or finer
            value /= 1000
        return plausible(value)
    except BAD_RECORD:
        return None


def open_db(path):
    # Path.resolve raises on a symlink loop before 3.13; realpath leaves SQLite to report it.
    uri = Path(os.path.realpath(path)).as_uri()
    return closing(sqlite3.connect(uri + "?immutable=1", uri=True))


def has_wal(path):
    try:
        return path.with_name(path.name + "-wal").stat().st_size > 0
    except OSError:
        return False


def agy_summaries(root, skipped):
    """({conversation: (parent, agent name, last modified)}, whether its -wal holds data)."""
    for path in (root / SUMMARIES, root / "conversations" / SUMMARIES):
        try:
            if not path.is_file():
                continue
            with open_db(path) as db:
                rows = db.execute("select conversation_id, parent_conversation_id, agent_name, "
                                  "last_modified_time from conversation_summaries")
                return {row[0]: row[1:] for row in rows}, has_wal(path)
        except (OSError, sqlite3.Error):
            skipped["unreadable databases"] += 1
    return {}, False


def generation(data):
    """(packed step indexes, model label, new, cached, output) of one gen_metadata row.

    The last three are None when its usage message holds no token count.
    """
    top = decode(data)
    body = decode(last(top, 1))
    usage = decode(last(body, 4))
    label = last(body, 21, b"(no model)").decode("utf-8")
    new, cached, output = ((count(last(usage, field)) for field in (2, 5, 3))
                           if {2, 3, 5} & usage.keys() else (None, None, None))
    return top.get(2, []), model_id(label.split(" (")[0]), new, cached, output


def read_conversation(path, summary, skipped):
    parent, name, modified = summary
    earlier, seen = None, set()
    with open_db(path) as db:
        for (data,) in db.execute("select data from gen_metadata order by idx"):
            try:
                steps, model, new, cached, output = generation(data)
                if steps and data in seen:  # the same steps and usage, stored twice
                    continue
                seen.add(data)
                # Taken before the skip: a later record with no time of its own may need it.
                earlier = step_time(db, steps) or earlier
                if new is None:  # a request that ended without using tokens
                    skipped["records with no token counts"] += 1
                    continue
                ts = earlier or summary_time(modified)
                if ts is None:
                    raise ValueError("no timestamp")
                yield Request(path.stem, bool(parent), text_or_none(name), model, ts, new, cached,
                              0, 0, output)
            except BAD_RECORD:
                skipped["undecodable records"] += 1


def read_agy(root, skipped, notes):
    folder = root / "conversations"
    if not is_folder(folder, skipped):
        return None
    summaries, wal = agy_summaries(root, skipped)
    found, wal = [], int(wal)
    for path in sorted(find(folder, ".db", skipped, deep=False)):
        if path.name == SUMMARIES:
            continue
        wal += has_wal(path)
        try:
            found += read_conversation(path, summaries.get(path.stem, (None, None, None)), skipped)
        except sqlite3.Error:
            skipped["unreadable databases"] += 1
    if wal:
        notes.append("%d Antigravity database(s) have a non-empty -wal file; their newest "
                     "requests may be missing." % wal)
    return found


READERS = {"codex": read_codex, "claude": read_claude, "agy": read_agy}


# ---------------------------------------------------------------- pricing

def load_prices(path=PRICES):
    """Return ({provider: date its prices were read}, {model or label: price})."""
    providers = json.loads(path.read_text(encoding="utf-8"))["providers"]
    models = {name: price for p in providers.values() for name, price in p["models"].items()}
    for name, price in list(models.items()):
        if "same_as" in price:
            models[name] = dict(models[price["same_as"]], assumed=price.get("assumed", False))
    return {name: p["date"] for name, p in providers.items()}, models


def rates(price, size):
    """(input, cached, write, write_1h, output) for a request with `size` tokens of context."""
    long = price.get("long")
    if long and size > long["over"]:
        price = long
    write = price.get("write", price["input"])
    return price["input"], price["cached"], write, price.get("write_1h", write), price["output"]


def cost(req, price):
    p_in, p_cached, p_write, p_hour, p_out = rates(price, context(req))
    return (req.new * p_in + req.cached * p_cached + req.write * p_write
            + req.write_1h * p_hour + req.output * p_out) / 1e6


def idle_extra(before, req, price):
    """What re-sending the earlier context cost above reading it from the cache."""
    uncached = req.new + req.write + req.write_1h
    resent = max(min(before, context(req)) - req.cached, 0)
    if not resent:
        return 0.0
    p_in, p_cached, p_write, p_hour, _ = rates(price, context(req))
    paid = (req.new * p_in + req.write * p_write + req.write_1h * p_hour) / uncached
    return resent * (paid - p_cached) / 1e6


def event(prev, req):
    before, after = context(prev), context(req)
    if before > COMPACT_OVER and after * 5 < before * 3:
        return "compaction"
    if (req.ts - prev.ts > IDLE_SECONDS and before > IDLE_OVER and after * 5 >= before * 3
            and req.cached * 2 < before):
        return "idle"
    return None


def summarize(requests, prices, since, until):
    threads = defaultdict(list)
    for req in requests:
        if req.ts < until:
            threads[req.thread].append(req)
    sessions, requests_by, context_by, cost_by = (Counter(), Counter(), Counter(), Counter())
    by_model, by_role, tokens, unpriced = Counter(), Counter(), Counter(), {}
    compactions = idle = 0
    extra = assumed = 0.0
    for history in threads.values():
        history.sort(key=lambda r: r.ts)
        kinds = set()
        # Requests before `since` still serve as the predecessor of the first one in range.
        for prev, req in zip([None] + history, history):
            if req.ts < since:
                continue
            kind = "subagent" if req.sub else "main"
            kinds.add(kind)
            price = prices.get(req.model)
            requests_by[kind] += 1
            context_by[kind] += context(req)
            tokens.update(input=context(req), cached=req.cached, output=req.output)
            happened = event(prev, req) if prev else None
            compactions += happened == "compaction"
            idle += happened == "idle"
            if price is None:
                missing = unpriced.setdefault(shown(req.model), {"input": 0, "output": 0})
                missing["input"] += context(req)
                missing["output"] += req.output
                continue
            spent = cost(req, price)
            cost_by[kind] += spent
            by_model[shown(req.model)] += spent
            if req.role:
                by_role[shown(req.role)] += spent
            if price.get("assumed"):
                assumed += spent
            if happened == "idle":
                extra += idle_extra(context(prev), req, price)
        sessions.update(kinds)
    kinds = ("main", "subagent")
    return {
        "found": True,
        "requests": sum(requests_by.values()),
        "sessions": {k: sessions[k] for k in kinds},
        "input_tokens": tokens["input"],
        "cached_share": tokens["cached"] / tokens["input"] if tokens["input"] else None,
        "output_tokens": tokens["output"],
        "cost": sum(cost_by.values()),
        "cost_split": {k: cost_by[k] for k in kinds},
        "average_context": {k: context_by[k] / requests_by[k] if requests_by[k] else None
                            for k in kinds},
        "compactions": compactions,
        "idle_rewrites": {"count": idle, "extra_cost": extra},
        "cost_by_model": dict(by_model.most_common()),
        "cost_by_role": dict(by_role.most_common()),
        "unpriced_tokens": unpriced,
        "assumed_cost": assumed,
    }


def number(value):
    return value if type(value) in (int, float) else None


def span(report) -> dict:
    """What a report covers. An older report may lack any of these fields."""
    return {"since": report.get("since"), "until": report.get("until"),
            "days": number(report.get("days")), "in_progress": bool(report.get("in_progress")),
            "tools": [k for k, tool in report["tools"].items() if dig(tool, "found") is not False]}


def mismatches(then, now):
    out = []
    if set(then["tools"]) != set(now["tools"]):
        names = [", ".join(TOOLS.get(k) or str(k) for k in side["tools"]) or "none"
                 for side in (then, now)]
        out.append("the reports cover different tools (then: %s; now: %s), so their totals do not "
                   "compare." % tuple(names))
    for name, side in (("then", then), ("now", now)):
        if not (side["since"] and side["until"]):
            out.append("the '%s' report has no fixed --since and --until, so the periods may not "
                       "match." % name)
    return out


def per_day(report, path):
    spent, days = number(dig(report, *path)), number(report.get("days"))
    return spent / days if spent is not None and days and days > 0 else None


def price_warnings(then, now):
    """`then` is an earlier report; `now` is {provider: date} for this one."""
    old = then.get("prices_dates")
    if not isinstance(old, dict):
        # A report with a single date had it for every provider.
        single = then.get("prices_date")
        old = dict.fromkeys(now, single) if single else None
    if old is None:
        return []
    changed = ["%s: then %s, now %s" % (name, old.get(name, "none"), now.get(name, "none"))
               for name in sorted(set(old) | set(now)) if old.get(name) != now.get(name)]
    if not changed:
        return []
    return ["the reports used prices read on different dates (%s), so a change in cost may be a "
            "change in price." % "; ".join(changed)]


def comparison(then, now):
    # (label, where the value is in a report, whether to divide it by the report's days)
    metrics: list = [("total cost", ("total_cost",), False),
                     ("total cost per day", ("total_cost",), True),
                     ("cost per PR", ("cost_per_pr",), False)]
    for key, title in TOOLS.items():
        if key in then["tools"] or key in now["tools"]:
            for label, path, daily in (
                    ("cost", ("cost",), False), ("cost per day", ("cost",), True),
                    ("average main context", ("average_context", "main"), False),
                    ("compactions", ("compactions",), False),
                    ("idle re-write cost", ("idle_rewrites", "extra_cost"), False)):
                metrics.append(("%s %s" % (title, label), ("tools", key) + path, daily))
    rows = []
    for label, path, daily in metrics:
        old, new = (per_day(r, path) if daily else number(dig(r, *path)) for r in (then, now))
        change = None if old is None or new is None else new - old
        rows.append({"metric": label, "then": old, "now": new, "change": change})
    spans = span(then), span(now)
    warnings = mismatches(*spans) + price_warnings(then, now["prices_dates"])
    return {"then": spans[0], "now": spans[1], "warnings": warnings, "rows": rows}


# ---------------------------------------------------------------- printing

def money(value):
    return "$%.2f" % value


def whole(value):
    return "n/a" if value is None else "{:,.0f}".format(value)


def period(report):
    since, until = report.get("since"), report.get("until")
    return "%s to %s" % (since or "the first log", "before %s" % until if until else "now")


def table(title, values):
    return ["  " + title] + ["    %-30s %s" % row for row in values] if values else []


def tool_lines(key, tool):
    if not tool["found"]:
        return ["%s: not found (set %s)" % (TOOLS[key], DIR_FLAGS[key])]
    split, average, idle = tool["cost_split"], tool["average_context"], tool["idle_rewrites"]
    share = tool["cached_share"]
    rows = [
        ("requests", whole(tool["requests"])),
        ("main sessions", whole(tool["sessions"]["main"])),
        ("subagents", whole(tool["sessions"]["subagent"])),
        ("input tokens", whole(tool["input_tokens"])
         + ("" if share is None else " (%.1f%% cached)" % (100 * share))),
        ("output tokens", whole(tool["output_tokens"])),
        ("cost", "%s (main %s, subagents %s)"
         % (money(tool["cost"]), money(split["main"]), money(split["subagent"]))),
        ("average context", "main %s, subagents %s"
         % (whole(average["main"]), whole(average["subagent"]))),
        ("compactions", whole(tool["compactions"])),
        ("idle re-writes", "%d (extra %s)" % (idle["count"], money(idle["extra_cost"]))),
    ]
    if tool["assumed_cost"]:
        rows.append(("assumed prices", "%s of the cost" % money(tool["assumed_cost"])))
    unpriced = [(name, "input %s, output %s" % (whole(t["input"]), whole(t["output"])))
                for name, t in sorted(tool["unpriced_tokens"].items())]
    return ([TOOLS[key]] + ["  %-18s%s" % row for row in rows]
            + table("cost by model", [(n, money(v)) for n, v in tool["cost_by_model"].items()])
            + table("cost by agent role", [(n, money(v)) for n, v in tool["cost_by_role"].items()])
            + table("tokens with no price (not in the cost)", unpriced))


def cell(value, dollars, signed):
    if value is None:
        return "n/a"
    sign = "+" if signed and value > 0 else "-" if value < 0 else ""
    return sign + (money if dollars else whole)(abs(value))


def span_line(name, side):
    days = "unknown" if side["days"] is None else "%g" % round(side["days"], 2)
    going = ", still in progress" if side["in_progress"] else ""
    return "  %-5s %s (days: %s%s)" % (name, period(side), days, going)


def compare_lines(compared):
    row_format = "  %-36s %14s %14s %14s"
    out = (["Comparison", span_line("then", compared["then"]), span_line("now", compared["now"])]
           + ["WARNING: " + warning for warning in compared["warnings"]]
           + [row_format % ("", "then", "now", "change")])
    for row in compared["rows"]:
        dollars = "cost" in row["metric"]
        out.append(row_format % (row["metric"], cell(row["then"], dollars, False),
                                 cell(row["now"], dollars, False),
                                 cell(row["change"], dollars, True)))
    return out


def prices_read(dates):
    if len(set(dates.values())) == 1:
        return next(iter(dates.values()))
    return ", ".join("%s %s" % pair for pair in dates.items())


def render(report):
    out = ["Agent usage, %s (UTC days)" % period(report),
           "%s Prices read %s." % (NOTE, prices_read(report["prices_dates"])),
           "Total cost: %s" % money(report["total_cost"])]
    if report["assumed_cost"]:
        out.append("Of which at assumed prices: %s" % money(report["assumed_cost"]))
    if report["prs"]:
        out.append("Cost per merged PR (%d): %s" % (report["prs"], money(report["cost_per_pr"])))
    for key, tool in report["tools"].items():
        out += [""] + tool_lines(key, tool)
    if report["notes"]:
        out += [""] + ["Note: " + note for note in report["notes"]]
    if "comparison" in report:
        out += [""] + compare_lines(report["comparison"])
    return "\n".join(line.rstrip() for line in out)


# ---------------------------------------------------------------- command

def positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Report agent cost at API list prices.")
    parser.add_argument("--since", type=date.fromisoformat, help="first UTC day counted")
    parser.add_argument("--until", type=date.fromisoformat, help="first UTC day not counted")
    parser.add_argument("--tool", action="append", choices=list(TOOLS), help="repeatable")
    parser.add_argument("--prs", type=positive, help="merged PRs, for cost per PR")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--compare", metavar="FILE", help="an earlier --json report")
    home = Path.home()
    parser.add_argument("--codex-home", type=Path,
                        default=Path(os.environ.get("CODEX_HOME") or home / ".codex"))
    parser.add_argument("--claude-dir", type=Path,
                        default=Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude"))
    parser.add_argument("--agy-dir", type=Path, default=home / ".gemini" / "antigravity-cli")
    args = parser.parse_args(argv)
    if args.since and args.until and args.since >= args.until:
        parser.error("--since must be before --until")
    return args


def midnight(value, default):
    if value is None:
        return default
    return datetime(value.year, value.month, value.day, tzinfo=timezone.utc).timestamp()


def load_baseline(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data["tools"], dict) or number(data["total_cost"]) is None:
            raise ValueError("not a report")
    except (OSError,) + BAD_RECORD:
        raise SystemExit("agent-usage: --compare needs a readable report saved with --json")
    return data


def build_report(args):
    prices_dates, prices = load_prices()
    since = midnight(args.since, float("-inf"))
    until = midnight(args.until, float("inf"))
    dirs = {"codex": args.codex_home, "claude": args.claude_dir, "agy": args.agy_dir}
    tools, notes, skipped = {}, [], {}
    for key in TOOLS:
        if args.tool and key not in args.tool:
            continue
        bad = Counter()
        requests = READERS[key](dirs[key], bad, notes)
        tools[key] = ({"found": False} if requests is None
                      else summarize(requests, prices, since, until))
        if bad:
            skipped[key] = dict(bad)
    total = sum(t.get("cost", 0) for t in tools.values())
    now = current_time()
    return {
        "note": NOTE,
        "prices_date": min(prices_dates.values()),
        "prices_dates": prices_dates,
        "since": args.since and args.since.isoformat(),
        "until": args.until and args.until.isoformat(),
        # Only the time that has passed, so an unfinished period is not flattered.
        "days": max(min(until, now) - since, 0) / 86400 if args.since else None,
        "in_progress": now < until,
        "total_cost": total,
        "assumed_cost": sum(t.get("assumed_cost", 0) for t in tools.values()),
        "prs": args.prs,
        "cost_per_pr": total / args.prs if args.prs else None,
        "tools": tools,
        "notes": notes,
        "skipped": skipped,
    }


def main(argv=None):
    args = parse_args(argv)
    # A name the terminal's encoding cannot write is printed with "?" in its place.
    sys.stdout.reconfigure(errors="replace")
    baseline = load_baseline(args.compare) if args.compare else None
    report = build_report(args)
    if baseline:
        report["comparison"] = comparison(baseline, report)
    print(json.dumps(report, indent=2) if args.json else render(report))
    for key, bad in report["skipped"].items():
        for what, total in bad.items():
            print("agent-usage: %s: skipped %d %s" % (TOOLS[key], total, what), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
