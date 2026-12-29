"""Code delivery requirements in the shared and generated skills."""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def skill(name, tier=""):
    return (ROOT / tier / "skills" / name / "SKILL.md").read_text(encoding="utf-8")


def section(document, heading):
    body = document.split(heading + "\n", 1)[1]
    return re.split(r"(?m)^#{1,3} ", body, maxsplit=1)[0].strip()


def prose(document):
    return " ".join(document.split())


def both(name):
    return ("skills/%s/SKILL.md" % name, "codex/skills/%s/SKILL.md" % name)


BAR = "Where the repo names no bar, the bar is a score above 85 out of 100 with no finding open."

# Each rule is pinned whole: (files, first words, what follows it, its sentences in order). A
# dropped or weakened sentence fails, and so does an exception added anywhere inside the rule.
RULES = (
    (("claude/CLAUDE.md",), "- Git:", "\n- ", (
        "- Git: in a repo Hunter owns (not a fork, PR base is its own `main`), commit (`git commit "
        "-S --signoff`), push your own branch and open a draft PR (`gh pr create --draft`) without "
        "asking.",
        "Elsewhere, or when you cannot sign or push, stage the work and hand back the commands.",
        "Mark a PR ready and merge it only where that repo's instructions on `origin/main` say "
        "agents merge, only from the session Hunter is talking to, and only under the playbook's "
        "merge conditions, pinned to the scored head.",
        "Never push to `main`, force-push, tag, release, publish, approve or dismiss a review, or "
        "change branch protection or a ruleset.",
        "Never use `--admin`, except on a PR where Hunter told you to use it in this conversation.",
        "A merge that itself publishes, releases or deploys, someone else's PR, and a PR that "
        "changes merge rules, permissions, hooks, guards, `CODEOWNERS` or a release or publish "
        "workflow stay with Hunter.",
    )),
    (both("playbook"), "- **Merging.**", "\n- ", (
        "- **Merging.** Only where the repo's instructions on `origin/main` say that agents merge, "
        "and only the session Hunter is talking to, never a subagent: mark the PR ready and merge "
        "it with the method the repo names (squash where it names none), pinned to the scored head "
        "with `--match-head-commit`, once every merge condition in section 6 holds.",
        "Do not ask first and never end a turn on a merge question: when every condition holds, "
        "merge; when one does not, work on that condition.",
        "If branch protection or a permission check refuses the merge, stop and report it once; "
        "do not try another route.",
        "Never push to `main`, force-push, tag, release, publish, approve or dismiss a review, or "
        "change branch protection or a ruleset.",
        "Never use `--admin`, except on a PR where Hunter told you to use it in this conversation.",
        "These stay with Hunter: a merge that would itself publish, release or deploy; a PR opened "
        "by anyone but Hunter's own sessions; and a PR that changes merge rules, permissions, "
        "hooks, guards, `CODEOWNERS` or a release or publish workflow.",
    )),
    (both("playbook"), "3. Findings were fixed", "\n4. ", (
        "3. Findings were fixed in one batch and the fixes independently checked.",
        "Fix every finding of a review together, low ones included.",
        "Put a finding to Hunter, once and with a recommendation, only when its fix would widen "
        "the PR's scope or the reviewer calls it a limit of a heuristic check, and record the "
        "decision.",
        "Then a reviewer who did not write the fixes runs a fix check: it gets the findings, the "
        "diff from the scored head to the new head and the tree, confirms that each fix closes its "
        "finding, and reviews the fix diff as new code.",
        "Required findings were fixed and the fixes independently verified when that check passes.",
        "Record the evidence, or record that there were no actionable findings.",
        "A first score that meets the bar with no finding needs no second.",
        "Otherwise re-review and rescore the complete PR diff on the current head once, after the "
        "first fix batch.",
        "The latest full score is the one that counts.",
        "After it, a passed fix check carries the score to the new head.",
        "So does an update from `main` that merged without conflict, when the required checks pass "
        "on the new head and `main`'s new commits touch no file, package or directory the PR "
        "touches; when they do, a reviewer first checks those commits against the PR diff.",
        "Record a carried score with both heads; the head it was carried to is then the scored "
        "head.",
        "Score the full diff again only when a fix check or an incoming-commit check finds a "
        "medium or high finding, when a fix batch adds a file or a code path that no finding asked "
        "for, or when `main` merged with a conflict.",
        "Stop when a first score with no finding misses the repo's bar, when any later full score "
        "misses it, or when a fourth full score would be needed: bring Hunter the open findings "
        "and a recommendation.",
        "Nothing merges below the bar.",
    )),
    (both("playbook"), "4. Each PR was merged", "\n5. ", (
        "4. Each PR was merged into `main` through the authorized maintainer or process.",
        "An agent is that process only under section 1's merging rule, and only when all of these "
        "hold on the head it merges:",
        "- an independent scorer gave a score that meets the repo's bar, and the score, its scale, "
        "the reviewer and the head SHA are in a PR comment;",
        "- every required check concluded with success on that head, none pending; a repo with no "
        "required check names its gate command, and that passed on that head;",
        "- no finding is open and every review conversation is resolved;",
        "- the branch is as current with `main` as the repo requires.",
        "The session that asked for the review posts that comment.",
        "A carried score gets its own comment with both heads.",
        "Never put details of an unfixed vulnerability in a public comment.",
        "An independent scorer is the reviewer the repo requires, or else a `reviewer` in a fresh "
        "context that wrote none of the diff, is at least the tier of the model that wrote it, got "
        "the complete diff, the plan and the standards, and got neither the author's summary, the "
        "pass mark nor an earlier score.",
        "The session that orchestrated the work never scores it.",
        "Confirm that the merged PR head matches the scored head and record the merge revision.",
        "Follow section 1 for Git permissions and respect branch protections.",
    )),
)

# (files, a sentence each of them must carry)
SENTENCES = tuple((files, sentence) for files, sentences in (
    (both("playbook"), (
        "For the merging rule, a project file can opt in to agent merges or tighten the rule, and "
        "cannot loosen the rest of it.",
    )),
    (both("implement"), (
        "A first score that meets the bar with no finding needs no second.",
        "Otherwise fix every finding in one batch, low ones included, rerun the affected gates, "
        "have a reviewer who did not write the fixes run the playbook's fix check on the fix diff, "
        "then rescore the complete PR diff once on the new head.",
        "The latest full score is the one that counts.",
        "Carry it and rescore only as the playbook's definition of done says.",
        "Stop when a first score with no finding misses the repo's bar, when any later full score "
        "misses it, or when a fourth full score would be needed, and bring Hunter the open "
        "findings with a recommendation.",
        BAR,
        "Post the score in a PR comment, and each carried score in its own, as that definition "
        "says.",
        "Where the playbook's merging rule applies, mark the PR ready and merge it yourself, from "
        "the main session, once every merge condition holds.",
        "Judging a failed check, marking a PR ready and merging stay out of its brief.",
    )),
    (both("review"), (
        "Otherwise do not post anything.",
        "The one exception is the playbook's PR score comment in a repo Hunter owns.",
    )),
    (both("workstream"), (
        'ws next alpha "After review and CI pass on the final head, merge, or ask where agents do '
        'not merge" --as claude-a',
    )),
) for sentence in sentences)


class DeliveryTests(unittest.TestCase):
    def test_delivery_sections_match_between_claude_and_codex(self):
        sections = (
            ("playbook", "## 5. Handoff format"),
            ("playbook", "## 6. Definition of done for code delivery"),
            ("implement", "## 6. Deliver"),
            ("review", "### PR delivery score"),
            ("workstream", "### Close a code delivery item"),
        )
        for name, heading in sections:
            with self.subTest(skill=name, heading=heading):
                self.assertEqual(section(skill(name), heading),
                                 section(skill(name, "codex"), heading))
        reviewer = (ROOT / "agents/reviewer.md").read_text(encoding="utf-8")
        generated = (ROOT / "codex/agents/reviewer.toml").read_text(encoding="utf-8")
        guidance = reviewer.split("\n\nFor PR delivery, ", 1)[1].strip()
        self.assertIn("For PR delivery, " + guidance, generated)
        self.assertIn("assess the complete PR diff", guidance)
        self.assertIn("one numeric score", guidance)
        self.assertIn("no approval or merge authority", guidance)

    def assert_in_both_tiers(self, name, heading, required):
        for tier in ("", "codex"):
            body = prose(section(skill(name, tier), heading))
            for requirement in required:
                with self.subTest(tier=tier or "claude", requirement=requirement):
                    self.assertIn(requirement, body)

    def test_git_rule_contributes_in_own_repos_and_hands_off_elsewhere(self):
        self.assert_in_both_tiers("playbook", "## 1. Non-negotiables", (
            "In a repo Hunter owns, when the PR's base is that repo's `main` and the repo is not "
            "a fork",
            "git commit -S --signoff",
            "gh pr create --draft --repo <owner>/<repo>`, without asking.",
            "In any other repo, or if you cannot sign, push, or reach `gh`, stage with `git add` "
            "and hand off the remaining steps with the paste block; that handoff leaves delivery "
            "pending.",
            "pass it by a literal absolute path",
            "never get the same text out another way",
        ))
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                playbook = prose(skill("playbook", tier))
                self.assertNotIn("By default, stage with `git add`", playbook)
                self.assertNotIn("merge a PR, or approve or dismiss a review; Hunter does those",
                                 playbook)

    def test_merge_and_scoring_rules_are_pinned_whole(self):
        for files, start, end, sentences in RULES:
            for path in files:
                with self.subTest(file=path, rule=start):
                    document = (ROOT / path).read_text(encoding="utf-8")
                    self.assertEqual(document.count("\n" + start), 1)
                    rule = start + document.split("\n" + start, 1)[1].split(end, 1)[0]
                    self.assertEqual(prose(rule), " ".join(sentences))

    def test_each_skill_carries_its_delivery_sentences(self):
        for files, sentence in SENTENCES:
            for path in files:
                with self.subTest(file=path, sentence=sentence):
                    self.assertIn(sentence, prose((ROOT / path).read_text(encoding="utf-8")))

    def test_fix_check_then_carried_score_replaces_repeated_rescoring(self):
        self.assert_in_both_tiers("review", "### PR delivery score", (
            "run the fix check or the incoming-commit check it describes",
        ))
        for tier in ("", "codex"):
            for name in ("playbook", "implement", "review"):
                with self.subTest(tier=tier or "claude", skill=name):
                    document = prose(skill(name, tier))
                    self.assertNotIn("whenever a fix, branch update or other change", document)
                    self.assertNotIn("Repeat when the PR head or diff changes", document)
        for path in ("agents/reviewer.md", "codex/agents/reviewer.toml"):
            reviewer = prose((ROOT / path).read_text(encoding="utf-8"))
            for requirement in ("For a fix check, you get the earlier findings",
                                "`Score stands at <new head>` or `Full rescore needed: <why>`",
                                "Give no new number.",
                                "exits 8 while checks are pending"):
                with self.subTest(file=path, requirement=requirement):
                    self.assertIn(requirement, reviewer)

    def test_the_pass_mark_is_stated_only_in_implement(self):
        for path in both("implement"):
            with self.subTest(file=path):
                body = section((ROOT / path).read_text(encoding="utf-8"), "## 6. Deliver")
                self.assertIn(BAR, prose(body))
        # a percentage is a coverage target, a different thing
        mark = re.compile(r"\b85\b(?!%)")
        for path in ("claude/CLAUDE.md", *both("playbook"), *both("review"),
                     "agents/reviewer.md", "codex/agents/reviewer.toml"):
            with self.subTest(file=path):
                self.assertNotRegex((ROOT / path).read_text(encoding="utf-8"), mark)

    def test_the_runner_never_merges(self):
        for path in ("agents/runner.md", "codex/agents/runner.toml"):
            runner = prose((ROOT / path).read_text(encoding="utf-8"))
            never = runner.split("Never edit files", 1)[1].split("even if the brief asks", 1)[0]
            for act in ("merge a PR", "mark one ready"):
                with self.subTest(file=path, act=act):
                    self.assertIn(act, never)
            with self.subTest(file=path):
                self.assertNotIn("gh pr merge", runner)

    def test_delivery_requires_final_pr_score_verified_fixes_merge_and_apply(self):
        done = prose(section(skill("playbook"), "## 6. Definition of done for code delivery"))
        required = (
            "Each PR was opened and independently scored on its complete diff",
            "reviewer, numeric score and reviewed head SHA",
            "threshold and checks the repo requires",
            "Required findings were fixed and the fixes independently verified",
            "re-review and rescore the complete PR diff on the current head once, after the first "
            "fix batch",
            "Each PR was merged into `main`",
            "merged PR head matches the scored head",
            "The merged result was applied locally",
            "applied revision and the command or other evidence",
            "Keep code delivery open after staging, local review, opening the PR, "
            "or copying an unmerged branch locally",
            "A merge awaiting local application or verification also stays open",
            "Research, standalone reviews, and delegated work packages can meet their own acceptance criteria",
        )
        for requirement in required:
            with self.subTest(requirement=requirement):
                self.assertIn(requirement, done)
        for tier in ("", "codex"):
            with self.subTest(tier=tier or "claude"):
                self.assertNotIn("One review round", skill("implement", tier))

    def test_workstream_evidence_precedes_close(self):
        close = section(skill("workstream"), "### Close a code delivery item")
        for evidence in ("PR link", "final scored head SHA", "independent reviewer",
                         "numeric score", "verified fixes", "no actionable findings",
                         "merge to `main`", "applied revision", "verification evidence",
                         "each affected item", "includes each PR's merge"):
            with self.subTest(evidence=evidence):
                self.assertIn(evidence, prose(close))
        self.assertIn("Use any finished state only after every PR", close)
        self.assertLess(close.index("ws log alpha"), close.index("ws state alpha merged"))
        self.assertLess(close.index("ws state alpha merged"), close.index("ws state alpha done"))
        self.assertIn("includes <merge SHA>. Verified with", close)


if __name__ == "__main__":
    unittest.main()
