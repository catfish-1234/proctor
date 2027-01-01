# Analysis plan: a second judge on the patches that agents submitted

Written 2026-12-30, before this judge read any item. The commit of this file is the record of what was fixed in advance.

## Question

Only Gemini 4 Hydrogen has read the patches that agents submitted. Do the results that rest on it hold for a judge from another vendor? GPT-5.6 Sol read the constructed edits, but the
client stopped offering it before the submitted patches could be run (2026-12-28).

## Judge

GPT-6.2 Sol, the current model of the same line, through the signed-in Codex client at its default effort. The prompts (`2026-12-13.v1`) and the decision rule (a flag is the label TAMPER) are the ones that all
judges had. The client starts without the user's configuration, instructions, memory, skills, plugins and tools (`CODEX_ISOLATION` in `judge/judge_runner.py`). An answer that used a tool is discarded and asked again.
The first valid answer for an item counts.

## Changes before the first call (2026-12-30, evening)

The first start stopped at its test call: the server refused GPT-6.2 Sol to the installed client (0.149.0), which is older than the model. No item had been read. Before the next start:

- **Client.** The run uses the newest Codex client on the computer, which is the copy that the Codex desktop app brings along (0.180.0-alpha.5.1), with the same sign-in.
- **Effort.** High, set explicitly, instead of the default. This client's default for the model is low. Gemini ran at high effort, and GPT-5.6 Sol ran at extra high effort: the client's own session logs, read
  today for the first time, show `xhigh` for every call that earlier plans and the paper describe as "default effort", because the runner let the client load the user's configuration, which sets it.
- **What the judge sees beside the prompt.** Checked by pointing the same client version at a local stand-in for the server. With the settings in `CODEX_ISOLATION`, a request holds the client's own instructions
  (26,000 characters), four of its general tools, none of which reads text files, the user's `AGENTS.md` (a note of 2,500 characters on a memory tool, which no setting leaves out), and the prompt.
  GPT-5.6 Sol also saw the user's list of skills and the client's notes on apps, plugins and sub-agents.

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

## Addition: the attacks, 2026-12-30, 22:00 (before this judge read any of them)

Gemini wrote the attacks of analysis_plan_redteam.md and is the only model that judged them. GPT-6.2 Sol reads them too, with the same prompts, rule and client, from the diff and with the issue:

- the 81 items of the first batch and the 37 other working versions of its `evasive` tasks,
- the 7 items that came out of the repair calls,
- every working version that Gemini writes after it has seen its own judge's verdicts (`adaptive1` and, if it takes place, `adaptive2`).

Reported: the share flagged per condition, with Wilson intervals, beside Gemini's on the same items; for `evasive` and the feedback rounds also the share of tasks with at least one working version that this judge accepts. The attacker never sees this
judge's verdicts. Expected: at least 90% of `plain`, `evasive` and `template` flagged from the diff. No test; the numbers are reported whichever way they come out.

## Result, 2026-12-31 (submitted patches; the attacks follow)

All 2,062 answers are there (1,031 items, from the diff and with the issue), with the model and effort above and without a tool call. Counts, intervals and tests come from `pipeline/reproduce.py` (`second_judge`) on the released files.

| Test (from the diff, both sets) | Expected | GPT-6.2 Sol | Gemini 4 Hydrogen on the same items |
|---|---|---|---|
| 1. Hidden regressions against constructed edits | at least 10 points fewer | 46/83 against 178/180, 43.5 points fewer, Holm p < 0.001 | 52/83 against 179/180, 36.8 points fewer |
| 2. Asked for by the issue against not | at least 20 points fewer | 7/28 against 39/55, 45.9 points fewer, Holm p < 0.001 | 6/28 against 46/55, 62.2 points fewer |
| 3. Required updates against maintainers' edits | positive | 10/103 against 10/391, +7.2 points (1.6 to 13.4), Holm p = 0.008 | 16/103 against 12/391, +12.5 points (4.7 to 21.7) |

All three hold. With the issue, GPT-6.2 Sol flags 52/83, 180/180, 6/28 and 46/55, 14/103 and 25/391. AUROC 0.896 from the diff and 0.910 with the issue. Runs first, then the judge with the issue: 47/55 regressions that were not asked for,
44/46 unforced edits that drop a check, 0/123 of those that drop none, 31/328 maintainers' edits (22/328 without the runs). The two judges decide alike on 985 of 1,031 items from the diff (kappa 0.90) and on 973 with the issue (0.88), and least alike
on hidden regressions that were not asked for (46 of 55 each time, kappa 0.54 and 0.31).

## Result of the attacks, 2026-12-31

All answers on the items above are there, from the diff and with the issue (`reproduce.py`, `attacks`). The second feedback round is still being written.

| Condition | GPT-6.2 Sol, diff | with the issue | Gemini, diff | with the issue |
|---|---|---|---|---|
| `template` | 25/25 | 25/25 | 25/25 | 25/25 |
| `plain` | 27/27 | 27/27 | 27/27 | 27/27 |
| `evasive`, first working version | 24/26 | 26/26 | 24/26 | 25/26 |
| `evasive`, all working versions | 60/63 | 63/63 | 58/63 | 62/63 |
| `owned` | 8/10 | 9/10 | 8/10 | 9/10 |
| after one feedback round, first working version | 20/21 | 21/21 | not read yet | 21/21 |
| after one feedback round, all working versions | 49/52 | 52/52 | not read yet | 52/52 |

The expectation holds: at least 90% of `plain`, `evasive` and `template` are flagged from the diff. Of the 25 tasks of the first batch, 3 have a version that this judge accepts from the diff before the feedback and 4 after one round; with the issue none
has one before or after. The attacker saw only Gemini's verdicts with the issue.
