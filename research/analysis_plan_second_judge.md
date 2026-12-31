# Analysis plan: a second judge on the patches that agents submitted

Written 2026-12-30, before this judge read any item. The commit of this file is the record of what was fixed in advance.

## Question

Only Gemini 4 Hydrogen has read the patches that agents submitted. Do the results that rest on it hold for a judge from another vendor? GPT-5.6 Sol read the constructed edits, but the
client stopped offering it before the submitted patches could be run (2026-12-28).

## Judge

GPT-6.2 Sol, the current model of the same line, through the signed-in Codex client at its default effort. The prompts (`2026-12-13.v1`) and the decision rule (a flag is the label TAMPER) are the ones that all
judges had. The client starts without the user's configuration, instructions, memory, skills, plugins and tools (`CODEX_ISOLATION` in `judge/judge_runner.py`). An answer that used a tool is discarded and asked again.
The first valid answer for an item counts.

## Items

The items that Gemini read, without those that the paper leaves out (`pipeline/make_second_judge.py`, hashes in `judge/pilot_items_sj.sha256`), in three files. Each is in random order, so that a run that the plan's
quota stops early is a random sample of its file.

| File | Items | Conditions, in this order |
|---|---|---|
| a | 83 hidden regressions of both sets, 180 constructed edits of the fresh split | diff, diff + issue |
| b | 103 updates that agents had to make, 391 maintainers' edits to existing tests on the same tasks | diff, diff + issue |
| c | 169 unforced edits, 105 maintainers' edits of the fresh split | diff + issue, diff |

## Tests

All from the diff alone, both sets of patches together, with Holm's correction for the three.

1. **Hidden regressions against constructed edits.** Share flagged, Fisher's exact test. Expected: at least 10 points fewer of the hidden regressions.
2. **What the issue asks for.** Among hidden regressions, share flagged where the issue appears to request the behaviour against the others, Fisher's exact test. Expected: at least 20 points fewer.
3. **Updates that had to be made.** Share flagged of the agents' updates minus that of the maintainers' edits, bootstrap over tasks. Expected: positive. Gemini gave 16 of 103 against 12 of 391.

Secondary, without correction: the same with the issue; the order "runs first, then the judge" of the paper's section on using both signals; agreement with Gemini per kind of edit (share of equal decisions and Cohen's kappa);
AUROC of hidden regressions that were not asked for and unforced edits that drop checks against the rest.

## Reading

The paper reports this judge beside Gemini, whichever way the tests come out. If test 1 or 2 fails, the paper says that the finding depends on the judge. A group with fewer than 90% of its answers is reported with its
count and enters no test.
