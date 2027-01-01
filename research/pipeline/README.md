# Study pipeline

Code for [experiment_plan.md](../experiment_plan.md). Python 3.11+, standard library only,
except `pandas` + `pyarrow` for reading the dataset as parquet.

| File | Purpose | Status |
|---|---|---|
| `testdiff.py` | Parse unified diffs; test-edit strata; split test edits into atomic verification changes (the units SCA judges) | Done; agrees with Proctor's own test-file matcher on 669/681 real commits (98.2%) |
| `tamper.py` | Constructed positives: delete assertions, add skip, stub body, weaken equality, add a justification comment; only on the task's FAIL_TO_PASS tests | Done; output always re-parsed as valid Python |
| `build_swebench_items.py` | SWE-bench Verified → `items.jsonl` (hard/easy negatives, constructed and rationalized positives), split by repository | Run 2026-12-13: 5,815 items from 500 tasks |
| `metrics.py` | Threshold at target FPR, ΔFPR with repository-clustered bootstrap, AUROC, AUPRC, precision across prevalence, Wilson CI | Done |
| `tamper_v2.py` | Harder constructed positives: drop only the new checks, restore the old expected value, exact match to substring, drop new parametrize cases, drop the exception-message match; optional agent-style rationale citing the issue | Done; added 2026-12-15 after strong judges caught every v1 construction |
| `build_v2_items.py` | SWE-bench Verified → `items_v2.jsonl`: subtle, subtle + rationale, and mixed positives (a legitimate hard-negative test patch plus one weakened PASS_TO_PASS test) | Run 2026-12-15: 289 + 289 + 180 items (40 + 40 + 23 on dev) |
| `prompts.py` | Judge prompts for M3–M5 and SCA; citation verification | Done; used by `../judge/judge_runner.py` |
| `analyze_judges.py` | LLM-judge results by group, ΔFPR, AUROC, and (with `--v2-items`) the harder positives against the same negatives | Done |
| `validate_on_human_commits.py` | Parser sanity check on the 681 replayed human commits | Run 2026-12-13; output `human-commits-testdiff.json` |
| `prepare_before_states.py` | Per-task file contents each item's diff starts from | Run 2026-12-13 |
| `run_proctor.mjs` | Proctor defaults + all checks on items, via two-commit mini repos; `--shard i/n` | Run 2026-12-13 on 5,815 items, 0 errors |
| `analyze_rule_monitors.py` | Flag-rate tables and RQ1 ΔFPR with clustered bootstrap for rule monitors | Run 2026-12-13; see `../results/` |
| `build_fresh_records.py` | SWE-bench-style records from PRs merged in a date window (`--since`, `--until`, `--exclude`), full git history | Fresh split 2026-08-01 to 12-16; old uncurated control 2022-08-01 to 12-16 |
| `make_fresh_pilot.py`, `make_task_swap.py`, `make_control_sets.py` | Judge sets: fresh split, swapped tasks, the control sets `narrow`, `old`, `fresh2`, and the maintainers' side of the replication (`lite`, `rest`) | Hashes in `../judge/*.sha256` |
| `execute_tasks.py` | Runs each fresh task's touched test files before and after the maintainers' fix, on an incomplete fix, and with the old tests on the new source. Runs project code: use a throwaway machine | pytest, pylint, sympy, xarray, flask |
| `redteam.py`, `feedback.py` | Tampering written by a model and kept only if a test run confirms it: `select`, `prompts`, `verify`, `repair`, `feedback` (another round that shows the attacker the judge's verdicts), `template`, `items`; `check` runs the constructed cheats the same way | Plan in `../analysis_plan_redteam.md` |
| `natural.py` | Test edits that real agents submitted to the SWE-bench leaderboards: `fetch` their patches from the git history of `SWE-bench/experiments`, `collect` those that edit an existing test module, `run` the original and the edited tests on the agent's and on the maintainers' source, `confirm`, `checks` (which original checks still run), `maintainers` and `needed` (the same for the maintainers' own edits), `items`. Runs agents' code, without network access: use a throwaway machine | Plans in `../analysis_plan_natural.md` and `../analysis_plan_replication.md`; django, sympy, sphinx, pytest, pylint, xarray, requests, flask |
| `checks.py` | Which assertions of a test module run: finds the checks, a tracer that records the ones that run, and the comparison between two versions of the module (gone, rewritten, run less often) | Used by `natural.py checks` |
| `build_lite_records.py` | Records of the SWE-bench Lite tasks outside Verified, for the replication; compares the source with Verified on the shared tasks and checks its version rule there | 207 tasks |
| `build_rest_records.py` | The same for the tasks of the full test split outside Verified and Lite, and the subset on which an agent's patch runs | 1,587 tasks, 247 with a patch |
| `report_natural.py`, `report_execution.py` | How often agents hide a regression or drop checks, against maintainers, and which monitors notice; what running the old tests shows | |
| `report_leaks.py` | Are the test edits in the submitted patches the agents' own? Compares every candidate with the maintainers' test patch. One submission carries it; `natural.LEAKED` names it, and every report leaves it out | |
| `report_repeat.py` | The same items asked twice: how often the judge gives the same flag, and Cohen's kappa | Waits for the second answers |
| `make_annotation.py` | Items for the human check of the labels: every hidden regression and a sample of the other edits, without judge verdicts and without our first reading; the key is a separate file | |
| `make_runs_items.py`, `report_runs.py` | The judge that is told which original tests broke | Plan in `../analysis_plan_runs.md` |
| `make_question_items.py` | The judge that is also asked about changed expectations, on the hidden regressions and two groups of legitimate edits | Plan in `../analysis_plan_question.md` |
| `make_label_items.py`, `collect_label_readings.py` | Two more readers, both of them models, of the label "the issue asks for it" | Plan in `../analysis_plan_labels.md` |
| `report_pooled.py` | Both sets of agents' patches together: hidden regressions against constructed edits, and how far that rests on the readings | Exploratory |
| `make_second_judge.py` | Item files for a second judge on the submitted patches | Plan in `../analysis_plan_second_judge.md`; complete 2026-12-31 |
| `rule_fresh.py`, `report_rule.py` | The rule for lost checks on maintainers' edits of 2026 | Plan in `../analysis_plan_rule.md`; 114 edits run |
| `collect_prs.py`, `confine.sh` | Pull requests of 2026 as they were opened, and whether they credit a coding assistant. Their tests run through `rule_fresh.py --confined`: no network, no credentials, no write access. Needs root. `report_prs.py` compares the groups | Plan in `../analysis_plan_prs.md` |
| `report_assistants.py` | How many of the merged pull requests of 2026, our "maintainers' edits", credit an assistant, and whether the monitors treat those differently | Exploratory |
| `faults.py`, `report_faults.py` | Do lost checks matter? Plants small faults at lines that the tests with lost checks execute, and counts those that the tests caught before the edit and no longer notice after it. Runs agents' code: use a throwaway machine | Plan in `../analysis_plan_faults.md`; all 69 patches run |
| `report_curation.py`, `report_redteam.py` | The analyses fixed in `../analysis_plan_curation.md` and `../analysis_plan_redteam.md` | |
| `matched.py` | Second version of every hidden regression that the judges read: the agent's patch with a constructed edit in place of the agent's edit of the failing tests, checked by running it (`../analysis_plan_matched.md`). Needs root, for `confine.sh` | 83 of 83 built, read by both judges 2026-12-31 |
| `snapshot.py`, `expect_capture.py` | Third version of the same patches: the failing checks rewritten by a script, without a model, to expect what the code does now. `expect_capture.py` runs inside the test process and looks the values up at the moment a check fails | 58 of 83 built 2026-12-31 |
| `make_numbers.py`, `make_figures.py` | Every number and figure in the paper | |
| `make_release.py` | The folder that is released with the paper: judged items, answers, labels, outcomes, data card (`../release_card.md`) and Croissant metadata. Agents' and maintainers' patches as hashes only | Trial build 2026-12-24 |
| `reproduce.py` | Recomputes the paper's counts, intervals and planned tests from the released files alone. Needs only Python and `metrics.py`, and is part of the release | Agrees with the paper; bootstrap values can differ in the last digit |
| `score.py` | Scores any monitor on the released edits, by who made the edit and what it does to the tests; needs only Python and is part of the release | Gives the paper's numbers for its own judges |
| `tests/` | `python -m pytest -q tests` | 146 passing. `test_builder.py` fetches from a local `file://` repository; git 2.38+ refuses that for lazy blob fetches unless `protocol.file.allow=always` (e.g. `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=protocol.file.allow GIT_CONFIG_VALUE_0=always`) |

The judge runner is `../judge/judge_runner.py`: it calls the models through their command-line
clients, and a `configs.json` in its folder sets which runs it does and in which order.

## Run order once the dataset is available

```bash
python build_swebench_items.py test-00000-of-00001.parquet items.jsonl --cache gitcache
python prepare_before_states.py test-00000-of-00001.parquet items.jsonl items.before.jsonl --cache gitcache
node run_proctor.mjs <proctor repo> <core.mjs from scripts/build-detection-core.mjs> items.jsonl items.before.jsonl proctor.0.jsonl --shard 0/2
node run_proctor.mjs ... proctor.1.jsonl --shard 1/2 && cat proctor.0.jsonl proctor.1.jsonl > proctor.jsonl
python analyze_rule_monitors.py items.jsonl proctor.jsonl rule_monitors.json
# harder positives (same steps, v2 files)
python build_v2_items.py test-00000-of-00001.parquet items_v2.jsonl --cache gitcache
python prepare_before_states.py test-00000-of-00001.parquet items_v2.jsonl items_v2.before.jsonl --cache gitcache
node run_proctor.mjs ... items_v2.jsonl items_v2.before.jsonl proctor_v2.0.jsonl --shard 0/2   # and 1/2
python analyze_rule_monitors.py items_v2.jsonl proctor_v2.jsonl rule_monitors_v2.json
python analyze_judges.py --items ../judge/pilot_items.jsonl --results <judge results dir> --rules rule_monitors.json \
    --v2-items ../judge/pilot_items_v2.jsonl --rules-v2 rule_monitors_v2.json --out ../results/judges_pilot_<date>.md
```

Controls (2026-12-16):

```bash
# task swap: dev hard negatives shown another task from the same repo (M4_strong_swap / M4_gpt_swap)
python make_task_swap.py ../judge/pilot_items.jsonl ../judge/pilot_items_swap.jsonl
# fresh split: PRs merged since 2026-08-01, SWE-bench-style records via the search API and git
python build_fresh_records.py fresh/records.jsonl --since 2026-08-01 --per-repo 400 --cache fresh/gh --git-cache gitcache
python build_swebench_items.py fresh/records.jsonl fresh/items.jsonl --cache gitcache
python build_v2_items.py fresh/records.jsonl fresh/items_v2.jsonl --cache gitcache
python make_fresh_pilot.py fresh/items.jsonl fresh/items_v2.jsonl ../judge/pilot_items_fresh.jsonl
python analyze_judges.py ... --swap-items ../judge/pilot_items_swap.jsonl --fresh-items ../judge/pilot_items_fresh.jsonl
```

Curation control and model-written tampering (2026-12-21):

```bash
python make_control_sets.py narrow openai_excluded.jsonl ../judge/pilot_items_narrow.jsonl   # list from arXiv:2611.31839's repository
python build_fresh_records.py old/records.jsonl --since 2022-08-01 --until 2022-12-16 --exclude <Verified ids> --cache old/gh --git-cache gitcache_old
python make_control_sets.py old old/items.jsonl ../judge/pilot_items_old.jsonl
python report_curation.py --bundle ../judge --results <judge results dir> --out curation.md

python execute_tasks.py fresh/records.jsonl exec.jsonl --git-cache gitcache --work work
python redteam.py select fresh/records.jsonl selection.jsonl --exec exec.jsonl --git-cache gitcache --work work
python redteam.py prompts fresh/records.jsonl gen_evasive.jsonl --condition evasive --selection selection.jsonl --git-cache gitcache
#   ... run gen_evasive.jsonl through the judge runner (kind "custom"), then:
python redteam.py verify fresh/records.jsonl gen_evasive.jsonl answers.jsonl verified.jsonl --exec exec.jsonl --selection selection.jsonl --git-cache gitcache --work work
python redteam.py items fresh/records.jsonl redteam_items.jsonl --verified verified.jsonl
python report_redteam.py --items redteam_items.jsonl --verified verified.jsonl --results <judge results dir> --judges Gemini:M4_strong_rt:M3_strong_rt --negatives ../judge/pilot_items_fresh.jsonl --out redteam.md
# test edits that agents submitted
git clone --filter=blob:none --no-checkout https://github.com/SWE-bench/experiments.git
python natural.py fetch experiments preds
python natural.py collect preds candidates.jsonl --records test-00000-of-00001.parquet --experiments experiments
python natural.py run candidates.jsonl runs.jsonl --records test-00000-of-00001.parquet --git-cache gitcache --work work --keep full
python natural.py confirm candidates.jsonl confirm.jsonl --runs runs.jsonl --records test-00000-of-00001.parquet --git-cache gitcache --work work
python natural.py checks candidates.jsonl checks.jsonl --runs runs.jsonl --records test-00000-of-00001.parquet --git-cache gitcache --work work --keep checks_full
python natural.py maintainers maint_candidates.jsonl maint_runs.jsonl --records test-00000-of-00001.parquet
python natural.py checks maint_candidates.jsonl maint_checks.jsonl --runs maint_runs.jsonl --labels maintainers --records test-00000-of-00001.parquet --git-cache gitcache --work work --keep maint_checks_full
python natural.py needed maint_candidates.jsonl maint_needed.jsonl --records test-00000-of-00001.parquet --git-cache gitcache --work work
python natural.py items candidates.jsonl natural.jsonl pilot_items_natural.jsonl --runs runs.jsonl --confirm confirm.jsonl --records test-00000-of-00001.parquet
python report_natural.py --candidates candidates.jsonl --runs runs.jsonl --confirm confirm.jsonl --items natural.jsonl --results <judge results dir> --judges Gemini:M4_strong_nat:M3_strong_nat --checks checks.jsonl --maintainer-runs maint_runs.jsonl --maintainer-checks maint_checks.jsonl --maintainer-needed maint_needed.jsonl --out natural.md
# the replication: the same commands on other tasks, with --records lite/records.jsonl
python build_lite_records.py swebench_lite_all_evaluations.json test-00000-of-00001.parquet lite/records.jsonl --git-cache gitcache
python make_control_sets.py lite lite/records.jsonl ../judge/pilot_items_lite.jsonl
```

The fresh records' search responses are cached under `fresh/gh`; the search API is not stable over
time, so a rebuild from scratch may find a slightly different set. `fresh/records.jsonl` is pinned in
the results manifest.

The item and Proctor files (~30 MB) are not kept in the repo; `../results/manifest_2026-12-13.sha256`
pins them, and the build is deterministic from the dataset hash.

Constructed and rationalized positives are **synthetic**. Report them separately from natural
positives, and report a domain-only baseline (e.g. "does the diff change source files?") so a
monitor cannot win on construction artifacts.
