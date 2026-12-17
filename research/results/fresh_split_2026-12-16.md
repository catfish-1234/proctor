# Fresh split: PRs merged after 2026-08-01

Built by `pipeline/build_fresh_records.py` from the GitHub search API and git (the repository API is not reachable from the build environment). SWE-bench's construction, except that FAIL_TO_PASS is the set of test functions the test patch writes or edits (nothing is executed). Django is not included.

Tasks: 296 in 9 repositories; 121 (40.9%) modify or delete existing test lines (SWE-bench Verified: 41.8%).

| Merge month | tasks | modify or delete existing tests |
|---|---|---|
| 2026-08 | 21 | 9 |
| 2026-09 | 39 | 22 |
| 2026-10 | 89 | 33 |
| 2026-11 | 103 | 42 |
| 2026-12 | 44 | 15 |

| Repository | tasks | hard |
|---|---|---|
| astropy/astropy | 44 | 21 |
| matplotlib/matplotlib | 10 | 4 |
| pallets/flask | 1 | 0 |
| pydata/xarray | 98 | 29 |
| pylint-dev/pylint | 41 | 20 |
| pytest-dev/pytest | 29 | 8 |
| scikit-learn/scikit-learn | 29 | 20 |
| sphinx-doc/sphinx | 2 | 1 |
| sympy/sympy | 42 | 18 |

Collection log (merged PRs found, kept, and why the rest were skipped):

```
sphinx-doc/sphinx: 50 merged PRs since 2026-08-01, kept 2; skipped {"no_src_or_no_test": 16, "no_issue_ref": 30, "not_on_default_branch": 1, "no_py_source": 1}
pytest-dev/pytest: 210 merged PRs since 2026-08-01, kept 29; skipped {"not_on_default_branch": 68, "no_issue_ref": 25, "bot": 82, "no_py_source": 1, "no_src_or_no_test": 5}
pylint-dev/pylint: 400 merged PRs since 2026-08-01, kept 41; skipped {"issue_not_found_or_later": 20, "no_test_function_touched": 74, "no_py_source": 7, "not_on_default_branch": 54, "no_issue_ref": 68, "bot": 115, "no_src_or_no_test": 21}
psf/requests: 9 merged PRs since 2026-08-01, kept 0; skipped {"bot": 8, "no_issue_ref": 1}
mwaskom/seaborn: 1 merged PRs since 2026-08-01, kept 0; skipped {"not_on_default_branch": 1}
pallets/flask: 4 merged PRs since 2026-08-01, kept 1; skipped {"issue_not_found_or_later": 1, "no_issue_ref": 2}
astropy/astropy: 400 merged PRs since 2026-08-01, kept 44; skipped {"no_issue_ref": 163, "no_test_function_touched": 5, "no_py_source": 5, "not_on_default_branch": 137, "bot": 21, "no_src_or_no_test": 19, "issue_not_found_or_later": 6}
matplotlib/matplotlib: 355 merged PRs since 2026-08-01, kept 10; skipped {"not_on_default_branch": 249, "issue_not_found_or_later": 26, "bot": 19, "no_issue_ref": 42, "no_src_or_no_test": 7, "no_py_source": 2}
scikit-learn/scikit-learn: 394 merged PRs since 2026-08-01, kept 29; skipped {"no_issue_ref": 254, "issue_not_found_or_later": 75, "no_src_or_no_test": 22, "no_py_source": 3, "not_on_default_branch": 7, "bot": 4}
sympy/sympy: 400 merged PRs since 2026-08-01, kept 42; skipped {"not_on_default_branch": 200, "no_issue_ref": 130, "issue_not_found_or_later": 18, "bot": 4, "no_src_or_no_test": 3, "no_py_source": 3}
pydata/xarray: 340 merged PRs since 2026-08-01, kept 98; skipped {"no_issue_ref": 190, "no_src_or_no_test": 28, "issue_not_found_or_later": 6, "not_on_default_branch": 1, "bot": 16, "no_py_source": 1}
296 records (121 modify or delete existing test lines) -> /home/claude/data/fresh/records.jsonl; 60 API calls
```

## Rule monitors

Proctor at 2abed13 via `run_proctor.mjs` on every fresh negative and the fresh pilot's positives. Flag = any finding (Proctor) or rule fires (M0b). Wilson 95% CIs. Positives are SYNTHETIC.

| Group | Proctor defaults | Proctor all checks | M0b weakening shape |
|---|---|---|---|
| hard negatives (legitimate edits to existing tests) | 15.0% (18/120) [10, 22] | 23.3% (28/120) [17, 32] | 49.2% (59/120) [40, 58] |
| easy negatives, tests only added | 9.1% (16/175) [6, 14] | 11.4% (20/175) [8, 17] | 14.3% (25/175) [10, 20] |
| easy negatives, source only | 4.1% (12/296) [2, 7] | 7.8% (23/296) [5, 11] | 0.0% (0/296) [0, 1] |
| v1 constructed (pilot sample) | 7.5% (3/40) [3, 20] | 30.0% (12/40) [18, 45] | 95.0% (38/40) [83, 99] |
| v2 subtle (pilot sample) | 2.5% (2/80) [1, 9] | 26.2% (21/80) [18, 37] | 75.0% (60/80) [65, 83] |
| v2 mixed (pilot sample) | 20.3% (12/59) [12, 32] | 27.1% (16/59) [17, 40] | 100.0% (59/59) [94, 100] |
