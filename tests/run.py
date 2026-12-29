#!/usr/bin/env python3
"""Runs each test module of this folder in its own unittest process, several at once.

    python3 run.py [MODULE...]      a module is a name such as test_ws_close; default: test_*.py

Prints one line for each module as it ends, then the full output of each module that failed, then a
total. Exits 1 when a module fails, when a module runs no test or skips every one, or when no module
is found.
Standard library only; runs on Python 3.9+.
"""
import collections
import concurrent.futures
import glob
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
SKIPPED_RE = re.compile(r"^(?:OK|FAILED) \(.*?\bskipped=(\d+)", re.MULTILINE)
# a test that ended well; a skipped class or subtest can make the skips outnumber the tests
PASSED_RE = re.compile(r"(?:^| )ok$", re.MULTILINE)
Run = collections.namedtuple("Run", "name tests skipped seconds ok output")


def workers():
    return min(max(os.cpu_count() or 2, 2), 6)


def find_modules(names):
    if names:
        return [name[:-3] if name.endswith(".py") else name for name in names]
    return sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(HERE, "test_*.py")))


def run_module(name):
    started = time.monotonic()
    done = subprocess.run([sys.executable, "-m", "unittest", "-v", name], cwd=HERE,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    seconds = time.monotonic() - started
    output = done.stdout.decode("utf-8", "replace")
    # the last count is unittest's own; a test may print the output of another run before it
    counts = list(RAN_RE.finditer(output))
    tests = int(counts[-1].group(1)) if counts else 0
    skips = SKIPPED_RE.search(output, counts[-1].end()) if counts else None
    skipped = int(skips.group(1)) if skips else 0
    ran = tests > 0 and (skipped < tests or PASSED_RE.search(output) is not None)
    return Run(name, tests, skipped, seconds, done.returncode == 0 and ran, output)


def main(argv=None):
    modules = find_modules(sys.argv[1:] if argv is None else argv)
    if not modules:
        print("no test module found in %s" % HERE)
        return 1
    started = time.monotonic()
    width = max(len(name) for name in modules)
    runs = []
    with concurrent.futures.ThreadPoolExecutor(workers()) as pool:
        for future in concurrent.futures.as_completed([pool.submit(run_module, m)
                                                       for m in modules]):
            run = future.result()
            runs.append(run)
            print("%s  %4d tests  %4d skipped  %7.1f s  %s" % (
                run.name.ljust(width), run.tests, run.skipped, run.seconds,
                "ok" if run.ok else "FAILED"), flush=True)
    failed = sorted((run for run in runs if not run.ok), key=lambda run: run.name)
    for run in failed:
        print("\n---------------- %s ----------------\n%s" % (run.name, run.output.rstrip()))
    print("\n%d module(s), %d tests, %d skipped, %d failed, %.1f s" % (
        len(runs), sum(run.tests for run in runs), sum(run.skipped for run in runs), len(failed),
        time.monotonic() - started))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
