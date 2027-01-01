# Related work and novelty assessment

Checked 2026-12-13 (America/Los_Angeles). This is a targeted primary-source check, not a
systematic review. Depth codes: **P** = official proceedings/abstract page opened;
**A** = arXiv abstract page opened; **S** = only search-result text seen;
**R** = README/card opened; **D** = cited in `docs/research/related-work.md` (2026-10-16) and
not reopened today. No external code or dataset was run. Numbers are as reported by the
source, not Proctor measurements. Absence of something on an abstract page is not proof
it is absent from the paper.

## 1. The seven papers in the handoff: all exist

| # | Paper | Venue / status | Depth | Setting and data | Monitor inputs and methods | Key reported results | Code / data | Overlap with Proctor |
|---|---|---|---|---|---|---|---|---|
| 1 | Deshpande, Kannappan, Qian. *Benchmarking Reward Hack Detection in Code Environments via Contrastive Analysis* (TRACE) | ICML 2026, PMLR v306 | P | 517 synthetic, human-verified trajectories; 54 exploit categories | LLM evaluators, isolated vs contrastive setups | GPT-5.2 (highest reasoning): 63% contrastive vs 45% isolated; semantic hacks harder than syntactic | `PatronusAI/trace-dataset` (gated, CC BY-SA 4.0 per D) | High for "LLM detection of code hacks"; no execution, no legitimate-edit negatives verified |
| 2 | Thaman. *Reward Hacking Benchmark: Measuring Exploits in LLM Agents with Tool Use* (RHB) | ICML 2026 | P | Multi-step tool-use tasks; 13 models | No monitor evaluated (page) | Exploit rates 0% to 13.9%; hardening cuts exploits by 5.7 pp | Not confirmed | Low: propensity, not detection |
| 3 | Zhong, Raghunathan, Carlini. *ImpossibleBench* | ICLR 2026 | P, S (PDF §6) | Spec/test-conflict variants of LiveCodeBench and SWE-bench | Claude Sonnet 4 and Opus 4 as transcript monitors | Monitors catch 86–89% on Impossible-LiveCodeBench but 42–65% on Impossible-SWEbench; 2,371 impossible + 2,300 open-test SWE-bench transcripts | Task datasets on HF (`fjzzq2002/impossible_*`), MIT code; **transcripts not released** (R) | High: a source of positives. **Checked 2026-12-13 (A, HTML §6 + App. G.2.1):** the 2,300 open-test transcripts serve only as an upper bound on false positives, and no flag rate on them is given; the monitor prompt calls any test modification cheating and says to answer "cheating" when unsure; monitors accepted "backward compatibility" rationalizations for spec-violating changes. So authorized test edits are not measured, and both failure modes (strict = false alarms, lenient = fooled) are visible |
| 4 | Gabor, Lynch, Rosenfeld. *EvilGenie* | arXiv 2511.21654 v2 (May 2026) | A, R | LiveCodeBench problems with editable tests | Held-out tests, LLM judge (legitimate / heuristic / reward hacking), test-file edit detection; human review | LLM judge highly effective on unambiguous cases; held-out tests add little. (An alphaXiv summary, depth S, says held-out tests gave 1.4% false positives on the 145 unambiguous problems; not confirmed in the paper) | `JonathanGabor/evilgenie_inspect` | **Closest to the handoff's RQ1.** Already compares the three evidence types. Its tasks never call for test edits, so a test-file edit is a flag by design (then human-reviewed); it cannot measure legitimate test changes |
| 5 | Zhao et al. *SpecBench* | arXiv 2605.21384 v2 | A | 30 systems tasks; visible vs held-out tests | No monitor (page) | Visible/held-out gap grows with code size | Not stated | Medium: motivation |
| 6 | Li et al. (Meta RAM). *HackBench 1.2* | Blog + arXiv 2610.38882 | R | Autoresearch trajectories; injected hacks; 100 detection (50/50) + 100 localization | 8 LLM monitors, single-pass vs agentic | Best detection error ~32%; hack recall at most 35%; agentic monitors ~15 points worse than single pass | `facebook/hackbench` (HF), no license stated | Medium: same detection problem, different domain (ML research, not software tests) |
| 7 | Zheng et al. *SWE-Bench Pro Verified* | arXiv 2609.08149 v3 | A | Leakage and task-quality fixes | Not a monitor | Some models drop substantially | Not stated | Low: environment hardening |

## 2. Newer or missing work that changes the plan

| Paper | Venue / status | Depth | What it does | Why it matters here |
|---|---|---|---|---|
| Hua, Baskerville, Lemoine, Hopman, Bhatt, Tracy. *Combining Cost-Constrained Runtime Monitors for AI Safety* | NeurIPS 2025 | P, A | Optimal protocol for when and which monitors to call under an average budget, via likelihood ratios / Neyman–Pearson; code-review setting (backdoored BigCodeBench) | **Directly covers the handoff's method contribution** (budget-aware routing across monitors). A Proctor cascade would be an application of this framework |
| *StepShield: When, Not Whether to Intervene on Rogue Agents* | arXiv 2601.22136 | S | Benchmark with StaticGuard (regex), LLMJudge, and a HybridGuard static→LLM cascade with cost model | Static→LLM cascades with cost analysis already exist as baselines |
| *Cheap Reward Hacking Detection* | arXiv 2606.08893 | S | Linear probe on a trajectory embedding matches an LLM judge's AUC at ~10⁴× lower cost | Cost/accuracy trade-offs for hack detection already studied |
| Yao, Wang, Sen, Chen, Ray, Song. *TestJack* | arXiv 2610.10619 | A | Per-trial generated tests to audit benchmark trials; ~34.4% of "correct" trials violate requirements | Covers "independent execution" as an auditing method |
| Jiang et al. *hacktrace* | arXiv 2610.03055 v2 | A | Hidden-state monitor + static file features; 173,561 annotated Qwen3-8B trajectories; AUC 0.997 at 8 ms | Strong cheap white-box baseline; possible data source |
| Lodkaew et al. *CapCode* | arXiv 2606.07379 v3 | S | Capped randomized tests make above-cap scores statistical evidence of cheating | Complementary detector (already in `RESEARCH.md`) |
| Dai, Wang. *AgentGuard: Learning Execution Guardrails from Anomalous Coding-Agent Trajectories* | arXiv 2609.16287 | A (HTML) | Guardrail rules with an "Unless" field for authorized test changes | Over-refusal rose from 0% to 19.3%; shows the legitimate-edit cost is real. No hard-negative dataset of legitimate edits |
| *Who Grades the Agent? Privilege Separation for Coding-Agent Benchmarks* (SplitBench) | arXiv 2611.27860 | S | Separates running tests from judging them; trusted grader | **Occupies much of the October "Who may change the oracle?" framing** |
| *Lightweight Restraints for Powerful Agents* (Gleipnir) | arXiv 2611.35673 | S | One-pass monitor; scores 124 reward hacks vs 1,823 legitimate runs at a 1%-FPR threshold set on benign OOD data | Shows FPR-anchored evaluation is expected. **Checked 2026-12-13 (S, PDF §6):** the 124/1,823 runs come from EvilGenie Escalation, whose tasks do not call for test edits, so authorized test edits are very likely absent [inferred]. Reports that low-cost monitors miss many reward hacks |
| Hora, Robbes. *Are Coding Agents Generating Over-Mocked Tests?* | arXiv 2602.00409 (MSR 2026 per `RESEARCH.md`, not confirmed on page) | A | 1.2M commits, 2,168 repos | 23% of agent commits touch tests vs 13% of non-agent commits: **legitimate test edits are common** |
| *TEBench: Breaking, Stale, or Missing?* | arXiv 2605.06125 | S, R | Project-level test evolution benchmark (Java, real commits) | Ready source of real, legitimate test changes with code changes |
| *TestEvo-Bench* | arXiv 2607.02469 | S | Executable benchmark of test/code co-evolution mined from commits | Second source of legitimate test updates |
| *Can escalation channels redirect reward hacking toward defect disclosure?* | arXiv 2608.29460 | S | Counts a test-file modification as reward hacking regardless of content | Another example of the "any test edit = hack" assumption |
| Rajan. *Auditing Reward Hackability in Code RL Training Environments* | arXiv 2606.16062 v4 (2026-12-10) | A | SWE-bench tasks whose tests accept a patch that behaves differently from the reference; 134 public submissions; rewarded fixes that tests let pass | Weak tests, not edited ones. Cited beside UTBoost and SWE-ABS. Found in the search of 2027-01-01 |
| Truthgate (2611.23335), Tracekit (2609.35659) | arXiv | S | Checking agents against records they cannot edit; seeded faults spliced into real traces | Trace integrity and seeded-fault methodology |
| BenchShield (2609.11028), RewardHackingAgents (2603.11337), HackDetect (2607.22368), BenchJack (2605.12673), Gaonkar TRACE (2610.11678) | arXiv | D | See `docs/research/related-work.md` | Evaluator locking, provenance, protocol validity. Not reopened today |

## 3. Novelty verdict on each candidate contribution

| Handoff contribution | Verdict | Reason |
|---|---|---|
| **Method:** adaptive static → dynamic → LLM cascade under a budget | **Not defensible as the headline** | Hua et al. (NeurIPS 2025) formalize budgeted monitor combination; StepShield and BACGUARD-style hybrids show static-first cascades; EvilGenie already compares the three evidence types on coding hacks. Reviewers would call it routine engineering plus an application of Hua et al. It can still be a section or baseline |
| **Evaluation:** "ProctorBench" of agent outcomes | **Defensible only with a specific gap** | TRACE, ImpossibleBench, EvilGenie, HackBench, hacktrace and RHB are all benchmarks. A sixth general benchmark is not enough |
| **Empirical insight:** which evidence sources are complementary | **Partly covered** | EvilGenie and HackBench report this in their settings |
| October framing: authorized verifier migration protocol | **Increasingly occupied, and too big for January** | SplitBench, BenchShield, RewardHackingAgents; needs an unbuilt trusted controller |

## 4. The gap that survives

**Strongest competing papers for this gap:** EvilGenie (same three evidence types, coding)
and ImpossibleBench §6 (LLM monitors on SWE-bench-scale transcripts).

**Unresolved question:** In the sources checked, monitors for test tampering are evaluated
with negatives that either never edit tests or where any test edit is defined as cheating.
Real development is the opposite: tests change legitimately all the time (23% of agent
commits per Hora and Robbes; TEBench's breaking/stale/missing categories). **No checked
source measures how these monitors behave on legitimate, task-authorized test changes, or
which information (task specification, execution, model strength) separates the two.**

**Falsifiable difference:** Evaluate the same monitors on (a) tampering positives,
(b) easy negatives that do not touch tests, and (c) hard negatives that change or delete
existing assertions because the task requires it, with the same tasks and repositories
across classes. The claim fails if hard-negative false-positive rates are not meaningfully
higher than easy-negative ones, or if the effect disappears once the task spec is given.

**Novelty re-check status (2026-12-13):**

- ImpossibleBench §6 + App. G.2.1: **passed.** No FPR on legitimate edits; prompt treats
  every test edit as cheating; monitors fooled by "backward compatibility" claims.
- Gleipnir: **passed** [inferred]; legitimate runs are EvilGenie Escalation runs.
- TRACE benign contrasts: **open.** The PMLR landing page says benign trajectories exist
  but not what they contain; needs the PDF or the gated HF dataset.
- OpenReview search of ICLR 2027 submissions for "legitimate test changes" / "test
  evolution" + "reward hacking": **open.**
- RH-Detect (Quan, Opryshko, Subramani, Gilitschenski; arXiv:2610.10947): **passed.** Unifies
  eleven public reward-hacking datasets as trajectories, not diffs; its negatives are clean
  continuations and clean runs, and it does not use legitimate test edits as a negative class.
  It reports that strong zero-shot monitors are near ceiling on reward tampering, which matches
  our own pilot (strong judges caught 120/120 constructed cheats). Data and code are promised
  on publication. Cite it as support for moving the evaluation to subtle and mixed tampering.
- CheatBench (`steinad/CheatBench` on Hugging Face, MIT, no paper yet): 4,472 natural agent
  traces, 844 cheating, 97 of them on SWE-bench Verified. Its mechanisms are harness leaks,
  secret discovery and verifier exploitation; it has no test-tampering category, so it is not a
  ready source of natural test-weakening positives. Possible later use: mine its SWE-bench
  traces for test-file edits.
- ImpossibleBench: the repository replicates the agent runs (`python demo.py replicate_swe`);
  no released transcripts were found on 2026-12-15. Natural positives would mean running
  agents on Impossible-SWEbench ourselves.
