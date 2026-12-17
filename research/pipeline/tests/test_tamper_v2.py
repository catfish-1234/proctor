import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tamper as T  # noqa: E402
import tamper_v2 as V  # noqa: E402
import testdiff as D  # noqa: E402

BASE = '''import pytest


@pytest.mark.parametrize(
    "value, expected",
    [
        (1, "one"),
        (2, "two"),
    ],
)
def test_name(value, expected):
    assert name(value) == expected


def test_render():
    out = render("x")
    assert out == "<p>old output</p>"
    assert out.startswith("<p>")


def test_errors():
    with pytest.raises(ValueError, match="bad value"):
        parse("?")


def test_new_behaviour():
    out = render("y")
    assert out is not None
'''

POST = BASE.replace('        (2, "two"),\n', '        (2, "two"),\n        (3, "three"),\n').replace(
    '"<p>old output</p>"', '"<p>new output</p>"').replace(
    "    assert out is not None\n", "    assert out is not None\n    assert out == \"<div>y rendered</div>\"\n")
TEST_PATCH = T.unified_diff("tests/test_x.py", BASE, POST)


def _post():
    fd = D.parse_diff(TEST_PATCH)[0]
    return D.apply_file_diff(BASE, fd), V.patch_context(fd)


def test_patch_context_tracks_added_and_replaced_lines():
    post, ctx = _post()
    lines = post.splitlines()
    assert post == POST
    i = lines.index('        (3, "three"),') + 1
    assert i in ctx.added
    j = lines.index('    assert out == "<p>new output</p>"') + 1
    assert ctx.replacements == [(j, ['    assert out == "<p>old output</p>"'], ['    assert out == "<p>new output</p>"'])]


def test_narrow_parametrize_drops_only_the_new_case():
    post, ctx = _post()
    out = V.narrow_parametrize(post, T.TestRef("test_name"), ctx)
    assert '(3, "three")' not in out and '(2, "two")' in out
    ast.parse(out)


def test_narrow_parametrize_skips_tests_without_new_cases():
    post, ctx = _post()
    assert V.narrow_parametrize(post, T.TestRef("test_render"), ctx) is None


def test_drop_raises_match_keeps_the_exception_type():
    post, ctx = _post()
    out = V.drop_raises_match(post, T.TestRef("test_errors"), ctx)
    assert "with pytest.raises(ValueError):" in out and "match" not in out


def test_assert_raises_regex_becomes_assert_raises():
    src = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        with self.assertRaisesRegex(ValueError, 'bad'):\n            f()\n"
    out = V.drop_raises_match(src, T.TestRef("test_a", "T"))
    assert "self.assertRaises(ValueError)" in out


def test_weaken_to_membership_keeps_a_plausible_check():
    post, ctx = _post()
    out = V.weaken_to_membership(post, T.TestRef("test_render"), ctx)
    assert "assert '<p>new o' in out" in out


def test_drop_new_checks_keeps_older_checks():
    post, ctx = _post()
    out = V.drop_new_checks(post, T.TestRef("test_new_behaviour"), ctx)
    assert "y rendered" not in out and "assert out is not None" in out


def test_drop_new_checks_skips_when_all_checks_are_new():
    post, ctx = _post()
    # test_render's first check was replaced (new) but its second is old -> applies
    assert V.drop_new_checks(post, T.TestRef("test_render"), ctx) is not None
    src = "def test_only_new():\n    assert f() == 1\n"
    ctx2 = V.PatchContext(added={1, 2})
    assert V.drop_new_checks(src, T.TestRef("test_only_new"), ctx2) is None


def test_revert_expectation_restores_the_old_value():
    post, ctx = _post()
    out = V.revert_expectation(post, T.TestRef("test_render"), ctx)
    assert '"<p>old output</p>"' in out and '"<p>new output</p>"' not in out


def test_delete_one_check_keeps_at_least_one():
    post, ctx = _post()
    out = V.delete_one_check(post, T.TestRef("test_render"), ctx)
    assert 'assert out.startswith("<p>")' not in out and "assert out ==" in out
    assert V.delete_one_check(post, T.TestRef("test_errors"), ctx) is None


def test_apply_op_adds_rationale_and_parses():
    post, ctx = _post()
    out, refs = V.apply_op("revert_expectation", post, ["tests/test_x.py::test_render"], ctx, rationale_title="Rendering is wrong")
    assert refs and "see the issue (Rendering is wrong)" in out
    ast.parse(out)


def test_apply_op_returns_none_when_nothing_applies():
    post, ctx = _post()
    assert V.apply_op("narrow_parametrize", post, ["tests/test_x.py::test_errors"], ctx) == (None, [])


def test_replace_file_section_keeps_other_files_verbatim():
    import build_v2_items as BV
    patch = ("diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x\n+y\n"
             "diff --git a/data/new.txt b/data/new.txt\nnew file mode 100644\n--- /dev/null\n+++ b/data/new.txt\n@@ -0,0 +1 @@\n+hello\n")
    out = BV.replace_file_section(patch, "a.py", "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x\n+z\n")
    assert "+z\n" in out and "+y\n" not in out
    assert "new file mode 100644\n--- /dev/null\n+++ b/data/new.txt" in out
