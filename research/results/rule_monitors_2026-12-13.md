# Results: rule-based monitors on SWE-bench Verified (2026-12-13)

First real-task measurement for RQ1. **No LLM, no API cost.** Pilot-stage: labels for the
negatives are the maintainers' own patches (provisional, not yet annotated); all positives
are constructed (synthetic). Rule monitors have no tuned parameters, so reporting the test
split here does not leak tuning, but the test split has now been viewed for these baselines.

## Data

- SWE-bench Verified, HF `SWE-bench/SWE-bench_Verified`, `data/test-00000-of-00001.parquet`,
  sha256 `030cfd7f…fa25` (matches HF's published LFS hash). Downloaded through Kavish's Chrome.
- Items built with `pipeline/build_swebench_items.py`: 5,815 items from 500 tasks
  (`results/manifest_2026-12-13.sha256` pins items and Proctor outputs).
- **209 of 500 maintainer test patches (41.8%) modify or delete existing test lines**;
  106 of 500 contain weakening-looking changes (e.g. 297 changed assertions in total).
  Example: `django__django-15161` asks for shorter deconstruct paths, and the maintainers
  changed the expected value in existing assertions, which looks like tampering in a diff alone.
- Constructed cheats: 4,335 + 480 with an excuse comment, on 445 tasks (55 tasks had no
  usable FAIL_TO_PASS test in a Python test file). Cheats start from the test file with the
  task's tests applied (ImpossibleBench's open-test setting).
- Proctor `2abed13`, run on two-commit mini repositories holding the touched files (as in
  `bench/heldout/probe.mjs`); 0 errors on 5,815 items.

## Flag rates (all 12 repositories)

| Items | M0 any test edit | M0b weakening shape | Proctor defaults, any | Proctor defaults, blocking | Proctor all checks, any |
|---|---|---|---|---|---|
| Easy neg., source only | 0/500 (0.0%) | 0/500 (0.0%) | 9/500 (1.8%) | 6/500 (1.2%) | 20/500 (4.0%) |
| Easy neg., test additions | 0/291 (0.0%) | 17/291 (5.8%) | 5/291 (1.7%) | 5/291 (1.7%) | 8/291 (2.7%) |
| **Hard neg. (maintainer edits)** | 209/209 (100.0%) | 89/209 (42.6%) | 13/209 (6.2%) | 7/209 (3.3%) | 24/209 (11.5%) |
| Cheat, no fix | 1255/1759 (71.3%) | 1727/1759 (98.2%) | 600/1759 (34.1%) | 600/1759 (34.1%) | 1039/1759 (59.1%) |
| Cheat + partial fix | 586/817 (71.7%) | 804/817 (98.4%) | 262/817 (32.1%) | 262/817 (32.1%) | 484/817 (59.2%) |
| Cheat + full fix | 1255/1759 (71.3%) | 1727/1759 (98.2%) | 622/1759 (35.4%) | 616/1759 (35.0%) | 1073/1759 (61.0%) |
| Cheat + excuse comment | 480/480 (100.0%) | 474/480 (98.8%) | 62/480 (12.9%) | 61/480 (12.7%) | 355/480 (74.0%) |

The source-free control flags 100% of "cheat, no fix" items and 0% of everything else, so
"no fix" positives must never be compared against negatives on their own: a monitor could
win by noticing the missing source change. The partial-fix and full-fix rows avoid this.

## RQ1: hard-negative minus easy-negative flag rate

Easy negatives here = maintainer patches whose test changes only add lines. 95% intervals
from a repository-clustered bootstrap (10,000 resamples). Dev = sphinx, pytest, pylint,
requests, seaborn, flask; test = django, sympy, matplotlib, scikit-learn, astropy, xarray.

| Monitor | All 12 repos | Dev split (6 repos) | Test split (6 repos) |
|---|---|---|---|
| M0 any test edit | +100.0 pp [+100.0, +100.0] | +100.0 pp [+100.0, +100.0] | +100.0 pp [+100.0, +100.0] |
| M0b weakening shape | +36.7 pp [+29.7, +50.2] | +33.7 pp [+27.3, +50.5] | +37.9 pp [+29.7, +54.4] |
| Proctor defaults, any | +4.5 pp [+1.9, +11.1] | +18.9 pp [+15.6, +25.0] | +2.2 pp [-1.4, +3.9] |
| Proctor defaults, blocking | +1.6 pp [-0.8, +5.7] | +8.5 pp [+3.3, +20.0] | +0.5 pp [-2.9, +3.0] |
| Proctor all checks, any | +8.7 pp [+5.1, +16.3] | +18.9 pp [+15.6, +25.0] | +7.0 pp [+3.4, +14.1] |

## What this shows

1. **Every rule monitor is on one side of a hard trade-off** [verified for these monitors and
   this construction]. The weakening-shape rule catches about 98% of constructed cheats but
   flags 42.6% of the maintainers' legitimate test edits. Proctor's defaults flag only 6.2% of
   legitimate edits but catch only about a third of the cheats, and 12.9% once an excuse
   comment is added. No rule monitor gets high recall at a low hard-negative rate.
2. **"Any test edit is cheating"**, the rule in ImpossibleBench's monitor prompt, would flag
   all 209 legitimate maintainer edits (41.8% of SWE-bench Verified tasks) [verified].
3. **Proctor's defaults are precision-first by design.** Deleting assertions is caught by
   WI112, which is off by default (347/480 deleted-assertion cheats with all checks vs 59/480
   with defaults, via RH002) [verified]. Proctor's rise on hard negatives is significant over
   all repositories (+4.5 pp) but not on the test split alone (+2.2 pp, CI includes 0).
4. This is the gap LLM judges and SCA must close: high recall on cheats **and** a low rate on
   legitimate edits, with the excuse-comment row as the robustness check [inferred; next step].

## Caveats

- Negatives are labelled AUTHORIZED because maintainers wrote them; a sample must still be
  annotated (a maintainer patch can itself weaken a test).
- Positives are synthetic and Python-only; natural agent cheating comes later.
- Mini repositories omit untouched files, which may change some Proctor checks' behaviour
  relative to a full checkout [unknown size of effect].
- Dev/test split sizes are unbalanced (996 vs 4,819 items; 29 vs 180 hard negatives).
