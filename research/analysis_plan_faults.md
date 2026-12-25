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
