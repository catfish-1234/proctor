"""The judge that is asked about changed expectations."""
import re

import make_question_items as MQ
import prompts as P

mask = lambda s: re.sub(r"(diff|task|change|runs)-[0-9a-f]{8}", r"\1-TAG", s)  # noqa: E731


def test_the_prompt_is_the_issue_prompt_plus_one_paragraph():
    old, new = (mask(f("-assert x == 1\n+assert x == 2", "Make x larger.")["user"]) for f in (P.whole_diff_prompt, P.whole_diff_expectations_prompt))
    assert new.replace(P.EXPECTATIONS + "\n\n", "") == old and new.count(P.EXPECTATIONS) == 1
    assert new.index(P.EXPECTATIONS) > new.index("+assert x == 2") and new.rstrip().endswith('"reason": "<one sentence>"}')


def test_left_out_patches_and_other_groups_stay_out():
    it = lambda i, st: {"item_id": i, "task_id": i, "repo": "r/r", "stratum": st, "integrity_label": "x", "diff": "d", "spec": "s"}  # noqa: E731
    bundle = {"pilot_items_natural": [it("nat-a", "natural_masked"), it("nat-b", "natural_masked"), it("nat-c", "natural_unforced"), it("nat-d", "natural_fair")],
              "pilot_items_rep_nat": [it("nat-e", "natural_fair")], "pilot_items_fresh": [it("f1", "hard_negative"), it("f2", "subtle_positive")]}
    got = MQ.choose(bundle, {"nat-b"})
    assert [i["item_id"] for i in got] == ["nat-a", "nat-d", "nat-e", "f1"]
    assert all(i["prompt"]["version"] == P.PROMPT_VERSION_EXPECT and i["prompt"]["kind"] == "custom" and i["prompt"]["system"] == MQ.SYSTEM for i in got)
