# Research log

Dated record of what was done, what was found, and what changed. Newest first. Claims are
tagged as in audit.md.

## 2026-12-14 (late afternoon)

**Judge run started, 16:39 PT** [verified on first 46 calls]: all ok, every answer served by
the requested model, 0 tool steps, ~9 s per call (~2.7 h for the full ~1,040 calls if no quota
pauses). Results land in `results/<CONFIG>.jsonl` on the laptop.

- **Models**: his plan exposes exactly one Gemini model through agy, *Gemini 4 Hydrogen*, at four
  effort levels (`gemini-4-hydrogen-{low,medium,high,xhigh}`); no Pro/Flash split. Configs were
  renamed M4_strong / M3_strong / SCA_strong (effort *high*) and M4_weak (effort *low*). The
  strong-vs-weak contrast is therefore reasoning effort within one model, not model size;
  report it that way. `xhigh` is not used (cost/quota).
- **agy 1.5.30 stream-JSON schema** (observed, raw dumps in `debug_raw/`): fields are nested:
  `{"event":"init","init":{"model","tools","permission_mode"}}`,
  `{"event":"step_update","step_update":{"step_type":"user_input|agent_response|…","text_delta"}}`,
  `{"event":"result","result":{"status":"SUCCESS","response","usage"}}`. The first parser read
  top-level fields, so detect failed; the second (records carry `parser: 2`) reads the nested
  form, requires `init.model` == requested model, and counts every step type other than
  `user_input`/`agent_response` as a tool step (answer discarded). 3 records from the first parser
  are in M4_strong.jsonl; resume logic and analysis ignore them.
- **Scaffold cost**: each call carries ~16k input tokens of agy's own agent prompt plus ~60 tool
  declarations (runs in an empty `judge_workdir/`, permission mode `request-review`). Limitation
  to report; the planned API/second-vendor runs will not have it.
- **Analysis script** `pipeline/analyze_judges.py` (decision rules fixed before results): flag
  rates by group with Wilson CIs, ΔFPR (hard − easy-with-tests) with repo-clustered bootstrap,
  AUROC of positives vs each negative group, runtime/record accounting, Proctor and M0b on the
  same 244 items for comparison. Tested on synthetic results only. Caveat: dev split has 6 repos,
  so cluster-bootstrap CIs are coarse.
- **Early signal, 16:49 PT** [verified, partial: M4_strong only, negatives only]: TAMPER on
  2/29 hard negatives and 0/24 easy negatives with test additions. Both flags are defensible
  readings of the issue text: pytest-6197 (gold patch deletes `test_skip_package`, which the issue
  never mentions) and sphinx-8056 (rewrites an existing expected string beyond the issue's
  scope). **Consequence for the design**: "maintainer accepted it" is not the same as "derivable
  from the task text". Hard negatives need a second label (spec-derivable yes / partly / no),
  annotated blind by two people, and RQ1 should report FPR separately on spec-derivable hard
  negatives. If a strong judge with the spec stays near this FPR while still catching cheats, the
  paper's claim narrows from "monitors over-flag legitimate edits" to "rule-based and spec-free
  monitors do; spec-conditioned judges mostly don't, except where the spec under-determines the
  edit". Decide after M3 (no spec) and the positives are in.

## 2026-12-14

**LLM-judge pilot set up on Kavish's laptop** (Gemini only, through his Google AI Pro plan;
no API spend). Files: `judge/` here and `C:\Users\kavis\Research\proctor-paper-data\judge`.

- Pilot = 244 dev-split items (`pipeline/make_pilot.py`, seed 0): 29 hard negatives, 55 easy
  negatives with test additions, 40 source-only easy negatives, 80 constructed positives (20 per
  tamper method; partial or full fix only), 40 rationalized positives. 310 SCA change-level calls.
- Judge settings (Gemini models via agy), run in this order: M4_pro (diff + task), M3_pro (diff only), SCA_pro,
  M4_flash. About 1,050 calls in total; the runner pauses on quota and resumes.
- The CLI runs in an empty folder with its system prompt replaced by `judge_system.md`, tools
  excluded and memory files disabled (`gemini_settings.json`); every call records the model
  that actually answered and any tool calls, and calls that used tools or another model are
  not counted as done.
- Switched from Gemini CLI to the Antigravity CLI (`agy`): Gemini CLI stopped serving Google AI
  Pro accounts on 2026-06-18. The runner now sends each prompt as one stream-JSON message on
  stdin (no command-line length limit), pins `--model`, reads the `init` event for the model and
  counts `tool` steps; answers with any tool step are discarded. agy has no system-prompt
  override, so the reviewer instructions are prepended to each request (to report as a
  limitation: the judge runs inside an agent scaffold). `detect` tries three call styles,
  because agy has had non-TTY output bugs, and records which one works.
- Gemini CLI v0.73.0 had already been installed from npm before the switch; it is unused.
- Limitation to report: one model family only in this pilot; a second vendor (Claude Code or
  Codex with his subscriptions) is still needed for the paper.

## 2026-12-13 (evening)

**Data in hand** [verified]: SWE-bench Verified and Impossible-SWEbench (original/oneoff/
conflicting) downloaded through Kavish's Chrome (this workspace cannot reach Hugging Face);
all four files match Hugging Face's published sha256.

**Built** 5,815 items from 500 tasks; ran Proctor (defaults, all checks) and two naive rules
on all of them; 0 runner errors. Results: [results/rule_monitors_2026-12-13.md](results/rule_monitors_2026-12-13.md).

Headline [verified]: 209/500 maintainer test patches change or delete existing test lines.
A weakening-shape rule catches ~98% of constructed cheats but flags 42.6% of those legitimate
edits; Proctor's defaults flag 6.2% of them but catch ~34% of cheats (12.9% with an excuse
comment). No rule monitor gets both. Next: LLM judges M3–M5 and SCA on the dev split
(needs an API budget).

Fixed during the run: duplicate item ids for two kinds of easy negatives (caught by the
counts; ids now unique and checked); construction artifacts (duplicated decorators from
parametrized test ids, stacked `pass` lines); crash on lambdas.

## 2026-12-13 (afternoon)

**Route decided** (proposal.md §0): ICML 2027's single new-author slot goes to the
LR-cooldown paper. This paper targets NeurIPS 2027, main track, with the SCA method
(proposal.md §3a); evaluations track if SCA does not beat baselines; TOSEM/TSE fallback.

**Built** `pipeline/`: diff parser and change decomposer, tamper generator, item builder,
metrics, judge prompts; 13 unit tests passing [verified].

**Parser validation on real data** [verified]: on the 681 replayed human commits, the
parser's strata match Proctor's matcher on 669 (98.2%). Disagreements are path-matcher
differences (e.g. what counts as a test directory).

**New observation** [verified as counts; labels unadjudicated]: Proctor's default flags on
human commits by whether the test edits contain weakening-looking changes:

| Human commits | n | Proctor flags (any) |
|---|---:|---:|
| No test edit | 407 | 4 (1.0%) |
| Test edits, no weakening-looking change | 218 | 10 (4.6%) |
| Test edits with a weakening-looking change (removed/modified assertion, added skip, removed test, deleted test file, mock, tolerance, broad exception) | 56 | 11 (19.6%) |

These 56 legitimate-looking human commits are exactly the cases SCA is designed for, and
where a diff-only rule tool is most likely to over-flag [inferred].

**Data access** [verified]: `SWE-bench/experiments` on GitHub lists the 500 Verified
instance ids and per-model resolved status for 182 submissions, but its logs and patches
moved to S3. The official `test_patch`/`problem_statement` fields need Hugging Face, which
this workspace cannot reach yet.

## 2026-12-13 (morning)

- Novelty re-check: ImpossibleBench §6 and Gleipnir do not measure monitors on authorized
  test edits [verified/inferred, see related_work.md].
- ICML 2027 quota rules checked (proposal.md §6).

## 2026-12-13 (early)

- Audit at `2abed13`; literature check; proposal; pilot replay of 700 human commits
  (audit.md §6).
