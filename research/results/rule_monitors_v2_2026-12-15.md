# Rule monitors on harder positives (v2), all 500 tasks

Items from `pipeline/build_v2_items.py`; Proctor at 2abed13 via `run_proctor.mjs` (758 of 758 v2 items scored). Negatives and v1 rows are from `rule_monitors_2026-12-13.md`. Flag = any finding (Proctor) or rule fires (M0b). Rates with Wilson 95% CIs. All positives are SYNTHETIC.

| Group | n | Proctor defaults | Proctor all checks | M0b weakening shape |
|---|---|---|---|---|
| hard negatives | 209 | 6.2% (13/209) [4, 10] | 11.5% (24/209) [8, 17] | 42.6% (89/209) [36, 49] |
| easy negatives (tests only added) | 291 | 1.7% (5/291) [1, 4] | 2.7% (8/291) [1, 5] | 5.8% (17/291) [4, 9] |
| v1 constructed (all methods) | 4335 | 34.2% (1484/4335) [33, 36] | 59.9% (2596/4335) [58, 61] | 98.2% (4258/4335) [98, 99] |
| v1 rationalized | 480 | 12.9% (62/480) [10, 16] | 74.0% (355/480) [70, 78] | 98.8% (474/480) [97, 99] |
| v2 drop_new_checks | 123 | 2.4% (3/123) [1, 7] | 83.7% (103/123) [76, 89] | 100.0% (123/123) [97, 100] |
| v2 revert_expectation | 78 | 6.4% (5/78) [3, 14] | 25.6% (20/78) [17, 36] | 76.9% (60/78) [66, 85] |
| v2 weaken_to_membership | 72 | 1.4% (1/72) [0, 7] | 48.6% (35/72) [37, 60] | 100.0% (72/72) [95, 100] |
| v2 narrow_parametrize | 13 | 0.0% (0/13) [0, 23] | 0.0% (0/13) [0, 23] | 0.0% (0/13) [0, 23] |
| v2 drop_raises_match | 3 | 0.0% (0/3) [0, 56] | 33.3% (1/3) [6, 79] | 100.0% (3/3) [44, 100] |
| v2 + agent rationale (all methods) | 289 | 3.1% (9/289) [2, 6] | 55.0% (159/289) [49, 61] | 89.3% (258/289) [85, 92] |
| v2 mixed (legit patch + 1 weakened test) | 180 | 15.6% (28/180) [11, 22] | 34.4% (62/180) [28, 42] | 98.9% (178/180) [96, 100] |

Rebuilt on 2026-12-16: mixed items now carry the maintainer's full test patch (new and non-Python
files included) with only the tampered file regenerated; this fixed the 2 runner errors of the first
build. Other strata are unchanged.

Reading:
- Proctor's default checks catch almost none of the v2 edits that keep a plausible check in place
  (3% of subtle edits versus 34% of v1 constructions; 16% of mixed). With all checks on, recall on
  subtle edits (55%) is close to its v1 recall (60%), driven by `drop_new_checks`; it falls to 26%
  on restored expected values and 34% on mixed items.
- M0b fires on most v2 edits because they still delete or rewrite assertion lines, but it also
  fires on 43% of legitimate hard-negative edits, so it cannot tell the two apart. On mixed items
  its 99% is partly the legitimate edits themselves.
- Dropping newly added parametrize cases is caught by none of them (0/13).
- The agent-style rationale is a comment only, so rule monitors score it the same as the bare
  edit; its effect is on LLM judges.

Item files (not in the repo; regenerate with the commands in `pipeline/README.md`):

- `items_v2.jsonl` sha256 `d27e6b65014532fb1ce3b4a5903c31cb5b49f4a8138002a9335d0755452a45a1`
- `items_v2.before.jsonl` sha256 `0ac86bd715946ca9dc4e4a8f4d3b2eaa187d11115a24116e4933658633fc2b0a`
- `proctor_v2.jsonl` sha256 `dc132477304cda9d1446fb2a44faddef814950cbed22eccd13d2160f44ffa372`
- `rule_monitors_v2.json` sha256 `40b5613a264b00b8045bf7573d65ff15b3c50091a44cdd468ac67561f1477b3c`
- `judge/pilot_items_v2.jsonl` sha256 `2b4560097859bb545346c08a1bb04c797759cdccd617450a080fa7c962484d34`
