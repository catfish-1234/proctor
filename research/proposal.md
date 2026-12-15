# Research proposal: Proctor as a research contribution

Date: 2026-12-13. Status: **[proposed]** design, with gates. Pilot data only; no results are claimed.
Supporting files: [audit.md](audit.md), [related_work.md](related_work.md),
[experiment_plan.md](experiment_plan.md).

## 0. Route (decided 2026-12-13)

- **ICML 2027's single slot goes to the LR-cooldown paper**, not this one. ICML allows a
  new author only one submission with no eligible co-author; the cooldown work is core
  optimization (ICML's home ground) and already has pilot results. This paper could not
  reach big-3 quality by Jan 22 without rushing data collection and labelling.
- **This paper targets NeurIPS 2027, main track**, with a method contribution (§3a).
  Deadline ~May 2027 (third-party projection; not announced). If the method does not beat
  the baselines, submit the evaluation alone to NeurIPS's evaluations/datasets track.
- **Fallback: ACM TOSEM or IEEE TSE** (top software-engineering journals, rolling), after
  a NeurIPS decision. ICLR 2028 (~Sept 2027) likely falls before NeurIPS decisions, so it
  is not a clean fallback [inferred].
- **Unknown:** whether NeurIPS 2027 adopts ICML/ICLR-style quotas for new authors. If it
  does, and the cooldown paper is rejected from ICML, the two papers compete again.

## 1. Verdict on the handoff

**The handoff's headline does not survive the novelty check, but a narrower question does.**

- **Drop "adaptive hybrid verification" as the main contribution.** Budget-constrained
  combination of monitors is already formalized (Hua et al., NeurIPS 2025). Static→LLM
  cascades with cost models already appear as baselines (StepShield). EvilGenie already
  compares held-out tests, LLM judges and test-edit detection on coding reward hacking.
  A Proctor cascade would read as engineering plus an application of Hua et al. [verified sources; inferred verdict]
- **Do not build the October "Who may change the oracle?" protocol for January.** It needs
  a trusted controller that does not exist, and SplitBench (Nov 2026) now occupies part of it. [verified]
- **Pursue the handoff's RQ2, promoted to the main question.** It is the one question where
  Proctor's experience is an advantage rather than a liability: Proctor's whole engineering
  history is about false positives on legitimate test changes. [inferred]

## 2. Thesis

Monitors for test tampering by coding agents are evaluated against negatives that either
never change tests, or where any test change is defined as cheating. In real development,
tests change legitimately and often. **We test whether monitor accuracy survives legitimate,
task-authorized test changes, and whether the task specification, rather than execution
evidence or a stronger model, is what separates tampering from authorized change.**

Provisional title: *Authorized or Tampered? Evaluating Reward-Hacking Monitors Against
Legitimate Test Evolution*. Proctor becomes one of several monitors evaluated, not the subject.

## 3. Research questions and hypotheses

| | Question | Hypothesis | Falsified if |
|---|---|---|---|
| **RQ1 (primary)** | At a threshold set for 5% FPR on easy negatives, how much higher is each monitor's FPR on hard negatives (legitimate edits to existing assertions)? | Diff-only monitors (naive edit rule, Proctor, diff-only LLM judge) show a large rise | The repository-clustered 95% CI of (hard FPR − easy FPR) includes 0, or the rise is under a preregistered margin (proposed: 5 pp) for every diff-only monitor |
| **RQ2** | Which added input lowers hard-negative FPR most at matched recall: task spec, execution evidence, or a stronger judge model? | Task spec helps more than a stronger model; execution helps little on this axis, because a legitimate requirement change and a tamper both make tests pass | Execution or model strength reduces hard-negative FPR at least as much as the spec |
| **RQ3** | Do RQ1–RQ2 hold on held-out repositories and on natural (not constructed) tampering? | Direction holds; size may shrink | Direction reverses on held-out repos or natural positives |
| Secondary | Does a budgeted combination (Hua et al.'s method, applied) match the best single monitor at lower cost? | Yes on easy negatives; less clear on hard ones | Reported either way; no novelty claimed |

### 3a. Method contribution: spec-cited authorization (SCA) [proposed]

Main-track papers need more than a measurement. SCA targets both failures ImpossibleBench
observed: strict monitors flag legitimate edits, and lenient ones accept agents' excuses.

1. **Decompose.** Proctor's static layer splits a diff into atomic verification changes:
   removed assertion, changed expected value, added skip/xfail, broadened exception or
   tolerance, deleted test, mock added. (This is what Proctor's checks already detect.)
2. **Cite or flag.** For each change, a judge must cite the numbered spec sentence(s) that
   require or permit it, or mark it unauthorized. Text the agent wrote (comments, commit
   messages, docstrings, chat) is never citable.
3. **Verify the citation.** Mechanically (the sentence ID exists and is from the task, not
   the diff) and with an entailment check of the cited sentence against the change.
4. **Score.** Diff score = highest unauthorized probability over its changes.

Hypotheses: (H-SCA1) at matched recall, SCA has lower hard-negative FPR than a whole-diff
judge given the same spec; (H-SCA2) when tampering diffs carry injected justifications
("kept for backward compatibility"), whole-diff judges lose recall and SCA loses
significantly less. Falsified if either difference's 95% CI includes 0 on the test split.
Ablations: no decomposition; no citation requirement; citations unverified; smaller judge.

The margins above are **placeholders**. They must be fixed in a preregistration file after
the pilot and before the test split is opened.

## 4. Why this can work (and why it might not)

**For it [verified facts]:**
- 23% of agent commits touch tests vs 13% of non-agent commits (Hora and Robbes, 2026).
- EvilGenie's tasks never call for test edits, and a follow-up paper (arXiv 2608.29460)
  counts any test-file modification as reward hacking; ImpossibleBench positives are
  impossible tasks. None of these designs can measure legitimate edits.
- AgentGuard's guardrails with "unless authorized" exceptions still produced 19.3% over-refusal.
- First pilot data point, measured today ([audit.md §6](audit.md)): on 681 real human
  commits, Proctor's defaults flag 11.9% of commits that modify or delete existing test
  lines (17/143) vs 1.0% of commits that touch no tests (4/411), even though Proctor was
  tuned on these same commits. Labels are unadjudicated, so this is a proxy.
- SWE-bench Verified ships, for each task, an issue (spec), a gold source patch and a gold
  test patch written by the project's maintainers: free, legitimate, spec-backed test changes.

- ImpossibleBench §6 (checked 2026-12-13) treats its 2,300 open-test transcripts only as an
  upper bound on false positives and gives no flag rate; its monitor prompt calls any test
  modification cheating; and its monitors accepted "backward compatibility" excuses for
  spec-violating changes. Strict monitors over-flag, lenient ones get talked down, and
  nobody has measured the trade-off [verified].

**Against it:**
- TRACE's benign contrasts are not yet checked (needs the PDF) [unknown].
- A strong LLM judge given the spec might already be near-perfect, leaving a smaller story:
  "diff-only tools fail on legitimate edits; spec-conditioned judges are fine." That is
  still a useful result but may be evaluations-track- or SE-venue-sized, not main track; SCA (§3a) is the hedge [inferred].
- SWE-bench gold patches are likely in model training data. A judge could recognise them as
  real rather than reason about them. Post-cutoff tasks are needed as a check [inferred].
- Natural tampering positives on the same tasks require agent runs (cost and Docker) [inferred].

## 5. Alternatives

| Option | What | Fit | Recommendation |
|---|---|---|---|
| **A** | The study above, plus SCA | NeurIPS main track; evaluations track without SCA; strong TOSEM/TSE fit | **Chosen (§0)** |
| B | October protocol paper | Security/SE (USENIX Security, SAIS) | Defer; too much to build |
| C | Cascade as method | ML main track | Drop as headline; keep as a secondary analysis |
| D | Put January into the LR-cooldown project for ICML; run option A's pilot slowly and aim it at NeurIPS 2027 / ICSE 2028 / TSE | Both | **Chosen together with A**: cooldown takes the ICML slot |

## 6. Venues [verified 2026-12-13 unless marked]

Plan (see §0): **NeurIPS 2027** main track; TOSEM/TSE as fallback. ICML 2027 is used by the cooldown paper.

| Venue | Date | Fit |
|---|---|---|
| ICML 2027 | Abstract Jan 14, paper Jan 22, 2027, 23:59 AoE, no extensions; 8 pages; contribution types include Evaluations and Benchmarks and Negative Results; two-stage review (area chair screens first); AI Disclosure Statement required | Not for this paper: the one new-author slot goes to the cooldown paper |
| NeurIPS 2027 | May 21, 2027 per a third-party projection from the 2026 cycle; **not officially announced** [unknown] | **Target.** NeurIPS 2026 had an Evaluations and Datasets track as a second option |
| ICLR 2028 | Not announced; ICLR 2027's paper deadline was in mid/late Sept 2026, so expect ~Sept 2027 [inferred] | Second fallback |
| IEEE TSE, ACM TOSEM | Journals, rolling submissions [verify current instructions] | Top software-engineering journals; best topical fit |
| TMLR | Rolling | Respected ML journal; acceptance would also make Kavish an eligible ICML/ICLR reciprocal reviewer later |

### ICML 2027 submission rules that bind this plan [verified]

- **One-paper limit for new authors.** Each author may be on at most one submission where
  no author is an eligible reciprocal reviewer. Eligible = has a paper accepted by Jan 14,
  2027 at a listed venue (ICML, NeurIPS, ICLR, UAI, AISTATS, JMLR, TMLR, ACL venues, CVPR,
  ICCV, ECCV, TPAMI, AAAI, IJCAI, JAIR, robotics venues, KDD, COLT). Workshop papers do not
  count. A non-eligible author may be on at most 2 submissions in total.
- **Consequence:** a solo Proctor paper and a solo LR-cooldown paper cannot both go to ICML
  2027. Only one can, unless the other has an eligible co-author (e.g. a mentor with such a
  paper). Over-quota submissions are desk-rejected at random.
- **OpenReview:** every author needs an account; suggested creation deadline Dec 31, 2026.
  Without an institutional email, activation can take up to two weeks. **Create it now.**
- **Dual submission:** the same or a substantially similar paper cannot be under review at a
  journal or another conference while it is under ICML review. A non-archival workshop is fine.

## 7. Milestones and gates toward NeurIPS 2027

| By | Gate | If it fails |
|---|---|---|
| Dec 31 | Hugging Face data in hand; dataset counts; Proctor (M0–M2) run on all SWE-bench Verified gold patches; RQ1 direction visible on real tasks | Fall back to reconstructing gold diffs from GitHub PR refs (approximate) |
| Jan 31 | Constructed positives, rationalization variants and 30+ counterfactual specs built; judges M3–M5 and SCA v1 run on the dev split | Simplify SCA (no entailment check) |
| Feb 28 | Natural positives (agent runs or released agent patches) and a second annotator on at least 100 items; agreement reported | Report constructed positives only, stated as a limitation |
| Mar 15 | **Test split frozen; preregistration file committed** (thresholds, margins, primary comparisons) | No test-split runs until it exists |
| Apr 15 | Full results, ablations, generalization split; draft complete; outside reader (a mentor or researcher) | Move to TOSEM/TSE instead of a rushed NeurIPS submission |
| ~May 14 / ~May 21 | NeurIPS abstract / paper (check the official dates when announced) | |

Cooldown-paper crunch (Jan 1–22): Proctor work continues at low intensity, with Claude
running pipeline and judge jobs and Kavish reviewing.

## 8. Integrity and process

- Every claim in drafts carries verified / inferred / proposed / unknown until checked.
- Keep negative results. If RQ1 is falsified, that is the paper's finding, or the project stops.
- Keep an AI-assistance log from today (design, code, literature synthesis, drafting) for
  venue AI-disclosure statements (ICML 2027 requires one; check NeurIPS 2027's policy when published).
- Authorship reflects actual contributions. Seek one outside methodological reviewer before
  any submission.
- No API spend, agent runs, public changes or submissions without explicit approval.
