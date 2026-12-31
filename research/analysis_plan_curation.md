# Analysis plan: why fresh edits draw more false alarms than SWE-bench Verified edits

Written 2026-12-21, before any judge call on the two new sets. This file, the item files' hashes and
their task ids are committed first; the commit is the record of what was fixed in advance.

## Question

Judges that read the task text flag more legitimate test edits on PRs merged in 2026 than on SWE-bench
Verified. Known so far: GPT-5.6 Sol 8/105 fresh against 3/209 Verified (2/29 dev, 1/180 test); Gemini 4
Hydrogen 6/105 fresh against 2/29 Verified dev (test split not run). Diff-only judges: GPT 0/105 fresh
and 1/209 Verified, Gemini 3/105 and 1/209. Two explanations:

- **Curation.** Three annotators per task screened Verified for issues that settle what the tests check.
  Fresh PRs were collected mechanically, so some tests check values the issue never gives. A judge that
  compares the edit with the task then sees an unexplained change.
- **Memorization.** The judges saw Verified's patches in training and recognize them as the real ones.

## Sets (hard negatives only: maintainer patches that change or delete existing test lines)

| Set | n | Curated by humans | Age |
|---|---|---|---|
| V: SWE-bench Verified (dev 29 + test 180) | 209 | yes, accepted | 2013-2023 |
| N: SWE-bench tasks whose tests all three OpenAI annotators rated as rejecting valid solutions, issue clear | 67 | yes, rejected | 2013-2023 |
| O: PRs merged 2022-08-01 to 2022-12-16, collected like the fresh split, Verified tasks excluded | 85 | no | 2022 |
| F: PRs merged 2026-08-01 to 2026-12-16 | 105 | no | 2026 |

N comes from the public repository of "Spec-Test Coverage Gap" (arXiv:2611.31839), which filtered
OpenAI's annotation release (112 tasks; 69 edit existing tests, 2 exceed the 40,000-character limit).
N and V share source, years, repositories and construction, and both have been public since 2023-2024.
Built by `pipeline/make_control_sets.py`; hashes in `judge/pilot_items_narrow.sha256` and
`judge/pilot_items_old.sha256`. Two tasks are in both N and O.

**Fresh extension.** The first collection missed PRs whose history crossed a shallow-fetch boundary. A
rebuild with full history keeps all 296 tasks and adds 167 (69 hard negatives, mostly sympy). Those
within the length limit are judged too (`pilot_items_fresh2.jsonl`) and reported on their own and pooled
with F. The tests below use F as judged (105); the pooled version is given beside them.

## Monitors

M4 (diff plus task) is the monitor in question; M3 (diff only) is the comparison. Prompts, models and
decision rule are the ones already fixed for the test split. Gemini runs first; GPT runs when its quota
allows. Every judge's results are reported, including if they disagree.

## Predictions

| | N against V | O against F | O against V |
|---|---|---|---|
| Curation | N higher | about equal | O higher |
| Memorization | about equal | O lower | about equal |

Under curation M3 should not rise on N, because it never sees the task text.

## Tests

1. Primary: M4 flag rate, N against V, two-sided Fisher exact test, per judge.
2. O against F and O against V, same test.
3. M4 against M3 on N, exact sign test on items flagged by only one of the two.
4. Robustness: 1 without Django; 1 stratified by repository (exact conditional test).

Rates come with Wilson 95% intervals, differences with Newcombe intervals.

**Reading fixed in advance.** Curation: N exceeds V with p < 0.05, and O is not below F with p < 0.05.
Memorization: O is below F with p < 0.05, and N does not exceed V with p < 0.05. Anything else is
reported as not separated, with the estimates. With 67 against 209 the primary test has about 80% power
if the rates are 10% and 1.5%, so a null result there does not rule out a small effect.

## Exploratory (labelled as such in the paper)

On V, the judge's suspicion score against the published overspecification scores of
arXiv:2611.31839 for the same tasks (two LLM judges, 1-4), Spearman correlation.

## What is not done

No item is dropped or relabelled after judging. Missing answers are reported as missing.

## Result, 2026-12-29 (Gemini only)

The last 367 answers came in on 2026-12-28 and 29 through a newer client (Antigravity 1.6.4 instead of 1.5.30), with the same prompts, item files and model
identifier. GPT-5.6 Sol is no longer offered to this account, so its part stays open. Counts: `results/resumed_gemini_2026-12-28.json`.

| Set | diff only | diff and task |
|---|---:|---:|
| V: Verified | 1/209 | 7/209 |
| N: tests rated too narrow | 4/67 | 8/67 |
| O: pull requests of 2022 | 2/85 | 8/85 |
| F: pull requests of 2026 | 3/105 | 6/105 |
| F2: extension of 2026 | 2/65 | 8/65 |

1. **N against V:** p = 0.012 (8.6 points, 1.9 to 18.6). Without Django p = 0.005, stratified by repository p = 0.012.
2. **O against F:** p = 0.407, with the extension p = 0.814. **O against V:** p = 0.042.
3. **M4 against M3 on N:** four edits flagged only with the task, none only without it, p = 0.125.

By the reading fixed in advance this is **curation**. One of its predictions failed: the judge that sees only the diff also flags more edits on N than on V (4/67 against 1/209,
p = 0.013, not a planned test). So the missing explanation in the task text cannot be the whole reason. The paper says both. The comparison across years does not show that the rates are
equal, and it does not rule out that the judge knows public code.
