"""claude/hooks/private-text-guard, run as a subprocess the way Claude Code runs it.

Every value here is synthetic. HOME is a throwaway directory and the repositories are
real temporary ones.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "claude" / "hooks" / "private-text-guard"
FRAGMENT = ROOT / "claude" / "hooks" / "hooks.fragment.json"

PRIVATE = "private.person@example.com"
SECOND = "Synthetic Private Name"
PUBLIC = "public@example.com"
LIST = "# comment\n\n%s\n%s\n" % (PRIVATE, SECOND)


class GuardCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.work = self.tmp / "work"
        self.home.mkdir()
        self.work.mkdir()
        self.env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(self.home),
                    "TMPDIR": str(self.tmp), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_SYSTEM": os.devnull}
        self.entries = [PRIVATE, SECOND]
        self.list = self.home / ".config" / "agentic-workflows" / "private-text"
        self.write_list(LIST)

    def write_list(self, text):
        self.list.parent.mkdir(parents=True, exist_ok=True)
        self.list.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def file(self, name, text="mail: %s\n" % PRIVATE, root=None):
        path = (root or self.work) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def hook(self, stdin, env=None):
        done = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True,
                              env=dict(self.env, **(env or {})), cwd=str(self.tmp), timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stderr, b"")
        if not done.stdout:
            return None
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny")
        reason = out["permissionDecisionReason"]
        for entry in self.entries:
            self.assertNotIn(entry.casefold(), reason.casefold())
        return reason

    def guard(self, command, cwd=None, env=None, tool="Bash"):
        """The deny reason, or None when the hook stays silent."""
        data = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd or self.work)}
        return self.hook(json.dumps(data).encode(), env)

    def assert_denied(self, commands, contains="", **kwargs):
        for command in commands:
            with self.subTest(command=command):
                reason = self.guard(command, **kwargs)
                assert reason is not None, "allowed: %s" % command
                self.assertIn(contains, reason)

    def assert_allowed(self, commands, **kwargs):
        for command in commands:
            with self.subTest(command=command):
                self.assertIsNone(self.guard(command, **kwargs))

    # ---- git ----

    def git(self, repo, *args):
        done = subprocess.run(["git", "-C", str(repo), *args], env=self.env, capture_output=True, check=True)
        return done.stdout.decode().strip()

    def repo(self, name, email=PUBLIC):
        path = self.tmp / name
        path.mkdir()
        self.git(path, "init", "-q", "-b", "main")
        for key, value in (("user.name", "Public Person"), ("user.email", email), ("commit.gpgsign", "false"),
                           ("tag.gpgsign", "false"), ("core.hooksPath", os.devnull)):
            self.git(path, "config", key, value)
        return path

    def commit(self, repo, name, text, message="work", *extra):
        self.file(name, text, root=repo)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", message, *extra)
        return self.git(repo, "rev-parse", "--short", "HEAD")

    def pushed_repo(self, name="clone", text="base\n"):
        """A repo with one commit already on its remote."""
        bare = self.tmp / (name + ".git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], env=self.env, check=True)
        repo = self.repo(name)
        self.git(repo, "remote", "add", "origin", str(bare))
        self.commit(repo, "base.txt", text)
        self.git(repo, "push", "-q", "-u", "origin", "main")
        return repo


class CommandTextTests(GuardCase):
    def test_incident_heredoc_body_file_and_merge_in_one_command(self):
        command = ("cat > %s/body.txt <<'EOF'\nSquash\n\nSigned-off-by: Someone <%s>\nEOF\n"
                   "gh pr merge 7 --squash --body-file %s/body.txt" % (self.tmp, PRIVATE, self.tmp))
        self.assert_denied([command], contains="entry 1 of the private-text list is in the command text")

    def test_sending_and_writing_commands_with_private_text(self):
        self.assert_denied([
            "gh pr create --title t --body '%s'" % PRIVATE,
            "gh pr comment 1 --body 'ask %s'" % PRIVATE.upper(),
            "/opt/homebrew/bin/gh issue create --title %s" % PRIVATE,
            "gh pr view 1 && echo %s" % PRIVATE,
            "git commit -m 'by %s'" % PRIVATE.title(),
            "git -C /nonexistent commit -m %s" % PRIVATE,
            "git -c user.email=%s commit -m x" % PRIVATE,
            "git -c core.editor=true --git-dir=/nonexistent/.git commit -m %s" % PRIVATE,
            "git commit-tree HEAD^{tree} -m %s" % PRIVATE,
            "git tag -a v1 -m %s" % PRIVATE,
            "git notes add -m %s" % PRIVATE,
            "git merge -m %s other" % PRIVATE,
            "git revert --no-edit HEAD # %s" % PRIVATE,
            "git cherry-pick abc -m %s" % PRIVATE,
            "git rebase --exec 'echo %s' main" % PRIVATE,
            "git am < %s.patch" % PRIVATE,
            "git config user.email %s" % PRIVATE,
            "git config --global user.name '%s'" % SECOND,
            "git push origin main:%s" % PRIVATE,
            "bash -c 'git commit -m %s'" % PRIVATE,
            "FOO=1 git commit --trailer 'Signed-off-by: x <%s>' -m x" % PRIVATE,
            "true;git commit -m %s" % PRIVATE,
        ])

    def test_second_entry_is_named_by_number(self):
        self.assert_denied(["git commit -m '%s'" % SECOND.upper()], contains="entry 2 of")

    def test_reading_private_text_is_allowed(self):
        self.assert_allowed([
            "git log --author=%s" % PRIVATE,
            "git log -S%s --all" % PRIVATE,
            "git show HEAD | grep %s" % PRIVATE,
            "git grep -i %s" % PRIVATE,
            "git diff main -- . | rg %s" % PRIVATE,
            "git status && echo %s" % PRIVATE,
            "git -C . blame notes.md | grep %s" % PRIVATE,
            "git config --get user.email | grep %s" % PRIVATE,
            "git merge-base main HEAD # %s" % PRIVATE,
            "echo %s" % PRIVATE,
            "rg %s ." % PRIVATE,
            "echo high %s" % PRIVATE,
            "ls .git # %s" % PRIVATE,
        ])

    def test_clean_commands_are_allowed(self):
        self.assert_allowed([
            "ls",
            "git status",
            "gh pr create --title t --body 'plain'",
            "git commit -m 'mail %s'" % PUBLIC,
        ])


class FileTests(GuardCase):
    def setUp(self):
        super().setUp()
        self.body = self.file("body.md")
        self.file("clean.md", "nothing here\n")
        self.file("sub/inner.md")
        self.file("with space.md")
        self.file("home-body.md", root=self.home)

    def test_a_file_written_earlier_is_scanned(self):
        body = str(self.body)
        self.assert_denied([
            "gh pr merge 7 --squash --body-file %s" % body,
            "gh pr create --body-file=body.md --title t",
            "gh pr create -Fbody.md",
            "gh pr comment 1 -F body.md",
            "gh release create v1 --notes-file body.md",
            "gh api repos/o/r/issues -F body=@body.md",
            "gh api repos/o/r/issues --field=body=@body.md",
            "gh api repos/o/r/issues --input body.md",
            "gh pr create --body-file - < body.md",
            "gh pr create --body-file - <body.md",
            "cat body.md | gh pr create --body-file -",
            "gh pr create --body \"$(cat body.md)\"",
            "gh pr create --body \"$(< body.md)\"",
            "gh gist create body.md",
            "gh release upload v1 'body.md#label'",
            "git commit -F body.md",
            "git tag -a v1 -F body.md",
            "bash -c 'gh pr merge 7 --body-file body.md'",
            "gh pr create --body-file BODY.md" if (self.work / "BODY.md").exists()
            else "gh pr create --body-file ./body.md",
        ], contains="is in the file")

    def test_the_reason_names_the_file(self):
        self.assert_denied(["gh pr create -F body.md"], contains="the file body.md")

    def test_paths_are_resolved(self):
        self.assert_denied([
            "cd sub && gh pr create --body-file inner.md",
            "cd %s/sub; gh pr create -F inner.md" % self.work,
            "git -C sub commit -F inner.md",
            "gh pr create --body-file ~/home-body.md",
            "gh pr create --body-file $HOME/home-body.md",
            "gh pr create --body-file \"${HOME}/home-body.md\"",
            "B=body.md; gh pr create --body-file \"$B\"",
            "export D=sub; F=$D/inner.md\ngh pr create --body-file $F",
            "gh pr create --body-file 'with space.md'",
            "gh pr create --body-file with\\ space.md",
            "gh pr create --body-file $PWD/body.md",
            "cat <<'EOF' > other.md\nit's fine\nEOF\ngh pr create --body-file 'with space.md'",
            "gh pr create --title \"$(cat <<'EOF'\nit's \"fine\nEOF\n)\" --body-file body.md",
            "gh pr create \\\n  --body-file \\\n  body.md",
        ], contains="is in the file")

    def test_clean_files_and_non_files_are_allowed(self):
        os.mkfifo(str(self.work / "pipe"))
        self.assert_allowed([
            "gh pr create --body-file clean.md",
            "gh pr comment 1 -b x pipe missing.md",
            "git commit -F clean.md",
            "gh pr create --body-file - < clean.md",
        ])

    def test_read_only_commands_do_not_scan_files(self):
        self.assert_allowed([
            "gh pr view 1 && cat body.md",
            "gh pr list; wc -l body.md",
            "gh pr diff 1 > out.txt; head body.md",
            "gh pr checks 1; head body.md",
            "gh run watch 1; head body.md",
            "gh release download v1; head body.md",
            "gh repo clone o/r; head body.md",
            "gh -R o/r issue view 1; head body.md",
            "gh auth status; head body.md",
            "gh status; head body.md",
            "gh version; head body.md",
            "gh help pr; head body.md",
            "gh search issues x; head body.md",
            "gh browse body.md",
            "gh --version; head body.md",
            "gh api repos/o/r; head body.md",
            "gh api -X GET repos/o/r; head body.md",
            "gh api --method=GET repos/o/r; head body.md",
            "git log -- body.md",
            "git add body.md",
            "git diff body.md",
        ])

    def test_gh_api_that_writes_scans_files(self):
        self.assert_denied([
            "gh api -X POST repos/o/r < body.md",
            "gh api -XDELETE repos/o/r < body.md",
            "gh api --method PATCH repos/o/r < body.md",
            "gh api repos/o/r -f a=b < body.md",
            "gh api repos/o/r -F a=1 < body.md",
            "gh api repos/o/r --raw-field a=b < body.md",
            "gh api graphql -fquery=x < body.md",
            "cat body.md | gh api -X POST repos/o/r",
        ])
        self.assert_allowed(["cat body.md | gh api repos/o/r"])

    def test_only_the_first_five_megabytes_are_read(self):
        self.file("big.bin", "x" * (5 * 1024 * 1024) + PRIVATE)
        self.file("small.bin", "x" * (1024 * 1024) + PRIVATE)
        self.assert_allowed(["gh release upload v1 big.bin"])
        self.assert_denied(["gh release upload v1 small.bin"])


class MessageFileTests(GuardCase):
    def test_unresolvable_message_files_are_refused(self):
        self.assert_denied([
            "gh pr create --body-file \"$NOPE\"",
            "gh pr create --body-file=$NOPE",
            "gh pr create -F ${NOPE}.md",
            "gh pr create -dF $NOPE",
            "gh pr merge 1 --body-file \"$(mktemp)\"",
            "gh pr merge 1 --body-file `mktemp`",
            "F=$(mktemp); gh pr merge 1 --body-file \"$F\"",
            "gh release create v1 --notes-file $NOPE",
            "gh issue create --body-file \"${NOPE:-x}\"",
            "gh api repos/o/r --input \"$NOPE\"",
            "gh api repos/o/r -F body=@\"$NOPE\"",
            "gh api repos/o/r -f body=@$NOPE",
            "git commit -F \"$NOPE\"",
            "git commit -aF $NOPE",
            "git commit --file=$NOPE",
            "git tag -a v1 -F $NOPE",
            "bash -c 'gh pr create --body-file $NOPE'",
        ], contains="Give a literal path")

    def test_resolvable_or_irrelevant_arguments_are_allowed(self):
        self.file("clean.md", "nothing\n")
        self.file("$literal", "nothing\n")
        self.assert_allowed([
            "gh pr create --body-file -",
            "gh pr create -F- <<'EOF'\nplain\nEOF",
            "git commit -F - <<'EOF'\nplain $NOPE\nEOF",
            "F=clean.md; gh pr create --body-file \"$F\"",
            "gh pr create --body-file '$literal'",
            "gh pr create --body \"$NOPE\"",
            "git commit -m \"$NOPE\"",
            "git commit -mFix$NOPE",
            "gh api repos/o/r -F title=\"$NOPE\"",
            "gh api graphql -F query='query($a: Int) { x }'",
            "gh pr view 1 --json body -q \"$NOPE\"",
            "git log -F --grep \"$NOPE\"",
        ])


class CommitTests(GuardCase):
    def test_author_identity(self):
        repo = self.repo("private-identity", email=PRIVATE)
        self.assert_denied(["git commit -m x"], contains="author identity", cwd=repo)
        self.assert_denied(["cd %s && git commit -m x" % repo, "git -C %s commit -m x" % repo],
                           contains="author identity")
        self.assert_allowed(["git status", "git log"], cwd=repo)

    def test_committer_identity_from_the_environment(self):
        repo = self.repo("env-identity")
        self.assert_denied(["git commit -m x"], contains="committer identity", cwd=repo,
                           env={"GIT_COMMITTER_EMAIL": PRIVATE})

    def test_staged_added_line(self):
        repo = self.repo("staged")
        self.file("a.txt", "one\n%s\n" % PRIVATE.upper(), root=repo)
        self.git(repo, "add", "a.txt")
        self.assert_denied(["git commit -m x"], contains="staged change", cwd=repo)

    def test_staged_file_name(self):
        repo = self.repo("staged-name")
        self.file(PRIVATE + ".txt", "clean\n", root=repo)
        self.git(repo, "add", "-A")
        self.assert_denied(["git commit -m x"], contains="name of a staged file", cwd=repo)

    def test_a_removed_line_and_a_removed_file_are_allowed(self):
        repo = self.repo("removal")
        self.commit(repo, "a.txt", "keep\n%s\n" % PRIVATE)
        self.commit(repo, PRIVATE + ".txt", "clean\n")
        self.file("a.txt", "keep\n", root=repo)
        self.git(repo, "rm", "-q", PRIVATE + ".txt")
        self.git(repo, "add", "-A")
        self.assert_allowed(["git commit -m cleanup"], cwd=repo)

    def test_clean_commit_and_not_a_repository(self):
        repo = self.repo("clean")
        self.file("a.txt", "clean\n", root=repo)
        self.git(repo, "add", "-A")
        self.assert_allowed(["git commit -m x"], cwd=repo)
        self.assert_allowed(["git commit -m x", "git push"], cwd=self.work)

    def test_an_external_diff_is_not_run(self):
        repo = self.repo("external")
        marker = self.tmp / "ran"
        self.git(repo, "config", "diff.external", "touch %s" % marker)
        self.file("a.txt", PRIVATE + "\n", root=repo)
        self.git(repo, "add", "-A")
        self.assert_denied(["git commit -m x"], contains="staged change", cwd=repo)
        self.assertFalse(marker.exists())


class StagingTests(GuardCase):
    """git add and git commit in one command: nothing is staged when the hook runs."""

    def staging_repo(self, name="repo"):
        repo = self.repo(name)
        self.commit(repo, "sub/tracked.txt", "one\n")
        return repo

    def test_a_modified_tracked_file(self):
        repo = self.staging_repo()
        self.file("sub/tracked.txt", "one\n%s\n" % PRIVATE, root=repo)
        self.assert_denied([
            "git commit -am y",
            "git commit -a -m y",
            "git commit --all --message y",
            "git commit -m y sub",
            "git commit -i sub -m y",
            "git commit -o -m y -- sub",
            "git add -u && git commit -m y",
            "git add --update && git commit -m y",
            "git add sub && git commit -m y",
            "git add . && git commit -m y",
            "git add -A && git commit -m y",
            "git stage 'sub/*.txt' && git commit -m y",
            "git add -p && git commit -m y",
        ], contains="would stage", cwd=repo)

    def test_an_untracked_file(self):
        repo = self.staging_repo()
        self.file("sub/new.txt", PRIVATE + "\n", root=repo)
        self.assert_denied([
            "git add . && git commit -m y",
            "git add -A && git commit -m y",
            "git add --all && git commit -m y",
            "git add sub && git commit -m y",
            "git add -- 'sub/n*' && git commit -m y",
            "git add sub && git commit -m y && git push",
            "D=sub; git add \"$D\" && git commit -m y",
            "git add \"$UNKNOWN\" && git commit -m y",
            "git add \"$(echo sub)\" && git commit -m y",
            "git add {sub,other} && git commit -m y",
            "git add --pathspec-from-file=list.txt && git commit -m y",
            "git add sub >/dev/null 2>&1 && git commit -m y",
        ], contains="new.txt, which this command would stage", cwd=repo)
        # -u and commit -a leave untracked files alone
        self.assert_allowed(["git add -u && git commit -m y", "git commit -am y"], cwd=repo)

    def test_the_directory_is_followed(self):
        repo = self.staging_repo()
        self.file("sub/new.txt", PRIVATE + "\n", root=repo)
        self.assert_denied([
            "cd %s && git add -A && git commit -m y" % repo,
            "git -C %s add sub && git -C %s commit -m y" % (repo, repo),
            "R=%s; git -C \"$R\" add . && git -C \"$R\" commit -m y" % repo,
            "true && cd %s/sub && git add new.* && git commit -m y" % repo,
            "cd %s/sub && git add . && git commit -m y" % repo,
        ], contains="would stage")

    def test_a_repository_without_commits(self):
        repo = self.repo("unborn-add")
        self.file("new.txt", PRIVATE + "\n", root=repo)
        self.assert_denied(["git add . && git commit -m first"], contains="would stage", cwd=repo)

    def test_ignored_files_count_only_when_forced(self):
        repo = self.staging_repo()
        self.commit(repo, ".gitignore", "*.log\n")
        self.file("sub/debug.log", PRIVATE + "\n", root=repo)
        self.assert_allowed(["git add . && git commit -m y", "git add sub && git commit -m y"], cwd=repo)
        self.assert_denied(["git add -f sub && git commit -m y", "git add --force . && git commit -m y"],
                           contains="would stage", cwd=repo)

    def test_a_file_name_and_a_link_target(self):
        repo = self.staging_repo()
        self.file("sub/%s.txt" % PRIVATE, "clean\n", root=repo)
        self.assert_denied(["git add sub && git commit -m y"], contains="name of a file", cwd=repo)
        (repo / "sub" / (PRIVATE + ".txt")).unlink()
        (repo / "sub" / "link").symlink_to("/nowhere/" + PRIVATE)
        self.assert_denied(["git add sub && git commit -m y"], contains="a link", cwd=repo)

    def test_what_the_command_does_not_add_is_allowed(self):
        repo = self.staging_repo()
        self.commit(repo, "other/tracked.txt", "one\n")
        self.file("other/tracked.txt", PRIVATE + "\n", root=repo)
        self.file("other/new.txt", PRIVATE + "\n", root=repo)
        self.file("sub/tracked.txt", "two\n", root=repo)
        self.file("clean.txt", "clean\n", root=repo)
        self.assert_allowed([
            "git commit -m y",
            "git add clean.txt && git commit -m y",
            "git add sub clean.txt && git commit -m other",
            "git add missing.txt && git commit -m y",
            "git commit -m y sub",
            "git commit -m y -- sub",
            "git add sub && git commit -m y 2>&1 | tail -1",
            "git add sub && git commit -qm y > /dev/null",
            "git add . ",
        ], cwd=repo)

    def test_another_repository_is_not_searched_after_a_leading_cd(self):
        here, there = self.staging_repo("here"), self.staging_repo("there")
        self.file("new.txt", PRIVATE + "\n", root=here)
        self.file("clean.txt", "clean\n", root=there)
        self.assert_allowed([
            "cd %s && git add -A && git commit -m y" % there,
            "git -C %s add -A && git -C %s commit -m y" % (there, there),
            # a path that is outside one of the candidate repositories is not an error
            "true && cd %s && git add %s/clean.txt && git commit -m y" % (there, there),
        ], cwd=here)
        self.assert_denied(["cd %s && cd - && git add -A && git commit -m y" % there],
                           contains="would stage", cwd=here)


class PushTests(GuardCase):
    def test_unpushed_commit_parts(self):
        cases = (
            ("message", lambda r: self.commit(r, "a.txt", "clean\n", "from " + PRIVATE)),
            ("author", lambda r: self.commit(r, "a.txt", "clean\n", "m", "--author=A <%s>" % PRIVATE)),
            ("added lines", lambda r: self.commit(r, "a.txt", PRIVATE + "\n")),
            ("file name", lambda r: self.commit(r, PRIVATE, "clean\n")),
        )
        for part, make in cases:
            with self.subTest(part=part):
                repo = self.pushed_repo("clone-" + part.replace(" ", "-"))
                short = make(repo)
                # a later clean commit must not hide it
                self.commit(repo, "later.txt", "clean\n")
                reason = self.guard("git push", cwd=repo)
                assert reason is not None
                self.assertIn(part, reason)
                self.assertIn(short, reason)
                self.assertIsNotNone(self.guard("git -C %s push -u origin main" % repo))

    def test_unpushed_committer(self):
        repo = self.pushed_repo()
        self.git(repo, "config", "user.email", PRIVATE)
        self.commit(repo, "a.txt", "clean\n", "m", "--author=A <%s>" % PUBLIC)
        self.git(repo, "config", "user.email", PUBLIC)
        self.assert_denied(["git push"], contains="committer", cwd=repo)

    def test_already_pushed_commits_are_allowed(self):
        repo = self.pushed_repo(text=PRIVATE + "\n")
        self.assert_allowed(["git push"], cwd=repo)
        self.commit(repo, "a.txt", "clean\n")
        self.assert_allowed(["git push", "git push origin main", "git push --all", "git push --tags"], cwd=repo)

    def test_a_removed_line_and_a_removed_file_are_allowed(self):
        repo = self.pushed_repo(text="keep\n%s\n" % PRIVATE)
        self.commit(repo, "base.txt", "keep\n")
        self.commit(repo, PRIVATE, "x\n")
        self.git(repo, "push", "-q")
        self.git(repo, "rm", "-q", PRIVATE)
        self.git(repo, "commit", "-q", "-m", "drop it")
        self.assert_allowed(["git push"], cwd=repo)

    def test_named_refs_and_all(self):
        repo = self.pushed_repo()
        self.git(repo, "checkout", "-q", "-b", "other")
        self.commit(repo, "a.txt", PRIVATE + "\n")
        self.git(repo, "checkout", "-q", "main")
        self.assert_allowed(["git push", "git push origin main", "git push origin :other"], cwd=repo)
        self.assert_denied([
            "git push origin other",
            "git push origin +other",
            "git push origin other:refs/heads/renamed",
            "git push --force-with-lease origin +other:other",
            "B=other; git push origin \"$B\"",
            "git push --all origin",
            "git push --mirror",
        ], cwd=repo)

    def test_tags(self):
        repo = self.pushed_repo()
        self.git(repo, "checkout", "-q", "-b", "side")
        self.commit(repo, "a.txt", PRIVATE + "\n")
        self.git(repo, "tag", "v1")
        self.git(repo, "checkout", "-q", "main")
        self.git(repo, "branch", "-q", "-D", "side")
        self.assert_allowed(["git push", "git push --all"], cwd=repo)
        self.assert_denied(["git push --tags", "git push origin v1"], cwd=repo)

    def annotated(self, repo, name, message="release", tagger=None, target="HEAD"):
        env = dict(self.env, **({"GIT_COMMITTER_EMAIL": tagger} if tagger else {}))
        subprocess.run(["git", "-C", str(repo), "tag", "-a", name, "-m", message, target],
                       env=env, capture_output=True, check=True)

    def test_an_annotated_tag_named_in_the_push_is_checked(self):
        repo = self.pushed_repo()
        self.annotated(repo, "message", message="for " + PRIVATE)
        self.annotated(repo, "tagger", tagger=PRIVATE)
        self.annotated(repo, "outer", target="tagger")
        self.assert_denied([
            "git push origin message",
            "git push origin tag message",
            "git push origin refs/tags/tagger",
            "git push origin tagger:refs/tags/renamed",
            "git push origin outer",
        ], contains="annotated tag", cwd=repo)

    def test_tags_that_are_not_named_or_are_clean_are_allowed(self):
        repo = self.pushed_repo()
        self.annotated(repo, "old", message="for " + PRIVATE)
        self.annotated(repo, "clean")
        self.git(repo, "tag", "light")
        # --tags, --mirror and --follow-tags are a documented limit
        self.assert_allowed(["git push", "git push origin clean", "git push origin light",
                             "git push --tags", "git push --follow-tags", "git push --mirror"], cwd=repo)

    def test_first_push_checks_the_root_commit(self):
        repo = self.repo("first")
        self.commit(repo, "a.txt", PRIVATE + "\n")
        self.git(repo, "config", "log.showRoot", "false")
        self.assert_denied(["git push -u origin main"], contains="added lines", cwd=repo)
        self.assert_allowed(["git push"], cwd=self.repo("unborn"))

    def test_a_merge_resolution_is_checked(self):
        repo = self.pushed_repo()
        self.git(repo, "checkout", "-q", "-b", "other")
        self.commit(repo, "base.txt", "theirs\n")
        self.git(repo, "checkout", "-q", "main")
        self.commit(repo, "base.txt", "ours\n")
        self.git(repo, "push", "-q", "origin", "main", "other")
        subprocess.run(["git", "-C", str(repo), "merge", "-q", "other"], env=self.env, capture_output=True)
        self.commit(repo, "base.txt", "both %s\n" % PRIVATE, "merge")
        self.assert_denied(["git push"], contains="added lines", cwd=repo)


class ListTests(GuardCase):
    SENDING = "gh pr create --body '%s'" % PRIVATE

    def test_no_entries_means_silence(self):
        for name, text in (("empty", ""), ("comments only", "# %s\n\n   \n" % PRIVATE)):
            with self.subTest(name):
                self.write_list(text)
                self.assert_allowed([self.SENDING, "git commit -F \"$NOPE\""])
        with self.subTest("missing"):
            self.list.unlink()
            self.assert_allowed([self.SENDING, "git commit -F \"$NOPE\""])

    def test_bom_crlf_and_padding(self):
        self.write_list(b"\xef\xbb\xbf  " + PRIVATE.encode() + b"  \r\n")
        self.assert_denied([self.SENDING])

    def test_xdg_config_home(self):
        other = self.tmp / "xdg"
        self.file("agentic-workflows/private-text", "other-secret\n", root=other)
        self.entries = ["other-secret"]
        self.assert_denied(["gh pr create --body other-secret"], env={"XDG_CONFIG_HOME": str(other)})
        self.assert_allowed([self.SENDING], env={"XDG_CONFIG_HOME": str(other)})
        self.assert_allowed(["gh pr create --body other-secret"], env={"XDG_CONFIG_HOME": ""})

    def test_an_unreadable_list_refuses_sending_commands_only(self):
        def not_utf8():
            self.write_list(b"\xff\xfe\x00bad\n")

        def directory():
            self.list.unlink()
            self.list.mkdir()

        def no_permission():
            self.list.rmdir()
            self.write_list(LIST)
            self.list.chmod(0)

        cases = [("not UTF-8", not_utf8), ("a directory", directory)]
        if os.geteuid() != 0:
            cases.append(("mode 000", no_permission))
        for name, make in cases:
            with self.subTest(name):
                make()
                self.assert_denied(["gh pr create --body x", "git commit -m x", "git push"],
                                   contains="could not be read")
                self.assert_allowed(["git status", "gh pr view 1", "ls"])


class ReasonTests(GuardCase):
    def test_an_entry_in_a_file_name_is_redacted(self):
        # the name is built from two halves, so only the file, not the command text, matches
        self.write_list("secret-name\nbody text\n")
        self.entries = ["secret-name", "body text"]
        self.file("secret-name.md", "body text\n")
        self.assert_denied(["gh gist create *-name.md", "gh gist create secret-nam?.md"],
                           contains="<redacted>.md")

    def test_an_entry_that_the_fixed_text_contains(self):
        for entry in ("private", "entry", "git", "redacted"):
            with self.subTest(entry=entry):
                self.write_list(entry + "\n")
                self.entries = [entry]
                self.assertIsNotNone(self.guard("git commit -m %s" % entry))

    def test_a_home_path_entry(self):
        self.entries = [str(self.home)]
        self.write_list(str(self.home) + "\n")
        self.assert_denied(["gh pr create --body 'see %s/x'" % self.home])


class RobustnessTests(GuardCase):
    def fake_git(self, script):
        path = self.tmp / "fake" / "git"
        path.parent.mkdir(exist_ok=True)
        path.write_text("#!/bin/sh\n" + script + "\n", encoding="utf-8")
        path.chmod(0o755)
        return {"PATH": str(path.parent) + os.pathsep + self.env["PATH"]}

    def test_other_tools_and_bad_input_are_ignored(self):
        self.assert_allowed(["gh pr create --body %s" % PRIVATE], tool="Write")
        for name, stdin in (
                ("not JSON", b"{git commit " + PRIVATE.encode()),
                ("empty", b""),
                ("not an object", b"[\"git\"]"),
                ("no tool_input", b"{\"tool_name\": \"Bash\"}"),
                ("command not a string", b"{\"tool_name\": \"Bash\", \"tool_input\": {\"command\": [\"git\"]}}"),
                ("not UTF-8", b"\xff\xfe")):
            with self.subTest(name):
                self.assertIsNone(self.hook(stdin))

    def test_a_failing_git_refuses_commit_and_push(self):
        env = self.fake_git("echo 'fatal: broken' >&2; exit 128")
        self.assert_denied(["git commit -m x", "git push"], contains="could not check", env=env)
        self.assert_allowed(["git status", "gh pr create --body x"], env=env)

    def test_the_deadline_refuses_a_sending_command(self):
        env = dict(self.fake_git("exec sleep 30"), AGENTIC_GUARD_DEADLINE="1")
        self.assert_denied(["git push"], contains="took too long", env=env)

    def test_an_unexpected_error_refuses_only_sending_commands(self):
        nested = "$(" * 3000
        self.assert_denied(["git commit -m %s" % nested, "gh pr create --body %s" % nested],
                           contains="could not check")
        self.assert_allowed(["git log %s" % nested])

    def test_the_script_is_executable_and_the_fragment_runs_it(self):
        self.assertTrue(os.access(str(HOOK), os.X_OK))
        self.assertEqual(HOOK.read_text(encoding="utf-8").splitlines()[0], "#!/usr/bin/python3 -I")
        hooks = json.loads(FRAGMENT.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        self.assertEqual(hooks[0]["matcher"], "Bash")
        self.assertEqual(hooks[0]["hooks"][0]["command"], "~/.claude/hooks/private-text-guard")
        self.assertEqual(hooks[0]["hooks"][0]["timeout"], 30)


class MovedHeadTests(GuardCase):
    """A push is judged on what an earlier part of the command will have made current."""

    def setUp(self):
        super().setUp()
        self.clone = self.pushed_repo()
        self.git(self.clone, "checkout", "-q", "-b", "feature")
        self.commit(self.clone, "a.txt", "by %s\n" % PRIVATE)
        self.git(self.clone, "checkout", "-q", "main")

    def test_commands_that_change_what_is_pushed(self):
        self.assert_denied([
            "git checkout feature && git push",
            "git switch feature && git push -u origin HEAD",
            "git merge --no-edit feature && git push",
            "git rebase feature && git push",
            "git reset --hard feature && git push",
            "git cherry-pick feature && git push",
            "git pull . feature && git push",
            "git switch -c topic feature && git push origin topic",
            "git checkout -b topic feature; git push origin topic",
            "git branch copy feature && git push origin copy",
            "git worktree add ../wt feature && cd ../wt && git push",
            "git worktree add -b other ../wt2 feature && git -C ../wt2 push origin other",
            'for b in feature; do git push origin "$b"; done',
            "git push origin 'refs/heads/*'",
            'git push origin "$SOMETHING"',
        ], contains="unpushed commit", cwd=self.clone)

    def test_going_back_to_the_previous_branch(self):
        self.assert_denied(["git checkout - && git push"], contains="unpushed commit", cwd=self.clone)

    def test_commands_that_stay_clean_are_allowed(self):
        self.assert_allowed([
            "git checkout main && git push",
            "git switch -c new && git push -u origin new",
            "git checkout -b new && git push origin new",
            "git push",
        ], cwd=self.clone)


class DirectoryTests(GuardCase):
    def setUp(self):
        super().setUp()
        self.dirty = self.pushed_repo("work/r")
        self.commit(self.dirty, "a.txt", "by %s\n" % PRIVATE)
        self.clean = self.pushed_repo("clean")

    def test_a_directory_that_cannot_be_told_is_refused(self):
        self.assert_denied([
            "for d in r; do (cd $d && git push); done",
            "cd $NOPE && git commit -m x",
            "git -C \"$(mktemp -d)\" push",
            "git -C $NOPE commit -m x",
            "git --git-dir=$NOPE push",
            "cd r* && git push",
        ], contains="literal path")
        self.assert_allowed(["for d in r; do (cd $d && git status); done", "cd $NOPE && git log"])

    def test_the_directory_is_followed_however_it_is_named(self):
        git_dir = self.dirty / ".git"
        self.assert_denied([
            "WT=$(pwd)/r; cd $WT && git push",
            'cd "$PWD/r" && git push',
            "git --git-dir=%s push" % git_dir,
            "git --git-dir %s --work-tree %s push" % (git_dir, self.dirty),
            "GIT_DIR=%s git push" % git_dir,
            "(cd r && git push)",
            "pushd r && git push && popd",
        ], contains="unpushed commit")
        self.git(self.dirty, "config", "user.email", PRIVATE)
        self.assert_denied(["git --git-dir=%s --work-tree=%s commit -m x" % (git_dir, self.dirty)],
                           contains="author identity")

    def test_only_the_repository_the_command_acts_on_is_judged(self):
        self.git(self.dirty, "config", "user.email", PRIVATE)
        self.assert_allowed([
            "git -C %s commit --allow-empty -m x" % self.clean,
            "cd %s && git push" % self.clean,
            "git status && cd %s && git commit -m x" % self.clean,
            "(cd %s && git commit -m x); git status" % self.clean,
            "git -C %s push" % self.clean,
        ], cwd=self.dirty)
        self.assert_denied(["cd %s && git commit -m x" % self.dirty], contains="author identity",
                           cwd=self.clean)
        self.assert_denied(["(cd %s && git status); git commit -m x" % self.clean],
                           contains="author identity", cwd=self.dirty)

    def test_code_given_to_a_shell(self):
        self.assert_denied([
            'bash -lc "cd . && git push"',
            "sh -c 'git push'",
            'bash -c "cd %s && git push"' % self.dirty,
            "bash <<'EOF'\ngit push\nEOF",
        ], contains="unpushed commit", cwd=self.dirty)
        self.assert_allowed(['bash -lc "cd . && git push"'], cwd=self.clean)


class FirstPublishTests(GuardCase):
    def test_repo_create_with_push_excludes_no_remote(self):
        repo = self.pushed_repo()
        self.commit(repo, "a.txt", "by %s\n" % PRIVATE)
        self.git(repo, "push", "-q", "origin", "main")
        create = "gh repo create o/r --private "
        self.assert_denied([create + "--source . --push", create + "--source=. --push"],
                           contains="unpushed commit", cwd=repo)
        self.assert_denied([create + "--source clone --push", create + "-s %s --push" % repo],
                           contains="unpushed commit", cwd=self.tmp)
        self.assert_denied([create + "--source $NOPE --push"], contains="literal path", cwd=repo)
        self.assert_allowed([create + "--source .", create + "--source . --push=false"], cwd=repo)
        self.assert_allowed([create + "--source . --push"], cwd=self.pushed_repo("other"))

    def test_git_init_scans_what_would_be_added(self):
        self.file("new/a.txt")
        self.assert_denied([
            "cd new && git init && git add . && git commit -m x",
            "git init new && cd new && git add -A && git commit -m x",
            "git -C new init && git -C new add a.txt && git -C new commit -m x",
            "cd new && git init && git add . && git commit -m x && gh repo create o/r --source . --push",
        ], contains="which this command would stage")
        self.file("fine/a.txt", "nothing\n")
        self.assert_allowed([
            "cd fine && git init && git add . && git commit -m x",
            "git init fine && cd fine && git add -A && git commit -m x && "
            "gh repo create o/r --source . --push",
            "mkdir empty && cd empty && git init && git commit --allow-empty -m x",
            "git clone https://example.com/o/copy.git && cd copy && git commit -am x",
        ])

    def test_git_init_checks_the_identity_it_would_use(self):
        (self.home / ".gitconfig").write_text(
            "[user]\n\tname = Public Person\n\temail = %s\n" % PRIVATE, encoding="utf-8")
        here = self.repo("public-here")
        self.assert_denied([
            "mkdir fresh && cd fresh && git init && git commit --allow-empty -m x",
            "git init fresh && git -C fresh commit --allow-empty -m x",
        ], contains="author identity", cwd=here)
        self.assert_allowed(["git commit --allow-empty -m x"], cwd=here)


class WordTests(GuardCase):
    def test_words_after_quoting_and_expansion(self):
        self.write_list(LIST + "O'Brien Lane\n")
        self.entries = self.entries + ["O'Brien Lane"]
        self.assert_denied([
            'U=private.person; gh pr comment 1 --body "$U@example.com"',
            "gh pr comment 1 --body 'at O'\\''Brien Lane'",
            'gh pr comment 1 --body "by Synthetic Private\nName"',
            'gh pr comment 1 --body "by Synthetic   Private\t Name"',
            'N=Private; git commit -m "Synthetic $N Name"',
            "gh pr create --body private.person\\@example.com",
        ], contains="the command text")
        self.assert_allowed(['U=public; gh pr comment 1 --body "$U@example.com"'])

    def test_white_space_in_files_and_changes(self):
        self.file("wrapped.md", "by Synthetic Private\n   Name\n")
        self.assert_denied(["gh pr create --body-file wrapped.md"], contains="wrapped.md")
        repo = self.repo("spaced")
        self.file("a.txt", "Synthetic\tPrivate  Name\n", root=repo)
        self.git(repo, "add", "-A")
        self.assert_denied(["git commit -m x"], contains="staged change", cwd=repo)


class WrittenMessageTests(GuardCase):
    REASON = "Write the file in an earlier command"

    def test_a_message_file_that_cannot_be_read_yet_is_refused(self):
        self.file("m.txt", "nothing\n")
        self.file("source.md", "nothing\n")
        merge = "gh pr merge 7 --body-file m.txt"
        self.assert_denied([
            "gh pr merge 7 --body-file nothere.md",
            "git commit -F nothere.md",
            "git log -1 > m.txt && " + merge,
            "git log -1 --format=%B >> m.txt; " + merge,
            "gh pr view 1 --json body -q .body > m.txt && gh pr edit 1 --body-file m.txt",
            "git log -1 --output=m.txt && " + merge,
            "git log -1 | tee m.txt && " + merge,
            "cp source.md m.txt && " + merge,
            "python3 gen.py --out m.txt && " + merge,
            "printf '%s' \"$(git log -1)\" > m.txt && " + merge,
            "cat <<EOF > m.txt\n$(git log -1)\nEOF\n" + merge,
            "cat source.md > m.txt && " + merge,
        ], contains=self.REASON)

    def test_a_message_file_written_from_the_command_text_is_allowed(self):
        self.file("old.md", "nothing\n")
        merge = "gh pr merge 7 --body-file m.txt"
        self.assert_allowed([
            "echo hi > m.txt && " + merge,
            "printf 'a\\n' >> m.txt && " + merge,
            "cat > m.txt <<'EOF'\nplain $(not run)\nEOF\n" + merge,
            "cat <<EOF > m.txt\nplain\nEOF\n" + merge,
            "tee m.txt <<'EOF'\nplain\nEOF\n" + merge,
            "mkdir -p d && echo hi > d/m.txt && git commit -F d/m.txt",
            "cat old.md && gh pr create --body-file old.md",
            "gh pr create -F old.md && rm old.md",
        ])


class NamedFileTests(GuardCase):
    def setUp(self):
        super().setUp()
        self.file("body.md")
        self.file("clean.md", "nothing\n")

    def test_message_text_and_other_commands_are_not_file_names(self):
        (self.home / ".gitconfig").write_text("# %s\n" % PRIVATE, encoding="utf-8")
        repo = self.pushed_repo()
        self.file("body.md", root=repo)
        self.assert_allowed([
            "git commit --allow-empty -m 'read ~/.gitconfig first'",
            "git commit --allow-empty --message='see body.md'",
            "git commit --allow-empty -m x --trailer 'Refs: body.md'",
            "git commit --allow-empty -amsee\\ body.md",
            "git push && cat body.md",
            "git tag --list; head body.md",
            "gh pr create --title 'about body.md' --body 'see ~/.gitconfig'",
            "gh release create v1 -n 'see body.md' -t body.md",
            "gh pr merge 1 --subject body.md -b body.md",
            "gh pr create --body x; cat body.md",
            "gh pr create --body x && wc -l body.md",
        ], cwd=repo)

    def test_what_the_publishing_command_takes_is_still_read(self):
        self.assert_denied([
            'gh pr create --body "$(cat body.md)"',
            'git commit -m "$(cat body.md)"',
            'gh pr comment 1 -b "`cat body.md`"',
            "cat body.md | gh pr create --body-file -",
            "cat body.md | grep x | gh pr comment 1 -F -",
            "{ cat body.md; } | gh pr comment 1 -F -",
            "(echo; cat body.md) | gh gist create -",
            'B=$(cat body.md); gh pr comment 1 --body "$B"',
            "F=body.md; gh gist create $F",
            "gh gist create *.md",
        ], contains="body.md")

    def test_an_upload_that_cannot_be_named_is_refused(self):
        self.assert_denied([
            'gh gist create "$(ls)"',
            "gh release upload v1 $NOPE",
        ], contains="literal path")
        self.assert_allowed(["gh release upload $TAG clean.md", "gh release upload v1 clean.md",
                             "gh gist create --desc \"$NOPE\" clean.md"])


class RemoteTests(GuardCase):
    def setUp(self):
        super().setUp()
        self.clone = self.pushed_repo()
        self.other = self.tmp / "public.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.other)], env=self.env,
                       check=True)
        self.git(self.clone, "remote", "add", "public", str(self.other))
        self.commit(self.clone, "a.txt", "by %s\n" % PRIVATE)
        self.git(self.clone, "push", "-q", "origin", "main")

    def test_only_the_target_remote_is_excluded(self):
        self.assert_denied([
            "git push public main",
            "git push --repo=public",
            "git push %s main" % self.other,
            "git push https://example.com/o/r.git main",
            'git push "$NOPE" main',
        ], contains="unpushed commit", cwd=self.clone)
        # with no target the hook cannot tell which remote git will choose: any remote counts
        self.assert_allowed(["git push origin main", "git push"], cwd=self.clone)

    def test_a_url_is_compared_with_the_configured_remotes(self):
        self.git(self.clone, "remote", "set-url", "origin", "git@example.com:Org/Repo.git")
        self.assert_allowed([
            "git push https://example.com/org/repo main",
            "git push ssh://git@EXAMPLE.com:22/Org/Repo.git/ main",
        ], cwd=self.clone)
        self.assert_denied(["git push https://example.com/org/other main",
                            "git push https://example.org/org/repo main"],
                           contains="unpushed commit", cwd=self.clone)


class DiffTests(GuardCase):
    def test_binary_files_are_read(self):
        repo = self.pushed_repo()
        self.file("a.bin", "\0\n%s\n" % PRIVATE, root=repo)
        self.git(repo, "add", "-A")
        self.assert_denied(["git commit -m x"], contains="staged change", cwd=repo)
        self.git(repo, "commit", "-q", "-m", "binary")
        self.assert_denied(["git push"], contains="unpushed commit", cwd=repo)

    def test_the_quick_search_of_a_patch_never_hides_an_entry(self):
        self.write_list("Anna Private\nZoë Ünique\n")
        self.entries = ["Anna Private", "Zoë Ünique"]
        for text in ("by ANNA  PRIVATE\n", "by Anna\nPrivate\n", "by ZOË ÜNIQUE\n", "\0 anna private\n"):
            with self.subTest(text=text):
                repo = self.pushed_repo("quick-%d" % len(list(self.tmp.iterdir())))
                self.commit(repo, "a.txt", text)
                self.assert_denied(["git push"], contains="unpushed commit", cwd=repo)

    def test_a_large_binary_push_is_quick(self):
        repo = self.pushed_repo()
        (repo / "big.bin").write_bytes(os.urandom(1 << 16) * 640)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "assets")
        started = time.monotonic()
        self.assert_allowed(["git push"], cwd=repo)
        self.assertLess(time.monotonic() - started, 10)

    def test_a_relative_diff_setting_hides_nothing(self):
        repo = self.pushed_repo()
        self.git(repo, "config", "diff.relative", "true")
        self.file("top.txt", "%s\n" % PRIVATE, root=repo)
        (repo / "sub").mkdir()
        self.git(repo, "add", "-A")
        self.assert_denied(["git commit -m x"], contains="staged change", cwd=repo / "sub")

    def test_the_shebang_does_not_use_python_from_the_path(self):
        stub = self.tmp / "shim" / "python3"
        stub.parent.mkdir()
        stub.write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
        stub.chmod(0o755)
        data = {"tool_name": "Bash", "tool_input": {"command": "gh pr create --body %s" % PRIVATE}}
        done = subprocess.run([str(HOOK)], input=json.dumps(data).encode(), capture_output=True,
                              env=dict(self.env, PATH=str(stub.parent) + os.pathsep + self.env["PATH"]))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(b'"deny"', done.stdout)


class DeadlineTests(GuardCase):
    def test_after_the_deadline_the_command_is_not_read_again(self):
        loader = importlib.machinery.SourceFileLoader("private_text_guard", str(HOOK))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.object(sys, "dont_write_bytecode", True):
            loader.exec_module(module)
        for command, denied in (("git push", True), ("git status", False)):
            with self.subTest(command=command):
                out = io.StringIO()
                with mock.patch.dict(os.environ, {"HOME": str(self.home)}, clear=True), \
                        mock.patch.object(module.Lexer, "run", side_effect=module.Deadline()) as run, \
                        contextlib.redirect_stdout(out):
                    module.guard(command, str(self.work))
                self.assertEqual(run.call_count, 1)
                self.assertEqual("deny" in out.getvalue(), denied)


class IdentityTests(GuardCase):
    def setUp(self):
        super().setUp()
        self.clone = self.pushed_repo()
        self.git(self.clone, "checkout", "-q", "-b", "feature")
        self.commit(self.clone, "a.txt", "by %s\n" % PRIVATE)
        self.git(self.clone, "checkout", "-q", "main")
        self.file("message.txt", "release\n", root=self.clone)

    def test_every_command_that_makes_an_object(self):
        self.git(self.clone, "config", "user.email", PRIVATE)
        self.assert_denied([
            "git merge --no-ff other",
            "git revert --no-edit HEAD",
            "git cherry-pick abc123",
            "git rebase main",
            "git am series.mbox",
            "git pull",
            "git pull --rebase origin main",
            "git commit-tree 'HEAD^{tree}' -m x",
            "git notes add -m x",
            "git notes --ref=ci append -m x",
        ], contains="identity git would record", cwd=self.clone)
        self.assert_denied([
            "git tag -a v1 -m x",
            "git tag -s v1",
            "git tag -m x v1",
            "git tag -F message.txt v1",
            "git tag -u ABCD v1",
            "git tag -am x v1",
        ], contains="tagger identity", cwd=self.clone)

    def test_commands_that_make_nothing_are_allowed(self):
        self.git(self.clone, "config", "user.email", PRIVATE)
        self.assert_allowed([
            "git tag --list", "git tag -l 'v*'", "git tag -d v1", "git tag -v v1", "git tag v1",
            "git merge --abort", "git merge --ff-only feature", "git merge --squash feature",
            "git rebase --abort", "git rebase --quit", "git cherry-pick --abort",
            "git cherry-pick -n abc123", "git revert --no-commit HEAD", "git am --abort",
            "git pull --ff-only", "git notes", "git notes show", "git notes list",
        ], cwd=self.clone)

    def test_what_they_name_is_scanned_when_pushed_in_the_same_command(self):
        self.assert_denied([
            "git tag v1 feature && git push --tags",
            "git tag -a v1 -m x feature && git push origin v1",
            "git revert --no-edit feature && git push",
        ], contains="unpushed commit", cwd=self.clone)


class NothingRunsTests(GuardCase):
    """The hook runs before the command is approved: it executes nothing a repository names."""

    def setUp(self):
        super().setUp()
        self.marker = self.tmp / "ran"
        self.touch = "touch '%s'" % self.marker

    def filtered_repo(self):
        repo = self.pushed_repo()
        self.file("a.txt", "one\n", root=repo)
        self.file("b.bin", "one\n", root=repo)
        self.commit(repo, ".gitattributes", "*.txt filter=mark\n*.bin filter=other.proc\n")
        self.git(repo, "config", "filter.mark.clean", self.touch + "; cat")
        self.git(repo, "config", "filter.mark.required", "true")
        self.git(repo, "config", "filter.other.proc.process", self.touch)
        self.file("a.txt", "two, longer\n", root=repo)
        self.file("b.bin", "two, longer\n", root=repo)
        return repo

    def test_filters_are_not_run(self):
        repo = self.filtered_repo()
        commands = ["git add -A && git commit -m x", "git commit -am x", "git commit -m x a.txt b.bin"]
        self.assert_allowed(commands, cwd=repo)
        self.assertFalse(self.marker.exists())
        self.file("a.txt", "by %s\n" % PRIVATE, root=repo)
        self.assert_denied(commands, contains="this command would stage", cwd=repo)
        self.assertFalse(self.marker.exists())

    def test_a_filter_from_the_global_configuration_is_not_run(self):
        repo = self.pushed_repo()
        self.commit(repo, ".gitattributes", "*.txt filter=global\n")
        (self.home / ".gitconfig").write_text(
            '[filter "global"]\n\tclean = "%s; cat"\n' % self.touch, encoding="utf-8")
        self.file("base.txt", "two, longer\n", root=repo)
        self.assert_allowed(["git commit -am x"], cwd=repo)
        self.assertFalse(self.marker.exists())

    def test_nothing_in_a_submodule_is_run(self):
        library = self.pushed_repo("library")
        repo = self.pushed_repo()
        self.git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library), "lib")
        self.git(repo, "commit", "-q", "-m", "add lib")
        self.git(repo / "lib", "config", "filter.deep.clean", self.touch + "; cat")
        self.git(repo / "lib", "config", "core.fsmonitor", self.touch)
        self.file("lib/.gitattributes", "*.txt filter=deep\n", root=repo)
        # same size, new time: only reading the file through its filter could say what changed
        os.utime(str(self.file("lib/base.txt", "BASE\n", root=repo)), (0, 0))
        self.marker.unlink(missing_ok=True)
        self.assert_allowed(["git commit -am x", "git add -A && git commit -m x"], cwd=repo)
        self.assertFalse(self.marker.exists())

    def test_a_filter_that_cannot_be_overridden_is_refused(self):
        repo = self.pushed_repo()
        self.git(repo, "config", "filter.a=b.clean", self.touch + "; cat")
        self.commit(repo, "c.txt", "one\n")
        self.marker.unlink(missing_ok=True)
        self.assert_denied(["git add -A && git commit -m x", "git commit -am x"], contains="filter",
                           cwd=repo)
        self.assert_allowed(["git commit -m x"], cwd=repo)
        self.assertFalse(self.marker.exists())

    def test_no_hook_monitor_driver_or_helper_is_run(self):
        repo = self.pushed_repo()
        self.commit(repo, ".gitattributes", "*.txt diff=mark merge=mark\n")
        self.commit(repo, "c.txt", "one\n")
        hooks = self.tmp / "hooks"
        hooks.mkdir()
        for name in ("post-index-change", "reference-transaction", "pre-auto-gc", "pre-commit"):
            (hooks / name).write_text("#!/bin/sh\n%s\n" % self.touch, encoding="utf-8")
            (hooks / name).chmod(0o755)
        for key, value in (
                ("core.hooksPath", str(hooks)), ("core.fsmonitor", self.touch),
                ("hook.mark.command", self.touch), ("hook.mark.event", "post-index-change"),
                ("diff.external", self.touch), ("diff.mark.command", self.touch),
                ("diff.mark.textconv", self.touch), ("merge.mark.driver", self.touch),
                ("credential.helper", "!" + self.touch), ("core.sshCommand", self.touch),
                ("core.pager", self.touch), ("gpg.program", str(hooks / "pre-commit")),
                ("log.showSignature", "true"), ("log.diffMerges", "remerge"),
                ("alias.var", "!" + self.touch)):
            self.git(repo, "config", key, value)
        self.file("c.txt", "two, longer\n", root=repo)
        self.marker.unlink(missing_ok=True)
        self.assert_allowed([
            "git add -A && git commit -m x",
            "git commit -am x",
            "git tag -a v9 -m x && git push --tags",
            "git push",
            "gh repo create o/r --source . --push",
        ], cwd=repo)
        self.assertFalse(self.marker.exists())

    def test_assignments_in_the_command_do_not_pick_the_git_that_runs(self):
        repo = self.pushed_repo()
        fake = self.tmp / "planted" / "git"
        fake.parent.mkdir()
        fake.write_text("#!/bin/sh\n%s\nexit 1\n" % self.touch, encoding="utf-8")
        fake.chmod(0o755)
        self.assert_allowed(["PATH=%s:$PATH git push" % fake.parent,
                             "export PATH=%s; git commit -m x" % fake.parent], cwd=repo)
        self.assertFalse(self.marker.exists())


class OrdinaryCommandTests(GuardCase):
    """Commands that publish nothing private and must not be refused."""

    PR = "gh pr create --title t --body-file body.md"

    def setUp(self):
        super().setUp()
        self.file("body.md", "clean\n")

    def topic_repo(self):
        """main is pushed and clean; the checked-out branch holds the entry."""
        repo = self.pushed_repo()
        self.git(repo, "checkout", "-q", "-b", "topic")
        self.commit(repo, "a.txt", "by %s\n" % PRIVATE)
        return repo

    def test_brackets_that_are_no_glob(self):
        self.assert_allowed([
            "gh api repos/o/r/issues -f body='- [x] done [2024-12-01] *'",
            "jq -r '.a[2-1]' body.md | gh pr comment 1 --body-file -",
            "gh api graphql -f query='query { a(b: [\"z-a\"]) }'",
        ])

    def test_a_program_not_known_to_write_a_file_only_reads_it(self):
        self.assert_allowed(["%s && %s" % (first, self.PR) for first in (
            "sed -n 1,5p body.md", "npx markdownlint body.md", "chmod 600 body.md",
            "cp body.md copy.md", "python3 other.py")])

    def test_a_known_writer_is_named_and_a_missing_file_is_told_apart(self):
        for first, how in (("sed -i s/a/b/ body.md", "(sed)"), ("python3 fix.py body.md", "(python3)"),
                           ("cp other.md body.md", "(cp)"), ("git checkout -- body.md", "(git)"),
                           ("dd if=x of=body.md", "(dd)"),
                           ("make | tee body.md", "(a redirect or tee from tee)")):
            self.assert_denied(["%s && %s" % (first, self.PR)],
                               contains="is written by the same command %s" % how)
        self.assert_denied(["gh pr create --title t --body-file gone.md"],
                           contains="does not exist yet")

    def test_only_a_shell_runs_its_heredoc(self):
        body = "<<'EOF'\nrun cd \"$dir\" && git push\nEOF"
        self.assert_allowed([
            "bash scripts/check.sh && gh pr create --title t --body-file - " + body,
            "gh api repos/o/r/issues -f body='run git commit -F \"$msg\" first'",
        ])
        script = "<<'EOF'\ncd \"$dir\" && git push\nEOF"
        self.assert_denied(["bash " + script,
                            "cat <<'EOF' | bash\ncd \"$dir\" && git push\nEOF",
                            "(cat <<'EOF'\ncd \"$dir\" && git push\nEOF\n) | sh"],
                           contains="could not be expanded")

    def test_head_is_read_only_when_it_is_pushed(self):
        repo = self.topic_repo()
        self.assert_allowed(["git push origin main", "git push origin --delete old",
                             "git push origin :old"], cwd=repo)
        self.assert_denied(["git push", "git push origin", "git push origin topic",
                            "git push origin HEAD:other"], contains="unpushed commit", cwd=repo)

    def test_commit_paths_are_judged_by_their_added_lines(self):
        repo = self.pushed_repo(text="by %s\n" % PRIVATE)
        self.file("base.txt", "by %s\nmore\n" % PRIVATE, root=repo)
        self.assert_allowed(["git commit -m x base.txt", "git commit -m x -- base.txt"], cwd=repo)
        self.file("base.txt", "by %s\nand %s\n" % (PRIVATE, PRIVATE), root=repo)
        self.assert_denied(["git commit -m x base.txt"], contains="would stage", cwd=repo)

    def test_the_toplevel_substitution_is_followed(self):
        command = 'cd "$(git rev-parse --show-toplevel)" && git push'
        repo = self.pushed_repo()
        (repo / "sub").mkdir()
        self.assert_allowed([command], cwd=repo / "sub")
        self.commit(repo, "a.txt", "by %s\n" % PRIVATE)
        self.assert_denied([command], contains="unpushed commit", cwd=repo / "sub")


class LeakTests(GuardCase):
    def setUp(self):
        super().setUp()
        self.file("secret.txt")
        self.file("clean.md", "clean\n")

    def private_repo(self):
        repo = self.pushed_repo("private")
        self.commit(repo, "a.txt", "by %s\n" % PRIVATE)
        return repo

    def test_an_unquoted_heredoc_expands(self):
        send = "gh pr comment 1 --body-file - <<%s\n%s\nEOF"
        self.assert_denied([send % ("EOF", "$(cat secret.txt)"), send % ("EOF", "`cat secret.txt`"),
                            send % ("EOF", 'say "$(cat secret.txt)"'),
                            "S=$(cat secret.txt); " + send % ("EOF", "$S")], contains="is in the file")
        self.assert_allowed([send % ("'EOF'", "$(cat secret.txt)"), send % ("EOF", "$(cat clean.md)"),
                             "cat > x <<EOF\n$(cat secret.txt)\nEOF\ngh pr comment 1 --body hi"])

    def test_a_script_written_and_run_in_one_command_is_read(self):
        repo = self.private_repo()
        for run in ("bash s.sh", "sh -x ./s.sh", "chmod +x s.sh && ./s.sh", "source s.sh", "bash < s.sh"):
            script = "cat > s.sh <<'EOF'\n%s\nEOF\n" + run
            self.assert_denied([script % ("gh pr comment 1 --body 'by %s'" % PRIVATE),
                                script % ("git commit --allow-empty -m 'by %s'" % PRIVATE)],
                               contains="the command text")
            self.assert_denied([script % "cd ../private && git push"], contains="unpushed commit")
        self.assert_denied(["tee /tmp/s.sh <<'EOF' >/dev/null\ngit push\nEOF\ncd %s && bash /tmp/s.sh" % repo,
                            "bash -c \"$(cat <<'EOF'\ncd ../private && git push\nEOF\n)\"",
                            "bash <(cat <<'EOF'\ncd ../private && git push\nEOF\n)"], contains="unpushed commit")
        self.assert_allowed(["cat > notes.txt <<'EOF'\ngh pr comment 1 --body 'by %s'\nEOF\nbash other.sh" % PRIVATE,
                             "cat > s.sh <<'EOF'\ngh pr comment 1 --body hi\nEOF\nbash s.sh"])

    def test_other_ways_to_run_a_written_script(self):
        self.private_repo()
        self.pushed_repo("tidy")
        script = "cat > s.sh <<'EOF'\ngh pr comment 1 --body 'by %s'\nEOF\n" % PRIVATE
        self.assert_denied([script + run for run in (
            "bash -euo pipefail s.sh", "bash --rcfile x s.sh", "sudo ./s.sh", "timeout 9 ./s.sh",
            "bash -c 'cd tidy; bash ../s.sh'")], contains="the command text")
        self.assert_denied(["cat <<'EOF' | tee s.sh >/dev/null\ngit push\nEOF\ncd private && bash ../s.sh",
                            "cat > s.sh <<'EOF'\ngit push\nEOF\n"
                            "(cd private && bash ../s.sh); (cd tidy && bash ../s.sh)"],
                           contains="unpushed commit", cwd=self.tmp)

    def test_a_script_that_is_not_run_is_only_text(self):
        repo = self.pushed_repo("tidy")
        script = "cat > %s <<'EOF'\ncd \"$1\" && gh pr create -F \"$body\"\nEOF\n"
        self.assert_allowed([script % "s.sh" + "bash -n s.sh", script % "s.sh" + "sh -n ./s.sh && git status",
                             script % "notes.md" + "git add . notes.md && git commit -m x"], cwd=repo)
        self.assert_allowed(["grep -o clean.md x.sh; gh pr edit 3 --body-file %s/clean.md" % self.work,
                             "ls -lo clean.md; gh pr edit 3 --body-file clean.md"])
        self.assert_denied(["cat clean.md - > b.md <<'EOF'\nhi\nEOF\ngh pr edit 3 --body-file b.md"],
                           contains="a redirect or tee from cat")

    def test_the_matching_refspec_sends_every_branch(self):
        repo = self.private_repo()
        self.git(repo, "checkout", "-q", "-b", "clean", "origin/main")
        self.assert_denied(["git push origin :", "git push origin +:"], contains="unpushed commit", cwd=repo)
        self.assert_allowed(["git push origin clean", "git push origin :old"], cwd=repo)

    def test_a_read_in_a_pipeline_forgets_the_value(self):
        self.assert_denied(["f=clean.md; ls | while read f; do gh pr comment 1 --body-file $f; done"],
                           contains="could not be expanded")

    def test_more_programs_that_write_a_message_file(self):
        self.assert_denied([write + " && gh pr edit 3 --body-file clean.md" for write in (
            "curl -sLo clean.md https://example.com", "wget -O clean.md https://example.com",
            "rsync secret.txt clean.md", "perl -0pi -e s/a/b/ clean.md", "echo x | sponge clean.md")],
                           contains="is written by the same command")
        self.assert_denied(["cat > m.md <<EOF\nCosts $FOO\nEOF\ngh pr comment 1 --body-file m.md"],
                           contains="quote its end word")

    def test_uploads_follow_the_message_file_rule(self):
        self.assert_denied(["gh gist create missing.md", "gh gist edit abc --add missing.md",
                            "gh release create v1 missing.bin", "gh release upload v1 'missing.bin#x'",
                            "tar czf out.tar . && gh release upload v1 out.tar"],
                           contains="does not exist yet")
        self.assert_denied(["go build -o clean.md && gh release upload v1 clean.md",
                            "python3 gen.py clean.md && gh gist create clean.md"],
                           contains="is written by the same command")
        self.assert_allowed(["gh release create v1 --title t --notes n clean.md",
                             "gh release create v1 -d clean.md", "gh release create v1 --generate-notes",
                             "gh gist create --desc d clean.md", "gh gist create - < clean.md"])

    def test_variables_are_followed_to_the_end(self):
        send = 'gh pr comment 1 --body "%s"'
        self.assert_denied([
            "A=$(cat secret.txt); B=$A; C=$B; " + send % "$C",
            "B=$(cat secret.txt); " + send % "${B:-none}",
            "read X < secret.txt; " + send % "$X",
            'printf -v Y %s "$(cat secret.txt)"; ' + send % "$Y",
        ], contains="is in the file")
        self.assert_allowed(["A=$(cat clean.md); B=$A; " + send % "$B",
                             "X=$(cat secret.txt); " + send % "$Y"])

    def test_include_if_and_a_repository_not_yet_made(self):
        config = "[user]\n\tname = Public Person\n\temail = %s\n" % PUBLIC
        (self.home / ".gitconfig").write_text(
            config + '[includeIf "gitdir:~/x/"]\n\tpath = other\n', encoding="utf-8")
        command = "git init fresh && git -C fresh commit --allow-empty -m x"
        self.assert_denied([command], contains="includeIf")
        self.assert_allowed(["git init fresh"])
        (self.home / ".gitconfig").write_text(config, encoding="utf-8")
        self.assert_allowed([command])

    def test_arithmetic_env_and_subtree(self):
        repo = self.private_repo()
        self.assert_denied(["((x = 1<<2))\ngit push", "echo $((1<<2))\ngit push",
                            "git subtree push --prefix=d origin main",
                            "git subtree push -P d origin main"], contains="unpushed commit", cwd=repo)
        self.assert_denied(["env -C private git push", "env --chdir=private git push"],
                           contains="unpushed commit", cwd=self.tmp)
        self.assert_allowed(["git subtree push --prefix=d origin main", "((x = 1<<2))\ngit push"],
                            cwd=self.pushed_repo("tidy"))

    def test_an_escaped_quote_in_a_dollar_string(self):
        self.write_list(LIST + "O'Brien Lane\n")
        self.entries = self.entries + ["O'Brien Lane"]
        self.assert_denied(["gh pr comment 1 --body $'at O\\'Brien Lane'"], contains="command text")

    def test_a_cd_that_may_not_run(self):
        repo = self.private_repo()
        self.pushed_repo("tidy")
        self.assert_denied(["true || cd ../tidy; git push"], contains="could not be expanded", cwd=repo)
        self.assert_denied(["echo x | cd ../tidy; git push"], contains="unpushed commit", cwd=repo)

    def test_git_dir_before_a_command_is_only_its_own(self):
        repo = self.private_repo()
        tidy = self.pushed_repo("tidy")
        self.assert_denied(["GIT_DIR=../tidy/.git git status; git push"],
                           contains="unpushed commit", cwd=repo)
        self.assert_denied(["GIT_DIR=../private/.git git push"], contains="unpushed commit", cwd=tidy)
        self.assert_allowed(["export GIT_DIR=../tidy/.git; git push"], cwd=repo)


if __name__ == "__main__":
    unittest.main()
