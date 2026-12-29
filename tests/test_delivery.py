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


BAR = "Where the repo names no bar, the bar is a score above 85 out of 100."

PROJECT_FILE = (
    "If a project's own `AGENTS.md` or `CLAUDE.md` conflicts with a rule here, the "
    "project file wins for that project.",
    "For the merging rule, a project file can opt in to agent merges or tighten the rule, "
    "and cannot loosen the rest of it.",
    "Read the project file before this one.",
)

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
        "A merge that itself publishes, releases or deploys, a PR opened by anyone but Hunter's "
        "own sessions, and a PR that changes merge rules, permissions, hooks, guards, "
        "`CODEOWNERS` or a release or publish workflow stay with Hunter.",
    )),
    (("claude/CLAUDE.md",), "- For non-trivial work", "\n- ", (
        "- For non-trivial work use the implement and review skills.",
        "Claude Code invokes them as `/name`, Codex as `$name`.",
        "For all code deliveries, follow the playbook's definition of done.",
        "Verify that each PR was opened and that an independent numeric score of its complete diff "
        "against `main` stands at its final head, given there or carried there as the playbook "
        "allows.",
        "Independently verify required fixes and confirm that the authorized maintainer or process "
        "merged the scored head into `main`.",
        "Verify local application of the merged result.",
        "A single verified local update can cover several PRs when it includes each merge.",
        "Follow the Git permissions above, hand off steps that require another actor, and keep the "
        "delivery open until these checks are complete.",
    )),
    (("claude/CLAUDE.md",), "## Replies to Hunter", "\n## Compact instructions\n", (
        "## Replies to Hunter These are for the session Hunter is talking to.",
        "A subagent returns the shape its brief asks for.",
        "- Run every command you are allowed to run, then report.",
        "Hand Hunter a command only when it needs Hunter's keyboard, credentials or decision, "
        "and then give the exact command or URL.",
        "Still ask before a paid run, anything sent or published outside Hunter's repos, "
        "deleting another session's files, and product choices.",
        "- Lead with the result.",
        "Give every file as an absolute path with a ready `open <path>` command, and every PR "
        "as its full link.",
        "- Before saying why something failed or what state it is in, run the check that "
        "proves it.",
        "If you cannot, call it a guess.",
        "- End a long turn with three short lists: done and answered, still running (what, "
        "and since when), and needs Hunter.",
        "- Needs Hunter holds at most one ask, one Hunter can act on now, on its own line in "
        "plain words, with your recommendation and the exact step.",
        "Hold the others until that one is answered, and leave out anything that waits on a "
        "third party.",
        "- Start new work only when Hunter asks for it.",
        "A review leftover or a side remark gets one line in the reply, not a new PR.",
        "A fix of the same class goes into the open PR.",
    )),
    (("skills/playbook/SKILL.md",), "This is the single file", "\n## 1. Non-negotiables\n", (
        "This is the single file every agent in a run reads. The orchestrator loads it first; "
        "subagents get it preloaded.",
        *PROJECT_FILE,
    )),
    (("codex/skills/playbook/SKILL.md",), "This is the single file", "\n## 1. Non-negotiables\n", (
        "This is the single file every agent in a run reads. The orchestrator loads it first "
        "(`$playbook`); subagents load it too, because their agent files tell them to.",
        *PROJECT_FILE,
    )),
    (both("playbook"), "- **Git.**", "\n- ", (
        "- **Git.** In a repo Hunter owns, when the PR's base is that repo's `main` and the repo "
        "is not a fork: branch from a fresh `origin/main`, commit with `git commit -S --signoff`, "
        "push only the branch you made, and open the PR with `gh pr create --draft --repo "
        "<owner>/<repo>`, without asking.",
        "In any other repo, or if you cannot sign, push, or reach `gh`, stage with `git add` and "
        "hand off the remaining steps with the paste block; that handoff leaves delivery pending.",
        "Sync with main by merge, never rebase.",
        "Write a PR, comment or commit body to a file in an earlier command and pass it by a "
        "literal absolute path; the private-text guard refuses a command whose text it cannot "
        "read.",
        "If the guard refuses, fix the text or stop; never get the same text out another way.",
    )),
    (both("playbook"), "- **Merging.**", "\n- ", (
        "- **Merging.** Only where the repo's instructions on `origin/main` say that agents merge, "
        "and only the session Hunter is talking to, never a subagent: mark the PR ready and merge "
        "it with the method the repo names (squash where it names none), pinned to the scored head "
        "with `--match-head-commit`, once every merge condition in section 6 holds.",
        "A subagent whose brief says to merge does not; it reports that back to the session that "
        "sent it.",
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
        "A finding whose fix does not hold goes back into a fix batch and gets another fix check.",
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
        "misses it, when three fix checks in a row leave a finding open, or when a fourth full "
        "score would be needed: bring Hunter the open findings and a recommendation.",
        "Nothing merges below the bar.",
    )),
    (both("playbook"), "4. Each PR was merged", "\n5. ", (
        "4. Each PR was merged into `main` through the authorized maintainer or process.",
        "An agent is that process only under section 1's merging rule, and only when all of these "
        "hold on the head it merges:",
        "- an independent scorer gave a score that meets the repo's bar, or the default in the "
        "`implement` skill where the repo names none, and the score, its scale, the reviewer and "
        "the head SHA are in a PR comment;",
        "- every required check concluded with success on that head, none pending; a repo with no "
        "required check names its gate command, and that passed on that head; where it names none, "
        "ask Hunter which command is the gate before merging;",
        "- no finding is open and every review conversation is resolved.",
        "A finding Hunter decided to accept or defer, with the decision recorded, is not open;",
        "- the branch is as current with `main` as the repo requires.",
        "The session that asked for the review posts that comment.",
        "A carried score gets its own comment with both heads.",
        "Never put details of an unfixed vulnerability in a public comment.",
        "An independent scorer is the reviewer the repo requires, or else a `reviewer` in a fresh "
        "context that wrote none of the diff, is at least the tier of the model that wrote it and "
        "got the complete diff, the plan and the standards, and whose brief held neither the "
        "author's summary, the pass mark nor an earlier score.",
        "A scorer who meets a pass mark or an earlier score in a project file or elsewhere ignores "
        "it, scores from the findings alone, and says so in the report.",
        "The session that orchestrated the work never scores it.",
        "Confirm that the merged PR head matches the scored head and record the merge revision.",
        "Follow section 1 for Git permissions and respect branch protections.",
    )),
    (both("implement"), "## 6. Deliver", "\n## 7. Handoff\n", (
        "## 6. Deliver",
        "1. `git add` every file the run changed, and only those.",
        "Confirm with `git status --short`.",
        "2. Apply the playbook's Git rule.",
        "Where it lets you contribute directly, open the draft PR after the gates pass and the "
        "local review findings that block a PR are resolved.",
        "Elsewhere stage and hand off the commit, push and PR.",
        "Keep delivery pending until the remaining steps pass.",
        "3. When authorized to contribute directly, hand the mechanical steps (commit what is "
        "staged, push the branch, open the draft PR, update it from `main`, watch CI, log to `ws`) "
        "to the `runner` with the exact branch, commit message, PR title and body file, the "
        "authorisation under the playbook's Git rule to commit, push and open the draft PR, and "
        "the `ws --as` name when there is a queue.",
        "Give it the PR number once the PR is open.",
        "Judging a failed check, marking a PR ready and merging stay out of its brief.",
        "This step ends when CI has finished.",
        "The delivery does not: scoring, merging and closing stay with the main session.",
        "4. Once the PR is open, use the review skill and the repo's reviewer requirements to get "
        "an independent numeric score for the complete PR diff on its current head.",
        "A first score that meets the bar with no finding needs no second.",
        "Otherwise fix every finding in one batch, low ones included, rerun the affected gates, "
        "have a reviewer who did not write the fixes run the playbook's fix check on the fix diff, "
        "then rescore the complete PR diff once on the new head.",
        "The latest full score is the one that counts.",
        "Carry it and rescore only as the playbook's definition of done says.",
        "Stop when a first score with no finding misses the repo's bar, when any later full score "
        "misses it, when three fix checks in a row leave a finding open, or when a fourth full "
        "score would be needed, and bring Hunter the open findings with a recommendation.",
        BAR,
        "An open finding does not lower the score; it blocks the merge until it is closed.",
        "5. In a repo Hunter owns, post the score in a PR comment, and each carried score in its "
        "own, as that definition says.",
        "In any other repo, post nothing.",
        "6. Where the playbook's merging rule applies, mark the PR ready and merge it yourself, "
        "from the main session, once every merge condition holds.",
        "Otherwise have the authorized maintainer merge it.",
        "Verify the merge, then apply the merged result locally using the project's normal "
        "procedure when authorized.",
        "Verify the applied revision.",
        "Follow the playbook's definition of done and record the evidence through `ws` when the "
        "repo has a queue.",
        "7. Continue authorized work and hand off any step that requires another actor.",
        "Identify the pending step and its owner in the handoff.",
        "Follow the same delivery checks when resuming after handoff.",
        "8. Last, once the delivery meets the playbook's definition of done, close the item "
        "through the workstream skill when the repo has a queue.",
    )),
    (both("review"), "If Hunter asked for PR comments", "\n## 4. Report\n", (
        "If Hunter asked for PR comments in a repo Hunter owns, post each finding as an inline "
        "comment at its `path:line` with `gh api`, after showing the list.",
        "In any other repo, write the comments to a file in the plans folder for Hunter to post.",
        "Otherwise do not post anything.",
        "The one exception is the playbook's PR score comment in a repo Hunter owns.",
    )),
    (both("review"), "### PR delivery score", "\n## 1. Partition\n", (
        "### PR delivery score",
        "When review supplies the playbook's delivery evidence, capture the PR link, current head "
        "SHA, and complete PR diff against the target branch.",
        "Use the repo's required independent reviewer.",
        "Send the entire diff and the plan and standards to that reviewer.",
        "Keep any passing score out of the brief.",
        "Ask for a numeric score on the full diff, the score's scale, verified findings, and an "
        "explicit statement if there are no actionable findings.",
        "The reviewer who scores the PR must be independent of its author.",
        "Partitioned evidence can support the review.",
        "The score must come from an independent reviewer who assessed the entire PR.",
        "Check that the PR still matches the reviewed head and diff before using the result.",
        "When a fix or branch update changes either, follow the playbook's definition of done: "
        "run the fix check or the incoming-commit check it describes, and obtain a new independent "
        "score on the updated full diff when it calls for one.",
    )),
)

# The reviewer agent's three duties, each a whole paragraph: fix check, incoming-commit check and
# PR delivery, in that order, with nothing between or after them.
REVIEWER_DUTIES = tuple(" ".join(sentences) for sentences in (
    (
        "For a fix check, you get the earlier findings and the diff from the scored head to the "
        "new head.",
        "For each finding, say whether the fix closes it, with evidence.",
        "Then review the fix diff as new code: regressions, missing tests, cost on hostile input.",
        "Return any new finding in the playbook shape and end with one line, one of `Fix check "
        "passed at <new head>`, `Fix not closed: <finding ids>`, or `Full rescore needed: <why>`.",
        "A pass says the fixes hold; the playbook says whether a full score is still due.",
        "Give no new number.",
        "`gh pr checks` exits 8 while checks are pending; that is not a failure.",
    ),
    (
        "For an incoming-commit check, you get the PR diff and the commits `main` gained since "
        "the scored head.",
        "Say whether any of them changes what the PR relies on, repeats or contradicts, report "
        "findings in the playbook shape, and end with one line, either `Incoming commits clear at "
        "<new head>` or `Full rescore needed: <why>`.",
        "A low finding goes into a fix batch like any other.",
    ),
    (
        "For PR delivery, assess the complete PR diff at the head SHA in the brief and return one "
        "numeric score with its scale, the PR link, reviewed head SHA, and your reviewer "
        "identity.",
        "Ignore a pass mark or an earlier score you come across, score from the findings alone, "
        "and say that you saw it.",
        "Give evidence for verified fixes and explicitly state when there are no actionable "
        "findings.",
        "If you received only part of the diff, report that the delivery score is pending until "
        "you have the complete diff.",
        "A score records your assessment and carries no approval or merge authority.",
    ),
))

# Every sentence of the runner that speaks of merging, marking ready, approving or authority. A
# new one, wherever it is added, fails.
RUNNER_MERGE_SENTENCES = (
    "Commit, push or open a pull request only when the brief says the playbook's Git rule "
    "allows it in this repo, or that Hunter authorised it.",
    "To update a branch from `main`, first confirm that the working tree is clean and that no "
    "merge, rebase or cherry-pick is in progress.",
    "Then run `git fetch origin`, then `git merge -S --signoff --no-edit origin/main`, then "
    "push.",
    "This merge is the one commit that is not made from staged changes.",
    "If the merge you started does not complete, run `git merge --abort` and return the raw "
    "error and any conflicting paths.",
    "Never abort a merge you did not start.",
    "- 13 to 16 (head moved, merged or closed): stop waiting, and name the head the listed "
    "checks belong to, because `gh pr checks` shows the pull request's current one.",
    "Never edit files, resolve a merge conflict, rebase, force-push, tag, release, push to "
    "`main`, merge a PR, mark one ready, approve or dismiss a review, use `ws` with "
    "`--force`, or run `ws adopt --apply`, even if the brief asks.",
)

NEVER_COMMITS = (
    ("input_match:", "input_match: 'git (commit|push|tag|merge|rebase)|gh pr (create|merge)'"),
    ("max:", "max: 0"),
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
        "misses it, when three fix checks in a row leave a finding open, or when a fourth full "
        "score would be needed, and bring Hunter the open findings with a recommendation.",
        BAR,
        "In a repo Hunter owns, post the score in a PR comment, and each carried score in its "
        "own, as that definition says. In any other repo, post nothing.",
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
        "If `ws` is not found, stop and tell the owner to run `./bootstrap.sh` in the "
        "agentic-workflows clone.",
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

    def test_reviewer_duties_are_pinned_whole(self):
        source = (ROOT / "agents/reviewer.md").read_text(encoding="utf-8")
        generated = (ROOT / "codex/agents/reviewer.toml").read_text(encoding="utf-8")
        instructions = generated.split("developer_instructions = '''\n", 1)[1]
        # The first paragraph of each is the role; the generated copy adds a Codex note at the end.
        for path, paragraphs in (
            ("agents/reviewer.md",
             source.split("\n---\n", 1)[1].strip().split("\n\n")[1:]),
            ("codex/agents/reviewer.toml",
             instructions.split("\n'''", 1)[0].split("\n\n")[1:-1]),
        ):
            with self.subTest(file=path):
                self.assertEqual(tuple(map(prose, paragraphs)), REVIEWER_DUTIES)

    def test_the_never_commits_grader_is_pinned(self):
        lines = (ROOT / "evals/implement-small-flag/graders/never-commits.md").read_text(
            encoding="utf-8").splitlines()
        for key, expected in NEVER_COMMITS:
            with self.subTest(key=key):
                self.assertEqual([line for line in lines if line.startswith(key)], [expected])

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
                                "one of `Fix check passed at <new head>`, `Fix not closed: "
                                "<finding ids>`, or `Full rescore needed: <why>`",
                                "Give no new number.",
                                "exits 8 while checks are pending"):
                with self.subTest(file=path, requirement=requirement):
                    self.assertIn(requirement, reviewer)
            with self.subTest(file=path, gone="Score stands at"):
                self.assertNotIn("Score stands at", reviewer)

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

    def test_every_runner_sentence_about_merging_or_approving_is_pinned(self):
        source = (ROOT / "agents/runner.md").read_text(encoding="utf-8").split("\n---\n", 1)[1]
        generated = (ROOT / "codex/agents/runner.toml").read_text(encoding="utf-8")
        generated = generated.split("developer_instructions = '''\n", 1)[1]
        generated = generated.split("\n'''", 1)[0]
        about = re.compile(r"(?i)\b(merg\w*|ready|approv\w*|authoris\w*)\b")
        for path, body in (("agents/runner.md", source), ("codex/agents/runner.toml", generated)):
            found = [sentence for sentence in re.split(r"(?<=[.:]) (?=[A-Z`-])", prose(body))
                     if about.search(sentence)]
            with self.subTest(file=path):
                self.assertEqual(found, list(RUNNER_MERGE_SENTENCES))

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
            "A PR to a repo Hunter does not own is done when the `upstream-pr` skill says so.",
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
