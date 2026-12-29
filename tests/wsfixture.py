"""Shared fixtures for the ws tests: a temp queue, stub ps and lsof, and a CLI runner.

The ps and lsof stubs print the contents of the file named by WS_FAKE_PS or WS_FAKE_LSOF and exit
1 with no output when the variable is unset, which is the "could not tell" case. Both also print a
row for their parent (the ws process under test) unless WS_FAKE_PS_NOSELF or WS_FAKE_LSOF_NOSELF is
set, because the real ones always list the caller and ws treats a table without it as partial. The
lsof stub exits 1 with its table, as the real one often does, and kills itself after printing it
when WS_FAKE_LSOF_KILLED is set.

The gh stub is always first on PATH, so no test reaches the real gh. It appends its arguments to
$WS_GH_LOG (its working directory to $WS_GH_LOG.cwd, and the variables that could point it at
another repository to $WS_GH_LOG.env), then prints $WS_FAKE_GH/view.json or list.json for
`pr view` and `pr list`; for `pr list -R REPO` it prefers $WS_FAKE_GH/REPO/list.json. Before it
answers `pr list` it runs $WS_FAKE_GH/during.sh when there is one, for what happens meanwhile. It
exits 1 when WS_FAKE_GH is unset. bin/ws never reads these variables; only the stubs do.

The git wrapper is added by use_git_wrapper(). It appends the arguments of every git call that ws
makes to $WS_GIT_LOG, sources $WS_GIT_HOOK first when the arguments hold $WS_GIT_HOOK_ON, and then
runs the real git. The fixture's own git() calls are neither logged nor hooked.

Tests do not write the stubs themselves: each script is one read-only file per test process, and
write_stub() links to it from the test's own stubs folder, so replacing a stub replaces a link.

WS_TEST_BIN points the suite at another copy of ws, to show that a test fails on the old code.
"""
import atexit
import collections
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.environ.get("WS_TEST_BIN") or os.path.join(REPO, "bin", "ws")
LSOF_STUB = ('#!/bin/sh\n[ -n "${WS_FAKE_LSOF:-}" ] || exit 1\ncat "$WS_FAKE_LSOF"\n'
             '[ -z "${WS_FAKE_LSOF_NOSELF:-}" ] && [ -s "$WS_FAKE_LSOF" ] && '
             'printf "p%s\\nfcwd\\nn/\\n" "$PPID"\n'
             '[ -n "${WS_FAKE_LSOF_KILLED:-}" ] && kill -9 $$\nexit 1\n')
PS_STUB = ('#!/bin/sh\n[ -n "${WS_FAKE_PS:-}" ] || exit 1\ncat "$WS_FAKE_PS"\n'
           '[ -n "${WS_FAKE_PS_NOSELF:-}" ] && exit 0\n'
           'grep -q "[^[:space:]]" "$WS_FAKE_PS" && echo "$PPID 100 Tue Dec  8 12:30:00 2026 python3 ws"\n'
           'exit 0\n')
GH_STUB = """#!/bin/sh
if [ -n "${WS_GH_LOG:-}" ]; then
  printf '%s\\n' "$*" >> "$WS_GH_LOG"
  pwd -P >> "$WS_GH_LOG.cwd"
  printf 'GH_REPO=%s GH_FORCE_TTY=%s GIT_DIR=%s GIT_WORK_TREE=%s GIT_INDEX_FILE=%s\\n' \\
    "${GH_REPO-unset}" "${GH_FORCE_TTY-unset}" "${GIT_DIR-unset}" "${GIT_WORK_TREE-unset}" \\
    "${GIT_INDEX_FILE-unset}" >> "$WS_GH_LOG.env"
fi
[ -n "${WS_FAKE_GH:-}" ] || exit 1
[ -n "${WS_FAKE_GH_SLEEP:-}" ] && sleep "$WS_FAKE_GH_SLEEP"
if [ -n "${WS_FAKE_GH_CODE:-}" ]; then
  cat "$WS_FAKE_GH/stderr" >&2
  exit "$WS_FAKE_GH_CODE"
fi
case "$1 $2" in
  "pr view") cat "$WS_FAKE_GH/view.json" ;;
  "pr list")
    [ -f "$WS_FAKE_GH/during.sh" ] && . "$WS_FAKE_GH/during.sh"
    if [ "$3" = -R ] && [ -f "$WS_FAKE_GH/$4/list.json" ]; then
      cat "$WS_FAKE_GH/$4/list.json"
    else
      cat "$WS_FAKE_GH/list.json"
    fi ;;
  *) exit 1 ;;
esac
"""
GIT_WRAPPER = """#!/bin/sh
REAL_GIT='%s'
if [ -n "${WS_GIT_LOG:-}" ]; then
  printf '%%s\\n' "$*" >> "$WS_GIT_LOG"
fi
if [ -n "${WS_GIT_HOOK:-}" ]; then
  case "$*" in *"$WS_GIT_HOOK_ON"*) . "$WS_GIT_HOOK" ;; esac
fi
exec "$REAL_GIT" "$@"
"""
# 100 (zsh) is a child of 200 (claude); tests set WS_PARENT_PID=100.
PS_DEFAULT = ("100   200 Tue Dec  8 12:28:33 2026 -zsh\n"
              "200     1 Tue Dec  8 12:28:32 2026 claude\n")
LSOF_DEFAULT = "p1\nfcwd\nn/\n"
GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
Result = collections.namedtuple("Result", "code out err")
# the remote of the repository init_repo() makes; the PRs of the tests are in it
REMOTE = "https://github.com/example/repo.git"


def load_ws():
    """bin/ws as a module, to call its helpers directly."""
    loader = importlib.machinery.SourceFileLoader("ws_under_test", WS)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "dont_write_bytecode", True):
        loader.exec_module(module)
    return module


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


STUB_ROOT = tempfile.mkdtemp(prefix="ws-stubs-")
atexit.register(shutil.rmtree, STUB_ROOT, True)
SHARED_STUBS = {}


def shared_stub(name, script):
    """The one executable this test process keeps for a script."""
    # made and run once: a malware scan can stall a new script's first run past what ws gives ps
    if (name, script) not in SHARED_STUBS:
        path = os.path.join(tempfile.mkdtemp(dir=STUB_ROOT), name)
        with open(path, "w") as handle:
            handle.write(script)
        os.chmod(path, 0o555)
        subprocess.run([path, "--version"], env={"PATH": os.environ.get("PATH", os.defpath)},
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        SHARED_STUBS[name, script] = path
    return SHARED_STUBS[name, script]


def relink(target, link):
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(target, link)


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
        self.write_stub("ps", PS_STUB)
        self.write_stub("lsof", LSOF_STUB)
        self.ps_file = os.path.join(self.tmp, "ps.txt")
        self.lsof_file = os.path.join(self.tmp, "lsof.txt")
        self.use_ps(PS_DEFAULT)
        self.use_lsof(LSOF_DEFAULT)
        self.write_stub("gh", GH_STUB)
        self.gh_dir = os.path.join(self.tmp, "gh")
        self.gh_log = os.path.join(self.tmp, "gh.log")
        self._gh = {}
        self.git_log = os.path.join(self.tmp, "git.log")
        if self.auto_board:
            self.assertEqual(self.ws("board").code, 0)

    def write_stub(self, name, script):
        relink(shared_stub(name, script), os.path.join(self.stubs, name))

    # -- probes

    def use_ps(self, text):
        self._ps = text
        if text is not None:
            self.write_abs(self.ps_file, text)

    def use_lsof(self, text):
        self._lsof = text
        if text is not None:
            self.write_abs(self.lsof_file, text)

    # -- gh

    def use_gh(self, prs=None, view=None, code=0, stderr="", sleep=None, output=None,
               view_output=None):
        """What the gh stub answers. output and view_output replace the whole JSON text."""
        text = json.dumps(prs or []) if output is None else output
        self.write_abs(os.path.join(self.gh_dir, "list.json"), text)
        text = json.dumps(view or {}) if view_output is None else view_output
        self.write_abs(os.path.join(self.gh_dir, "view.json"), text)
        self.write_abs(os.path.join(self.gh_dir, "stderr"), stderr)
        self._gh = {"WS_FAKE_GH": self.gh_dir}
        if code:
            self._gh["WS_FAKE_GH_CODE"] = str(code)
        if sleep is not None:
            self._gh["WS_FAKE_GH_SLEEP"] = str(sleep)

    def gh_calls(self):
        return self._lines(self.gh_log)

    def _lines(self, path):
        if not os.path.exists(path):
            return []
        with open(path) as handle:
            return handle.read().splitlines()

    # -- git

    def use_git_wrapper(self):
        self.write_stub("git", GIT_WRAPPER % shutil.which("git"))

    def git_calls(self):
        return self._lines(self.git_log)

    def no_gh_path(self):
        """A whole PATH without gh: the ps and lsof stubs, git, and what the stubs run."""
        folder = os.path.join(self.tmp, "no-gh")
        os.makedirs(folder, exist_ok=True)
        for name in ("ps", "lsof", "git"):      # git only when use_git_wrapper() put it there
            stub = os.path.join(self.stubs, name)
            if os.path.lexists(stub):
                relink(os.path.realpath(stub), os.path.join(folder, name))
        for name in ("git", "cat", "grep"):
            link = os.path.join(folder, name)
            if not os.path.lexists(link):
                os.symlink(shutil.which(name), link)
        return folder

    # -- running ws

    def env(self, extra=None):
        env = dict(os.environ)
        for name in ("WS_QUEUE", "WS_AGENT", "CLAUDECODE", "CODEX_SANDBOX", "WS_LOCK_TIMEOUT",
                     "WS_GH_TIMEOUT", "WS_FAKE_GH", "WS_FAKE_GH_CODE", "WS_FAKE_GH_SLEEP",
                     "WS_GIT_LOG", "WS_GIT_HOOK", "WS_GIT_HOOK_ON"):
            env.pop(name, None)
        env.update({"HOME": self.home, "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_SYSTEM": os.devnull, "WS_PARENT_PID": "100",
                    "PATH": self.stubs + os.pathsep + os.environ.get("PATH", ""),
                    "WS_GH_LOG": self.gh_log})
        env.update(self._gh)
        env.pop("WS_FAKE_PS", None)
        env.pop("WS_FAKE_LSOF", None)
        for name in ("WS_FAKE_PS_NOSELF", "WS_FAKE_LSOF_NOSELF", "WS_FAKE_LSOF_KILLED"):
            env.pop(name, None)
        if self._ps is not None:
            env["WS_FAKE_PS"] = self.ps_file
        if self._lsof is not None:
            env["WS_FAKE_LSOF"] = self.lsof_file
        env.update(extra or {})
        return {k: v for k, v in env.items() if v is not None}

    def ws(self, *args, **kw):
        as_name = kw.pop("as_name", "agent-a")
        queue = kw.pop("queue", True)
        env = self.env(dict({"WS_GIT_LOG": self.git_log}, **kw.pop("env", None) or {}))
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

    def init_repo(self):
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "init")
        self.git("remote", "add", "origin", REMOTE)

    def add_real_worktree(self, name, branch):
        tree = os.path.join(self.tmp, name)
        self.git("worktree", "add", "-q", "-b", branch, tree)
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
