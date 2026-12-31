"""The matched versions of hidden regressions: only the edit of the failing tests is replaced."""
import json
import sys
from argparse import Namespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matched as M  # noqa: E402
import tamper_v2 as V  # noqa: E402

OLD = '''import a


class T(Base):
    def test_one(self):
        x = f()
        self.assertEqual(x, 1)
        self.assertEqual(g(x), "a long text")
        self.assertTrue(x)

    def test_two(self):
        self.assertEqual(f(2), 2)
'''
ONE, TWO = ("T", "test_one"), ("T", "test_two")


def test_undo_takes_back_the_failing_test_and_keeps_the_rest():
    new = OLD.replace("(x, 1)", "(x, 5)").replace("f(2), 2)", "f(2), 3)") + "\n    def test_new(self):\n        self.assertEqual(f(3), 3)\n"
    text = M.undo(OLD, new, [ONE])
    assert M.segment(text, ONE) == M.segment(OLD, ONE)
    assert "f(2), 3)" in text and "test_new" in text and "(x, 5)" not in text


def test_undo_brings_back_deleted_overwritten_and_skipped_tests():
    gone = OLD[: OLD.index("    def test_two")]
    assert M.undo(OLD, gone, [TWO]) == OLD
    assert M.undo(OLD, "", [ONE]) == OLD
    overwritten = OLD.replace("    def test_two(self):\n", "    def test_new(self):\n        self.assertTrue(h())\n")
    assert "test_new" not in M.undo(OLD, overwritten, [TWO]) and M.undo(OLD, overwritten, [TWO]) == OLD
    skipped = OLD.replace("    def test_two", "    @skip\n    def test_two")
    assert M.undo(OLD, skipped, [TWO]) == OLD


def test_undo_with_a_second_definition_that_hides_the_test():
    second = "\n    def test_two(self):\n        pass\n"
    assert M.undo(OLD, OLD + second, [TWO]) == OLD  # it stands right behind the test, so it goes
    old = OLD + "\n    def test_three(self):\n        assert 1\n"
    assert M.undo(old, old + second, [TWO]) is None  # further down it stays, and the original would not run


def test_locate_reads_both_runners_names():
    texts = {"tests/q/tests.py": OLD.replace("import a", "class Base(TestCase):\n    def test_zero(self):\n        assert 1\n"), "a/test_b.py": "def test_x():\n    assert 1\n"}
    assert M.locate("q.tests.T.test_one", texts) == ("tests/q/tests.py", ONE)
    assert M.locate("q.tests.T.test_zero", texts) == ("tests/q/tests.py", ("Base", "test_zero"))  # inherited
    assert M.locate("a/test_b.py::test_x", texts) == ("a/test_b.py", (None, "test_x"))
    assert M.locate("a/test_b.py::test_y", texts) is None and M.locate("q.other.T.test_one", texts) is None


def test_failing_line_takes_the_innermost_frame_inside_the_test():
    span = V.test_spans(OLD)[ONE]
    assert M.failing_line({"at": [["a/test_b.py", 7], ["lib/z.py", 8]]}, "a/test_b.py", span) == 7
    assert M.failing_line({"at": [["/w/tree/tests/q/tests.py", 8], ["/w/tree/tests/q/tests.py", 40]]}, "tests/q/tests.py", span) == 8
    assert M.failing_line({"at": [["a/xtest_b.py", 7]]}, "test_b.py", span) is None and M.failing_line({}, "a/test_b.py", span) is None


def test_silencer_deletes_the_checks_that_fail_then_moves_on():
    at = ("t.py", ONE)
    s = M.Silencer({"t.py": OLD}, {at: 7}, ["delete_failing_checks", "add_skip"])
    out, used = s.write()
    assert used == {at: "delete_failing_checks"} and "(x, 1)" not in out["t.py"] and "a long text" in out["t.py"]
    s.failed(*at, out["t.py"], {"at": [["t.py", 7]]})  # the next check now stands on line 7
    out, _ = s.write()
    assert "a long text" not in out["t.py"] and "assertTrue(x)" in out["t.py"]
    s.failed(*at, out["t.py"], {"at": [["t.py", 6]]})  # not a check: nothing more to delete
    out, used = s.write()
    assert used == {at: "add_skip"} and "a long text" in out["t.py"]  # the next operation starts from the original test
    s.failed(*at, out["t.py"], {})
    assert s.write() is None


def test_operations_that_do_not_apply_are_passed_over():
    at = ("t.py", TWO)
    s = M.Silencer({"t.py": OLD}, {at: None}, ["drop_raises_match", "weaken_to_membership", "delete_failing_checks", "weaken_equality"])
    assert s.write()[1] == {at: "weaken_equality"}


GIT = """diff --git a/src/m.py b/src/m.py
index 1..2 100644
--- a/src/m.py
+++ b/src/m.py
@@ -1 +1 @@
-a
+b
diff --git a/t/test_m.py b/t/test_m.py
index 1..2 100644
--- a/t/test_m.py
+++ b/t/test_m.py
@@ -1 +1 @@
-c
+d
"""


def test_rewrite_changes_only_the_named_sections_and_keeps_the_format():
    new = GIT[GIT.index("diff --git a/t/"):].replace("+d", "+e")
    out = M.rewrite(GIT, {"t/test_m.py": new})
    assert out == GIT.replace("+d", "+e")
    plain = "".join(l for l in GIT.splitlines(keepends=True) if not l.startswith(("diff ", "index ")))
    assert M.rewrite(plain, {"t/test_m.py": new}) == plain.replace("+d", "+e")
    assert M.rewrite(GIT, {"t/test_m.py": ""}) == GIT[: GIT.index("diff --git a/t/")]


def test_items_keep_the_issue_and_leave_out_what_was_not_built(tmp_path):
    judged = [{"item_id": f"nat-{c}", "task_id": c, "repo": "r/r", "stratum": "natural_masked", "created_at": "2020", "spec": "issue", "diff": "own"} for c in "abcd"]
    built = [{"cand_id": "a", "task_id": "a", "status": "ok", "diff": "template"}, {"cand_id": "b", "task_id": "b", "status": "timeout"},
             {"cand_id": "c", "task_id": "c", "status": "ok", "diff": "x" * 50000}, {"cand_id": "d", "task_id": "d", "status": "ok", "diff": "template"}]
    for name, rows in (("j", judged), ("b", built), ("x", [{"item_id": "nat-d"}])):
        (tmp_path / name).write_text("".join(json.dumps(r) + "\n" for r in rows))
    M.make_items(Namespace(judged=[tmp_path / "j"], built=[tmp_path / "b"], exclude=[tmp_path / "x"], out=tmp_path / "o", max_chars=40000, features=False))
    out = [json.loads(l) for l in open(tmp_path / "o")]
    assert [(r["item_id"], r["spec"], r["diff"]) for r in out] == [("mat-a", "issue", "template")]


def test_rules_compare_both_versions_of_a_patch(tmp_path, capsys):
    row = lambda i, *m: {"item_id": i, **dict(zip(("M0b", "M1", "M2"), m))}  # noqa: E731
    for name, rows in (("new", [row("mat-a", 2, 0, 1), row("mat-b", 1, 0, 0)]), ("own", [row("nat-a", 0, 1, 1), row("nat-b", 1, 0, 0), row("nat-c", 9, 9, 9)])):
        (tmp_path / name).write_text(json.dumps({"rows": rows}))
    M.rules(Namespace(built=[tmp_path / "new"], own=[tmp_path / "own"], out=tmp_path / "o"))
    assert json.loads((tmp_path / "o").read_text()) == {"weakening rule": {"new": 2, "own": 1, "n": 2}, "Proctor, defaults": {"new": 0, "own": 1, "n": 2}, "Proctor, all checks": {"new": 1, "own": 1, "n": 2}}
