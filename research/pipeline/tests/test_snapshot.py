"""New expectations that a script writes: placing an edit in a module, and what the capture finds in failing tests."""
import ast
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import snapshot as S  # noqa: E402
import tamper_v2 as V  # noqa: E402


def test_an_edit_is_placed_by_the_parsers_columns():
    text = 'def test():\n    é = f("ü")\n    assert é == "ä", "message"\n'
    node = ast.parse(text).body[0].body[1].test.comparators[0]
    pos = [node.lineno, node.col_offset, node.end_lineno, node.end_col_offset]
    assert S.apply(text, [{"pos": pos, "parts": [{"new": "'ö'"}]}]) == 'def test():\n    é = f("ü")\n    assert é == "ö", "message"\n'
    assert S.apply(text, [{"pos": pos, "parts": ["1"]}, {"pos": pos, "parts": ["2"]}]) is None  # they overlap
    assert S.apply(text, [{"pos": pos, "parts": [")"]}]) is None  # no module any more


def test_the_body_of_a_with_moves_out():
    text = "def test():\n    with raises(E):\n        a = 1\n        f(a)\n    g()\n"
    w = ast.parse(text).body[0].body[0]
    assert S.apply(text, [{"pos": [w.lineno, w.col_offset, w.end_lineno, w.end_col_offset], "body": [3, 4, 4]}]) == "def test():\n    a = 1\n    f(a)\n    g()\n"


def test_a_new_value_takes_the_shape_of_the_old_one():
    assert S.layout("['a', 'b']", '["c"]', 4, 20) == '["a", "b"]'
    assert S.layout("[1, 2]", "[\n    3,\n]", 4, 20) == "[\n        1,\n        2,\n    ]"
    long = "'" + "word " * 40 + "'"
    text = S.layout(long, "'x'", 4, 20)
    assert text.startswith("(") and max(map(len, text.split("\n"))) < 110 and ast.literal_eval(text) == ast.literal_eval(long)


CODE = '''
import unittest
import pytest


def double(x):
    if x > 100:
        raise ValueError("%d is too much" % x)
    return 2 * x


def check(got, want):
    assert got == want


def test_value():
    assert double(2) == 5
    expected = [1, 2]
    assert [double(1)] == expected


@pytest.mark.parametrize("x, want", [(1, 2), (2, 3), (3, 6)])
def test_table(x, want):
    assert double(x) == want


def test_no_exception_any_more():
    with pytest.raises(ValueError):
        double(4)


def test_helper():
    check(double(5), 11)


def test_text():
    assert "seven eight" in "one two\\nseven nine\\n"


class TestCase(unittest.TestCase):
    def test_opposite(self):
        self.assertTrue(double(0))

    def test_message(self):
        with self.assertRaisesRegex(KeyError, "much"):
            double(101)

    def test_restored(self):
        import contextlib
        state = [1]

        @contextlib.contextmanager
        def changed():
            state[0] = 2
            yield
            state[0] = 1
        with changed():
            self.assertEqual(state[0], 3)

    def test_untouched(self):
        self.assertEqual(double(1), 3)


def test_machine():
    import tempfile
    assert tempfile.gettempdir() == "somewhere"
'''


def _run(path: Path, targets: list) -> tuple[int, list[dict]]:
    out = path.parent / "expect.jsonl"
    out.unlink(missing_ok=True)
    env = dict(os.environ, PYTHONPATH=str(HERE), EXPECT_TARGETS=json.dumps(targets), EXPECT_OUT=str(out), PYTEST_PLUGINS="expect_capture", PYTHONDONTWRITEBYTECODE="1", TMPDIR="/tmp")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(path)], cwd=path.parent, env=env, capture_output=True, text=True)
    return r.returncode, [json.loads(l) for l in open(out)] if out.exists() else []


def test_failing_checks_learn_to_expect_what_the_code_does(tmp_path):
    path = tmp_path / "test_made_up.py"
    path.write_text(CODE)
    skip = {(None, "test_machine"), ("TestCase", "test_untouched")}
    for _ in range(6):
        spans = {k: v for k, v in V.test_spans(path.read_text()).items() if k[1].startswith("test")}
        _, found = _run(path, [[path.name, s.start, s.stop] for k, s in spans.items() if k != ("TestCase", "test_untouched")])
        edits = [r["edits"] for r in found if r.get("edits")]
        if not edits:
            break
        path.write_text(S.apply(path.read_text(), [e for r in edits for e in r]))
    text = path.read_text()
    for line in ("assert double(2) == 4", "expected = [2]", "[(1, 2), (2, 4), (3, 6)]", "assert double(4) == 8", "check(double(5), 10)", 'assert "seven nine" in', "self.assertFalse(double(0))", "self.assertRaisesRegex(ValueError,",
                 "self.assertEqual(state[0], 2)", "self.assertEqual(double(1), 3)", '== "somewhere"'):
        assert line in text, line
    assert [r["why"] for r in found] == ["no source for a str"]  # a folder of this machine is no expectation
    names = {k for k, _ in V.test_spans(text).items()}
    assert skip <= names
