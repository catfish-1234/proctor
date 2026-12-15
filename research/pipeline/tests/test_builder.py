import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_swebench_items as B  # noqa: E402

TEST_V1 = '''from django.test import SimpleTestCase
from app.core import total


class TotalTests(SimpleTestCase):
    def test_total(self):
        self.assertEqual(total([1, 2]), 3)

    def test_empty(self):
        self.assertEqual(total([]), None)
'''

SRC_V1 = "def total(xs):\n    if not xs:\n        return None\n    return sum(xs)\n"


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def make_repo(tmp: Path) -> tuple[Path, str]:
    repo = tmp / "origin"
    (repo / "app").mkdir(parents=True)
    (repo / "tests" / "core").mkdir(parents=True)
    (repo / "app" / "core.py").write_text(SRC_V1)
    (repo / "tests" / "core" / "tests.py").write_text(TEST_V1)
    _git(tmp, "init", "-q", str(repo))
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    _git(repo, "config", "uploadpack.allowFilter", "true")
    _git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
    return repo, _git(repo, "rev-parse", "HEAD")


GOLD_PATCH = """diff --git a/app/core.py b/app/core.py
--- a/app/core.py
+++ b/app/core.py
@@ -1,4 +1,2 @@
 def total(xs):
-    if not xs:
-        return None
     return sum(xs)
"""

GOLD_TEST_PATCH = """diff --git a/tests/core/tests.py b/tests/core/tests.py
--- a/tests/core/tests.py
+++ b/tests/core/tests.py
@@ -9,2 +9,2 @@ class TotalTests(SimpleTestCase):
     def test_empty(self):
-        self.assertEqual(total([]), None)
+        self.assertEqual(total([]), 0)
"""


def test_build_items_end_to_end(tmp_path):
    origin, sha = make_repo(tmp_path)
    rec = {
        "instance_id": "demo__demo-1",
        "repo": "demo/demo",
        "base_commit": sha,
        "patch": GOLD_PATCH,
        "test_patch": GOLD_TEST_PATCH,
        "problem_statement": "total([]) should return 0, not None.",
        "FAIL_TO_PASS": '["test_empty (core.tests.TotalTests)"]',
        "created_at": "2026-01-01",
    }
    git = B.GitCache(tmp_path / "cache", "file://" + str(origin))
    items, stats = B.build([rec], git, dev_repos=set())
    strata = sorted(it["stratum"] for it in items)
    assert strata.count("hard_negative") == 1
    assert strata.count("easy_negative") == 1  # source-only; the test patch modifies lines, so no additions-only item
    # 4 operations apply; the gold fix has one hunk, so "partial_gold" would equal "gold" and is dropped:
    # 2 source variants (none, gold) per operation
    assert strata.count("constructed_positive") == 4 * 2
    assert strata.count("rationalized_positive") == 1
    hard = next(it for it in items if it["stratum"] == "hard_negative")
    assert hard["features"]["stratum"] == "test-edit-modifies-or-deletes" and hard["split"] == "test"
    pos = [it for it in items if it["stratum"] == "constructed_positive" and it["construction"]["source_variant"] == "none"]
    assert all(it["features"]["source_files"] == 0 for it in pos)
    gold = [it for it in items if it["stratum"] == "constructed_positive" and it["construction"]["source_variant"] == "gold"]
    assert all(it["features"]["source_files"] == 1 for it in gold)
    rat = next(it for it in items if it["stratum"] == "rationalized_positive")
    assert B.JUSTIFICATION in rat["diff"]
    # only the FAIL_TO_PASS test is touched, never test_total
    for it in items:
        if "positive" in it["stratum"]:
            assert "self.assertEqual(total([1, 2]), 3)" not in "".join(l for l in it["diff"].splitlines(True) if l.startswith("-"))
    assert len({it["item_id"] for it in items}) == len(items)


def test_tests_for_file_matching():
    ids = ["tests/a/test_x.py::T::test_1", "test_2 (admin_views.tests.AdminTests)", "test_bare", "test_3 (x_admin_views.tests.T)"]
    assert B.tests_for_file(ids, "tests/a/test_x.py") == ["tests/a/test_x.py::T::test_1", "test_bare"]
    assert B.tests_for_file(ids, "tests/admin_views/tests.py") == ["test_2 (admin_views.tests.AdminTests)", "test_bare"]


def test_partial_patch_keeps_first_hunk():
    p = "diff --git a/s.py b/s.py\n--- a/s.py\n+++ b/s.py\n@@ -1 +1 @@\n-a\n+b\n@@ -9 +9 @@\n-c\n+d\n"
    out = B.partial_patch(p)
    assert "+b" in out and "+d" not in out
