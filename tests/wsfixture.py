"""Shared fixtures for the ws tests: a temp queue, stub ps and lsof, and a CLI runner.

The stubs print the contents of the file named by WS_FAKE_PS or WS_FAKE_LSOF and exit 1 with no
output when the variable is unset, which is the "could not tell" case. The ps stub also prints a
row for its parent (the ws process under test) unless WS_FAKE_PS_NOSELF is set, because a real ps
always lists the caller and ws treats a table without it as partial. bin/ws never reads these
variables; only the stubs do.

WS_TEST_BIN points the suite at another copy of ws, to show that a test fails on the old code.
"""
import collections
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.environ.get("WS_TEST_BIN") or os.path.join(REPO, "bin", "ws")
STUB = '#!/bin/sh\n[ -n "${%s:-}" ] && cat "$%s"\n'
PS_STUB = ('#!/bin/sh\n[ -n "${WS_FAKE_PS:-}" ] || exit 1\ncat "$WS_FAKE_PS"\n'
           '[ -n "${WS_FAKE_PS_NOSELF:-}" ] && exit 0\n'
           'grep -q "[^[:space:]]" "$WS_FAKE_PS" && echo "$PPID 100 Tue Dec  8 12:30:00 2026 python3 ws"\n'
           'exit 0\n')
# 100 (zsh) is a child of 200 (claude); tests set WS_PARENT_PID=100.
PS_DEFAULT = ("100   200 Tue Dec  8 12:28:33 2026 -zsh\n"
              "200     1 Tue Dec  8 12:28:32 2026 claude\n")
LSOF_DEFAULT = "p1\nfcwd\nn/\n"
GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
Result = collections.namedtuple("Result", "code out err")


def item_text(iid, title=None, state="queued", owner="", next_step="Do the thing.", **fields):
    keys = collections.OrderedDict([("branch", ""), ("worktree", ""), ("pr", ""),
                                    ("depends_on", "[]"), ("plan", "")])
    keys.update(fields)
    lines = ["---", "id: " + iid, "title: " + (title or "Title of " + iid), "state: " + state,
             "owner:" + (" " + owner if owner else "")]
    lines += ["%s:%s" % (k, " " + v if v else "") for k, v in keys.items()]
    lines += ["updated: 2026-12-01 10:00", "---", "## Goal", "Goal text.", "## Next step"]
    lines += [next_step] if next_step else []
    lines += ["## Acceptance", "Acceptance text.", "## Log", "- 2026-12-01 10:00 agent-a: created"]
    return "\n".join(lines) + "\n"


class WsCase(unittest.TestCase):
    auto_board = True

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="ws-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "repo")
        self.q = os.path.join(self.root, ".workstreams")
        for sub in ("items", "claims", "archive"):
            os.makedirs(os.path.join(self.q, sub))
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.stubs = os.path.join(self.tmp, "stubs")
        os.makedirs(self.stubs)
        for name, var in (("ps", "WS_FAKE_PS"), ("lsof", "WS_FAKE_LSOF")):
            path = os.path.join(self.stubs, name)
            with open(path, "w") as handle:
                handle.write(PS_STUB if name == "ps" else STUB % (var, var))
            os.chmod(path, 0o755)
        self.ps_file = os.path.join(self.tmp, "ps.txt")
        self.lsof_file = os.path.join(self.tmp, "lsof.txt")
        self.use_ps(PS_DEFAULT)
        self.use_lsof(LSOF_DEFAULT)
        if self.auto_board:
            self.assertEqual(self.ws("board").code, 0)

    # -- probes

    def use_ps(self, text):
        self._ps = text
        if text is not None:
            self.write_abs(self.ps_file, text)

    def use_lsof(self, text):
        self._lsof = text
        if text is not None:
            self.write_abs(self.lsof_file, text)

    # -- running ws

    def env(self, extra=None):
        env = dict(os.environ)
        for name in ("WS_QUEUE", "WS_AGENT", "CLAUDECODE", "CODEX_SANDBOX", "WS_LOCK_TIMEOUT"):
            env.pop(name, None)
        env.update({"HOME": self.home, "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_SYSTEM": os.devnull, "WS_PARENT_PID": "100",
                    "PATH": self.stubs + os.pathsep + os.environ.get("PATH", "")})
        env.pop("WS_FAKE_PS", None)
        env.pop("WS_FAKE_LSOF", None)
        env.pop("WS_FAKE_PS_NOSELF", None)
        if self._ps is not None:
            env["WS_FAKE_PS"] = self.ps_file
        if self._lsof is not None:
            env["WS_FAKE_LSOF"] = self.lsof_file
        env.update(extra or {})
        return {k: v for k, v in env.items() if v is not None}

    def ws(self, *args, **kw):
        as_name = kw.pop("as_name", "agent-a")
        queue = kw.pop("queue", True)
        env = self.env(kw.pop("env", None))
        argv = [sys.executable, WS] + list(args)
        if queue:
            argv += ["--queue", self.q]
        if as_name:
            argv += ["--as", as_name]
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                              input=(kw.pop("input", "") or "").encode(), cwd=kw.pop("cwd", self.root),
                              timeout=120)
        return Result(done.returncode, done.stdout.decode("utf-8", "replace"),
                      done.stderr.decode("utf-8", "replace"))

    def ok(self, *args, **kw):
        result = self.ws(*args, **kw)
        self.assertEqual(result.code, 0, "ws %s: %s %s" % (" ".join(args), result.out, result.err))
        return result

    def refused(self, *args, **kw):
        """Run a command that must fail with `code`, say `phrase`, and change nothing."""
        code, phrase = kw.pop("code"), kw.pop("phrase")
        before = self.snapshot()
        result = self.ws(*args, **kw)
        self.assertEqual(result.code, code, "ws %s: %s %s" % (" ".join(args), result.out, result.err))
        self.assertIn(phrase, result.err + result.out)
        self.assertEqual(before, self.snapshot(), "a refused command changed the queue")
        return result

    # -- the queue on disk

    def path(self, rel):
        return os.path.join(self.q, rel)

    def write_abs(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(text.encode("utf-8"))

    def write(self, rel, text):
        self.write_abs(self.path(rel), text)

    def read(self, rel):
        with open(self.path(rel), "rb") as handle:
            return handle.read().decode("utf-8")

    def exists(self, rel):
        return os.path.exists(self.path(rel))

    def add_item(self, iid, **kw):
        self.write("items/%s.md" % iid, item_text(iid, **kw))

    def item(self, iid):
        return self.read("items/%s.md" % iid)

    def fm(self, iid, key):
        for line in self.item(iid).split("\n"):
            if line.startswith(key + ":"):
                return line[len(key) + 1:].strip()
        return None

    def sync(self):
        self.ok("board", as_name=None)

    def add_claim(self, iid, owner="agent-a", kind="txt", session=None, tool="claude"):
        """kind: txt (hand-made owner.txt), md (prose owner.md), bare (empty dir), ws (full)."""
        base = "claims/" + iid
        os.makedirs(self.path(base))
        if kind == "txt":
            self.write(base + "/owner.txt", "%s (%s) | 2026-12-01 10:00 EST\n" % (owner, tool))
        elif kind == "md":
            self.write(base + "/owner.md", owner + "\n")
        elif kind == "ws":
            self.write(base + "/owner.txt", "%s (%s) | 2026-12-01 10:00 EST\n" % (owner, tool))
            doc = '{"v": 1, "owner": "%s", "tool": "%s", "claimed_at": "2026-12-01T10:00:00-05:00", "session": %s}\n'
            body = "null" if session is None else '{"pid": %d, "start": "%s", "name": "%s"}' % (
                session[0], session[1], session[2])
            self.write(base + "/session.json", doc % (owner, tool, body))
            self.write(base + "/heartbeat", "")

    def age(self, rel, minutes=180):
        path = rel if os.path.isabs(rel) else self.path(rel)
        old = time.time() - minutes * 60
        os.utime(path, (old, old))

    def age_claim(self, iid, minutes=180):
        base = "claims/" + iid
        for name in os.listdir(self.path(base)):
            self.age(base + "/" + name, minutes)
        self.age(base, minutes)
        if self.exists("items/%s.md" % iid):
            self.age("items/%s.md" % iid, minutes)

    def add_worktree(self, name, minutes=180):
        tree = os.path.join(self.tmp, name)
        os.makedirs(os.path.join(tree, ".git"))
        for fname in ("HEAD", "index"):
            self.write_abs(os.path.join(tree, ".git", fname), "x\n")
            self.age(os.path.join(tree, ".git", fname), minutes)
        return tree

    def snapshot(self):
        snap = {}
        for base, dirs, files in os.walk(self.q):
            for name in dirs + files:
                full = os.path.join(base, name)
                if name == ".ws.lock":
                    continue
                if os.path.islink(full):
                    snap[full] = ("link", os.readlink(full))
                elif os.path.isdir(full):
                    snap[full] = None
                else:
                    with open(full, "rb") as handle:
                        snap[full] = (handle.read(), os.stat(full).st_mtime_ns)
        return snap

    def git(self, *args, **kw):
        done = subprocess.run(["git"] + GIT_ID + list(args), cwd=kw.get("cwd", self.root),
                              env=self.env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        return done.stdout.decode().strip()
