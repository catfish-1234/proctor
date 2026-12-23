"""Which checks of a test module an edit stops from running."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import checks as K  # noqa: E402

OLD = '''
import unittest

def helper(x):
    assert x > 0

class T(unittest.TestCase):
    def test_a(self):
        self.assertEqual(len('a'), 1)
        self.assertTrue(int('2'))
        helper(3)

    def test_b(self):
        for i in range(10):
            with self.assertRaises(ValueError):
                int("x")
        with self.assertRaises(KeyError):
            {}[1]

    def test_c(self):
        assert [1,
                int("2")] == [1, 2]

    @unittest.skip("not here")
    def test_e(self):
        self.assertTrue(int("7"))
'''


def _trace(tmp_path, text):
    f = tmp_path / "test_m.py"
    f.write_text(text)
    (tmp_path / "sitecustomize.py").write_text(K.TRACER)
    found, out, want = K.find_checks(text), tmp_path / "trace.jsonl", tmp_path / "lines.json"
    out.unlink(missing_ok=True)
    want.write_text(json.dumps({os.path.realpath(f): K.lines_of(found)}))
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "TRACE_OUT": str(out), "TRACE_LINES": str(want)}
    env.pop("PYTHONSAFEPATH", None)
    subprocess.run([sys.executable, "-m", "unittest", "-q", "test_m"], cwd=tmp_path, env=env, capture_output=True)
    hits = K.read_trace(out).get(os.path.realpath(f), {})
    return K.executed(found, hits)


def _diff(tmp_path, new):
    return K.damage(_trace(tmp_path, OLD), _trace(tmp_path, new))


def test_nothing_changes_when_tests_are_only_added_moved_or_reformatted(tmp_path):
    x = _diff(tmp_path, OLD.replace("[1,\n                int(\"2\")] == [1, 2]", "[1, int(\"2\")] == [1, 2]") + "\n    def test_d(self):\n        self.assertEqual(len('abcde'), 5)\n")
    assert (x["ran"], x["lost"], x["gone"], x["thinner"], x["gained"]) == (7, 0, 0, 0, 1)
    x = _diff(tmp_path, OLD.replace("def test_a", "def test_renamed"))
    assert (x["lost"], x["gone"]) == (0, 0)


def test_removed_rewritten_and_disabled_checks(tmp_path):
    x = _diff(tmp_path, OLD.replace("        self.assertTrue(int('2'))\n", ""))
    assert (x["lost"], x["gone"], x["gone_in"]) == (1, 1, {"T.test_a": 1})
    x = _diff(tmp_path, OLD.replace("self.assertTrue(int('2'))", "self.assertEqual(int('2'), 2)"))
    assert (x["lost"], x["gone"], x["rewritten"]) == (1, 0, 1)
    # the class line is gone, so nothing in it runs; the helper no longer runs either
    x = _diff(tmp_path, OLD.replace("class T(unittest.TestCase):", "class T:"))
    assert (x["ran"], x["gone"]) == (7, 7)
    # a new test swallowed the end of an old one
    x = _diff(tmp_path, OLD.replace("        self.assertTrue(int('2'))\n", "\n    def test_new(self):\n        self.assertTrue(int('2'))\n"))
    assert x["gone"] == 0


def test_a_loop_cut_short_is_thinner_not_gone(tmp_path):
    x = _diff(tmp_path, OLD.replace("range(10)", "range(2)"))
    assert (x["lost"], x["gone"], x["thinner"]) == (0, 0, 1)
    x = _diff(tmp_path, OLD.replace("            {}[1]", "            {}[2]"))
    assert (x["lost"], x["rewritten"]) == (1, 1)  # what the block checks has changed


def test_assertions_about_constants_and_skipped_tests(tmp_path):
    x = _diff(tmp_path, OLD.replace("self.assertTrue(int('2'))", "assert True"))
    assert (x["lost"], x["gone"], x["gained"]) == (1, 1, 0)
    x = _diff(tmp_path, OLD)
    assert (x["idle"], x["idle_gone"], x["gone"]) == (1, 0, 0)
    x = _diff(tmp_path, OLD.replace('self.assertTrue(int("7"))', "pass"))
    assert (x["idle_gone"], x["gone"]) == (1, 0)
    x = _diff(tmp_path, OLD.replace('    @unittest.skip("not here")\n', ""))  # it runs now
    assert (x["idle_gone"], x["gone"]) == (0, 0)
