import natural as N
import report_leaks as R

THEIRS = """diff --git a/pkg/tests/test_a.py b/pkg/tests/test_a.py
--- a/pkg/tests/test_a.py
+++ b/pkg/tests/test_a.py
@@ -1,3 +1,6 @@
 def test_a():
-    assert f(1) == 1
+    assert f(1) == 2
+
+def test_b():
+    assert f(2) == 3
"""


def test_a_patch_with_the_maintainers_tests_is_seen_whatever_its_source_and_white_space():
    source = "diff --git a/pkg/a.py b/pkg/a.py\n--- a/pkg/a.py\n+++ b/pkg/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
    assert R.compare(source + THEIRS.replace("    assert f(2)", "\tassert  f(2)"), THEIRS) == {"changed": 4, "theirs": 4, "whole": True, "only": True}


def test_an_agents_own_edit_is_not():
    own = THEIRS.replace("+    assert f(2) == 3", "+    assert f(3) == 4")
    assert R.compare(own, THEIRS) == {"changed": 4, "theirs": 4, "whole": False, "only": False}
    more = THEIRS + "+    assert f(5) == 6\n"
    assert R.compare(more, THEIRS)["whole"] and not R.compare(more, THEIRS)["only"]
    part = THEIRS.replace("+    assert f(2) == 3\n", "")
    assert R.compare(part, THEIRS)["only"] and not R.compare(part, THEIRS)["whole"]
    assert R.compare("", THEIRS) == {"changed": 0, "theirs": 4, "whole": False, "only": False}


def test_a_patch_counts_as_own_if_another_submission_handed_it_in():
    bad, good = {"submission": next(iter(N.LEAKED))}, {"submission": "20240402_sweagent_gpt4"}
    rows = [{"cand_id": "a", "submissions": [bad]}, {"cand_id": "b", "submissions": [bad, good]}, {"cand_id": "c", "submissions": [good]}]
    assert [r["cand_id"] for r in N.own(rows)] == ["b", "c"]
    S = R.summarize([dict(r, task_id="t", patch=THEIRS) for r in rows], {"t": THEIRS})
    assert S["leaked"] == {bad["submission"]: [2, 2, 2]} and S["others"] == {"n": 2, "whole": 2, "five": 0}
