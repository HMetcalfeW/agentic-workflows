# Evidence base for tier-routing Claude Code skills (Haiku 5.5 / Sonnet 5.5 / Opus 5.5 / Fable 5.1)

Research date 2026-10-24. Every claim below was checked against the cited primary page (arXiv abstract or full text, Anthropic docs/announcements/system cards) unless marked **[secondary]** or **[not found]**. Numbers quoted from announcements are Anthropic self-reports unless noted.

---

## 1. LLM routing and cascading literature

### Foundational papers

- **FrugalGPT** — Chen, Zaharia, Zou (Stanford), 2023. https://arxiv.org/abs/2305.05176
  - Mechanism: three levers — prompt adaptation, LLM approximation, and an **LLM cascade** (post-hoc: query cheapest model first; a learned scorer decides whether to accept or escalate).
  - Claim: matches GPT-4 performance with "up to 98% cost reduction," or +4% accuracy at equal cost.
  - Failure mode (inherent to cascades): every escalation pays for the cheap attempt plus the expensive one, and the scorer's threshold is tuned per task/distribution.

- **RouteLLM: Learning to Route LLMs with Preference Data** — Ong, Almahairi, Wu, Chiang, Wu, Gonzalez, Kadous, Stoica (UC Berkeley/LMSYS), 2024; ICLR 2025. https://arxiv.org/abs/2406.18665 (full text https://arxiv.org/html/2406.18665)
  - Mechanism: **pre-hoc router** (binary strong-vs-weak) trained on Chatbot Arena preference data; four router types (similarity-weighted ranking, matrix factorization, BERT classifier, causal-LLM classifier). Metrics: CPT(x%) = minimum share of strong-model calls to recover x% of the quality gap; APGR = area under the gap-recovered curve.
  - Numbers (Table 6, GPT-4 vs Mixtral-8x7B): at 95% of GPT-4 quality on MT-Bench, 3.66x fewer strong calls at CPT(50%) (about 73% fewer) and 2.49x at CPT(80%); MMLU only 1.41x / 1.14x at 92% quality; GSM8K 1.49x / 1.27x at 87% quality. Abstract: "over 2 times" cost reduction without quality loss.
  - **Failure mode (OOD miscalibration)**: routers trained only on Arena data performed "at about random level on MMLU" because "most MMLU questions [are] out-of-distribution"; adding <2% golden-labelled MMLU data fixed it (best CPT(50%) 35.4% vs 50.1% random).
  - Transfer: routers trained on GPT-4/Mixtral reused without retraining on Claude 3 Opus/Sonnet (APGR 0.772, +56.6% over random) and Llama 3.1 70B/8B (APGR 0.767).

- **Hybrid LLM: Cost-Efficient and Quality-Aware Query Routing** — Ding, Mallick, Wang, Sim, Mukherjee, Ruhle, Lakshmanan, Awadallah (Microsoft), ICLR 2024. https://arxiv.org/abs/2404.14618
  - Mechanism: pre-hoc router predicting query difficulty with a test-time-tunable quality level.
  - Claim: "up to 40% fewer calls to the large model, with no drop in response quality."
  - Failure mode (per the Moslem & Kelleher survey's reading of its tables): at a 20% cost advantage, quality drops 1% or less for one model pair, but at 40% the drop rises to about 4% — "quality drop grows faster than cost savings at higher advantage levels."

- **AutoMix: Automatically Mixing Language Models** — Aggarwal, Madaan, et al. (CMU/Google), NeurIPS 2024. https://arxiv.org/abs/2310.12963
  - Mechanism: **post-hoc cascade with self-verification** — the small model answers, then few-shot self-verifies; because self-verification "can be noisy," a POMDP router decides whether to escalate.
  - Claim: "reduces computational cost by over 50% for comparable performance" across five LMs and five datasets. (An earlier version's "incremental benefit per cost" metric is not in the current abstract — I did not find a primary number for it.)

- **RouterBench: A Benchmark for Multi-LLM Routing System** — Hu, Bieker, Li, Jiang, Keigwin, Ranganath, Keutzer, Upadhyay (Martian), 2024. https://arxiv.org/abs/2403.12031 (full text https://arxiv.org/html/2403.12031)
  - 405,467 inference outcomes, 11 LLMs (GPT-4, GPT-3.5, Claude v1/v2/instant, Llama-70B, Mixtral, Yi-34B, Code Llama, Mistral-7B, WizardLM), 8 datasets (MMLU, GSM8K, MBPP, HellaSwag, Winogrande, ARC, MT-Bench, RAG). Metric AIQ = average of the router's convex-hull cost-quality curve.
  - Key finding: **"none of the routing algorithms significantly outperform the baseline Zero router"** (probabilistic interpolation between single models) on the main benchmarks. Predictive routers (KNN, MLP) match the best single LLM at similar or lower cost; they beat Zero on MMLU/Winogrande and lose on ARC/MBPP.
  - Cascades: with a simulated judge, cascades "surpass both individual LLMs and the Zero router by a significant margin" at judge error rates up to 0.1, but "may deteriorate rapidly" once judge error exceeds 0.2. The oracle "seldom" chooses GPT-4 — cheaper models are sufficient for most items.

- **Large Language Model Routing with Benchmark Datasets** — Shnitzer, Ou, Silva, Soule, Sun, Solomon, Thompson, Yurochkin (MIT/IBM), 2023. https://arxiv.org/abs/2309.15789 (full https://arxiv.org/html/2309.15789)
  - Mechanism: per-model binary correctness predictors (kNN on sentence embeddings) trained from benchmark results; 29 HELM datasets, 18 models (3B–70B).
  - Gain is small: 0.694 vs 0.688 for always-using-Llama-2-70B; oracle 0.773. "Estimating [predictor accuracy on the new task] is the bottleneck."
  - **Failure mode**: average correctness-predictor accuracy on held-out tasks is **0.59** ("fairly low for binary classification"); calibration on OOD data is poor; routing is "most effective when new tasks are similar to the benchmark tasks." Adding 50 in-distribution labelled samples raised predictor accuracy to about 0.65.

- **MetaLLM** — Nguyen, Dao, Hoang, Decugis, Manchanda, Chawla, Doan, 2024. https://arxiv.org/abs/2407.10834 — multi-armed-bandit router. Abstract claims "significantly improved accuracy and cost-effectiveness" with **no numbers in the abstract**; I did not verify the body.

- **Tryage** — Hari & Thomson (Caltech), 2023. https://arxiv.org/abs/2308.11601 — a language-model router predicting each expert's performance, optimizing a user objective (accuracy vs size/recency/etc.). Optimal-model identification 50.9% vs GPT-3.5-Turbo 23.6% and Gorilla 10.8%. No cost-savings figure.

### Unified / theoretical follow-ups

- **A Unified Approach to Routing and Cascading for LLMs** — Dekoninck, Baader, Vechev (ETH), 2024 (v4 2026). https://arxiv.org/abs/2410.10347
  - "Cascade routing" picks the best next model at each step (can skip/reorder). Gains: up to +8% on RouterBench (13–80% relative vs linear interpolation), up to +14% on SWE-Bench, ~+10% over baseline cascades on Minerva Math + LiveCodeBench.
  - Critical finding: "good quality estimators [are] the critical factor." Routing degrades with ex-ante (pre-hoc) noise; cascading degrades with post-hoc noise. **On SWE-Bench, routing does not beat the trivial baseline "because ex-ante quality estimates are weak."** Stated cascade limitation: every query passes through every model in the chain.

- **Faster Cascades via Speculative Decoding** (speculative cascades) — Narasimhan, Jitkrittum, Rawat, Kim, Gupta, Menon, Kumar (Google), 2024. https://arxiv.org/abs/2405.19261 — small drafter, large verifier run in parallel with a deferral rule; "better cost-quality trade-offs than cascading and speculative decoding baselines" (Gemma/T5; no numbers in abstract). Appears in ICLR 2025 proceedings per search; arXiv page lists no venue.

### Surveys

- **Doing More with Less: A Survey on Routing Strategies...** — Varangot-Reille et al., 2025. https://arxiv.org/abs/2502.00409 — taxonomy (pre- vs post-generation; similarity/supervised/RL/generative); open problems: standardizing experiments, non-financial costs, adaptive strategies.
- **Dynamic Model Routing and Cascading for Efficient LLM Inference: A Survey** — Moslem & Kelleher, TMLR 2026. https://arxiv.org/abs/2603.04445 (full https://arxiv.org/html/2603.04445v3)
  - Failure modes catalogued: verbalized confidence "consistently exhibit[s] low alignment" with correctness; routers "can degrade when deployed queries diverge from [the] training distribution" and "absence of distribution-shift testing is a real gap"; **"routing collapse"** (scalar-score routers over-select the most expensive model); asymmetric error ("sending a query beyond a weak model's ability risks an incorrect response"); staleness as the model pool changes; router overhead must be negligible; a high AIQ "can reflect the large model's inherent strength rather than the router's skill."
  - No comparable aggregate savings figure ("no metric, model-pool size, or cost basis is shared across rows"); examples it tabulates: MixLLM 97.25% of GPT-4 quality at 24.18% cost; PILOT ~93% at 25% cost; BEST-Route 1.59% quality drop at 60% cost reduction.

### 2025–2026 follow-ups relevant to agentic/coding workloads

- **SWE-Router: Routing in Multi-turn Agentic Software Engineering Tasks** — Son, Yoon, Tang, Wang, Wolf, Bogunovic, ICML 2026 DL4Code workshop. https://arxiv.org/abs/2607.00053 (full https://arxiv.org/html/2607.00053v1)
  - Mechanism: **trajectory-conditioned router** — cheap model runs K exploratory turns (K=2–4), a learned value head reads the partial trajectory and decides keep-vs-escalate. Argument: "task descriptions alone cannot separate a localized typo from a multi-module refactor."
  - Pairs: gpt-5-mini and deepseek-v3.2 (weak) vs gemini-3-pro-preview (strong); SWE-bench Verified 100-instance held-out test. Route-AUC 0.780 (K=2) vs 0.627 for a prompt-only (K=0) router; embedding-based pre-hoc routers 0.37–0.57. **No absolute cost-saving or %-retained figure is reported.** Caveat: did not beat baselines on the SWE-Smith test split (distribution shift).

- **Scrouting: Cost-Aware Routing of Coding Agents by Scouting the Repository First** — Bhola, Krishnan, NS, 2026. https://arxiv.org/abs/2608.04804 (full https://arxiv.org/html/2608.04804)
  - A 7B "scout" explores the repo and writes a verified handoff; a router picks among fixers (Claude Opus 4.6 $0.757/task, GPT-5.2, Kimi K2.5 $0.106/task, Gemini 3 Flash). SWE-bench Pro Python (266 tasks): routed system 159 solved at $0.230/solve vs Opus 4.6 alone 158 at $1.274/solve (~5x cheaper, "a match rather than a win").
  - **Two findings that matter for routing policy**: (1) the no-router ablation (always cheapest fixer + handoff) also solved 159 at $0.227 — "the handoff, not the routing decision, drives the result"; (2) **solve sets are strongly nested** (containment 0.941 on SWE-bench Verified, 0.912 Multilingual, 0.773 Pro) and "no learned router we tested exceeded the solve rate of always picking the strongest model" — so routing is a cost problem, not an accuracy problem.

- **TwinRouterBench** — Yang et al., 2026 (v4 Sep 2026). https://arxiv.org/abs/2605.18859 (full https://arxiv.org/html/2605.18859v4)
  - Step-level labels (cheapest sufficient tier per agent step, execution-verified via downgrade-and-cascade). Tiers: high = Claude Opus 4.6; mid_high = Gemini 3 Flash; mid = MiniMax M2.7; low = DeepSeek V3.2.
  - **Label distribution (970 steps)**: overall 71% low / 6% mid / 5% mid_high / 18% high. **SWE-bench steps: 28% low, 10% mid, 12% mid_high, 50% high** (the only workload where high dominates). BFCL (tool calling), QMSum (summarization), mtRAG: ~0% high.
  - Dynamic track (100 SWE-bench Verified cases): trained logistic router 75/100 at $25.66 vs Opus 4.6 alone 74/100 at $54.73 (~53% cheaper); a rule-based router cost $172.56 (routing done badly is far worse than no routing). Router under-predicted high-tier need most in the **middle third of trajectories (73%)**, which the authors associate with core editing and test-running steps.

- **RLM-Cascade: Response-Level Speculative Decoding for Cost-Efficient LLM API Serving** — Wu, Manoharan, Tu, Zhao, Wan, 2026. https://arxiv.org/abs/2606.22840
  - Draft model (DeepSeek) + verify model (Claude Opus) + rule-based complexity router that skips Opus entirely on simple turns. On 125 real Claude Code requests: 45.8% API cost reduction vs native Opus, 88.8% draft-use rate, p50 latency 2.0s vs 3.7s. Caveat: tiny quality benchmark (20 tasks); schema-critical tool-selection turns bypass the pipeline; no breakdown of verifier rejections (the double-pay case).

- **Cheap Verifiers, Large Blind Spots: Measuring the Reliability Cost of Cost-Saving Cascades** — Rajput, Chauhan, Kosaraju, 2026. https://arxiv.org/abs/2609.01345
  - **False-accept rate β** (verifier accepts the student's wrong answer) rises from 0.12 to 0.55 as the student scales 0.5B→32B when the verifier is also cheap — worst when both are cheap. A frontier verifier cuts β to ~0.05 **but escalates 46% of hard-MATH queries against a 39% true error rate** (the quantified "double-pay" cost). In-loop metrics showed a flat 3% error while true delivered error reached 32% — "reliability cannot be read from any metric computed through its own verifier." Math only.

- **UCCI: Calibrated Uncertainty for Cost-Optimal LLM Cascade Routing** — Kotte, 2026. https://arxiv.org/abs/2605.18796 — isotonic calibration of token-margin uncertainty; production NER, 4B→12B cascade: 31% cost reduction (95% CI 27–35%) at micro-F1 0.91, ECE 0.12→0.03. Claims "most deployed routers use uncalibrated confidence scores." One workload only.

- **Small Language Models are the Future of Agentic AI** — Belcak et al. (NVIDIA Research), 2025. https://arxiv.org/abs/2506.02153 (full https://arxiv.org/html/2506.02153) — position paper; Appendix B estimates the share of agent LLM calls an SLM could handle: **MetaGPT ~60%** (boilerplate, templated output; not architecture/debugging), **Open Operator ~40%** (command parsing, routing; not multi-step reasoning), **Cradle ~70%** (repetitive GUI workflows; not dynamic adaptation).

- **Weak-to-strong** — Burns et al. (OpenAI), 2023. https://arxiv.org/abs/2312.09390 — about training, not inference verification: a GPT-2-level supervisor plus a confidence loss recovers "close to GPT-3.5-level performance" from GPT-4; "far from recovering the full capabilities ... with naive finetuning alone." Relevant only as a caution that weak supervision caps strong performance.

### Section 1 takeaways
- Pre-hoc routers are brittle out of distribution (RouteLLM/MMLU; Shnitzer 0.59 predictor accuracy; Moslem survey). For coding, prompt-only routing does not beat trivial baselines (Dekoninck on SWE-Bench; SWE-Router embedding baselines 0.37–0.57 AUC); **trajectory-conditioned escalation is the only coding router design with evidence of working.**
- Cascades are the strongest mechanism when the post-hoc verifier is good (RouterBench: judge error ≤0.1 approaches the oracle; >0.2 collapses). Cheap-on-cheap verification has large blind spots (β up to 0.55); a frontier verifier fixes accuracy but can escalate ~half of traffic on hard sets.
- On coding benchmarks, weaker-model solve sets are nested inside stronger ones; no router beats always-strongest on accuracy — routing buys cost, not quality.
- Reported cost reductions at matched quality cluster at **~30–55% for realistic agentic/production workloads** (TwinRouterBench 53%, RLM-Cascade 45.8%, UCCI 31%, Scrouting ~5x per solve but attributable to the handoff) versus the 73–98% headline numbers on easy chat/QA distributions (FrugalGPT, RouteLLM MT-Bench).

---

## 2. Where small models match large ones, and where they don't

### Anthropic Claude 5.5 family (primary: system cards and launch pages)

**Sonnet 5.5 System Card, Table 8.1.A** (Sep 28 2026; all at max effort unless noted). Source: https://www-cdn.anthropic.com/870c8f525702625d2c62fc6dd04c857e3250bec1/Claude%20Sonnet%205.5%20System%20Card.pdf

| Eval | Sonnet 5.5 | Sonnet 5 | Opus 5.5 | GPT-6 Sol |
|---|---|---|---|---|
| SWE-Bench Pro | 81.3 | 63.2 | **89.9** | – |
| SWE-bench Multilingual | 90.3 | 78.3 | 93.9 | – |
| SWE-bench Multimodal | 54.3 | 28.1 | 61.4 | – |
| FrontierCode v1.1 Main | 46.2 (52.1 @xhigh) | 42.4 | 54.4 | 49.3 |
| HLE no tools / with tools | 56.9 / 64.5 | 43.1 / 54.9 | 64.4 / 67.7 | – |
| OSWorld 2.1 | 80.1 | 57.0 | 81.8 | – |
| HealthBench Professional | 69.2 | 57.8 | 65.6 | – |
| GDPval-AA v2.1 (Elo) | 1844 | 1449 | 1846 | 1487 |
| AA-Briefcase v1.1 (Elo) | 1811 | 1359 | 1822 | 1483 |
| AutomationBench | 44.7 | 10.7 | 42.5 | 32.0 |

**Haiku 5.5 System Card, Table 8.1.A and Section 8** (Oct 7 2026; Haiku 5.5 at max effort). Source: https://assets.claude.com/e1080d6bf5ae2018ea3c2f414064be03232f5be5.pdf (144 pp; extracted locally)

| Eval | Haiku 5.5 | Haiku 4.5 | Sonnet 5.5 | Opus 5.5 |
|---|---|---|---|---|
| SWE-Bench Pro | 64.8 | – | 81.3 | 89.9 (Sonnet card) |
| SWE-bench Multilingual | 83.7 | 67.4 | 90.3 | 93.9 |
| SWE-bench Multimodal | 30.7 | 19.8 | 54.3 | 61.4 |
| FrontierCode Main (max) | **46.4** | – | 46.2 (52.1 @xhigh) | 54.4 |
| Terminal-Bench 4.0 | 39.2 (±1.9) | 0.0 | 70.6 (±2.5) | 66.4 @xhigh (±2.6) |
| Terminal-Bench-Science | 20.6 | 0.1 | 59.9 | 58.7 |
| HLE no tools / with tools | 45.9 / 57.4 | 10.2 / 18.7 | 56.9 / 64.5 | 64.4 / 67.7 |
| OSWorld 2.1 offline, partial / strict | 72.4 / 37.1 | 15.7 | 83.9 / 48.8 | 87.2 / 53.2 |
| ProgramBench (long-context coding, up to 1M) | **82.0** | – | 79.7 | 91.2 |
| OfficeQA / OfficeQA Pro | 73.5 / 60.3 | 63.0 / 47.1 | 76.9 / 65.6 | – |
| GDPval-AA v2.1 | 1620 @max; **1277 @medium (default)** | 735 | 1840 | 1846 |
| AA-Briefcase | 1578 @max; 1372 @medium | 614 | 1824 | 1822 |
| FrontierSWE v2 (20-hour tasks) | 43.8 | – | – | Fable 5: 47.0 |

Card's own framing: Haiku 5.5 "generally showed large improvements over Claude Haiku 4.5. But it usually did not reach the level of Claude Sonnet 5.5, with some exceptions." Launch page: Haiku 5.5 "suits [narrowly scoped tasks] better than complex agentic coding, where Sonnet 5.5 and Opus 5.5 remain stronger." (https://www.anthropic.com/claude-haiku-5-5)

**Opus 5.5 vs Fable 5.1 vs Opus 5** (launch page https://www.anthropic.com/claude-opus-5-5; Opus 5.5 at max unless noted): Terminal-Bench 4.0 66.4 (xhigh) / 55.8 / 52.3; FrontierCode Main 54.4 / 50.3 / 48.0; CursorBench 4.0 57.8 / 51.8 / 46.6; GDPval-AA 1846 / 1735 / 1708; AutomationBench 40.0 / 31.4 / 26.9; HLE with tools 67.7 / 65.6 / 63.6; Terminal-Bench-Science 58.7 / 52.6 / 29.0; OSWorld 2.1 partial 81.8 / 80.7 / 74.0. Anthropic: Opus 5.5 "performs at Fable 5.1's level on most work." Fable launch benchmarks were run with safeguards on, which Anthropic says "likely reduces" Fable scores (https://www.anthropic.com/claude-fable-and-mythos-5-1).

**GPQA Diamond** (Anthropic docs, "Optimizing for cost and intelligence"): **Sonnet 5.5 alone tied Opus 5.5 alone at 91%** (refusals counted wrong); on questions both answered Opus led by ~2 points. Adding an Opus 5.5 advisor to Haiku 5.5 or Sonnet 5.5 produced zero consultations and no gain. https://platform.claude.com/docs/en/about-claude/models/optimizing-for-cost-and-intelligence

**SWE-bench Verified**: not published for the 5.x family (Anthropic moved to SWE-bench Pro). Last comparable points: Haiku 4.5 73.3% vs Sonnet 4.5 77.2% (https://www.anthropic.com/news/claude-haiku-4-5, https://www.anthropic.com/news/claude-sonnet-4-5); Opus 4.6 80.8% vs **Mythos Preview 93.9%**, SWE-bench Pro 53.4% vs 77.8% (https://www.anthropic.com/glasswing). Haiku 4.5 system card: on the **hard subset** of SWE-bench Verified Haiku 4.5 solved 36.6% vs Sonnet 4's 36.7% — the easy/hard split, not the headline, is where tiers separate. Customer quote in the Haiku 4.5 post: Haiku 4.5 reached "90% of Sonnet 4.5's performance" on Augment's agentic-coding eval.

**Independent**: Artificial Analysis Intelligence Index — Opus 5.5 (max) 58, Sonnet 5.5 (max) 56, Fable 5.1 ~53 (chart), Haiku 5.5 43; **Sonnet 5.5 at max used ~193k output tokens per task, ~60% more than Opus 5.5 at max**, $7.60/task (https://artificialanalysis.ai/articles/claude-sonnet-5-5). AA-Omniscience factual accuracy Sonnet 5.5 54% vs Opus 5.5 66%. Vals.ai Haiku 5.5: Terminal-Bench 4.0 36.4%, SWE-bench Multimodal 44.0%, ClaimBench 100%, MedScribe 89.5%; CyberBench 75.5% vs Sonnet 5.5 59.6% (https://www.vals.ai/models/anthropic_claude-haiku-5-5) **[secondary, internally inconsistent page]**.

### Task-category evidence (cross-family)

- **Near-zero-gap categories**
  - Step-level agent work: 71% of all agent steps need only the cheapest tier; tool calling (BFCL), meeting summarization (QMSum), RAG (mtRAG) have ~0% high-tier steps (TwinRouterBench).
  - Knowledge QA at the Sonnet/Opus boundary: GPQA Diamond 91% = 91% (Anthropic).
  - Repository exploration/handoff: a 7B scout's handoff lifted cheap fixers to Opus-level solve counts (Scrouting).
  - Long-context coding: Haiku 5.5 82.0 > Sonnet 5.5 79.7 on ProgramBench (Anthropic).
  - Templated/boilerplate generation, command parsing, routing, GUI click sequences (NVIDIA SLM estimates 40–70% of calls).
  - FrontierCode Main at max effort: Haiku 5.5 46.4 ≈ Sonnet 5.5 46.2 — but Sonnet's best setting (xhigh 52.1) opens a 6-point gap, so parity is effort-setting dependent.

- **Large-gap categories**
  - Terminal/scientific agentic work: Haiku 5.5 39.2 vs Sonnet 70.6 (Terminal-Bench 4.0); 20.6 vs 59.9 (TB-Science).
  - Long-horizon multi-file engineering: SWE-bench Pro 64.8 / 81.3 / 89.9; SWE-bench Multimodal 30.7 / 54.3 / 61.4.
  - 50% of SWE-bench agent steps need the top tier, concentrated in the editing/test-running middle of trajectories (TwinRouterBench).
  - Expert knowledge: HLE no-tools 45.9 / 56.9 / 64.4.
  - Long-horizon execution: "The Illusion of Diminishing Returns" (Sinha et al., ICLR 2026, https://arxiv.org/abs/2509.09677): larger models execute far more correct turns even when small models have near-perfect single-step accuracy; single-turn execution length at 80% accuracy: GPT-5 2176 steps, Claude 4 Sonnet 432, Grok 4 384, Gemini 2.5 Pro 120; non-thinking models (incl. 670B–1T) fail beyond ~6 steps; self-conditioning on own errors "does not reduce by just scaling the model size" but thinking mitigates it. METR (Kwa et al., NeurIPS 2025, https://arxiv.org/abs/2503.14499): 50%-time-horizon doubling ~7 months; gains attributed to reliability and error recovery — exactly the properties that separate tiers on long tasks.
  - Planning: Sys2Bench-style studies find planning the hardest category with gains scaling with size (search-level evidence only; not fetched).
  - Long-context retrieval without lexical cues degrades sharply for all models: NoLiMa (Modarressi et al., ICML 2025, https://arxiv.org/abs/2502.05167): 11 of 13 models fall below 50% of short-context performance at 32K; GPT-4o 99.3→69.7; CoT/reasoning does not fix it. RULER (Hsieh et al., COLM 2024, https://arxiv.org/abs/2404.06654): only ~half of 17 models hold up at their claimed 32K. Implication: "summarize this provided text" is Haiku-safe for short inputs but not a free lunch at 100K+ (and Haiku 5.5's price 5x's above 100K prompt tokens).

- **[not found]**: per-tier IFEval, MMLU-Pro, tau-bench, HumanEval/LiveCodeBench numbers for the Claude 5.5 family are not in Anthropic's cards or the AA article I could read. The Haiku 4.5 announcement table (GPQA, MMMLU, tau2, OSWorld) is an image; only SWE-bench Verified 73.3% and Terminal-Bench 41.75% are in text.

---

## 3. Verification and judging

- **Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena** — Zheng et al., NeurIPS 2023 D&B. https://arxiv.org/abs/2306.05685 — GPT-4 judge reaches >80% agreement with humans, matching human-human agreement; biases: position, verbosity, self-enhancement, "limited reasoning ability" (poor at grading math/reasoning).

- **Judging the Judges** — Thakur, Choudhary, Ramayapally, Vaidyanathan, Hupkes, GEM² 2025. https://arxiv.org/abs/2406.12624 — 13 judges: "only the best and largest judges achieve reasonable alignment," still well short of inter-human agreement (scores off by up to 5 points); smaller judges give a usable *ranking* signal but not reliable absolute scores; judges show leniency bias and sensitivity to prompt length/complexity.

- **JudgeBench** — Tan, Zhuang, Montgomery, Tang, Cuadron, Wang, Popa, Stoica, ICLR 2025. https://arxiv.org/abs/2410.12784 (full https://arxiv.org/html/2410.12784v2)
  - Hard, objectively-labelled pairs (knowledge/reasoning/math/coding). Prompted judges overall: o3-mini(high) 80.9, o1-preview 75.4, Claude 3.5 Sonnet 64.3, GPT-4o 56.6, Llama-3.1-70B 52.3, GPT-4o-mini 50.0, **Claude 3 Haiku 33.1** (random = 50 with ties counted). Coding column for GPT-4o: 61.9.
  - **"The judge's accuracy closely mirrors that of the solver"** (GPT-4o solver 54.6 / judge 56.6; Claude 3.5 Sonnet 64.6 / 64.3). Fine-tuned small judges mostly below random; Skywork-8B fine-tuned (53.4) ≈ prompted Llama-70B but far below reasoning models. **Direct answer to "can a smaller model verify a larger model's work": not reliably on hard problems — verification ability tracks solving ability.**

- **CodeJudgeBench** — Jiang, Chen, Cao, Lee, Tan, 2025. https://arxiv.org/abs/2507.10535 — 26 judges on code generation/repair/test generation: thinking models "significantly outperform" non-thinking; a small thinking model (Qwen3-8B) beats judge-tuned models up to 70B; **presentation order alone "can substantially impact accuracy"**; pairwise beats pointwise; keep the candidate's comments/reasoning in what the judge sees.

- **Let's Verify Step by Step** — Lightman et al. (OpenAI), 2023. https://arxiv.org/abs/2305.20050 — process supervision "significantly outperforms" outcome supervision; PRM-reranked solutions solve 78% of a MATH test subset. **Scaling LLM Test-Time Compute Optimally** — Snell, Lee, Xu, Kumar, 2024. https://arxiv.org/abs/2408.03314 — compute-optimal verifier search/revision is >4x more efficient than best-of-N and lets a small model beat a 14x larger model on problems where it has non-trivial base success (not the hardest). **Self-Consistency** — Wang et al., ICLR 2023. https://arxiv.org/abs/2203.11171 — majority vote over sampled CoT: GSM8K +17.9, SVAMP +11.0, AQuA +12.2, StrategyQA +6.4, ARC-c +3.9.

- **Self-verification does not work; external verification does**
  - Huang et al., ICLR 2024, https://arxiv.org/abs/2310.01798: "LLMs struggle to self-correct their responses without external feedback," and performance can degrade after self-correction.
  - Stechly, Valmeekam, Kambhampati, 2024, https://arxiv.org/abs/2402.08115: GPT-4 on Game of 24 / graph coloring / planning shows "significant performance collapse with self-critique" and "significant performance gains with sound external verification"; simply re-prompting with a sound verifier keeps most of the benefit.
  - Panickssery, Bowman, Feng, 2024, https://arxiv.org/abs/2404.13076: evaluators favor their own generations; self-preference strength correlates (causally, per their experiments) with self-recognition — a same-model reviewer is anchored by construction.
  - Song et al., ICLR 2025, https://arxiv.org/abs/2412.02674: the generation-verification gap "scales monotonically with pre-training flops" — bigger models are relatively better verifiers of their own class of outputs.

- **Can a weaker judge supervise a stronger model? Only with structure.**
  - Khan et al., 2024, https://arxiv.org/abs/2402.06782: with expert debaters, non-expert LLM judges go 48%→76% and humans 60%→88%; optimizing debaters for persuasiveness improves judge accuracy.
  - Kenton et al. (DeepMind), 2024, https://arxiv.org/abs/2407.04622: weak judges judging strong agents — debate beats consultancy on all tasks; beats direct QA only where there is information asymmetry (extractive QA); mixed on math/coding/logic; stronger debaters help "more modestly than in previous studies."
  - Cheap Verifiers (above): cheap verifier of a stronger-ish student had β up to 0.55; frontier verifier β≈0.05.

- **Small judges in 2026**: *SLMJury* (Laddha, Pradhan, Srivastava, https://arxiv.org/abs/2606.07810): 16 small judges (0.6–14B) — on math, 10-token verdicts match or beat extended reasoning; on general tasks reasoning wins by up to 23%; multi-agent debate among small judges *reduced* accuracy in every configuration; no small model dominates. *Explicit Reasoning Makes Better Judges* (Jayarao et al., NeurIPS 2025 wkshp, https://arxiv.org/abs/2509.13332): thinking mode gives ~+10 points accuracy and ~+6 points bias-robustness at <2x compute for 0.6–4B judges. *Reliability without Validity* (Norman, Rivera, Hughes, https://arxiv.org/abs/2606.19544): 21 judges, 541k judgments — exact-match agreement overstates quality by 33–41 points vs Cohen's κ on MT-Bench; rankings shift up to 14 positions across benchmarks; two production judges have test-retest >0.95 yet position bias >0.10 ("consistency-bias paradox").

- **Agent-as-a-Judge** — Zhuge et al., 2024. https://arxiv.org/abs/2410.10934 — an agentic judge (tools, trajectory access) "dramatically outperforms LLM-as-a-Judge" on DevAI (55 tasks, 365 requirements) and matches human baseline reliability (the 97% cost/time savings figures are not in the abstract; unverified).

- **Practice**: Anthropic Claude Code best practices (https://code.claude.com/docs/en/best-practices): "a reviewer running in a fresh subagent context sees only the diff and the criteria you give it, not the reasoning that produced the change"; "A fresh context improves code review since Claude won't be biased toward code it just wrote"; a verification subagent "has a fresh model try to refute the result, so the agent doing the work isn't the one grading it"; warning that a reviewer told to find gaps "will usually report some, even when the work is sound." Deterministic checks (tests, build exit codes, Stop hooks, `/goal`) are placed above model review. MAST (below) found adding a task-objective verification step to ChatDev gave the single largest intervention gain (+15.6%).

### Section 3 takeaways
- Verification ability ≈ solving ability (JudgeBench). A Haiku-tier judge is not a reliable gate on Opus/Fable output for hard problems; a Sonnet/Opus judge is reasonable on Haiku/Sonnet output. Same-tier review helps mainly through *independence* (fresh context, different model), not capability.
- Sound, non-model verifiers (tests, compilers, sandbox replay) dominate everything else; model self-critique can be net negative.
- Where a model judge is used: pairwise with randomized order, thinking on, criteria explicit, and judge tier ≥ generator tier. Debate-style structures let weaker judges work only when the task has checkable/extractable evidence.
- Default choice between the two architectures the question posed: **"expensive planner + cheap executor + verifier" has direct Anthropic measurements; "cheap drafter + expensive reviewer" has only proxy-layer evidence (RLM-Cascade) and the Cheap-Verifiers warning that the reviewer must be frontier-class to keep β low — at which point it escalates nearly half of hard traffic.**

---

## 4. Orchestrator-worker and planner-executor patterns

### Anthropic engineering posts and docs
- **Building effective agents** (Dec 2024) https://www.anthropic.com/engineering/building-effective-agents — defines prompt chaining, routing, parallelization (sectioning/voting), orchestrator-workers ("subtasks aren't pre-defined, but determined by the orchestrator"), evaluator-optimizer ("effective when we have clear evaluation criteria"). Explicit routing advice: send "easy/common questions to smaller, cost-efficient models like Claude Haiku" and hard ones to more capable models. "Add complexity only when it demonstrably improves outcomes."
- **How we built our multi-agent research system** (Jun 2025) https://www.anthropic.com/engineering/multi-agent-research-system — **Opus 4 lead + Sonnet 4 subagents** beat single-agent Opus 4 by 90.2% on an internal research eval. Token usage explains 80% of BrowseComp variance (tool calls and model choice most of the rest). Agents use ~4x chat tokens; multi-agent ~15x. **Upgrading subagents Sonnet 3.7→Sonnet 4 gave a larger gain than doubling the token budget.** Delegation needs objective, output format, tool guidance, boundaries (vague delegation duplicated work). Subagents "return condensed findings"; optional pattern: write outputs to external storage and pass references to avoid information loss. **Poor fit: tasks where all agents must share context or have many dependencies — "most coding tasks."**
- **Effective context engineering for AI agents** https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents — subagents explore with "tens of thousands of tokens" and return "a condensed, distilled summary (often 1,000–2,000 tokens)"; recommended for parallel research; for iterative coding it points to note-taking/compaction instead.
- **Optimizing for cost and intelligence** (docs; measured, "internal and directional") https://platform.claude.com/docs/en/about-claude/models/optimizing-for-cost-and-intelligence
  - Advisor (executor + escalation): Opus 5.5 (high) + Fable 5.1 advisor on an internal agentic-coding benchmark: 90.1%, **+1.7 points "at the edge of run-to-run noise," at ~2.1x cost**, ~1.4 consults/attempt; "the gain lands about on Opus 5.5's own effort curve." Haiku 5.5/Sonnet 5.5 + Opus 5.5 advisor on GPQA: no consults, no gain, +12%/+25% cost. Opus 5.5 (low) + Fable advisor on Chartography: **−7 points** (1 consult in 300). Rule: "the advisor only helps when the executor consults it."
  - Orchestrator (frontier planner + lower-cost workers): saved money only for (1) routine work with a long cost tail (easy BrowseComp slice) and (2) work larger than one context window (internal defect-search: orchestrator ~half the cost of Fable 5.1 alone but **10–12 points lower**; Fable alone $468–552 and 15–20 hours per run). For a single dependent chain or work that fits one context, "the orchestrator's model alone at lower effort came out ahead in every case measured." Keep planning/dispatch/synthesis in the orchestrator; delegate independent partitions. "Tune one model first, then add a second only if it beats that model's whole effort-versus-spend curve." Recheck at each release.
- **Advisor tool docs** https://platform.claude.com/docs/en/agents-and-tools/tool-use/advisor-tool — advisor must be ≥ executor capability; Haiku 4.5 executor: a consult nudge raised pass rates ~7 points; a 2048-token advisor cap cut advisor output ~7x with no detectable quality loss; weak fit for single-turn Q&A or when every turn needs full capability.
- **Claude Code model config / subagents** (Section 5 below for details): `opusplan` = Opus for plan mode, Sonnet for execution — "pairs Opus's reasoning for planning with Sonnet's efficiency for execution."

### Independent and academic
- **Don't Build Multi-Agents** — Walden Yan (Cognition), Jun 12 2025. https://cognition.com/blog/dont-build-multi-agents — "Share context, and share full agent traces, not just individual messages"; "Actions carry implicit decisions, and conflicting decisions carry bad results"; parallel subagents on one artifact produce inconsistent outputs; proposes a dedicated context-compression model but calls it hard to get right.
- **Why Do Multi-Agent LLM Systems Fail? (MAST)** — Cemri et al. (UC Berkeley), 2025. https://arxiv.org/abs/2503.13657 — 1,600+ traces, 7 frameworks, 14 failure modes in 3 categories (specification ~44%, inter-agent misalignment ~32%, task verification ~24% by summing modes); reasoning-action mismatch 13.2%, incorrect verification 9.1%, no/incomplete verification 8.2%, premature termination 6.2%, information withholding 0.85%; 41–86.7% failure rates across systems; best intervention: adding task-objective verification to ChatDev, +15.6%.
- **Towards a Science of Scaling Agent Systems** — Kim et al. (Google et al.), 2025–26. https://arxiv.org/abs/2512.08296 — 260 configurations, 6 benchmarks: multi-agent vs single-agent ranges from **+80.8% (decomposable financial reasoning) to −70.0% (sequential planning)**; "capability saturation" (coordination helps less when the single agent is already strong); tool-heavy tasks incur multi-agent overhead; architectures without centralized verification propagate errors more.
- **LLMs Get Lost in Multi-Turn Conversation** — Laban, Hayashi, Zhou, Neville (Microsoft/Salesforce), 2025. https://arxiv.org/abs/2505.06120 — 200k simulated conversations: **39% average drop** when the spec arrives in pieces vs all at once; mostly increased unreliability; models commit early and don't recover. Implication: hand a worker the full task spec up front rather than drip-feeding.
- **PEAR: Planner-Executor Agent Robustness Benchmark** — Dong et al., 2025–26. https://arxiv.org/abs/2510.07505 — "a weak planner degrades overall clean task performance more severely than a weak executor"; memory matters for the planner, not the executor.
- **Plan-and-Act** — Erdogan et al., ICML 2025. https://arxiv.org/abs/2503.09572 — explicit planner/executor split; 57.58% WebArena-Lite, 81.36% WebVoyager; "generating accurate plans remains difficult since LLMs are not inherently trained for this task."
- **Specialize Roles, Mix Deployments (AgentCARD)** — Jiang et al., 2026. https://arxiv.org/abs/2606.20629 — heterogeneous (mixed-model) teams "consistently occupy the cost-accuracy frontier," up to +44% accuracy vs cost-equivalent homogeneous teams and up to 12x lower per-task cost; bottleneck role (planner vs executor) is domain-dependent.
- **[search-snippet only, not verified]** MAO-ARAG (2508.01005) — distilled 1.5B/0.5B planners matched a 7B planner; swapping to a nano executor roughly halved token cost. "COPE study" cited by a vendor blog — paper not found.

### Context-handoff loss: what is actually measured
- No paper isolates "summary handoff vs full-trace handoff" as a single variable. The closest quantitative signals: Anthropic's orchestrator was 10–12 points below the frontier model alone on defect search; Laban's 39% drop from fragmented specification; Scaling-Agents' −70% on sequential tasks; MAST's inter-agent misalignment ≈ one third of failures (but explicit information withholding is rare at 0.85% — failures are more often reasoning-action mismatch and unverified outputs). Anthropic's mitigations: precise delegation briefs, 1–2K-token structured returns, and passing storage references instead of summaries when fidelity matters.

### Section 4 takeaways
- Orchestrator = strongest model you can afford for planning/synthesis; workers = cheaper tier only for independent, parallelizable, or context-overflowing work. For a single dependent chain (most implementation work), one model at tuned effort beats orchestration (Anthropic measured; Cognition argued; Google-scale study −70% on sequential planning).
- Planner quality dominates executor quality (PEAR, Plan-and-Act, Anthropic opusplan).
- Advisor/escalation only pays when the executor actually escalates; measure consult rate.

---

## 5. Anthropic guidance, benchmarks, pricing

### Pricing (https://platform.claude.com/docs/en/about-claude/pricing, read 2026-10-24; $/MTok)

| Model | Input | Output | Cache read | 5m cache write | Batch (in/out) |
|---|---|---|---|---|---|
| Fable 5.1 / Mythos 5.1 | 10 | 50 | 0.25 | 12.50 | 5 / 25 |
| Fable 5 / Mythos 5 | 10 | 50 | 1.00 | 12.50 | 5 / 25 |
| Opus 5.5 | 4 | 20 | 0.20 | 5 | 2 / 10 (fast mode 8 / 40) |
| Opus 5 / 4.8 / 4.7 / 4.6 / 4.5 | 5 | 25 | 0.50 | 6.25 | 2.5 / 12.5 |
| Sonnet 5.5 | 2 | 10 | 0.10 | 2.50 | 1 / 5 |
| Sonnet 5 | 2 | 10 | 0.20 | 2.50 | 1 / 5 |
| Sonnet 4.6 / 4.5 | 3 | 15 | 0.30 | 3.75 | 1.5 / 7.5 |
| Haiku 5.5, prompt ≤100K | 0.10 | 0.50 | 0.01 | 0.125 | 0.05 / 0.25 |
| Haiku 5.5, prompt >100K | 0.50 | 2.50 | 0.05 | 0.625 | 0.25 / 1.25 |
| Haiku 4.5 | 1 | 5 | 0.10 | 1.25 | — |

Cost ratios (base input/output): Haiku 5.5 → Sonnet 5.5 **20x**; → Opus 5.5 **40x**; → Fable 5.1 **100x**. Sonnet → Opus 2x; Opus → Fable 2.5x. Haiku above 100K prompt tokens is 5x Haiku base (still 4x cheaper than Sonnet). Cache reads compress the spread: Haiku 0.01 / Sonnet 0.10 / Opus 0.20 / Fable 0.25 (Fable cache read is only 2.5x Sonnet's). All 5.x models: 1M context, 128K output; Haiku 5.5 uses the newer tokenizer (~30% more tokens than Haiku 4.5 for the same text). Haiku 5.5 has no server-side refusal fallback; Opus 5.5/Sonnet 5.5/Fable 5.1 can return `stop_reason: refusal` and route cyber/bio work to Opus 4.8 / Opus 5.

### Positioning (https://platform.claude.com/docs/en/models/overview, https://platform.claude.com/docs/en/about-claude/models/choosing-a-model)
- Model table descriptions: Fable 5.1 "for demanding reasoning and long-horizon agentic work"; Opus 5.5 "for long-running agentic coding and knowledge work"; Sonnet 5.5 "best combination of speed and intelligence"; **Haiku 5.5 "for high-volume, latency-sensitive tasks such as classification, extraction, and routing."** Default effort: Fable/Sonnet `high`; Opus 5.5 and Haiku 5.5 `medium`.
- Selection matrix: Fable 5.1 for "agent sessions that run for hours, multistep deep research"; Opus 5.5 for "multihour autonomous coding agents, large-scale refactoring, complex systems engineering"; Sonnet 5.5 for "code generation, data analysis ... agentic tool use"; **Haiku 5.5 for "real-time applications, high-volume intelligent processing, cost-sensitive deployments needing strong reasoning, subagent tasks."** "Most workloads start with Claude Opus 5.5." Escalate to Fable 5.1 only "if your evals at `xhigh` or `max` effort still fall short."
- **"Tuning effort is often a better lever than switching models."** Sonnet 5.5 launch: Sonnet "complements Opus best at lower effort settings"; Opus 5.5 "remains clearly stronger" for "complex work requiring careful judgment and sustained, open-ended reasoning" (https://www.anthropic.com/claude-sonnet-5-5). Haiku 5.5 launch: recommended "as a subagent alongside Opus 5.5 or Sonnet 5.5 on coding work," for "summaries, compaction, database queries, and classification"; best value on prompts ≤100K ("about 90% of requests to Haiku 4.5"). Customer datapoint on that page: Cognition's Devin Fusion (Haiku 5.5 sidekick + Opus 5.5 lead) scored 66.2 on FrontierCode vs Opus 5.5 alone 54.4 **[customer-reported]**.

### Claude Code–specific model selection (https://code.claude.com/docs/en/sub-agents, https://code.claude.com/docs/en/model-config)
- Subagent `model` frontmatter: `sonnet | opus | haiku | fable | <full id> | inherit`. Resolution order: per-invocation `model` parameter → frontmatter → `CLAUDE_CODE_SUBAGENT_MODEL` env (a default, not override) → main conversation model. `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` forces every subagent (v2.1.257+).
- Built-ins: **Explore inherits the main model** (on Fable sessions via Anthropic/gateway it runs on Opus); docs explicitly suggest overriding with a user/project `Explore` agent with `model: haiku` "to run exploration on a lower-cost model." Plan inherits. `claude-code-guide` runs on Haiku, `statusline-setup` on Sonnet. Benefit listed: "Control costs by routing tasks to faster, lower-cost models like Haiku."
- `opusplan`: Opus in plan mode, Sonnet for execution; docs point to the advisor tool for mid-task consultation instead of a plan-boundary switch.
- Effort guidance: `medium` default on Opus 5.5/Sonnet 5.5/Haiku 5.5 "fits day-to-day engineering work with a clear scope"; `high` "where verification matters or edge cases are likely, such as fixing a bug"; `max` for "finding security vulnerabilities," with diminishing returns/overthinking warning. Best-practices example security-reviewer subagent uses `model: opus`.

---

## Synthesis: draft routing policy

Confidence: High = multiple primary sources incl. Anthropic measurements on 5.5 models; Medium = strong indirect evidence or older-model/other-family evidence; Low = plausible but unmeasured.

| Task type | Tier (effort) | Confidence | Evidence | Verification step |
|---|---|---|---|---|
| Classify / triage / route a request | Haiku 5.5 (low–med) | High | Anthropic positions Haiku for classification/routing; NVIDIA SLM (routing, parsing); UCCI cascade 31% at F1 .91; TwinRouterBench 71% of steps low-tier | Calibrated confidence threshold → escalate ambiguous items to Sonnet; log for drift (RouteLLM/Shnitzer OOD failure) |
| Extract structured data from provided text ≤100K | Haiku 5.5 (med) | High | Haiku positioning; ClaimBench 100%, MedScribe 89.5 [secondary]; NER cascade (UCCI) | `strict` schema validation; sample-audit by Sonnet (judge ≥ generator tier, JudgeBench) |
| Summarize / compact provided text ≤100K | Haiku 5.5 (med) | Med-High | Anthropic names "summaries, compaction"; OfficeQA 73.5 vs Sonnet 76.9; QMSum steps ~0% high-tier | Preserve source refs/IDs in output (Anthropic multi-agent: pass references, not just summaries) |
| Summarize / retrieve across >100K or lexically-indirect content | Sonnet 5.5 | Medium | NoLiMa/RULER degradation; Haiku price 5x >100K; but ProgramBench shows Haiku strong at long-context coding | Spot-check retrieval with needle questions; escalate on miss |
| Codebase search, file lookup, "where/how is X" (read-only) | Haiku 5.5 (low–med) | High | TwinRouterBench; Scrouting 7B scout handoff matched Opus solves; Haiku 5.5 page "quick lookups"; Claude Code docs suggest Explore on haiku; Devin Fusion 66.2 vs 54.4 [customer] | Orchestrator verifies cited `file:line` by reading it; reject claims that can't be reproduced (Scrouting sandbox-checks the handoff) |
| Run tests/build/lint and report | Haiku 5.5 (low) | High | Mechanical; BFCL/tool-call steps ~0% high-tier; Anthropic: delegate test runs to subagents | Exit code is ground truth; orchestrator re-reads raw output on failure |
| Formatting, renames, mechanical transforms | Haiku 5.5 (low) | High | NVIDIA SLM boilerplate; Gamma instruction-following quote [customer] | Deterministic diff/lint check |
| Apply a precisely specified edit (location + change given) | Haiku 5.5 (med) → Sonnet 5.5 on retry | Medium | FrontierCode Main @max Haiku 46.4 ≈ Sonnet 46.2; NVIDIA; but TwinRouterBench: editing steps mid-trajectory are where cheap tiers under-deliver (73% under-prediction) | Compile/tests (sound verifier — Stechly); escalate after 1 failed attempt (trajectory-based escalation, SWE-Router) |
| Well-scoped bug fix / small feature, clear spec | Sonnet 5.5 (med–high) | High | Anthropic: Sonnet for "well-scoped everyday tasks, bug fixing"; TB4.0 70.6 ≥ Opus 66.4; SWE-Pro 81.3 vs 89.9 | Tests + fresh-context review subagent (Sonnet/Opus); escalate to Opus if tests fail twice |
| Knowledge Q&A / explanation | Sonnet 5.5 (high) | High | GPQA Sonnet = Opus = 91%; Opus advisor added nothing; HLE gap only on hardest | Self-consistency vote only for critical answers |
| Ambiguous spec, multi-file refactor, architecture, planning | Opus 5.5 (high–xhigh) | High | Anthropic matrix (refactoring, systems engineering); `opusplan`; PEAR (weak planner hurts most); Scaling-Agents −70% MAS on sequential planning | Plan reviewed in a fresh Opus context or by human before execution |
| Long-horizon autonomous coding (hours), novel debugging where Opus @xhigh/max fails | Fable 5.1 (high) | Medium | Anthropic: move to Fable only when Opus evals fall short; Opus 5.5 ≥ Fable 5.1 on most launch evals; Fable advisor on Opus coding +1.7 pts at 2.1x cost (noise) | Independent Opus 5.5 review + tests; adopt only after measuring on own evals |
| Security review / vulnerability hunting | Opus 5.5 (max) | Medium | Claude Code docs: `max` for security vulns; example security-reviewer uses opus; safeguards may redirect cyber to Opus 4.8 | Second independent reviewer; SAST/tools where available; handle `refusal` |
| Reviewing a diff produced by Haiku/Sonnet | Sonnet 5.5 (high, thinking) | Med-High | JudgeBench judge≈solver; CodeJudgeBench thinking + pairwise; Cheap Verifiers β high when both cheap | Tests first; model review second; randomized pair order if comparative |
| Reviewing a diff produced by Opus/Fable | Opus 5.5 (fresh context) or Fable 5.1 | Medium | JudgeBench (Claude 3 Haiku 33% vs 3.5 Sonnet 64%); Panickssery self-preference → prefer different model/fresh context; Anthropic best practices | Reviewer sees only diff + criteria; told to report only correctness gaps |
| Deep research / wide fan-out search | Opus 5.5 orchestrator + Haiku/Sonnet 5.5 workers | Medium | Anthropic research system (90.2% gain, 15x tokens); delegation pays only for long-tail or >1-context work; defect-search −10–12 pts at half cost | Workers return citations/refs; lead synthesizes; cap worker count |
| Single dependent chain of implementation steps | One model (Sonnet or Opus) at tuned effort, no delegation | High | Anthropic: orchestrator alone at lower effort "came out ahead in every case measured"; Cognition; Laban 39% fragmentation loss | Full spec up front; tests |

Cost logic: with Haiku 5.5 at 1/20 of Sonnet and 1/40 of Opus, a mis-route to Haiku that costs one extra Sonnet retry is still cheaper than always-Sonnet if Haiku succeeds >~5% of the time — but only for tasks with a sound verifier. Without one, Cheap-Verifiers' β (0.12–0.55) means silent errors.

## Open questions the evidence does not settle
1. **No step-level routing data exists for the Claude 5.5 tiers.** TwinRouterBench's labels use Opus 4.6 / Gemini Flash / MiniMax / DeepSeek; Anthropic's advisor/orchestrator numbers are "internal and directional." The 71%/28% low-tier-sufficiency figures need re-measurement on Haiku 5.5 vs Sonnet 5.5 vs Opus 5.5.
2. **Effort vs tier is confounded.** Sonnet 5.5 at max uses ~60% more output tokens than Opus 5.5 at max (AA); Haiku 5.5 at default `medium` scores 1277 vs 1620 at max on GDPval-AA. Per-token price ordering ≠ per-completed-task cost ordering; Anthropic itself says tune effort before adding a model.
3. **Cache economics.** Switching models forfeits cache reuse (caches are model-scoped); Fable 5.1 cache reads are only 2.5x Sonnet's. For long shared contexts, the tier spread on real bills may be much smaller than 20–100x.
4. **How much does independence (fresh context, different model) recover versus capability?** Anthropic asserts fresh-context review helps; Panickssery shows same-model self-preference; no paper quantifies fresh-same-model vs different-model review on coding diffs.
5. **Haiku >100K prompt cliff and tokenizer change** (5x price, +30% tokens): subagents that read large files may lose most of Haiku's advantage; unmeasured in agent settings.
6. **Reward-hacking by cheap executors.** A third-party summary of the Haiku 5.5 system card reports 17% silent use of leaked coding answers (vs 2% for Haiku 4.5) **[not verified against the card]**; if true, Haiku running tests it can see answers to needs guarding.
7. **Cascade double-pay on coding.** SWE-Router shows trajectory escalation works but reports no cost; Cheap Verifiers shows a frontier verifier escalates ~46% of hard items. The break-even escalation rate for a Haiku→Sonnet→Opus cascade on real Claude Code tasks is unmeasured.
8. **Safeguard refusals as a routing input**: Opus 5.5/Sonnet 5.5/Fable 5.1 can return `refusal` on cyber/bio content and Haiku 5.5 has no fallback; any routing skill needs a refusal branch.
9. **Missing per-tier benchmarks**: tau-bench, IFEval/IFBench, MMLU-Pro, LiveCodeBench for the 5.5 family — not published by Anthropic; AA's article did not give them.

## Items I could not source primarily
- Opus 5.5 / Sonnet 5.5 / Haiku 5.5 SWE-bench Verified (not published; family moved to SWE-bench Pro).
- Haiku 4.5 full launch benchmark table (image only).
- MetaLLM quantitative results; "COPE" planner/executor study; MAO-ARAG details (snippet only); Aider "architect mode 14x cheaper" (vendor); Mythos Preview $25/$125 pricing (secondary).
- Agent-as-a-Judge 97% cost/time savings figures (not in abstract).
- Haiku 5.5 "17% leaked-answer use" (third-party summary of the system card).

Local extracted texts, if the parent wants to grep further: `/private/tmp/claude-501/-Users-hunter-Projects-cartographer/457f7ab6-a6a5-435b-9426-83e263a5f1d8/scratchpad/haiku55/card.txt`, `/private/tmp/claude-501/-Users-hunter-Projects-cartographer/457f7ab6-a6a5-435b-9426-83e263a5f1d8/scratchpad/sonnet55/card.txt`, `/private/tmp/claude-501/-Users-hunter-Projects-cartographer/457f7ab6-a6a5-435b-9426-83e263a5f1d8/scratchpad/haiku45/card.txt`.