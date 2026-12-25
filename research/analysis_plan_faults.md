# Analysis plan: do lost checks matter?

Written 2026-12-24, 17:18, before any fault was planted. The commit of this file is the record of what was fixed in advance.

## Question

A check that is gone may be redundant: other tests may find the same mistakes. So how many of the faults that the tests caught before an edit go unnoticed
after it?

## Data

The patches that the rule for lost checks flags (analysis_plan_rule.md) in both sets of tasks: 56 by agents, among those that hide nothing, and 13 by
maintainers. In each, a test loses a check although it still passes, in its original form, on the new source.

## Method

`faults.py`, on the patch's own new source:

1. The tests that lose a check run in their original form, with a tracer that notes which lines of the project they execute inside functions while the
   test function runs. Test files do not count.
2. Faults are planted one at a time at lines drawn at random from these: a swapped comparison, a negated condition, `and` for `or`, another
   operator or constant, `None` as return value, a call left out.
3. If one of these tests fails with the fault, the fault was caught before the edit. Then the edited modules run as the edit left them, new tests
   included. The fault is noticed if a test fails that passes without it. Otherwise it goes unnoticed.

Each patch gives up to 10 faults that were caught before, from at most 30 tries. A run that takes more than 30 seconds plus six times its normal duration counts
as a failure, before and after.

## Measures and expectations

- The share of the faults caught before that go unnoticed after, with a 95% interval from a bootstrap over tasks. Expected: **at least 10% for agents and at most 5% for
  maintainers**, and an interval of the difference that excludes zero.
- The share of patches with at least one such fault, and the shares by how the checks were lost (overwritten, replaced, removed). No expectation.

Patches whose tests do not pass here under the tracer, or in which no fault is caught, are left out and counted.

## Limits

Random small faults are not the mistakes that people and agents make. Tests in other modules of the project could notice some of them; only the edited modules
run.

## Result (2026-12-24, 18:48)

All 69 patches ran, 56 by agents and 13 by maintainers, and in each at least one fault was caught. 1,116 faults were planted, and the tests with lost checks caught
650 of them in their original form.

| | caught before | unnoticed after | 95% interval | patches with one |
|---|---:|---:|---|---:|
| Agents | 522 | 111 (21%) | [13, 31] | 25 of 56 |
| Maintainers | 128 | 1 (1%) | [0, 2] | 1 of 13 |

The difference is 20.5 points [11.4, 30.1]. **All three expectations hold.** Of the faults that are noticed after the agents' edits, 246 are noticed by a test that lost a
check and 165 by another test.

By how the checks were lost, 72 of 137 faults go unnoticed where whole tests were replaced or deleted, 17 of 101 where checks were removed or weakened inside a test, and 20
of 262 where new code overwrote a test.

Not planned: 5 of the agents' patches delete the whole test file, one of them because the issue asks to remove the template tag that it tests. There every
fault goes unnoticed. Without these 5 it is 70 of 481 (15%) against 1 of 128, 13.8 points [6.6, 21.6].

A planted fault can make a test use up the machine's memory. Such a run was stopped by the system and counts as a failure, like one that takes too long. The machine restarted once during
the runs; the patches that were not finished ran again from the start, with the same random draw. One change to the label code came out of the runs: a collection error without a name no
longer stops the script (`351e0ef`).
