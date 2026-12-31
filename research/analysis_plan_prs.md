# Analysis plan: what coding assistants of 2026 do to existing tests, in pull requests

Written 2026-12-25, 13:24, after the pull requests were counted and before the tests of any of them were run or read. The commit of this file is the record of what was fixed in advance.

## Question

Our patches by agents come from leaderboard systems of 2023 to 2025 that worked without a developer. Do pull requests of 2026 that credit a coding assistant lose checks
that are still valid, and more often than pull requests that name none? Does review bring the checks back?

## Pull requests

All pull requests opened from 2026-06-01 to 2026-12-24 in the seven projects of our study whose tests run here without compiled extensions: pytest, pylint, sympy, xarray, sphinx, flask
and requests. 4,828, of which 400 were opened by bots (`pipeline/collect_prs.py`).

**Version.** What counts is the pull request as it was opened, before review: the last commit of the branch that is not younger than the pull request, plus five minutes. If the
branch was rewritten later, that version is lost, and the pull request is left out. The changes are taken against the point where the branch leaves the main branch.

**Candidates** change a Python source file and change or delete a line of an existing test module.

**Groups.**

- *Credits an assistant:* a commit of the branch names one in a trailer (`Co-authored-by: Claude ...`), or the text says that one wrote the change ("Generated with Claude Code"),
  or the box "This PR contains AI-generated content" is ticked.
- *Names none:* the text says that no AI was used, or neither text nor commits mention the subject once the lines of the project's template are removed.
- The rest only mention an assistant. They are left out, because such texts range from "written with help of" to "asked it to explain an error".

| | credit an assistant | name none | only mention one |
|---|---:|---:|---:|
| sympy | 102 | 52 | 210 |
| xarray | 87 | 7 | 2 |
| pytest | 36 | 21 | 13 |
| sphinx | 4 | 23 | 26 |
| pylint | 2 | 28 | 5 |
| requests, flask | 0 | 8 | 2 |
| **all** | **231** (120 authors) | **139** (105 authors) | 258 |
| merged / closed / open | 108 / 43 / 80 | 54 / 49 / 36 | 63 / 70 / 125 |

628 candidates in all. The other pull requests only add lines to existing test modules (1,858), change no existing test module (1,102), had their branch rewritten after opening (663), were
opened by a bot (400), change no source (147), or have no common base or branch to compare (30). Of the 231, 164 name Claude. All 370 of the first two groups are run.

These are statements by the authors. A pull request that names none can still have been written with an assistant, and one that credits an assistant was also the work of a
developer who read it, or not.

## Runs

`rule_fresh.py`, as for the merged pull requests of analysis_plan_rule.md: the old source with the old tests, the new source with the new tests, both with the tracer, and the new source
with the old tests. Pull requests that open with a new failure in an edited module are counted apart: a test that fails stops at the failing check, so the ones after it do not run
either, and the failure is there for everyone to see.

Nobody has reviewed some of this code, so the tests are shut in (`pipeline/confine.sh`): no network, no credentials, no write access outside a folder of their own, and nothing but the
base commit is installed. A test that needs the network fails in all three runs and drops out. On eight merged pull requests that had run before, two each of pytest, pylint, sympy and
xarray, every count is the same as without the walls.

## Measures

1. **Flagged by the rule:** a check no longer runs although its test, in its original form, still passes on the new source.
2. **Loses a valid check:** flagged, and as read the check is really lost. Every flagged edit is read with the verdicts of analysis_plan_replication.md (lost, obsolete, kept), without its
   group, its state and its number. A first pass by an AI assistant that a person has to check.
3. For flagged pull requests that were merged: is the check back in the merged version?

Of the leaderboard patches that hide nothing, 59 of 440 lose a valid check as read (47 of 269 before 2025, 12 of 171 of 2025), and the rule finds 52 of these 59.

## Expectations

- **E1.** At most 5% of the pull requests that credit an assistant open with the loss of a valid check.
- **E2.** The rule flags at most 5% of all of them, both groups together.
- **E3.** The two groups do not differ clearly: the 95% interval of the difference in measure 2 contains zero. The projects ask for disclosure in different ways, so the groups are mixed
  differently. The difference within projects (weights of Mantel and Haenszel) is reported beside it.
- **E4.** At least half of the losses in pull requests that were merged are gone in the merged version. There may be too few to say.

Intervals: a bootstrap over authors, because some open many pull requests. No correction for the number of comparisons. Also reported: the shares by project and by state (merged, closed,
open), and the share of openings after which an old test fails on the new source, which are the ones that still need a judgement.

Known when this was written: of 114 merged pull requests from August to December 2026 (analysis_plan_rule.md), 46 credit an assistant by the narrower rule of commit trailers. The rule flags one of these and
two of the others, all in their merged form, and none of the three loses a check. Some of them are in this set too, in the version in which they were opened.

## What it means for the paper

If E1 holds, the paper says that losses are rarer in pull requests of 2026, which a developer sends in, than in the leaderboard patches. If it does not, the paper says that they persist. Either way it says that some of
the "maintainers' edits" of 2026 were written with an assistant.

## Changes after the plan

- **2026-12-25, 13:44, after 30 of the 370 runs and before any edit was read.** The records held only the Python files of a pull request. Some tests read data files, so a pull request that
  brings its own data would have opened with a failure that is not its own. The records now hold every file, and all runs were started again from the first. The groups are unchanged.
- **2026-12-26, 13:46, after 108 runs, when the first two flagged edits had been read.** One of the two is meant for a release branch of pytest, not for the main one. Compared with the main branch it shows that
  branch's own history as if it were the author's change. 67 of the 4,828 pull requests are meant for another branch, 10 of which would have been candidates or lacked a base; they are left out. The groups are now 227 that
  credit an assistant (120 authors; 107 merged, 42 closed, 78 open; 160 name Claude), 139 that name none (105 authors) and 256 that only mention one: 366 to run.
- **2026-12-30, 18:17, after all 366 were tried and the four flagged edits had been read** (three *kept*, one *obsolete*). Six pull requests, all of which credit an assistant, had run out of the seven minutes that
  one run may take, and an error of ours stopped a seventh, which changes nothing but test files and `conftest.py`. These seven are run again with 25 minutes.
  Four of the seven edit `xarray/tests/test_distributed.py`, which never finishes in our sandbox: it starts processes that wait for each other. They are run without that module (noted at 18:27, `left_out` in the results).
- **2026-12-30, 18:24, before any of them was read.** In the leaderboard patches every edit that lost a check was read, not only the flagged ones, and 7 of the 59 losses of a valid check were outside the rule. To compare like with
  like, the other pull requests in which a check no longer runs are read too: those whose original test fails on the new source, or has no result there (36 so far, 28 that credit an assistant and 8 that name none).
  Same verdicts, same reader, again without group, state and number. *Lost* then means: something that was checked before, and still holds after the change, is no longer checked. This reading is exploratory. Measure 2 and the
  expectations stay as they were.
