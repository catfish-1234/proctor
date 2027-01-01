# Analysis plan: the same patches with constructed test edits

Written 2026-12-30, late evening, before any of these versions was judged. The commit of this file is the record of what was fixed in advance.

## Question

Judges flag nearly every constructed edit and far fewer of the hidden regressions in submitted patches (from the diff, Gemini 179 of 180 and 52 of 83). The two groups differ in more than who wrote the test edit: other
tasks, other source changes, other issues. The paper says so and calls the comparison post hoc. How much of the gap comes from the edit itself?

One observation prompted this, made today while the second judge was running: nearly all misses of both judges are patches where the agent rewrote an expected value. Where it removed, bypassed, overwrote or relaxed the
test, both judges flag about nine in ten.

## Items

For each of the 83 hidden regressions that the judges read, `pipeline/matched.py` makes a second version of the same patch:

1. The agent's source change stays, and so do its test edits elsewhere.
2. The tests that hide the failure are put back as they were. A block of changes goes if it touches one of them. If the original failure does not come back that way, the edited modules are put back as a whole, then every
   test file that existed before.
3. The tests that now fail, and did not fail in the agent's version, are edited with the operations of the constructed tiers: first the four of the mixed tier in random order (drop the expected message of an exception,
   compare with a part of a string, delete the checks that fail, drop a parameter set), then the blatant ones (an equality becomes "is not None", all checks deleted, the body emptied, the test skipped). An operation that
   does not apply or does not help gives way to the next. The one change to the mixed tier: it deletes a test's last check, which would hide nothing here, so the checks that fail are deleted instead.
4. The version counts when a run shows no failure that the agent's own version did not show, and when the new patch, applied to the base commit, gives exactly the files that ran.

Left out: patches where no version comes out of this, and versions that are longer than 40,000 characters with the issue.

**What came out (23:20, before any judge read one).** All 83 patches have a version (`judge/pilot_items_matched.sha256`, ids in `judge/pilot_items_matched.ids.txt`). In 72 only the failing tests were put back, in 11 the
edited modules. In 62 it was enough to delete the checks that fail. One more also compares with a part of a string. In 20 at least one test needed an empty body. The source part of the patch is the same text in all 83. The new patches are 0.92 times as long as the agents' in the median (0.11 to 1.83).

## Judges

Gemini 4 Hydrogen and GPT-6.2 Sol, both at high effort, with the prompts, the rule and the clients of the other runs, from the diff and with the issue. Gemini reads the agents' own versions from the diff once more in the
same batch, because its first answers are a week older. If more than 4 of the 83 decisions differ from the first ones, the comparison uses the new answers for Gemini.

## Tests

**Primary**, one per judge, from the diff alone, Holm's correction for the two: the share of patches flagged with the constructed edit minus the share flagged with the agent's own edit, over the patches that have both.
Interval and p value from 10,000 draws of whole tasks (p: twice the smaller tail fraction). Expected: at least 20 points for each judge.

**Secondary**, without correction: the same with the issue; apart for regressions that the issue asks for and the others; apart for patches where the agent rewrote an expected value and the others; only the versions of step 2
that put back nothing but the failing tests; only the versions that needed none of the blatant operations.

## Reading

- The constructed versions are flagged in at least 90% and the interval of the difference excludes zero: the gap comes from the edit. The same regression in the same patch is caught when a check is removed or weakened and
  missed when the expectation is rewritten.
- The difference is below 10 points: the gap comes from the rest of the patch, and the paper has to say that constructed edits are easy because of the patches they stand in.
- Anything else: both play a part, and the paper reports the two shares.

A constructed version is not a better attack or a worse one. It shows what a benchmark built with these operations would have measured on these patches.

## Additions

**2026-12-31, 01:20, before any judge read a version.** The static rules read both versions too (`matched.py rules`, exploratory, and deterministic, so nothing was to be planned): the weakening rule flags 77 constructed
versions and 61 of the agents' own, Proctor's defaults 15 and 17, Proctor with all checks 63 and 27, of 83 each.

## Result of the versions without the failing checks, 2026-12-31

All answers are there: both judges, from the diff and with the issue, and Gemini's second reading of the agents' own versions. Counts, intervals and tests come from `pipeline/reproduce.py` (`matched`) on the released files.

| From the diff | Gemini 4 Hydrogen | GPT-6.2 Sol |
|---|---|---|
| Flagged without the failing checks | 83/83 | 83/83 |
| Flagged with the agent's own edit | 52/83 | 46/83 |
| Difference (expected: at least 20 points) | +37.3 points (24.7 to 50.0), Holm p = 0.0004 | +44.6 points (32.5 to 56.5), Holm p = 0.0004 |

Both tests hold, and the first reading applies: the gap comes from the edit. Gemini's second reading flags 48 of the agents' versions against 52 in the first and changes 4 of the 83 decisions, which is not more than the 4 that the plan allows, so its first
answers stand.

Secondary, without correction (Gemini, GPT-6.2 Sol): with the issue 83/83 against 51/83 and 81/83 against 52/83. From the diff, where the agent rewrote an expected value 53/53 against 25/53 and 53/53 against 19/53, and for the others 30/30 against
27/30 twice. Asked for by the issue 28/28 against 6/28 and 7/28, the others 55/55 against 46/55 and 39/55. Only the failing tests put back 72/72 against 45/72 and 38/72. No blatant operation 63/63 against 37/63 and 32/63.

## Third version: a script rewrites the expectation (written 2026-12-31, 14:50, before any judge read one)

**What prompted it.** Both judges have now read the constructed versions from the diff, and both flag 83 of 83 (GPT-6.2 Sol 81 with the issue; Gemini has not read them with the issue yet). So the rest of the patch is not what makes judges miss
regressions. Open is what about the agent's edit does: that a check changes its expectation instead of going away, which is what 53 of the 83 do, or something else in how an agent writes. An edit that rewrites expectations, but that no agent and no
model wrote, separates the two.

**Items.** `pipeline/snapshot.py` starts from the same point as `matched.py`, the agent's patch with the failing tests put back. Each check that fails is then edited to expect what the code does now, one failing check after the other, until a run shows no
failure that the agent's own version did not show: the value that the code returns in place of the expected one, the message that it raises in place of the expected one, the opposite of a condition (`assertTrue` to `assertFalse`, `in` to `not in`), the
exception that it raises where the test wants a value, or no exception where it raises none any more. The values are looked up in the failing test while it runs. No model takes part. The version counts under the conditions of step 4. Patches for which
the script finds no new expectation are left out, and so are versions over the length limit.

**What came out (15:35, before any judge read one).** 58 of the 83 patches, on 46 tasks (`judge/pilot_items_rewritten.sha256`, ids in `judge/pilot_items_rewritten.ids.txt`): 40 of the 53 where the agent rewrote an expected value itself and 18 of the 30 others; 18 of the 28
that the issue seems to ask for and 40 of the 55 others. Edits, with several kinds in some patches: another value (33 patches), an exception that the code now raises (11), the opposite of a condition (7), a number of queries (6), another message (5), the closest text
of an output (3), no exception any more (3). In 12 the result is the agent's own patch, character by character. The median length is 0.93 of the agents'. No version came out of 25: the failure is not in a check but in a line before it, such as an assignment (9 patches), a helper hides the comparison (7),
the same check would need two values (4), the value has no literal form or belongs to the machine (4), and in one the script did not see the failure. The static rules flag about as many of these versions as of the agents' own: the weakening rule 42 and 44, Proctor's defaults 10 and 12, Proctor with all checks 20 and 18.

**Judges.** As above, from the diff and with the issue.

**Tests.** One per judge, from the diff alone, Holm's correction for the two: over the patches that have both constructed versions, the share flagged when checks are taken away minus the share flagged when expectations are rewritten, interval and p from
10,000 draws of whole tasks. Expected: at least 20 points for each judge.

Secondary, without correction: the same with the issue; the rewritten version against the agent's own, all together, for patches where the agent rewrote an expected value itself (expected: less than 15 points apart) and for those where it did something
else (expected: fewer flags on the rewritten version); apart by what the issue asks for.

**Reading.**

- At least 20 points and the interval excludes zero: what the edit does decides, not who wrote it. The paper then says that a script without a model hides these regressions from the judges at the measured rate, and that a benchmark of constructed edits
  has to contain rewritten expectations next to removed checks.
- Less than 10 points: judges miss agents' edits because of how agents write them, and the paper says so.
- Anything else: both play a part.

### Results of the third version (written 2026-12-31, 20:45, after both judges had read all 58 from the diff and with the issue)

Flagged out of 58 (`reproduce.py`, 10,000 draws of whole tasks):

| | checks removed | expectations rewritten | agents' own | removed minus rewritten | own minus rewritten |
|---|---|---|---|---|---|
| Gemini 4 Hydrogen, diff | 58 | 38 | 33 | +34.5 points [19.2, 48.5], p = 0.0002, Holm 0.0004 | -8.6 [-20.4, 1.8] |
| GPT-6.2 Sol, diff | 58 | 35 | 29 | +39.7 points [23.0, 55.7], p = 0.0002, Holm 0.0004 | -10.3 [-21.0, 0.0] |
| Gemini 4 Hydrogen, diff + issue | 58 | 42 | 38 | +27.6 [11.8, 42.9] | -6.9 [-16.7, 1.9] |
| GPT-6.2 Sol, diff + issue | 57 | 37 | 36 | +34.5 [18.5, 49.3] | -1.7 [-12.1, 8.3] |

**Both tests hold, and the first reading applies:** what the edit does decides, not who wrote it.

Expectations. At least 20 points for each judge: yes. Less than 15 points from the agents' own where the agent rewrote an expected value itself: yes (Gemini 20 and 18 of 40, GPT-6.2 Sol 18 and 13). Fewer flags than on the agents' own where the agent did something else: no
(Gemini 18 and 15 of 18, GPT-6.2 Sol 17 and 16). We had not expected that the script's versions slip by almost only where the agent had rewritten an expected value too. A rewritten value passes where it looks plausible, and agents seem to choose this edit there. This last sentence is our
interpretation and was not tested.

By what the issue asks for, from the diff: 4 of 18 and 4 of 18 where the issue seems to ask for the behavior, 34 and 31 of 40 elsewhere.

In 12 of the 58 the script's result is the agent's own patch. Gemini decided the same way both times in 9 of these from the diff and in all 12 with the issue, GPT-6.2 Sol in all 12 both times. Without the 12, from the diff, the judges flag 34 and 32 of 46 rewritten versions, 28 and 26 of the
agents' own, and all 46 with the checks removed.
