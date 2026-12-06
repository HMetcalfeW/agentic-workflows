# Divvy — work division across Claude tiers for Claude Code (design draft)

Draft date: 2026-10-24 · Status: proposal, nothing built · License: Apache-2.0 (LICENSE in this folder)

Recommended repo name: **`divvy`** (free under HMetcalfeW; alternates `foreman`, `dispatch`, `tiers`).
Suggested GitHub description: *Divvy splits a Claude Code task into subtasks and hands each to the
cheapest Claude model that does it reliably. Routing rules are measured by a built-in benchmark, not
assumed.*

## 0. Purpose

Divvy answers one question for the main session: **how should this piece of work be divided up, and
who gets each piece?** Concretely, for a task it decides

1. whether to split at all (a single dependent chain stays on the main model);
2. how to cut it into subtasks that can each be briefed in a few hundred words;
3. which tier runs each subtask (Haiku, Sonnet, Opus, Fable) and at what effort;
4. how each result is checked on the way back, and who checks it.

Everything else in this document, the agents, the rubric, the benchmark, exists to make those four
decisions well and to prove they are right on real work. The routing table is the means; the
dispatcher is the product.

## 1. What this is

A Claude Code plugin that gives the main session a small set of skills and pre-tiered agents so that
each subtask runs on the cheapest Claude model that is reliable for it, with a benchmark suite that
measures the routing policy instead of assuming it. Four tiers:

| Tier | Model ID | Input $/MTok | Output $/MTok | Cost vs Haiku |
|---|---|---|---|---|
| Haiku 5.5 | `claude-haiku-5-5` | 0.10 | 0.50 | 1x |
| Sonnet 5.5 | `claude-sonnet-5-5` | 2.00 | 10.00 | 20x |
| Opus 5.5 | `claude-opus-5-5` | 4.00 | 20.00 | 40x |
| Fable 5.1 | `claude-fable-5-1` | 10.00 | 50.00 | 100x |

Haiku 5.5 prices apply up to 100K-token prompts (0.50 / 2.50 beyond). Pricing from the Claude API
reference cached 2026-10-06; verify against the live pricing page before publishing numbers.

Two facts about this table drive the whole design:

- **The Haiku gap is enormous; the Sonnet–Opus gap is small.** Anything that can safely run on
  Haiku saves 95% or more. Choosing Sonnet over Opus saves only half. So the policy should be
  aggressive about pushing *checkable, narrow* work to Haiku, and relaxed about Sonnet vs Opus
  (default to Opus as the general worker; Hunter already prefers that for subagents).
- **Fable is 2.5x Opus.** Reserve it for judgment that Opus measurably gets wrong: ambiguous specs,
  long-horizon planning, security reasoning, and independent review of Opus output.

## 2. What Anthropic's own cost guidance says (and the design obeys)

Source: the bundled `claude-api` skill, `shared/cost-optimization.md` §2.6–2.7 and the workload-shape
table. These are Anthropic's measured runs, not folklore.

1. **Optimize cost per completed task, not per token.** A cheap model that fails bills its tokens,
   then the retry, then the downstream damage.
2. **Sweep effort before changing model.** Research and knowledge work is nearly flat across
   effort levels (`low` gave up a few points for a third to a half off). Long-horizon coding is a
   real tradeoff (single-digit pass-rate loss per step down). Effort is the first lever; tier is last.
3. **The frontier model at low effort often beats a smaller model on cost per *solved* task.**
   The ranking flipped by workload in Anthropic's runs. A design that never measures this cell is
   guessing.
4. **Re-run failures at higher effort/tier.** With a usable failure signal (tests, checker,
   validator), run everything cheap and re-run only failures higher. This held the pass rate of
   running everything at the higher setting, or slightly beat it, for a little over half the cost,
   counting the failed cheap attempts. This is the core cascade pattern, and it only works when
   there is a checker.
5. **Price the tail, not the median.** On the typical task every model looks the same; the bill is
   decided by the hard tenth. In one 20-problem run, two problems carried 43% of spend.
6. **Orchestrator–worker pays only when there is bulk to hand off.** Many independent pieces,
   ideally more than one context window. On a single dependent chain that fits in context, the
   coordinator's model alone at lower effort beat the orchestrator every time measured.
7. **Advisor (cheap executor consults a frontier model) is fragile.** The consult rate is the weak
   variable; the flagship pairing landed on the executor's own effort curve. Sweep effort and price
   the stronger model alone first.
8. **Caches are model-scoped and subagents start a fresh prefix.** Every tier switch forfeits cache
   reuse; the handoff must carry enough context to stand alone.
9. **Keep-or-revert needs repeated trials.** Around fifty cases and five trials per configuration is
   the production bar; a one-case swing decides nothing.

The literature review in §6 either corroborates or qualifies each of these.

## 3. Claude Code mechanics the design is built on

Verified against the Claude Code docs on 2026-10-24 by the mechanics review. Doc URLs are in §9.

| Need | Mechanism | Constraint |
|---|---|---|
| Pin a tier for a role | `agents/<role>.md` frontmatter `model: haiku|sonnet|opus|fable` plus `effort:` | A per-invocation `model` passed by the orchestrator outranks it; only `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` makes an env var win over everything |
| Run a skill on a tier | `SKILL.md` frontmatter `model:` (per-turn when inline) or `context: fork` + `agent: <role>` | On fork, precedence between the skill's `model` and the agent's is undocumented; set it in one place only |
| Ship skills and agents together | Plugin layout: `.claude-plugin/plugin.json`, `skills/`, `agents/`, `hooks/hooks.json`, `evals/` | Plugin `settings.json` keeps only `agent` and `subagentStatusLine`; env pins and telemetry must be set by the user |
| Plugin agents | Honor `model`, `effort`, `tools`, `skills`; ignore `permissionMode`, `hooks`, `mcpServers`, `initialPrompt` | Put hooks in `hooks/hooks.json` |
| Log cost per tier (light) | `PostToolUse` hook on `Agent`: `tool_response` carries `resolvedModel`, `totalTokens`, `usage` | Final request only; verify on the installed build |
| Log cost per tier (authoritative) | OpenTelemetry `claude_code.api_request` with `model`, `cost_usd`, tokens, `query_source`, `agent_id` (v2.1.310+) | User must enable `CLAUDE_CODE_ENABLE_TELEMETRY=1`; `OTEL_LOG_TOOL_DETAILS=1` for real agent names |
| Benchmark a tier | `claude plugin eval --model <tier>` pins the agent under test; graders `regex`, `tool_used`, `tool_order`, `file_exists`, `llm`, `baseline`; results in `results/<ts>/aggregate-result.json` with `costUsd` | Sandbox withholds `CLAUDE_CODE_*` env, so tier routing must live in the plugin's agent files, not the user's env; per-run token counts not in documented fields |
| Install | Claude Code: `/plugin marketplace add HMetcalfeW/divvy` then `/plugin install divvy@divvy`. APM: `apm install HMetcalfeW/divvy` | Needs `.claude-plugin/marketplace.json` and an `apm.yml` in the repo root; APM's Claude deploy path and plugin-format support are undocumented, test them |
| Version floor | v2.1.251+ for the current model-precedence order; v2.1.310+ for `agent_id` on OTel events | Document in README |

Two things the docs do not settle and the first build must test: whether a skill's `agent:` field
accepts a namespaced plugin agent (`tiers:scout`), and whether the eval `--model` flag overrides a
plugin agent's own `model`. If the second is true, the benchmark compares *tiers* by pinning;
if false, each tier needs its own agent file variant.

## 4. Architecture

```
<repo>/
  .claude-plugin/plugin.json          name, version, description
  .claude-plugin/marketplace.json     so `/plugin marketplace add HMetcalfeW/<repo>` works
  agents/
    scout.md        haiku   read-only locate/grep/summarize; Explore-shaped tool set
    checker.md      haiku   run tests/lint/build and report pass/fail with the output
    verifier.md     sonnet  confirm or refute a specific claim against the code with evidence
    worker.md       sonnet  apply a precisely specified change; stop if the spec is ambiguous
    builder.md      sonnet  implement a feature or fix from a spec, with tests (Hunter: trial Sonnet here; Opus on escalation)
    reviewer.md     opus    independent review; receives code, never the author's conclusion (Fable variant for Opus/Fable-authored work and security)
    researcher.md   opus    research lead; frames questions, fans out to scouts, synthesizes with citations (Fable for the hardest)
    architect.md    fable   design, plans, ambiguous specs, hard debugging (Opus at xhigh is the measured-equivalent fallback)
  skills/
    route/SKILL.md        the decision rubric (§5); inline, runs on the main model
    delegate/SKILL.md     brief templates per role so handoffs stand alone (fresh prefix, no history)
    escalate/SKILL.md     cascade protocol: cheap first, checker, re-run failures one tier up
    verify/SKILL.md       independent-reviewer protocol (code in, verdict out, no anchoring)
    tier-bench/SKILL.md   runs the eval suite per tier, writes the comparison table
    cost-report/SKILL.md  summarizes the hook log by role and tier for the session
  hooks/hooks.json        PostToolUse(Agent) -> append JSONL {role, resolvedModel, usage, duration_ms}
  evals/                  one case per task category x difficulty, graders per case (§7)
  README.md               install, routing table with evidence links, how to re-run the benchmark
```

Design rules:

- **The router is a rubric, not a classifier.** Trained routers (RouteLLM, Hybrid LLM) need a
  labeled distribution and miscalibrate off-distribution; inside Claude Code the main model already
  sees the task and can apply a short, evidence-backed rubric. The rubric's job is to make the
  routing decision explicit and auditable, and to default correctly when unsure (one tier up).
- **Role, not tier, is the unit.** The orchestrator asks for a `scout` or a `reviewer`; the agent
  file decides the model. Changing the policy after a benchmark is a one-line edit per agent file,
  and the eval re-runs against the same case set.
- **Cascades only where there is a checker.** `escalate` refuses to cascade a task with no failure
  signal; it routes straight to the tier the rubric names. This is the single most important guard
  against the "cheap model fails, we pay twice" failure mode.
- **Verification is independent and at least the producer's tier.** The reviewer gets the diff and
  the spec, not the builder's summary. (The literature on weak judges in §6 sets the floor.)
- **Briefs carry everything.** Because a subagent starts with no history and no cache, the
  `delegate` templates force the orchestrator to state goal, what is already ruled out, the files
  worth reading, the scope boundary, and the exact output shape. This is the mitigation for
  context-handoff loss.
- **Don't route when routing can't win.** Single dependent chain that fits in context, tiny tasks,
  or work where the decider needs the intermediate detail: the rubric says "do it yourself".

## 5. Routing rubric (v0, evidence-backed; the benchmark in §7 replaces it with measured numbers)

Classify each subtask on three axes, then read the table.

- **Checkable?** Is there a cheap, sound pass/fail signal: tests, compiler, linter, grep hit, schema
  validation, file exists, diff applies? Model self-critique does not count (§6.3).
- **Narrow?** Can the task be fully specified up front in a brief of a few hundred words with named
  files, so the worker never needs the conversation history?
- **Judgment?** Ambiguity, design choice, security reasoning, novel debugging, or a long dependent chain.

Confidence: **High** = Anthropic measurements on the 5.5 family or several primary sources agree;
**Med** = strong indirect or older-family evidence; **Low** = plausible, unmeasured. Evidence tags
expand in §6 and §9.

| Task shape | Examples | First tier (effort) | On failure | Verify | Conf. | Evidence |
|---|---|---|---|---|---|---|
| Classify, triage, route | label an issue; pick a handler; decide "is this a doc or code change" | Haiku (low–med) | Sonnet on low confidence | log decisions; sample-audit | High | Anthropic positions Haiku for "classification, extraction, and routing"; TwinRouterBench 71% of agent steps need only the cheapest tier |
| Locate and summarize code, read-only | "where is X handled"; list call sites; summarize a package | Haiku `scout` (low–med), prompt ≤100K | none | orchestrator re-reads every cited `file:line`; reject unverifiable claims | High | Scrouting: a 7B scout's verified handoff lifted cheap fixers to Opus-level solves; Claude Code docs suggest an `Explore` override on haiku; Haiku 5.5 ProgramBench 82.0 > Sonnet 79.7 |
| Run tests, build, lint and report | `go test`, `golangci-lint`, `make build` | Haiku `checker` (low) | n/a | exit code is ground truth; orchestrator reads raw output on failure | High | mechanical; tool-call steps ~0% high-tier in TwinRouterBench |
| Extract structured data from provided text ≤100K | pull fields into JSON; parse logs | Haiku (med) | Sonnet | schema validation; sample-audit by Sonnet | High | Haiku positioning; UCCI NER cascade 31% cheaper at F1 0.91 |
| Summarize or retrieve across >100K or lexically indirect text | long design docs; needle questions | Sonnet | Opus | needle spot-checks | Med | NoLiMa: 11/13 models fall below 50% of short-context performance at 32K; Haiku price is 5x above 100K |
| Apply a precisely specified edit | location and change given; rename; add a flag | Haiku `worker` (med) | Sonnet after **one** failed check, then Opus | compile and tests, never self-review | Med | Haiku ≈ Sonnet on FrontierCode at max (46.4 vs 46.2); but TwinRouterBench found cheap tiers under-deliver most on mid-trajectory editing steps, so measure this row first |
| Well-scoped bug fix or small feature, clear spec | failing test → fix; add a validated flag | Sonnet `builder` (med–high) | Opus | tests, then fresh-context review at Sonnet or Opus | High | Anthropic: Sonnet for well-scoped bug fixing; Terminal-Bench 4.0 Sonnet 70.6 ≥ Opus 66.4; SWE-bench Pro 81.3 vs 89.9 shows the gap on harder work |
| Knowledge question or explanation | "why does viper do X"; explain an algorithm | Sonnet (high) | — | self-consistency only for critical answers | High | GPQA Diamond: Sonnet 5.5 = Opus 5.5 = 91%; an Opus advisor added nothing |
| Ambiguous spec, multi-file refactor, architecture, planning | node-identity refactor; cross-namespace design | Fable `architect` (high), or Opus (xhigh) | — | plan reviewed in a fresh Opus context or by Hunter before execution | High | Anthropic matrix; `opusplan`; PEAR: a weak planner hurts more than a weak executor; scaling study −70% for multi-agent on sequential planning |
| Long-horizon autonomous coding, or novel debugging where Opus at xhigh/max fails | multi-hour agentic runs | Fable (high) | — | independent Opus review + tests | Med | Anthropic: move to Fable only when Opus evals at xhigh/max fall short; Opus 5.5 ≥ Fable 5.1 on most launch evals; Fable advisor on Opus coding +1.7 pts at 2.1x cost (noise) |
| Security review | vulnerability hunting; threat-model a change | Opus (max) | Fable second opinion | second independent reviewer; SAST where available; handle `refusal` | Med | Claude Code docs: `max` for security; example security reviewer uses opus; cyber refusals can redirect to Opus 4.8 |
| Review a diff produced by Haiku or Sonnet | PR review | Sonnet `reviewer` (high, thinking) | — | tests first; pairwise with randomized order if comparing | Med-High | JudgeBench: judge accuracy ≈ solver accuracy; CodeJudgeBench: thinking + pairwise; Cheap Verifiers: false-accept up to 0.55 when both are cheap |
| Review a diff produced by Opus or Fable | PR review | Fable `reviewer` in a fresh context (Opus acceptable for Sonnet-authored diffs) | — | reviewer sees only diff + criteria; told to report correctness gaps only | Med | JudgeBench: Claude 3 Haiku 33% vs 3.5 Sonnet 64%; Panickssery: same-model self-preference; Anthropic best practices on fresh-context review |
| Deep research or wide fan-out | survey many sources; audit many files | Opus or Fable `researcher` + Haiku `scout` workers (Sonnet workers when they need judgment) | — | workers return citations and `file:line`; lead synthesizes; cap worker count | Med | Anthropic research system: Opus lead + Sonnet workers beat solo Opus by 90% at ~15x tokens; pays only for long-tail or >1-context work |
| Single dependent chain of implementation steps | most ordinary edits in one session | **do it on the main model at tuned effort; no delegation** | — | tests | High | Anthropic: coordinator alone at lower effort won every measured case; Cognition "don't build multi-agents"; Laban: 39% drop when the spec arrives in pieces |

Effort defaults per role: `scout`/`checker` low; `worker`/`verifier` medium; `builder` high;
`reviewer`/`researcher` high; `architect` high on Fable (xhigh if run on Opus). Sweep effort before
changing tiers (§2.2).

Hunter's stated preference (2026-10-24): **Opus and Fable for design, research, and review; try
Sonnet for implementation.** The rubric encodes that directly: `architect` on Fable, `researcher`
and `reviewer` on Opus with Fable variants, `builder` and `worker` on Sonnet, Haiku only where the
task is checkable and narrow. The evidence agrees on every row except that it would also accept Opus
for design; Fable there is a preference, and the benchmark will show what it costs.

### Routing principles the rubric encodes

1. **Route by role, escalate by trajectory.** Pre-hoc routers that read only the task description do
   not beat trivial baselines on coding (Dekoninck et al. on SWE-Bench; SWE-Router's embedding
   baselines at 0.37–0.57 AUC). The only coding router design with evidence of working is
   *trajectory-conditioned*: let the cheap tier take a few steps, then escalate on the observed
   result (SWE-Router). So `escalate` watches the checker, not the prompt.
2. **The handoff is the lever, not the router.** Scrouting's no-router ablation (always the cheapest
   fixer, with a verified handoff) matched the routed system. Routing buys cost, not accuracy; the
   brief buys accuracy. `delegate` templates are therefore the most important skill in the set.
3. **Verifier tier ≥ producer tier, and never the producer.** Judge accuracy tracks solver accuracy
   (JudgeBench). Cheap-on-cheap verification has a false-accept rate up to 0.55 (Cheap Verifiers).
   Self-critique can be net negative (Huang; Stechly). Sound non-model checks dominate everything.
4. **Cascade only with a sound checker.** RouterBench: cascades approach the oracle when judge error
   ≤ 0.1 and collapse past 0.2. Without a checker, go straight to the rubric's tier.
5. **Don't delegate a dependent chain.** Orchestration pays for a plan, a handoff, and a merge that
   one model gets for free (Anthropic; Kim et al. −70% on sequential planning).
6. **Effort before tier.** Anthropic: "tuning effort is often a better lever than switching models."
7. **Keep Haiku prompts under 100K tokens.** The price is 5x above that and the newer tokenizer
   uses ~30% more tokens than Haiku 4.5. `scout` must cite, not slurp.
8. **Have a refusal branch.** Opus 5.5, Sonnet 5.5 and Fable 5.1 can return `stop_reason: refusal`
   on cyber/bio content; Haiku 5.5 has no server-side fallback. Security work needs the branch.

## 6. Evidence synthesis

The full research report with every citation is `RESEARCH.md` beside this file. This section is the
part that changed the design.

### 6.1 What routing can and cannot buy

- **Headline savings are from easy chat/QA distributions.** FrugalGPT "up to 98%"; RouteLLM 73% fewer
  strong calls at 95% quality on MT-Bench but only ~29% on MMLU. On realistic agentic or production
  workloads the measured savings cluster at **30–55%**: TwinRouterBench 53% on SWE-bench Verified
  (75/100 solved at $25.66 vs 74/100 at $54.73), RLM-Cascade 45.8% on real Claude Code requests,
  UCCI 31% on production NER.
- **Routing done badly is far worse than no routing.** TwinRouterBench's rule-based router cost
  $172.56 against $54.73 for the strong model alone.
- **Solve sets are nested.** On SWE-bench the weaker model's solves are almost a subset of the
  stronger model's (containment 0.94 Verified, 0.77 Pro). No learned router beat always-strongest on
  accuracy. Routing is a cost problem.
- **Pre-hoc routers miscalibrate off-distribution.** RouteLLM at random on MMLU until 2% in-domain
  data was added; Shnitzer's correctness predictors at 0.59 accuracy on held-out tasks; the Moslem
  survey documents "routing collapse" and distribution-shift gaps. A rubric applied by the main model
  avoids the trained-router problem but inherits a different one: the main model must be honest about
  task difficulty, which SWE-Router argues a task description alone cannot reveal.
- **Where the high tier is actually needed.** TwinRouterBench's step-level labels: 71% of all agent
  steps are cheapest-tier-sufficient; tool calling, summarization and RAG have ~0% high-tier steps;
  SWE-bench is the exception at 50% high-tier, concentrated in the mid-trajectory editing and
  test-running steps where the router under-predicted need 73% of the time.

### 6.2 Tier gaps on the Claude 5.5 family (Anthropic system cards, max effort unless noted)

| Eval | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | Fable 5.1 |
|---|---|---|---|---|
| SWE-bench Pro | 64.8 | 81.3 | 89.9 | – |
| SWE-bench Multilingual | 83.7 | 90.3 | 93.9 | – |
| Terminal-Bench 4.0 | 39.2 | **70.6** | 66.4 (xhigh) | 55.8 |
| Terminal-Bench-Science | 20.6 | 59.9 | 58.7 | 52.6 |
| FrontierCode Main | 46.4 | 46.2 (52.1 xhigh) | 54.4 | 50.3 |
| ProgramBench (long-context coding) | **82.0** | 79.7 | 91.2 | – |
| HLE no tools | 45.9 | 56.9 | 64.4 | – |
| GPQA Diamond | – | 91 | 91 | – |
| GDPval-AA (Elo) | 1620 (1277 at default medium) | 1844 | 1846 | 1735 |
| OSWorld 2.1 | 72.4 | 83.9 | 87.2 | 80.7 |

Readings: Haiku is at parity on long-context coding and on FrontierCode at max effort, and far
behind on terminal/agentic work and multi-file engineering. Sonnet matches or beats Opus on
terminal work, knowledge QA and the professional-task Elo, and trails by 8–9 points on the hardest
coding set. **Opus 5.5 is at or above Fable 5.1 on most launch evals**; Anthropic's own advice is to
move to Fable only when Opus at xhigh/max falls short on your evals. Fable's launch scores were run
with safeguards on. Haiku's score at its default `medium` effort is far below its `max` score
(GDPval 1277 vs 1620), so the effort setting, not just the tier, decides Haiku's usefulness.

Independent: Artificial Analysis has Sonnet 5.5 at max using ~60% more output tokens per task than
Opus 5.5 at max, so per-token price does not predict per-task cost at the Sonnet–Opus boundary.

### 6.3 Verification

- Judge accuracy mirrors solver accuracy on hard, objectively-labelled problems (JudgeBench: Claude
  3 Haiku 33%, Claude 3.5 Sonnet 64%; random = 50). A cheaper tier is not a reliable gate on a
  stronger tier's hard output.
- Thinking on and pairwise comparison with randomized order materially improve code judges
  (CodeJudgeBench); presentation order alone shifts accuracy.
- Self-correction without external feedback does not work and can degrade output (Huang et al.;
  Stechly et al. "performance collapse with self-critique"). Sound external verification keeps most
  of the benefit. Evaluators prefer their own generations (Panickssery), so a same-model, same-context
  reviewer is anchored by construction; Anthropic's best practices say the same about fresh-context
  review.
- Cheap verifier of a cheap student: false-accept 0.12–0.55. Frontier verifier: ~0.05, but it
  escalated 46% of hard items against a 39% true error rate. That is the double-pay cost, quantified.
- Weak judges supervising strong agents work only with structure (debate) and only where evidence is
  extractable; mixed on math and code.
- Adding a task-objective verification step was the single largest intervention gain (+15.6%) in
  the MAST failure study; "no or incomplete verification" was 8% of all multi-agent failures.

### 6.4 Orchestration and handoff

- Anthropic's measured cases: Opus lead + Sonnet workers beat solo Opus by 90% on a research eval at
  ~15x tokens; upgrading the *worker* model gained more than doubling the token budget. The
  orchestrator pattern saved money only for routine work with a long cost tail and for work larger
  than one context window (where it was also 10–12 points worse). For a single dependent chain, the
  coordinator's model alone at lower effort won every time.
- Advisor (cheap executor consults a strong model) is fragile: Opus + Fable advisor on coding gave
  +1.7 points at 2.1x cost; Haiku/Sonnet + Opus advisor on GPQA consulted zero times; Opus at low
  effort + Fable advisor on one task lost 7 points.
- Planner quality dominates executor quality (PEAR; Plan-and-Act; `opusplan`).
- Handoff loss is not isolated in any paper. Closest signals: Anthropic's −10–12 points on defect
  search; Laban's 39% drop when a spec arrives in pieces; Scrouting's finding that the verified
  handoff, not the routing, drove the result. Anthropic's mitigations are precise briefs, 1–2K-token
  structured returns, and passing references instead of summaries when fidelity matters.

## 7. Benchmark plan: how the rubric becomes measured policy

The plugin ships its own eval suite so the routing table is re-derived whenever a model changes.

### Harness
`claude plugin eval` is GA. Cases are `evals/<case>/prompt.md` with frontmatter (`runs`, `max_turns`,
`model`, `allowed_tools`); graders are `evals/<case>/graders/<name>.md` of type `regex`,
`tool_used`, `tool_order`, `file_exists`, `llm`, or `baseline`. `--model <tier>` pins the agent under
test; `--judge-model` pins the grader; `--max-cost-usd` caps a run. Results land in
`results/<ts>/aggregate-result.json` with `overallScore`, `casesPassed`, `costUsd`. The sandbox
withholds `CLAUDE_CODE_*` env, so tier routing must live in the plugin's agent files.

### Case set v0 (seed from Hunter's own Go repos so the distribution matches real use)
One case per rubric row, two difficulty levels where the row has a gap to measure. Candidates, all
drawn from the cartographer review in `docs/code-review.md`:

| Row | Easy case | Hard case | Grader |
|---|---|---|---|
| Locate | "where is `exclude.kinds` applied?" | "which code paths build a node ID without namespace?" (9 sites) | `regex` on `file:line`, verified by a second grader that reads the file |
| Checker | run `go test ./pkg/filter/...` and report | run the full suite with `CGO_ENABLED=0` and summarize the one failing package | `regex` on pass/fail wording vs ground truth |
| Precise edit | initialise `edges` as an empty slice in `json.go` | make `sanitizeMermaidID` injective | `file_exists` + `tool_used(Bash)` running the package tests |
| Well-scoped fix | `ParseYAML` returns non-EOF errors | unwrap `kind: List` | tests pass; `llm` review for regressions |
| Ambiguous / planning | — | design the namespaced node identity (E4) | `llm` rubric judged by Opus; human spot-check |
| Review | seeded one-bug diff | seeded three-bug diff incl. a subtle one | `regex` on which seeded bugs were named; false-positive count |

### Experiments, in order
1. **Effort sweep on Opus 5.5 alone** across all cases (low, medium, high, xhigh). This is the
   baseline every routing result must beat, per Anthropic's guidance.
2. **Tier sweep**: same suite at `--model haiku`, `sonnet`, `opus`, `fable`, 3 runs each for v0
   (5 runs and ~50 cases before publishing numbers). Output: pass rate, mean cost, **p90 cost**
   (the tail decides the bill), per row.
3. **Cascade break-even** on the precise-edit and well-scoped-fix rows: Haiku→Sonnet→Opus with the
   test as the checker. Measure escalation rate and cost per solved task versus Sonnet-first and
   Opus-first. Anthropic's "re-run failures higher" result predicts ~half cost at equal pass rate.
4. **Verifier false-accept**: feed each tier's `reviewer` the seeded-bug diffs plus clean diffs.
   Report false-accept and false-alarm per tier. This is the JudgeBench / Cheap Verifiers check on
   the 5.5 family, which nobody has published.
5. **Handoff ablation**: the same worker task with a terse brief versus the `delegate` template.
   Scrouting predicts this matters more than the tier.
6. **Haiku effort**: `scout` and `worker` at low vs medium vs max, since Haiku's default-effort score
   is far below its max-effort score.

### Decision rule
For each row, pick the cheapest tier whose pass rate is within noise (two points on this case count)
of the best tier, *and* whose p90 cost is below the next tier's mean. Write the result into the
agent file's `model:` and `effort:` and into the README table with the run ID. Re-run on every
model release.

## 8. Open questions and decisions for Hunter

Evidence gaps (from the research report):
1. No step-level routing data exists for the Claude 5.5 tiers; the 71% / 50% figures come from
   other model pools and need re-measurement here (that is experiment 2).
2. Effort and tier are confounded; per-token price ordering is not per-task cost ordering.
3. Cache economics: tier switches forfeit cache reuse, and Fable's cache-read price is only 2.5x
   Sonnet's, so the real spread on long shared contexts is smaller than 20–100x.
4. Nobody has quantified fresh-context-same-model versus different-model review on coding diffs.
5. A third-party summary of the Haiku 5.5 system card reports 17% silent use of leaked coding
   answers (unverified against the card). If true, a Haiku `checker` that can see expected outputs
   needs guarding.
6. Two Claude Code mechanics are undocumented and must be tested on the first build: whether a
   skill's `agent:` accepts a namespaced plugin agent, and whether eval `--model` overrides a plugin
   agent's own `model`.

Decisions only Hunter can make:
- **Name and repo.** Recommended `divvy` (free under HMetcalfeW), Apache-2.0. Hunter confirms.
- **Distribution channels.** Two, both cheap to support: the Claude Code plugin marketplace
  (`.claude-plugin/marketplace.json`; `/plugin marketplace add HMetcalfeW/divvy`) and Microsoft's
  APM, the Agent Package Manager (`apm.yml`; `apm install HMetcalfeW/divvy`). APM lists skills,
  agents, hooks, plugins and MCP servers as primitives, resolves `owner/repo#tag` from any git host,
  and `apm pack` can emit a standard `plugin.json`. Its README does not state where it deploys for
  Claude Code or whether it reads `.claude-plugin/` directly, so that is a first-build test.
- **Benchmark budget.** Experiments 1–2 are roughly 20 cases × 4 tiers × 3 runs plus the Opus effort
  sweep. The harness reports `costUsd` per run; set `--max-cost-usd` on the first pass and read the
  number before scaling to 50 cases × 5 runs.
- **Default worker tier.** Resolved: Sonnet for implementation as a trial, with Opus on escalation.
  Experiments 2 and 3 measure what the trial costs in pass rate.

## 9. Sources

Anthropic, primary: Sonnet 5.5 and Haiku 5.5 system cards; Opus 5.5, Sonnet 5.5, Haiku 5.5 and
Fable 5.1 launch pages; "Optimizing for cost and intelligence" (platform docs); pricing page; model
overview and "choosing a model"; advisor tool docs; "Building effective agents" (Dec 2024); "How we
built our multi-agent research system" (Jun 2025); "Effective context engineering for AI agents";
Claude Code docs for skills, sub-agents, plugins (overview, components, create-marketplace), hooks,
costs, monitoring-usage, model-config, fast-mode, plugin-evals, best-practices; the bundled
`claude-api` skill's `shared/cost-optimization.md` and `shared/tool-use-concepts.md` (advisor).

Routing and cascades: FrugalGPT (Chen, Zaharia, Zou 2023, arXiv 2305.05176); RouteLLM (Ong et al.,
ICLR 2025, 2406.18665); Hybrid LLM (Ding et al., ICLR 2024, 2404.14618); AutoMix (Aggarwal et al.,
NeurIPS 2024, 2310.12963); RouterBench (Hu et al. 2024, 2403.12031); Shnitzer et al. 2023
(2309.15789); Dekoninck, Baader, Vechev 2024 (2410.10347); speculative cascades (Narasimhan et al.
2024, 2405.19261); Moslem & Kelleher survey (TMLR 2026, 2603.04445); SWE-Router (Son et al., ICML
2026 workshop, 2607.00053); Scrouting (Bhola et al. 2026, 2608.04804); TwinRouterBench (Yang et al.
2026, 2605.18859); RLM-Cascade (Wu et al. 2026, 2606.22840); Cheap Verifiers, Large Blind Spots
(Rajput et al. 2026, 2609.01345); UCCI (Kotte 2026, 2605.18796); Small Language Models are the
Future of Agentic AI (Belcak et al., NVIDIA 2025, 2506.02153).

Verification: Zheng et al. NeurIPS 2023 (2306.05685); Judging the Judges (Thakur et al. 2025,
2406.12624); JudgeBench (Tan et al., ICLR 2025, 2410.12784); CodeJudgeBench (Jiang et al. 2025,
2507.10535); Let's Verify Step by Step (Lightman et al. 2023, 2305.20050); Snell et al. 2024
(2408.03314); Self-Consistency (Wang et al., ICLR 2023, 2203.11171); Huang et al., ICLR 2024
(2310.01798); Stechly, Valmeekam, Kambhampati 2024 (2402.08115); Panickssery, Bowman, Feng 2024
(2404.13076); Song et al., ICLR 2025 (2412.02674); Khan et al. 2024 (2402.06782); Kenton et al.
2024 (2407.04622); SLMJury (2606.07810); Jayarao et al. 2025 (2509.13332); Norman et al. 2026
(2606.19544); Agent-as-a-Judge (Zhuge et al. 2024, 2410.10934).

Orchestration: Cognition, "Don't Build Multi-Agents" (Jun 2025); MAST (Cemri et al. 2025,
2503.13657); Kim et al., "Towards a Science of Scaling Agent Systems" (2512.08296); Laban et al.
2025 (2505.06120); PEAR (Dong et al. 2025, 2510.07505); Plan-and-Act (Erdogan et al., ICML 2025,
2503.09572); AgentCARD (Jiang et al. 2026, 2606.20629); Sinha et al., ICLR 2026 (2509.09677);
METR (Kwa et al., NeurIPS 2025, 2503.14499); NoLiMa (Modarressi et al., ICML 2025, 2502.05167);
RULER (Hsieh et al., COLM 2024, 2404.06654).

Independent benchmarks: Artificial Analysis Sonnet 5.5 article; Vals.ai Haiku 5.5 page (secondary,
internally inconsistent).

## 10. Build order

1. Hunter creates the `divvy` repo (Apache-2.0); move this folder in.
2. Scaffold the plugin: `plugin.json`, `marketplace.json`, the seven agent files with the v0 tiers,
   `hooks/hooks.json` cost logger, and the `route` and `delegate` skills. Ship a project-level
   `Explore` override on Haiku as the first quick win (Anthropic's docs recommend exactly this).
3. Test the two undocumented Claude Code mechanics (§8 item 6) plus APM's Claude deploy path; add
   `apm.yml` with `name`, `version`, `targets: [claude]`; record the answers in the README.
4. Write the v0 eval suite (~20 cases) from the cartographer review items.
5. Run experiments 1 and 2 under a cost cap; fill the routing table from the numbers; publish.
6. Add `escalate`, `verify`, `tier-bench`, `cost-report`; run experiments 3–6; iterate.
7. Re-run the benchmark on every model release and keep the table's run IDs in the README.
