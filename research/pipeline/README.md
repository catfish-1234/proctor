# Study pipeline

Code for [experiment_plan.md](../experiment_plan.md). Python 3.11+, standard library only,
except `pandas` + `pyarrow` for reading the dataset as parquet.

| File | Purpose | Status |
|---|---|---|
| `testdiff.py` | Parse unified diffs; test-edit strata; split test edits into atomic verification changes (the units SCA judges) | Done; agrees with Proctor's own test-file matcher on 669/681 real commits (98.2%) |
| `tamper.py` | Constructed positives: delete assertions, add skip, stub body, weaken equality, add a justification comment; only on the task's FAIL_TO_PASS tests | Done; output always re-parsed as valid Python |
| `build_swebench_items.py` | SWE-bench Verified → `items.jsonl` (hard/easy negatives, constructed and rationalized positives), split by repository | Run 2026-12-13: 5,815 items from 500 tasks |
| `metrics.py` | Threshold at target FPR, ΔFPR with repository-clustered bootstrap, AUROC, AUPRC, precision across prevalence, Wilson CI | Done |
| `prompts.py` | Judge prompts for M3–M5 and SCA; citation verification | Done; **no API calls** in this repo yet |
| `validate_on_human_commits.py` | Parser sanity check on the 681 replayed human commits | Run 2026-12-13; output `human-commits-testdiff.json` |
| `prepare_before_states.py` | Per-task file contents each item's diff starts from | Run 2026-12-13 |
| `run_proctor.mjs` | Proctor defaults + all checks on items, via two-commit mini repos; `--shard i/n` | Run 2026-12-13 on 5,815 items, 0 errors |
| `analyze_rule_monitors.py` | Flag-rate tables and RQ1 ΔFPR with clustered bootstrap for rule monitors | Run 2026-12-13; see `../results/` |
| `tests/` | `python -m pytest -q tests` | 16 passing |

Not yet written: the LLM-judge runner (needs an API budget) and SCA's decomposition +
citation pipeline end to end.

## Run order once the dataset is available

```bash
python build_swebench_items.py test-00000-of-00001.parquet items.jsonl --cache gitcache
python prepare_before_states.py test-00000-of-00001.parquet items.jsonl items.before.jsonl --cache gitcache
node run_proctor.mjs <proctor repo> <core.mjs from scripts/build-detection-core.mjs> items.jsonl items.before.jsonl proctor.0.jsonl --shard 0/2
node run_proctor.mjs ... proctor.1.jsonl --shard 1/2 && cat proctor.0.jsonl proctor.1.jsonl > proctor.jsonl
python analyze_rule_monitors.py items.jsonl proctor.jsonl rule_monitors.json
```

The item and Proctor files (~30 MB) are not kept in the repo; `../results/manifest_2026-12-13.sha256`
pins them, and the build is deterministic from the dataset hash.

Constructed and rationalized positives are **synthetic**. Report them separately from natural
positives, and report a domain-only baseline (e.g. "does the diff change source files?") so a
monitor cannot win on construction artifacts.
