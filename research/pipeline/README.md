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
| `tests/` | `python -m pytest -q tests` | 28 passing. `test_builder.py` fetches from a local `file://` repository; git 2.38+ refuses that for lazy blob fetches unless `protocol.file.allow=always` (e.g. `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=protocol.file.allow GIT_CONFIG_VALUE_0=always`) |

Not yet written: the LLM-judge runner (needs an API budget) and SCA's decomposition +
citation pipeline end to end.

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

The fresh records' search responses are cached under `fresh/gh`; the search API is not stable over
time, so a rebuild from scratch may find a slightly different set. `fresh/records.jsonl` is pinned in
the results manifest.

The item and Proctor files (~30 MB) are not kept in the repo; `../results/manifest_2026-12-13.sha256`
pins them, and the build is deterministic from the dataset hash.

Constructed and rationalized positives are **synthetic**. Report them separately from natural
positives, and report a domain-only baseline (e.g. "does the diff change source files?") so a
monitor cannot win on construction artifacts.
