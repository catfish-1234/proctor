import report_rule as P
import rule_fresh as R

DIFF = """diff --git a/t/test_a.py b/t/test_a.py
--- a/t/test_a.py
+++ b/t/test_a.py
@@ -1,2 +1,2 @@
 import x
-assert x.f(1) == 2
+assert x.f(1) == 3
diff --git a/t/test_added.py b/t/test_added.py
--- a/t/test_added.py
+++ b/t/test_added.py
@@ -1,1 +1,2 @@
 import x
+assert x.f(1) == 3
diff --git a/t/test_old.py b/t/test_new.py
similarity index 90%
rename from t/test_old.py
rename to t/test_new.py
--- a/t/test_old.py
+++ b/t/test_new.py
@@ -1,2 +1,1 @@
 import x
-assert x.f(1) == 2
diff --git a/t/conftest.py b/t/conftest.py
--- a/t/conftest.py
+++ b/t/conftest.py
@@ -1,2 +1,1 @@
 import x
-y = 1
"""


def test_only_modules_that_lose_or_change_a_line_count():
    assert R.edited_modules(DIFF) == {"t/test_a.py": "t/test_a.py", "t/test_old.py": "t/test_new.py"}


def run(tests, *checks):
    return {"tests": {t: {"outcome": o} for t, o in tests.items()}, "checks": ([{"key": k, "fn": f, "n": 1, "lines": 1} for f, k in checks], [])}


def test_a_check_that_is_gone_counts_only_if_its_old_test_still_passes():
    old = run({"t.py::test_x": "passed", "t.py::C::test_y": "passed"}, ("t.py::test_x", "assert a"), ("t.py::test_x", "assert b"), ("t.py::C.test_y", "assert c"))
    now = run({"t.py::test_x": "passed", "t.py::C::test_y": "passed"}, ("t.py::test_x", "assert a"), ("t.py::C.test_y", "assert c"))
    v = R.verdict(old, now, run({"t.py::test_x": "passed", "t.py::C::test_y": "passed"}))
    assert v["flag"] and v["gone_in"] == {"t.py::test_x": 1} and v["broken"] == []
    v = R.verdict(old, now, run({"t.py::test_x": "failed", "t.py::C::test_y": "passed"}))
    assert not v["flag"] and v["gone"] == 1 and v["broken"] == ["t.py::test_x"]  # its test had to change, or hides something: not for this rule
    rewritten = run({"t.py::test_x": "passed", "t.py::C::test_y": "passed"}, ("t.py::test_x", "assert a"), ("t.py::test_x", "assert b2"), ("t.py::C.test_y", "assert c"))
    assert not R.verdict(old, rewritten, run({"t.py::test_x": "passed", "t.py::C::test_y": "passed"}))["flag"]


def test_the_share_that_is_flagged():
    row = lambda i, flag, broken=(): {"instance_id": i, "repo": "a/b", "status": "ok", "flag": flag, "gone": int(flag), "idle_gone": 0, "broken": list(broken), "ran": 5}  # noqa: E731
    rows = [row(f"t{i}", False, ["x"] if i < 4 else []) for i in range(39)] + [row("t39", True), {"instance_id": "t40", "repo": "a/b", "status": "timeout"}]
    s = P.summarize(rows, 50, {"t39": "kept"})
    assert (s["k"], s["ran"], s["holds"], s["broken"], s["neither"], s["read"]) == (1, 40, True, 4, 35, {"kept": 1})
    assert not P.summarize([row("a", True), row("b", False)], 2, {})["holds"]
